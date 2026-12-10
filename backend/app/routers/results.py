"""Super Admin API routes for examination evaluation, result publication, and performance reports."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_role
from app.database import get_db
from app.services.results_service import (
    correct_published_results,
    evaluate_exam_submissions,
    get_admin_student_report,
    get_exam_results_overview,
    list_admin_student_results,
    publish_exam_results,
)

router = APIRouter(
    prefix="/api/results",
    tags=["results"],
    dependencies=[Depends(require_role("SUPER_ADMIN", permission="results.manage"))],
)


class EvaluateResultsRequest(BaseModel):
    exam_id: int
    assignment_ids: list[int] | None = None
    re_evaluate: bool = False


class PublishResultsRequest(BaseModel):
    exam_id: int
    review_policy: Literal["full_review", "scores_only"] = "full_review"


class CorrectResultsRequest(BaseModel):
    exam_id: int
    reason: str = Field(..., min_length=5, max_length=500)
    review_policy: Literal["full_review", "scores_only"] | None = None
    assignment_id: int | None = None


def _actor_username(ctx: AuthContext) -> str:
    return ctx.user.username if ctx.user is not None else "admin_custodian"


@router.get("/overview")
def results_overview(
    exam_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    return get_exam_results_overview(db, exam_id=exam_id)


@router.get("/students")
def list_student_results(
    exam_id: int = Query(...),
    search: str | None = Query(default=None),
    evaluation_status: str | None = Query(default=None),
    publication_status: str | None = Query(default=None),
    sort_by: str = Query(default="submitted_at"),
    sort_dir: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return list_admin_student_results(
        db,
        exam_id=exam_id,
        search=search,
        evaluation_status=evaluation_status,
        publication_status=publication_status,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )


@router.get("/students/{assignment_id}")
def get_student_report(
    assignment_id: int,
    db: Session = Depends(get_db),
):
    return get_admin_student_report(db, assignment_id=assignment_id)


@router.post("/evaluate")
def evaluate_results(
    body: EvaluateResultsRequest,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="results.manage")),
    db: Session = Depends(get_db),
):
    return evaluate_exam_submissions(
        db,
        exam_id=body.exam_id,
        assignment_ids=body.assignment_ids,
        re_evaluate=body.re_evaluate,
        actor_user=ctx.user,
        actor_username=_actor_username(ctx),
    )


@router.post("/publish")
def publish_results(
    body: PublishResultsRequest,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="results.manage")),
    db: Session = Depends(get_db),
):
    return publish_exam_results(
        db,
        exam_id=body.exam_id,
        review_policy=body.review_policy,
        actor_user=ctx.user,
        actor_username=_actor_username(ctx),
    )


@router.post("/correct")
def correct_results(
    body: CorrectResultsRequest,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="results.manage")),
    db: Session = Depends(get_db),
):
    return correct_published_results(
        db,
        exam_id=body.exam_id,
        reason=body.reason,
        review_policy=body.review_policy,
        assignment_id=body.assignment_id,
        actor_user=ctx.user,
        actor_username=_actor_username(ctx),
    )
