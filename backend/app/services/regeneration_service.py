"""GHOST REGENERATION Phase 3 — Replacement paper generation, encryption, trustee release, distribution, and controlled activation."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hmac
from types import SimpleNamespace
from typing import Any
import uuid

from fastapi import HTTPException, status
import numpy as np
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AssignmentRegistry,
    AssignmentRegistryLeaf,
    Centre,
    CentreReleaseEvent,
    ContainmentRequest,
    EncryptedPackage,
    Exam,
    ExaminationAssignment,
    ExamSession,
    PackageAuditLog,
    Paper,
    PaperQuestion,
    PaperVersion,
    PaperVersionQuestion,
    Question,
    RegenerationAuditEvent,
    RegenerationJob,
    ReleaseCertificate,
    ReleaseRequest,
    SecurityAgentNonce,
    SecurityDevice,
    SecurityIncident,
    Setter,
    Topic,
    Trustee,
    TrusteeApproval,
    User,
)
from app.services.assignment_registry import commit_assignment_registry, generate_centre_inclusion_proof
from app.services.integrity import verify_stored_package
from app.services.key_manager import KeyProvider, get_key_provider
from app.services.package_builder import _encrypt_and_store_single_paper
from app.services.package_storage import PackageStorage, get_package_storage
from app.services.paper_generator import DIFF_TO_IDX, _plan_topic_difficulty_quotas
from app.services.rbac_service import record_audit_log
from app.services.sentinel_chain import verify_regeneration_ack_signature
from app.services.trustee_service import create_release_request
from app.services.validation import compute_question_set_hash, validate_single_paper_constraints


class RegenerationError(Exception):
    """Raised when replacement generation, verification, or activation fails safety constraints."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _record_job_audit(
    db: Session,
    *,
    job: RegenerationJob,
    actor_username: str,
    actor_role: str,
    event_type: str,
    note: str,
    from_status: str | None = None,
    to_status: str | None = None,
    actor_user: User | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        RegenerationAuditEvent(
            regeneration_job_id=job.id,
            actor_user_id=actor_user.id if actor_user else None,
            actor_username=actor_username,
            actor_role=actor_role,
            event_type=event_type,
            from_status=from_status,
            to_status=to_status,
            note=note,
            details_json=details or {},
        )
    )


def _load_version_question_ids(db: Session, pv: PaperVersion, paper: Paper) -> set[int]:
    qids = list(
        db.scalars(
            select(PaperVersionQuestion.question_id).where(
                PaperVersionQuestion.paper_version_id == pv.id
            )
        ).all()
    )
    if qids:
        return set(qids)
    return set(
        db.scalars(select(PaperQuestion.question_id).where(PaperQuestion.paper_id == paper.id)).all()
    )


def _select_replacement_questions(
    db: Session,
    *,
    exam: Exam,
    compromised_qids: set[int],
    seed: int,
) -> tuple[list[Question], dict[int, Topic], dict[str, Any]]:
    """
    Generate a genuinely fresh 90-question paper respecting ALL Paper Factory hard
    constraints (exact topic quotas, <= max_per_setter, difficulty target balance,
    eligible active questions only) while strictly avoiding overlap with `compromised_qids`
    wherever eligible inventory permits. Raises RegenerationError if constraints fail —
    never relaxes hard constraints silently.
    """
    active_topics = list(
        db.scalars(select(Topic).where(Topic.is_active.is_(True)).order_by(Topic.display_order, Topic.id)).all()
    )
    active_setters = list(
        db.scalars(select(Setter).where(Setter.is_active.is_(True)).order_by(Setter.id)).all()
    )
    if not active_topics or len(active_topics) * exam.questions_per_topic != exam.total_questions:
        raise RegenerationError(
            f"Active topic count ({len(active_topics)}) x {exam.questions_per_topic} does not match exam total_questions={exam.total_questions}."
        )
    if not active_setters:
        raise RegenerationError("No active setters available for replacement paper generation.")

    topic_map = {t.id: t for t in active_topics}
    setter_map = {s.id: s for s in active_setters}

    questions = list(
        db.scalars(
            select(Question)
            .where(
                Question.status == "active",
                Question.exposure_state.in_(("ACTIVE", "REVIEW_REQUIRED")),
                Question.topic_id.in_(set(topic_map.keys())),
                Question.setter_id.in_(set(setter_map.keys())),
                Question.marks == exam.marks_per_question,
            )
            .order_by(Question.id.asc())
        ).all()
    )
    from app.services.exposure_ledger import check_bank_capacity_after_retirements

    cap_check = check_bank_capacity_after_retirements(db, exam_id=exam.id, exclude_question_ids=excluded_qids)
    if not cap_check["can_satisfy_exam_constraints"]:
        raise RegenerationError(
            f"Insufficient healthy remaining questions after exclusions/retirements ({cap_check['summary_line']})."
        )
    if len(questions) < exam.total_questions:
        raise RegenerationError(
            f"Insufficient eligible active questions: need {exam.total_questions}, found {len(questions)}."
        )

    n_q = len(questions)
    n_topics = len(active_topics)
    n_setters = len(active_setters)
    topic_id_to_idx = {t.id: idx for idx, t in enumerate(active_topics)}
    setter_id_to_idx = {s.id: idx for idx, s in enumerate(active_setters)}

    q_topic_idx = np.array([topic_id_to_idx[q.topic_id] for q in questions], dtype=np.int32)
    q_setter_idx = np.array([setter_id_to_idx[q.setter_id] for q in questions], dtype=np.int32)
    q_diff_idx = np.array([DIFF_TO_IDX[q.difficulty] for q in questions], dtype=np.int32)
    q_compromised = np.array([1 if q.id in compromised_qids else 0 for q in questions], dtype=np.int32)
    prior_usage = np.array([q.usage_count for q in questions], dtype=np.float32)

    topic_pools = [np.where(q_topic_idx == t)[0] for t in range(n_topics)]
    for t_idx, pool in enumerate(topic_pools):
        if len(pool) < exam.questions_per_topic:
            raise RegenerationError(
                f"Insufficient eligible questions in topic {active_topics[t_idx].code}: "
                f"need {exam.questions_per_topic}, found {len(pool)}."
            )

    avail_matrix = np.zeros((n_topics, 3), dtype=np.int32)
    for t in range(n_topics):
        for d in range(3):
            avail_matrix[t, d] = int(np.sum(q_diff_idx[topic_pools[t]] == d))

    target_diff_arr = np.array([exam.target_easy, exam.target_medium, exam.target_hard], dtype=np.int32)
    rng = np.random.default_rng(seed)
    quota = _plan_topic_difficulty_quotas(avail_matrix, exam.questions_per_topic, target_diff_arr, rng)

    setter_counts = np.zeros(n_setters, dtype=np.int32)
    selected_mask = np.zeros(n_q, dtype=bool)
    selected_indices: list[int] = []

    W_COMPROMISED = 100_000.0
    W_USAGE = 5.0
    W_SETTER = 3.0

    topic_order = rng.permutation(n_topics)
    for t_idx in topic_order:
        t_pool = topic_pools[t_idx]
        diff_slots: list[int] = []
        for d in sorted((0, 1, 2), key=lambda x: avail_matrix[t_idx, x]):
            diff_slots.extend([d] * int(quota[t_idx, d]))

        for desired_diff in diff_slots:
            valid_mask = (~selected_mask[t_pool]) & (setter_counts[q_setter_idx[t_pool]] < exam.max_per_setter)
            # Strongly prefer fresh non-compromised candidates with matching difficulty
            cands = t_pool[valid_mask & (q_diff_idx[t_pool] == desired_diff) & (q_compromised[t_pool] == 0)]
            if len(cands) == 0:
                cands = t_pool[valid_mask & (q_diff_idx[t_pool] == desired_diff)]
            if len(cands) == 0:
                cands = t_pool[valid_mask & (q_compromised[t_pool] == 0)]
            if len(cands) == 0:
                cands = t_pool[valid_mask]
            if len(cands) == 0:
                raise RegenerationError(
                    f"Constraint deadlock in topic {active_topics[t_idx].code}: "
                    f"no eligible question satisfies max_per_setter={exam.max_per_setter}."
                )

            scores = (
                q_compromised[cands].astype(np.float32) * W_COMPROMISED
                + prior_usage[cands] * W_USAGE
                + setter_counts[q_setter_idx[cands]].astype(np.float32) * W_SETTER
                + rng.uniform(0.0, 0.05, size=len(cands)).astype(np.float32)
            )
            chosen_idx = int(cands[int(np.argmin(scores))])
            selected_mask[chosen_idx] = True
            setter_counts[q_setter_idx[chosen_idx]] += 1
            selected_indices.append(chosen_idx)

    # Intra-topic difficulty swap repair pass preserving topic & setter caps & non-compromised preference
    selected_arr = np.array(selected_indices, dtype=np.int32)
    curr_diff = np.bincount(q_diff_idx[selected_arr], minlength=3)
    for _ in range(40):
        diff_delta = curr_diff - target_diff_arr
        if all(abs(int(diff_delta[d])) <= exam.difficulty_tolerance for d in range(3)):
            break
        over_diffs = [d for d in range(3) if diff_delta[d] > exam.difficulty_tolerance]
        under_diffs = [d for d in range(3) if diff_delta[d] < -exam.difficulty_tolerance]
        if not over_diffs or not under_diffs:
            break
        swapped = False
        for pos, cur_idx in enumerate(selected_indices):
            cur_d = int(q_diff_idx[cur_idx])
            if cur_d not in over_diffs:
                continue
            cur_t = int(q_topic_idx[cur_idx])
            cur_s = int(q_setter_idx[cur_idx])
            t_pool = topic_pools[cur_t]
            avail_cands = t_pool[
                (~selected_mask[t_pool])
                & np.isin(q_diff_idx[t_pool], under_diffs)
                & ((q_setter_idx[t_pool] == cur_s) | (setter_counts[q_setter_idx[t_pool]] < exam.max_per_setter))
            ]
            if len(avail_cands) == 0:
                continue
            # Prefer non-compromised swap targets
            fresh_cands = avail_cands[q_compromised[avail_cands] == 0]
            use_cands = fresh_cands if len(fresh_cands) > 0 else avail_cands
            rep_idx = int(use_cands[0])
            selected_mask[cur_idx] = False
            selected_mask[rep_idx] = True
            setter_counts[cur_s] -= 1
            setter_counts[q_setter_idx[rep_idx]] += 1
            curr_diff[cur_d] -= 1
            curr_diff[int(q_diff_idx[rep_idx])] += 1
            selected_indices[pos] = rep_idx
            swapped = True
            break
        if not swapped:
            break

    # Order cleanly by topic display order then deterministic question order
    selected_questions = [questions[i] for i in selected_indices]
    selected_questions.sort(key=lambda q: (topic_map[q.topic_id].display_order, q.id))

    is_valid, val_details = validate_single_paper_constraints(
        selected_questions, exam, set(topic_map.keys())
    )
    if not is_valid:
        raise RegenerationError(
            f"Replacement validation failed: {val_details.get('checks')}"
        )

    overlap_cnt = sum(1 for q in selected_questions if q.id in compromised_qids)
    dc = val_details["difficulty_counts"]
    return selected_questions, topic_map, {
        **val_details,
        "easy_count": dc["easy"],
        "medium_count": dc["medium"],
        "hard_count": dc["hard"],
        "max_per_setter": val_details["max_setter_count"],
        "per_topic_count": exam.questions_per_topic,
        "distinct_setters": len({q.setter_id for q in selected_questions}),
        "overlap_with_compromised_count": overlap_cnt,
        "compromised_question_pool_size": len(compromised_qids),
    }


def _run_generation_and_stage_approval(
    db: Session,
    *,
    job: RegenerationJob,
    exam: Exam,
    centre: Centre,
    paper: Paper,
    original_pv: PaperVersion,
    actor_username: str,
    actor_user: User | None = None,
    key_provider: KeyProvider | None = None,
    storage: PackageStorage | None = None,
) -> RegenerationJob:
    kp = key_provider or get_key_provider()
    store = storage or get_package_storage()
    now = _utc_now()

    try:
        compromised_qids = _load_version_question_ids(db, original_pv, paper)
        seed = (exam.id * 100003) ^ (paper.id * 7919) ^ ((job.retry_count + 1) * 3571) ^ int(now.timestamp())
        selected_questions, topic_map, metrics = _select_replacement_questions(
            db,
            exam=exam,
            compromised_qids=compromised_qids,
            seed=seed,
        )

        new_qids = [q.id for q in selected_questions]
        new_qset_hash = compute_question_set_hash(new_qids)
        if new_qset_hash == (original_pv.question_set_hash or paper.question_set_hash):
            raise RegenerationError(
                "Generated replacement question set hash matched the compromised paper version; aborting."
            )

        max_ver = int(
            db.scalar(select(func.max(PaperVersion.version_number)).where(PaperVersion.paper_id == paper.id))
            or original_pv.version_number
        )
        next_ver = max_ver + 1

        rep_pv = PaperVersion(
            paper_id=paper.id,
            exam_id=exam.id,
            centre_id=centre.id,
            parent_version_id=original_pv.id,
            regeneration_job_id=job.id,
            version_number=next_ver,
            version_code=f"{paper.paper_code}-V{next_ver}",
            status="prepared",
            is_current=False,
            question_set_hash=new_qset_hash,
            easy_count=metrics["easy_count"],
            medium_count=metrics["medium_count"],
            hard_count=metrics["hard_count"],
            max_setter_count=metrics["max_setter_count"],
            distinct_setters=metrics["distinct_setters"],
            overlap_with_parent=metrics["overlap_with_compromised_count"],
            prepared_at=now,
        )
        db.add(rep_pv)
        db.flush()

        pvq_rows = [
            {
                "paper_version_id": rep_pv.id,
                "paper_id": paper.id,
                "version_number": next_ver,
                "question_id": q.id,
                "position": pos,
                "marks": q.marks,
            }
            for pos, q in enumerate(selected_questions, start=1)
        ]
        db.execute(insert(PaperVersionQuestion).values(pvq_rows))

        # Package encryption reusing existing AES-256-GCM + HKDF + Ed25519 manifest builder
        items = [
            (
                SimpleNamespace(position=pos, marks=q.marks, question_id=q.id),
                q,
                topic_map[q.topic_id],
            )
            for pos, q in enumerate(selected_questions, start=1)
        ]
        pkg_data = _encrypt_and_store_single_paper(
            paper=paper,
            exam=exam,
            centre=centre,
            items=items,
            package_version=next_ver,
            key_provider=kp,
            storage=store,
            question_set_hash_override=new_qset_hash,
        )
        pkg = EncryptedPackage(**pkg_data)
        db.add(pkg)
        db.flush()

        db.add(
            PackageAuditLog(
                package_id=pkg.id,
                paper_id=paper.id,
                exam_id=exam.id,
                centre_id=centre.id,
                event_type="replacement_package_created",
                outcome="success",
                details={
                    "regeneration_job_code": job.job_code,
                    "package_code": pkg.package_code,
                    "version": pkg.package_version,
                    "package_hash": pkg.package_hash,
                },
            )
        )

        rep_pv.package_id = pkg.id
        rep_pv.forensic_package_hash = pkg.package_hash
        rep_pv.status = "encrypted"
        rep_pv.encrypted_at = now

        job.replacement_version_id = rep_pv.id
        job.replacement_version_number = next_ver
        job.replacement_package_id = pkg.id
        job.overlap_with_compromised_count = metrics["overlap_with_compromised_count"]
        job.constraints_summary_json = metrics
        job.generation_status = "generated"
        job.overall_status = "generated"
        job.failure_reason = None

        # Commit new Merkle Registry version referencing pkg v2 for affected centre
        reg = commit_assignment_registry(
            db,
            exam_id=exam.id,
            job_id=paper.job_id,
            create_new_version=True,
            correction_reason=(
                f"Ghost Regeneration {job.job_code} for revoked {original_pv.version_code} at {centre.code}"
            ),
            initiated_by=actor_username,
            key_provider=kp,
            update_live_papers=False,
        )
        job.replacement_registry_id = reg.id

        # Create real 3-of-5 Trustee release request strictly scoped to the affected centre
        rel_req = create_release_request(
            db,
            exam_id=exam.id,
            registry_id=reg.id,
            release_scope="single_centre",
            target_centre_id=centre.id,
            initiated_by=actor_username,
        )
        job.replacement_release_request_id = rel_req.id
        job.overall_status = "awaiting_approval"
        job.approval_status = "awaiting_trustees"

        _record_job_audit(
            db,
            job=job,
            actor_user=actor_user,
            actor_username=actor_username,
            actor_role="SUPER_ADMIN" if actor_user else "SYSTEM",
            event_type="replacement_generated_and_staged",
            from_status="generation_pending",
            to_status="awaiting_approval",
            note=(
                f"Generated fresh replacement {rep_pv.version_code} (overlap={metrics['overlap_with_compromised_count']}/90), "
                f"encrypted {pkg.package_code}, committed Merkle v{reg.registry_version}, and staged ReleaseRequest {rel_req.request_code}."
            ),
            details={
                "package_id": pkg.id,
                "package_hash": pkg.package_hash,
                "merkle_root": reg.merkle_root,
                "release_request_id": rel_req.id,
            },
        )
        record_audit_log(
            db,
            action="regeneration_job_generated",
            resource_type="regeneration_job",
            resource_id=job.job_code,
            actor_user=actor_user,
            actor_username=actor_username,
            actor_role="SUPER_ADMIN" if actor_user else "SYSTEM",
            centre_id=centre.id,
            outcome="success",
            details={
                "replacement_version": next_ver,
                "overlap": metrics["overlap_with_compromised_count"],
                "release_request_code": rel_req.request_code,
            },
        )
        db.commit()
        db.refresh(job)
        return job

    except Exception as exc:
        db.rollback()
        # Persist explicit failure cleanly while never marking replacement active or touching v1
        failed_job = db.get(RegenerationJob, job.id)
        if failed_job is not None:
            failed_job.generation_status = "failed"
            failed_job.overall_status = "failed"
            failed_job.activation_status = "blocked"
            failed_job.failed_at = _utc_now()
            failed_job.failure_reason = str(exc)
            _record_job_audit(
                db,
                job=failed_job,
                actor_user=actor_user,
                actor_username=actor_username,
                actor_role="SUPER_ADMIN" if actor_user else "SYSTEM",
                event_type="replacement_generation_failed",
                from_status="generation_pending",
                to_status="failed",
                note=str(exc),
            )
            record_audit_log(
                db,
                action="regeneration_job_failed",
                resource_type="regeneration_job",
                resource_id=failed_job.job_code,
                actor_user=actor_user,
                actor_username=actor_username,
                actor_role="SUPER_ADMIN" if actor_user else "SYSTEM",
                centre_id=centre.id,
                outcome="error",
                details={"reason": str(exc)},
            )
            db.commit()
            db.refresh(failed_job)
        raise RegenerationError(str(exc)) from exc


def create_regeneration_job(
    db: Session,
    *,
    paper_id: int,
    original_version_number: int | None = None,
    containment_request_id: int | None = None,
    incident_id: int | None = None,
    actor_user: User | None = None,
    actor_username: str = "ghost-lockdown-engine",
    raise_on_generation_error: bool = True,
) -> dict[str, Any]:
    paper = db.get(Paper, paper_id)
    if paper is None:
        raise HTTPException(status_code=404, detail="Original paper not found.")
    exam = db.get(Exam, paper.exam_id)
    centre = db.get(Centre, paper.centre_id)
    if exam is None or centre is None:
        raise HTTPException(status_code=404, detail="Referenced exam or centre not found.")

    target_ver_num = original_version_number or paper.current_version or 1
    orig_pv = db.scalar(
        select(PaperVersion).where(
            PaperVersion.paper_id == paper.id,
            PaperVersion.version_number == target_ver_num,
        )
    )
    if orig_pv is None:
        raise HTTPException(status_code=404, detail="Original paper version record not found.")

    if orig_pv.status != "revoked":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot regenerate replacement: {orig_pv.version_code} status is '{orig_pv.status}' (must be 'revoked').",
        )

    # Reject duplicate / concurrent non-failed regeneration jobs for this revoked version
    existing_job = db.scalar(
        select(RegenerationJob).where(
            RegenerationJob.original_version_id == orig_pv.id,
            RegenerationJob.overall_status != "failed",
        )
    )
    if existing_job is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Active regeneration job {existing_job.job_code} already exists for {orig_pv.version_code} "
                f"(status={existing_job.overall_status})."
            ),
        )

    is_offline = centre.connectivity_mode == "offline"
    job = RegenerationJob(
        job_uid=str(uuid.uuid4()),
        job_code=f"RGN-{centre.code}-{uuid.uuid4().hex[:6].upper()}",
        exam_id=exam.id,
        centre_id=centre.id,
        incident_id=incident_id,
        containment_request_id=containment_request_id,
        original_paper_id=paper.id,
        original_version_id=orig_pv.id,
        original_version_number=orig_pv.version_number,
        overall_status="generation_pending",
        generation_status="pending",
        approval_status="not_started",
        delivery_status="pending",
        verification_status="pending",
        activation_status="pending",
        is_offline_centre=is_offline,
        offline_contingency_required=is_offline,
        offline_contingency_note=(
            "Offline centre: replacement requires out-of-band signed package + ReleaseToken transfer and explicit receipt verification before central activation."
            if is_offline
            else None
        ),
        initiated_by_username=actor_username,
    )
    db.add(job)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Concurrent regeneration job conflict for the same paper version.",
        ) from exc

    _record_job_audit(
        db,
        job=job,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN" if actor_user else "SYSTEM",
        event_type="regeneration_job_created",
        to_status="generation_pending",
        note=f"Initiated replacement generation for revoked {orig_pv.version_code}.",
    )
    db.commit()
    db.refresh(job)

    try:
        job = _run_generation_and_stage_approval(
            db,
            job=job,
            exam=exam,
            centre=centre,
            paper=paper,
            original_pv=orig_pv,
            actor_username=actor_username,
            actor_user=actor_user,
        )
    except RegenerationError:
        if raise_on_generation_error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Replacement generation failed constraints cleanly: {job.failure_reason or 'Check bank capacity.'}",
            )

    return get_regeneration_job_detail(db, job.id)


def retry_failed_regeneration_job(
    db: Session,
    *,
    job_id: int,
    actor_user: User | None,
    actor_username: str,
) -> dict[str, Any]:
    job = db.get(RegenerationJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Regeneration job not found.")
    if job.overall_status != "failed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only failed regeneration jobs can be retried (current status: {job.overall_status}).",
        )
    if job.generation_status != "failed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Non-retryable state: retry is restricted to safely retryable generation failures.",
        )

    other_active = db.scalar(
        select(RegenerationJob).where(
            RegenerationJob.original_version_id == job.original_version_id,
            RegenerationJob.overall_status != "failed",
            RegenerationJob.id != job.id,
        )
    )
    if other_active is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Another active job {other_active.job_code} already exists for this paper version.",
        )

    exam = db.get(Exam, job.exam_id)
    centre = db.get(Centre, job.centre_id)
    paper = db.get(Paper, job.original_paper_id)
    orig_pv = db.get(PaperVersion, job.original_version_id)
    assert exam is not None and centre is not None and paper is not None and orig_pv is not None

    job.retry_count += 1
    job.overall_status = "generation_pending"
    job.generation_status = "pending"
    job.activation_status = "pending"
    job.failure_reason = None
    _record_job_audit(
        db,
        job=job,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN",
        event_type="regeneration_job_retried",
        from_status="failed",
        to_status="generation_pending",
        note=f"Super Admin initiated retry #{job.retry_count}.",
    )
    db.commit()

    try:
        _run_generation_and_stage_approval(
            db,
            job=job,
            exam=exam,
            centre=centre,
            paper=paper,
            original_pv=orig_pv,
            actor_username=actor_username,
            actor_user=actor_user,
        )
    except RegenerationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return get_regeneration_job_detail(db, job.id)


def _check_approved_package_unmodified(
    db: Session,
    *,
    job: RegenerationJob,
    pkg: EncryptedPackage,
    kp: KeyProvider | None = None,
    store: PackageStorage | None = None,
) -> tuple[bool, str | None]:
    provider = kp or get_key_provider()
    storage = store or get_package_storage()
    try:
        raw_bytes = storage.get_package(pkg.storage_key)
        _, pub = provider.get_public_verification_key(pkg.signing_key_id)
        pkg_res = verify_stored_package(pkg, raw_bytes, pub)
        if not pkg_res.is_valid:
            return False, f"Package signature/integrity invalid: {'; '.join(pkg_res.failure_reasons)}"
        if job.approved_package_hash and not hmac.compare_digest(pkg.package_hash, job.approved_package_hash):
            return False, "Package hash changed after Trustee approval; approval invalidated."
        return True, None
    except Exception as exc:
        return False, str(exc)


def sync_regeneration_approval_state(
    db: Session,
    *,
    release_request_id: int | None = None,
    job: RegenerationJob | None = None,
) -> RegenerationJob | None:
    """
    Synchronize a RegenerationJob with its linked Trustee ReleaseRequest status, pinning the
    approved package_hash & Merkle root on authorization, or rejecting/invalidating safely.
    """
    target_job = job
    if target_job is None and release_request_id is not None:
        target_job = db.scalar(
            select(RegenerationJob).where(
                RegenerationJob.replacement_release_request_id == release_request_id
            )
        )
    if target_job is None or target_job.replacement_release_request_id is None:
        return target_job

    rel_req = db.get(ReleaseRequest, target_job.replacement_release_request_id)
    if rel_req is None:
        return target_job

    now = _utc_now()
    if rel_req.status in ("rejected", "revoked", "expired") and target_job.approval_status != "rejected":
        prev_st = target_job.overall_status
        target_job.approval_status = "rejected"
        target_job.overall_status = "failed"
        target_job.activation_status = "blocked"
        target_job.failed_at = now
        target_job.failure_reason = f"Trustee ReleaseRequest {rel_req.request_code} became '{rel_req.status}'."
        _record_job_audit(
            db,
            job=target_job,
            actor_username="trustee-release-sync",
            actor_role="SYSTEM",
            event_type="trustee_release_rejected",
            from_status=prev_st,
            to_status="failed",
            note=target_job.failure_reason,
        )
        db.flush()
        return target_job

    if rel_req.status == "authorized" and target_job.approval_status == "awaiting_trustees":
        # Verify >= 3 valid trustee approvals and ReleaseCertificate exist
        cert = db.scalar(select(ReleaseCertificate).where(ReleaseCertificate.release_request_id == rel_req.id))
        valid_approvals = int(
            db.scalar(
                select(func.count(TrusteeApproval.id))
                .join(Trustee, TrusteeApproval.trustee_id == Trustee.id)
                .where(
                    TrusteeApproval.release_request_id == rel_req.id,
                    TrusteeApproval.signature_verified.is_(True),
                    Trustee.status == "active",
                )
            )
            or 0
        )
        pkg = db.get(EncryptedPackage, target_job.replacement_package_id) if target_job.replacement_package_id else None
        reg = db.get(AssignmentRegistry, target_job.replacement_registry_id) if target_job.replacement_registry_id else None
        rep_pv = db.get(PaperVersion, target_job.replacement_version_id) if target_job.replacement_version_id else None
        centre = db.get(Centre, target_job.centre_id)
        if cert is None or valid_approvals < rel_req.quorum_required or pkg is None or reg is None or rep_pv is None or centre is None:
            return target_job

        ok_pkg, err_pkg = _check_approved_package_unmodified(db, job=target_job, pkg=pkg)
        if not ok_pkg:
            target_job.approval_status = "invalidated"
            target_job.overall_status = "failed"
            target_job.failure_reason = err_pkg
            db.flush()
            return target_job

        prev_st = target_job.overall_status
        target_job.approval_status = "approved"
        target_job.approved_package_hash = pkg.package_hash
        target_job.approved_merkle_root = reg.merkle_root
        target_job.trustee_approved_at = now
        rep_pv.status = "released"
        rep_pv.released_at = now

        if centre.connectivity_mode == "offline":
            target_job.is_offline_centre = True
            target_job.offline_contingency_required = True
            target_job.delivery_status = "distribution_pending"
            target_job.overall_status = "distribution_pending"
        else:
            target_job.delivery_status = "pending"
            target_job.overall_status = "approved"

        _record_job_audit(
            db,
            job=target_job,
            actor_username="trustee-quorum",
            actor_role="EXAM_TRUSTEE",
            event_type="trustee_approval_recorded",
            from_status=prev_st,
            to_status=target_job.overall_status,
            note=(
                f"3-of-5 Trustee quorum authorized {rel_req.request_code}. "
                f"Pinned package_hash={pkg.package_hash[:16]}... Merkle={reg.merkle_root[:16]}..."
            ),
            details={"certificate_code": cert.certificate_code, "valid_approvals": valid_approvals},
        )
        db.flush()

    return target_job


def deliver_replacement_package(
    db: Session,
    *,
    job_id: int,
    requesting_centre_id: int | None = None,
    allow_offline_bundle_export_only: bool = False,
    actor_user: User | None = None,
    actor_username: str = "system",
) -> dict[str, Any]:
    job = db.get(RegenerationJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Regeneration job not found.")

    # Auto-sync approval state first if release request was recently authorized
    sync_regeneration_approval_state(db, job=job)
    db.commit()
    db.refresh(job)

    if requesting_centre_id is not None and requesting_centre_id != job.centre_id:
        record_audit_log(
            db,
            action="regeneration_cross_centre_delivery_denied",
            resource_type="regeneration_job",
            resource_id=job.job_code,
            actor_user=actor_user,
            actor_username=actor_username,
            centre_id=requesting_centre_id,
            outcome="denied",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: replacement package delivery is strictly restricted to the authorized centre.",
        )

    centre = db.get(Centre, job.centre_id)
    pkg = db.get(EncryptedPackage, job.replacement_package_id) if job.replacement_package_id else None
    rep_pv = db.get(PaperVersion, job.replacement_version_id) if job.replacement_version_id else None
    reg = db.get(AssignmentRegistry, job.replacement_registry_id) if job.replacement_registry_id else None
    if centre is None or pkg is None or rep_pv is None or reg is None:
        raise HTTPException(status_code=404, detail="Replacement artifacts missing for regeneration job.")

    if job.approval_status != "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot deliver replacement before Trustee 3-of-5 authorization (approval_status={job.approval_status}).",
        )

    ok_pkg, err_pkg = _check_approved_package_unmodified(db, job=job, pkg=pkg)
    if not ok_pkg:
        job.approval_status = "invalidated"
        job.overall_status = "failed"
        job.delivery_status = "failed"
        job.failure_reason = err_pkg
        _record_job_audit(
            db,
            job=job,
            actor_username=actor_username,
            actor_role="SYSTEM",
            event_type="post_approval_integrity_failure",
            to_status="failed",
            note=str(err_pkg),
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(err_pkg))

    raw_bytes = get_package_storage().get_package(pkg.storage_key)
    proof = generate_centre_inclusion_proof(db, reg.id, centre.id)

    if centre.connectivity_mode == "offline":
        job.is_offline_centre = True
        job.offline_contingency_required = True
        job.delivery_status = "distribution_pending"
        job.overall_status = "distribution_pending"
        _record_job_audit(
            db,
            job=job,
            actor_user=actor_user,
            actor_username=actor_username,
            actor_role=actor_user.role_code if actor_user else "SYSTEM",
            event_type="offline_contingency_staged",
            to_status="distribution_pending",
            note="Offline centre remains in distribution_pending; no auto-delivery or activation allowed.",
        )
        db.commit()
        if not allow_offline_bundle_export_only:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Centre {centre.code} is offline. Replacement remains 'distribution_pending'; "
                    "execute out-of-band contingency transfer and return a signed verification acknowledgement upon receipt."
                ),
            )
        detail = get_regeneration_job_detail(db, job.id)
        return {
            **detail,
            "job_code": job.job_code,
            "centre_code": centre.code,
            "delivery_mode": "offline_out_of_band_contingency",
            "overall_status": "distribution_pending",
            "offline_contingency_procedure": (
                "1) Transfer encrypted package envelope & Merkle proof via signed air-gapped media; "
                "2) Verify Ed25519 manifest signature & SHA-256 package hash locally; "
                "3) Supply compact <=200B ReleaseToken upon proctor authorization; "
                "4) Submit device-signed verification acknowledgement upon reconnection."
            ),
            "package_code": pkg.package_code,
            "package_version": pkg.package_version,
            "package_hash": pkg.package_hash,
            "merkle_inclusion_proof": proof,
            "encrypted_envelope": raw_bytes.decode("utf-8"),
        }

    now = _utc_now()
    prev_st = job.overall_status
    job.delivery_status = "delivered"
    job.verification_status = "verification_pending"
    job.overall_status = "delivered"
    job.delivered_at = job.delivered_at or now
    _record_job_audit(
        db,
        job=job,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_user.role_code if actor_user else "SYSTEM",
        event_type="replacement_delivered_awaiting_verification",
        from_status=prev_st,
        to_status="delivered",
        note=f"Delivered encrypted {pkg.package_code} to authorized centre {centre.code}. Verification & signed acknowledgement still required.",
    )
    db.commit()

    detail = get_regeneration_job_detail(db, job.id)
    return {
        **detail,
        "job_code": job.job_code,
        "centre_code": centre.code,
        "delivery_mode": "online_authorized",
        "overall_status": job.overall_status,
        "verification_required": True,
        "paper_id": job.original_paper_id,
        "replacement_version": job.replacement_version_number,
        "package_code": pkg.package_code,
        "package_hash": pkg.package_hash,
        "merkle_root": reg.merkle_root,
        "merkle_inclusion_proof": proof,
        "encrypted_envelope": raw_bytes.decode("utf-8"),
    }


def verify_and_acknowledge_replacement(
    db: Session,
    *,
    job_id: int,
    acting_centre_id: int,
    device_uid: str,
    observed_package_hash: str,
    nonce: str,
    ack_signature_b64: str,
    actor_user: User | None = None,
    actor_username: str = "centre-agent",
) -> dict[str, Any]:
    job = db.get(RegenerationJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Regeneration job not found.")

    if acting_centre_id != job.centre_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: cannot verify or acknowledge a replacement belonging to another centre.",
        )

    sync_regeneration_approval_state(db, job=job)
    centre = db.get(Centre, job.centre_id)
    orig_pv = db.get(PaperVersion, job.original_version_id)
    rep_pv = db.get(PaperVersion, job.replacement_version_id) if job.replacement_version_id else None
    pkg = db.get(EncryptedPackage, job.replacement_package_id) if job.replacement_package_id else None
    reg = db.get(AssignmentRegistry, job.replacement_registry_id) if job.replacement_registry_id else None
    assert centre is not None and orig_pv is not None

    if job.approval_status != "approved" or rep_pv is None or pkg is None or reg is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Replacement has not completed Trustee approval or package artifacts are missing.",
        )

    if orig_pv.status != "revoked":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Previous version {orig_pv.version_code} is not revoked.",
        )

    if job.delivery_status not in ("delivered", "distribution_pending"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Replacement must be delivered or staged before centre acknowledgement.",
        )

    dev = db.scalar(select(SecurityDevice).where(SecurityDevice.device_uid == device_uid.strip()))
    if dev is None or dev.centre_id != centre.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unregistered or cross-centre signing device rejected for receipt acknowledgement.",
        )
    if dev.registration_status != "active" or dev.quarantined:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Device {dev.device_code} cannot acknowledge replacement (status={dev.registration_status}, quarantined={dev.quarantined}).",
        )

    ok_pkg, err_pkg = _check_approved_package_unmodified(db, job=job, pkg=pkg)
    if not ok_pkg:
        job.verification_status = "failed"
        job.approval_status = "invalidated"
        job.overall_status = "failed"
        job.failure_reason = err_pkg
        _record_job_audit(
            db,
            job=job,
            actor_user=actor_user,
            actor_username=actor_username,
            actor_role="CENTRE_ADMIN" if actor_user else "SYSTEM",
            event_type="centre_verification_failed",
            to_status="failed",
            note=str(err_pkg),
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(err_pkg))

    if not hmac.compare_digest(observed_package_hash.strip().lower(), pkg.package_hash.lower()):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Observed package hash does not match approved replacement package.",
        )

    # Anti-replay nonce check + Ed25519 receipt signature check
    if len(nonce.strip()) < 8:
        raise HTTPException(status_code=422, detail="Acknowledgement nonce must be at least 8 characters.")
    dup_nonce = db.scalar(
        select(SecurityAgentNonce.id).where(
            SecurityAgentNonce.device_id == dev.id,
            SecurityAgentNonce.nonce == f"ack:{nonce.strip()}",
        )
    )
    if dup_nonce is not None:
        raise HTTPException(status_code=409, detail="Replayed acknowledgement nonce rejected.")

    ack_ok = verify_regeneration_ack_signature(
        public_key_pem=dev.public_key_pem,
        signature_b64=ack_signature_b64.strip(),
        job_uid=job.job_uid,
        centre_id=centre.id,
        paper_id=job.original_paper_id,
        replacement_version=rep_pv.version_number,
        package_hash=pkg.package_hash,
        merkle_root=reg.merkle_root,
        nonce=nonce.strip(),
    )
    if not ack_ok:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid centre Ed25519 receipt acknowledgement signature.",
        )

    now = _utc_now()
    db.add(
        SecurityAgentNonce(
            device_id=dev.id,
            nonce=f"ack:{nonce.strip()}",
            expires_at=now,
        )
    )

    prev_st = job.overall_status
    job.delivery_status = "delivered"
    job.delivered_at = job.delivered_at or now
    job.verification_status = "verified"
    job.verified_at = now
    job.activation_status = "ready_for_activation"
    job.overall_status = "ready_for_activation"
    job.ack_device_id = dev.id
    job.ack_nonce = nonce.strip()
    job.ack_signature_b64 = ack_signature_b64.strip()
    job.ack_payload_json = {
        "device_uid": dev.device_uid,
        "device_code": dev.device_code,
        "package_hash": pkg.package_hash,
        "merkle_root": reg.merkle_root,
        "verified_at": now.isoformat(),
    }
    rep_pv.status = "verified" if rep_pv.status == "verified" else "released"

    _record_job_audit(
        db,
        job=job,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_user.role_code if actor_user else "CENTRE_AGENT",
        event_type="centre_verification_acknowledged",
        from_status=prev_st,
        to_status="ready_for_activation",
        note=f"Centre {centre.code} (device {dev.device_code}) cryptographically verified & acknowledged {rep_pv.version_code}.",
        details={"package_hash": pkg.package_hash, "device_code": dev.device_code},
    )
    record_audit_log(
        db,
        action="regeneration_centre_acknowledged",
        resource_type="regeneration_job",
        resource_id=job.job_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_user.role_code if actor_user else "CENTRE_AGENT",
        centre_id=centre.id,
        outcome="success",
        details={"device_code": dev.device_code, "package_hash": pkg.package_hash},
    )
    db.commit()
    return get_regeneration_job_detail(db, job.id)


def activate_replacement_version(
    db: Session,
    *,
    job_id: int,
    actor_user: User | None,
    actor_username: str,
    activation_note: str | None = None,
) -> dict[str, Any]:
    """
    Controlled, transactional activation of a replacement paper version.
    Enforces all 6 prerequisites:
      1. Generation completed (`generated`)
      2. Trustee approval & ReleaseRequest authorized (`approved`, `authorized`)
      3. Package integrity & post-approval hash match verified
      4. Centre authorization verified (not quarantined, active)
      5. Centre signed receipt acknowledgement verified (`verified`)
      6. Authorized Super Admin invocation; original compromised version stays `revoked`.
    """
    job = db.get(RegenerationJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Regeneration job not found.")

    sync_regeneration_approval_state(db, job=job)
    if job.overall_status == "active":
        raise HTTPException(status_code=409, detail="Replacement version is already active.")

    if job.generation_status != "generated":
        raise HTTPException(status_code=409, detail="Prerequisite failed: generation not completed.")
    if job.approval_status != "approved":
        raise HTTPException(status_code=409, detail="Prerequisite failed: 3-of-5 trustee approval required.")
    if job.delivery_status != "delivered" or job.verification_status != "verified" or not job.ack_signature_b64:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Prerequisite failed: centre verification & signed receipt acknowledgement required before activation.",
        )

    centre = db.get(Centre, job.centre_id)
    paper = db.get(Paper, job.original_paper_id)
    orig_pv = db.get(PaperVersion, job.original_version_id)
    rep_pv = db.get(PaperVersion, job.replacement_version_id) if job.replacement_version_id else None
    pkg = db.get(EncryptedPackage, job.replacement_package_id) if job.replacement_package_id else None
    rel_req = db.get(ReleaseRequest, job.replacement_release_request_id) if job.replacement_release_request_id else None

    if centre is None or paper is None or orig_pv is None or rep_pv is None or pkg is None or rel_req is None:
        raise HTTPException(status_code=404, detail="Replacement artifacts missing.")
    if orig_pv.status != "revoked":
        raise HTTPException(status_code=409, detail="Original version must remain revoked before activation.")
    if not centre.is_active or centre.quarantined:
        raise HTTPException(
            status_code=409,
            detail=f"Centre {centre.code} must be active and cleared of centre-level quarantine before activation.",
        )
    if rel_req.status != "authorized":
        raise HTTPException(status_code=409, detail=f"ReleaseRequest {rel_req.request_code} is '{rel_req.status}', not 'authorized'.")

    ok_pkg, err_pkg = _check_approved_package_unmodified(db, job=job, pkg=pkg)
    if not ok_pkg:
        raise HTTPException(status_code=409, detail=str(err_pkg))

    pvqs = list(
        db.scalars(
            select(PaperVersionQuestion)
            .where(PaperVersionQuestion.paper_version_id == rep_pv.id)
            .order_by(PaperVersionQuestion.position.asc())
        ).all()
    )
    if len(pvqs) != paper.total_questions:
        raise HTTPException(status_code=422, detail="Replacement version question snapshot is incomplete.")

    now = _utc_now()
    try:
        # 1. Keep original v1 strictly REVOKED & immutable, switch Paper.current_version -> v2
        orig_pv.is_current = False
        rep_pv.status = "active"
        rep_pv.is_current = True
        rep_pv.activated_at = now

        paper.current_version = rep_pv.version_number
        paper.version_status = "active"
        paper.question_set_hash = rep_pv.question_set_hash or paper.question_set_hash
        paper.easy_count = rep_pv.easy_count if rep_pv.easy_count is not None else paper.easy_count
        paper.medium_count = rep_pv.medium_count if rep_pv.medium_count is not None else paper.medium_count
        paper.hard_count = rep_pv.hard_count if rep_pv.hard_count is not None else paper.hard_count
        paper.max_setter_count = rep_pv.max_setter_count if rep_pv.max_setter_count is not None else paper.max_setter_count
        paper.distinct_setters = rep_pv.distinct_setters if rep_pv.distinct_setters is not None else paper.distinct_setters
        paper.merkle_registry_id = job.replacement_registry_id or paper.merkle_registry_id
        rep_leaf = (
            db.scalar(
                select(AssignmentRegistryLeaf).where(
                    AssignmentRegistryLeaf.registry_id == job.replacement_registry_id,
                    AssignmentRegistryLeaf.centre_id == centre.id,
                    AssignmentRegistryLeaf.paper_id == paper.id,
                )
            )
            if job.replacement_registry_id is not None
            else None
        )
        if rep_leaf is not None:
            paper.merkle_leaf_hash = rep_leaf.leaf_hash
        paper.merkle_root = job.approved_merkle_root or paper.merkle_root
        paper.release_request_id = rel_req.id
        paper.lifecycle_status = "RELEASED"
        paper.released_at = now

        # 2. Switch live PaperQuestion delivery pointers to replacement v2 (while v1 remains intact in paper_version_questions & .packages/)
        db.execute(delete(PaperQuestion).where(PaperQuestion.paper_id == paper.id))
        db.execute(
            insert(PaperQuestion).values(
                [
                    {
                        "paper_id": paper.id,
                        "question_id": q.question_id,
                        "position": q.position,
                        "marks": q.marks,
                    }
                    for q in pvqs
                ]
            )
        )

        # 3. Reopen locked sessions at this centre for new replacement delivery (without altering already-submitted assignments)
        locked_sessions = list(
            db.scalars(
                select(ExamSession).where(
                    ExamSession.paper_id == paper.id,
                    ExamSession.centre_id == centre.id,
                    ExamSession.status == "locked",
                )
            ).all()
        )
        for sess in locked_sessions:
            sess.status = "live"

        centre_sess_ids = list(
            db.scalars(
                select(ExamSession.id).where(
                    ExamSession.centre_id == centre.id,
                    ExamSession.exam_id == paper.exam_id,
                )
            ).all()
        )
        if centre_sess_ids:
            db.execute(
                update(ExaminationAssignment)
                .where(
                    ExaminationAssignment.exam_id == paper.exam_id,
                    ExaminationAssignment.submission_status == "not_started",
                    (ExaminationAssignment.paper_id == paper.id)
                    | (ExaminationAssignment.session_id.in_(centre_sess_ids)),
                )
                .values(paper_version_number=rep_pv.version_number, paper_id=paper.id)
            )

        job.activation_status = "active"
        job.overall_status = "active"
        job.activated_at = now
        job.activated_by_username = actor_username

        _record_job_audit(
            db,
            job=job,
            actor_user=actor_user,
            actor_username=actor_username,
            actor_role="SUPER_ADMIN",
            event_type="replacement_version_activated",
            from_status="ready_for_activation",
            to_status="active",
            note=(
                activation_note
                or f"Activated replacement {rep_pv.version_code} at {centre.code}; {orig_pv.version_code} remains permanently revoked."
            ),
            details={"reopened_sessions": len(locked_sessions), "package_hash": pkg.package_hash},
        )
        db.add(
            CentreReleaseEvent(
                exam_id=paper.exam_id,
                centre_id=centre.id,
                release_request_id=rel_req.id,
                package_id=pkg.id,
                event_type="replacement_version_activated",
                mode=centre.connectivity_mode,
                outcome="success",
                details={
                    "job_code": job.job_code,
                    "paper_code": paper.paper_code,
                    "active_version": rep_pv.version_number,
                    "revoked_version": orig_pv.version_number,
                },
            )
        )
        record_audit_log(
            db,
            action="regeneration_version_activated",
            resource_type="paper_version",
            resource_id=rep_pv.version_code,
            actor_user=actor_user,
            actor_username=actor_username,
            actor_role="SUPER_ADMIN",
            centre_id=centre.id,
            outcome="success",
            details={
                "regeneration_job_code": job.job_code,
                "original_revoked_version": orig_pv.version_number,
                "package_hash": pkg.package_hash,
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return get_regeneration_job_detail(db, job.id)


def _job_to_dict(db: Session, job: RegenerationJob) -> dict[str, Any]:
    centre = db.get(Centre, job.centre_id)
    paper = db.get(Paper, job.original_paper_id)
    exam = db.get(Exam, job.exam_id)
    orig_pv = db.get(PaperVersion, job.original_version_id)
    rep_pv = db.get(PaperVersion, job.replacement_version_id) if job.replacement_version_id else None
    pkg = db.get(EncryptedPackage, job.replacement_package_id) if job.replacement_package_id else None
    inc = db.get(SecurityIncident, job.incident_id) if job.incident_id else None
    rel_req = db.get(ReleaseRequest, job.replacement_release_request_id) if job.replacement_release_request_id else None

    trustee_approvals_count = 0
    if rel_req is not None:
        trustee_approvals_count = int(
            db.scalar(
                select(func.count(TrusteeApproval.id))
                .join(Trustee, TrusteeApproval.trustee_id == Trustee.id)
                .where(
                    TrusteeApproval.release_request_id == rel_req.id,
                    TrusteeApproval.signature_verified.is_(True),
                    Trustee.status == "active",
                )
            )
            or 0
        )

    return {
        "id": job.id,
        "job_uid": job.job_uid,
        "job_code": job.job_code,
        "exam_id": job.exam_id,
        "exam_code": exam.code if exam else None,
        "centre_id": job.centre_id,
        "centre_code": centre.code if centre else None,
        "centre_name": centre.name if centre else None,
        "connectivity_mode": centre.connectivity_mode if centre else None,
        "incident_id": job.incident_id,
        "incident_code": inc.incident_code if inc else None,
        "containment_request_id": job.containment_request_id,
        "original_paper_id": job.original_paper_id,
        "paper_code": paper.paper_code if paper else None,
        "original_version_id": job.original_version_id,
        "original_version_code": orig_pv.version_code if orig_pv else None,
        "original_version_number": job.original_version_number,
        "original_version_status": orig_pv.status if orig_pv else None,
        "replacement_version_id": job.replacement_version_id,
        "replacement_version_code": rep_pv.version_code if rep_pv else None,
        "replacement_version_number": job.replacement_version_number,
        "replacement_version_status": rep_pv.status if rep_pv else None,
        "replacement_package_id": job.replacement_package_id,
        "replacement_package_code": pkg.package_code if pkg else None,
        "replacement_package_hash": pkg.package_hash if pkg else None,
        "replacement_registry_id": job.replacement_registry_id,
        "replacement_release_request_id": job.replacement_release_request_id,
        "release_request_code": rel_req.request_code if rel_req else None,
        "release_request_status": rel_req.status if rel_req else None,
        "trustee_approvals_count": trustee_approvals_count,
        "trustee_quorum_required": rel_req.quorum_required if rel_req else 3,
        "overall_status": job.overall_status,
        "generation_status": job.generation_status,
        "approval_status": job.approval_status,
        "delivery_status": job.delivery_status,
        "verification_status": job.verification_status,
        "activation_status": job.activation_status,
        "is_offline_centre": job.is_offline_centre,
        "offline_contingency_required": job.offline_contingency_required,
        "offline_contingency_note": job.offline_contingency_note,
        "overlap_with_compromised_count": job.overlap_with_compromised_count,
        "constraints_summary": job.constraints_summary_json,
        "approved_package_hash": job.approved_package_hash,
        "approved_merkle_root": job.approved_merkle_root,
        "trustee_approved_at": job.trustee_approved_at.isoformat() if job.trustee_approved_at else None,
        "delivered_at": job.delivered_at.isoformat() if job.delivered_at else None,
        "verified_at": job.verified_at.isoformat() if job.verified_at else None,
        "activated_at": job.activated_at.isoformat() if job.activated_at else None,
        "failed_at": job.failed_at.isoformat() if job.failed_at else None,
        "failure_reason": job.failure_reason,
        "retry_count": job.retry_count,
        "initiated_by_username": job.initiated_by_username,
        "activated_by_username": job.activated_by_username,
        "ack_payload": job.ack_payload_json,
        "created_at": job.created_at.isoformat(),
        "updated_at": job.updated_at.isoformat(),
    }


def get_regeneration_overview(db: Session) -> dict[str, Any]:
    # Refresh any awaiting jobs whose ReleaseRequest became authorized/rejected
    awaiting = list(
        db.scalars(select(RegenerationJob).where(RegenerationJob.approval_status == "awaiting_trustees")).all()
    )
    changed = False
    for j in awaiting:
        prev = j.approval_status
        sync_regeneration_approval_state(db, job=j)
        if j.approval_status != prev:
            changed = True
    if changed:
        db.commit()

    jobs = list(db.scalars(select(RegenerationJob)).all())
    return {
        "total_jobs": len(jobs),
        "active_jobs": sum(1 for j in jobs if j.overall_status not in ("active", "failed")),
        "generated_replacements": sum(1 for j in jobs if j.generation_status == "generated"),
        "awaiting_approval": sum(1 for j in jobs if j.overall_status == "awaiting_approval"),
        "awaiting_delivery": sum(1 for j in jobs if j.overall_status in ("approved", "distribution_pending")),
        "awaiting_verification": sum(1 for j in jobs if j.overall_status in ("delivered", "verification_pending")),
        "ready_for_activation": sum(1 for j in jobs if j.overall_status == "ready_for_activation"),
        "activated_replacements": sum(1 for j in jobs if j.overall_status == "active"),
        "failed_jobs": sum(1 for j in jobs if j.overall_status == "failed"),
    }


def list_regeneration_jobs(
    db: Session,
    *,
    centre_id: int | None = None,
    status_filter: str | None = None,
) -> list[dict[str, Any]]:
    awaiting = list(
        db.scalars(select(RegenerationJob).where(RegenerationJob.approval_status == "awaiting_trustees")).all()
    )
    changed = False
    for j in awaiting:
        prev = j.approval_status
        sync_regeneration_approval_state(db, job=j)
        if j.approval_status != prev:
            changed = True
    if changed:
        db.commit()

    stmt = select(RegenerationJob)
    if centre_id is not None:
        stmt = stmt.where(RegenerationJob.centre_id == centre_id)
    if status_filter and status_filter != "all":
        stmt = stmt.where(RegenerationJob.overall_status == status_filter)
    rows = list(db.scalars(stmt.order_by(RegenerationJob.created_at.desc(), RegenerationJob.id.desc())).all())
    return [_job_to_dict(db, j) for j in rows]


def get_regeneration_job_detail(db: Session, job_id: int) -> dict[str, Any]:
    job = db.get(RegenerationJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Regeneration job not found.")
    if job.approval_status == "awaiting_trustees":
        prev = job.approval_status
        sync_regeneration_approval_state(db, job=job)
        if job.approval_status != prev:
            db.commit()
            db.refresh(job)

    audits = list(
        db.scalars(
            select(RegenerationAuditEvent)
            .where(RegenerationAuditEvent.regeneration_job_id == job.id)
            .order_by(RegenerationAuditEvent.created_at.asc(), RegenerationAuditEvent.id.asc())
        ).all()
    )
    return {
        "job": _job_to_dict(db, job),
        "audit_timeline": [
            {
                "id": a.id,
                "actor_username": a.actor_username,
                "actor_role": a.actor_role,
                "event_type": a.event_type,
                "from_status": a.from_status,
                "to_status": a.to_status,
                "note": a.note,
                "details": a.details_json,
                "created_at": a.created_at.isoformat(),
            }
            for a in audits
        ],
    }
