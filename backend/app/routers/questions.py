from __future__ import annotations

import csv
import io
import json
import math
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import require_admin_custodian
from app.database import get_db
from app.models import Question, Setter, Topic
from app.schemas import (
    BulkImportResult,
    QuestionCreate,
    QuestionListResponse,
    QuestionOut,
    QuestionUpdate,
)
from app.services.validation import normalize_content_hash

router = APIRouter(
    prefix="/api/questions",
    tags=["questions"],
    dependencies=[Depends(require_admin_custodian)],
)


def _to_question_out(q: Question, topic: Topic, setter: Setter) -> QuestionOut:
    return QuestionOut(
        id=q.id,
        code=q.code,
        topic_id=q.topic_id,
        setter_id=q.setter_id,
        stem=q.stem,
        option_a=q.option_a,
        option_b=q.option_b,
        option_c=q.option_c,
        option_d=q.option_d,
        correct_option=q.correct_option,  # type: ignore[arg-type]
        difficulty=q.difficulty,  # type: ignore[arg-type]
        marks=q.marks,
        status=q.status,  # type: ignore[arg-type]
        usage_count=q.usage_count,
        content_hash=q.content_hash,
        topic_code=topic.code,
        topic_name=topic.name,
        setter_code=setter.code,
        setter_name=setter.name,
        created_at=q.created_at,
        updated_at=q.updated_at,
    )


@router.get("", response_model=QuestionListResponse)
def list_questions(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    search: str | None = Query(default=None),
    topic_id: int | None = Query(default=None),
    setter_id: int | None = Query(default=None),
    difficulty: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    sort_by: str = Query(default="id"),
    sort_dir: str = Query(default="asc"),
    db: Session = Depends(get_db),
) -> QuestionListResponse:
    base_stmt = select(Question, Topic, Setter).join(Topic, Question.topic_id == Topic.id).join(
        Setter, Question.setter_id == Setter.id
    )
    count_stmt = select(func.count(Question.id))

    filters = []
    if topic_id is not None:
        filters.append(Question.topic_id == topic_id)
    if setter_id is not None:
        filters.append(Question.setter_id == setter_id)
    if difficulty:
        filters.append(Question.difficulty == difficulty)
    if status_filter:
        filters.append(Question.status == status_filter)
    if search:
        term = f"%{search.strip()}%"
        filters.append(or_(Question.code.ilike(term), Question.stem.ilike(term)))

    if filters:
        base_stmt = base_stmt.where(*filters)
        count_stmt = count_stmt.where(*filters)

    total = int(db.scalar(count_stmt) or 0)
    total_pages = max(1, math.ceil(total / page_size))

    sort_col_map = {
        "id": Question.id,
        "code": Question.code,
        "difficulty": Question.difficulty,
        "usage_count": Question.usage_count,
        "marks": Question.marks,
    }
    sort_col = sort_col_map.get(sort_by, Question.id)
    order_expr = sort_col.desc() if sort_dir.lower() == "desc" else sort_col.asc()

    rows = db.execute(
        base_stmt.order_by(order_expr, Question.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items = [_to_question_out(q, t, s) for q, t, s in rows]
    return QuestionListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.post("", response_model=QuestionOut, status_code=status.HTTP_201_CREATED)
def create_question(payload: QuestionCreate, db: Session = Depends(get_db)) -> QuestionOut:
    topic = db.get(Topic, payload.topic_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="Topic not found.")
    setter = db.get(Setter, payload.setter_id)
    if setter is None:
        raise HTTPException(status_code=404, detail="Setter not found.")

    c_hash = normalize_content_hash(payload.stem)
    question = Question(**payload.model_dump(), content_hash=c_hash)
    db.add(question)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Question code or duplicate stem content already exists in bank.",
        ) from exc
    db.refresh(question)
    return _to_question_out(question, topic, setter)


@router.patch("/{question_id}", response_model=QuestionOut)
def update_question(question_id: int, payload: QuestionUpdate, db: Session = Depends(get_db)) -> QuestionOut:
    question = db.get(Question, question_id)
    if question is None:
        raise HTTPException(status_code=404, detail="Question not found.")

    data = payload.model_dump(exclude_unset=True)
    if "topic_id" in data and db.get(Topic, data["topic_id"]) is None:
        raise HTTPException(status_code=404, detail="Topic not found.")
    if "setter_id" in data and db.get(Setter, data["setter_id"]) is None:
        raise HTTPException(status_code=404, detail="Setter not found.")

    for field, val in data.items():
        setattr(question, field, val)
    if "stem" in data:
        question.content_hash = normalize_content_hash(question.stem)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Question code or stem content conflicts with an existing item.") from exc

    db.refresh(question)
    topic = db.get(Topic, question.topic_id)
    setter = db.get(Setter, question.setter_id)
    assert topic is not None and setter is not None
    return _to_question_out(question, topic, setter)


@router.delete("/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_question(question_id: int, db: Session = Depends(get_db)) -> None:
    question = db.get(Question, question_id)
    if question is None:
        raise HTTPException(status_code=404, detail="Question not found.")
    try:
        db.delete(question)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Question is referenced by generated papers. Set status to 'retired' instead.",
        ) from exc


@router.post("/import", response_model=BulkImportResult)
async def import_questions_file(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> BulkImportResult:
    """
    Bulk import questions from a CSV or JSON file.
    Expected columns/keys: code, topic_code (or topic_id), setter_code (or setter_id),
    stem, option_a, option_b, option_c, option_d, correct_option, difficulty, marks, status.
    """
    raw = await file.read()
    text_data = raw.decode("utf-8-sig")
    filename = (file.filename or "").lower()

    records: list[dict[str, Any]] = []
    if filename.endswith(".json") or text_data.lstrip().startswith("[") or text_data.lstrip().startswith("{"):
        parsed = json.loads(text_data)
        if isinstance(parsed, dict) and "items" in parsed:
            records = list(parsed["items"])
        elif isinstance(parsed, list):
            records = parsed
        else:
            raise HTTPException(status_code=400, detail="JSON must be a list of question objects or {'items': [...]}.")
    else:
        reader = csv.DictReader(io.StringIO(text_data))
        records = list(reader)

    topics_by_code = {t.code.upper(): t.id for t in db.scalars(select(Topic)).all()}
    setters_by_code = {s.code.upper(): s.id for s in db.scalars(select(Setter)).all()}
    existing_codes = set(db.scalars(select(Question.code)).all())
    existing_hashes = set(db.scalars(select(Question.content_hash)).all())

    inserted = 0
    skipped = 0
    errors: list[str] = []
    to_add: list[Question] = []

    for idx, row in enumerate(records, start=1):
        try:
            code = str(row.get("code", "")).strip()
            stem = str(row.get("stem", "")).strip()
            if not code or not stem:
                errors.append(f"Row {idx}: missing 'code' or 'stem'.")
                continue

            topic_id = row.get("topic_id")
            if topic_id is None:
                t_code = str(row.get("topic_code", "")).strip().upper()
                topic_id = topics_by_code.get(t_code)
            else:
                topic_id = int(topic_id)

            setter_id = row.get("setter_id")
            if setter_id is None:
                s_code = str(row.get("setter_code", "")).strip().upper()
                setter_id = setters_by_code.get(s_code)
            else:
                setter_id = int(setter_id)

            if not topic_id:
                errors.append(f"Row {idx} ({code}): unknown topic_code/topic_id.")
                continue
            if not setter_id:
                errors.append(f"Row {idx} ({code}): unknown setter_code/setter_id.")
                continue

            c_hash = normalize_content_hash(stem)
            if code in existing_codes or c_hash in existing_hashes:
                skipped += 1
                continue

            difficulty = str(row.get("difficulty", "medium")).strip().lower()
            if difficulty not in ("easy", "medium", "hard"):
                errors.append(f"Row {idx} ({code}): invalid difficulty '{difficulty}'.")
                continue

            correct_opt = str(row.get("correct_option", "A")).strip().upper()
            if correct_opt not in ("A", "B", "C", "D"):
                errors.append(f"Row {idx} ({code}): invalid correct_option '{correct_opt}'.")
                continue

            marks = int(row.get("marks", 1))
            q_status = str(row.get("status", "active")).strip().lower()
            if q_status not in ("active", "draft", "retired"):
                q_status = "active"

            q = Question(
                code=code,
                topic_id=int(topic_id),
                setter_id=int(setter_id),
                stem=stem,
                option_a=str(row.get("option_a", "Option A")).strip(),
                option_b=str(row.get("option_b", "Option B")).strip(),
                option_c=str(row.get("option_c", "Option C")).strip(),
                option_d=str(row.get("option_d", "Option D")).strip(),
                correct_option=correct_opt,
                difficulty=difficulty,
                marks=marks,
                status=q_status,
                usage_count=0,
                content_hash=c_hash,
            )
            to_add.append(q)
            existing_codes.add(code)
            existing_hashes.add(c_hash)
            inserted += 1
        except Exception as exc:
            errors.append(f"Row {idx}: {exc}")

    if to_add:
        db.add_all(to_add)
        db.commit()

    return BulkImportResult(inserted=inserted, skipped_duplicates=skipped, errors=errors[:50])
