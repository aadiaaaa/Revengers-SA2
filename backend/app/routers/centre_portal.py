from __future__ import annotations

from datetime import datetime, timedelta, timezone
import secrets
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_centre_admin_ctx
from app.database import get_db
from app.models import (
    AuditLog,
    Centre,
    CentreDevice,
    CentreReleaseEvent,
    EncryptedPackage,
    Exam,
    ExaminationAssignment,
    ExamSession,
    Incident,
    Invigilator,
    Paper,
    ReleaseRequest,
    Student,
    User,
)
from app.schemas import CentrePaperFeedItemOut
from app.services.centre_unlock import get_offline_vault_status
from app.services.package_builder import verify_package_by_id
from app.services.sentinel_service import get_centre_sentinel_status, list_security_events
from app.services.rbac_service import (
    ensure_roles_and_permissions,
    hash_password,
    record_audit_log,
    revoke_all_user_sessions,
)

router = APIRouter(prefix="/api/centre", tags=["centre-admin-portal"])


class CentreCreateInvigilatorIn(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    email: str = Field(min_length=5, max_length=180, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    full_name: str = Field(min_length=2, max_length=140)
    password: str = Field(min_length=8, max_length=200)
    phone: str | None = Field(default=None, max_length=32)
    assigned_room: str = Field(default="HALL-A", max_length=64)
    centre_id: int | None = None  # rejected if attempting cross-centre


class CentreCreateStudentIn(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    email: str = Field(min_length=5, max_length=180, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    full_name: str = Field(min_length=2, max_length=140)
    password: str = Field(min_length=8, max_length=200)
    candidate_code: str | None = Field(default=None, max_length=40)
    roll_number: str | None = Field(default=None, max_length=40)
    centre_id: int | None = None


class CentreCreateDeviceIn(BaseModel):
    device_code: str = Field(min_length=3, max_length=48)
    device_type: Literal["local_server", "proctor_terminal", "student_workstation"] = "proctor_terminal"
    hostname: str = Field(min_length=2, max_length=120)
    ip_address: str = Field(min_length=3, max_length=64)


class CentreCreateSessionIn(BaseModel):
    exam_id: int
    invigilator_id: int | None = None
    title: str = Field(min_length=3, max_length=160)
    room_code: str = Field(default="HALL-A", max_length=48)
    duration_minutes: int = Field(default=120, ge=15, le=480)
    instructions: str = Field(
        default="Complete all 90 questions independently. Responses auto-save periodically.",
        min_length=5,
        max_length=2000,
    )


class CentreAssignStudentIn(BaseModel):
    student_id: int
    seat_number: str = Field(default="S-001", max_length=24)


class CentreIncidentUpdateIn(BaseModel):
    status: Literal["open", "acknowledged", "resolved"]


def _assert_own_centre(db: Session, ctx: AuthContext, requested_centre_id: int | None = None) -> Centre:
    assert ctx.user is not None and ctx.user.centre_id is not None
    if requested_centre_id is not None and requested_centre_id != ctx.user.centre_id:
        record_audit_log(
            db,
            action="centre_cross_tenant_denied",
            resource_type="centre",
            resource_id=requested_centre_id,
            actor_user=ctx.user,
            outcome="denied",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: a Centre Administrator cannot access another centre's resources.",
        )
    centre = db.get(Centre, ctx.user.centre_id)
    if centre is None:
        raise HTTPException(status_code=404, detail="Assigned centre record not found.")
    return centre


@router.get("/overview")
def centre_overview(
    centre_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    centre = _assert_own_centre(db, ctx, centre_id)

    pkgs = list(
        db.scalars(
            select(EncryptedPackage)
            .where(EncryptedPackage.centre_id == centre.id)
            .order_by(EncryptedPackage.id.desc())
        ).all()
    )
    inv_cnt = int(
        db.scalar(select(func.count(Invigilator.id)).where(Invigilator.centre_id == centre.id)) or 0
    )
    stu_cnt = int(db.scalar(select(func.count(Student.id)).where(Student.centre_id == centre.id)) or 0)
    dev_cnt = int(
        db.scalar(select(func.count(CentreDevice.id)).where(CentreDevice.centre_id == centre.id)) or 0
    )
    sess_cnt = int(
        db.scalar(select(func.count(ExamSession.id)).where(ExamSession.centre_id == centre.id)) or 0
    )
    open_inc_cnt = int(
        db.scalar(
            select(func.count(Incident.id)).where(
                Incident.centre_id == centre.id, Incident.status != "resolved"
            )
        )
        or 0
    )

    latest_paper = db.scalar(
        select(Paper)
        .where(Paper.centre_id == centre.id)
        .order_by(Paper.id.desc())
        .limit(1)
    )
    assigned_paper_cnt = int(
        db.scalar(select(func.count(Paper.id)).where(Paper.centre_id == centre.id)) or 0
    )
    latest_req = (
        db.get(ReleaseRequest, latest_paper.release_request_id)
        if latest_paper is not None and latest_paper.release_request_id is not None
        else db.scalar(select(ReleaseRequest).order_by(ReleaseRequest.id.desc()).limit(1))
    )
    vault = (
        get_offline_vault_status(centre.code)
        if centre.connectivity_mode == "offline"
        else {"prestaged": False, "unlocked": False}
    )

    recent_logs = list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.centre_id == centre.id)
            .order_by(AuditLog.id.desc())
            .limit(10)
        ).all()
    )
    return {
        "centre": {
            "id": centre.id,
            "code": centre.code,
            "name": centre.name,
            "city": centre.city,
            "region": centre.region,
            "capacity": centre.capacity,
            "connectivity_mode": centre.connectivity_mode,
            "is_active": centre.is_active,
        },
        "metrics": {
            "invigilators": inv_cnt,
            "students": stu_cnt,
            "devices": dev_cnt,
            "sessions": sess_cnt,
            "packages": len(pkgs),
            "packages_verified": sum(
                1 for p in pkgs if p.signature_status == "verified" and p.integrity_status == "verified"
            ),
            "assigned_papers": assigned_paper_cnt,
            "open_incidents": open_inc_cnt,
        },
        "latest_paper": (
            {
                "paper_id": latest_paper.id,
                "paper_code": latest_paper.paper_code,
                "exam_id": latest_paper.exam_id,
                "job_id": latest_paper.job_id,
                "bank_version": latest_paper.bank_version,
                "lifecycle_status": latest_paper.lifecycle_status,
                "merkle_registry_id": latest_paper.merkle_registry_id,
                "merkle_leaf_hash": latest_paper.merkle_leaf_hash,
                "merkle_root": latest_paper.merkle_root,
                "release_request_id": latest_paper.release_request_id,
                "authorized_at": latest_paper.authorized_at.isoformat() if latest_paper.authorized_at else None,
                "released_at": latest_paper.released_at.isoformat() if latest_paper.released_at else None,
            }
            if latest_paper
            else None
        ),
        "release_status": {
            "latest_request_code": latest_req.request_code if latest_req else None,
            "latest_request_status": latest_req.status if latest_req else "none",
            "offline_prestaged": bool(vault.get("prestaged", False)),
            "offline_unlocked": bool(vault.get("unlocked", False)),
        },
        "notifications": [
            {
                "id": "centre-isolation",
                "title": f"Scoped to {centre.code} ({centre.connectivity_mode.upper()})",
                "detail": "All candidate, proctor, device, and package operations are isolated to your assigned centre.",
            }
        ],
        "recent_activity": [
            {
                "id": lg.id,
                "actor_username": lg.actor_username,
                "action": lg.action,
                "outcome": lg.outcome,
                "created_at": lg.created_at.isoformat(),
            }
            for lg in recent_logs
        ],
    }


@router.get("/papers", response_model=list[CentrePaperFeedItemOut])
def list_centre_papers(
    centre_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> list[CentrePaperFeedItemOut]:
    """Return ONLY papers assigned to the authenticated Centre Administrator's centre."""
    centre = _assert_own_centre(db, ctx, centre_id)
    rows = db.execute(
        select(Paper, Exam)
        .join(Exam, Paper.exam_id == Exam.id)
        .where(Paper.centre_id == centre.id)
        .order_by(Paper.id.desc())
        .limit(50)
    ).all()
    if not rows:
        return []

    paper_ids = [p.id for p, _ in rows]
    pkg_by_paper: dict[int, EncryptedPackage] = {}
    for pkg in db.scalars(
        select(EncryptedPackage)
        .where(EncryptedPackage.paper_id.in_(paper_ids))
        .order_by(EncryptedPackage.package_version.desc())
    ).all():
        pkg_by_paper.setdefault(pkg.paper_id, pkg)

    req_ids = list({p.release_request_id for p, _ in rows if p.release_request_id is not None})
    req_by_id: dict[int, ReleaseRequest] = {}
    if req_ids:
        for rr in db.scalars(select(ReleaseRequest).where(ReleaseRequest.id.in_(req_ids))).all():
            req_by_id[rr.id] = rr

    items: list[CentrePaperFeedItemOut] = []
    for p, ex in rows:
        pkg = pkg_by_paper.get(p.id)
        rr = req_by_id.get(p.release_request_id) if p.release_request_id else None
        items.append(
            CentrePaperFeedItemOut(
                paper_id=p.id,
                paper_code=p.paper_code,
                exam_id=ex.id,
                exam_code=ex.code,
                job_id=p.job_id,
                centre_id=centre.id,
                centre_code=centre.code,
                bank_version=p.bank_version,
                lifecycle_status=p.lifecycle_status,
                creator_username=p.creator_username,
                question_set_hash=p.question_set_hash,
                merkle_registry_id=p.merkle_registry_id,
                merkle_leaf_hash=p.merkle_leaf_hash,
                merkle_root=p.merkle_root,
                merkle_verified=bool(p.merkle_registry_id and p.merkle_leaf_hash and p.merkle_root),
                package_code=pkg.package_code if pkg else None,
                package_integrity_status=pkg.integrity_status if pkg else None,
                release_request_id=p.release_request_id,
                release_status=rr.status if rr else None,
                authorized_at=p.authorized_at,
                released_at=p.released_at,
                created_at=p.created_at,
            )
        )
    return items


@router.get("/invigilators")
def list_centre_invigilators(
    centre_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    centre = _assert_own_centre(db, ctx, centre_id)
    rows = db.execute(
        select(Invigilator, User)
        .join(User, Invigilator.user_id == User.id)
        .where(Invigilator.centre_id == centre.id)
        .order_by(Invigilator.id.asc())
    ).all()
    return [
        {
            "id": inv.id,
            "user_id": u.id,
            "username": u.username,
            "code": inv.code,
            "full_name": inv.full_name,
            "email": inv.email,
            "phone": inv.phone,
            "assigned_room": inv.assigned_room,
            "is_active": inv.is_active,
            "user_status": u.status,
            "centre_id": inv.centre_id,
        }
        for inv, u in rows
    ]


@router.post("/invigilators", status_code=status.HTTP_201_CREATED)
def create_centre_invigilator(
    payload: CentreCreateInvigilatorIn,
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    centre = _assert_own_centre(db, ctx, payload.centre_id)
    roles = ensure_roles_and_permissions(db)
    role = roles["INVIGILATOR"]

    user = User(
        username=payload.username.strip().lower(),
        email=str(payload.email).strip().lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role_id=role.id,
        role_code=role.code,
        status="active",
        is_active=True,
        centre_id=centre.id,
        created_by_user_id=ctx.user.id if ctx.user else None,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username or email already exists.") from exc

    inv = Invigilator(
        code=f"INV-{centre.code}-{secrets.token_hex(2).upper()}",
        user_id=user.id,
        centre_id=centre.id,
        full_name=user.full_name,
        email=user.email,
        phone=payload.phone,
        assigned_room=payload.assigned_room.strip() or "HALL-A",
        is_active=True,
    )
    db.add(inv)
    db.flush()
    record_audit_log(
        db,
        action="centre_invigilator_created",
        resource_type="invigilator",
        resource_id=inv.id,
        actor_user=ctx.user,
        centre_id=centre.id,
        outcome="success",
        details={"username": user.username, "room": inv.assigned_room},
    )
    db.commit()
    return {
        "id": inv.id,
        "user_id": user.id,
        "username": user.username,
        "code": inv.code,
        "full_name": inv.full_name,
        "email": inv.email,
        "phone": inv.phone,
        "assigned_room": inv.assigned_room,
        "is_active": inv.is_active,
        "user_status": user.status,
        "centre_id": inv.centre_id,
    }


@router.post("/invigilators/{invigilator_id}/{action_name}")
def toggle_centre_invigilator(
    invigilator_id: int,
    action_name: Literal["activate", "suspend"],
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    centre = _assert_own_centre(db, ctx)
    inv = db.get(Invigilator, invigilator_id)
    if inv is None:
        raise HTTPException(status_code=404, detail="Invigilator not found.")
    if inv.centre_id != centre.id:
        raise HTTPException(status_code=403, detail="Cannot manage invigilator outside your centre.")
    user = db.get(User, inv.user_id)
    assert user is not None
    active = action_name == "activate"
    inv.is_active = active
    user.is_active = active
    user.status = "active" if active else "suspended"
    if not active:
        revoke_all_user_sessions(db, user.id)
    record_audit_log(
        db,
        action=f"centre_invigilator_{action_name}",
        resource_type="invigilator",
        resource_id=inv.id,
        actor_user=ctx.user,
        centre_id=centre.id,
        outcome="success",
    )
    db.commit()
    return {"id": inv.id, "is_active": inv.is_active, "user_status": user.status}


@router.get("/students")
def list_centre_students(
    centre_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    centre = _assert_own_centre(db, ctx, centre_id)
    rows = db.execute(
        select(Student, User)
        .join(User, Student.user_id == User.id)
        .where(Student.centre_id == centre.id)
        .order_by(Student.id.asc())
    ).all()
    return [
        {
            "id": st.id,
            "user_id": u.id,
            "username": u.username,
            "candidate_code": st.candidate_code,
            "roll_number": st.roll_number,
            "full_name": st.full_name,
            "email": st.email,
            "is_active": st.is_active,
            "user_status": u.status,
            "centre_id": st.centre_id,
        }
        for st, u in rows
    ]


@router.post("/students", status_code=status.HTTP_201_CREATED)
def create_centre_student(
    payload: CentreCreateStudentIn,
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    centre = _assert_own_centre(db, ctx, payload.centre_id)
    roles = ensure_roles_and_permissions(db)
    role = roles["STUDENT"]

    user = User(
        username=payload.username.strip().lower(),
        email=str(payload.email).strip().lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role_id=role.id,
        role_code=role.code,
        status="active",
        is_active=True,
        centre_id=centre.id,
        created_by_user_id=ctx.user.id if ctx.user else None,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Student username or email already exists.") from exc

    c_code = payload.candidate_code or f"CAND-{centre.code.replace('CTR-', '')}-{secrets.token_hex(2).upper()}"
    roll = payload.roll_number or f"2026{centre.id:03d}{user.id:03d}"
    st = Student(
        candidate_code=c_code,
        roll_number=roll,
        user_id=user.id,
        centre_id=centre.id,
        full_name=user.full_name,
        email=user.email,
        is_active=True,
    )
    db.add(st)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Candidate code or roll number already exists.") from exc

    record_audit_log(
        db,
        action="centre_student_created",
        resource_type="student",
        resource_id=st.id,
        actor_user=ctx.user,
        centre_id=centre.id,
        outcome="success",
    )
    db.commit()
    return {
        "id": st.id,
        "user_id": user.id,
        "username": user.username,
        "candidate_code": st.candidate_code,
        "roll_number": st.roll_number,
        "full_name": st.full_name,
        "email": st.email,
        "is_active": st.is_active,
        "user_status": user.status,
        "centre_id": st.centre_id,
    }


@router.get("/sessions")
def list_centre_sessions(
    centre_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    centre = _assert_own_centre(db, ctx, centre_id)
    sessions = list(
        db.scalars(
            select(ExamSession)
            .where(ExamSession.centre_id == centre.id)
            .order_by(ExamSession.id.desc())
        ).all()
    )
    out = []
    for s in sessions:
        assigned_cnt = int(
            db.scalar(
                select(func.count(ExaminationAssignment.id)).where(
                    ExaminationAssignment.session_id == s.id
                )
            )
            or 0
        )
        inv = db.get(Invigilator, s.invigilator_id) if s.invigilator_id else None
        out.append(
            {
                "id": s.id,
                "session_code": s.session_code,
                "exam_id": s.exam_id,
                "paper_id": s.paper_id,
                "invigilator_id": s.invigilator_id,
                "invigilator_name": inv.full_name if inv else None,
                "title": s.title,
                "room_code": s.room_code,
                "duration_minutes": s.duration_minutes,
                "status": s.status,
                "scheduled_start": s.scheduled_start.isoformat(),
                "scheduled_end": s.scheduled_end.isoformat(),
                "assigned_students": assigned_cnt,
            }
        )
    return out


@router.get("/exams")
def list_available_exams_for_centre(
    _ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    exams = list(db.scalars(select(Exam).order_by(Exam.id.asc())).all())
    return [{"id": e.id, "code": e.code, "title": e.title} for e in exams]


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
def create_centre_session(
    payload: CentreCreateSessionIn,
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    centre = _assert_own_centre(db, ctx)
    exam = db.get(Exam, payload.exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail="Examination not found.")
    if payload.invigilator_id is not None:
        inv = db.get(Invigilator, payload.invigilator_id)
        if inv is None or inv.centre_id != centre.id:
            raise HTTPException(status_code=403, detail="Invigilator does not belong to your centre.")

    paper = db.scalar(
        select(Paper)
        .where(Paper.exam_id == exam.id, Paper.centre_id == centre.id)
        .order_by(Paper.id.desc())
        .limit(1)
    )
    from app.services.lockdown_service import ensure_paper_version_record, record_lockdown_rejection_audit

    if centre.quarantined:
        reason = f"Centre {centre.code} is quarantined under Ghost Lockdown and cannot start new sessions."
        record_lockdown_rejection_audit(
            db,
            action="lockdown_blocked_centre_session",
            centre=centre,
            paper=paper,
            pv=None,
            actor_user=ctx.user,
            reason=reason,
            resource_type="centre",
            resource_id=centre.code,
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)

    if paper is not None:
        pv = ensure_paper_version_record(db, paper, version_number=paper.current_version or 1)
        if pv.status in ("flagged", "revoked", "superseded"):
            reason = f"Paper version {pv.version_code} is '{pv.status}' and cannot start a new examination session."
            record_lockdown_rejection_audit(
                db,
                action="lockdown_blocked_centre_session",
                centre=centre,
                paper=paper,
                pv=pv,
                actor_user=ctx.user,
                reason=reason,
            )
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)

    now = datetime.now(timezone.utc)
    sess = ExamSession(
        session_code=f"SESS-{centre.code}-{secrets.token_hex(2).upper()}",
        exam_id=exam.id,
        centre_id=centre.id,
        paper_id=paper.id if paper else None,
        invigilator_id=payload.invigilator_id,
        title=payload.title.strip(),
        room_code=payload.room_code.strip(),
        scheduled_start=now,
        scheduled_end=now + timedelta(minutes=payload.duration_minutes),
        duration_minutes=payload.duration_minutes,
        status="live",
        instructions=payload.instructions.strip(),
    )
    db.add(sess)
    db.flush()
    record_audit_log(
        db,
        action="centre_session_created",
        resource_type="exam_session",
        resource_id=sess.id,
        actor_user=ctx.user,
        centre_id=centre.id,
        outcome="success",
    )
    db.commit()
    return {
        "id": sess.id,
        "session_code": sess.session_code,
        "title": sess.title,
        "room_code": sess.room_code,
        "status": sess.status,
    }


@router.post("/sessions/{session_id}/assign", status_code=status.HTTP_201_CREATED)
def assign_student_to_session(
    session_id: int,
    payload: CentreAssignStudentIn,
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    centre = _assert_own_centre(db, ctx)
    sess = db.get(ExamSession, session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    if sess.centre_id != centre.id:
        raise HTTPException(status_code=403, detail="Session belongs to another centre.")
    from app.services.lockdown_service import ensure_paper_version_record, record_lockdown_rejection_audit

    if centre.quarantined or sess.status == "locked":
        reason = f"Session {sess.session_code} is locked or centre {centre.code} is under Ghost Lockdown quarantine."
        record_lockdown_rejection_audit(
            db,
            action="lockdown_blocked_session_assignment",
            centre=centre,
            paper=db.get(Paper, sess.paper_id) if sess.paper_id else None,
            pv=None,
            actor_user=ctx.user,
            reason=reason,
            resource_type="exam_session",
            resource_id=sess.session_code,
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)
    if sess.paper_id is not None:
        sess_paper = db.get(Paper, sess.paper_id)
        if sess_paper is not None:
            pv = ensure_paper_version_record(db, sess_paper, version_number=sess_paper.current_version or 1)
            if pv.status in ("flagged", "revoked", "superseded"):
                reason = f"Paper version {pv.version_code} is '{pv.status}' and cannot accept new candidate assignments."
                record_lockdown_rejection_audit(
                    db,
                    action="lockdown_blocked_session_assignment",
                    centre=centre,
                    paper=sess_paper,
                    pv=pv,
                    actor_user=ctx.user,
                    reason=reason,
                )
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)
    stu = db.get(Student, payload.student_id)
    if stu is None:
        raise HTTPException(status_code=404, detail="Student not found.")
    if stu.centre_id != centre.id:
        raise HTTPException(status_code=403, detail="Student belongs to another centre.")

    assign = ExaminationAssignment(
        exam_id=sess.exam_id,
        session_id=sess.id,
        centre_id=centre.id,
        student_id=stu.id,
        paper_id=sess.paper_id,
        seat_number=payload.seat_number.strip(),
    )
    db.add(assign)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Student is already assigned to this session.") from exc
    return {"id": assign.id, "session_id": sess.id, "student_id": stu.id, "seat_number": assign.seat_number}


@router.get("/devices")
def list_centre_devices(
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    centre = _assert_own_centre(db, ctx)
    devices = list(
        db.scalars(
            select(CentreDevice).where(CentreDevice.centre_id == centre.id).order_by(CentreDevice.id.asc())
        ).all()
    )
    return [
        {
            "id": d.id,
            "device_code": d.device_code,
            "device_type": d.device_type,
            "hostname": d.hostname,
            "ip_address": d.ip_address,
            "status": d.status,
            "last_heartbeat_at": d.last_heartbeat_at.isoformat(),
        }
        for d in devices
    ]


@router.post("/devices", status_code=status.HTTP_201_CREATED)
def register_centre_device(
    payload: CentreCreateDeviceIn,
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    centre = _assert_own_centre(db, ctx)
    dev = CentreDevice(
        centre_id=centre.id,
        device_code=payload.device_code.strip().upper(),
        device_type=payload.device_type,
        hostname=payload.hostname.strip(),
        ip_address=payload.ip_address.strip(),
        status="online",
    )
    db.add(dev)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Device code already registered.") from exc
    record_audit_log(
        db,
        action="centre_device_registered",
        resource_type="centre_device",
        resource_id=dev.id,
        actor_user=ctx.user,
        centre_id=centre.id,
        outcome="success",
    )
    db.commit()
    return {
        "id": dev.id,
        "device_code": dev.device_code,
        "device_type": dev.device_type,
        "hostname": dev.hostname,
        "ip_address": dev.ip_address,
        "status": dev.status,
    }


@router.get("/packages")
def list_centre_packages(
    centre_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    centre = _assert_own_centre(db, ctx, centre_id)
    rows = list(
        db.scalars(
            select(EncryptedPackage)
            .where(EncryptedPackage.centre_id == centre.id)
            .order_by(EncryptedPackage.id.desc())
        ).all()
    )
    return [
        {
            "id": p.id,
            "package_code": p.package_code,
            "package_version": p.package_version,
            "exam_id": p.exam_id,
            "paper_id": p.paper_id,
            "encryption_status": p.encryption_status,
            "signature_status": p.signature_status,
            "integrity_status": p.integrity_status,
            "release_status": p.release_status,
            "package_hash": p.package_hash,
            "signing_key_id": p.signing_key_id,
            "last_verified_at": p.last_verified_at.isoformat() if p.last_verified_at else None,
            "created_at": p.created_at.isoformat(),
        }
        for p in rows
    ]


@router.post("/packages/{package_id}/verify")
def verify_centre_package(
    package_id: int,
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    centre = _assert_own_centre(db, ctx)
    pkg = db.get(EncryptedPackage, package_id)
    if pkg is None:
        raise HTTPException(status_code=404, detail="Encrypted package not found.")
    if pkg.centre_id != centre.id:
        record_audit_log(
            db,
            action="centre_cross_package_verify_denied",
            resource_type="encrypted_package",
            resource_id=package_id,
            actor_user=ctx.user,
            centre_id=centre.id,
            outcome="denied",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: cannot verify another centre's encrypted package.",
        )

    result, updated_pkg = verify_package_by_id(db, package_id)
    record_audit_log(
        db,
        action="centre_package_verified",
        resource_type="encrypted_package",
        resource_id=package_id,
        actor_user=ctx.user,
        centre_id=centre.id,
        outcome="success" if result.is_valid else "error",
        commit=True,
    )
    return {
        "package_id": updated_pkg.id,
        "package_code": updated_pkg.package_code,
        "is_valid": result.is_valid,
        "signature_valid": result.signature_valid,
        "package_hash_valid": result.package_hash_valid,
        "failure_reasons": result.failure_reasons,
    }


@router.get("/sync")
def get_centre_sync_status(
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    centre = _assert_own_centre(db, ctx)
    vault = (
        get_offline_vault_status(centre.code)
        if centre.connectivity_mode == "offline"
        else {"prestaged": False, "unlocked": False}
    )
    last_ev = db.scalar(
        select(CentreReleaseEvent)
        .where(CentreReleaseEvent.centre_id == centre.id)
        .order_by(CentreReleaseEvent.id.desc())
        .limit(1)
    )
    return {
        "centre_code": centre.code,
        "connectivity_mode": centre.connectivity_mode,
        "offline_prestaged": bool(vault.get("prestaged", False)),
        "offline_unlocked": bool(vault.get("unlocked", False)),
        "last_sync_event": last_ev.event_type if last_ev else None,
        "last_sync_at": last_ev.created_at.isoformat() if last_ev else None,
    }


@router.post("/sync")
def trigger_centre_sync_heartbeat(
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    centre = _assert_own_centre(db, ctx)
    devices = list(db.scalars(select(CentreDevice).where(CentreDevice.centre_id == centre.id)).all())
    now = datetime.now(timezone.utc)
    for d in devices:
        if d.status != "maintenance":
            d.last_heartbeat_at = now
    record_audit_log(
        db,
        action="centre_sync_heartbeat",
        resource_type="centre",
        resource_id=centre.id,
        actor_user=ctx.user,
        centre_id=centre.id,
        outcome="success",
        details={"devices_refreshed": len(devices)},
    )
    db.commit()
    return {"synced_at": now.isoformat(), "devices_refreshed": len(devices)}


@router.get("/incidents")
def list_centre_incidents(
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    centre = _assert_own_centre(db, ctx)
    rows = list(
        db.scalars(
            select(Incident).where(Incident.centre_id == centre.id).order_by(Incident.id.desc())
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


@router.patch("/incidents/{incident_id}")
def update_centre_incident_status(
    incident_id: int,
    payload: CentreIncidentUpdateIn,
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    centre = _assert_own_centre(db, ctx)
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    if inc.centre_id != centre.id:
        raise HTTPException(status_code=403, detail="Cannot modify incident belonging to another centre.")
    inc.status = payload.status
    if payload.status == "resolved":
        inc.resolved_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": inc.id, "status": inc.status}


@router.get("/audit")
def list_centre_audit_logs(
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    centre = _assert_own_centre(db, ctx)
    logs = list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.centre_id == centre.id)
            .order_by(AuditLog.id.desc())
            .limit(100)
        ).all()
    )
    return [
        {
            "id": lg.id,
            "actor_username": lg.actor_username,
            "actor_role": lg.actor_role,
            "action": lg.action,
            "resource_type": lg.resource_type,
            "outcome": lg.outcome,
            "created_at": lg.created_at.isoformat(),
        }
        for lg in logs
    ]


@router.get("/sentinel/status")
def get_own_centre_sentinel_status(
    centre_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    centre = _assert_own_centre(db, ctx, centre_id)
    return get_centre_sentinel_status(db, centre_id=centre.id)


@router.get("/sentinel/events")
def list_own_centre_sentinel_events(
    centre_id: int | None = Query(default=None),
    severity: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    centre = _assert_own_centre(db, ctx, centre_id)
    return list_security_events(
        db,
        centre_id=centre.id,
        severity=severity,
        page=page,
        page_size=page_size,
    )


class CentreRegenerationAckIn(BaseModel):
    device_uid: str = Field(min_length=3, max_length=64)
    observed_package_hash: str = Field(min_length=64, max_length=64)
    nonce: str = Field(min_length=8, max_length=128)
    ack_signature_b64: str = Field(min_length=16, max_length=512)


@router.get("/sentinel/regeneration")
def list_own_centre_regeneration_jobs(
    centre_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """
    Centre Administrator view of replacement paper jobs scoped strictly to their own centre.
    Exposes sanitized status, hashes, trustee quorum progress, and offline contingency guidance —
    never question content or decryption secrets.
    """
    from app.services.regeneration_service import list_regeneration_jobs

    centre = _assert_own_centre(db, ctx, centre_id)
    return list_regeneration_jobs(db, centre_id=centre.id)


@router.post("/sentinel/regeneration/{job_id}/deliver")
def deliver_own_centre_regeneration(
    job_id: int,
    centre_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.services.regeneration_service import deliver_replacement_package

    centre = _assert_own_centre(db, ctx, centre_id)
    return deliver_replacement_package(
        db,
        job_id=job_id,
        requesting_centre_id=centre.id,
        allow_offline_bundle_export_only=(centre.connectivity_mode == "offline"),
        actor_user=ctx.user,
        actor_username=ctx.user.username if ctx.user else centre.code,
    )


@router.post("/sentinel/regeneration/{job_id}/acknowledge")
def acknowledge_own_centre_regeneration(
    job_id: int,
    payload: CentreRegenerationAckIn,
    centre_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.services.regeneration_service import verify_and_acknowledge_replacement

    centre = _assert_own_centre(db, ctx, centre_id)
    return verify_and_acknowledge_replacement(
        db,
        job_id=job_id,
        acting_centre_id=centre.id,
        device_uid=payload.device_uid,
        observed_package_hash=payload.observed_package_hash,
        nonce=payload.nonce,
        ack_signature_b64=payload.ack_signature_b64,
        actor_user=ctx.user,
        actor_username=ctx.user.username if ctx.user else centre.code,
    )


class CentreCapsuleAckIn(BaseModel):
    device_uid: str | None = Field(default=None, max_length=64)


@router.get("/capsules")
def list_own_centre_capsules(
    exam_id: int | None = Query(default=None),
    centre_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.services.sms_capsule import list_sms_capsules

    centre = _assert_own_centre(db, ctx, centre_id)
    target_exam_id = exam_id
    if target_exam_id is None:
        exam = db.scalar(select(Exam).order_by(Exam.id.asc()).limit(1))
        if exam is None:
            return {"centre_id": centre.id, "centre_code": centre.code, "capsules": []}
        target_exam_id = exam.id
    rows = list_sms_capsules(db, exam_id=target_exam_id, centre_id=centre.id)
    return {"centre_id": centre.id, "centre_code": centre.code, "exam_id": target_exam_id, "capsules": rows}


@router.post("/capsules/{capsule_id}/acknowledge")
def acknowledge_own_centre_capsule(
    capsule_id: int,
    payload: CentreCapsuleAckIn,
    centre_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.models import SmsReleaseCapsule
    from app.services.sms_capsule import CapsuleValidationError, acknowledge_sms_capsule

    centre = _assert_own_centre(db, ctx, centre_id)
    cap = db.get(SmsReleaseCapsule, capsule_id)
    if cap is None:
        raise HTTPException(status_code=404, detail="SMS release capsule not found.")
    if cap.centre_id != centre.id:
        record_audit_log(
            db,
            action="centre_cross_tenant_capsule_ack_denied",
            resource_type="sms_release_capsule",
            resource_id=str(capsule_id),
            actor_user=ctx.user,
            actor_role="CENTRE_ADMIN",
            centre_id=centre.id,
            outcome="denied",
        )
        db.commit()
        raise HTTPException(status_code=403, detail="Cross-centre capsule acknowledgement denied.")
    try:
        return acknowledge_sms_capsule(
            db,
            capsule_id=capsule_id,
            device_uid=payload.device_uid,
            actor_user=ctx.user,
            actor_username=ctx.user.username if ctx.user else centre.code,
        )
    except CapsuleValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# --- Stage 7: Duress PIN & Two-Person Local Unlock Co-Signing ---


class CentreDuressPinIn(BaseModel):
    duress_pin: str = Field(min_length=6, max_length=64)


class CentreCosignInitiateIn(BaseModel):
    exam_id: int
    paper_id: int
    paper_version: int = 1
    pin_or_password: str = Field(min_length=4, max_length=128)
    ttl_seconds: int = Field(default=900, ge=60, le=3600)


@router.post("/security/duress-pin")
def configure_centre_duress_pin(
    payload: CentreDuressPinIn,
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.services.duress_cosign import set_user_duress_pin

    if ctx.user is None:
        raise HTTPException(status_code=401, detail="Authenticated CENTRE_ADMIN user required.")
    return set_user_duress_pin(db, user=ctx.user, duress_pin=payload.duress_pin)


@router.get("/unlock-cosign/status")
def get_centre_cosign_status(
    centre_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    from app.services.duress_cosign import list_centre_cosign_sessions

    centre = _assert_own_centre(db, ctx, centre_id)
    return list_centre_cosign_sessions(db, centre_id=centre.id)


@router.post("/unlock-cosign/initiate", status_code=status.HTTP_201_CREATED)
def initiate_centre_unlock_cosign(
    payload: CentreCosignInitiateIn,
    centre_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.services.duress_cosign import initiate_cosign_unlock

    centre = _assert_own_centre(db, ctx, centre_id)
    if ctx.user is None:
        raise HTTPException(status_code=401, detail="Authenticated CENTRE_ADMIN user required.")
    return initiate_cosign_unlock(
        db,
        centre_admin_user=ctx.user,
        centre_id=centre.id,
        exam_id=payload.exam_id,
        paper_id=payload.paper_id,
        paper_version=payload.paper_version,
        pin_or_password=payload.pin_or_password,
        ttl_seconds=payload.ttl_seconds,
    )


class EmergencyLockIn(BaseModel):
    reason: str = Field(min_length=8, max_length=300)


@router.get("/readiness")
def centre_exam_readiness(
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Per-session readiness checklist plus examination history for the admin's own centre."""
    centre = _assert_own_centre(db, ctx, None)
    sessions = list(
        db.scalars(
            select(ExamSession).where(ExamSession.centre_id == centre.id).order_by(ExamSession.scheduled_start.desc())
        ).all()
    )
    active_devices = int(
        db.scalar(select(func.count(CentreDevice.id)).where(CentreDevice.centre_id == centre.id)) or 0
    )
    active: list[dict[str, Any]] = []
    history: list[dict[str, Any]] = []
    for s in sessions:
        assignments = list(
            db.scalars(select(ExaminationAssignment).where(ExaminationAssignment.session_id == s.id)).all()
        )
        paper = db.get(Paper, s.paper_id) if s.paper_id is not None else None
        if paper is None:
            paper = db.scalar(
                select(Paper)
                .where(Paper.exam_id == s.exam_id, Paper.centre_id == s.centre_id)
                .order_by(Paper.id.desc())
                .limit(1)
            )
        sub: dict[str, int] = {}
        for a in assignments:
            sub[a.submission_status] = sub.get(a.submission_status, 0) + 1
        open_incidents = int(
            db.scalar(
                select(func.count(Incident.id)).where(Incident.session_id == s.id, Incident.status != "resolved")
            )
            or 0
        )
        checks = {
            "invigilator_assigned": s.invigilator_id is not None,
            "candidates_assigned": len(assignments) > 0,
            "paper_assigned": paper is not None,
            "paper_authorized": bool(paper and paper.lifecycle_status in ("AUTHORIZED", "RELEASED")),
            "centre_not_quarantined": not bool(getattr(centre, "quarantined", False)),
            "devices_registered": active_devices > 0,
        }
        row = {
            "id": s.id,
            "session_code": s.session_code,
            "title": s.title,
            "room_code": s.room_code,
            "status": s.status,
            "scheduled_start": s.scheduled_start.isoformat(),
            "scheduled_end": s.scheduled_end.isoformat(),
            "paper_code": paper.paper_code if paper else None,
            "paper_lifecycle_status": paper.lifecycle_status if paper else "UNASSIGNED",
            "candidates": len(assignments),
            "present": sum(1 for a in assignments if a.attendance_status == "present"),
            "submissions": sub,
            "open_incidents": open_incidents,
            "checks": checks,
            "ready": all(checks.values()),
        }
        (history if s.status in ("completed", "locked") else active).append(row)
    return {
        "centre_id": centre.id,
        "centre_code": centre.code if hasattr(centre, "code") else None,
        "registered_devices": active_devices,
        "active_sessions": active,
        "history": history,
    }


@router.post("/sessions/{session_id}/emergency-lock")
def emergency_lock_session(
    session_id: int,
    payload: EmergencyLockIn,
    ctx: AuthContext = Depends(require_centre_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Emergency stop: locks a session in the admin's own centre (students cannot save/submit)."""
    centre = _assert_own_centre(db, ctx, None)
    sess = db.get(ExamSession, session_id)
    if sess is None or sess.centre_id != centre.id:
        raise HTTPException(status_code=404, detail="Session not found in your centre.")
    if sess.status in ("completed", "locked"):
        raise HTTPException(status_code=409, detail=f"Session is already {sess.status}.")
    previous = sess.status
    sess.status = "locked"
    record_audit_log(
        db,
        action="centre_session_emergency_lock",
        resource_type="exam_session",
        resource_id=sess.id,
        actor_user=ctx.user,
        centre_id=centre.id,
        outcome="success",
        details={"from": previous, "reason": payload.reason},
    )
    db.commit()
    return {"session_id": sess.id, "status": sess.status, "previous_status": previous}
