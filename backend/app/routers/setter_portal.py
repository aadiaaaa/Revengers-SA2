from __future__ import annotations

import math
import secrets
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_setter_ctx
from app.database import get_db
from app.models import AuditLog, Exam, Paper, PaperQuestion, Question, Setter, Topic
from app.services.rbac_service import record_audit_log
from app.services.validation import normalize_content_hash

router = APIRouter(prefix="/api/setter", tags=["setter-portal"])


class SetterQuestionCreateIn(BaseModel):
    code: str | None = Field(default=None, min_length=3, max_length=40)
    topic_id: int
    stem: str = Field(min_length=12, max_length=2000)
    option_a: str = Field(min_length=1, max_length=500)
    option_b: str = Field(min_length=1, max_length=500)
    option_c: str = Field(min_length=1, max_length=500)
    option_d: str = Field(min_length=1, max_length=500)
    correct_option: Literal["A", "B", "C", "D"]
    difficulty: Literal["easy", "medium", "hard"]
    marks: int = Field(default=1, ge=1, le=10)
    status: Literal["active", "draft"] = "active"


class SetterQuestionUpdateIn(BaseModel):
    topic_id: int | None = None
    stem: str | None = Field(default=None, min_length=12, max_length=2000)
    option_a: str | None = Field(default=None, min_length=1, max_length=500)
    option_b: str | None = Field(default=None, min_length=1, max_length=500)
    option_c: str | None = Field(default=None, min_length=1, max_length=500)
    option_d: str | None = Field(default=None, min_length=1, max_length=500)
    correct_option: Literal["A", "B", "C", "D"] | None = None
    difficulty: Literal["easy", "medium", "hard"] | None = None
    marks: int | None = Field(default=None, ge=1, le=10)
    status: Literal["active", "draft", "retired"] | None = None


def _get_setter(db: Session, ctx: AuthContext) -> Setter:
    setter = db.get(Setter, ctx.user.setter_id) if ctx.user and ctx.user.setter_id else None
    if setter is None or not setter.is_active:
        raise HTTPException(status_code=403, detail="Active setter profile unavailable.")
    return setter


def _to_setter_q(q: Question, topic: Topic) -> dict[str, Any]:
    return {
        "id": q.id,
        "code": q.code,
        "topic_id": q.topic_id,
        "topic_code": topic.code,
        "topic_name": topic.name,
        "setter_id": q.setter_id,
        "stem": q.stem,
        "option_a": q.option_a,
        "option_b": q.option_b,
        "option_c": q.option_c,
        "option_d": q.option_d,
        "correct_option": q.correct_option,
        "difficulty": q.difficulty,
        "marks": q.marks,
        "status": q.status,
        "usage_count": q.usage_count,
        "created_at": q.created_at.isoformat(),
        "updated_at": q.updated_at.isoformat(),
    }


@router.get("/overview")
def setter_overview(
    ctx: AuthContext = Depends(require_setter_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    setter = _get_setter(db, ctx)
    stats = db.execute(
        select(
            func.count(Question.id),
            func.coalesce(func.sum(case((Question.status == "active", 1), else_=0)), 0),
            func.coalesce(func.sum(case((Question.status == "draft", 1), else_=0)), 0),
            func.coalesce(func.sum(case((Question.status == "retired", 1), else_=0)), 0),
            func.coalesce(func.sum(case((Question.difficulty == "easy", 1), else_=0)), 0),
            func.coalesce(func.sum(case((Question.difficulty == "medium", 1), else_=0)), 0),
            func.coalesce(func.sum(case((Question.difficulty == "hard", 1), else_=0)), 0),
            func.coalesce(func.sum(Question.usage_count), 0),
        ).where(Question.setter_id == setter.id)
    ).one()

    topic_breakdown = db.execute(
        select(Topic.id, Topic.code, Topic.name, func.count(Question.id))
        .join(Question, Question.topic_id == Topic.id)
        .where(Question.setter_id == setter.id)
        .group_by(Topic.id, Topic.code, Topic.name)
        .order_by(Topic.id.asc())
    ).all()

    recent_logs = list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.actor_user_id == ctx.user.id)
            .order_by(AuditLog.id.desc())
            .limit(10)
        ).all()
    )
    paper_refs = db.execute(
        select(Exam.id, Exam.code, func.count(func.distinct(Paper.id)))
        .join(Paper, Paper.exam_id == Exam.id)
        .join(PaperQuestion, PaperQuestion.paper_id == Paper.id)
        .join(Question, PaperQuestion.question_id == Question.id)
        .where(Question.setter_id == setter.id)
        .group_by(Exam.id, Exam.code)
        .order_by(Exam.id.desc())
    ).all()
    papers_referenced_count = sum(int(cnt or 0) for _, _, cnt in paper_refs)

    return {
        "setter": {
            "id": setter.id,
            "code": setter.code,
            "name": setter.name,
            "email": setter.email,
            "department": setter.department,
            "primary_topic_id": setter.primary_topic_id,
        },
        "totals": {
            "total": int(stats[0] or 0),
            "active": int(stats[1] or 0),
            "draft": int(stats[2] or 0),
            "retired": int(stats[3] or 0),
            "easy": int(stats[4] or 0),
            "medium": int(stats[5] or 0),
            "hard": int(stats[6] or 0),
            "total_usage": int(stats[7] or 0),
            "papers_referenced": papers_referenced_count,
            "target_quota": 75,
        },
        "exam_contributions": [
            {"exam_id": int(eid), "exam_code": ecode, "papers_referencing_questions": int(cnt or 0)}
            for eid, ecode, cnt in paper_refs
        ],
        "topic_breakdown": [
            {"topic_id": tid, "topic_code": tc, "topic_name": tn, "count": int(cnt)}
            for tid, tc, tn, cnt in topic_breakdown
        ],
        "notifications": [
            {
                "id": "quota",
                "title": "Direct Question Submission Active",
                "detail": "Submitted active questions enter the exam bank immediately without a review queue.",
            }
        ],
        "recent_activity": [
            {
                "id": lg.id,
                "action": lg.action,
                "resource_id": lg.resource_id,
                "outcome": lg.outcome,
                "created_at": lg.created_at.isoformat(),
            }
            for lg in recent_logs
        ],
    }


@router.get("/topics")
def list_setter_topics(
    _ctx: AuthContext = Depends(require_setter_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    topics = list(
        db.scalars(select(Topic).where(Topic.is_active.is_(True)).order_by(Topic.display_order, Topic.id)).all()
    )
    return [{"id": t.id, "code": t.code, "name": t.name, "description": t.description} for t in topics]


@router.get("/questions")
def list_own_questions(
    topic_id: int | None = Query(default=None),
    difficulty: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    ctx: AuthContext = Depends(require_setter_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    setter = _get_setter(db, ctx)
    filters = [Question.setter_id == setter.id]
    if topic_id is not None:
        filters.append(Question.topic_id == topic_id)
    if difficulty:
        filters.append(Question.difficulty == difficulty)
    if status_filter:
        filters.append(Question.status == status_filter)
    if search:
        term = f"%{search.strip()}%"
        filters.append(or_(Question.code.ilike(term), Question.stem.ilike(term)))

    total = int(db.scalar(select(func.count(Question.id)).where(*filters)) or 0)
    total_pages = max(1, math.ceil(total / page_size))
    rows = db.execute(
        select(Question, Topic)
        .join(Topic, Question.topic_id == Topic.id)
        .where(*filters)
        .order_by(Question.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [_to_setter_q(q, t) for q, t in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.get("/questions/{question_id}")
def get_own_question_detail(
    question_id: int,
    ctx: AuthContext = Depends(require_setter_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    setter = _get_setter(db, ctx)
    q = db.get(Question, question_id)
    if q is None:
        raise HTTPException(status_code=404, detail="Question not found.")
    if q.setter_id != setter.id:
        record_audit_log(
            db,
            action="setter_cross_owner_read_denied",
            resource_type="question",
            resource_id=question_id,
            actor_user=ctx.user,
            outcome="denied",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: setters may only inspect their own submitted questions.",
        )
    topic = db.get(Topic, q.topic_id)
    assert topic is not None
    return _to_setter_q(q, topic)


@router.post("/questions", status_code=status.HTTP_201_CREATED)
def submit_own_question(
    payload: SetterQuestionCreateIn,
    ctx: AuthContext = Depends(require_setter_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    setter = _get_setter(db, ctx)
    topic = db.get(Topic, payload.topic_id)
    if topic is None or not topic.is_active:
        raise HTTPException(status_code=404, detail="Active topic not found.")

    code = payload.code.strip().upper() if payload.code else f"Q-{setter.code}-{secrets.token_hex(3).upper()}"
    c_hash = normalize_content_hash(payload.stem)
    q = Question(
        code=code,
        topic_id=topic.id,
        setter_id=setter.id,
        stem=payload.stem.strip(),
        option_a=payload.option_a.strip(),
        option_b=payload.option_b.strip(),
        option_c=payload.option_c.strip(),
        option_d=payload.option_d.strip(),
        correct_option=payload.correct_option,
        difficulty=payload.difficulty,
        marks=payload.marks,
        status=payload.status,
        content_hash=c_hash,
    )
    db.add(q)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Question code or duplicate stem content already exists.",
        ) from exc

    record_audit_log(
        db,
        action="setter_question_submitted",
        resource_type="question",
        resource_id=q.id,
        actor_user=ctx.user,
        outcome="success",
        details={"code": q.code, "topic_id": q.topic_id, "difficulty": q.difficulty},
    )
    db.commit()
    db.refresh(q)
    return _to_setter_q(q, topic)


@router.patch("/questions/{question_id}")
def update_own_question(
    question_id: int,
    payload: SetterQuestionUpdateIn,
    ctx: AuthContext = Depends(require_setter_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    setter = _get_setter(db, ctx)
    q = db.get(Question, question_id)
    if q is None:
        raise HTTPException(status_code=404, detail="Question not found.")
    if q.setter_id != setter.id:
        record_audit_log(
            db,
            action="setter_cross_owner_edit_denied",
            resource_type="question",
            resource_id=question_id,
            actor_user=ctx.user,
            outcome="denied",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: setters may only modify their own questions.",
        )

    data = payload.model_dump(exclude_unset=True)
    if "topic_id" in data:
        if db.get(Topic, data["topic_id"]) is None:
            raise HTTPException(status_code=404, detail="Topic not found.")
    if "stem" in data:
        data["content_hash"] = normalize_content_hash(data["stem"])

    for k, v in data.items():
        setattr(q, k, v)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Duplicate stem content conflict.") from exc

    record_audit_log(
        db,
        action="setter_question_updated",
        resource_type="question",
        resource_id=q.id,
        actor_user=ctx.user,
        outcome="success",
    )
    db.commit()
    db.refresh(q)
    topic = db.get(Topic, q.topic_id)
    assert topic is not None
    return _to_setter_q(q, topic)
