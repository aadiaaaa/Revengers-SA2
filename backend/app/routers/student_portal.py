from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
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
)
from app.services.rbac_service import record_audit_log

router = APIRouter(prefix="/api/student", tags=["student-portal"])


class SaveAnswersIn(BaseModel):
    responses: dict[str, Literal["A", "B", "C", "D"]] = Field(default_factory=dict)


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

    # Dynamically bind centre's generated paper if papers were generated after initial assignment
    if assign.paper_id is None:
        paper = db.scalar(
            select(Paper)
            .where(Paper.exam_id == exam.id, Paper.centre_id == centre.id)
            .order_by(Paper.id.desc())
            .limit(1)
        )
        if paper is not None:
            assign.paper_id = paper.id
            sess.paper_id = paper.id
            db.commit()

    return assign, sess, exam, centre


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
    sess = db.get(ExamSession, assign.session_id) if assign else None
    exam = db.get(Exam, assign.exam_id) if assign else None

    recent_logs = list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.actor_user_id == ctx.user.id)
            .order_by(AuditLog.id.desc())
            .limit(8)
        ).all()
    )
    now = datetime.now(timezone.utc)
    remaining_seconds = (
        max(0, int((sess.scheduled_end - now).total_seconds())) if sess else 0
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
        "assignment": (
            {
                "assignment_id": assign.id,
                "exam_code": exam.code if exam else "",
                "exam_title": exam.title if exam else "",
                "session_code": sess.session_code if sess else "",
                "room_code": sess.room_code if sess else "",
                "seat_number": assign.seat_number,
                "duration_minutes": sess.duration_minutes if sess else 120,
                "remaining_seconds": remaining_seconds,
                "submission_status": assign.submission_status,
                "answered_count": len(assign.responses_json or {}),
                "total_questions": exam.total_questions if exam else 90,
                "submitted_at": assign.submitted_at.isoformat() if assign.submitted_at else None,
            }
            if assign
            else None
        ),
        "notifications": [
            {
                "id": "candidate-integrity",
                "title": "Candidate Isolation Enforced",
                "detail": "You can access only your own assigned centre examination and response sheet.",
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


@router.get("/exam")
def get_assigned_exam(
    assignment_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_student_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    assign, sess, exam, centre = _get_student_assignment(db, ctx, assignment_id=assignment_id)
    now = datetime.now(timezone.utc)
    if assign.started_at is None and assign.submission_status == "not_started":
        assign.started_at = now
        assign.submission_status = "in_progress"
        db.commit()

    # Load sanitized question items strictly without correct_option, setter metadata, or bank hashes
    sanitized_questions: list[dict[str, Any]] = []
    if assign.paper_id is not None:
        rows = db.execute(
            select(PaperQuestion, Question)
            .join(Question, PaperQuestion.question_id == Question.id)
            .where(PaperQuestion.paper_id == assign.paper_id)
            .order_by(PaperQuestion.position.asc())
        ).all()
        responses = assign.responses_json or {}
        for pq, q in rows:
            pos_key = str(pq.position)
            sanitized_questions.append(
                {
                    "position": pq.position,
                    "stem": q.stem,
                    "option_a": q.option_a,
                    "option_b": q.option_b,
                    "option_c": q.option_c,
                    "option_d": q.option_d,
                    "marks": pq.marks,
                    "selected_option": responses.get(pos_key),
                }
            )

    remaining_seconds = max(0, int((sess.scheduled_end - now).total_seconds()))
    return {
        "assignment_id": assign.id,
        "exam_code": exam.code,
        "exam_title": exam.title,
        "centre_code": centre.code,
        "room_code": sess.room_code,
        "seat_number": assign.seat_number,
        "duration_minutes": sess.duration_minutes,
        "remaining_seconds": remaining_seconds,
        "instructions": sess.instructions,
        "submission_status": assign.submission_status,
        "submitted_at": assign.submitted_at.isoformat() if assign.submitted_at else None,
        "responses": assign.responses_json or {},
        "questions": sanitized_questions,
    }


@router.post("/exam/save")
def save_student_answers(
    payload: SaveAnswersIn,
    assignment_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_student_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    assign, _, _, _ = _get_student_assignment(db, ctx, assignment_id=assignment_id)
    if assign.submission_status == "submitted":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Examination already submitted and locked.",
        )

    merged = dict(assign.responses_json or {})
    for k, v in payload.responses.items():
        if k.isdigit():
            merged[k] = v
    assign.responses_json = merged
    if assign.started_at is None:
        assign.started_at = datetime.now(timezone.utc)
    assign.submission_status = "in_progress"
    db.commit()
    return {
        "assignment_id": assign.id,
        "submission_status": assign.submission_status,
        "answered_count": len(merged),
    }


@router.post("/exam/submit")
def submit_student_exam(
    payload: SaveAnswersIn,
    assignment_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_student_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    assign, _, exam, centre = _get_student_assignment(db, ctx, assignment_id=assignment_id)
    if assign.submission_status == "submitted":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Examination has already been submitted.",
        )

    merged = dict(assign.responses_json or {})
    for k, v in payload.responses.items():
        if k.isdigit():
            merged[k] = v

    now = datetime.now(timezone.utc)
    assign.responses_json = merged
    if assign.started_at is None:
        assign.started_at = now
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
        "submission_status": assign.submission_status,
        "answered_count": len(merged),
        "submitted_at": now.isoformat(),
    }
