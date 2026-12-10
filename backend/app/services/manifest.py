from __future__ import annotations

import base64
from datetime import datetime, timezone
import json
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

MANIFEST_VERSION = "1.0"
MANIFEST_DOMAIN_TAG = b"GHOST-PAPER-2.0-MANIFEST-V1\n"


class ManifestVerificationError(Exception):
    """Raised when Ed25519 manifest signature verification fails."""


def canonicalize_manifest(manifest: dict[str, Any]) -> bytes:
    """Deterministic canonical serialization of manifest metadata for Ed25519 signing."""
    payload = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return MANIFEST_DOMAIN_TAG + payload


def build_manifest(
    *,
    exam_id: int,
    exam_code: str,
    centre_id: int,
    centre_code: str,
    paper_id: int,
    paper_code: str,
    package_code: str,
    package_version: int,
    question_set_hash: str,
    encrypted_questions_hash: str,
    encrypted_answer_key_hash: str,
    questions_nonce_b64: str,
    answer_key_nonce_b64: str,
    signing_key_id: str,
    encryption_algorithm: str = "AES-256-GCM",
    kdf_algorithm: str = "HKDF-SHA256",
    manifest_version: str = MANIFEST_VERSION,
    created_at: datetime | None = None,
) -> dict[str, Any]:
    ts = (created_at or datetime.now(timezone.utc)).isoformat()
    return {
        "manifest_version": manifest_version,
        "package_version": package_version,
        "package_code": package_code,
        "exam_id": exam_id,
        "exam_code": exam_code,
        "centre_id": centre_id,
        "centre_code": centre_code,
        "paper_id": paper_id,
        "paper_code": paper_code,
        "question_set_hash": question_set_hash,
        "encrypted_questions_hash": encrypted_questions_hash,
        "encrypted_answer_key_hash": encrypted_answer_key_hash,
        "encryption_algorithm": encryption_algorithm,
        "kdf_algorithm": kdf_algorithm,
        "signature_algorithm": "Ed25519",
        "nonces": {
            "questions": questions_nonce_b64,
            "answer_key": answer_key_nonce_b64,
        },
        "aad_context": {
            "exam_id": exam_id,
            "centre_id": centre_id,
            "paper_id": paper_id,
            "manifest_version": manifest_version,
            "payload_types": ["questions", "answer_key"],
        },
        "signing_key_id": signing_key_id,
        "created_at": ts,
    }


def sign_manifest(manifest: dict[str, Any], private_key: Ed25519PrivateKey) -> str:
    """Sign canonical manifest bytes with Ed25519 and return base64 signature."""
    canonical = canonicalize_manifest(manifest)
    signature = private_key.sign(canonical)
    return base64.b64encode(signature).decode("ascii")


def verify_manifest_signature(
    manifest: dict[str, Any],
    signature_b64: str,
    public_key: Ed25519PublicKey,
) -> bool:
    """Verify Ed25519 signature over canonical manifest bytes."""
    try:
        sig = base64.b64decode(signature_b64, validate=True)
        canonical = canonicalize_manifest(manifest)
        public_key.verify(sig, canonical)
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False
