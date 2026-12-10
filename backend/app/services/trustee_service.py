from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import secrets
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    AssignmentRegistry,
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
    Trustee,
    TrusteeApproval,
)
from app.services.integrity import canonical_json_bytes, sha256_hex, verify_stored_package
from app.services.key_manager import KeyProvider, get_key_provider
from app.services.key_wrapping import ensure_centre_keys_and_envelopes_for_registry
from app.services.package_storage import PackageStorage, get_package_storage
from app.services.registry_integrity import verify_registry_integrity
from app.services.release_token import encode_and_sign_release_token

APPROVAL_DOMAIN_TAG = b"GHOST-PAPER-2.0-TRUSTEE-APPROVAL-V1\n"
CERTIFICATE_DOMAIN_TAG = b"GHOST-PAPER-2.0-RELEASE-CERTIFICATE-V1\n"

DEFAULT_TRUSTEES = [
    ("TR-01", "Dr. Arvind Kulkarni", "Chief Examination Controller", "tr01@ghostpaper.exam"),
    ("TR-02", "Ms. Nandini Iyer", "Chief Cryptographic Custodian", "tr02@ghostpaper.exam"),
    ("TR-03", "Prof. Rajeshwar Nair", "Academic Senate Chair", "tr03@ghostpaper.exam"),
    ("TR-04", "Justice (Ret.) Meera Deshmukh", "Independent Judicial Observer", "tr04@ghostpaper.exam"),
    ("TR-05", "Mr. Vikramaditya Rao", "Regional Operations Director", "tr05@ghostpaper.exam"),
]


class ReleaseAuthorizationError(Exception):
    """Raised when trustee quorum, signature, scope, timing, or integrity checks fail."""


class ReleaseConflictError(Exception):
    """Raised on duplicate approvals or replayed nonces."""


def _trustee_priv_path(trustee_code: str, keys_dir: str | Path | None = None) -> Path:
    root = Path(keys_dir or settings.trustee_keys_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root / f"{trustee_code}.pem"


def load_dev_trustee_private_key(trustee_code: str, keys_dir: str | Path | None = None) -> Ed25519PrivateKey:
    """Dev-mode helper to load a trustee's local Ed25519 private signing key (never stored in DB)."""
    p = _trustee_priv_path(trustee_code, keys_dir)
    if not p.exists():
        raise ReleaseAuthorizationError(f"Private signing key for trustee {trustee_code} not found.")
    loaded = serialization.load_pem_private_key(p.read_bytes(), password=None)
    if not isinstance(loaded, Ed25519PrivateKey):
        raise ReleaseAuthorizationError("Invalid trustee key type.")
    return loaded


def bootstrap_default_trustees(
    db: Session,
    *,
    keys_dir: str | Path | None = None,
) -> list[Trustee]:
    """Ensure the 5 canonical release trustees are registered with Ed25519 public keys."""
    existing = list(db.scalars(select(Trustee).order_by(Trustee.code.asc())).all())
    by_code = {t.code: t for t in existing}

    created_any = False
    for code, name, role, email in DEFAULT_TRUSTEES:
        if code in by_code:
            continue
        priv_path = _trustee_priv_path(code, keys_dir)
        if priv_path.exists():
            priv = load_dev_trustee_private_key(code, keys_dir)
        else:
            priv = Ed25519PrivateKey.generate()
            priv_path.write_bytes(
                priv.private_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PrivateFormat.PKCS8,
                    encryption_algorithm=serialization.NoEncryption(),
                )
            )
        pub_raw = priv.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        pub_pem = priv.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("ascii")
        key_id = f"tr-ed25519-{hashlib.sha256(pub_raw).hexdigest()[:12]}"

        db.add(
            Trustee(
                code=code,
                name=name,
                role=role,
                email=email,
                key_id=key_id,
                public_key_pem=pub_pem,
                status="active",
            )
        )
        created_any = True

    if created_any:
        db.commit()
    return list(db.scalars(select(Trustee).order_by(Trustee.code.asc())).all())


def build_trustee_approval_payload(
    *,
    release_request_id: int,
    exam_id: int,
    registry_id: int,
    registry_version: int,
    merkle_root: str,
    release_scope: str,
    target_centre_id: int | None,
    window_start: datetime,
    window_end: datetime,
    trustee_id: int,
    trustee_code: str,
    key_id: str,
    approved_at: datetime,
    approval_nonce: str,
) -> dict[str, Any]:
    return {
        "approval_version": "1.0",
        "release_request_id": int(release_request_id),
        "exam_id": int(exam_id),
        "registry_id": int(registry_id),
        "registry_version": int(registry_version),
        "merkle_root": str(merkle_root).lower(),
        "release_scope": release_scope,
        "target_centre_id": int(target_centre_id) if target_centre_id is not None else None,
        "window_start": window_start.astimezone(timezone.utc).isoformat(),
        "window_end": window_end.astimezone(timezone.utc).isoformat(),
        "trustee_id": int(trustee_id),
        "trustee_code": trustee_code,
        "key_id": key_id,
        "approved_at": approved_at.astimezone(timezone.utc).isoformat(),
        "approval_nonce": approval_nonce,
    }


def canonicalize_trustee_approval(payload: dict[str, Any]) -> bytes:
    return APPROVAL_DOMAIN_TAG + canonical_json_bytes(payload)


def sign_trustee_approval_payload(payload: dict[str, Any], private_key: Ed25519PrivateKey) -> str:
    sig = private_key.sign(canonicalize_trustee_approval(payload))
    return base64.b64encode(sig).decode("ascii")


def verify_trustee_approval_signature(
    payload: dict[str, Any],
    signature_b64: str,
    public_key_pem: str,
) -> bool:
    try:
        pub = serialization.load_pem_public_key(public_key_pem.encode("utf-8"))
        if not isinstance(pub, Ed25519PublicKey):
            return False
        sig = base64.b64decode(signature_b64, validate=True)
        pub.verify(sig, canonicalize_trustee_approval(payload))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def _record_event(
    db: Session,
    *,
    event_type: str,
    outcome: str,
    mode: str = "central",
    exam_id: int | None = None,
    centre_id: int | None = None,
    release_request_id: int | None = None,
    package_id: int | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        CentreReleaseEvent(
            exam_id=exam_id,
            centre_id=centre_id,
            release_request_id=release_request_id,
            package_id=package_id,
            event_type=event_type,
            mode=mode,
            outcome=outcome,
            details=details or {},
        )
    )


def create_release_request(
    db: Session,
    *,
    exam_id: int | None = None,
    registry_id: int | None = None,
    release_scope: str = "all_centres",
    target_centre_id: int | None = None,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
    expires_at: datetime | None = None,
    initiated_by: str = "examination-controller",
) -> ReleaseRequest:
    if release_scope not in ("all_centres", "online_only", "offline_only", "single_centre"):
        raise ReleaseAuthorizationError(f"Unsupported release_scope '{release_scope}'.")
    if release_scope == "single_centre" and target_centre_id is None:
        raise ReleaseAuthorizationError("target_centre_id is required when release_scope is 'single_centre'.")

    if registry_id is not None:
        reg = db.get(AssignmentRegistry, registry_id)
        if reg is None:
            raise ReleaseAuthorizationError(f"Assignment registry #{registry_id} not found.")
    elif exam_id is not None:
        reg = db.scalar(
            select(AssignmentRegistry)
            .where(AssignmentRegistry.exam_id == exam_id, AssignmentRegistry.status == "committed")
            .order_by(AssignmentRegistry.registry_version.desc())
            .limit(1)
        )
        if reg is None:
            raise ReleaseAuthorizationError(f"No committed Merkle registry found for exam #{exam_id}.")
    else:
        reg = db.scalar(
            select(AssignmentRegistry)
            .where(AssignmentRegistry.status == "committed")
            .order_by(AssignmentRegistry.id.desc())
            .limit(1)
        )
        if reg is None:
            raise ReleaseAuthorizationError("No committed Merkle registry found.")

    exam = db.get(Exam, reg.exam_id)
    assert exam is not None

    now = datetime.now(timezone.utc)
    w_start = window_start or (now - timedelta(minutes=5))
    w_end = window_end or (now + timedelta(hours=4))
    exp = expires_at or w_end

    if w_start >= w_end:
        raise ReleaseAuthorizationError("window_start must be strictly earlier than window_end.")
    if exp <= now:
        raise ReleaseAuthorizationError("expires_at must be in the future.")

    req_code = f"REL-{exam.code}-V{reg.registry_version:02d}-{secrets.token_hex(4).upper()}"
    req = ReleaseRequest(
        request_code=req_code,
        exam_id=exam.id,
        registry_id=reg.id,
        registry_version=reg.registry_version,
        merkle_root=reg.merkle_root,
        release_scope=release_scope,
        target_centre_id=target_centre_id,
        quorum_required=3,
        window_start=w_start,
        window_end=w_end,
        expires_at=exp,
        status="pending",
        initiated_by=initiated_by.strip() or "examination-controller",
    )
    db.add(req)
    db.flush()
    _record_event(
        db,
        event_type="release_request_created",
        outcome="success",
        exam_id=exam.id,
        release_request_id=req.id,
        details={
            "request_code": req.request_code,
            "registry_version": reg.registry_version,
            "release_scope": release_scope,
        },
    )
    db.commit()
    db.refresh(req)
    return req


def submit_trustee_approval(
    db: Session,
    *,
    release_request_id: int,
    trustee_id: int,
    canonical_payload: dict[str, Any],
    signature_b64: str,
    now_override: datetime | None = None,
) -> TrusteeApproval:
    req = db.get(ReleaseRequest, release_request_id)
    if req is None:
        raise ReleaseAuthorizationError(f"Release request #{release_request_id} not found.")

    trustee = db.get(Trustee, trustee_id)
    if trustee is None:
        raise ReleaseAuthorizationError(f"Trustee #{trustee_id} not found.")

    now = now_override or datetime.now(timezone.utc)
    if req.status == "revoked":
        _record_event(
            db,
            event_type="approval_rejected",
            outcome="failure",
            exam_id=req.exam_id,
            release_request_id=req.id,
            details={"trustee_code": trustee.code, "reason": "release_request_revoked"},
        )
        db.commit()
        raise ReleaseAuthorizationError("Release request has been revoked.")

    if now > req.expires_at:
        req.status = "expired"
        _record_event(
            db,
            event_type="approval_rejected",
            outcome="failure",
            exam_id=req.exam_id,
            release_request_id=req.id,
            details={"trustee_code": trustee.code, "reason": "release_request_expired"},
        )
        db.commit()
        raise ReleaseAuthorizationError("Release request has expired.")

    if trustee.status != "active":
        _record_event(
            db,
            event_type="approval_rejected",
            outcome="failure",
            exam_id=req.exam_id,
            release_request_id=req.id,
            details={"trustee_code": trustee.code, "reason": "trustee_revoked"},
        )
        db.commit()
        raise ReleaseAuthorizationError(f"Trustee {trustee.code} is revoked and cannot approve.")

    # Reject duplicate approval from same trustee on this release request
    existing = db.scalar(
        select(TrusteeApproval).where(
            TrusteeApproval.release_request_id == req.id,
            TrusteeApproval.trustee_id == trustee.id,
        )
    )
    if existing is not None:
        raise ReleaseConflictError(f"Trustee {trustee.code} has already approved release request {req.request_code}.")

    # Reject replayed approval nonce
    approval_nonce = str(canonical_payload.get("approval_nonce", ""))
    if not approval_nonce:
        raise ReleaseAuthorizationError("Approval payload must include approval_nonce.")
    replayed_nonce = db.scalar(
        select(TrusteeApproval.id).where(TrusteeApproval.approval_nonce == approval_nonce)
    )
    if replayed_nonce is not None:
        raise ReleaseConflictError("Replayed trustee approval nonce detected.")

    # Bind payload fields strictly to the release request & trustee
    if (
        canonical_payload.get("release_request_id") != req.id
        or canonical_payload.get("exam_id") != req.exam_id
        or canonical_payload.get("registry_id") != req.registry_id
        or canonical_payload.get("registry_version") != req.registry_version
        or str(canonical_payload.get("merkle_root", "")).lower() != req.merkle_root.lower()
        or canonical_payload.get("release_scope") != req.release_scope
        or canonical_payload.get("target_centre_id") != req.target_centre_id
        or canonical_payload.get("trustee_id") != trustee.id
        or canonical_payload.get("key_id") != trustee.key_id
    ):
        _record_event(
            db,
            event_type="approval_rejected",
            outcome="failure",
            exam_id=req.exam_id,
            release_request_id=req.id,
            details={"trustee_code": trustee.code, "reason": "binding_mismatch"},
        )
        db.commit()
        raise ReleaseAuthorizationError("Trustee approval payload does not match exam/registry/scope bindings.")

    sig_ok = verify_trustee_approval_signature(canonical_payload, signature_b64, trustee.public_key_pem)
    if not sig_ok:
        _record_event(
            db,
            event_type="approval_signature_failed",
            outcome="failure",
            exam_id=req.exam_id,
            release_request_id=req.id,
            details={"trustee_code": trustee.code, "key_id": trustee.key_id},
        )
        db.commit()
        raise ReleaseAuthorizationError(f"Invalid Ed25519 signature for trustee {trustee.code}.")

    approved_at_raw = canonical_payload.get("approved_at")
    approved_at = datetime.fromisoformat(approved_at_raw) if isinstance(approved_at_raw, str) else now

    approval = TrusteeApproval(
        release_request_id=req.id,
        trustee_id=trustee.id,
        key_id=trustee.key_id,
        approval_nonce=approval_nonce,
        canonical_payload=canonical_payload,
        payload_hash=sha256_hex(canonicalize_trustee_approval(canonical_payload)),
        signature_b64=signature_b64,
        signature_verified=True,
        approved_at=approved_at,
    )
    db.add(approval)
    db.flush()

    _record_event(
        db,
        event_type="trustee_approval_verified",
        outcome="success",
        exam_id=req.exam_id,
        release_request_id=req.id,
        details={"trustee_code": trustee.code, "key_id": trustee.key_id, "payload_hash": approval.payload_hash},
    )
    db.commit()
    db.refresh(approval)
    return approval


def dev_sign_and_submit_trustee_approval(
    db: Session,
    *,
    release_request_id: int,
    trustee_id: int,
    keys_dir: str | Path | None = None,
) -> TrusteeApproval:
    """Dev-mode helper that signs the approval payload using the trustee's local PEM key and submits it."""
    req = db.get(ReleaseRequest, release_request_id)
    if req is None:
        raise ReleaseAuthorizationError(f"Release request #{release_request_id} not found.")
    trustee = db.get(Trustee, trustee_id)
    if trustee is None:
        raise ReleaseAuthorizationError(f"Trustee #{trustee_id} not found.")
    if trustee.status != "active":
        raise ReleaseAuthorizationError(f"Trustee {trustee.code} is revoked and cannot approve.")

    priv = load_dev_trustee_private_key(trustee.code, keys_dir=keys_dir)
    now = datetime.now(timezone.utc)
    payload = build_trustee_approval_payload(
        release_request_id=req.id,
        exam_id=req.exam_id,
        registry_id=req.registry_id,
        registry_version=req.registry_version,
        merkle_root=req.merkle_root,
        release_scope=req.release_scope,
        target_centre_id=req.target_centre_id,
        window_start=req.window_start,
        window_end=req.window_end,
        trustee_id=trustee.id,
        trustee_code=trustee.code,
        key_id=trustee.key_id,
        approved_at=now,
        approval_nonce=secrets.token_hex(16),
    )
    sig_b64 = sign_trustee_approval_payload(payload, priv)
    return submit_trustee_approval(
        db,
        release_request_id=req.id,
        trustee_id=trustee.id,
        canonical_payload=payload,
        signature_b64=sig_b64,
    )


def revoke_trustee(db: Session, trustee_id: int) -> Trustee:
    trustee = db.get(Trustee, trustee_id)
    if trustee is None:
        raise ReleaseAuthorizationError(f"Trustee #{trustee_id} not found.")
    trustee.status = "revoked"
    trustee.revoked_at = datetime.now(timezone.utc)
    _record_event(
        db,
        event_type="trustee_revoked",
        outcome="success",
        details={"trustee_code": trustee.code, "key_id": trustee.key_id},
    )
    db.commit()
    db.refresh(trustee)
    return trustee


def _select_target_centres(
    db: Session, req: ReleaseRequest, registry: AssignmentRegistry
) -> list[tuple[Centre, AssignmentRegistryLeaf]]:
    rows = db.execute(
        select(Centre, AssignmentRegistryLeaf)
        .join(AssignmentRegistryLeaf, AssignmentRegistryLeaf.centre_id == Centre.id)
        .where(AssignmentRegistryLeaf.registry_id == registry.id)
        .order_by(Centre.code.asc())
    ).all()

    selected: list[tuple[Centre, AssignmentRegistryLeaf]] = []
    for c, lf in rows:
        if req.release_scope == "all_centres":
            selected.append((c, lf))
        elif req.release_scope == "online_only" and c.connectivity_mode == "online":
            selected.append((c, lf))
        elif req.release_scope == "offline_only" and c.connectivity_mode == "offline":
            selected.append((c, lf))
        elif req.release_scope == "single_centre" and c.id == req.target_centre_id:
            selected.append((c, lf))
    return selected


def authorize_release_request(
    db: Session,
    release_request_id: int,
    *,
    now_override: datetime | None = None,
    key_provider: KeyProvider | None = None,
    storage: PackageStorage | None = None,
    vaults_dir: str | Path | None = None,
) -> tuple[ReleaseCertificate, int]:
    """
    Validate >= 3 distinct active trustee Ed25519 approvals, verify the Merkle root
    commitment, committed assignments, and package manifest signatures/hashes, then
    issue the ReleaseCertificate, CentreKeyEnvelopes, and <=200B ReleaseTokens.
    """
    kp = key_provider or get_key_provider()
    store = storage or get_package_storage()
    now = now_override or datetime.now(timezone.utc)

    req = db.get(ReleaseRequest, release_request_id)
    if req is None:
        raise ReleaseAuthorizationError(f"Release request #{release_request_id} not found.")
    if req.status == "revoked":
        raise ReleaseAuthorizationError("Cannot authorize a revoked release request.")
    if now > req.expires_at:
        req.status = "expired"
        db.commit()
        raise ReleaseAuthorizationError("Release request has expired.")

    # If already authorized, return existing certificate idempotently
    existing_cert = db.scalar(
        select(ReleaseCertificate).where(ReleaseCertificate.release_request_id == req.id)
    )
    if existing_cert is not None and req.status == "authorized":
        token_cnt = len(
            db.scalars(select(ReleaseToken.id).where(ReleaseToken.release_request_id == req.id)).all()
        )
        return existing_cert, token_cnt

    # 1. Re-verify all trustee approvals cryptographically (must have >= 3 distinct active trustees)
    approval_rows = db.execute(
        select(TrusteeApproval, Trustee)
        .join(Trustee, TrusteeApproval.trustee_id == Trustee.id)
        .where(TrusteeApproval.release_request_id == req.id)
        .order_by(TrusteeApproval.approved_at.asc())
    ).all()

    valid_approvals: list[tuple[TrusteeApproval, Trustee]] = []
    seen_trustees: set[int] = set()
    for appr, trustee in approval_rows:
        if trustee.status != "active" or trustee.id in seen_trustees:
            continue
        if appr.canonical_payload.get("exam_id") != req.exam_id:
            continue
        if appr.canonical_payload.get("registry_version") != req.registry_version:
            continue
        if str(appr.canonical_payload.get("merkle_root", "")).lower() != req.merkle_root.lower():
            continue
        if not verify_trustee_approval_signature(appr.canonical_payload, appr.signature_b64, trustee.public_key_pem):
            continue
        seen_trustees.add(trustee.id)
        valid_approvals.append((appr, trustee))

    if len(valid_approvals) < req.quorum_required:
        _record_event(
            db,
            event_type="release_authorization_denied",
            outcome="failure",
            exam_id=req.exam_id,
            release_request_id=req.id,
            details={"valid_approvals": len(valid_approvals), "required": req.quorum_required},
        )
        db.commit()
        raise ReleaseAuthorizationError(
            f"Quorum not met: {len(valid_approvals)} valid active trustee approval(s), "
            f"minimum {req.quorum_required} required."
        )

    # 2. Verify signed Merkle root commitment + leaves + package hashes
    integrity_rep = verify_registry_integrity(db, req.registry_id, key_provider=kp)
    if not integrity_rep.is_valid:
        _record_event(
            db,
            event_type="release_authorization_denied",
            outcome="failure",
            exam_id=req.exam_id,
            release_request_id=req.id,
            details={"reason": "registry_integrity_failed", "failures": integrity_rep.failure_reasons},
        )
        db.commit()
        raise ReleaseAuthorizationError(
            f"Merkle registry integrity failed: {'; '.join(integrity_rep.failure_reasons)}"
        )

    registry = db.get(AssignmentRegistry, req.registry_id)
    assert registry is not None

    # 3. Verify package manifest signatures & target scope
    targets = _select_target_centres(db, req, registry)
    if not targets:
        raise ReleaseAuthorizationError(f"No committed centres match release scope '{req.release_scope}'.")

    pkg_ids = [lf.package_id for _, lf in targets]
    pkgs = {
        pkg.id: pkg
        for pkg in db.scalars(select(EncryptedPackage).where(EncryptedPackage.id.in_(pkg_ids))).all()
    }
    for _, lf in targets:
        pkg = pkgs.get(lf.package_id)
        if pkg is None:
            raise ReleaseAuthorizationError(f"Package #{lf.package_id} missing.")
        _, manifest_pub = kp.get_public_verification_key(pkg.signing_key_id)
        raw_bytes = store.get_package(pkg.storage_key)
        pkg_res = verify_stored_package(pkg, raw_bytes, manifest_pub)
        if not pkg_res.is_valid:
            raise ReleaseAuthorizationError(
                f"Package {pkg.package_code} failed manifest/integrity check: {'; '.join(pkg_res.failure_reasons)}"
            )

    # 4. Provision centre X25519 keys and wrapped CentreKeyEnvelopes
    ensure_centre_keys_and_envelopes_for_registry(
        db, registry, expires_at=req.expires_at, vaults_dir=vaults_dir
    )

    # 5. Build and sign ReleaseCertificate
    authority_key_id, authority_priv = kp.get_release_signing_key()
    cert_code = f"CERT-{req.request_code}"
    canonical_cert = {
        "certificate_version": "1.0",
        "certificate_code": cert_code,
        "release_request_id": req.id,
        "request_code": req.request_code,
        "exam_id": req.exam_id,
        "registry_id": req.registry_id,
        "registry_version": req.registry_version,
        "merkle_root": req.merkle_root.lower(),
        "release_scope": req.release_scope,
        "target_centre_id": req.target_centre_id,
        "window_start": req.window_start.astimezone(timezone.utc).isoformat(),
        "window_end": req.window_end.astimezone(timezone.utc).isoformat(),
        "expires_at": req.expires_at.astimezone(timezone.utc).isoformat(),
        "approval_policy": f"{req.quorum_required}-of-5 independent trustee approvals",
        "approval_count": len(valid_approvals),
        "approvals": [
            {
                "approval_id": appr.id,
                "trustee_id": tr.id,
                "trustee_code": tr.code,
                "key_id": tr.key_id,
                "payload_hash": appr.payload_hash,
                "canonical_payload": appr.canonical_payload,
                "signature_b64": appr.signature_b64,
            }
            for appr, tr in valid_approvals
        ],
        "authority_key_id": authority_key_id,
        "issued_at": now.astimezone(timezone.utc).isoformat(),
    }
    cert_bytes = CERTIFICATE_DOMAIN_TAG + canonical_json_bytes(canonical_cert)
    cert_hash = sha256_hex(cert_bytes)
    cert_sig = base64.b64encode(authority_priv.sign(cert_bytes)).decode("ascii")

    cert = ReleaseCertificate(
        release_request_id=req.id,
        certificate_code=cert_code,
        exam_id=req.exam_id,
        registry_id=req.registry_id,
        registry_version=req.registry_version,
        merkle_root=req.merkle_root.lower(),
        approval_count=len(valid_approvals),
        trustee_approval_ids=[appr.id for appr, _ in valid_approvals],
        canonical_certificate=canonical_cert,
        certificate_hash=cert_hash,
        authority_key_id=authority_key_id,
        authority_signature_b64=cert_sig,
    )
    db.add(cert)
    db.flush()

    # 6. Issue compact <=200-byte binary ReleaseTokens for all target centres
    w_start_ts = int(req.window_start.timestamp())
    exp_ts = int(req.expires_at.timestamp())

    token_rows: list[dict[str, Any]] = []
    for centre, lf in targets:
        pkg = pkgs[lf.package_id]
        token_bytes, nonce_hex = encode_and_sign_release_token(
            release_scope=req.release_scope,
            exam_id=req.exam_id,
            centre_id=centre.id,
            registry_version=req.registry_version,
            package_id=pkg.id,
            package_version=pkg.package_version,
            package_hash_hex=pkg.package_hash,
            merkle_root_hex=req.merkle_root,
            certificate_hash_hex=cert_hash,
            release_request_id=req.id,
            window_start_ts=w_start_ts,
            expires_at_ts=exp_ts,
            issuer_key_id=authority_key_id,
            signing_key=authority_priv,
        )
        token_rows.append(
            {
                "certificate_id": cert.id,
                "release_request_id": req.id,
                "exam_id": req.exam_id,
                "centre_id": centre.id,
                "package_id": pkg.id,
                "registry_id": req.registry_id,
                "token_nonce_hex": nonce_hex,
                "token_byte_length": len(token_bytes),
                "token_sha256": sha256_hex(token_bytes),
                "token_b64": base64.b64encode(token_bytes).decode("ascii"),
                "issuer_key_id": authority_key_id,
                "window_start": req.window_start,
                "expires_at": req.expires_at,
                "status": "issued",
            }
        )

    for start in range(0, len(token_rows), 500):
        db.execute(insert(ReleaseToken).values(token_rows[start : start + 500]))

    req.status = "authorized"
    _record_event(
        db,
        event_type="quorum_reached_and_authorized",
        outcome="success",
        exam_id=req.exam_id,
        release_request_id=req.id,
        details={
            "certificate_code": cert_code,
            "certificate_hash": cert_hash,
            "approval_count": len(valid_approvals),
            "tokens_issued": len(token_rows),
        },
    )
    db.commit()
    db.refresh(cert)
    return cert, len(token_rows)


def revoke_release_request(db: Session, release_request_id: int, reason: str) -> ReleaseRequest:
    req = db.get(ReleaseRequest, release_request_id)
    if req is None:
        raise ReleaseAuthorizationError(f"Release request #{release_request_id} not found.")
    req.status = "revoked"
    req.revoked_reason = reason.strip() or "Emergency custodian lock"

    tokens = list(db.scalars(select(ReleaseToken).where(ReleaseToken.release_request_id == req.id)).all())
    for tk in tokens:
        if tk.status == "issued":
            tk.status = "revoked"

    _record_event(
        db,
        event_type="release_revoked",
        outcome="success",
        exam_id=req.exam_id,
        release_request_id=req.id,
        details={"reason": req.revoked_reason, "tokens_revoked": len(tokens)},
    )
    db.commit()
    db.refresh(req)
    return req
