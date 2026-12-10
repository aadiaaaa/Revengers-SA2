from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.auth import require_admin_custodian
from app.database import get_db
from app.models import Centre, Exam, GenerationJob, Paper, Question, Setter, Topic
from app.schemas import DashboardOverviewOut, ExamOut, GenerationJobOut
from app.services.validation import validate_question_bank

router = APIRouter(
    prefix="/api/dashboard",
    tags=["dashboard"],
    dependencies=[Depends(require_admin_custodian)],
)


@router.get("/overview", response_model=DashboardOverviewOut)
def get_dashboard_overview(
    exam_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> DashboardOverviewOut:
    total_questions = int(db.scalar(select(func.count(Question.id))) or 0)
    active_questions = int(
        db.scalar(select(func.count(Question.id)).where(Question.status == "active")) or 0
    )
    total_topics = int(db.scalar(select(func.count(Topic.id)).where(Topic.is_active.is_(True))) or 0)
    total_setters = int(db.scalar(select(func.count(Setter.id)).where(Setter.is_active.is_(True))) or 0)
    total_centres = int(db.scalar(select(func.count(Centre.id)).where(Centre.is_active.is_(True))) or 0)
    total_exams = int(db.scalar(select(func.count(Exam.id))) or 0)
    total_jobs = int(db.scalar(select(func.count(GenerationJob.id))) or 0)

    diff_rows = db.execute(
        select(Question.difficulty, func.count(Question.id))
        .where(Question.status == "active")
        .group_by(Question.difficulty)
    ).all()
    diff_dist = {"easy": 0, "medium": 0, "hard": 0}
    for d, cnt in diff_rows:
        diff_dist[str(d)] = int(cnt)

    topic_rows = db.execute(
        select(
            Topic.id,
            Topic.code,
            Topic.name,
            func.count(Question.id),
            func.coalesce(func.sum(case((Question.difficulty == "easy", 1), else_=0)), 0),
            func.coalesce(func.sum(case((Question.difficulty == "medium", 1), else_=0)), 0),
            func.coalesce(func.sum(case((Question.difficulty == "hard", 1), else_=0)), 0),
            func.coalesce(func.sum(Question.usage_count), 0),
        )
        .outerjoin(Question, (Question.topic_id == Topic.id) & (Question.status == "active"))
        .where(Topic.is_active.is_(True))
        .group_by(Topic.id, Topic.code, Topic.name, Topic.display_order)
        .order_by(Topic.display_order, Topic.id)
    ).all()

    topic_stats = [
        {
            "id": int(tid),
            "code": code,
            "name": name,
            "active_questions": int(q_cnt),
            "easy": int(e_cnt),
            "medium": int(m_cnt),
            "hard": int(h_cnt),
            "total_usage": int(u_cnt),
        }
        for tid, code, name, q_cnt, e_cnt, m_cnt, h_cnt, u_cnt in topic_rows
    ]

    setter_rows = db.execute(
        select(
            Setter.id,
            Setter.code,
            Setter.name,
            Setter.department,
            func.count(Question.id),
            func.coalesce(func.sum(Question.usage_count), 0),
        )
        .outerjoin(Question, (Question.setter_id == Setter.id) & (Question.status == "active"))
        .where(Setter.is_active.is_(True))
        .group_by(Setter.id, Setter.code, Setter.name, Setter.department)
        .order_by(Setter.code)
    ).all()

    setter_stats = [
        {
            "id": int(sid),
            "code": code,
            "name": name,
            "department": dept,
            "active_questions": int(q_cnt),
            "total_usage": int(u_cnt),
        }
        for sid, code, name, dept, q_cnt, u_cnt in setter_rows
    ]

    if exam_id is not None:
        active_exam = db.get(Exam, exam_id)
    else:
        active_exam = db.scalar(select(Exam).order_by(Exam.id.asc()).limit(1))

    latest_job_out = None
    validation_snapshot = None
    active_papers_count = 0

    if active_exam is not None:
        validation_snapshot = validate_question_bank(db, active_exam)
        job = None
        if active_exam.active_job_id:
            job = db.get(GenerationJob, active_exam.active_job_id)
        if job is None:
            job = db.scalar(
                select(GenerationJob)
                .where(GenerationJob.exam_id == active_exam.id)
                .order_by(GenerationJob.id.desc())
                .limit(1)
            )
        if job is not None:
            latest_job_out = GenerationJobOut(
                id=job.id,
                exam_id=job.exam_id,
                exam_code=active_exam.code,
                exam_title=active_exam.title,
                status=job.status,
                seed=job.seed,
                requested_papers=job.requested_papers,
                generated_papers=job.generated_papers,
                progress_pct=job.progress_pct,
                started_at=job.started_at,
                completed_at=job.completed_at,
                duration_ms=job.duration_ms,
                validation_summary=job.validation_summary or {},
                overlap_metrics=job.overlap_metrics or {},
                usage_metrics=job.usage_metrics or {},
                error_message=job.error_message,
                created_at=job.created_at,
            )
            active_papers_count = int(
                db.scalar(select(func.count(Paper.id)).where(Paper.job_id == job.id)) or 0
            )

    return DashboardOverviewOut(
        bank_totals={
            "total_questions": total_questions,
            "active_questions": active_questions,
            "active_topics": total_topics,
            "active_setters": total_setters,
            "active_centres": total_centres,
            "exams": total_exams,
            "generation_jobs": total_jobs,
            "active_papers": active_papers_count,
        },
        difficulty_distribution=diff_dist,
        topic_stats=topic_stats,
        setter_stats=setter_stats,
        active_exam=ExamOut.model_validate(active_exam) if active_exam else None,
        latest_job=latest_job_out,
        validation_snapshot=validation_snapshot,
    )
