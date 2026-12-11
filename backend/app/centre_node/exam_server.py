"""Offline centre exam service: serves the existing student desktop UI from local state.

Mirrors the student-facing subset of the central API (/api/auth/*, /api/student/*,
/api/health) so the unchanged desktop app works against this node. The question paper
is only available after a release capsule has been verified and unlocked locally by
`python -m app.centre_node unlock` (existing Stage 1 cryptographic pipeline).
"""
from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.centre_node.store import NodeStore, utc_now
from app.services.rbac_service import verify_password

DESKTOP_ORIGINS = [
    "http://tauri.localhost",
    "tauri://localhost",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

SEVERITY = {
    "focus_lost": ("Exam window lost focus", "medium"),
    "minimized": ("Exam window minimized / hidden", "high"),
    "navigation_blocked": ("Navigation away from exam blocked", "medium"),
    "close_attempt": ("Attempt to close exam window", "high"),
    "shortcut_blocked": ("Prohibited keyboard shortcut blocked", "low"),
    "clipboard_blocked": ("Copy/paste attempt blocked", "low"),
    "fullscreen_exit": ("Exam left full-screen mode", "medium"),
    "app_recovered": ("Exam application restarted / recovered", "medium"),
}


class LoginIn(BaseModel):
    identifier: str
    password: str
    totp_code: str | None = None


class SaveIn(BaseModel):
    responses: dict[str, Literal["A", "B", "C", "D"]] = Field(default_factory=dict)
    question_timings: dict[str, float] = Field(default_factory=dict)


class EventIn(BaseModel):
    event_type: str = Field(max_length=40)
    detail: str | None = Field(default=None, max_length=300)
    client_time: str | None = Field(default=None, max_length=40)
    duration_ms: int | None = None


class ExitIn(BaseModel):
    identifier: str
    password: str
    reason: str = Field(min_length=4, max_length=300)


def create_app(store: NodeStore) -> FastAPI:
    app = FastAPI(title="VAYRON Offline Centre Node", docs_url=None, redoc_url=None)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=DESKTOP_ORIGINS,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    def centre() -> dict[str, Any]:
        return json.loads(store.get("centre") or "{}")

    def exam() -> dict[str, Any]:
        return json.loads(store.get("exam") or "{}")

    def unlocked_paper() -> dict[str, Any] | None:
        c = centre()
        if not c:
            return None
        files = sorted(Path(store.vault_dir / c["code"]).glob(f"unlocked_ex{exam().get('id')}_v*.json"))
        return json.loads(files[-1].read_text(encoding="utf-8")) if files else None

    def current_user(authorization: str | None = Header(default=None)):
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="Not authenticated.")
        user = store.resolve_token(authorization.split(" ", 1)[1].strip())
        if user is None:
            raise HTTPException(status_code=401, detail="Session is expired or revoked.")
        return user

    def student(user=Depends(current_user)):
        if user["role_code"] != "STUDENT" or not user["assignment_id"]:
            raise HTTPException(status_code=403, detail="Student access only on the centre node.")
        return user

    def user_out(u) -> dict[str, Any]:
        c = centre()
        return {
            "id": u["user_id"], "username": u["username"], "email": u["email"] or "",
            "full_name": u["full_name"], "role_code": u["role_code"], "role_name": "Student",
            "portal_prefix": "/student", "status": "active", "is_active": True, "mfa_enabled": False,
            "must_reset_password": False, "centre_id": c.get("id"), "centre_code": c.get("code"),
            "centre_name": c.get("name"), "setter_id": None, "setter_code": None, "trustee_id": None,
            "trustee_code": None, "permissions": [],
        }

    def state_of(a: dict[str, Any]) -> tuple[str, str, str]:
        exam_status = store.get("exam_status", "locked")
        if a["submission_status"] == "submitted":
            return "SUBMITTED", "Submitted", "Your answers are stored at this centre and will be synchronized."
        if a["started_at"]:
            if a["expires_at"] and datetime.fromisoformat(a["expires_at"]) <= utc_now():
                return "EXPIRED", "Time over", "The examination time has ended."
            return "IN_PROGRESS", "In progress", "Your examination is in progress."
        if unlocked_paper() is None:
            return ("AWAITING_AUTHORIZATION", "Awaiting local release",
                    "The paper is locked until the centre verifies the trustee-authorized release capsule.")
        if exam_status != "live":
            return "AUTHORIZED", "Released — waiting for invigilator", "The invigilator has not opened the session yet."
        return "READY", "Ready to start", "You may begin when instructed."

    def remaining(a: dict[str, Any]) -> int | None:
        if not a["expires_at"]:
            return None
        return max(0, int((datetime.fromisoformat(a["expires_at"]) - utc_now()).total_seconds()))

    def guard_writable(a: dict[str, Any]) -> None:
        st, _, _ = state_of(a)
        if st in ("SUBMITTED", "EXPIRED"):
            raise HTTPException(status_code=409, detail=f"Examination is {st.lower()} and answers are locked.")
        if st != "IN_PROGRESS":
            raise HTTPException(status_code=403, detail=f"Examination must be started first (status: {st}).")
        es = store.get("exam_status", "locked")
        if es == "paused":
            raise HTTPException(status_code=423, detail="Examination is paused by the invigilator.")
        if es in ("completed", "locked"):
            raise HTTPException(status_code=409, detail="Examination session has been closed by the invigilator.")

    # ---------------------------------------------------------------- health / node
    @app.get("/api/health")
    def health():
        return {
            "status": "ok", "db_state": "online", "database": "offline-centre-node (local SQLite)",
            "postgres_version": "n/a (offline centre node)", "migrations_current": True,
            "detail": f"Offline centre {centre().get('code', '?')}",
        }

    @app.get("/api/node/status")
    def node_status():
        ok, err = store.verify_chain()
        return {
            "mode": "offline-centre", "centre": centre(), "exam": exam(),
            "provisioned_at": store.get("provisioned_at"),
            "paper_unlocked": unlocked_paper() is not None, "exam_status": store.get("exam_status", "locked"),
            "records": store.record_counts(), "record_chain_ok": ok, "record_chain_error": err,
            "last_sync_at": store.get("last_sync_at"),
        }

    # ---------------------------------------------------------------- auth
    @app.post("/api/auth/login")
    def login(payload: LoginIn):
        u = store.find_user(payload.identifier)
        if u is None or not u["active"] or not verify_password(payload.password, u["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid username/email or password.")
        if u["role_code"] != "STUDENT":
            raise HTTPException(status_code=403,
                                detail="Centre staff use the centre node console; only students sign in here.")
        exp = utc_now() + timedelta(hours=12)
        tok = store.issue_token(u["username"], exp)
        store.append_record("student_login", u["assignment_id"], {"username": u["username"]})
        return {"access_token": tok, "token_type": "bearer", "expires_at": exp.isoformat(),
                "portal_prefix": "/student", "role_code": "STUDENT", "user": user_out(u)}

    @app.post("/api/auth/heartbeat")
    def heartbeat(user=Depends(current_user)):
        # Offline node: telemetry stays local; nothing is forwarded while disconnected.
        return {"ok": True, "offline_centre": True}

    @app.get("/api/auth/me")
    def me(user=Depends(current_user)):
        return user_out(user)

    @app.post("/api/auth/logout")
    def logout(authorization: str | None = Header(default=None)):
        if authorization and " " in authorization:
            store.revoke_token(authorization.split(" ", 1)[1].strip())
        return {"logged_out": True}

    # ---------------------------------------------------------------- student
    def load(user) -> dict[str, Any]:
        a = store.get_assignment(int(user["assignment_id"]))
        if a is None:
            raise HTTPException(status_code=404, detail="No examination assignment on this centre.")
        return a

    @app.get("/api/student/overview")
    def overview(user=Depends(student)):
        a = load(user)
        info, c, e = a["info"], centre(), exam()
        st, title, msg = state_of(a)
        paper = unlocked_paper()
        return {
            "student": {**info["student"], "centre_code": c.get("code"), "centre_name": c.get("name")},
            "assignment": {
                "assignment_id": a["assignment_id"], "exam_code": e.get("code"), "exam_title": e.get("title"),
                "session_code": info["session_code"], "room_code": info["room_code"],
                "seat_number": info["seat_number"], "scheduled_start": info["scheduled_start"],
                "duration_minutes": info["duration_minutes"], "exam_state": st,
                "submission_status": a["submission_status"], "can_start": st == "READY",
                "exam_unlocked": paper is not None, "availability_title": title, "availability_message": msg,
                "remaining_seconds": remaining(a), "started_at": a["started_at"], "expires_at": a["expires_at"],
                "submitted_at": a["submitted_at"], "expired_at": None, "server_time": utc_now().isoformat(),
                "answered_count": len(a["responses"]),
                "total_questions": len(paper["questions"]) if paper else None,
            },
            "notifications": [{"id": "offline", "title": "Offline centre",
                               "detail": f"Connected to offline centre {c.get('code')} (local network)."}],
            "recent_activity": [],
        }

    @app.post("/api/student/exam/start")
    def start(user=Depends(student)):
        a = load(user)
        st, _, msg = state_of(a)
        if st == "IN_PROGRESS":
            pass
        elif st != "READY":
            raise HTTPException(status_code=403, detail=msg)
        else:
            now = utc_now()
            exp = now + timedelta(minutes=int(a["info"]["duration_minutes"]))
            store.update_assignment(a["assignment_id"], started_at=now.isoformat(), expires_at=exp.isoformat(),
                                    submission_status="in_progress")
            store.append_record("exam_started", a["assignment_id"],
                                {"started_at": now.isoformat(), "expires_at": exp.isoformat()})
            a = load(user)
        return {"assignment_id": a["assignment_id"], "exam_state": "IN_PROGRESS",
                "submission_status": "in_progress", "started_at": a["started_at"], "expires_at": a["expires_at"],
                "server_time": utc_now().isoformat(), "duration_minutes": a["info"]["duration_minutes"],
                "remaining_seconds": remaining(a) or 0}

    @app.get("/api/student/exam")
    def get_exam(assignment_id: int | None = Query(default=None), user=Depends(student)):
        a = load(user)
        st, _, msg = state_of(a)
        paper = unlocked_paper()
        if st not in ("IN_PROGRESS", "SUBMITTED", "EXPIRED") or paper is None:
            raise HTTPException(status_code=403, detail=msg)
        info, e, c = a["info"], exam(), centre()
        return {
            "assignment_id": a["assignment_id"], "exam_code": e.get("code"), "exam_title": e.get("title"),
            "centre_code": c.get("code"), "room_code": info["room_code"], "seat_number": info["seat_number"],
            "duration_minutes": info["duration_minutes"], "exam_state": st, "started_at": a["started_at"],
            "expires_at": a["expires_at"], "server_time": utc_now().isoformat(),
            "remaining_seconds": remaining(a) or 0, "instructions": info.get("instructions") or "",
            "submission_status": a["submission_status"], "submitted_at": a["submitted_at"], "expired_at": None,
            "responses": a["responses"],
            "questions": [
                {"position": q["position"], "stem": q["stem"], "option_a": q["options"]["A"],
                 "option_b": q["options"]["B"], "option_c": q["options"]["C"], "option_d": q["options"]["D"],
                 "marks": q.get("marks", 1), "selected_option": a["responses"].get(str(q["position"]))}
                for q in sorted(paper["questions"], key=lambda q: q["position"])
            ],
        }

    def _merge(a: dict[str, Any], p: SaveIn) -> tuple[dict[str, str], dict[str, float]]:
        merged = {**a["responses"], **{k: v for k, v in p.responses.items() if k.isdigit()}}
        timings = dict(a["timings"])
        for k, sec in p.question_timings.items():
            if k.isdigit() and sec >= 0:
                timings[k] = round(float(sec), 2)
        return merged, timings

    @app.post("/api/student/exam/save")
    def save(payload: SaveIn, assignment_id: int | None = Query(default=None), user=Depends(student)):
        a = load(user)
        guard_writable(a)
        merged, timings = _merge(a, payload)
        store.update_assignment(a["assignment_id"], responses=merged, timings=timings)
        store.append_record("answers_saved", a["assignment_id"], {"responses": merged, "question_timings": timings})
        return {"assignment_id": a["assignment_id"], "saved": True, "answered_count": len(merged),
                "saved_at": utc_now().isoformat()}

    @app.post("/api/student/exam/submit")
    def submit(payload: SaveIn, assignment_id: int | None = Query(default=None), user=Depends(student)):
        a = load(user)
        guard_writable(a)
        merged, timings = _merge(a, payload)
        now = utc_now().isoformat()
        store.update_assignment(a["assignment_id"], responses=merged, timings=timings,
                                submission_status="submitted", submitted_at=now)
        store.append_record("exam_submitted", a["assignment_id"],
                            {"responses": merged, "question_timings": timings, "submitted_at": now})
        return {"assignment_id": a["assignment_id"], "exam_state": "SUBMITTED", "submission_status": "submitted",
                "answered_count": len(merged), "submitted_at": now}

    @app.post("/api/student/exam/security-event", status_code=status.HTTP_201_CREATED)
    def security_event(payload: EventIn, assignment_id: int | None = Query(default=None), user=Depends(student)):
        a = load(user)
        title, sev = SEVERITY.get(payload.event_type, ("Lockdown event", "medium"))
        rec = store.append_record("security_event", a["assignment_id"], {
            "event_type": payload.event_type, "severity": sev,
            "title": f"{title} — seat {a['info']['seat_number']}",
            "description": f"event={payload.event_type}; detail={payload.detail}; client_time={payload.client_time}; "
                           f"duration_ms={payload.duration_ms}",
        })
        return {"recorded": True, "incident_code": f"OFF-{rec['uid'][:12].upper()}"}

    @app.post("/api/student/exam/authorized-exit")
    def authorized_exit(payload: ExitIn, assignment_id: int | None = Query(default=None), user=Depends(student)):
        a = load(user)
        officer = store.find_user(payload.identifier)
        if (officer is None or officer["role_code"] not in ("INVIGILATOR", "CENTRE_ADMIN")
                or not verify_password(payload.password, officer["password_hash"])):
            store.append_record("staff_action", a["assignment_id"],
                                {"action": "exam_lockdown_exit_denied", "officer": payload.identifier[:80]})
            raise HTTPException(status_code=403, detail="Authorization rejected.")
        store.append_record("authorized_exit", a["assignment_id"],
                            {"officer": officer["username"], "role": officer["role_code"], "reason": payload.reason})
        return {"authorized": True, "authorized_by": officer["username"], "role": officer["role_code"]}

    @app.get("/api/student/results")
    def results(user=Depends(student)):
        return []

    return app
