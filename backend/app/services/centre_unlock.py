from __future__ import annotations

import base64
from datetime import datetime, timezone
import hmac
import json
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    AssignmentRegistry,
    AssignmentRegistryCommitment,
    AssignmentRegistryLeaf,
    Centre,
    CentreKeyEnvelope,
    CentreReleaseEvent,
    EncryptedPackage,
    Exam,
    Paper,
    ReleaseCertificate,
    ReleaseRequest,
    ReleaseToken,
    TokenReplayRecord,
    Trustee,
)
from app.services.crypto_vault import EncryptedPayload, build_aad, decrypt_aes_gcm
from app.services.integrity import canonical_json_bytes, sha256_hex, verify_stored_package
from app.services.key_manager import KeyProvider, get_key_provider
from app.services.key_wrapping import (
    KeyWrapError,
    ensure_centre_keys_and_envelopes_for_registry,
    load_local_centre_x25519_private_key,
    unwrap_centre_key_envelope,
)
from app.services.manifest import verify_manifest_signature
from app.services.merkle_proof import build_inclusion_proof, verify_inclusion_proof
from app.services.merkle_tree import BinaryMerkleTree
from app.services.package_storage import PackageStorage, get_package_storage
from app.services.registry_integrity import verify_registry_integrity
from app.services.release_token import ReleaseTokenError, parse_and_verify_release_token
from app.services.root_signer import get_commitment_archive, verify_root_commitment_signature
from app.services.trustee_service import CERTIFICATE_DOMAIN_TAG, verify_trustee_approval_signature


class CentreUnlockError(Exception):
    """Raised when any cryptographic, scope, replay, or identity check fails during unlock."""


def _centre_vault_path(centre_code: str, vaults_dir: str | Path | None = None) -> Path:
    root = Path(vaults_dir or settings.centre_vaults_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = (root / centre_code).resolve()
    if root not in target.parents:
        raise CentreUnlockError("Invalid centre vault path.")
    target.mkdir(parents=True, exist_ok=True)
    return target


def _append_local_event(c_dir: Path, event: dict[str, Any]) -> None:
    log_path = c_dir / "local_events.json"
    events: list[dict[str, Any]] = []
    if log_path.exists():
        events = json.loads(log_path.read_text(encoding="utf-8"))
    events.append(event)
    log_path.write_text(json.dumps(events, indent=2), encoding="utf-8")


def _load_local_used_nonces(c_dir: Path) -> set[str]:
    nonce_path = c_dir / "used_nonces.json"
    if not nonce_path.exists():
        return set()
    data = json.loads(nonce_path.read_text(encoding="utf-8"))
    return set(data.get("consumed_nonces", []))


def _record_local_used_nonce(c_dir: Path, nonce_hex: str) -> None:
    nonce_path = c_dir / "used_nonces.json"
    nonces = _load_local_used_nonces(c_dir)
    nonces.add(nonce_hex)
    nonce_path.write_text(
        json.dumps({"consumed_nonces": sorted(nonces)}, indent=2),
        encoding="utf-8",
    )


def get_offline_vault_status(centre_code: str, *, vaults_dir: str | Path | None = None) -> dict[str, Any]:
    c_dir = _centre_vault_path(centre_code, vaults_dir)
    prestaged_exists = (c_dir / "prestaged_bundle.json").exists()
    unlocked_exists = (c_dir / "unlock_receipt.json").exists()
    receipt = (
        json.loads((c_dir / "unlock_receipt.json").read_text(encoding="utf-8"))
        if unlocked_exists
        else None
    )
    events = (
        json.loads((c_dir / "local_events.json").read_text(encoding="utf-8"))
        if (c_dir / "local_events.json").exists()
        else []
    )
    return {
        "centre_code": centre_code,
        "prestaged": prestaged_exists,
        "unlocked": unlocked_exists,
        "consumed_nonce_count": len(_load_local_used_nonces(c_dir)),
        "unlock_receipt": receipt,
        "local_events": events[-20:],
    }


def prestage_offline_centres(
    db: Session,
    *,
    exam_id: int | None = None,
    registry_id: int | None = None,
    centre_codes: list[str] | None = None,
    key_provider: KeyProvider | None = None,
    storage: PackageStorage | None = None,
    vaults_dir: str | Path | None = None,
) -> dict[str, Any]:
    """
    Pre-stage encrypted packages, signed manifests, Merkle commitments + proofs,
    public verification keys, and wrapped centre key envelopes to offline centres
    before connectivity is lost.
    """
    kp = key_provider or get_key_provider()
    store = storage or get_package_storage()
    arch = get_commitment_archive()

    if registry_id is not None:
        reg = db.get(AssignmentRegistry, registry_id)
    elif exam_id is not None:
        reg = db.scalar(
            select(AssignmentRegistry)
            .where(AssignmentRegistry.exam_id == exam_id, AssignmentRegistry.status == "committed")
            .order_by(AssignmentRegistry.registry_version.desc())
            .limit(1)
        )
    else:
        reg = db.scalar(
            select(AssignmentRegistry)
            .where(AssignmentRegistry.status == "committed")
            .order_by(AssignmentRegistry.id.desc())
            .limit(1)
        )
    if reg is None:
        raise CentreUnlockError("No committed Merkle registry available for offline pre-staging.")

    rep = verify_registry_integrity(db, reg.id, key_provider=kp, archive=arch)
    if not rep.is_valid:
        raise CentreUnlockError(f"Registry failed integrity check prior to pre-staging: {rep.failure_reasons}")

    ensure_centre_keys_and_envelopes_for_registry(db, reg, vaults_dir=vaults_dir)

    exam = db.get(Exam, reg.exam_id)
    assert exam is not None
    db_comm = db.scalar(
        select(AssignmentRegistryCommitment).where(AssignmentRegistryCommitment.registry_id == reg.id)
    )
    assert db_comm is not None
    archived_commitment = arch.load_commitment(db_comm.archive_ref)

    _, manifest_pub_pem = kp.get_public_key_pem()
    _, registry_pub_pem = kp.get_registry_public_key_pem()
    release_key_id, release_pub_pem = kp.get_release_public_key_pem()
    trustees = list(db.scalars(select(Trustee).order_by(Trustee.code.asc())).all())
    trustee_pubs = [
        {
            "trustee_id": t.id,
            "code": t.code,
            "key_id": t.key_id,
            "public_key_pem": t.public_key_pem,
            "status": t.status,
        }
        for t in trustees
    ]

    all_leaves = list(
        db.scalars(
            select(AssignmentRegistryLeaf)
            .where(AssignmentRegistryLeaf.registry_id == reg.id)
            .order_by(AssignmentRegistryLeaf.leaf_index.asc())
        ).all()
    )
    tree = BinaryMerkleTree([lf.leaf_hash for lf in all_leaves])
    leaf_by_centre = {lf.centre_id: lf for lf in all_leaves}

    centre_stmt = select(Centre).where(Centre.connectivity_mode == "offline", Centre.is_active.is_(True))
    if centre_codes:
        centre_stmt = centre_stmt.where(Centre.code.in_(centre_codes))
    offline_centres = list(db.scalars(centre_stmt.order_by(Centre.code.asc())).all())

    if not offline_centres:
        raise CentreUnlockError("No active offline centres found to pre-stage.")

    c_ids = [c.id for c in offline_centres]
    papers = {
        p.centre_id: p
        for p in db.scalars(select(Paper).where(Paper.job_id == reg.job_id, Paper.centre_id.in_(c_ids))).all()
    }
    envelopes = {
        env.centre_id: env
        for env in db.scalars(
            select(CentreKeyEnvelope).where(
                CentreKeyEnvelope.registry_id == reg.id,
                CentreKeyEnvelope.centre_id.in_(c_ids),
            )
        ).all()
    }
    pkg_ids = [leaf_by_centre[c.id].package_id for c in offline_centres if c.id in leaf_by_centre]
    pkgs = {
        pkg.id: pkg
        for pkg in db.scalars(select(EncryptedPackage).where(EncryptedPackage.id.in_(pkg_ids))).all()
    }

    prestaged_count = 0
    for c in offline_centres:
        lf = leaf_by_centre.get(c.id)
        paper = papers.get(c.id)
        env = envelopes.get(c.id)
        if lf is None or paper is None or env is None:
            continue
        from app.services.lockdown_service import ensure_paper_version_record

        pkg = pkgs[lf.package_id]
        pv = ensure_paper_version_record(db, paper, package=pkg, version_number=pkg.package_version)
        if c.quarantined or pv.status in ("flagged", "revoked", "superseded"):
            continue
        ensure_paper_version_record(db, paper, package=pkg, target_status="released", version_number=pkg.package_version)
        raw_pkg_bytes = store.get_package(pkg.storage_key)
        pkg_envelope = json.loads(raw_pkg_bytes.decode("utf-8"))
        proof = build_inclusion_proof(
            tree=tree,
            leaf_index=lf.leaf_index,
            assignment_record=lf.canonical_record,
            registry_version=reg.registry_version,
        )

        bundle = {
            "prestaged_version": "1.0",
            "prestaged_at": datetime.now(timezone.utc).isoformat(),
            "centre": {
                "id": c.id,
                "code": c.code,
                "name": c.name,
                "city": c.city,
                "region": c.region,
                "connectivity_mode": c.connectivity_mode,
            },
            "exam": {"id": exam.id, "code": exam.code, "title": exam.title},
            "paper": {
                "id": paper.id,
                "paper_code": paper.paper_code,
                "total_questions": paper.total_questions,
                "total_marks": paper.total_marks,
                "question_set_hash": paper.question_set_hash,
            },
            "package_meta": {
                "package_id": pkg.id,
                "package_code": pkg.package_code,
                "package_version": pkg.package_version,
                "package_hash": pkg.package_hash,
                "signing_key_id": pkg.signing_key_id,
            },
            "encrypted_package_envelope": pkg_envelope,
            "manifest_public_key_pem": manifest_pub_pem,
            "registry_id": reg.id,
            "registry_version": reg.registry_version,
            "registry_commitment": archived_commitment,
            "registry_public_key_pem": registry_pub_pem,
            "merkle_inclusion_proof": proof,
            "release_authority_key_id": release_key_id,
            "release_authority_public_key_pem": release_pub_pem,
            "trustee_public_keys": trustee_pubs,
            "key_envelope": {
                "exam_id": env.exam_id,
                "centre_id": env.centre_id,
                "paper_id": env.paper_id,
                "package_id": env.package_id,
                "registry_id": env.registry_id,
                "recipient_key_fingerprint": env.recipient_key_fingerprint,
                "ephemeral_public_key_b64": env.ephemeral_public_key_b64,
                "wrap_nonce_b64": env.wrap_nonce_b64,
                "wrapped_key_ciphertext_b64": env.wrapped_key_ciphertext_b64,
                "wrapped_key_tag_b64": env.wrapped_key_tag_b64,
                "binding_aad": env.binding_aad,
                "envelope_hash": env.envelope_hash,
                "expires_at": env.expires_at.isoformat(),
            },
        }
        c_dir = _centre_vault_path(c.code, vaults_dir)
        (c_dir / "prestaged_bundle.json").write_text(
            json.dumps(bundle, sort_keys=True),
            encoding="utf-8",
        )
        _append_local_event(
            c_dir,
            {
                "event_type": "offline_package_prestaged",
                "outcome": "success",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "package_code": pkg.package_code,
                "registry_version": reg.registry_version,
            },
        )
        db.add(
            CentreReleaseEvent(
                exam_id=exam.id,
                centre_id=c.id,
                package_id=pkg.id,
                event_type="offline_prestaged",
                mode="offline",
                outcome="success",
                details={"package_code": pkg.package_code, "registry_version": reg.registry_version},
            )
        )
        prestaged_count += 1

    db.commit()
    return {
        "registry_id": reg.id,
        "registry_version": reg.registry_version,
        "offline_centres_prestaged": prestaged_count,
    }


def _verify_certificate_against_trustees(
    cert_bundle: dict[str, Any],
    trustee_pubs: list[dict[str, Any]],
    release_pub_key: Ed25519PublicKey,
    expected_exam_id: int,
    expected_merkle_root: str,
) -> str:
    canonical_cert = cert_bundle.get("canonical_certificate", cert_bundle)
    cert_sig_b64 = cert_bundle.get("authority_signature_b64", "")
    cert_bytes = CERTIFICATE_DOMAIN_TAG + canonical_json_bytes(canonical_cert)
    cert_hash = sha256_hex(cert_bytes)

    try:
        release_pub_key.verify(base64.b64decode(cert_sig_b64, validate=True), cert_bytes)
    except (InvalidSignature, ValueError, TypeError) as exc:
        raise CentreUnlockError("Release certificate authority signature invalid.") from exc

    if canonical_cert.get("exam_id") != expected_exam_id:
        raise CentreUnlockError("Release certificate exam_id mismatch.")
    if str(canonical_cert.get("merkle_root", "")).lower() != expected_merkle_root.lower():
        raise CentreUnlockError("Release certificate merkle_root mismatch.")

    pub_by_id = {t["trustee_id"]: t for t in trustee_pubs if t.get("status") == "active"}
    verified_trustees: set[int] = set()
    for appr in canonical_cert.get("approvals", []):
        tid = appr.get("trustee_id")
        tr = pub_by_id.get(tid)
        if not tr:
            continue
        payload = appr.get("canonical_payload")
        sig_b64 = appr.get("signature_b64", "")
        if not isinstance(payload, dict) or not verify_trustee_approval_signature(
            payload, sig_b64, tr["public_key_pem"]
        ):
            continue
        verified_trustees.add(int(tid))

    if len(verified_trustees) < 3:
        raise CentreUnlockError("Release certificate does not contain 3 distinct active trustee approvals.")
    return cert_hash


def unlock_offline_centre_locally(
    centre_code: str,
    token_bytes: bytes,
    *,
    vaults_dir: str | Path | None = None,
    now_override: datetime | None = None,
    release_certificate: dict[str, Any] | None = None,
    revoked_request_ids: set[int] | None = None,
) -> dict[str, Any]:
    """
    OFFLINE CENTRE UNLOCKING (Zero database calls, zero internet required).
    Executes all 10 verification checks before unwrapping the centre key and decrypting locally.
    Fails closed on any verification error.
    """
    c_dir = _centre_vault_path(centre_code, vaults_dir)
    bundle_path = c_dir / "prestaged_bundle.json"
    if not bundle_path.exists():
        raise CentreUnlockError(f"Offline centre {centre_code} has no pre-staged examination bundle.")

    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    now = now_override or datetime.now(timezone.utc)
    now_ts = int(now.timestamp())

    try:
        # 1 & 2. Parse compact <=200-byte binary release token & verify Ed25519 signature
        rel_pub = serialization.load_pem_public_key(bundle["release_authority_public_key_pem"].encode("utf-8"))
        if not isinstance(rel_pub, Ed25519PublicKey):
            raise CentreUnlockError("Invalid pre-staged release authority public key.")
        parsed = parse_and_verify_release_token(
            token_bytes,
            public_key=rel_pub,
            expected_issuer_key_id=bundle["release_authority_key_id"],
        )

        # 3. Check release scope, revocation & timing window
        if revoked_request_ids and parsed.release_request_id in revoked_request_ids:
            raise CentreUnlockError("Release request has been revoked.")
        if parsed.release_scope not in ("all_centres", "offline_only", "single_centre"):
            raise CentreUnlockError(f"Release scope '{parsed.release_scope}' does not authorize offline centres.")
        if now_ts < parsed.window_start_ts or now_ts > parsed.expires_at_ts:
            raise CentreUnlockError("Release token is outside its authorized release window or expired.")

        # 4. Enforce persistent offline replay protection BEFORE unwrapping
        if parsed.token_nonce_hex in _load_local_used_nonces(c_dir):
            raise CentreUnlockError("Replayed release token rejected by offline centre replay ledger.")

        # 5. Verify local centre, exam, package, and registry identity bindings
        local_centre = bundle["centre"]
        pkg_meta = bundle["package_meta"]
        if parsed.centre_id != local_centre["id"]:
            raise CentreUnlockError("Release token is bound to a different centre_id.")
        if parsed.exam_id != bundle["exam"]["id"]:
            raise CentreUnlockError("Release token exam_id mismatch.")
        if parsed.package_id != pkg_meta["package_id"] or parsed.package_version != pkg_meta["package_version"]:
            raise CentreUnlockError("Release token package binding mismatch.")
        if parsed.registry_version != bundle["registry_version"]:
            raise CentreUnlockError("Release token registry_version mismatch.")

        # 6. Verify signed Merkle root commitment & centre's Merkle inclusion proof
        reg_comm_bundle = bundle["registry_commitment"]
        reg_comm = reg_comm_bundle["commitment"]
        reg_pub = serialization.load_pem_public_key(bundle["registry_public_key_pem"].encode("utf-8"))
        if not isinstance(reg_pub, Ed25519PublicKey):
            raise CentreUnlockError("Invalid pre-staged registry public key.")
        if not verify_root_commitment_signature(reg_comm, reg_comm_bundle["signature_b64"], reg_pub):
            raise CentreUnlockError("Pre-staged Merkle root commitment Ed25519 signature invalid.")

        committed_root = reg_comm["merkle_root"]
        if not hmac.compare_digest(parsed.merkle_root_prefix, bytes.fromhex(committed_root)[:16]):
            raise CentreUnlockError("Release token Merkle root prefix does not match pre-staged commitment.")

        proof = bundle["merkle_inclusion_proof"]
        proof_res = verify_inclusion_proof(
            assignment_record=proof["assignment_record"],
            leaf_hash=proof["leaf_hash"],
            siblings=proof["siblings"],
            trusted_merkle_root=committed_root,
        )
        if not proof_res.is_valid:
            raise CentreUnlockError(f"Merkle inclusion proof failed: {proof_res.failure_reason}")

        # 7. Verify trustee authorization certificate (if attached) or authenticated non-zero cert prefix
        if release_certificate is not None:
            cert_hash = _verify_certificate_against_trustees(
                release_certificate,
                bundle["trustee_public_keys"],
                rel_pub,
                bundle["exam"]["id"],
                committed_root,
            )
            if not hmac.compare_digest(parsed.cert_hash_prefix, bytes.fromhex(cert_hash)[:16]):
                raise CentreUnlockError("Release token does not match supplied trustee certificate.")
        elif parsed.cert_hash_prefix == b"\x00" * 16:
            raise CentreUnlockError("Release token lacks trustee certificate reference.")

        # 8. Verify pre-staged encrypted package manifest signature & SHA-256 hashes
        pkg_env = bundle["encrypted_package_envelope"]
        raw_pkg_bytes = canonical_json_bytes(pkg_env)
        actual_pkg_hash = sha256_hex(raw_pkg_bytes)
        if not hmac.compare_digest(actual_pkg_hash.lower(), pkg_meta["package_hash"].lower()):
            raise CentreUnlockError("Pre-staged encrypted package archive hash mismatch (tampered package).")
        if not hmac.compare_digest(parsed.package_hash_prefix, bytes.fromhex(actual_pkg_hash)[:16]):
            raise CentreUnlockError("Release token package hash prefix mismatch.")

        manifest = pkg_env["manifest"]
        manifest_pub = serialization.load_pem_public_key(bundle["manifest_public_key_pem"].encode("utf-8"))
        if not isinstance(manifest_pub, Ed25519PublicKey):
            raise CentreUnlockError("Invalid pre-staged manifest public key.")
        if not verify_manifest_signature(manifest, pkg_env["manifest_signature_b64"], manifest_pub):
            raise CentreUnlockError("Pre-staged package manifest Ed25519 signature invalid.")

        enc_q_hash = sha256_hex(canonical_json_bytes(pkg_env["encrypted_questions"]))
        enc_ak_hash = sha256_hex(canonical_json_bytes(pkg_env["encrypted_answer_key"]))
        if enc_q_hash != manifest.get("encrypted_questions_hash") or enc_ak_hash != manifest.get("encrypted_answer_key_hash"):
            raise CentreUnlockError("Pre-staged encrypted payload hash mismatch against signed manifest.")

        # 9. Unwrap centre-specific key using local X25519 private key
        priv_x25519 = load_local_centre_x25519_private_key(centre_code, vaults_dir=vaults_dir)
        centre_key = unwrap_centre_key_envelope(
            envelope=bundle["key_envelope"],
            centre_private_key=priv_x25519,
            expected_exam_id=bundle["exam"]["id"],
            expected_centre_id=local_centre["id"],
            expected_paper_id=bundle["paper"]["id"],
            expected_package_id=pkg_meta["package_id"],
            expected_package_hash=actual_pkg_hash,
            expected_registry_id=bundle["registry_id"],
            expected_registry_version=bundle["registry_version"],
            expected_merkle_root=committed_root,
            now=now,
        )

        # 10. Decrypt questions & answer key locally after ALL checks pass
        enc_q = EncryptedPayload.from_wire_dict(pkg_env["encrypted_questions"])
        enc_ak = EncryptedPayload.from_wire_dict(pkg_env["encrypted_answer_key"])
        aad_q = build_aad(
            bundle["exam"]["id"], local_centre["id"], bundle["paper"]["id"], manifest["manifest_version"], "questions"
        )
        aad_ak = build_aad(
            bundle["exam"]["id"], local_centre["id"], bundle["paper"]["id"], manifest["manifest_version"], "answer_key"
        )
        q_plain = json.loads(
            decrypt_aes_gcm(centre_key, enc_q.nonce, enc_q.ciphertext, enc_q.tag, aad_q).decode("utf-8")
        )
        ak_plain = json.loads(
            decrypt_aes_gcm(centre_key, enc_ak.nonce, enc_ak.ciphertext, enc_ak.tag, aad_ak).decode("utf-8")
        )

        # Purge key immediately after decrypting
        del centre_key

        # Record persistent replay nonce & local unlock receipt (NO keys or plaintext stored in logs)
        _record_local_used_nonce(c_dir, parsed.token_nonce_hex)
        receipt = {
            "unlocked_at": now.isoformat(),
            "mode": "offline",
            "centre_code": centre_code,
            "paper_code": bundle["paper"]["paper_code"],
            "package_code": pkg_meta["package_code"],
            "registry_version": bundle["registry_version"],
            "release_request_id": parsed.release_request_id,
            "token_nonce_hex": parsed.token_nonce_hex,
            "token_bytes": len(token_bytes),
            "question_count": len(q_plain["questions"]),
        }
        (c_dir / "unlock_receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
        _append_local_event(
            c_dir,
            {
                "event_type": "offline_centre_unlocked",
                "outcome": "success",
                "timestamp": now.isoformat(),
                "token_nonce_hex": parsed.token_nonce_hex,
                "paper_code": bundle["paper"]["paper_code"],
            },
        )
        return {
            "receipt": receipt,
            "questions_payload": q_plain,
            "answer_key_payload": ak_plain,
        }

    except Exception as exc:
        _append_local_event(
            c_dir,
            {
                "event_type": "offline_unlock_failed",
                "outcome": "failure",
                "timestamp": now.isoformat(),
                "reason": str(exc),
            },
        )
        if isinstance(exc, CentreUnlockError):
            raise
        raise CentreUnlockError(str(exc)) from exc


def unlock_online_centre(
    db: Session,
    *,
    centre_id: int,
    token_bytes: bytes,
    now_override: datetime | None = None,
    key_provider: KeyProvider | None = None,
    storage: PackageStorage | None = None,
    vaults_dir: str | Path | None = None,
) -> dict[str, Any]:
    """
    ONLINE CENTRE UNLOCKING: Enforces the identical release authorization policy,
    trustee certificate checks, Merkle commitment/proof, manifest signature, and
    wrapped-key unwrapping rules as offline centres.
    """
    kp = key_provider or get_key_provider()
    store = storage or get_package_storage()
    now = now_override or datetime.now(timezone.utc)
    now_ts = int(now.timestamp())

    centre = db.get(Centre, centre_id)
    if centre is None:
        raise CentreUnlockError(f"Centre #{centre_id} not found.")

    try:
        _, rel_pub = kp.get_release_public_verification_key()
        parsed = parse_and_verify_release_token(token_bytes, public_key=rel_pub)

        req = db.get(ReleaseRequest, parsed.release_request_id)
        if req is None or req.status != "authorized":
            raise CentreUnlockError("Release request is not authorized or has been revoked.")

        db_token = db.scalar(
            select(ReleaseToken).where(ReleaseToken.token_nonce_hex == parsed.token_nonce_hex)
        )
        if db_token is None or db_token.status == "revoked":
            raise CentreUnlockError("Release token does not exist or has been revoked.")

        if parsed.release_scope == "offline_only" and centre.connectivity_mode != "offline":
            raise CentreUnlockError("Release token scope excludes online centres.")
        if parsed.release_scope == "online_only" and centre.connectivity_mode != "online":
            raise CentreUnlockError("Release token scope excludes offline centres.")
        if parsed.release_scope == "single_centre" and parsed.centre_id != centre.id:
            raise CentreUnlockError("Single-centre token bound to another centre.")
        if parsed.centre_id != centre.id:
            raise CentreUnlockError("Release token centre_id mismatch.")
        if now_ts < parsed.window_start_ts or now_ts > parsed.expires_at_ts:
            raise CentreUnlockError("Release token is outside its authorized release window or expired.")

        # Replay check in PostgreSQL
        existing_replay = db.scalar(
            select(TokenReplayRecord.id).where(TokenReplayRecord.token_nonce_hex == parsed.token_nonce_hex)
        )
        if existing_replay is not None or db_token.status == "consumed":
            raise CentreUnlockError("Replayed release token rejected.")

        # Verify ReleaseCertificate and >=3 active trustee signatures
        cert = db.scalar(
            select(ReleaseCertificate).where(ReleaseCertificate.release_request_id == req.id)
        )
        if cert is None or not hmac.compare_digest(parsed.cert_hash_prefix, bytes.fromhex(cert.certificate_hash)[:16]):
            raise CentreUnlockError("Release certificate missing or mismatched.")

        trustees = list(db.scalars(select(Trustee)).all())
        trustee_pubs = [
            {"trustee_id": t.id, "code": t.code, "key_id": t.key_id, "public_key_pem": t.public_key_pem, "status": t.status}
            for t in trustees
        ]
        _verify_certificate_against_trustees(
            {
                "canonical_certificate": cert.canonical_certificate,
                "authority_signature_b64": cert.authority_signature_b64,
            },
            trustee_pubs,
            rel_pub,
            req.exam_id,
            req.merkle_root,
        )

        # Verify Merkle commitment & inclusion proof
        rep = verify_registry_integrity(db, req.registry_id, key_provider=kp)
        if not rep.is_valid:
            raise CentreUnlockError(f"Merkle registry integrity failed: {rep.failure_reasons}")

        leaf = db.scalar(
            select(AssignmentRegistryLeaf).where(
                AssignmentRegistryLeaf.registry_id == req.registry_id,
                AssignmentRegistryLeaf.centre_id == centre.id,
            )
        )
        if leaf is None or leaf.package_id != parsed.package_id:
            raise CentreUnlockError("Committed Merkle assignment does not match token package.")

        if centre.quarantined:
            raise CentreUnlockError(f"Centre {centre.code} is under Ghost Lockdown quarantine.")

        pkg = db.get(EncryptedPackage, leaf.package_id)
        paper = db.get(Paper, leaf.paper_id)
        env = db.scalar(
            select(CentreKeyEnvelope).where(
                CentreKeyEnvelope.package_id == leaf.package_id,
                CentreKeyEnvelope.registry_id == req.registry_id,
            )
        )
        if pkg is None or paper is None or env is None:
            raise CentreUnlockError("Encrypted package or wrapped key envelope missing.")

        from app.services.lockdown_service import ensure_paper_version_record

        pv = ensure_paper_version_record(db, paper, package=pkg, version_number=pkg.package_version)
        if pv.status in ("flagged", "revoked", "superseded"):
            raise CentreUnlockError(
                f"Paper version {pv.version_code} is '{pv.status}' under Ghost Lockdown containment and cannot be unlocked or replayed."
            )

        raw_pkg_bytes = store.get_package(pkg.storage_key)
        _, manifest_pub = kp.get_public_verification_key(pkg.signing_key_id)
        pkg_res = verify_stored_package(pkg, raw_pkg_bytes, manifest_pub)
        if not pkg_res.is_valid:
            raise CentreUnlockError(f"Package verification failed: {pkg_res.failure_reasons}")

        # Unwrap CentreKeyEnvelope with centre X25519 private key
        priv_x25519 = load_local_centre_x25519_private_key(centre.code, vaults_dir=vaults_dir)
        centre_key = unwrap_centre_key_envelope(
            envelope={
                "recipient_key_fingerprint": env.recipient_key_fingerprint,
                "ephemeral_public_key_b64": env.ephemeral_public_key_b64,
                "wrap_nonce_b64": env.wrap_nonce_b64,
                "wrapped_key_ciphertext_b64": env.wrapped_key_ciphertext_b64,
                "wrapped_key_tag_b64": env.wrapped_key_tag_b64,
                "binding_aad": env.binding_aad,
                "expires_at": env.expires_at,
            },
            centre_private_key=priv_x25519,
            expected_exam_id=req.exam_id,
            expected_centre_id=centre.id,
            expected_paper_id=paper.id,
            expected_package_id=pkg.id,
            expected_package_hash=pkg.package_hash,
            expected_registry_id=req.registry_id,
            expected_registry_version=req.registry_version,
            expected_merkle_root=req.merkle_root,
            now=now,
        )

        pkg_env = json.loads(raw_pkg_bytes.decode("utf-8"))
        manifest = pkg_env["manifest"]
        enc_q = EncryptedPayload.from_wire_dict(pkg_env["encrypted_questions"])
        enc_ak = EncryptedPayload.from_wire_dict(pkg_env["encrypted_answer_key"])
        aad_q = build_aad(req.exam_id, centre.id, paper.id, manifest["manifest_version"], "questions")
        aad_ak = build_aad(req.exam_id, centre.id, paper.id, manifest["manifest_version"], "answer_key")

        q_plain = json.loads(
            decrypt_aes_gcm(centre_key, enc_q.nonce, enc_q.ciphertext, enc_q.tag, aad_q).decode("utf-8")
        )
        ak_plain = json.loads(
            decrypt_aes_gcm(centre_key, enc_ak.nonce, enc_ak.ciphertext, enc_ak.tag, aad_ak).decode("utf-8")
        )
        del centre_key

        db.add(
            TokenReplayRecord(
                token_nonce_hex=parsed.token_nonce_hex,
                centre_id=centre.id,
                token_id=db_token.id,
                consumed_at=now,
            )
        )
        db_token.status = "consumed"
        db.add(
            CentreReleaseEvent(
                exam_id=req.exam_id,
                centre_id=centre.id,
                release_request_id=req.id,
                package_id=pkg.id,
                event_type="online_centre_unlocked",
                mode="online",
                outcome="success",
                details={"paper_code": paper.paper_code, "token_nonce_hex": parsed.token_nonce_hex},
            )
        )
        from app.services.paper_pipeline import sync_paper_on_release

        sync_paper_on_release(db, paper=paper, released_at=now)
        db.commit()

        return {
            "receipt": {
                "unlocked_at": now.isoformat(),
                "mode": "online",
                "centre_code": centre.code,
                "paper_code": paper.paper_code,
                "package_code": pkg.package_code,
                "registry_version": req.registry_version,
                "release_request_id": req.id,
                "token_nonce_hex": parsed.token_nonce_hex,
                "token_bytes": len(token_bytes),
                "question_count": len(q_plain["questions"]),
            },
            "questions_payload": q_plain,
            "answer_key_payload": ak_plain,
        }

    except Exception as exc:
        db.rollback()
        db.add(
            CentreReleaseEvent(
                centre_id=centre.id,
                event_type="online_unlock_failed",
                mode="online",
                outcome="failure",
                details={"reason": str(exc)},
            )
        )
        db.commit()
        if isinstance(exc, (CentreUnlockError, ReleaseTokenError, KeyWrapError)):
            raise CentreUnlockError(str(exc)) from exc
        raise CentreUnlockError(str(exc)) from exc
