from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import require_admin_custodian
from app.database import get_db
from app.models import Exam
from app.schemas import BankValidationReport, ExamCreate, ExamOut, ExamUpdate
from app.services.validation import validate_question_bank

router = APIRouter(
    prefix="/api/exams",
    tags=["exams"],
    dependencies=[Depends(require_admin_custodian)],
)


@router.get("", response_model=list[ExamOut])
def list_exams(db: Session = Depends(get_db)) -> list[ExamOut]:
    exams = db.scalars(select(Exam).order_by(Exam.id.asc())).all()
    return [ExamOut.model_validate(e) for e in exams]


@router.post("", response_model=ExamOut, status_code=status.HTTP_201_CREATED)
def create_exam(payload: ExamCreate, db: Session = Depends(get_db)) -> ExamOut:
    exam = Exam(**payload.model_dump())
    db.add(exam)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Exam code already exists.") from exc
    db.refresh(exam)
    return ExamOut.model_validate(exam)


@router.patch("/{exam_id}", response_model=ExamOut)
def update_exam(exam_id: int, payload: ExamUpdate, db: Session = Depends(get_db)) -> ExamOut:
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail="Exam configuration not found.")

    data = payload.model_dump(exclude_unset=True)
    for field, val in data.items():
        setattr(exam, field, val)

    if exam.target_easy + exam.target_medium + exam.target_hard != exam.total_questions:
        db.rollback()
        raise HTTPException(
            status_code=422,
            detail=(
                f"Difficulty targets ({exam.target_easy} + {exam.target_medium} + {exam.target_hard}) "
                f"must equal total_questions ({exam.total_questions})."
            ),
        )
    if exam.total_marks != exam.total_questions * exam.marks_per_question:
        db.rollback()
        raise HTTPException(
            status_code=422,
            detail=(
                f"total_marks ({exam.total_marks}) must equal "
                f"total_questions * marks_per_question ({exam.total_questions * exam.marks_per_question})."
            ),
        )

    db.commit()
    db.refresh(exam)
    return ExamOut.model_validate(exam)


@router.get("/{exam_id}/validate", response_model=BankValidationReport)
def validate_exam_bank(
    exam_id: int,
    paper_count: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> BankValidationReport:
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail="Exam configuration not found.")
    return validate_question_bank(db, exam, requested_papers=paper_count)
