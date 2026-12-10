from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_admin_custodian
from app.config import settings
from app.database import get_db, get_session_factory
from app.models import Exam, GenerationJob
from app.schemas import GenerationJobOut, GenerationRequest
from app.services.paper_generator import PaperGenerationError, generate_papers_for_job
from app.services.rbac_service import seed_dev_rbac_accounts
from app.services.seeder import seed_benchmark_dataset

router = APIRouter(
    prefix="/api/factory",
    tags=["factory"],
    dependencies=[Depends(require_admin_custodian)],
)


def _to_job_out(job: GenerationJob, exam: Exam | None) -> GenerationJobOut:
    return GenerationJobOut(
        id=job.id,
        exam_id=job.exam_id,
        exam_code=exam.code if exam else "",
        exam_title=exam.title if exam else "",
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


def _run_generation_background(job_id: int, exam_id: int, seed: int, paper_count: int) -> None:
    session_factory = get_session_factory()
    db = session_factory()
    try:
        job = db.get(GenerationJob, job_id)
        exam = db.get(Exam, exam_id)
        if job is None or exam is None:
            return

        def on_progress(done: int, total: int) -> None:
            # Persist progress in a separate lightweight update so polling sees real progress
            job.generated_papers = done
            job.progress_pct = round((done / max(total, 1)) * 95.0, 1)
            db.commit()

        generate_papers_for_job(db, exam, job, seed=seed, paper_count=paper_count, progress_callback=on_progress)
    except PaperGenerationError:
        pass
    finally:
        db.close()


@router.post("/seed-benchmark")
def trigger_seed_benchmark(
    reset: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> dict:
    res = seed_benchmark_dataset(db, reset=reset)
    if not settings.is_production:
        seed_dev_rbac_accounts(db)
    return res


@router.post("/generate", response_model=GenerationJobOut, status_code=status.HTTP_201_CREATED)
def generate_papers(
    payload: GenerationRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> GenerationJobOut:
    exam = db.get(Exam, payload.exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail="Exam configuration not found.")

    paper_count = payload.paper_count or exam.target_centres
    job = GenerationJob(
        exam_id=exam.id,
        status="pending",
        seed=payload.seed,
        requested_papers=paper_count,
        generated_papers=0,
        progress_pct=0.0,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    if payload.run_async:
        background_tasks.add_task(_run_generation_background, job.id, exam.id, payload.seed, paper_count)
        return _to_job_out(job, exam)

    try:
        completed_job = generate_papers_for_job(db, exam, job, seed=payload.seed, paper_count=paper_count)
    except PaperGenerationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return _to_job_out(completed_job, exam)


@router.get("/jobs", response_model=list[GenerationJobOut])
def list_jobs(
    exam_id: int | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[GenerationJobOut]:
    stmt = (
        select(GenerationJob, Exam)
        .join(Exam, GenerationJob.exam_id == Exam.id)
        .order_by(GenerationJob.id.desc())
        .limit(limit)
    )
    if exam_id is not None:
        stmt = stmt.where(GenerationJob.exam_id == exam_id)
    rows = db.execute(stmt).all()
    return [_to_job_out(job, exam) for job, exam in rows]


@router.get("/jobs/{job_id}", response_model=GenerationJobOut)
def get_job(job_id: int, db: Session = Depends(get_db)) -> GenerationJobOut:
    row = db.execute(
        select(GenerationJob, Exam)
        .join(Exam, GenerationJob.exam_id == Exam.id)
        .where(GenerationJob.id == job_id)
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Generation job not found.")
    job, exam = row
    return _to_job_out(job, exam)
