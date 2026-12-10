from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_admin_custodian, require_authenticated_context
from app.config import settings
from app.database import get_db, get_session_factory
from app.models import AssignmentRegistry, Exam, GenerationJob, GenerationOutbox, ReleaseRequest
from app.schemas import GenerationJobOut, GenerationRequest
from app.services.paper_generator import PaperGenerationError, generate_papers_for_job
from app.services.paper_pipeline import PaperPipelineError, process_job_downstream_pipeline
from app.services.rbac_service import seed_dev_rbac_accounts
from app.services.seeder import seed_benchmark_dataset

router = APIRouter(
    prefix="/api/factory",
    tags=["factory"],
    dependencies=[Depends(require_admin_custodian)],
)


def _to_job_out(job: GenerationJob, exam: Exam | None, db: Session | None = None) -> GenerationJobOut:
    outbox: GenerationOutbox | None = None
    reg: AssignmentRegistry | None = None
    rel_req: ReleaseRequest | None = None
    if db is not None:
        outbox = db.scalar(
            select(GenerationOutbox)
            .where(GenerationOutbox.job_id == job.id)
            .order_by(GenerationOutbox.id.desc())
            .limit(1)
        )
        reg = db.scalar(
            select(AssignmentRegistry)
            .where(AssignmentRegistry.job_id == job.id)
            .order_by(AssignmentRegistry.registry_version.desc())
            .limit(1)
        )
        if reg is not None:
            rel_req = db.scalar(
                select(ReleaseRequest)
                .where(ReleaseRequest.registry_id == reg.id)
                .order_by(ReleaseRequest.id.desc())
                .limit(1)
            )
    return GenerationJobOut(
        id=job.id,
        exam_id=job.exam_id,
        exam_code=exam.code if exam else "",
        exam_title=exam.title if exam else "",
        status=job.status,
        seed=job.seed,
        max_allowed_overlap=job.max_allowed_overlap,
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
        propagation_status=outbox.status if outbox else None,
        propagation_error=outbox.last_error if outbox else None,
        merkle_registry_id=reg.id if reg else None,
        merkle_root=reg.merkle_root if reg else None,
        release_request_id=rel_req.id if rel_req else None,
        created_at=job.created_at,
    )


def _run_generation_background(
    job_id: int,
    exam_id: int,
    seed: int,
    paper_count: int,
    *,
    created_by_user_id: int | None = None,
    creator_username: str = "system-admin",
    bank_version: str = "QB-V1",
    auto_integrate: bool = True,
    max_allowed_overlap: int | None = None,
) -> None:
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

        completed_job = generate_papers_for_job(
            db,
            exam,
            job,
            seed=seed,
            paper_count=paper_count,
            progress_callback=on_progress,
            created_by_user_id=created_by_user_id,
            creator_username=creator_username,
            bank_version=bank_version,
            max_allowed_overlap=max_allowed_overlap,
        )
        if auto_integrate and completed_job.status == "completed":
            try:
                process_job_downstream_pipeline(db, completed_job.id, initiated_by=creator_username)
            except PaperPipelineError:
                pass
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
    auth: AuthContext = Depends(require_authenticated_context),
    db: Session = Depends(get_db),
) -> GenerationJobOut:
    exam = db.get(Exam, payload.exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail="Exam configuration not found.")

    creator_user_id = auth.user.id if auth.user else None
    creator_username = auth.user.username if auth.user else "custodian-admin"
    paper_count = payload.paper_count or exam.target_centres
    max_ov_cap = payload.max_allowed_overlap if payload.max_allowed_overlap is not None else exam.max_allowed_overlap
    job = GenerationJob(
        exam_id=exam.id,
        status="pending",
        seed=payload.seed,
        max_allowed_overlap=max_ov_cap,
        requested_papers=paper_count,
        generated_papers=0,
        progress_pct=0.0,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    if payload.run_async:
        background_tasks.add_task(
            _run_generation_background,
            job.id,
            exam.id,
            payload.seed,
            paper_count,
            created_by_user_id=creator_user_id,
            creator_username=creator_username,
            bank_version=payload.bank_version,
            auto_integrate=payload.auto_integrate,
            max_allowed_overlap=max_ov_cap,
        )
        return _to_job_out(job, exam, db)

    try:
        completed_job = generate_papers_for_job(
            db,
            exam,
            job,
            seed=payload.seed,
            paper_count=paper_count,
            created_by_user_id=creator_user_id,
            creator_username=creator_username,
            bank_version=payload.bank_version,
            max_allowed_overlap=max_ov_cap,
        )
    except PaperGenerationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if payload.auto_integrate and completed_job.status == "completed":
        try:
            process_job_downstream_pipeline(db, completed_job.id, initiated_by=creator_username)
        except PaperPipelineError:
            pass

    return _to_job_out(completed_job, exam, db)


@router.post("/jobs/{job_id}/propagate", response_model=GenerationJobOut)
def propagate_generation_job(
    job_id: int,
    auth: AuthContext = Depends(require_authenticated_context),
    db: Session = Depends(get_db),
) -> GenerationJobOut:
    """Idempotently run or retry downstream package, Merkle, and Release Control propagation."""
    job = db.get(GenerationJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Generation job not found.")
    exam = db.get(Exam, job.exam_id)
    initiator = auth.user.username if auth.user else "custodian-admin"
    try:
        process_job_downstream_pipeline(db, job.id, initiated_by=initiator, allow_version_bump=True)
    except PaperPipelineError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _to_job_out(job, exam, db)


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
    return [_to_job_out(job, exam, db) for job, exam in rows]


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
    return _to_job_out(job, exam, db)
