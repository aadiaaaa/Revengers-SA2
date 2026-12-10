from __future__ import annotations

from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import require_admin_custodian
from app.database import get_db
from app.models import Question, Setter, Topic
from app.schemas import SetterCreate, SetterOut, SetterUpdate

router = APIRouter(
    prefix="/api/setters",
    tags=["setters"],
    dependencies=[Depends(require_admin_custodian)],
)


def _setters_with_stats(db: Session, setter_id: int | None = None) -> list[SetterOut]:
    stats_subq = (
        select(
            Question.setter_id.label("setter_id"),
            func.count(Question.id).label("q_count"),
            func.coalesce(func.sum(case((Question.status == "active", 1), else_=0)), 0).label("active_count"),
            func.coalesce(func.sum(Question.usage_count), 0).label("total_usage"),
        )
        .group_by(Question.setter_id)
        .subquery()
    )

    stmt = (
        select(
            Setter,
            Topic.name.label("primary_topic_name"),
            func.coalesce(stats_subq.c.q_count, 0),
            func.coalesce(stats_subq.c.active_count, 0),
            func.coalesce(stats_subq.c.total_usage, 0),
        )
        .outerjoin(Topic, Setter.primary_topic_id == Topic.id)
        .outerjoin(stats_subq, Setter.id == stats_subq.c.setter_id)
        .order_by(Setter.code, Setter.id)
    )
    if setter_id is not None:
        stmt = stmt.where(Setter.id == setter_id)

    rows = db.execute(stmt).all()
    return [
        SetterOut(
            id=setter.id,
            code=setter.code,
            name=setter.name,
            email=setter.email,
            department=setter.department,
            primary_topic_id=setter.primary_topic_id,
            primary_topic_name=topic_name,
            is_active=setter.is_active,
            question_count=int(q_cnt),
            active_question_count=int(act_cnt),
            total_usage=int(tot_u),
            created_at=setter.created_at,
            updated_at=setter.updated_at,
        )
        for setter, topic_name, q_cnt, act_cnt, tot_u in rows
    ]


@router.get("", response_model=list[SetterOut])
def list_setters(db: Session = Depends(get_db)) -> list[SetterOut]:
    return _setters_with_stats(db)


@router.post("", response_model=SetterOut, status_code=status.HTTP_201_CREATED)
def create_setter(payload: SetterCreate, db: Session = Depends(get_db)) -> SetterOut:
    if payload.primary_topic_id is not None and db.get(Topic, payload.primary_topic_id) is None:
        raise HTTPException(status_code=404, detail="Primary topic not found.")
    setter = Setter(**payload.model_dump())
    db.add(setter)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Setter code or email already exists.") from exc
    return _setters_with_stats(db, setter.id)[0]


@router.patch("/{setter_id}", response_model=SetterOut)
def update_setter(setter_id: int, payload: SetterUpdate, db: Session = Depends(get_db)) -> SetterOut:
    setter = db.get(Setter, setter_id)
    if setter is None:
        raise HTTPException(status_code=404, detail="Setter not found.")
    data = payload.model_dump(exclude_unset=True)
    if "primary_topic_id" in data and data["primary_topic_id"] is not None:
        if db.get(Topic, data["primary_topic_id"]) is None:
            raise HTTPException(status_code=404, detail="Primary topic not found.")
    for field, val in data.items():
        setattr(setter, field, val)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Setter code or email conflicts with an existing setter.") from exc
    return _setters_with_stats(db, setter.id)[0]


@router.delete("/{setter_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_setter(setter_id: int, db: Session = Depends(get_db)) -> None:
    setter = db.get(Setter, setter_id)
    if setter is None:
        raise HTTPException(status_code=404, detail="Setter not found.")
    try:
        db.delete(setter)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Cannot delete setter with authored questions. Deactivate the setter instead.",
        ) from exc
