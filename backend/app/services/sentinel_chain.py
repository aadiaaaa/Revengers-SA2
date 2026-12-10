"""Shared deterministic hash-chain, sanitization, and Ed25519 request-signing primitives for Ghost Sentinel."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

SENTINEL_CHAIN_DOMAIN = "GHOST-SENTINEL-EVENT-V1"
SENTINEL_REQ_DOMAIN = "GHOST-SENTINEL-REQ-V1"
GENESIS_EVENT_HASH = "0" * 64

CANONICAL_EVENT_TYPES = frozenset(
    {
        "unauthorized_file_access",
        "unexpected_file_modification",
        "unexpected_file_copy_export",
        "unauthorized_decryption_request",
        "unauthorized_key_access",
        "suspicious_file_deletion_or_replacement",
        "monitoring_service_interruption_or_tampering",
        "repeated_auth_failure",
        "benign_system_activity",
        "operational_unlock",
    }
)

FORBIDDEN_METADATA_KEYS = frozenset(
    {
        "plaintext",
        "question_text",
        "questions",
        "answer_key",
        "correct_option",
        "private_key",
        "private_key_pem",
        "aes_key",
        "master_secret",
        "password",
        "password_hash",
        "session_token",
        "access_token",
        "admin_token",
        "trustee_token",
        "raw_token",
        "decrypted_payload",
    }
)

_SENSITIVE_VALUE_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bgpsess_[A-Za-z0-9_\-]{12,}"),
    re.compile(r"\bgp_tr_[A-Za-z0-9_\-]{12,}"),
)


class SentinelValidationError(ValueError):
    """Raised when a security event payload fails validation or secret-sanitization checks."""


def canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalize_utc_iso(ts: datetime | str) -> str:
    if isinstance(ts, str):
        parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    else:
        parsed = ts
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    else:
        parsed = parsed.astimezone(timezone.utc)
    return parsed.isoformat(timespec="microseconds")


def assert_no_sensitive_material(value: Any, *, field_path: str = "root") -> None:
    """Reject any forbidden key names or embedded secret/private-key material in event payloads."""
    if isinstance(value, dict):
        for k, v in value.items():
            k_low = str(k).strip().lower()
            if k_low in FORBIDDEN_METADATA_KEYS:
                raise SentinelValidationError(
                    f"Forbidden sensitive field '{field_path}.{k}' cannot be stored in Sentinel events."
                )
            assert_no_sensitive_material(v, field_path=f"{field_path}.{k}")
    elif isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            assert_no_sensitive_material(item, field_path=f"{field_path}[{idx}]")
    elif isinstance(value, str):
        for pat in _SENSITIVE_VALUE_PATTERNS:
            if pat.search(value):
                raise SentinelValidationError(
                    f"Sensitive token or private-key material detected at '{field_path}'."
                )


def compute_event_evidence_hash(
    *,
    event_id: str,
    centre_id: int,
    device_uid: str,
    paper_id: int | None,
    paper_version: int | None,
    sequence_number: int,
    event_type: str,
    timestamp: datetime | str,
    severity: str,
    actor_identity: str,
    process_identity: str,
    file_path_redacted: str | None,
    description: str,
    metadata_json: dict[str, Any] | None,
    previous_event_hash: str,
) -> str:
    """Compute the deterministic domain-separated SHA-256 hash linking an event into the hash chain."""
    canonical_record = {
        "event_id": event_id,
        "centre_id": int(centre_id),
        "device_uid": device_uid,
        "paper_id": int(paper_id) if paper_id is not None else None,
        "paper_version": int(paper_version) if paper_version is not None else None,
        "sequence_number": int(sequence_number),
        "event_type": event_type,
        "timestamp": normalize_utc_iso(timestamp),
        "severity": severity,
        "actor_identity": actor_identity,
        "process_identity": process_identity,
        "file_path_redacted": file_path_redacted,
        "description": description,
        "metadata_json": metadata_json or {},
        "previous_event_hash": previous_event_hash,
    }
    preimage = SENTINEL_CHAIN_DOMAIN.encode("utf-8") + b"|" + canonical_json_bytes(canonical_record)
    return sha256_hex(preimage)


def build_agent_request_signing_bytes(
    *,
    method: str,
    path: str,
    device_uid: str,
    timestamp_iso: str,
    nonce: str,
    body_bytes: bytes,
) -> bytes:
    body_hash = sha256_hex(body_bytes)
    canonical = (
        f"{SENTINEL_REQ_DOMAIN}|{method.upper()}|{path}|{device_uid}|{timestamp_iso}|{nonce}|{body_hash}"
    )
    return canonical.encode("utf-8")


def generate_device_ed25519_keypair() -> tuple[str, str, str]:
    """Generate (private_key_pem, public_key_pem, public_key_fingerprint_hex)."""
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key()
    priv_pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    pub_pem = pub.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return priv_pem, pub_pem, public_key_fingerprint(pub_pem)


def public_key_fingerprint(public_key_pem: str) -> str:
    pub = load_device_public_key(public_key_pem)
    raw = pub.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return sha256_hex(raw)


def load_device_public_key(public_key_pem: str) -> Ed25519PublicKey:
    loaded = serialization.load_pem_public_key(public_key_pem.encode("utf-8"))
    if not isinstance(loaded, Ed25519PublicKey):
        raise ValueError("Device public key must be an Ed25519 public key.")
    return loaded


def sign_agent_request(
    *,
    private_key_pem: str,
    method: str,
    path: str,
    device_uid: str,
    timestamp_iso: str,
    nonce: str,
    body_bytes: bytes,
) -> str:
    loaded = serialization.load_pem_private_key(private_key_pem.encode("utf-8"), password=None)
    if not isinstance(loaded, Ed25519PrivateKey):
        raise ValueError("Agent private key must be an Ed25519 private key.")
    msg = build_agent_request_signing_bytes(
        method=method,
        path=path,
        device_uid=device_uid,
        timestamp_iso=timestamp_iso,
        nonce=nonce,
        body_bytes=body_bytes,
    )
    return base64.b64encode(loaded.sign(msg)).decode("ascii")


def verify_agent_request_signature(
    *,
    public_key_pem: str,
    signature_b64: str,
    method: str,
    path: str,
    device_uid: str,
    timestamp_iso: str,
    nonce: str,
    body_bytes: bytes,
) -> bool:
    try:
        pub = load_device_public_key(public_key_pem)
        sig = base64.b64decode(signature_b64, validate=True)
        msg = build_agent_request_signing_bytes(
            method=method,
            path=path,
            device_uid=device_uid,
            timestamp_iso=timestamp_iso,
            nonce=nonce,
            body_bytes=body_bytes,
        )
        pub.verify(sig, msg)
        return True
    except (ValueError, InvalidSignature, Exception):
        return False


REGEN_ACK_DOMAIN = "GHOST-REGEN-ACK-V1"


def build_regeneration_ack_signing_bytes(
    *,
    job_uid: str,
    centre_id: int,
    paper_id: int,
    replacement_version: int,
    package_hash: str,
    merkle_root: str,
    nonce: str,
) -> bytes:
    canonical = (
        f"{REGEN_ACK_DOMAIN}|{job_uid}|{int(centre_id)}|{int(paper_id)}|"
        f"{int(replacement_version)}|{package_hash.lower()}|{merkle_root.lower()}|{nonce}"
    )
    return canonical.encode("utf-8")


def sign_regeneration_ack(
    *,
    private_key_pem: str,
    job_uid: str,
    centre_id: int,
    paper_id: int,
    replacement_version: int,
    package_hash: str,
    merkle_root: str,
    nonce: str,
) -> str:
    loaded = serialization.load_pem_private_key(private_key_pem.encode("utf-8"), password=None)
    if not isinstance(loaded, Ed25519PrivateKey):
        raise ValueError("Device private key must be an Ed25519 private key.")
    msg = build_regeneration_ack_signing_bytes(
        job_uid=job_uid,
        centre_id=centre_id,
        paper_id=paper_id,
        replacement_version=replacement_version,
        package_hash=package_hash,
        merkle_root=merkle_root,
        nonce=nonce,
    )
    return base64.b64encode(loaded.sign(msg)).decode("ascii")


def verify_regeneration_ack_signature(
    *,
    public_key_pem: str,
    signature_b64: str,
    job_uid: str,
    centre_id: int,
    paper_id: int,
    replacement_version: int,
    package_hash: str,
    merkle_root: str,
    nonce: str,
) -> bool:
    try:
        pub = load_device_public_key(public_key_pem)
        sig = base64.b64decode(signature_b64, validate=True)
        msg = build_regeneration_ack_signing_bytes(
            job_uid=job_uid,
            centre_id=centre_id,
            paper_id=paper_id,
            replacement_version=replacement_version,
            package_hash=package_hash,
            merkle_root=merkle_root,
            nonce=nonce,
        )
        pub.verify(sig, msg)
        return True
    except (ValueError, InvalidSignature, Exception):
        return False
