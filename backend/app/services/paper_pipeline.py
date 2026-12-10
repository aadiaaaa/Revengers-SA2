from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AssignmentRegistry,
    AssignmentRegistryLeaf,
    AuditLog,
    Centre,
    Exam,
    ExamSession,
    ExaminationAssignment,
    GenerationJob,
    GenerationOutbox,
    Invigilator,
    Paper,
    ReleaseRequest,
    Student,
)
from app.services.assignment_registry import (
    RegistryConflictError,
    RegistryValidationError,
    commit_assignment_registry,
)
from app.services.package_builder import build_packages_for_job
from app.services.trustee_service import ReleaseAuthorizationError, create_release_request

PAPER_BATCH_CREATED_EVENT = "PAPER_BATCH_CREATED"


class PaperPipelineError(Exception):
    """Raised when downstream paper integration cannot complete safely."""


def enqueue_paper_batch_outbox(
    db: Session,
    *,
    job: GenerationJob,
    exam: Exam,
    creator_username: str = "system-admin",
    created_by_user_id: int | None = None,
    bank_version: str = "QB-V1",
) -> GenerationOutbox:
    """
    Create or retrieve the transactional outbox record inside the caller's
    database transaction so paper persistence and downstream propagation share
    an atomic commit boundary.
    """
    existing = db.scalar(
        select(GenerationOutbox).where(
            GenerationOutbox.job_id == job.id,
            GenerationOutbox.event_type == PAPER_BATCH_CREATED_EVENT,
        )
    )
    if existing is not None:
        return existing

    outbox = GenerationOutbox(
        job_id=job.id,
        exam_id=exam.id,
        event_type=PAPER_BATCH_CREATED_EVENT,
        status="pending",
        attempts=0,
        payload_json={
            "job_id": job.id,
            "exam_id": exam.id,
            "exam_code": exam.code,
            "bank_version": bank_version,
            "creator_username": creator_username,
            "created_by_user_id": created_by_user_id,
            "generated_papers": job.generated_papers,
        },
    )
    db.add(outbox)
    return outbox


def _sync_exam_sessions_and_assignments(
    db: Session,
    *,
    exam: Exam,
    papers_by_centre: dict[int, Paper],
) -> None:
    if not papers_by_centre:
        return

    centre_ids = list(papers_by_centre.keys())
    existing_sessions = list(
        db.scalars(
            select(ExamSession).where(
                ExamSession.exam_id == exam.id,
                ExamSession.centre_id.in_(centre_ids),
            )
        ).all()
    )
    session_by_centre: dict[int, ExamSession] = {}
    for sess in existing_sessions:
        p = papers_by_centre.get(sess.centre_id)
        if p is not None and sess.paper_id != p.id:
            sess.paper_id = p.id
        session_by_centre.setdefault(sess.centre_id, sess)

    # Also ensure any centre with active RBAC invigilators or students gets an ExamSession for this exam
    active_invigilators = list(
        db.scalars(
            select(Invigilator).where(
                Invigilator.centre_id.in_(centre_ids),
                Invigilator.is_active.is_(True),
            )
        ).all()
    )
    inv_by_centre: dict[int, Invigilator] = {}
    for inv in active_invigilators:
        inv_by_centre.setdefault(inv.centre_id, inv)

    active_students = list(
        db.scalars(
            select(Student).where(
                Student.centre_id.in_(centre_ids),
                Student.is_active.is_(True),
            )
        ).all()
    )
    students_by_centre: dict[int, list[Student]] = {}
    for stu in active_students:
        students_by_centre.setdefault(stu.centre_id, []).append(stu)

    now = datetime.now(timezone.utc)
    centres_needing_session = (set(inv_by_centre.keys()) | set(students_by_centre.keys())) - set(
        session_by_centre.keys()
    )
    for cid in sorted(centres_needing_session):
        paper = papers_by_centre[cid]
        inv = inv_by_centre.get(cid)
        new_sess = ExamSession(
            session_code=f"SES-{exam.code}-C{cid:03d}-P{paper.id}",
            exam_id=exam.id,
            centre_id=cid,
            paper_id=paper.id,
            invigilator_id=inv.id if inv is not None else None,
            title=f"{exam.title} — Session",
            room_code="HALL-A",
            scheduled_start=now - timedelta(minutes=10),
            scheduled_end=now + timedelta(hours=3),
            duration_minutes=120,
            status="live",
        )
        db.add(new_sess)
        db.flush()
        session_by_centre[cid] = new_sess

    # Sync ExaminationAssignment links for existing & new students in these centres
    for cid, stu_list in students_by_centre.items():
        sess = session_by_centre.get(cid)
        paper = papers_by_centre.get(cid)
        if sess is None or paper is None:
            continue
        for idx, stu in enumerate(stu_list, start=1):
            assign = db.scalar(
                select(ExaminationAssignment).where(
                    ExaminationAssignment.session_id == sess.id,
                    ExaminationAssignment.student_id == stu.id,
                )
            )
            if assign is None:
                db.add(
                    ExaminationAssignment(
                        exam_id=exam.id,
                        session_id=sess.id,
                        centre_id=cid,
                        student_id=stu.id,
                        paper_id=paper.id,
                        seat_number=f"S-{idx:03d}",
                        attendance_status="present",
                        submission_status="not_started",
                        responses_json={},
                    )
                )
            elif assign.paper_id != paper.id:
                assign.paper_id = paper.id


def process_job_downstream_pipeline(
    db: Session,
    job_id: int,
    *,
    initiated_by: str = "system-admin",
    allow_version_bump: bool = True,
) -> dict[str, Any]:
    """
    Idempotently propagate a completed Paper Factory job to:
      1. Feature 2 Encrypted Packages (skip already encrypted papers)
      2. Feature 3 Merkle Assignment Registry (reuse registry for this job if present,
         else commit v1 or bump version with reason if exam already had an earlier job)
      3. Feature 4 Release Control staging (create pending ReleaseRequest once per registry;
         NEVER auto-approve, auto-authorize, or auto-release)
      4. Shared `papers` lifecycle metadata & ExamSession / ExaminationAssignment bindings.
    Never creates Merkle or Release entries for failed or incomplete jobs.
    """
    job = db.get(GenerationJob, job_id)
    if job is None:
        raise PaperPipelineError(f"Generation job #{job_id} not found.")
    if job.status != "completed":
        raise PaperPipelineError(
            f"Generation job #{job_id} is '{job.status}', not completed; refusing downstream Merkle/Release registration."
        )

    exam = db.get(Exam, job.exam_id)
    if exam is None:
        raise PaperPipelineError(f"Exam #{job.exam_id} not found for job #{job_id}.")

    papers = list(
        db.scalars(select(Paper).where(Paper.job_id == job.id).order_by(Paper.centre_id.asc(), Paper.id.asc())).all()
    )
    if not papers or not all(p.is_valid for p in papers):
        raise PaperPipelineError(
            f"Generation job #{job.id} has {len(papers)} papers (valid={all(p.is_valid for p in papers) if papers else False}); "
            "refusing Merkle registration for incomplete or invalid generation."
        )

    outbox = enqueue_paper_batch_outbox(
        db,
        job=job,
        exam=exam,
        creator_username=papers[0].creator_username if papers else initiated_by,
        created_by_user_id=papers[0].created_by_user_id if papers else None,
        bank_version=papers[0].bank_version if papers else "QB-V1",
    )
    outbox.status = "processing"
    outbox.attempts = (outbox.attempts or 0) + 1
    outbox.last_error = None
    db.commit()

    try:
        # 1. Encrypt centre packages idempotently (builds missing packages only)
        pkg_summary = build_packages_for_job(db, job.id, force_new_version=False)

        # 2. Register into Merkle Tree Registry idempotently (prevent duplicate registry for same job)
        registry = db.scalar(
            select(AssignmentRegistry)
            .where(AssignmentRegistry.job_id == job.id)
            .order_by(AssignmentRegistry.registry_version.desc())
            .limit(1)
        )
        if registry is None:
            existing_exam_reg = db.scalar(
                select(AssignmentRegistry)
                .where(AssignmentRegistry.exam_id == exam.id)
                .order_by(AssignmentRegistry.registry_version.desc())
                .limit(1)
            )
            need_new_version = existing_exam_reg is not None
            if need_new_version and not allow_version_bump:
                raise PaperPipelineError(
                    f"Exam {exam.code} already has Registry v{existing_exam_reg.registry_version} and version bump is disabled."
                )
            registry = commit_assignment_registry(
                db,
                exam_id=exam.id,
                job_id=job.id,
                create_new_version=need_new_version,
                correction_reason=(
                    f"Automated Merkle registration for Paper Factory Job #{job.id}"
                    if need_new_version
                    else None
                ),
                initiated_by=initiated_by,
            )

        # Link each paper in this job directly to its committed Merkle leaf & root
        leaves = list(
            db.scalars(
                select(AssignmentRegistryLeaf).where(AssignmentRegistryLeaf.registry_id == registry.id)
            ).all()
        )
        leaf_by_paper = {lf.paper_id: lf for lf in leaves}
        now = datetime.now(timezone.utc)
        for paper in papers:
            lf = leaf_by_paper.get(paper.id)
            if lf is not None:
                paper.merkle_registry_id = registry.id
                paper.merkle_leaf_hash = lf.leaf_hash
                paper.merkle_root = registry.merkle_root
                paper.merkle_registered_at = paper.merkle_registered_at or registry.created_at
                if paper.lifecycle_status == "GENERATED":
                    paper.lifecycle_status = "MERKLE_REGISTERED"
        db.flush()

        # 3. Stage Release Control request idempotently (NO automatic trustee approval or release)
        release_req = db.scalar(
            select(ReleaseRequest)
            .where(
                ReleaseRequest.registry_id == registry.id,
                ReleaseRequest.status.in_(("pending", "awaiting_quorum", "quorum_reached", "authorized")),
            )
            .order_by(ReleaseRequest.id.desc())
            .limit(1)
        )
        if release_req is None:
            release_req = create_release_request(
                db,
                exam_id=exam.id,
                registry_id=registry.id,
                release_scope="all_centres",
                initiated_by=initiated_by,
            )

        # Update paper lifecycle status while keeping release strictly blocked before 3-of-5 authorization
        for paper in papers:
            paper.release_request_id = release_req.id
            if release_req.status == "authorized":
                if paper.lifecycle_status in ("GENERATED", "MERKLE_REGISTERED", "AWAITING_AUTHORIZATION"):
                    paper.lifecycle_status = "AUTHORIZED"
                    paper.authorized_at = paper.authorized_at or now
            elif paper.lifecycle_status in ("GENERATED", "MERKLE_REGISTERED"):
                paper.lifecycle_status = "AWAITING_AUTHORIZATION"

        # 4. Propagate active exam session / student assignment links
        papers_by_centre = {p.centre_id: p for p in papers}
        _sync_exam_sessions_and_assignments(db, exam=exam, papers_by_centre=papers_by_centre)

        outbox = db.scalar(
            select(GenerationOutbox).where(
                GenerationOutbox.job_id == job.id,
                GenerationOutbox.event_type == PAPER_BATCH_CREATED_EVENT,
            )
        )
        if outbox is not None:
            outbox.status = "completed"
            outbox.last_error = None
            outbox.processed_at = now
            outbox.payload_json = {
                **(outbox.payload_json or {}),
                "registry_id": registry.id,
                "registry_version": registry.registry_version,
                "merkle_root": registry.merkle_root,
                "release_request_id": release_req.id,
                "release_status": release_req.status,
                "packages_created": pkg_summary.get("created_count", 0),
                "papers_linked": len(papers),
            }

        db.add(
            AuditLog(
                actor_username=initiated_by,
                actor_role="SUPER_ADMIN",
                action="paper_batch_propagated",
                resource_type="generation_job",
                resource_id=str(job.id),
                outcome="success",
                details={
                    "exam_id": exam.id,
                    "registry_id": registry.id,
                    "registry_version": registry.registry_version,
                    "release_request_id": release_req.id,
                    "papers_linked": len(papers),
                },
            )
        )
        db.commit()
        return {
            "job_id": job.id,
            "exam_id": exam.id,
            "outbox_status": "completed",
            "packages_created": pkg_summary.get("created_count", 0),
            "registry_id": registry.id,
            "registry_version": registry.registry_version,
            "merkle_root": registry.merkle_root,
            "release_request_id": release_req.id,
            "release_status": release_req.status,
            "papers_updated": len(papers),
        }
    except (RegistryConflictError, RegistryValidationError, ReleaseAuthorizationError, Exception) as exc:
        db.rollback()
        err_outbox = db.scalar(
            select(GenerationOutbox).where(
                GenerationOutbox.job_id == job_id,
                GenerationOutbox.event_type == PAPER_BATCH_CREATED_EVENT,
            )
        )
        if err_outbox is not None:
            err_outbox.status = "failed"
            err_outbox.last_error = str(exc)
            db.commit()
        raise PaperPipelineError(str(exc)) from exc


def sync_papers_on_authorization(
    db: Session,
    req: ReleaseRequest,
    *,
    authorized_at: datetime | None = None,
) -> int:
    """
    Transition eligible papers linked to `req` (or `req.registry_id`) to `AUTHORIZED`
    after cryptographic 3-of-5 quorum & Merkle verification succeed. Does NOT commit.
    """
    ts = authorized_at or datetime.now(timezone.utc)
    stmt = select(Paper).where(
        (Paper.release_request_id == req.id) | (Paper.merkle_registry_id == req.registry_id)
    )
    if req.release_scope == "single_centre" and req.target_centre_id is not None:
        stmt = stmt.where(Paper.centre_id == req.target_centre_id)
    elif req.release_scope in ("online_only", "offline_only"):
        mode = "online" if req.release_scope == "online_only" else "offline"
        stmt = stmt.join(Centre, Paper.centre_id == Centre.id).where(Centre.connectivity_mode == mode)

    from app.services.lockdown_service import ensure_paper_version_record

    papers = list(db.scalars(stmt).all())
    updated = 0
    for p in papers:
        p.release_request_id = p.release_request_id or req.id
        if p.lifecycle_status in ("GENERATED", "MERKLE_REGISTERED", "AWAITING_AUTHORIZATION"):
            p.lifecycle_status = "AUTHORIZED"
            p.authorized_at = p.authorized_at or ts
            updated += 1
        ensure_paper_version_record(db, p, target_status="active", at_time=ts)
    return updated


def sync_paper_on_release(
    db: Session,
    *,
    paper: Paper | None = None,
    exam_id: int | None = None,
    centre_id: int | None = None,
    release_request_id: int | None = None,
    released_at: datetime | None = None,
) -> int:
    """
    Mark a centre's authorized paper as `RELEASED` after verified online/offline unlock.
    Does NOT commit.
    """
    ts = released_at or datetime.now(timezone.utc)
    target = paper
    if target is None and release_request_id is not None and centre_id is not None:
        target = db.scalar(
            select(Paper)
            .where(Paper.release_request_id == release_request_id, Paper.centre_id == centre_id)
            .order_by(Paper.id.desc())
            .limit(1)
        )
    if target is None and exam_id is not None and centre_id is not None:
        target = db.scalar(
            select(Paper)
            .where(Paper.exam_id == exam_id, Paper.centre_id == centre_id)
            .order_by(Paper.id.desc())
            .limit(1)
        )
    if target is None:
        return 0

    target.lifecycle_status = "RELEASED"
    target.authorized_at = target.authorized_at or ts
    target.released_at = target.released_at or ts
    from app.services.lockdown_service import ensure_paper_version_record

    ensure_paper_version_record(db, target, target_status="active", at_time=ts)
    return 1
