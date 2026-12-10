from __future__ import annotations

from collections import defaultdict
import math
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.auth import require_admin_custodian
from app.database import get_db
from app.models import Centre, Exam, GenerationJob, Paper, PaperQuestion, Question, Setter, Topic
from app.schemas import (
    OverlapNeighborOut,
    PaperDetailOut,
    PaperListResponse,
    PaperQuestionItemOut,
    PaperSummaryOut,
)

router = APIRouter(
    prefix="/api/papers",
    tags=["papers"],
    dependencies=[Depends(require_admin_custodian)],
)


def _resolve_target_job_id(db: Session, exam_id: int | None, job_id: int | None) -> int | None:
    if job_id is not None:
        return job_id
    if exam_id is not None:
        exam = db.get(Exam, exam_id)
        if exam and exam.active_job_id:
            return exam.active_job_id
        latest = db.scalar(
            select(GenerationJob.id)
            .where(GenerationJob.exam_id == exam_id, GenerationJob.status == "completed")
            .order_by(GenerationJob.id.desc())
            .limit(1)
        )
        return latest

    # Fallback: latest completed job across exams
    return db.scalar(
        select(GenerationJob.id)
        .where(GenerationJob.status == "completed")
        .order_by(GenerationJob.id.desc())
        .limit(1)
    )


def _to_paper_summary(p: Paper, c: Centre) -> PaperSummaryOut:
    return PaperSummaryOut(
        id=p.id,
        exam_id=p.exam_id,
        job_id=p.job_id,
        centre_id=p.centre_id,
        centre_code=c.code,
        centre_name=c.name,
        centre_city=c.city,
        centre_region=c.region,
        paper_code=p.paper_code,
        question_set_hash=p.question_set_hash,
        total_questions=p.total_questions,
        total_marks=p.total_marks,
        easy_count=p.easy_count,
        medium_count=p.medium_count,
        hard_count=p.hard_count,
        max_setter_count=p.max_setter_count,
        distinct_setters=p.distinct_setters,
        max_overlap_with_other=p.max_overlap_with_other,
        mean_overlap_with_other=p.mean_overlap_with_other,
        is_valid=p.is_valid,
        bank_version=p.bank_version,
        lifecycle_status=p.lifecycle_status,
        creator_username=p.creator_username,
        merkle_registry_id=p.merkle_registry_id,
        merkle_leaf_hash=p.merkle_leaf_hash,
        merkle_root=p.merkle_root,
        merkle_registered_at=p.merkle_registered_at,
        release_request_id=p.release_request_id,
        authorized_at=p.authorized_at,
        released_at=p.released_at,
        created_at=p.created_at,
    )


@router.get("", response_model=PaperListResponse)
def list_papers(
    exam_id: int | None = Query(default=None),
    job_id: int | None = Query(default=None),
    search: str | None = Query(default=None),
    region: str | None = Query(default=None),
    lifecycle_status: str | None = Query(default=None),
    sort_by: str = Query(default="centre_code"),
    sort_dir: str = Query(default="asc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
) -> PaperListResponse:
    target_job_id = _resolve_target_job_id(db, exam_id, job_id)
    if target_job_id is None:
        return PaperListResponse(items=[], total=0, page=page, page_size=page_size, total_pages=1)

    stmt = (
        select(Paper, Centre)
        .join(Centre, Paper.centre_id == Centre.id)
        .where(Paper.job_id == target_job_id)
    )
    count_stmt = (
        select(func.count(Paper.id))
        .join(Centre, Paper.centre_id == Centre.id)
        .where(Paper.job_id == target_job_id)
    )

    filters = []
    if region:
        filters.append(Centre.region == region)
    if lifecycle_status:
        filters.append(Paper.lifecycle_status == lifecycle_status)
    if search:
        term = f"%{search.strip()}%"
        filters.append(
            or_(
                Centre.code.ilike(term),
                Centre.name.ilike(term),
                Centre.city.ilike(term),
                Paper.paper_code.ilike(term),
                Paper.question_set_hash.ilike(term),
            )
        )

    if filters:
        stmt = stmt.where(*filters)
        count_stmt = count_stmt.where(*filters)

    total = int(db.scalar(count_stmt) or 0)
    total_pages = max(1, math.ceil(total / page_size))

    sort_map = {
        "centre_code": Centre.code,
        "paper_code": Paper.paper_code,
        "max_overlap": Paper.max_overlap_with_other,
        "mean_overlap": Paper.mean_overlap_with_other,
        "max_setter": Paper.max_setter_count,
    }
    sort_col = sort_map.get(sort_by, Centre.code)
    order_expr = sort_col.desc() if sort_dir.lower() == "desc" else sort_col.asc()

    rows = db.execute(
        stmt.order_by(order_expr, Paper.id.asc()).offset((page - 1) * page_size).limit(page_size)
    ).all()

    return PaperListResponse(
        items=[_to_paper_summary(p, c) for p, c in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{paper_id}", response_model=PaperDetailOut)
def get_paper_detail(paper_id: int, db: Session = Depends(get_db)) -> PaperDetailOut:
    row = db.execute(
        select(Paper, Centre)
        .join(Centre, Paper.centre_id == Centre.id)
        .where(Paper.id == paper_id)
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Paper not found.")
    paper, centre = row

    pq_rows = db.execute(
        select(PaperQuestion, Question, Topic, Setter)
        .join(Question, PaperQuestion.question_id == Question.id)
        .join(Topic, Question.topic_id == Topic.id)
        .join(Setter, Question.setter_id == Setter.id)
        .where(PaperQuestion.paper_id == paper.id)
        .order_by(PaperQuestion.position.asc())
    ).all()

    topic_agg: dict[int, dict[str, Any]] = {}
    setter_agg: dict[int, dict[str, Any]] = {}
    questions_out: list[PaperQuestionItemOut] = []
    q_ids: list[int] = []

    for pq, q, t, s in pq_rows:
        q_ids.append(q.id)
        questions_out.append(
            PaperQuestionItemOut(
                position=pq.position,
                marks=pq.marks,
                question_id=q.id,
                question_code=q.code,
                topic_id=t.id,
                topic_code=t.code,
                topic_name=t.name,
                setter_id=s.id,
                setter_code=s.code,
                setter_name=s.name,
                difficulty=q.difficulty,  # type: ignore[arg-type]
                stem=q.stem,
                option_a=q.option_a,
                option_b=q.option_b,
                option_c=q.option_c,
                option_d=q.option_d,
                correct_option=q.correct_option,  # type: ignore[arg-type]
                global_usage_count=q.usage_count,
            )
        )

        if t.id not in topic_agg:
            topic_agg[t.id] = {
                "topic_id": t.id,
                "topic_code": t.code,
                "topic_name": t.name,
                "count": 0,
                "marks": 0,
                "easy": 0,
                "medium": 0,
                "hard": 0,
            }
        topic_agg[t.id]["count"] += 1
        topic_agg[t.id]["marks"] += pq.marks
        topic_agg[t.id][q.difficulty] += 1

        if s.id not in setter_agg:
            setter_agg[s.id] = {
                "setter_id": s.id,
                "setter_code": s.code,
                "setter_name": s.name,
                "department": s.department,
                "count": 0,
                "marks": 0,
            }
        setter_agg[s.id]["count"] += 1
        setter_agg[s.id]["marks"] += pq.marks

    # Nearest neighbors within same generation job via SQL intersection count
    nearest_neighbors: list[OverlapNeighborOut] = []
    if q_ids:
        neighbor_rows = db.execute(
            select(
                Paper.id,
                Paper.paper_code,
                Centre.code,
                Centre.name,
                func.count(PaperQuestion.question_id).label("shared"),
            )
            .join(Centre, Paper.centre_id == Centre.id)
            .join(PaperQuestion, PaperQuestion.paper_id == Paper.id)
            .where(
                Paper.job_id == paper.job_id,
                Paper.id != paper.id,
                PaperQuestion.question_id.in_(q_ids),
            )
            .group_by(Paper.id, Paper.paper_code, Centre.code, Centre.name)
            .order_by(func.count(PaperQuestion.question_id).desc(), Centre.code.asc())
            .limit(8)
        ).all()

        for n_id, n_pcode, n_ccode, n_cname, shared in neighbor_rows:
            nearest_neighbors.append(
                OverlapNeighborOut(
                    paper_id=int(n_id),
                    paper_code=n_pcode,
                    centre_code=n_ccode,
                    centre_name=n_cname,
                    shared_questions=int(shared),
                    overlap_pct=round((int(shared) / max(paper.total_questions, 1)) * 100.0, 2),
                )
            )

    summary = _to_paper_summary(paper, centre)
    return PaperDetailOut(
        **summary.model_dump(),
        validation_details=paper.validation_details or {},
        topic_breakdown=sorted(topic_agg.values(), key=lambda x: x["topic_code"]),
        setter_breakdown=sorted(setter_agg.values(), key=lambda x: (-x["count"], x["setter_code"])),
        questions=questions_out,
        nearest_neighbors=nearest_neighbors,
    )
