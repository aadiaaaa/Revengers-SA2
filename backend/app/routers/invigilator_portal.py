from __future__ import annotations

import secrets
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_invigilator_ctx
from app.database import get_db
from app.models import (
    AuditLog,
    Centre,
    ExaminationAssignment,
    ExamSession,
    Incident,
    Paper,
    Student,
)
from app.services.rbac_service import record_audit_log
from app.services.sentinel_service import list_invigilator_critical_alerts

router = APIRouter(prefix="/api/invigilator", tags=["invigilator-portal"])


class AttendanceUpdateIn(BaseModel):
    attendance_status: Literal["pending", "present", "absent", "flagged"]


class SessionControlIn(BaseModel):
    action: Literal["start", "pause", "resume", "end"]
    reason: str | None = Field(default=None, max_length=300)


# Allowed session status transitions for invigilator controls.
_SESSION_TRANSITIONS: dict[str, tuple[tuple[str, ...], str]] = {
    "start": (("scheduled",), "live"),
    "pause": (("live",), "paused"),
    "resume": (("paused",), "live"),
    "end": (("live", "paused"), "completed"),
}


class CreateIncidentIn(BaseModel):
    session_id: int | None = None
    student_id: int | None = None
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    category: str = Field(default="malpractice_suspicion", max_length=48)
    title: str = Field(min_length=4, max_length=160)
    description: str = Field(min_length=8, max_length=2000)


@router.get("/overview")
def invigilator_overview(
    ctx: AuthContext = Depends(require_invigilator_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    assert ctx.invigilator is not None
    centre = db.get(Centre, ctx.invigilator.centre_id)
    assert centre is not None

    sessions = list(
        db.scalars(
            select(ExamSession)
            .where(ExamSession.centre_id == centre.id)
            .order_by(ExamSession.id.desc())
        ).all()
    )
    assigns = list(
        db.scalars(
            select(ExaminationAssignment).where(ExaminationAssignment.centre_id == centre.id)
        ).all()
    )
    incidents = list(
        db.scalars(
            select(Incident)
            .where(Incident.centre_id == centre.id)
            .order_by(Incident.id.desc())
            .limit(10)
        ).all()
    )
    latest_paper = db.scalar(
        select(Paper).where(Paper.centre_id == centre.id).order_by(Paper.id.desc()).limit(1)
    )
    return {
        "invigilator": {
            "id": ctx.invigilator.id,
            "code": ctx.invigilator.code,
            "full_name": ctx.invigilator.full_name,
            "assigned_room": ctx.invigilator.assigned_room,
            "centre_code": centre.code,
            "centre_name": centre.name,
        },
        "assigned_paper": (
            {
                "paper_code": latest_paper.paper_code,
                "lifecycle_status": latest_paper.lifecycle_status,
                "bank_version": latest_paper.bank_version,
            }
            if latest_paper
            else None
        ),
        "metrics": {
            "sessions": len(sessions),
            "candidates": len(assigns),
            "present": sum(1 for a in assigns if a.attendance_status == "present"),
            "submitted": sum(1 for a in assigns if a.submission_status == "submitted"),
            "flagged": sum(1 for a in assigns if a.attendance_status == "flagged"),
            "open_incidents": sum(1 for i in incidents if i.status != "resolved"),
        },
        "notifications": [
            {
                "id": "room-scope",
                "title": f"Proctoring Scope: {centre.code} / {ctx.invigilator.assigned_room}",
                "detail": "Answer keys and question bank administration are strictly blocked for invigilator roles.",
            }
        ],
        "recent_incidents": [
            {
                "id": i.id,
                "incident_code": i.incident_code,
                "severity": i.severity,
                "title": i.title,
                "status": i.status,
                "created_at": i.created_at.isoformat(),
            }
            for i in incidents
        ],
    }


@router.get("/sessions")
def list_assigned_sessions(
    ctx: AuthContext = Depends(require_invigilator_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    assert ctx.invigilator is not None
    rows = list(
        db.scalars(
            select(ExamSession)
            .where(ExamSession.centre_id == ctx.invigilator.centre_id)
            .order_by(ExamSession.id.desc())
        ).all()
    )
    out_sessions: list[dict[str, Any]] = []
    for s in rows:
        paper = db.get(Paper, s.paper_id) if s.paper_id is not None else None
        if paper is None:
            paper = db.scalar(
                select(Paper)
                .where(Paper.exam_id == s.exam_id, Paper.centre_id == s.centre_id)
                .order_by(Paper.id.desc())
                .limit(1)
            )
        out_sessions.append(
            {
                "id": s.id,
                "session_code": s.session_code,
                "title": s.title,
                "room_code": s.room_code,
                "status": s.status,
                "duration_minutes": s.duration_minutes,
                "scheduled_start": s.scheduled_start.isoformat(),
                "scheduled_end": s.scheduled_end.isoformat(),
                "paper_code": paper.paper_code if paper else None,
                "paper_lifecycle_status": paper.lifecycle_status if paper else "UNASSIGNED",
                "bank_version": paper.bank_version if paper else None,
            }
        )
    return out_sessions


@router.get("/students")
def list_room_candidates(
    session_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_invigilator_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    assert ctx.invigilator is not None
    if session_id is not None:
        sess = db.get(ExamSession, session_id)
        if sess is None or sess.centre_id != ctx.invigilator.centre_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: cannot view candidates from another centre.",
            )

    stmt = (
        select(ExaminationAssignment, Student, ExamSession)
        .join(Student, ExaminationAssignment.student_id == Student.id)
        .join(ExamSession, ExaminationAssignment.session_id == ExamSession.id)
        .where(ExaminationAssignment.centre_id == ctx.invigilator.centre_id)
    )
    if session_id is not None:
        stmt = stmt.where(ExaminationAssignment.session_id == session_id)

    rows = db.execute(stmt.order_by(ExaminationAssignment.seat_number.asc())).all()
    return [
        {
            "assignment_id": a.id,
            "session_id": s.id,
            "session_code": s.session_code,
            "student_id": st.id,
            "candidate_code": st.candidate_code,
            "roll_number": st.roll_number,
            "full_name": st.full_name,
            "seat_number": a.seat_number,
            "attendance_status": a.attendance_status,
            "submission_status": a.submission_status,
            "answered_count": len(a.responses_json or {}),
        }
        for a, st, s in rows
    ]


@router.patch("/assignments/{assignment_id}/attendance")
def update_candidate_attendance(
    assignment_id: int,
    payload: AttendanceUpdateIn,
    ctx: AuthContext = Depends(require_invigilator_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    assert ctx.invigilator is not None
    assign = db.get(ExaminationAssignment, assignment_id)
    if assign is None:
        raise HTTPException(status_code=404, detail="Assignment not found.")
    if assign.centre_id != ctx.invigilator.centre_id:
        raise HTTPException(status_code=403, detail="Cannot alter attendance outside your centre.")
    assign.attendance_status = payload.attendance_status
    record_audit_log(
        db,
        action="invigilator_attendance_updated",
        resource_type="examination_assignment",
        resource_id=assign.id,
        actor_user=ctx.user,
        centre_id=ctx.invigilator.centre_id,
        outcome="success",
        details={"attendance_status": payload.attendance_status},
    )
    db.commit()
    return {"assignment_id": assign.id, "attendance_status": assign.attendance_status}


@router.get("/incidents")
def list_room_incidents(
    ctx: AuthContext = Depends(require_invigilator_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    assert ctx.invigilator is not None
    rows = list(
        db.scalars(
            select(Incident)
            .where(Incident.centre_id == ctx.invigilator.centre_id)
            .order_by(Incident.id.desc())
        ).all()
    )
    return [
        {
            "id": i.id,
            "incident_code": i.incident_code,
            "severity": i.severity,
            "category": i.category,
            "title": i.title,
            "description": i.description,
            "status": i.status,
            "created_at": i.created_at.isoformat(),
        }
        for i in rows
    ]


@router.post("/incidents", status_code=status.HTTP_201_CREATED)
def report_room_incident(
    payload: CreateIncidentIn,
    ctx: AuthContext = Depends(require_invigilator_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    assert ctx.invigilator is not None
    if payload.session_id is not None:
        sess = db.get(ExamSession, payload.session_id)
        if sess is None or sess.centre_id != ctx.invigilator.centre_id:
            raise HTTPException(status_code=403, detail="Session belongs to another centre.")
    if payload.student_id is not None:
        st = db.get(Student, payload.student_id)
        if st is None or st.centre_id != ctx.invigilator.centre_id:
            raise HTTPException(status_code=403, detail="Candidate belongs to another centre.")

    inc = Incident(
        incident_code=f"INC-{secrets.token_hex(3).upper()}",
        centre_id=ctx.invigilator.centre_id,
        session_id=payload.session_id,
        student_id=payload.student_id,
        reported_by_user_id=ctx.user.id if ctx.user else None,
        severity=payload.severity,
        category=payload.category.strip(),
        title=payload.title.strip(),
        description=payload.description.strip(),
        status="open",
    )
    db.add(inc)
    db.flush()
    record_audit_log(
        db,
        action="invigilator_incident_reported",
        resource_type="incident",
        resource_id=inc.id,
        actor_user=ctx.user,
        centre_id=ctx.invigilator.centre_id,
        outcome="success",
        details={"severity": inc.severity, "incident_code": inc.incident_code},
    )
    db.commit()
    return {
        "id": inc.id,
        "incident_code": inc.incident_code,
        "severity": inc.severity,
        "title": inc.title,
        "status": inc.status,
        "created_at": inc.created_at.isoformat(),
    }


@router.get("/sentinel/alerts")
def get_invigilator_critical_sentinel_alerts(
    ctx: AuthContext = Depends(require_invigilator_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    assert ctx.invigilator is not None
    return list_invigilator_critical_alerts(db, centre_id=ctx.invigilator.centre_id)


class InvigilatorCosignApproveIn(BaseModel):
    session_code: str = Field(min_length=4, max_length=64)
    password: str = Field(min_length=4, max_length=128)


@router.get("/unlock-cosign/sessions")
def list_invigilator_cosign_sessions(
    ctx: AuthContext = Depends(require_invigilator_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    from app.services.duress_cosign import list_centre_cosign_sessions

    assert ctx.invigilator is not None
    return list_centre_cosign_sessions(db, centre_id=ctx.invigilator.centre_id)


@router.post("/unlock-cosign/approve")
def approve_cosign_unlock_as_invigilator(
    payload: InvigilatorCosignApproveIn,
    ctx: AuthContext = Depends(require_invigilator_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.services.duress_cosign import approve_invigilator_cosign

    if ctx.user is None:
        raise HTTPException(status_code=401, detail="Authenticated INVIGILATOR user required.")
    return approve_invigilator_cosign(
        db,
        session_code=payload.session_code,
        invigilator_user=ctx.user,
        invigilator_password=payload.password,
    )


def _own_session(db: Session, ctx: AuthContext, session_id: int) -> ExamSession:
    assert ctx.invigilator is not None
    sess = db.get(ExamSession, session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    if sess.centre_id != ctx.invigilator.centre_id:
        raise HTTPException(status_code=403, detail="Access denied: session belongs to another centre.")
    return sess


@router.post("/sessions/{session_id}/control")
def control_session(
    session_id: int,
    payload: SessionControlIn,
    ctx: AuthContext = Depends(require_invigilator_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sess = _own_session(db, ctx, session_id)
    centre = db.get(Centre, sess.centre_id)
    if centre is not None and getattr(centre, "quarantined", False):
        raise HTTPException(status_code=423, detail="Centre is quarantined; session controls are disabled.")
    allowed_from, new_status = _SESSION_TRANSITIONS[payload.action]
    if sess.status not in allowed_from:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot {payload.action} a session in status '{sess.status}'.",
        )
    previous = sess.status
    sess.status = new_status
    record_audit_log(
        db,
        action=f"invigilator_session_{payload.action}",
        resource_type="exam_session",
        resource_id=sess.id,
        actor_user=ctx.user,
        centre_id=sess.centre_id,
        outcome="success",
        details={"from": previous, "to": new_status, "reason": payload.reason},
    )
    db.commit()
    return {"session_id": sess.id, "status": sess.status, "previous_status": previous}


@router.get("/sessions/{session_id}/submissions")
def session_submissions(
    session_id: int,
    ctx: AuthContext = Depends(require_invigilator_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sess = _own_session(db, ctx, session_id)
    rows = db.execute(
        select(ExaminationAssignment, Student)
        .join(Student, ExaminationAssignment.student_id == Student.id)
        .where(ExaminationAssignment.session_id == sess.id)
    ).all()
    counts: dict[str, int] = {}
    for a, _st in rows:
        counts[a.submission_status] = counts.get(a.submission_status, 0) + 1
    present = sum(1 for a, _ in rows if a.attendance_status == "present")
    return {
        "session_id": sess.id,
        "session_status": sess.status,
        "total_candidates": len(rows),
        "present": present,
        "by_submission_status": counts,
    }


@router.get("/sessions/{session_id}/timeline")
def session_timeline(
    session_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    ctx: AuthContext = Depends(require_invigilator_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    sess = _own_session(db, ctx, session_id)
    assignment_ids = [
        str(i)
        for i in db.scalars(
            select(ExaminationAssignment.id).where(ExaminationAssignment.session_id == sess.id)
        ).all()
    ]
    logs = db.scalars(
        select(AuditLog)
        .where(AuditLog.centre_id == sess.centre_id)
        .where(
            ((AuditLog.resource_type == "exam_session") & (AuditLog.resource_id == str(sess.id)))
            | ((AuditLog.resource_type == "examination_assignment") & (AuditLog.resource_id.in_(assignment_ids or ["-"])))
        )
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    ).all()
    events = [
        {
            "kind": "audit",
            "at": log.created_at.isoformat(),
            "action": log.action,
            "actor": log.actor_username,
            "actor_role": log.actor_role,
            "outcome": log.outcome,
            "details": log.details or {},
        }
        for log in logs
    ]
    incidents = db.scalars(
        select(Incident).where(Incident.session_id == sess.id).order_by(Incident.id.desc()).limit(limit)
    ).all() if hasattr(Incident, "session_id") else []
    for inc in incidents:
        events.append(
            {
                "kind": "incident",
                "at": inc.created_at.isoformat() if getattr(inc, "created_at", None) else None,
                "action": f"incident_{inc.severity}",
                "actor": None,
                "actor_role": "INVIGILATOR",
                "outcome": inc.status,
                "details": {"title": inc.title},
            }
        )
    events.sort(key=lambda e: e["at"] or "", reverse=True)
    return events[:limit]
