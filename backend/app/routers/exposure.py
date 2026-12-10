"""FastAPI router for Stage 4: Question Exposure Ledger & Bank Capacity Health."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_role
from app.database import get_db
from app.models import Question, QuestionExposureEvent
from app.services.exposure_ledger import (
    check_bank_capacity_after_retirements,
    record_question_exposure_transition,
)

router = APIRouter(prefix="/api/exposure", tags=["exposure-ledger"])


class ExposureTransitionIn(BaseModel):
    new_state: Literal["ACTIVE", "REVIEW_REQUIRED", "RESTRICTED", "RETIRED"]
    reason: str = Field(min_length=4, max_length=500)
    exam_id: int | None = None
    source_ref: str | None = Field(default=None, max_length=120)


@router.get("/health")
def get_bank_exposure_health(
    exam_id: int | None = Query(default=None),
    _ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> dict:
    return check_bank_capacity_after_retirements(db, exam_id=exam_id)


@router.get("/events")
def list_exposure_events(
    question_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    _ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> list[dict]:
    stmt = select(QuestionExposureEvent).order_by(QuestionExposureEvent.id.desc())
    if question_id is not None:
        stmt = stmt.where(QuestionExposureEvent.question_id == question_id)
    rows = list(db.scalars(stmt.limit(limit)).all())
    q_map = {
        q.id: q.code
        for q in db.scalars(select(Question).where(Question.id.in_([r.question_id for r in rows]))).all()
    } if rows else {}
    return [
        {
            "id": r.id,
            "event_code": r.event_code,
            "question_id": r.question_id,
            "question_code": q_map.get(r.question_id),
            "exam_id": r.exam_id,
            "source_system": r.source_system,
            "source_ref": r.source_ref,
            "previous_state": r.previous_state,
            "new_state": r.new_state,
            "reason": r.reason,
            "actor_username": r.actor_username,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/questions/{question_id}/transition")
def transition_question_exposure_endpoint(
    question_id: int,
    payload: ExposureTransitionIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN")),
    db: Session = Depends(get_db),
) -> dict:
    actor = ctx.user.username if ctx.user is not None else "admin_custodian"
    event = record_question_exposure_transition(
        db,
        question_id=question_id,
        new_state=payload.new_state,
        source_system="manual_admin",
        reason=payload.reason,
        actor_username=actor,
        exam_id=payload.exam_id,
        source_ref=payload.source_ref,
        commit=True,
    )
    capacity = check_bank_capacity_after_retirements(db, exam_id=payload.exam_id)
    return {"event": event, "bank_health": capacity}
