from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hmac
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AssignmentRegistry,
    AssignmentRegistryCommitment,
    AssignmentRegistryLeaf,
    Centre,
    EncryptedPackage,
    Paper,
    PaperVersion,
)
from app.services.key_manager import KeyProvider, get_key_provider
from app.services.merkle_tree import BinaryMerkleTree, compute_leaf_hash
from app.services.root_signer import (
    CommitmentArchive,
    CommitmentArchiveError,
    compute_commitment_hash,
    get_commitment_archive,
    verify_root_commitment_signature,
)


@dataclass
class RegistryIntegrityReport:
    registry_id: int
    registry_code: str
    exam_id: int
    registry_version: int
    is_valid: bool
    commitment_signature_valid: bool
    archive_matches_db: bool
    merkle_tree_reconstructed_valid: bool
    live_assignments_match: bool
    trusted_merkle_root: str
    reconstructed_merkle_root: str
    leaf_count: int
    mismatches: list[dict[str, Any]]
    failure_reasons: list[str]
    verified_at: datetime


def verify_registry_integrity(
    db: Session,
    registry_id: int,
    *,
    trusted_commitment_bundle: dict[str, Any] | None = None,
    key_provider: KeyProvider | None = None,
    archive: CommitmentArchive | None = None,
) -> RegistryIntegrityReport:
    """
    Perform full 3-layer tamper-evident verification of a committed Merkle registry:
    1. Independent Commitment Archive & Ed25519 Signature Verification (detects DB root replacement).
    2. Stored Leaves -> Canonical Leaf Hash & Merkle Root Reconstruction (detects leaf row tampering).
    3. Live Feature 1/2 Paper & EncryptedPackage Cross-Check (detects silent post-commit assignment or hash drift).
    """
    kp = key_provider or get_key_provider()
    arch = archive or get_commitment_archive()
    now = datetime.now(timezone.utc)

    registry = db.get(AssignmentRegistry, registry_id)
    if registry is None:
        raise ValueError(f"Assignment registry #{registry_id} not found.")

    db_commitment = db.scalar(
        select(AssignmentRegistryCommitment).where(AssignmentRegistryCommitment.registry_id == registry.id)
    )
    if db_commitment is None:
        raise ValueError(f"Registry #{registry_id} has no signed commitment record.")

    failure_reasons: list[str] = []
    mismatches: list[dict[str, Any]] = []

    # Layer 1: Independent Archive & Ed25519 Signature Check
    archive_bundle = trusted_commitment_bundle
    if archive_bundle is None:
        try:
            archive_bundle = arch.load_commitment(db_commitment.archive_ref)
        except CommitmentArchiveError as exc:
            failure_reasons.append(str(exc))
            archive_bundle = None

    commitment_signature_valid = False
    archive_matches_db = False
    trusted_root = registry.merkle_root

    if archive_bundle is not None:
        arch_commitment = archive_bundle.get("commitment", {})
        arch_sig = archive_bundle.get("signature_b64", "")
        arch_key_id = arch_commitment.get("signing_key_id")
        trusted_root = str(arch_commitment.get("merkle_root", "")).lower()

        try:
            _, pub_key = kp.get_registry_public_verification_key(arch_key_id)
            commitment_signature_valid = verify_root_commitment_signature(arch_commitment, arch_sig, pub_key)
        except Exception as exc:
            failure_reasons.append(f"Registry public verification key error: {exc}")
            commitment_signature_valid = False

        if not commitment_signature_valid:
            failure_reasons.append("Archived Ed25519 root commitment signature verification failed.")

        # Check DB commitment & registry match the independently archived signed commitment
        arch_hash = compute_commitment_hash(arch_commitment)
        db_sig_valid = False
        try:
            _, db_pub_key = kp.get_registry_public_verification_key(db_commitment.signing_key_id)
            db_sig_valid = verify_root_commitment_signature(
                db_commitment.canonical_commitment, db_commitment.signature_b64, db_pub_key
            )
        except Exception:
            db_sig_valid = False

        if not db_sig_valid:
            failure_reasons.append("Database commitment row signature verification failed.")

        archive_matches_db = (
            hmac.compare_digest(trusted_root, registry.merkle_root.lower())
            and hmac.compare_digest(arch_hash, db_commitment.commitment_hash.lower())
            and hmac.compare_digest(arch_sig, db_commitment.signature_b64)
            and arch_commitment.get("exam_id") == registry.exam_id
            and arch_commitment.get("registry_id") == registry.id
            and arch_commitment.get("registry_version") == registry.registry_version
            and arch_commitment.get("leaf_count") == registry.leaf_count
        )
        if not archive_matches_db:
            failure_reasons.append(
                "Database registry root or commitment does not match independently archived signed commitment."
            )
    else:
        # Even if archive missing, still check DB signature
        try:
            _, db_pub_key = kp.get_registry_public_verification_key(db_commitment.signing_key_id)
            commitment_signature_valid = verify_root_commitment_signature(
                db_commitment.canonical_commitment, db_commitment.signature_b64, db_pub_key
            )
        except Exception:
            commitment_signature_valid = False

    # Layer 2: Recompute every leaf hash from canonical_record & reconstruct Merkle tree
    leaves = list(
        db.scalars(
            select(AssignmentRegistryLeaf)
            .where(AssignmentRegistryLeaf.registry_id == registry.id)
            .order_by(AssignmentRegistryLeaf.leaf_index.asc())
        ).all()
    )

    recomputed_hashes: list[str] = []
    leaf_tampered = False
    for lf in leaves:
        expected_lh = compute_leaf_hash(lf.canonical_record)
        recomputed_hashes.append(expected_lh)
        if not hmac.compare_digest(expected_lh, lf.leaf_hash.lower()):
            leaf_tampered = True
            mismatches.append(
                {
                    "layer": "leaf_hash",
                    "centre_id": lf.centre_id,
                    "paper_id": lf.paper_id,
                    "reason": "Stored leaf_hash does not match recomputed canonical assignment hash.",
                }
            )

    reconstructed_root = ""
    merkle_tree_reconstructed_valid = False
    if recomputed_hashes:
        tree = BinaryMerkleTree(recomputed_hashes)
        reconstructed_root = tree.root
        merkle_tree_reconstructed_valid = (
            not leaf_tampered
            and len(leaves) == registry.leaf_count
            and hmac.compare_digest(reconstructed_root, trusted_root)
        )
        if not merkle_tree_reconstructed_valid:
            failure_reasons.append(
                "Reconstructed Merkle root from assignment leaves does not match trusted root commitment."
            )
    else:
        failure_reasons.append("Registry contains zero assignment leaves.")

    # Layer 3: Cross-check live PostgreSQL papers & encrypted_packages against committed leaves
    live_papers = list(
        db.scalars(select(Paper).where(Paper.job_id == registry.job_id)).all()
    )
    paper_by_centre = {p.centre_id: p for p in live_papers}
    paper_ids = [p.id for p in live_papers]

    live_pkgs = (
        list(
            db.scalars(
                select(EncryptedPackage)
                .where(EncryptedPackage.paper_id.in_(paper_ids))
                .order_by(EncryptedPackage.paper_id.asc(), EncryptedPackage.package_version.desc())
            ).all()
        )
        if paper_ids
        else []
    )
    pkg_by_id = {pkg.id: pkg for pkg in live_pkgs}
    live_versions = (
        list(
            db.scalars(
                select(PaperVersion).where(PaperVersion.paper_id.in_(paper_ids))
            ).all()
        )
        if paper_ids
        else []
    )
    pv_by_paper_ver = {(pv.paper_id, pv.version_number): pv for pv in live_versions}
    centre_codes = {
        cid: code
        for cid, code in db.execute(select(Centre.id, Centre.code)).all()
    }

    live_assignments_match = True
    if len(live_papers) != len(leaves):
        live_assignments_match = False
        failure_reasons.append(
            f"Live job paper count ({len(live_papers)}) differs from committed leaf count ({len(leaves)})."
        )

    for lf in leaves:
        live_paper = paper_by_centre.get(lf.centre_id)
        c_code = centre_codes.get(lf.centre_id, f"centre:{lf.centre_id}")
        if live_paper is None:
            live_assignments_match = False
            mismatches.append(
                {
                    "layer": "live_assignment",
                    "centre_id": lf.centre_id,
                    "centre_code": c_code,
                    "reason": "Centre paper missing from generation job.",
                }
            )
            continue

        pv_row = pv_by_paper_ver.get((live_paper.id, lf.package_version))
        expected_qset_hash = (
            pv_row.question_set_hash
            if (pv_row is not None and pv_row.question_set_hash)
            else live_paper.question_set_hash
        )
        same_as_current = lf.package_version == (live_paper.current_version or 1)
        qset_matches = hmac.compare_digest(expected_qset_hash.lower(), lf.question_set_hash.lower()) and (
            not same_as_current
            or hmac.compare_digest(live_paper.question_set_hash.lower(), lf.question_set_hash.lower())
        )
        if live_paper.id != lf.paper_id or not qset_matches:
            live_assignments_match = False
            mismatches.append(
                {
                    "layer": "live_assignment",
                    "centre_id": lf.centre_id,
                    "centre_code": c_code,
                    "committed_paper_id": lf.paper_id,
                    "live_paper_id": live_paper.id,
                    "reason": "Centre paper assignment or question_set_hash changed after registry commitment.",
                }
            )
            continue

        live_pkg = pkg_by_id.get(lf.package_id)
        if live_pkg is None:
            live_assignments_match = False
            mismatches.append(
                {
                    "layer": "live_package",
                    "centre_id": lf.centre_id,
                    "centre_code": c_code,
                    "package_id": lf.package_id,
                    "reason": "Committed encrypted package missing from database.",
                }
            )
            continue

        pkg_qset_ok = not live_pkg.question_set_hash or hmac.compare_digest(
            live_pkg.question_set_hash.lower(), lf.question_set_hash.lower()
        )
        if (
            live_pkg.paper_id != lf.paper_id
            or live_pkg.centre_id != lf.centre_id
            or live_pkg.package_version != lf.package_version
            or not pkg_qset_ok
            or not hmac.compare_digest(live_pkg.package_hash.lower(), lf.encrypted_package_hash.lower())
        ):
            live_assignments_match = False
            mismatches.append(
                {
                    "layer": "live_package",
                    "centre_id": lf.centre_id,
                    "centre_code": c_code,
                    "package_id": lf.package_id,
                    "reason": "Encrypted package hash or binding changed after registry commitment.",
                }
            )

    if not live_assignments_match and not any("assignment" in r.lower() or "package" in r.lower() for r in failure_reasons):
        failure_reasons.append("One or more live centre assignments or encrypted package hashes drifted from registry.")

    is_valid = (
        commitment_signature_valid
        and archive_matches_db
        and merkle_tree_reconstructed_valid
        and live_assignments_match
    )

    db_commitment.verification_status = (
        "verified"
        if is_valid
        else ("invalid" if not commitment_signature_valid else "tampered")
    )
    db_commitment.last_verified_at = now
    db.commit()

    return RegistryIntegrityReport(
        registry_id=registry.id,
        registry_code=registry.registry_code,
        exam_id=registry.exam_id,
        registry_version=registry.registry_version,
        is_valid=is_valid,
        commitment_signature_valid=commitment_signature_valid,
        archive_matches_db=archive_matches_db,
        merkle_tree_reconstructed_valid=merkle_tree_reconstructed_valid,
        live_assignments_match=live_assignments_match,
        trusted_merkle_root=trusted_root,
        reconstructed_merkle_root=reconstructed_root,
        leaf_count=len(leaves),
        mismatches=mismatches[:50],
        failure_reasons=failure_reasons,
        verified_at=now,
    )
