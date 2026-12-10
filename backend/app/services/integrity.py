from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from app.models import EncryptedPackage
from app.services.manifest import verify_manifest_signature


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


@dataclass(frozen=True)
class PackageVerificationResult:
    package_id: int
    package_code: str
    is_valid: bool
    signature_valid: bool
    metadata_bound_valid: bool
    questions_hash_valid: bool
    answer_key_hash_valid: bool
    package_hash_valid: bool
    failure_reasons: list[str]


def verify_stored_package(
    pkg_record: EncryptedPackage,
    raw_package_bytes: bytes,
    public_key: Ed25519PublicKey,
) -> PackageVerificationResult:
    """
    Verify an encrypted package file against its Ed25519 signature FIRST,
    then verify metadata bindings and SHA-256 integrity hashes.
    """
    failure_reasons: list[str] = []

    try:
        envelope = json.loads(raw_package_bytes.decode("utf-8"))
        manifest = envelope["manifest"]
        signature_b64 = envelope["manifest_signature_b64"]
        enc_q = envelope["encrypted_questions"]
        enc_ak = envelope["encrypted_answer_key"]
    except Exception as exc:
        return PackageVerificationResult(
            package_id=pkg_record.id,
            package_code=pkg_record.package_code,
            is_valid=False,
            signature_valid=False,
            metadata_bound_valid=False,
            questions_hash_valid=False,
            answer_key_hash_valid=False,
            package_hash_valid=False,
            failure_reasons=[f"Malformed encrypted package envelope: {exc}"],
        )

    # 1. Verify Ed25519 signature BEFORE trusting any package metadata
    signature_valid = verify_manifest_signature(manifest, signature_b64, public_key)
    if not signature_valid:
        failure_reasons.append("Ed25519 manifest signature verification failed.")
        return PackageVerificationResult(
            package_id=pkg_record.id,
            package_code=pkg_record.package_code,
            is_valid=False,
            signature_valid=False,
            metadata_bound_valid=False,
            questions_hash_valid=False,
            answer_key_hash_valid=False,
            package_hash_valid=False,
            failure_reasons=failure_reasons,
        )

    # 2. Verify trusted metadata binding between signed manifest and PostgreSQL record
    metadata_bound_valid = (
        manifest.get("exam_id") == pkg_record.exam_id
        and manifest.get("centre_id") == pkg_record.centre_id
        and manifest.get("paper_id") == pkg_record.paper_id
        and manifest.get("package_version") == pkg_record.package_version
        and manifest.get("manifest_version") == pkg_record.manifest_version
        and manifest.get("question_set_hash") == pkg_record.question_set_hash
        and manifest.get("signing_key_id") == pkg_record.signing_key_id
        and manifest.get("nonces", {}).get("questions") == enc_q.get("nonce_b64")
        and manifest.get("nonces", {}).get("answer_key") == enc_ak.get("nonce_b64")
        and enc_q.get("nonce_b64") != enc_ak.get("nonce_b64")
    )
    if not metadata_bound_valid:
        failure_reasons.append("Signed manifest metadata does not match package identity or nonces.")

    # 3. Verify SHA-256 hashes of encrypted payloads and final package bytes
    q_hash_actual = sha256_hex(canonical_json_bytes(enc_q))
    questions_hash_valid = (
        q_hash_actual == manifest.get("encrypted_questions_hash")
        and q_hash_actual == pkg_record.encrypted_questions_hash
    )
    if not questions_hash_valid:
        failure_reasons.append("Encrypted question payload SHA-256 mismatch.")

    ak_hash_actual = sha256_hex(canonical_json_bytes(enc_ak))
    answer_key_hash_valid = (
        ak_hash_actual == manifest.get("encrypted_answer_key_hash")
        and ak_hash_actual == pkg_record.encrypted_answer_key_hash
    )
    if not answer_key_hash_valid:
        failure_reasons.append("Encrypted answer-key payload SHA-256 mismatch.")

    pkg_hash_actual = sha256_hex(raw_package_bytes)
    package_hash_valid = pkg_hash_actual == pkg_record.package_hash
    if not package_hash_valid:
        failure_reasons.append("Final package archive SHA-256 mismatch.")

    is_valid = (
        signature_valid
        and metadata_bound_valid
        and questions_hash_valid
        and answer_key_hash_valid
        and package_hash_valid
    )

    return PackageVerificationResult(
        package_id=pkg_record.id,
        package_code=pkg_record.package_code,
        is_valid=is_valid,
        signature_valid=signature_valid,
        metadata_bound_valid=metadata_bound_valid,
        questions_hash_valid=questions_hash_valid,
        answer_key_hash_valid=answer_key_hash_valid,
        package_hash_valid=package_hash_valid,
        failure_reasons=failure_reasons,
    )
