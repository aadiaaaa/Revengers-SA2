from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.models import (
    AssignmentRegistry,
    AssignmentRegistryCommitment,
    AssignmentRegistryLeaf,
    Centre,
    EncryptedPackage,
    Exam,
    GenerationJob,
    Paper,
)
from app.services.key_manager import KeyProvider, get_key_provider
from app.services.merkle_proof import build_inclusion_proof
from app.services.merkle_tree import (
    BinaryMerkleTree,
    build_canonical_assignment_record,
    compute_leaf_hash,
)
from app.services.root_signer import (
    CommitmentArchive,
    build_root_commitment,
    compute_commitment_hash,
    get_commitment_archive,
    sign_root_commitment,
)


class RegistryConflictError(Exception):
    """Raised when attempting to silently overwrite an already-committed registry."""


class RegistryValidationError(Exception):
    """Raised when papers or encrypted packages are missing or correction metadata is invalid."""


def resolve_exam_and_job_for_registry(
    db: Session, exam_id: int | None, job_id: int | None
) -> tuple[Exam, GenerationJob]:
    if job_id is not None:
        job = db.get(GenerationJob, job_id)
        if job is None:
            raise RegistryValidationError(f"Generation job #{job_id} not found.")
        exam = db.get(Exam, job.exam_id)
        if exam is None:
            raise RegistryValidationError(f"Exam #{job.exam_id} not found.")
        return exam, job

    if exam_id is not None:
        exam = db.get(Exam, exam_id)
        if exam is None:
            raise RegistryValidationError(f"Exam #{exam_id} not found.")
        target_job_id = exam.active_job_id or db.scalar(
            select(GenerationJob.id)
            .where(GenerationJob.exam_id == exam.id, GenerationJob.status == "completed")
            .order_by(GenerationJob.id.desc())
            .limit(1)
        )
        if target_job_id is None:
            raise RegistryValidationError(f"Exam {exam.code} has no completed Paper Factory generation job.")
        job = db.get(GenerationJob, target_job_id)
        assert job is not None
        return exam, job

    latest_job = db.scalar(
        select(GenerationJob)
        .where(GenerationJob.status == "completed")
        .order_by(GenerationJob.id.desc())
        .limit(1)
    )
    if latest_job is None:
        raise RegistryValidationError("No completed Paper Factory generation job found.")
    exam = db.get(Exam, latest_job.exam_id)
    assert exam is not None
    return exam, latest_job


def commit_assignment_registry(
    db: Session,
    *,
    exam_id: int | None = None,
    job_id: int | None = None,
    create_new_version: bool = False,
    correction_reason: str | None = None,
    initiated_by: str = "system-custodian",
    key_provider: KeyProvider | None = None,
    archive: CommitmentArchive | None = None,
    update_live_papers: bool = True,
) -> AssignmentRegistry:
    """
    Commit an immutable Merkle assignment registry for all centre papers and
    their Feature 2 encrypted packages, sign the root commitment with Ed25519,
    and persist an independent commitment bundle outside PostgreSQL.
    """
    kp = key_provider or get_key_provider()
    arch = archive or get_commitment_archive()

    exam, job = resolve_exam_and_job_for_registry(db, exam_id, job_id)
    if job.status != "completed":
        raise RegistryValidationError(f"Generation job #{job.id} is not completed (status={job.status}).")

    existing_latest = db.scalar(
        select(AssignmentRegistry)
        .where(AssignmentRegistry.exam_id == exam.id)
        .order_by(AssignmentRegistry.registry_version.desc())
        .limit(1)
    )

    if existing_latest is not None:
        if not create_new_version:
            raise RegistryConflictError(
                f"Registry v{existing_latest.registry_version} is already committed for exam {exam.code}. "
                "Immutable registries cannot be overwritten; pass create_new_version=true with a correction_reason."
            )
        if not correction_reason or not correction_reason.strip():
            raise RegistryValidationError(
                "A non-empty correction_reason is required when creating a new registry version."
            )

    next_version = (existing_latest.registry_version + 1) if existing_latest else 1
    previous_id = existing_latest.id if existing_latest else None

    # Fetch all papers for the job and their latest encrypted package
    paper_rows = db.execute(
        select(Paper, Centre)
        .join(Centre, Paper.centre_id == Centre.id)
        .where(Paper.job_id == job.id)
        .order_by(Centre.id.asc(), Paper.id.asc())
    ).all()
    if not paper_rows:
        raise RegistryValidationError(f"Generation job #{job.id} contains no papers.")

    paper_ids = [p.id for p, _ in paper_rows]
    pkg_rows = db.scalars(
        select(EncryptedPackage)
        .where(EncryptedPackage.paper_id.in_(paper_ids))
        .order_by(EncryptedPackage.paper_id.asc(), EncryptedPackage.package_version.desc())
    ).all()
    latest_pkg_by_paper: dict[int, EncryptedPackage] = {}
    for pkg in pkg_rows:
        if pkg.paper_id not in latest_pkg_by_paper:
            latest_pkg_by_paper[pkg.paper_id] = pkg

    missing_centres: list[str] = []
    raw_records: list[dict[str, Any]] = []
    for paper, centre in paper_rows:
        pkg = latest_pkg_by_paper.get(paper.id)
        if pkg is None or pkg.encryption_status != "encrypted":
            missing_centres.append(centre.code)
            continue
        raw_records.append(
            build_canonical_assignment_record(
                exam_id=exam.id,
                centre_id=centre.id,
                paper_id=paper.id,
                package_id=pkg.id,
                package_version=pkg.package_version,
                question_set_hash=pkg.question_set_hash or paper.question_set_hash,
                encrypted_package_hash=pkg.package_hash,
                registry_version=next_version,
            )
        )

    if missing_centres:
        sample = ", ".join(missing_centres[:5])
        raise RegistryValidationError(
            f"{len(missing_centres)} centre paper(s) lack encrypted packages (e.g., {sample}). "
            "Encrypt all centre packages in Feature 2 before committing the Merkle registry."
        )

    tree, sorted_records = BinaryMerkleTree.from_records(raw_records)
    now = datetime.now(timezone.utc)
    registry_code = f"REG-{exam.code}-J{job.id:03d}-V{next_version:02d}"

    # Mark previous committed version as superseded without mutating its leaves or commitment
    if existing_latest is not None and existing_latest.status == "committed":
        existing_latest.status = "superseded"

    registry = AssignmentRegistry(
        registry_code=registry_code,
        exam_id=exam.id,
        job_id=job.id,
        registry_version=next_version,
        merkle_root=tree.root,
        leaf_count=len(sorted_records),
        status="committed",
        previous_registry_id=previous_id,
        correction_reason=correction_reason.strip() if correction_reason else None,
        initiated_by=initiated_by.strip() or "system-custodian",
        created_at=now,
    )
    db.add(registry)
    db.flush()

    leaf_rows = [
        {
            "registry_id": registry.id,
            "exam_id": rec["exam_id"],
            "centre_id": rec["centre_id"],
            "paper_id": rec["paper_id"],
            "package_id": rec["package_id"],
            "package_version": rec["package_version"],
            "question_set_hash": rec["question_set_hash"],
            "encrypted_package_hash": rec["encrypted_package_hash"],
            "canonical_record": rec,
            "leaf_hash": compute_leaf_hash(rec),
            "leaf_index": idx,
        }
        for idx, rec in enumerate(sorted_records)
    ]
    for start in range(0, len(leaf_rows), 1000):
        db.execute(insert(AssignmentRegistryLeaf).values(leaf_rows[start : start + 1000]))

    signing_key_id, priv_key = kp.get_registry_signing_key()
    commitment_obj = build_root_commitment(
        exam_id=exam.id,
        registry_id=registry.id,
        registry_version=next_version,
        merkle_root=tree.root,
        leaf_count=len(sorted_records),
        signing_key_id=signing_key_id,
        created_at=now,
    )
    signature_b64 = sign_root_commitment(commitment_obj, priv_key)
    commitment_hash = compute_commitment_hash(commitment_obj)
    archive_ref = f"arc-exam{exam.id}-reg{registry.id}-v{next_version}-{commitment_hash[:12]}.json"

    archive_bundle = {
        "archive_ref": archive_ref,
        "registry_code": registry_code,
        "commitment": commitment_obj,
        "commitment_hash": commitment_hash,
        "signature_b64": signature_b64,
        "signing_key_id": signing_key_id,
    }
    arch.archive_commitment(archive_ref, archive_bundle)

    db_commitment = AssignmentRegistryCommitment(
        registry_id=registry.id,
        signing_key_id=signing_key_id,
        signature_algorithm="Ed25519",
        signature_b64=signature_b64,
        canonical_commitment=commitment_obj,
        commitment_hash=commitment_hash,
        archive_ref=archive_ref,
        verification_status="verified",
        last_verified_at=now,
        created_at=now,
    )
    db.add(db_commitment)

    if update_live_papers:
        leaf_hash_by_paper = {row["paper_id"]: row["leaf_hash"] for row in leaf_rows}
        for paper, _ in paper_rows:
            lh = leaf_hash_by_paper.get(paper.id)
            if lh is not None:
                paper.merkle_registry_id = registry.id
                paper.merkle_leaf_hash = lh
                paper.merkle_root = tree.root
                paper.merkle_registered_at = paper.merkle_registered_at or now
                if paper.lifecycle_status == "GENERATED":
                    paper.lifecycle_status = "MERKLE_REGISTERED"

    db.commit()
    db.refresh(registry)
    return registry


def generate_centre_inclusion_proof(
    db: Session,
    registry_id: int,
    centre_id: int,
) -> dict[str, Any]:
    registry = db.get(AssignmentRegistry, registry_id)
    if registry is None:
        raise RegistryValidationError(f"Assignment registry #{registry_id} not found.")

    leaves = list(
        db.scalars(
            select(AssignmentRegistryLeaf)
            .where(AssignmentRegistryLeaf.registry_id == registry.id)
            .order_by(AssignmentRegistryLeaf.leaf_index.asc())
        ).all()
    )
    if not leaves:
        raise RegistryValidationError(f"Registry #{registry_id} has no committed leaves.")

    target_leaf = next((lf for lf in leaves if lf.centre_id == centre_id), None)
    if target_leaf is None:
        raise RegistryValidationError(
            f"Centre #{centre_id} has no assignment in registry {registry.registry_code}."
        )

    tree = BinaryMerkleTree([lf.leaf_hash for lf in leaves])
    proof = build_inclusion_proof(
        tree=tree,
        leaf_index=target_leaf.leaf_index,
        assignment_record=target_leaf.canonical_record,
        registry_version=registry.registry_version,
    )

    centre = db.get(Centre, centre_id)
    commitment = db.scalar(
        select(AssignmentRegistryCommitment).where(AssignmentRegistryCommitment.registry_id == registry.id)
    )
    return {
        **proof,
        "registry_id": registry.id,
        "registry_code": registry.registry_code,
        "centre_code": centre.code if centre else "",
        "centre_name": centre.name if centre else "",
        "signing_key_id": commitment.signing_key_id if commitment else None,
        "root_signature_b64": commitment.signature_b64 if commitment else None,
    }
