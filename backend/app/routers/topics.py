from __future__ import annotations

from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import require_admin_custodian
from app.database import get_db
from app.models import Question, Topic
from app.schemas import TopicCreate, TopicOut, TopicUpdate

router = APIRouter(
    prefix="/api/topics",
    tags=["topics"],
    dependencies=[Depends(require_admin_custodian)],
)


def _topic_with_stats(db: Session, topic_id: int | None = None) -> list[TopicOut]:
    stats_subq = (
        select(
            Question.topic_id.label("topic_id"),
            func.count(Question.id).label("q_count"),
            func.coalesce(func.sum(case((Question.status == "active", 1), else_=0)), 0).label("active_count"),
            func.coalesce(func.sum(case((Question.difficulty == "easy", 1), else_=0)), 0).label("easy_count"),
            func.coalesce(func.sum(case((Question.difficulty == "medium", 1), else_=0)), 0).label("medium_count"),
            func.coalesce(func.sum(case((Question.difficulty == "hard", 1), else_=0)), 0).label("hard_count"),
            func.coalesce(func.sum(Question.usage_count), 0).label("total_usage"),
        )
        .group_by(Question.topic_id)
        .subquery()
    )

    stmt = (
        select(
            Topic,
            func.coalesce(stats_subq.c.q_count, 0),
            func.coalesce(stats_subq.c.active_count, 0),
            func.coalesce(stats_subq.c.easy_count, 0),
            func.coalesce(stats_subq.c.medium_count, 0),
            func.coalesce(stats_subq.c.hard_count, 0),
            func.coalesce(stats_subq.c.total_usage, 0),
        )
        .outerjoin(stats_subq, Topic.id == stats_subq.c.topic_id)
        .order_by(Topic.display_order, Topic.id)
    )
    if topic_id is not None:
        stmt = stmt.where(Topic.id == topic_id)

    rows = db.execute(stmt).all()
    results: list[TopicOut] = []
    for topic, q_cnt, act_cnt, e_cnt, m_cnt, h_cnt, tot_u in rows:
        results.append(
            TopicOut(
                id=topic.id,
                code=topic.code,
                name=topic.name,
                description=topic.description,
                display_order=topic.display_order,
                is_active=topic.is_active,
                question_count=int(q_cnt),
                active_question_count=int(act_cnt),
                easy_count=int(e_cnt),
                medium_count=int(m_cnt),
                hard_count=int(h_cnt),
                total_usage=int(tot_u),
                created_at=topic.created_at,
                updated_at=topic.updated_at,
            )
        )
    return results


@router.get("", response_model=list[TopicOut])
def list_topics(db: Session = Depends(get_db)) -> list[TopicOut]:
    return _topic_with_stats(db)


@router.post("", response_model=TopicOut, status_code=status.HTTP_201_CREATED)
def create_topic(payload: TopicCreate, db: Session = Depends(get_db)) -> TopicOut:
    topic = Topic(**payload.model_dump())
    db.add(topic)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Topic code or name already exists.") from exc
    db.refresh(topic)
    return _topic_with_stats(db, topic.id)[0]


@router.patch("/{topic_id}", response_model=TopicOut)
def update_topic(topic_id: int, payload: TopicUpdate, db: Session = Depends(get_db)) -> TopicOut:
    topic = db.get(Topic, topic_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="Topic not found.")
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(topic, field, val)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Topic code or name conflicts with an existing topic.") from exc
    return _topic_with_stats(db, topic.id)[0]


@router.delete("/{topic_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_topic(topic_id: int, db: Session = Depends(get_db)) -> None:
    topic = db.get(Topic, topic_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="Topic not found.")
    try:
        db.delete(topic)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Cannot delete topic with linked questions. Retire or reassign questions first.",
        ) from exc
