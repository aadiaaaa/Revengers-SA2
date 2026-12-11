"""VAYRON Live Operations Monitor (Super Admin, read-only).

Data sources (no new tables):
- user_sessions.last_seen_at      -> updated on every authenticated request (existing)
- client heartbeat registry        -> in-memory, filled by POST /api/auth/heartbeat (desktop/web clients)
- security_devices                 -> enrolled centre nodes (heartbeat, last sync, backlog)
- audit_logs                       -> logins/logouts/failures, offline sync batches & records
- exam_sessions / assignments / incidents / release_requests

Liveness is derived strictly from timestamps. Anything older than the LIVE window is
reported as LAST KNOWN; an offline centre is never reported live while disconnected.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import threading
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_authenticated_context, require_super_admin_ctx
from app.database import get_db
from app.models import (
    AuditLog,
    Centre,
    Exam,
    ExaminationAssignment,
    ExamSession,
    Incident,
    ReleaseRequest,
    SecurityDevice,
    User,
    UserSession,
)

LIVE_WINDOW = timedelta(seconds=45)
NODE_LIVE_WINDOW = timedelta(seconds=90)

router = APIRouter(prefix="/api/admin/operations", tags=["operations-monitor"])
heartbeat_router = APIRouter(prefix="/api/auth", tags=["operations-monitor"])

_clients: dict[str, dict[str, Any]] = {}  # keyed by user_sessions.session_id_hex
_lock = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class HeartbeatIn(BaseModel):
    client_id: str = Field(min_length=8, max_length=64)
    hostname: str | None = Field(default=None, max_length=120)
    app: str = Field(default="web", max_length=16)
    app_version: str | None = Field(default=None, max_length=32)
    route: str | None = Field(default=None, max_length=120)
    api_base: str | None = Field(default=None, max_length=200)


@heartbeat_router.post("/heartbeat")
def client_heartbeat(
    payload: HeartbeatIn,
    request: Request,
    ctx: AuthContext = Depends(require_authenticated_context),
) -> dict[str, Any]:
    """Any signed-in client reports which machine it runs on. No secrets are accepted or stored."""
    if ctx.session is None or ctx.user is None:
        return {"ok": False}
    via_centre = request.headers.get("x-ghostpaper-centre")
    with _lock:
        _clients[ctx.session.session_id_hex] = {
            "client_id": payload.client_id,
            "hostname": payload.hostname,
            "app": payload.app,
            "app_version": payload.app_version,
            "route": (payload.route or "")[:120],
            "via_centre_relay": via_centre or None,
            "ip": request.headers.get("x-forwarded-for") or (request.client.host if request.client else None),
            "user_id": ctx.user.id,
            "at": _now(),
        }
    return {"ok": True, "server_time": _now().isoformat()}


@router.get("/monitor")
def operations_monitor(
    _ctx: AuthContext = Depends(require_super_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    now = _now()
    centres = {c.id: c for c in db.scalars(select(Centre)).all()}

    def centre_code(cid: int | None) -> str | None:
        return centres[cid].code if cid in centres else None

    # ---------------- client devices (from sessions + heartbeat registry) ----------------
    sessions = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(UserSession.is_revoked.is_(False), UserSession.expires_at > now)
        .where(UserSession.last_seen_at > now - timedelta(hours=12))
        .order_by(UserSession.last_seen_at.desc())
        .limit(200)
    ).all()
    with _lock:
        clients = dict(_clients)
        # drop registry entries for sessions idle > 12h
        for k in [k for k, v in _clients.items() if now - v["at"] > timedelta(hours=12)]:
            _clients.pop(k, None)

    active_assign: dict[int, dict[str, Any]] = {}
    student_ids = [u.id for s, u in sessions if u.role_code == "STUDENT"]
    if student_ids:
        from app.models import Student

        for st, a, es, ex in db.execute(
            select(Student, ExaminationAssignment, ExamSession, Exam)
            .join(ExaminationAssignment, ExaminationAssignment.student_id == Student.id)
            .join(ExamSession, ExamSession.id == ExaminationAssignment.session_id)
            .join(Exam, Exam.id == ExaminationAssignment.exam_id)
            .where(Student.user_id.in_(student_ids))
            .order_by(ExaminationAssignment.id.desc())
        ).all():
            active_assign.setdefault(
                st.user_id,
                {"exam_code": ex.code, "session_code": es.session_code, "session_status": es.status,
                 "submission_status": a.submission_status, "seat": a.seat_number},
            )

    devices = []
    for s, u in sessions:
        hb = clients.get(s.session_id_hex)
        last_seen = max(filter(None, [_aware(s.last_seen_at), hb["at"] if hb else None]))
        live = now - last_seen <= LIVE_WINDOW
        devices.append({
            "kind": "client",
            "device_id": (hb or {}).get("client_id") or f"session-{s.session_id_hex[:8]}",
            "hostname": (hb or {}).get("hostname") or None,
            "app": (hb or {}).get("app") or "unknown",
            "role": u.role_code,
            "centre_code": centre_code(u.centre_id),
            "via_centre_relay": (hb or {}).get("via_centre_relay"),
            "ip": (hb or {}).get("ip") or s.ip_address,
            "user": {"username": u.username, "full_name": u.full_name, "role": u.role_code},
            "status": "LIVE" if live else "LAST_KNOWN",
            "last_seen_at": _iso(last_seen),
            "seconds_since_seen": int((now - last_seen).total_seconds()),
            "exam": active_assign.get(u.id),
            "route": (hb or {}).get("route"),
        })

    # ---------------- centre nodes (enrolled Sentinel devices) ----------------
    # first occurrence per device (rows are newest first)
    latest_batch: dict[str, AuditLog] = {}
    for row in db.scalars(
        select(AuditLog).where(AuditLog.action == "offline_sync_batch").order_by(AuditLog.created_at.desc()).limit(200)
    ).all():
        latest_batch.setdefault(row.resource_id or "", row)

    nodes = []
    for d in db.scalars(select(SecurityDevice).order_by(SecurityDevice.device_code)).all():
        c = centres.get(d.centre_id)
        hb = _aware(d.last_heartbeat_at)
        last_contact = max(filter(None, [hb, _aware(d.last_sync_at)]), default=None)
        batch = latest_batch.get(d.device_uid)
        live = bool(hb and now - hb <= NODE_LIVE_WINDOW)
        nodes.append({
            "kind": "centre_node",
            "device_id": d.device_uid,
            "device_code": d.device_code,
            "hostname": d.hostname,
            "centre_code": c.code if c else None,
            "centre_mode": c.connectivity_mode if c else None,
            "registration_status": d.registration_status,
            "health_status": d.health_status,
            "status": "LIVE" if live else ("NEVER_CONNECTED" if last_contact is None else "LAST_KNOWN"),
            "last_heartbeat_at": _iso(hb),
            "last_sync_at": _iso(_aware(d.last_sync_at)),
            "last_contact_at": _iso(last_contact),
            "sentinel_backlog_reported": d.buffered_backlog_count,
            "last_exam_sync": (
                {
                    "at": _iso(_aware(batch.created_at)),
                    **{k: (batch.details or {}).get(k) for k in
                       ("accepted", "duplicate", "rejected", "pending_before", "rejected_reasons")},
                }
                if batch else None
            ),
        })

    # ---------------- logins ----------------
    login_actions = ("user_login_succeeded", "user_logout", "user_login_failed", "user_login_suspended",
                     "user_login_mfa_failed")
    login_rows = db.scalars(
        select(AuditLog).where(AuditLog.action.in_(login_actions)).order_by(AuditLog.created_at.desc()).limit(100)
    ).all()
    logins = [{
        "at": _iso(_aware(r.created_at)), "action": r.action, "username": r.actor_username,
        "role": r.actor_role, "centre_code": centre_code(r.centre_id), "outcome": r.outcome,
        "ip": r.ip_address,
    } for r in login_rows]
    fail_window = now - timedelta(minutes=15)
    failed = db.execute(
        select(AuditLog.actor_username, func.count(AuditLog.id), func.max(AuditLog.created_at))
        .where(AuditLog.action.in_(("user_login_failed", "user_login_mfa_failed")), AuditLog.created_at > fail_window)
        .group_by(AuditLog.actor_username)
        .order_by(func.count(AuditLog.id).desc())
    ).all()
    failed_summary = [{"identifier": u, "attempts_15m": n, "last_at": _iso(_aware(t)), "flagged": n >= 5}
                      for u, n, t in failed]

    # ---------------- exams / sessions ----------------
    exams_out = []
    for ex in db.scalars(select(Exam).order_by(Exam.id.desc()).limit(10)).all():
        rr = db.scalar(select(ReleaseRequest).where(ReleaseRequest.exam_id == ex.id)
                       .order_by(ReleaseRequest.id.desc()).limit(1))
        counts = dict(db.execute(
            select(ExaminationAssignment.submission_status, func.count(ExaminationAssignment.id))
            .where(ExaminationAssignment.exam_id == ex.id)
            .group_by(ExaminationAssignment.submission_status)
        ).all())
        sess_counts = dict(db.execute(
            select(ExamSession.status, func.count(ExamSession.id)).where(ExamSession.exam_id == ex.id)
            .group_by(ExamSession.status)
        ).all())
        if not counts and not sess_counts and rr is None:
            continue
        exams_out.append({
            "exam_code": ex.code, "title": ex.title, "exam_status": ex.status,
            "release_status": rr.status if rr else "not_requested",
            "release_request": rr.request_code if rr else None,
            "sessions": sess_counts, "candidates": counts,
        })

    live_sessions = []
    for es in db.scalars(select(ExamSession).where(ExamSession.status.in_(("live", "paused")))
                         .order_by(ExamSession.id.desc()).limit(30)).all():
        counts = dict(db.execute(
            select(ExaminationAssignment.submission_status, func.count(ExaminationAssignment.id))
            .where(ExaminationAssignment.session_id == es.id)
            .group_by(ExaminationAssignment.submission_status)
        ).all())
        live_sessions.append({"session_code": es.session_code, "title": es.title, "status": es.status,
                              "centre_code": centre_code(es.centre_id), "room": es.room_code, "candidates": counts})

    incidents = [{
        "at": _iso(_aware(i.created_at)), "code": i.incident_code, "severity": i.severity, "category": i.category,
        "title": i.title, "status": i.status, "centre_code": centre_code(i.centre_id),
        "offline_origin": i.incident_code.startswith("OFF-"),
    } for i in db.scalars(select(Incident).order_by(Incident.created_at.desc()).limit(50)).all()]

    # ---------------- unified timeline ----------------
    tl_actions = login_actions + (
        "offline_sync_batch", "offline_centre_provisioned", "offline_provisioning_denied",
        "student_exam_started", "student_exam_submitted", "student_lockdown_event",
        "invigilator_session_start", "invigilator_session_pause", "invigilator_session_resume",
        "invigilator_session_end", "centre_session_emergency_lock", "exam_lockdown_exit_authorized",
        "exam_lockdown_exit_denied",
    )
    tl_rows = db.scalars(
        select(AuditLog).where(AuditLog.action.in_(tl_actions)).order_by(AuditLog.created_at.desc()).limit(120)
    ).all()
    timeline = [{
        "at": _iso(_aware(r.created_at)), "action": r.action, "actor": r.actor_username, "role": r.actor_role,
        "centre_code": centre_code(r.centre_id), "outcome": r.outcome,
        "source": "offline_sync" if r.action == "offline_sync_batch" else "live",
        "summary": _summarize(r),
    } for r in tl_rows]

    return {
        "generated_at": now.isoformat(),
        "live_window_seconds": int(LIVE_WINDOW.total_seconds()),
        "node_live_window_seconds": int(NODE_LIVE_WINDOW.total_seconds()),
        "devices": devices,
        "centre_nodes": nodes,
        "logins": logins,
        "failed_logins": failed_summary,
        "exams": exams_out,
        "live_sessions": live_sessions,
        "incidents": incidents,
        "timeline": timeline,
    }


def _summarize(r: AuditLog) -> str:
    d = r.details or {}
    if r.action == "offline_sync_batch":
        return (f"Offline sync: {d.get('accepted', 0)} accepted, {d.get('duplicate', 0)} duplicate, "
                f"{d.get('rejected', 0)} rejected")
    if r.action == "student_lockdown_event":
        return f"Lockdown: {d.get('event_type')}"
    if r.action.startswith("invigilator_session_"):
        return f"Session {d.get('from')} → {d.get('to')}"
    if r.action == "user_login_failed":
        return "Failed sign-in"
    return r.action.replace("_", " ")
