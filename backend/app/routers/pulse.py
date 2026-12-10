"""FastAPI router for Stage 3: GHOST PULSE Statistical Anomaly & Leak Detection."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_role
from app.database import get_db
from app.models import PulseAnalysisRun
from app.services.ghost_pulse import _format_run_detail, review_pulse_finding, run_ghost_pulse_analysis

router = APIRouter(prefix="/api/pulse", tags=["ghost-pulse"])


def _actor(ctx: AuthContext) -> str:
    return ctx.user.username if ctx.user is not None else "admin_custodian"


class RunPulseIn(BaseModel):
    create_advisory_incidents: bool = True


class ReviewPulseFindingIn(BaseModel):
    decision: Literal["confirmed_review", "dismissed"]
    note: str = Field(min_length=3, max_length=1000)


@router.post("/exams/{exam_id}/analyze")
def run_pulse_analysis_endpoint(
    exam_id: int,
    payload: RunPulseIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> dict:
    return run_ghost_pulse_analysis(
        db,
        exam_id=exam_id,
        triggered_by=_actor(ctx),
        create_advisory_incidents=payload.create_advisory_incidents,
    )


@router.get("/exams/{exam_id}/runs")
def list_pulse_runs(
    exam_id: int,
    limit: int = Query(default=10, ge=1, le=50),
    _ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = list(
        db.scalars(
            select(PulseAnalysisRun)
            .where(PulseAnalysisRun.exam_id == exam_id)
            .order_by(PulseAnalysisRun.created_at.desc(), PulseAnalysisRun.id.desc())
            .limit(limit)
        ).all()
    )
    return [_format_run_detail(db, r) for r in rows]


@router.get("/runs/{run_id}")
def get_pulse_run_detail(
    run_id: int,
    _ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> dict:
    row = db.get(PulseAnalysisRun, run_id)
    if row is None:
        raise HTTPException(status_code=404, detail="GHOST PULSE run not found.")
    return _format_run_detail(db, row)


@router.post("/findings/{finding_id}/review")
def review_pulse_finding_endpoint(
    finding_id: int,
    payload: ReviewPulseFindingIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> dict:
    return review_pulse_finding(
        db,
        finding_id=finding_id,
        decision=payload.decision,
        note=payload.note,
        reviewer_username=_actor(ctx),
    )
