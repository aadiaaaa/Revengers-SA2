"""Stage 8: Portable Offline-Verifiable Forensic Evidence Bundle Exporter (.zip)."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import io
import json
from typing import Any
import zipfile

from cryptography.hazmat.primitives import serialization as crypto_ser
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AssignmentRegistry,
    AssignmentRegistryLeaf,
    ContainmentRequest,
    EvidenceCustodyEvent,
    ForensicCase,
    ForensicEvidence,
    ForensicReport,
    PaperManifestCommit,
    PaperVersion,
    User,
)
from app.services.forensics_service import assert_case_access
from app.services.integrity import canonical_json_bytes, sha256_hex
from app.services.key_manager import get_key_provider
from app.services.merkle_tree import BinaryMerkleTree
from app.services.offline_verifier import BUNDLE_DOMAIN_TAG
from app.services.rbac_service import record_audit_log


def build_offline_forensic_bundle_zip(
    db: Session,
    *,
    case_id: int,
    actor_user: User | None = None,
    actor_role: str = "SUPER_ADMIN",
    actor_username: str = "system",
) -> tuple[str, bytes]:
    """
    Assemble a deterministic, offline-verifiable ZIP evidence bundle containing case metadata,
    evidence snapshots, signed custody chains, Merkle inclusion proofs, revocations, reports,
    public keys, SHA256SUMS, and an Ed25519-signed bundle_manifest.json.
    """
    case = assert_case_access(db, case_id=case_id, actor_user=actor_user, actor_role=actor_role)
    exported_at = datetime.now(timezone.utc).isoformat()

    ev_rows = list(
        db.scalars(
            select(ForensicEvidence)
            .where(ForensicEvidence.case_id == case.id)
            .order_by(ForensicEvidence.id.asc())
        ).all()
    )
    cust_rows = list(
        db.scalars(
            select(EvidenceCustodyEvent)
            .where(EvidenceCustodyEvent.case_id == case.id)
            .order_by(EvidenceCustodyEvent.evidence_id.asc(), EvidenceCustodyEvent.sequence_number.asc())
        ).all()
    )
    rep_rows = list(
        db.execute(
            select(
                ForensicReport.report_code,
                ForensicReport.version_number,
                ForensicReport.review_status,
                ForensicReport.integrity_hash,
                ForensicReport.author_username,
                ForensicReport.finalization_timestamp,
                ForensicReport.evidence_ids_json,
                ForensicReport.report_content_json,
            )
            .where(ForensicReport.case_id == case.id)
            .order_by(ForensicReport.version_number.asc())
        ).all()
    )

    merkle_proofs: list[dict[str, Any]] = []
    if case.exam_id is not None:
        reg = db.scalar(
            select(AssignmentRegistry)
            .where(AssignmentRegistry.exam_id == case.exam_id)
            .order_by(AssignmentRegistry.registry_version.desc())
            .limit(1)
        )
        if reg is not None:
            all_leaves = list(
                db.scalars(
                    select(AssignmentRegistryLeaf)
                    .where(AssignmentRegistryLeaf.registry_id == reg.id)
                    .order_by(AssignmentRegistryLeaf.leaf_index.asc())
                ).all()
            )
            if all_leaves:
                tree = BinaryMerkleTree([lf.leaf_hash for lf in all_leaves])
                for lf in all_leaves:
                    if case.centre_id is None or lf.centre_id == case.centre_id or lf.paper_id == case.paper_id:
                        merkle_proofs.append(
                            {
                                "registry_code": reg.registry_code,
                                "registry_version": reg.registry_version,
                                "leaf_index": lf.leaf_index,
                                "centre_id": lf.centre_id,
                                "paper_id": lf.paper_id,
                                "leaf_hash": lf.leaf_hash,
                                "merkle_root": reg.merkle_root,
                                "steps": tree.get_proof_steps(lf.leaf_index),
                            }
                        )
                        if len(merkle_proofs) >= 25:
                            break

    manifest_commit = (
        db.scalar(
            select(PaperManifestCommit)
            .where(PaperManifestCommit.exam_id == case.exam_id)
            .order_by(PaperManifestCommit.id.desc())
            .limit(1)
        )
        if case.exam_id is not None
        else None
    )

    revocations: list[dict[str, Any]] = []
    if case.paper_id is not None:
        for pv in db.scalars(
            select(PaperVersion)
            .where(PaperVersion.paper_id == case.paper_id)
            .order_by(PaperVersion.version_number.asc())
        ).all():
            revocations.append(
                {
                    "paper_id": pv.paper_id,
                    "version_number": pv.version_number,
                    "version_code": pv.version_code,
                    "status": pv.status,
                    "revoked_at": pv.revoked_at.isoformat() if pv.revoked_at else None,
                    "revoked_by": pv.revoked_by_username,
                    "revocation_reason": pv.revocation_reason,
                }
            )
    if case.containment_request_id is not None:
        cr = db.get(ContainmentRequest, case.containment_request_id)
        if cr is not None:
            revocations.append(
                {
                    "containment_code": cr.request_code,
                    "status": cr.status,
                    "reason": cr.reason,
                    "approved_at": cr.approved_at.isoformat() if cr.approved_at else None,
                    "approved_by": cr.approved_by_username,
                }
            )

    kp = get_key_provider()
    key_id, priv_key = kp.get_signing_key()
    _, pub_pem = kp.get_public_key_pem()
    _, reg_pub_pem = kp.get_registry_public_key_pem()

    known_keys = {key_id: pub_pem, "default": pub_pem}
    for ce in cust_rows:
        if ce.signing_key_id and ce.signing_key_id not in known_keys:
            try:
                _, p_obj = kp.get_public_verification_key(ce.signing_key_id)
                known_keys[ce.signing_key_id] = p_obj.public_bytes(
                    encoding=crypto_ser.Encoding.PEM,
                    format=crypto_ser.PublicFormat.SubjectPublicKeyInfo,
                ).decode("utf-8")
            except Exception:
                known_keys[ce.signing_key_id] = pub_pem

    payload_files: dict[str, Any] = {
        "case.json": {
            "case_code": case.case_code,
            "case_uid": case.case_uid,
            "exam_id": case.exam_id,
            "centre_id": case.centre_id,
            "paper_id": case.paper_id,
            "paper_version": case.paper_version,
            "title": case.title,
            "description": case.description,
            "severity": case.severity,
            "status": case.status,
            "created_at": case.created_at.isoformat(),
            "closed_at": case.closed_at.isoformat() if case.closed_at else None,
        },
        "evidence.json": [
            {
                "id": e.id,
                "evidence_code": e.evidence_code,
                "evidence_uid": e.evidence_uid,
                "category": e.category,
                "source_system": e.source_system,
                "source_table": e.source_table,
                "source_record_id": e.source_record_id,
                "original_content_hash": e.original_content_hash,
                "evidence_integrity_hash": e.evidence_integrity_hash,
                "metadata": e.metadata_json,
                "collected_at": e.collection_timestamp.isoformat(),
            }
            for e in ev_rows
        ],
        "custody_chain.json": [
            {
                "id": ce.id,
                "evidence_id": ce.evidence_id,
                "sequence_number": ce.sequence_number,
                "action": ce.action,
                "actor_username": ce.actor_username,
                "actor_role": ce.actor_role,
                "timestamp": ce.timestamp.isoformat(),
                "previous_custody_hash": ce.previous_custody_hash,
                "current_custody_hash": ce.current_custody_hash,
                "reason": ce.reason,
                "signature_algorithm": ce.signature_algorithm,
                "signature_b64": ce.signature_b64,
                "signing_key_id": ce.signing_key_id,
            }
            for ce in cust_rows
        ],
        "merkle_proofs.json": merkle_proofs,
        "manifest_commitment.json": (
            {
                "commit_code": manifest_commit.commit_code,
                "exam_id": manifest_commit.exam_id,
                "merkle_root": manifest_commit.merkle_root,
                "paper_count": manifest_commit.paper_count,
                "external_anchor": manifest_commit.external_anchor_json,
                "anchor_signature_b64": manifest_commit.anchor_signature_b64,
                "committed_at": manifest_commit.committed_at.isoformat(),
            }
            if manifest_commit
            else None
        ),
        "revocations.json": revocations,
        "reports.json": [
            {
                "report_code": r_code,
                "version_number": r_ver,
                "review_status": r_status,
                "integrity_hash": r_hash,
                "author_username": r_author,
                "finalization_timestamp": r_fin.isoformat() if r_fin else None,
                "evidence_ids": r_ev_ids,
                "report_content": r_content,
            }
            for r_code, r_ver, r_status, r_hash, r_author, r_fin, r_ev_ids, r_content in rep_rows
        ],
        "public_keys.json": {
            "manifest_key_id": key_id,
            "manifest_public_key_pem": pub_pem,
            "registry_public_key_pem": reg_pub_pem,
            "known_signing_keys": known_keys,
        },
    }

    encoded_files: dict[str, bytes] = {
        fname: json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8")
        for fname, obj in payload_files.items()
    }
    file_hashes = {fname: sha256_hex(raw) for fname, raw in sorted(encoded_files.items())}

    signed_header = {
        "bundle_format": "GHOST-FORENSIC-BUNDLE-V1",
        "case_code": case.case_code,
        "exported_at": exported_at,
        "file_hashes": file_hashes,
    }
    raw_msg = BUNDLE_DOMAIN_TAG + canonical_json_bytes(signed_header)
    bundle_sig_b64 = base64.b64encode(priv_key.sign(raw_msg)).decode("ascii")
    bundle_manifest = {
        **signed_header,
        "manifest_signing_key_id": key_id,
        "manifest_signature_b64": bundle_sig_b64,
        "offline_verifier_command": f"python -m app.services.offline_verifier {case.case_code}-forensic-bundle.zip",
    }
    sha256_sums_text = "\n".join(f"{digest}  {fname}" for fname, digest in sorted(file_hashes.items())) + "\n"

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname, raw in sorted(encoded_files.items()):
            zf.writestr(fname, raw)
        zf.writestr("SHA256SUMS", sha256_sums_text.encode("utf-8"))
        zf.writestr(
            "bundle_manifest.json",
            json.dumps(bundle_manifest, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8"),
        )

    record_audit_log(
        db,
        action="forensics_offline_bundle_exported",
        resource_type="forensic_case",
        resource_id=case.case_code,
        actor_user=actor_user,
        centre_id=case.centre_id,
        outcome="success",
        details={"file_count": len(encoded_files), "proof_count": len(merkle_proofs)},
    )
    db.commit()
    return f"{case.case_code}-forensic-bundle.zip", buf.getvalue()
