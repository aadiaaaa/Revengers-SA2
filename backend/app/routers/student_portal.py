from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_student_ctx
from app.database import get_db
from app.models import (
    AuditLog,
    Centre,
    Exam,
    ExaminationAssignment,
    ExamSession,
    Paper,
    PaperQuestion,
    Question,
    ReleaseRequest,
)
from app.services.rbac_service import record_audit_log
from app.services.results_service import (
    get_student_published_result_detail,
    list_student_published_results,
)

router = APIRouter(prefix="/api/student", tags=["student-portal"])

StudentExamState = Literal[
    "ASSIGNED",
    "AWAITING_AUTHORIZATION",
    "AUTHORIZED",
    "READY",
    "IN_PROGRESS",
    "SUBMITTED",
    "EXPIRED",
]


class SaveAnswersIn(BaseModel):
    responses: dict[str, Literal["A", "B", "C", "D"]] = Field(default_factory=dict)
    question_timings: dict[str, float] = Field(default_factory=dict)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _get_student_assignment(
    db: Session,
    ctx: AuthContext,
    assignment_id: int | None = None,
) -> tuple[ExaminationAssignment, ExamSession, Exam, Centre]:
    assert ctx.student is not None
    if assignment_id is not None:
        assign = db.get(ExaminationAssignment, assignment_id)
        if assign is None:
            raise HTTPException(status_code=404, detail="Examination assignment not found.")
        if assign.student_id != ctx.student.id:
            record_audit_log(
                db,
                action="student_cross_candidate_denied",
                resource_type="examination_assignment",
                resource_id=assignment_id,
                actor_user=ctx.user,
                centre_id=ctx.student.centre_id,
                outcome="denied",
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: candidates may only access their own assigned examination.",
            )
    else:
        assign = db.scalar(
            select(ExaminationAssignment)
            .where(ExaminationAssignment.student_id == ctx.student.id)
            .order_by(ExaminationAssignment.id.desc())
            .limit(1)
        )
        if assign is None:
            raise HTTPException(status_code=404, detail="No examination is currently assigned to your account.")

    sess = db.get(ExamSession, assign.session_id)
    exam = db.get(Exam, assign.exam_id)
    centre = db.get(Centre, assign.centre_id)
    assert sess is not None and exam is not None and centre is not None

    # Dynamically bind centre's latest generated paper only while attempt has not started or finalized
    if assign.submission_status == "not_started" and assign.started_at is None:
        latest_paper = db.scalar(
            select(Paper)
            .where(Paper.exam_id == exam.id, Paper.centre_id == centre.id)
            .order_by(Paper.id.desc())
            .limit(1)
        )
        if latest_paper is not None and assign.paper_id != latest_paper.id:
            assign.paper_id = latest_paper.id
            sess.paper_id = latest_paper.id
            db.commit()

    return assign, sess, exam, centre


def _resolve_state(
    db: Session,
    ctx: AuthContext,
    assign: ExaminationAssignment,
    sess: ExamSession,
    exam: Exam,
    centre: Centre,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """
    Compute the authoritative server-side examination state and enforce automatic
    server-side expiry transitions cleanly.
    """
    now_dt = now or _utc_now()
    paper = db.get(Paper, assign.paper_id) if assign.paper_id is not None else None
    rel_req = (
        db.get(ReleaseRequest, paper.release_request_id)
        if paper is not None and paper.release_request_id is not None
        else None
    )

    # Scheduled start window combines session start and release window start
    sched_start = _as_utc(sess.scheduled_start)
    sched_end = _as_utc(sess.scheduled_end)
    effective_start = sched_start
    if rel_req is not None:
        req_start = _as_utc(rel_req.window_start)
        if req_start > effective_start:
            effective_start = req_start

    # Finalized states take precedence
    if assign.submission_status == "submitted":
        return {
            "exam_state": "SUBMITTED",
            "paper": paper,
            "release_request": rel_req,
            "effective_start": effective_start,
            "remaining_seconds": 0,
            "can_start": False,
            "now": now_dt,
        }

    # Determine attempt deadline if started
    attempt_deadline: datetime | None = None
    if assign.expires_at is not None:
        attempt_deadline = _as_utc(assign.expires_at)
    elif assign.started_at is not None:
        attempt_deadline = _as_utc(assign.started_at) + timedelta(minutes=sess.duration_minutes)

    expired_by_attempt = (
        assign.submission_status == "in_progress"
        and attempt_deadline is not None
        and now_dt >= attempt_deadline
    )
    expired_by_window = assign.submission_status == "not_started" and now_dt >= sched_end
    if assign.submission_status == "expired" or expired_by_attempt or expired_by_window:
        if assign.submission_status != "expired":
            final_ts = attempt_deadline if expired_by_attempt and attempt_deadline is not None else now_dt
            assign.submission_status = "expired"
            assign.expired_at = assign.expired_at or final_ts
            assign.submitted_at = assign.submitted_at or final_ts
            record_audit_log(
                db,
                action="student_exam_expired",
                resource_type="examination_assignment",
                resource_id=assign.id,
                actor_user=ctx.user,
                centre_id=centre.id,
                outcome="success",
                details={
                    "exam_code": exam.code,
                    "expired_reason": "timer_elapsed" if expired_by_attempt else "session_window_closed",
                    "answered_count": len(assign.responses_json or {}),
                },
            )
            db.commit()
            db.refresh(assign)
        return {
            "exam_state": "EXPIRED",
            "paper": paper,
            "release_request": rel_req,
            "effective_start": effective_start,
            "remaining_seconds": 0,
            "can_start": False,
            "now": now_dt,
        }

    # Verify cryptographic release authorization & authoritative paper version containment boundary
    from app.services.lockdown_service import evaluate_paper_submission_boundary

    release_valid = (
        paper is not None
        and paper.lifecycle_status in ("AUTHORIZED", "RELEASED")
        and (rel_req is None or rel_req.status == "authorized")
    )
    version_ok, lockdown_reason, lockdown_pv = evaluate_paper_submission_boundary(
        db,
        centre=centre,
        paper=paper,
    )
    lockdown_blocked = release_valid and not version_ok
    if lockdown_blocked:
        release_valid = False

    if assign.submission_status == "in_progress" and assign.started_at is not None:
        if not release_valid:
            # Emergency revocation / Lockdown containment blocks ongoing access
            return {
                "exam_state": "AWAITING_AUTHORIZATION",
                "paper": paper,
                "paper_version": lockdown_pv,
                "release_request": rel_req,
                "effective_start": effective_start,
                "remaining_seconds": 0,
                "can_start": False,
                "lockdown_blocked": lockdown_blocked,
                "lockdown_reason": lockdown_reason,
                "now": now_dt,
            }
        rem_sec = max(0, int((attempt_deadline - now_dt).total_seconds())) if attempt_deadline else 0
        return {
            "exam_state": "IN_PROGRESS",
            "paper": paper,
            "paper_version": lockdown_pv,
            "release_request": rel_req,
            "effective_start": effective_start,
            "remaining_seconds": rem_sec,
            "can_start": False,
            "lockdown_blocked": False,
            "lockdown_reason": None,
            "now": now_dt,
        }

    # Not yet started: resolve pre-start lifecycle strictly
    if paper is None or paper.lifecycle_status in ("GENERATED", "MERKLE_REGISTERED"):
        state: StudentExamState = "ASSIGNED"
    elif not release_valid:
        state = "AWAITING_AUTHORIZATION"
    elif sess.status not in ("live", "scheduled") or now_dt < effective_start:
        state = "AUTHORIZED"
    else:
        state = "READY"

    return {
        "exam_state": state,
        "paper": paper,
        "paper_version": lockdown_pv,
        "release_request": rel_req,
        "effective_start": effective_start,
        "remaining_seconds": None,
        "can_start": state == "READY",
        "lockdown_blocked": lockdown_blocked,
        "lockdown_reason": lockdown_reason,
        "now": now_dt,
    }


@router.get("/overview")
def student_overview(
    ctx: AuthContext = Depends(require_student_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    assert ctx.student is not None
    centre = db.get(Centre, ctx.student.centre_id)
    assert centre is not None

    assign = db.scalar(
        select(ExaminationAssignment)
        .where(ExaminationAssignment.student_id == ctx.student.id)
        .order_by(ExaminationAssignment.id.desc())
        .limit(1)
    )

    assignment_out: dict[str, Any] | None = None
    if assign is not None:
        # Refresh dynamic link before computing state
        assign, sess, exam, centre = _get_student_assignment(db, ctx, assignment_id=assign.id)
        info = _resolve_state(db, ctx, assign, sess, exam, centre)
        exam_state: StudentExamState = info["exam_state"]
        now_dt: datetime = info["now"]
        effective_start: datetime = info["effective_start"]

        if exam_state in ("ASSIGNED", "AWAITING_AUTHORIZATION", "AUTHORIZED"):
            title_msg = "Examination Not Yet Available"
            detail_msg = (
                "Your examination has been assigned. The question paper will become accessible "
                "once the examination is authorized and ready to begin."
            )
        elif exam_state == "READY":
            title_msg = "Examination Ready to Begin"
            detail_msg = (
                "Authorization checks have passed and the session window is open. "
                "Click Start Examination when you are ready to begin your timed session."
            )
        elif exam_state == "IN_PROGRESS":
            title_msg = "Examination In Progress"
            detail_msg = "Your timed examination session is active on the server."
        elif exam_state == "SUBMITTED":
            title_msg = "Examination Submitted"
            detail_msg = "Your final responses have been persisted and locked."
        else:
            title_msg = "Examination Expired"
            detail_msg = "The examination timer or schedule window ended and responses are finalized."

        assignment_out = {
            "assignment_id": assign.id,
            "exam_code": exam.code,
            "exam_title": exam.title,
            "session_code": sess.session_code,
            "room_code": sess.room_code,
            "seat_number": assign.seat_number,
            "scheduled_start": effective_start.isoformat(),
            "duration_minutes": sess.duration_minutes,
            "exam_state": exam_state,
            "submission_status": assign.submission_status,
            "can_start": bool(info["can_start"]),
            "exam_unlocked": exam_state == "IN_PROGRESS",
            "availability_title": title_msg,
            "availability_message": detail_msg,
            # Strictly null / omitted before IN_PROGRESS so pre-start UI cannot expose or leak timer/counts
            "remaining_seconds": info["remaining_seconds"],
            "started_at": assign.started_at.isoformat() if assign.started_at else None,
            "expires_at": assign.expires_at.isoformat() if assign.expires_at else None,
            "submitted_at": assign.submitted_at.isoformat() if assign.submitted_at else None,
            "expired_at": assign.expired_at.isoformat() if assign.expired_at else None,
            "server_time": now_dt.isoformat(),
            **(
                {
                    "answered_count": len(assign.responses_json or {}),
                    "total_questions": exam.total_questions,
                }
                if exam_state in ("IN_PROGRESS", "SUBMITTED", "EXPIRED")
                else {}
            ),
        }

    recent_logs = list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.actor_user_id == ctx.user.id)
            .order_by(AuditLog.id.desc())
            .limit(8)
        ).all()
    )

    return {
        "student": {
            "id": ctx.student.id,
            "candidate_code": ctx.student.candidate_code,
            "roll_number": ctx.student.roll_number,
            "full_name": ctx.student.full_name,
            "centre_code": centre.code,
            "centre_name": centre.name,
        },
        "assignment": assignment_out,
        "notifications": [
            {
                "id": "candidate-integrity",
                "title": "Candidate Isolation Enforced",
                "detail": "You can access only your own assigned centre examination once authorized and started.",
            }
        ],
        "recent_activity": [
            {
                "id": lg.id,
                "action": lg.action,
                "outcome": lg.outcome,
                "created_at": lg.created_at.isoformat(),
            }
            for lg in recent_logs
        ],
    }


@router.post("/exam/start")
def start_student_exam(
    assignment_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_student_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Explicitly start a student's examination attempt. Uses an atomic conditional SQL UPDATE
    so simultaneous requests create at most one active timed session.
    """
    assign, sess, exam, centre = _get_student_assignment(db, ctx, assignment_id=assignment_id)
    info = _resolve_state(db, ctx, assign, sess, exam, centre)
    exam_state: StudentExamState = info["exam_state"]

    if exam_state in ("IN_PROGRESS", "SUBMITTED", "EXPIRED"):
        record_audit_log(
            db,
            action="student_duplicate_start_blocked",
            resource_type="examination_assignment",
            resource_id=assign.id,
            actor_user=ctx.user,
            centre_id=centre.id,
            outcome="denied",
            details={"exam_state": exam_state},
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Examination cannot be started twice (current state: {exam_state}).",
        )

    if exam_state != "READY":
        if info.get("lockdown_blocked"):
            from app.services.lockdown_service import record_lockdown_rejection_audit

            record_lockdown_rejection_audit(
                db,
                action="lockdown_blocked_student_start",
                centre=centre,
                paper=info["paper"],
                pv=info.get("paper_version"),
                actor_user=ctx.user,
                reason=str(info.get("lockdown_reason") or "Paper version under containment."),
                resource_type="examination_assignment",
                resource_id=assign.id,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=str(info.get("lockdown_reason") or "Paper version is contained and cannot start."),
            )
        record_audit_log(
            db,
            action="student_unready_start_blocked",
            resource_type="examination_assignment",
            resource_id=assign.id,
            actor_user=ctx.user,
            centre_id=centre.id,
            outcome="denied",
            details={"exam_state": exam_state},
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Examination is not yet available to start (current status: {exam_state}).",
        )

    paper: Paper | None = info["paper"]
    assert paper is not None
    now = _utc_now()
    expires_at = now + timedelta(minutes=sess.duration_minutes)

    stmt = (
        update(ExaminationAssignment)
        .where(
            ExaminationAssignment.id == assign.id,
            ExaminationAssignment.student_id == ctx.student.id,
            ExaminationAssignment.started_at.is_(None),
            ExaminationAssignment.submission_status == "not_started",
        )
        .values(
            started_at=now,
            expires_at=expires_at,
            submission_status="in_progress",
            paper_id=paper.id,
            paper_version_number=paper.current_version or 1,
        )
        .returning(ExaminationAssignment.id)
    )
    updated_id = db.execute(stmt).scalar_one_or_none()
    if updated_id is None:
        db.rollback()
        record_audit_log(
            db,
            action="student_duplicate_start_blocked",
            resource_type="examination_assignment",
            resource_id=assign.id,
            actor_user=ctx.user,
            centre_id=centre.id,
            outcome="denied",
            details={"reason": "concurrent_race_detected"},
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Examination has already been started.",
        )

    record_audit_log(
        db,
        action="student_exam_started",
        resource_type="examination_assignment",
        resource_id=assign.id,
        actor_user=ctx.user,
        centre_id=centre.id,
        outcome="success",
        details={
            "exam_code": exam.code,
            "paper_id": paper.id,
            "duration_minutes": sess.duration_minutes,
            "expires_at": expires_at.isoformat(),
        },
    )
    db.commit()
    db.refresh(assign)

    return {
        "assignment_id": assign.id,
        "exam_state": "IN_PROGRESS",
        "submission_status": assign.submission_status,
        "started_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
        "server_time": now.isoformat(),
        "duration_minutes": sess.duration_minutes,
        "remaining_seconds": int(sess.duration_minutes * 60),
    }


@router.get("/exam")
def get_assigned_exam(
    assignment_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_student_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    assign, sess, exam, centre = _get_student_assignment(db, ctx, assignment_id=assignment_id)
    info = _resolve_state(db, ctx, assign, sess, exam, centre)
    exam_state: StudentExamState = info["exam_state"]
    now_dt: datetime = info["now"]

    if exam_state in ("ASSIGNED", "AWAITING_AUTHORIZATION", "AUTHORIZED"):
        if info.get("lockdown_blocked"):
            from app.services.lockdown_service import record_lockdown_rejection_audit

            record_lockdown_rejection_audit(
                db,
                action="lockdown_blocked_student_paper_fetch",
                centre=centre,
                paper=info["paper"],
                pv=info.get("paper_version"),
                actor_user=ctx.user,
                reason=str(info.get("lockdown_reason") or "Paper version under containment."),
                resource_type="examination_assignment",
                resource_id=assign.id,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=str(info.get("lockdown_reason") or "Paper version is contained and inaccessible."),
            )
        record_audit_log(
            db,
            action="student_unreleased_exam_blocked",
            resource_type="examination_assignment",
            resource_id=assign.id,
            actor_user=ctx.user,
            centre_id=centre.id,
            outcome="denied",
            details={"exam_state": exam_state},
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Examination Not Yet Available (current status: {exam_state}).",
        )

    if exam_state == "READY":
        record_audit_log(
            db,
            action="student_exam_not_started_blocked",
            resource_type="examination_assignment",
            resource_id=assign.id,
            actor_user=ctx.user,
            centre_id=centre.id,
            outcome="denied",
            details={"exam_state": "READY"},
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Click Start Examination to begin before questions can be delivered.",
        )

    # For SUBMITTED or EXPIRED: return finalized summary cleanly without delivering questions
    if exam_state in ("SUBMITTED", "EXPIRED"):
        return {
            "assignment_id": assign.id,
            "exam_code": exam.code,
            "exam_title": exam.title,
            "centre_code": centre.code,
            "room_code": sess.room_code,
            "seat_number": assign.seat_number,
            "duration_minutes": sess.duration_minutes,
            "exam_state": exam_state,
            "started_at": assign.started_at.isoformat() if assign.started_at else None,
            "expires_at": assign.expires_at.isoformat() if assign.expires_at else None,
            "server_time": now_dt.isoformat(),
            "remaining_seconds": 0,
            "instructions": sess.instructions,
            "submission_status": assign.submission_status,
            "submitted_at": assign.submitted_at.isoformat() if assign.submitted_at else None,
            "expired_at": assign.expired_at.isoformat() if assign.expired_at else None,
            "responses": assign.responses_json or {},
            "questions": [],
        }

    # IN_PROGRESS only: deliver sanitized questions strictly without correct_option or bank secrets
    paper: Paper | None = info["paper"]
    assert paper is not None
    rows = db.execute(
        select(PaperQuestion, Question)
        .join(Question, PaperQuestion.question_id == Question.id)
        .where(PaperQuestion.paper_id == paper.id)
        .order_by(PaperQuestion.position.asc())
    ).all()
    responses = assign.responses_json or {}
    sanitized_questions = [
        {
            "position": pq.position,
            "stem": q.stem,
            "option_a": q.option_a,
            "option_b": q.option_b,
            "option_c": q.option_c,
            "option_d": q.option_d,
            "marks": pq.marks,
            "selected_option": responses.get(str(pq.position)),
        }
        for pq, q in rows
    ]

    from app.services.screen_watermark import issue_or_get_session_watermark

    wm = issue_or_get_session_watermark(db, assignment=assign, paper=paper)

    return {
        "assignment_id": assign.id,
        "exam_code": exam.code,
        "exam_title": exam.title,
        "centre_code": centre.code,
        "room_code": sess.room_code,
        "seat_number": assign.seat_number,
        "duration_minutes": sess.duration_minutes,
        "exam_state": "IN_PROGRESS",
        "started_at": assign.started_at.isoformat() if assign.started_at else None,
        "expires_at": assign.expires_at.isoformat() if assign.expires_at else None,
        "server_time": now_dt.isoformat(),
        "remaining_seconds": info["remaining_seconds"],
        "instructions": sess.instructions,
        "submission_status": assign.submission_status,
        "submitted_at": None,
        "expired_at": None,
        "responses": responses,
        "questions": sanitized_questions,
        "watermark": wm,
    }


@router.post("/exam/save")
def save_student_answers(
    payload: SaveAnswersIn,
    assignment_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_student_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    assign, sess, exam, centre = _get_student_assignment(db, ctx, assignment_id=assignment_id)
    info = _resolve_state(db, ctx, assign, sess, exam, centre)
    exam_state: StudentExamState = info["exam_state"]
    if sess.status == "paused":
        raise HTTPException(status_code=status.HTTP_423_LOCKED, detail="Examination is paused by the invigilator.")
    if sess.status in ("completed", "locked"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Examination session has been closed by the invigilator.")

    if exam_state in ("SUBMITTED", "EXPIRED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Examination is {exam_state.lower()} and answers are locked.",
        )
    if exam_state != "IN_PROGRESS":
        if info.get("lockdown_blocked"):
            from app.services.lockdown_service import record_lockdown_rejection_audit

            record_lockdown_rejection_audit(
                db,
                action="lockdown_blocked_student_save",
                centre=centre,
                paper=info["paper"],
                pv=info.get("paper_version"),
                actor_user=ctx.user,
                reason=str(info.get("lockdown_reason") or "Paper version under containment."),
                resource_type="examination_assignment",
                resource_id=assign.id,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=str(info.get("lockdown_reason") or "Cannot save answers: paper version is contained."),
            )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Examination must be started before saving answers (current status: {exam_state}).",
        )

    merged = dict(assign.responses_json or {})
    for k, v in payload.responses.items():
        if k.isdigit():
            merged[k] = v
    assign.responses_json = merged
    if payload.question_timings:
        merged_t = dict(assign.question_timings_json or {})
        for k, sec in payload.question_timings.items():
            if k.isdigit() and sec >= 0.0:
                merged_t[k] = round(float(sec), 2)
        assign.question_timings_json = merged_t
    db.commit()
    return {
        "assignment_id": assign.id,
        "exam_state": "IN_PROGRESS",
        "submission_status": assign.submission_status,
        "answered_count": len(merged),
        "remaining_seconds": info["remaining_seconds"],
        "server_time": info["now"].isoformat(),
    }


@router.post("/exam/submit")
def submit_student_exam(
    payload: SaveAnswersIn,
    assignment_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_student_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    assign, sess, exam, centre = _get_student_assignment(db, ctx, assignment_id=assignment_id)
    info = _resolve_state(db, ctx, assign, sess, exam, centre)
    exam_state: StudentExamState = info["exam_state"]
    if sess.status == "paused":
        raise HTTPException(status_code=status.HTTP_423_LOCKED, detail="Examination is paused by the invigilator.")
    if sess.status in ("completed", "locked"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Examination session has been closed by the invigilator.")

    if exam_state in ("SUBMITTED", "EXPIRED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Examination is already {exam_state.lower()} and locked.",
        )
    if exam_state != "IN_PROGRESS":
        if info.get("lockdown_blocked"):
            from app.services.lockdown_service import record_lockdown_rejection_audit

            record_lockdown_rejection_audit(
                db,
                action="lockdown_blocked_student_submission",
                centre=centre,
                paper=info["paper"],
                pv=info.get("paper_version"),
                actor_user=ctx.user,
                reason=str(info.get("lockdown_reason") or "Paper version under containment."),
                resource_type="examination_assignment",
                resource_id=assign.id,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=str(info.get("lockdown_reason") or "Submission blocked: paper version is revoked, superseded, or contained."),
            )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Examination must be started before submitting (current status: {exam_state}).",
        )

    merged = dict(assign.responses_json or {})
    for k, v in payload.responses.items():
        if k.isdigit():
            merged[k] = v

    now = _utc_now()
    assign.responses_json = merged
    if payload.question_timings:
        merged_t = dict(assign.question_timings_json or {})
        for k, sec in payload.question_timings.items():
            if k.isdigit() and sec >= 0.0:
                merged_t[k] = round(float(sec), 2)
        assign.question_timings_json = merged_t
    assign.submission_status = "submitted"
    assign.submitted_at = now

    record_audit_log(
        db,
        action="student_exam_submitted",
        resource_type="examination_assignment",
        resource_id=assign.id,
        actor_user=ctx.user,
        centre_id=centre.id,
        outcome="success",
        details={"exam_code": exam.code, "answered_count": len(merged)},
    )
    db.commit()
    return {
        "assignment_id": assign.id,
        "exam_state": "SUBMITTED",
        "submission_status": assign.submission_status,
        "answered_count": len(merged),
        "submitted_at": now.isoformat(),
    }


@router.get("/results")
def list_my_published_results(
    ctx: AuthContext = Depends(require_student_ctx),
    db: Session = Depends(get_db),
):
    assert ctx.student is not None
    return list_student_published_results(db, student_id=ctx.student.id)


@router.get("/results/{assignment_id}")
def get_my_published_result_detail(
    assignment_id: int,
    ctx: AuthContext = Depends(require_student_ctx),
    db: Session = Depends(get_db),
):
    assert ctx.student is not None
    return get_student_published_result_detail(
        db,
        student=ctx.student,
        actor_user=ctx.user,
        assignment_id=assignment_id,
    )


# ---------------------------------------------------------------------------
# Phase 3: exam lockdown telemetry & authorized exit
# ---------------------------------------------------------------------------

_LOCKDOWN_EVENT_TITLES: dict[str, tuple[str, str]] = {
    "focus_lost": ("Exam window lost focus", "medium"),
    "minimized": ("Exam window minimized / hidden", "high"),
    "navigation_blocked": ("Navigation away from exam blocked", "medium"),
    "close_attempt": ("Attempt to close exam window", "high"),
    "shortcut_blocked": ("Prohibited keyboard shortcut blocked", "low"),
    "clipboard_blocked": ("Copy/paste attempt blocked", "low"),
    "fullscreen_exit": ("Exam left full-screen mode", "medium"),
    "app_recovered": ("Exam application restarted / recovered", "medium"),
}
# Suppress duplicate incidents of the same type for the same assignment within this window.
_LOCKDOWN_DEDUP_SECONDS = 20
_last_lockdown_event: dict[tuple[int, str], datetime] = {}


class LockdownEventIn(BaseModel):
    event_type: Literal[
        "focus_lost",
        "minimized",
        "navigation_blocked",
        "close_attempt",
        "shortcut_blocked",
        "clipboard_blocked",
        "fullscreen_exit",
        "app_recovered",
    ]
    detail: str | None = Field(default=None, max_length=300)
    client_time: str | None = Field(default=None, max_length=40)
    duration_ms: int | None = Field(default=None, ge=0)


class AuthorizedExitIn(BaseModel):
    identifier: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=1, max_length=256)
    reason: str = Field(min_length=4, max_length=300)


@router.post("/exam/security-event", status_code=status.HTTP_201_CREATED)
def report_lockdown_event(
    payload: LockdownEventIn,
    assignment_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_student_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Records a client-detected lockdown event as an incident on the student's own session."""
    from app.models import Incident
    import secrets as _secrets

    assign, sess, _exam, centre = _get_student_assignment(db, ctx, assignment_id=assignment_id)
    now = datetime.now(timezone.utc)
    key = (assign.id, payload.event_type)
    last = _last_lockdown_event.get(key)
    if last is not None and (now - last).total_seconds() < _LOCKDOWN_DEDUP_SECONDS:
        return {"recorded": False, "deduplicated": True}
    _last_lockdown_event[key] = now

    title, severity = _LOCKDOWN_EVENT_TITLES[payload.event_type]
    student_name = getattr(ctx.student, "full_name", None) if getattr(ctx, "student", None) else None
    desc_parts = [
        f"Candidate {student_name or assign.student_id} (seat {assign.seat_number})",
        f"event={payload.event_type}",
        f"server_time={now.isoformat()}",
    ]
    if payload.client_time:
        desc_parts.append(f"client_time={payload.client_time}")
    if payload.duration_ms is not None:
        desc_parts.append(f"duration_ms={payload.duration_ms}")
    if payload.detail:
        desc_parts.append(f"detail={payload.detail}")
    inc = Incident(
        incident_code=f"INC-{_secrets.token_hex(3).upper()}",
        centre_id=centre.id,
        session_id=sess.id,
        student_id=assign.student_id,
        reported_by_user_id=ctx.user.id if ctx.user else None,
        severity=severity,
        category="lockdown_violation",
        title=f"{title} — seat {assign.seat_number}",
        description="; ".join(desc_parts),
        status="open",
    )
    db.add(inc)
    db.flush()
    record_audit_log(
        db,
        action="student_lockdown_event",
        resource_type="examination_assignment",
        resource_id=assign.id,
        actor_user=ctx.user,
        centre_id=centre.id,
        outcome="success",
        details={"event_type": payload.event_type, "incident_code": inc.incident_code},
    )
    db.commit()
    return {"recorded": True, "incident_code": inc.incident_code}


@router.post("/exam/authorized-exit")
def authorize_exam_exit(
    payload: AuthorizedExitIn,
    assignment_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_student_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """An invigilator or centre admin of the same centre authorizes leaving exam lockdown on this workstation."""
    from sqlalchemy import or_

    from app.models import Invigilator, User
    from app.services.rbac_service import verify_password

    assign, sess, _exam, centre = _get_student_assignment(db, ctx, assignment_id=assignment_id)
    ident = payload.identifier.strip().lower()
    officer = db.scalar(select(User).where(or_(User.username == ident, User.email == ident)))

    def _deny(reason: str) -> None:
        record_audit_log(
            db,
            action="exam_lockdown_exit_denied",
            resource_type="examination_assignment",
            resource_id=assign.id,
            actor_user=ctx.user,
            centre_id=centre.id,
            outcome="denied",
            details={"officer": ident, "reason": reason},
            commit=True,
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Authorization rejected.")

    if officer is None or not verify_password(payload.password, officer.password_hash):
        _deny("invalid_credentials")
    assert officer is not None
    if officer.status != "active" or not officer.is_active:
        _deny("officer_inactive")
    officer_centre = officer.centre_id
    if officer.role_code == "INVIGILATOR" and officer_centre is None:
        inv = db.scalar(select(Invigilator).where(Invigilator.user_id == officer.id))
        officer_centre = inv.centre_id if inv else None
    if officer.role_code not in ("INVIGILATOR", "CENTRE_ADMIN") or officer_centre != centre.id:
        _deny("not_authorized_for_centre")

    record_audit_log(
        db,
        action="exam_lockdown_exit_authorized",
        resource_type="examination_assignment",
        resource_id=assign.id,
        actor_user=officer,
        centre_id=centre.id,
        outcome="success",
        details={"student_user": ctx.user.username if ctx.user else None, "session_id": sess.id, "reason": payload.reason},
        commit=True,
    )
    return {"authorized": True, "authorized_by": officer.username, "role": officer.role_code}
