from __future__ import annotations

import base64
import json
import os

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app.config import settings
from app.database import get_session_factory
from app.models import Centre, EncryptedPackage, Exam, PackageAuditLog, Paper
from app.services.crypto_vault import (
    CryptoVerificationError,
    build_aad,
    decrypt_aes_gcm,
    encrypt_aes_gcm,
    generate_nonce_96bit,
)
from app.services.key_manager import (
    EnvDevKeyProvider,
    compute_centre_credential_hash,
    get_key_provider,
)
from app.services.manifest import build_manifest, sign_manifest, verify_manifest_signature
from app.services.package_builder import _internal_decrypt_package_for_testing
from app.services.package_storage import get_package_storage


# ---------------------------------------------------------------------------
# 1. AES-256-GCM Encryption Tests
# ---------------------------------------------------------------------------

def test_aes_gcm_roundtrip_and_tamper_failures() -> None:
    key = os.urandom(32)
    wrong_key = os.urandom(32)
    aad = build_aad(exam_id=1, centre_id=10, paper_id=100, manifest_version="1.0", payload_type="questions")
    plaintext = b'{"questions":[{"code":"Q-0001","stem":"Evaluate invariant."}]}'

    enc = encrypt_aes_gcm(key, plaintext, aad)
    assert len(enc.nonce) == 12
    assert len(enc.tag) == 16

    # Valid decryption
    decrypted = decrypt_aes_gcm(key, enc.nonce, enc.ciphertext, enc.tag, aad)
    assert decrypted == plaintext

    # Wrong key must fail
    with pytest.raises(CryptoVerificationError):
        decrypt_aes_gcm(wrong_key, enc.nonce, enc.ciphertext, enc.tag, aad)

    # Modified ciphertext must fail
    tampered_ct = bytearray(enc.ciphertext)
    tampered_ct[0] ^= 0xFF
    with pytest.raises(CryptoVerificationError):
        decrypt_aes_gcm(key, enc.nonce, bytes(tampered_ct), enc.tag, aad)

    # Modified authentication tag must fail
    tampered_tag = bytearray(enc.tag)
    tampered_tag[-1] ^= 0x01
    with pytest.raises(CryptoVerificationError):
        decrypt_aes_gcm(key, enc.nonce, enc.ciphertext, bytes(tampered_tag), aad)

    # Modified AAD (cross-centre or cross-payload-type swap) must fail
    wrong_aad_centre = build_aad(exam_id=1, centre_id=11, paper_id=100, manifest_version="1.0", payload_type="questions")
    wrong_aad_type = build_aad(exam_id=1, centre_id=10, paper_id=100, manifest_version="1.0", payload_type="answer_key")
    with pytest.raises(CryptoVerificationError):
        decrypt_aes_gcm(key, enc.nonce, enc.ciphertext, enc.tag, wrong_aad_centre)
    with pytest.raises(CryptoVerificationError):
        decrypt_aes_gcm(key, enc.nonce, enc.ciphertext, enc.tag, wrong_aad_type)


def test_aes_gcm_nonce_uniqueness() -> None:
    nonces = {generate_nonce_96bit() for _ in range(1000)}
    assert len(nonces) == 1000
    assert all(len(n) == 12 for n in nonces)


# ---------------------------------------------------------------------------
# 2. HKDF-SHA256 Key Isolation Tests
# ---------------------------------------------------------------------------

def test_hkdf_centre_and_exam_key_isolation() -> None:
    kp = EnvDevKeyProvider(master_secret="unit-test-master-secret-32-bytes-minimum")

    key_e1_c1 = kp.derive_centre_encryption_key(exam_id=1, centre_id=1, centre_credential_hash="cred-c1")
    key_e1_c2 = kp.derive_centre_encryption_key(exam_id=1, centre_id=2, centre_credential_hash="cred-c2")
    key_e2_c1 = kp.derive_centre_encryption_key(exam_id=2, centre_id=1, centre_credential_hash="cred-c1")

    assert len(key_e1_c1) == 32
    assert key_e1_c1 != key_e1_c2
    assert key_e1_c1 != key_e2_c1
    assert key_e1_c2 != key_e2_c1


# ---------------------------------------------------------------------------
# 3. Ed25519 Manifest Signing & Verification Tests
# ---------------------------------------------------------------------------

def test_manifest_signing_and_tamper_detection() -> None:
    priv = Ed25519PrivateKey.generate()
    other_priv = Ed25519PrivateKey.generate()

    manifest = build_manifest(
        exam_id=1,
        exam_code="GP-2026-MAIN",
        centre_id=1,
        centre_code="CTR-001",
        paper_id=1,
        paper_code="GP2-CTR001",
        package_code="PKG-1-V01",
        package_version=1,
        question_set_hash="a" * 64,
        encrypted_questions_hash="b" * 64,
        encrypted_answer_key_hash="c" * 64,
        questions_nonce_b64=base64.b64encode(b"123456789012").decode("ascii"),
        answer_key_nonce_b64=base64.b64encode(b"210987654321").decode("ascii"),
        signing_key_id="ed25519-test",
    )

    sig = sign_manifest(manifest, priv)
    assert verify_manifest_signature(manifest, sig, priv.public_key()) is True

    # Modified manifest fails verification
    tampered = dict(manifest)
    tampered["centre_id"] = 2
    assert verify_manifest_signature(tampered, sig, priv.public_key()) is False

    # Wrong verification key fails verification
    assert verify_manifest_signature(manifest, sig, other_priv.public_key()) is False


# ---------------------------------------------------------------------------
# 4. Package Creation, Separation, Security Boundaries & Scale (500 Centres)
# ---------------------------------------------------------------------------

def _ensure_500_papers_exist(admin_client) -> int:
    jobs = admin_client.get("/api/factory/jobs").json()
    completed = [j for j in jobs if j["status"] == "completed" and j["generated_papers"] == 500]
    if completed:
        return completed[0]["id"]

    admin_client.post("/api/factory/seed-benchmark?reset=true")
    exams = admin_client.get("/api/exams").json()
    gen = admin_client.post(
        "/api/factory/generate",
        json={
            "exam_id": exams[0]["id"],
            "seed": 202601,
            "paper_count": 500,
            "run_async": False,
            "auto_integrate": False,
        },
    )
    assert gen.status_code == 201, gen.text
    return gen.json()["id"]


def test_single_package_separation_cross_centre_isolation_and_retry(admin_client) -> None:
    job_id = _ensure_500_papers_exist(admin_client)
    papers = admin_client.get(f"/api/papers?job_id={job_id}&page=1&page_size=5").json()["items"]
    p1 = papers[0]
    p2 = papers[1]

    # Generate package for CTR-001
    gen1 = admin_client.post(f"/api/crypto/packages/generate/{p1['id']}")
    assert gen1.status_code == 201, gen1.text
    pkg1 = gen1.json()
    assert pkg1["centre_id"] == p1["centre_id"]
    assert pkg1["exam_id"] == p1["exam_id"]
    assert pkg1["paper_id"] == p1["id"]
    assert pkg1["package_version"] == 1
    assert pkg1["encryption_status"] == "encrypted"
    assert pkg1["signature_status"] == "verified"
    assert pkg1["integrity_status"] == "verified"
    assert pkg1["release_status"] == "locked"
    assert pkg1["questions_nonce_b64"] != pkg1["answer_key_nonce_b64"]

    # Ensure no secrets or storage path leaked in package metadata API
    serialized_pkg = json.dumps(pkg1)
    assert settings.resolve_master_secret() not in serialized_pkg
    assert "storage_key" not in pkg1
    assert ".packages" not in serialized_pkg
    assert "correct_option" not in serialized_pkg

    # Safe retry without force_new_version reuses version 1 cleanly
    retry_resp = admin_client.post(f"/api/crypto/packages/generate/{p1['id']}")
    assert retry_resp.status_code == 201
    assert retry_resp.json()["id"] == pkg1["id"]
    assert retry_resp.json()["package_version"] == 1

    # Explicit new version increments cleanly
    v2_resp = admin_client.post(f"/api/crypto/packages/generate/{p1['id']}", json={"force_new_version": True})
    assert v2_resp.status_code == 201
    pkg1_v2 = v2_resp.json()
    assert pkg1_v2["package_version"] == 2
    assert pkg1_v2["questions_nonce_b64"] != pkg1["questions_nonce_b64"]

    # Student/centre distribution endpoint exposes ciphertext only (no plaintext answers or questions)
    dist_resp = admin_client.get(f"/api/crypto/packages/{pkg1_v2['id']}/distribution")
    assert dist_resp.status_code == 200
    dist = dist_resp.json()
    assert dist["release_status"] == "locked"
    assert dist["encrypted_answer_key_present"] is True
    assert "ciphertext_b64" in dist["encrypted_questions"]
    dist_str = json.dumps(dist)
    assert "correct_option" not in dist_str
    assert settings.resolve_master_secret() not in dist_str

    # Internal decryption test: separate payloads & cross-centre failure
    session_factory = get_session_factory()
    storage = get_package_storage()
    with session_factory() as db:
        db_pkg = db.get(EncryptedPackage, pkg1_v2["id"])
        assert db_pkg is not None
        centre_1 = db.get(Centre, p1["centre_id"])
        centre_2 = db.get(Centre, p2["centre_id"])
        assert centre_1 is not None and centre_2 is not None
        raw_bytes = storage.get_package(db_pkg.storage_key)

        q_plain, ak_plain = _internal_decrypt_package_for_testing(
            raw_package_bytes=raw_bytes,
            exam_id=p1["exam_id"],
            centre=centre_1,
            paper_id=p1["id"],
        )
        assert q_plain["payload_type"] == "questions"
        assert len(q_plain["questions"]) == 90
        assert all("correct_option" not in item for item in q_plain["questions"])
        assert ak_plain["payload_type"] == "answer_key"
        assert len(ak_plain["answers"]) == 90
        assert all(item["correct_option"] in ("A", "B", "C", "D") for item in ak_plain["answers"])

        # Centre 2 CANNOT decrypt Centre 1's package
        with pytest.raises(CryptoVerificationError):
            _internal_decrypt_package_for_testing(
                raw_package_bytes=raw_bytes,
                exam_id=p1["exam_id"],
                centre=centre_2,
                paper_id=p1["id"],
            )


def test_500_centre_bulk_encryption_and_tamper_detection(admin_client) -> None:
    job_id = _ensure_500_papers_exist(admin_client)

    # Bulk encrypt all 500 centre papers
    bulk_resp = admin_client.post(
        "/api/crypto/packages/generate-bulk",
        json={"job_id": job_id, "force_new_version": False},
    )
    assert bulk_resp.status_code == 200, bulk_resp.text
    bulk_data = bulk_resp.json()
    assert bulk_data["total_papers"] == 500
    assert bulk_data["created_count"] + bulk_data["reused_count"] == 500
    print(
        f"\n[CRYPTO BENCHMARK] 500 centre packages processed in {bulk_data['duration_ms']} ms "
        f"(created={bulk_data['created_count']}, reused={bulk_data['reused_count']})"
    )

    # Verify status summary shows 500/500 encrypted, signed, verified, locked
    status_resp = admin_client.get(f"/api/crypto/status?job_id={job_id}")
    assert status_resp.status_code == 200
    st = status_resp.json()
    assert st["total_papers"] == 500
    assert st["encrypted_count"] == 500
    assert st["signature_verified_count"] == 500
    assert st["integrity_verified_count"] == 500
    assert st["verification_failed_count"] == 0
    assert st["locked_count"] == 500
    assert st["provider_metadata"]["is_hardware_kms"] is False

    # Bulk verify all 500 packages
    verify_bulk = admin_client.post("/api/crypto/packages/verify-bulk", json={"job_id": job_id})
    assert verify_bulk.status_code == 200
    vb = verify_bulk.json()
    assert vb["total_verified_checked"] == 500
    assert vb["verified_count"] == 500
    assert vb["failed_count"] == 0

    # Verify all 500 derived centre keys are distinct & no secrets exist in DB
    kp = get_key_provider()
    session_factory = get_session_factory()
    storage = get_package_storage()
    with session_factory() as db:
        centres = db.scalars(select(Centre).where(Centre.is_active.is_(True)).limit(500)).all()
        exam = db.scalar(select(Exam).order_by(Exam.id.asc()).limit(1))
        assert exam is not None
        derived_keys = {
            kp.derive_centre_encryption_key(exam.id, c.id, compute_centre_credential_hash(c))
            for c in centres
        }
        assert len(derived_keys) == 500

        # Public key endpoint works
        pk_resp = admin_client.get("/api/crypto/public-key")
        assert pk_resp.status_code == 200
        assert "BEGIN PUBLIC KEY" in pk_resp.json()["public_key_pem"]

        # Tamper test on one stored package file: modify ciphertext -> verify must reject & mark failed
        target_pkg = db.scalars(
            select(EncryptedPackage).where(EncryptedPackage.exam_id == exam.id).order_by(EncryptedPackage.id.desc()).limit(1)
        ).first()
        assert target_pkg is not None

        original_bytes = storage.get_package(target_pkg.storage_key)
        tampered_obj = json.loads(original_bytes.decode("utf-8"))
        ct_bytes = bytearray(base64.b64decode(tampered_obj["encrypted_questions"]["ciphertext_b64"]))
        ct_bytes[0] ^= 0x55
        tampered_obj["encrypted_questions"]["ciphertext_b64"] = base64.b64encode(bytes(ct_bytes)).decode("ascii")
        storage.put_package(target_pkg.storage_key, json.dumps(tampered_obj).encode("utf-8"))

        tamper_verify = admin_client.post(f"/api/crypto/packages/{target_pkg.id}/verify")
        assert tamper_verify.status_code == 200
        tv = tamper_verify.json()
        assert tv["is_valid"] is False
        assert tv["questions_hash_valid"] is False
        assert tv["package_hash_valid"] is False
        assert tv["integrity_status"] == "failed"

        # Restore original valid bytes and re-verify cleanly
        storage.put_package(target_pkg.storage_key, original_bytes)
        restore_verify = admin_client.post(f"/api/crypto/packages/{target_pkg.id}/verify")
        assert restore_verify.status_code == 200
        assert restore_verify.json()["is_valid"] is True

        # Ensure audit logs recorded creation and verification without secrets
        logs = db.scalars(select(PackageAuditLog).where(PackageAuditLog.package_id == target_pkg.id)).all()
        assert len(logs) >= 3
        logs_dump = json.dumps([l.details for l in logs])
        assert settings.resolve_master_secret() not in logs_dump
        assert "correct_option" not in logs_dump
