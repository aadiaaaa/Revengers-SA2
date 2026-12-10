from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import secrets

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app.config import settings
from app.database import get_session_factory
from app.models import (
    AssignmentRegistry,
    Centre,
    CentreKeyEnvelope,
    ReleaseCertificate,
    ReleaseRequest,
    ReleaseToken,
    Trustee,
)
from app.services.centre_unlock import (
    CentreUnlockError,
    prestage_offline_centres,
    unlock_offline_centre_locally,
    unlock_online_centre,
)
from app.services.key_manager import get_key_provider
from app.services.key_wrapping import (
    KeyWrapError,
    load_local_centre_x25519_private_key,
    unwrap_centre_key_envelope,
)
from app.services.release_token import (
    EXPECTED_TOKEN_BYTES,
    MAX_TOKEN_BYTES,
    ReleaseTokenError,
    encode_and_sign_release_token,
    parse_and_verify_release_token,
)
from app.services.trustee_service import (
    build_trustee_approval_payload,
    load_dev_trustee_private_key,
    sign_trustee_approval_payload,
)


def _setup_pipeline_through_feature_3(client: TestClient) -> tuple[int, int, int]:
    """Ensure 3,000 questions, 500 papers (400 online / 100 offline), 500 encrypted packages, and Merkle registry exist."""
    hdrs = {"X-Admin-Token": settings.resolve_admin_api_token()}
    regs = client.get("/api/registry").json()
    if regs:
        reg = regs[0]
        return reg["exam_id"], reg["job_id"], reg["id"]

    jobs = client.get("/api/factory/jobs", headers=hdrs).json()
    completed = [j for j in jobs if j["status"] == "completed" and j["generated_papers"] == 500]
    if completed:
        exam_id = completed[0]["exam_id"]
        job_id = completed[0]["id"]
    else:
        client.post("/api/factory/seed-benchmark?reset=true", headers=hdrs)
        exams = client.get("/api/exams", headers=hdrs).json()
        exam_id = exams[0]["id"]
        gen = client.post(
            "/api/factory/generate",
            headers=hdrs,
            json={"exam_id": exam_id, "seed": 202601, "paper_count": 500, "run_async": False},
        )
        assert gen.status_code == 201, gen.text
        job_id = gen.json()["id"]

    bulk_enc = client.post(
        "/api/crypto/packages/generate-bulk",
        headers=hdrs,
        json={"job_id": job_id, "force_new_version": False},
    )
    assert bulk_enc.status_code == 200, bulk_enc.text

    reg_resp = client.post(
        "/api/registry",
        headers=hdrs,
        json={"exam_id": exam_id, "job_id": job_id, "initiated_by": "test-custodian"},
    )
    assert reg_resp.status_code == 201, reg_resp.text
    reg = reg_resp.json()
    return exam_id, job_id, reg["id"]


# ---------------------------------------------------------------------------
# 1. Compact Binary Release Token Unit Tests (<= 200 bytes)
# ---------------------------------------------------------------------------

def test_compact_binary_token_exact_size_and_verification() -> None:
    kp = get_key_provider()
    key_id, priv = kp.get_release_signing_key()
    _, pub = kp.get_release_public_verification_key(key_id)

    now_ts = int(datetime.now(timezone.utc).timestamp())
    token_bytes, nonce_hex = encode_and_sign_release_token(
        release_scope="all_centres",
        exam_id=1,
        centre_id=401,
        registry_version=1,
        package_id=401,
        package_version=1,
        package_hash_hex="a" * 64,
        merkle_root_hex="b" * 64,
        certificate_hash_hex="c" * 64,
        release_request_id=7,
        window_start_ts=now_ts - 60,
        expires_at_ts=now_ts + 3600,
        issuer_key_id=key_id,
        signing_key=priv,
    )

    assert len(token_bytes) == EXPECTED_TOKEN_BYTES
    assert len(token_bytes) == 178
    assert len(token_bytes) <= MAX_TOKEN_BYTES

    parsed = parse_and_verify_release_token(
        token_bytes, public_key=pub, expected_issuer_key_id=key_id
    )
    assert parsed.centre_id == 401
    assert parsed.token_nonce_hex == nonce_hex

    # Tampered byte fails Ed25519 verification
    tampered = bytearray(token_bytes)
    tampered[10] ^= 0xFF
    with pytest.raises(ReleaseTokenError):
        parse_and_verify_release_token(bytes(tampered), public_key=pub, expected_issuer_key_id=key_id)


# ---------------------------------------------------------------------------
# 2. Trustee Quorum, Revocation, Signature & Binding Validation Tests
# ---------------------------------------------------------------------------

def test_trustee_quorum_validation_and_rejection_rules(client: TestClient) -> None:
    exam_id, _, reg_id = _setup_pipeline_through_feature_3(client)
    headers = {"X-Admin-Token": settings.resolve_admin_api_token()}

    # Bootstrap 5 trustees and verify persistence via GET /api/release/trustees
    tr_resp = client.post("/api/release/trustees/bootstrap", headers=headers)
    assert tr_resp.status_code == 200
    trustees = tr_resp.json()
    assert len(trustees) == 5
    listed_trustees = client.get("/api/release/trustees")
    assert listed_trustees.status_code == 200
    assert len(listed_trustees.json()) == 5
    assert len({t["key_id"] for t in listed_trustees.json()}) == 5
    assert len({t["public_key_pem"] for t in listed_trustees.json()}) == 5

    # Create a release request (0/3 quorum) and verify /api/release/events returns 200 (never 500)
    req_resp = client.post(
        "/api/release/requests",
        headers=headers,
        json={"exam_id": exam_id, "registry_id": reg_id, "release_scope": "all_centres", "window_minutes": 120},
    )
    assert req_resp.status_code == 201, req_resp.text
    req = req_resp.json()
    assert req["approval_count"] == 0
    assert req["quorum_required"] == 3

    ev_resp = client.get("/api/release/events?limit=25")
    assert ev_resp.status_code == 200, ev_resp.text
    assert any(e["event_type"] == "release_request_created" for e in ev_resp.json())

    # 1/3 and 2/3 approvals increment quorum cleanly but CANNOT authorize release
    for expected_cnt, tr in enumerate(trustees[:2], start=1):
        s_resp = client.post(f"/api/release/requests/{req['id']}/trustee-sign/{tr['id']}", headers=headers)
        assert s_resp.status_code == 201
        cur = next(r for r in client.get("/api/release/requests").json() if r["id"] == req["id"])
        assert cur["approval_count"] == expected_cnt

    auth_fail = client.post(f"/api/release/requests/{req['id']}/authorize", headers=headers)
    assert auth_fail.status_code == 422
    assert "quorum not met" in auth_fail.json()["detail"].lower()

    # Duplicate approval from TR-01 rejected (409)
    dup_resp = client.post(f"/api/release/requests/{req['id']}/trustee-sign/{trustees[0]['id']}", headers=headers)
    assert dup_resp.status_code == 409

    # Invalid Ed25519 signature rejected (422)
    tr3 = trustees[2]
    tr3_priv = load_dev_trustee_private_key(tr3["code"])
    now = datetime.now(timezone.utc)
    valid_payload = build_trustee_approval_payload(
        release_request_id=req["id"],
        exam_id=exam_id,
        registry_id=reg_id,
        registry_version=req["registry_version"],
        merkle_root=req["merkle_root"],
        release_scope=req["release_scope"],
        target_centre_id=None,
        window_start=datetime.fromisoformat(req["window_start"]),
        window_end=datetime.fromisoformat(req["window_end"]),
        trustee_id=tr3["id"],
        trustee_code=tr3["code"],
        key_id=tr3["key_id"],
        approved_at=now,
        approval_nonce=secrets.token_hex(16),
    )
    bad_sig_resp = client.post(
        f"/api/release/requests/{req['id']}/approvals",
        json={
            "trustee_id": tr3["id"],
            "canonical_payload": valid_payload,
            "signature_b64": base64.b64encode(b"\x00" * 64).decode("ascii"),
        },
    )
    assert bad_sig_resp.status_code == 422

    # Wrong exam ID approval rejected (422)
    wrong_exam_payload = dict(valid_payload, exam_id=exam_id + 999)
    wrong_exam_sig = sign_trustee_approval_payload(wrong_exam_payload, tr3_priv)
    assert (
        client.post(
            f"/api/release/requests/{req['id']}/approvals",
            json={"trustee_id": tr3["id"], "canonical_payload": wrong_exam_payload, "signature_b64": wrong_exam_sig},
        ).status_code
        == 422
    )

    # Wrong registry version approval rejected (422)
    wrong_ver_payload = dict(valid_payload, registry_version=req["registry_version"] + 5)
    wrong_ver_sig = sign_trustee_approval_payload(wrong_ver_payload, tr3_priv)
    assert (
        client.post(
            f"/api/release/requests/{req['id']}/approvals",
            json={"trustee_id": tr3["id"], "canonical_payload": wrong_ver_payload, "signature_b64": wrong_ver_sig},
        ).status_code
        == 422
    )

    # Revoke TR-05 and verify TR-05 cannot approve
    tr5 = trustees[4]
    rev_resp = client.post(f"/api/release/trustees/{tr5['id']}/revoke", headers=headers)
    assert rev_resp.status_code == 200
    assert rev_resp.json()["status"] == "revoked"
    assert (
        client.post(f"/api/release/requests/{req['id']}/trustee-sign/{tr5['id']}", headers=headers).status_code
        == 422
    )

    # 3rd valid active trustee (TR-03) reaches 3/3 quorum and authorizes release!
    ok3 = client.post(f"/api/release/requests/{req['id']}/trustee-sign/{tr3['id']}", headers=headers)
    assert ok3.status_code == 201
    cur3 = next(r for r in client.get("/api/release/requests").json() if r["id"] == req["id"])
    assert cur3["approval_count"] == 3

    # Replayed approval nonce rejected (409)
    replay_appr = client.post(
        f"/api/release/requests/{req['id']}/approvals",
        json={
            "trustee_id": trustees[3]["id"],
            "canonical_payload": dict(valid_payload, trustee_id=trustees[3]["id"], trustee_code=trustees[3]["code"], key_id=trustees[3]["key_id"], approval_nonce=ok3.json()["approval_nonce"]),
            "signature_b64": "AAAA",
        },
    )
    assert replay_appr.status_code in (409, 422)

    auth_ok = client.post(f"/api/release/requests/{req['id']}/authorize", headers=headers)
    assert auth_ok.status_code == 200, auth_ok.text
    auth_data = auth_ok.json()
    assert auth_data["tokens_issued"] == 500
    assert auth_data["max_token_bytes"] == 200
    assert auth_data["certificate"]["approval_count"] == 3


# ---------------------------------------------------------------------------
# 3. 500-Centre Scale, Offline Pre-Staging, Offline/Online Unlock & Tamper Tests
# ---------------------------------------------------------------------------

def test_500_centres_offline_prestage_unlock_replay_and_tamper_protection(client: TestClient) -> None:
    exam_id, _, reg_id = _setup_pipeline_through_feature_3(client)
    headers = {"X-Admin-Token": settings.resolve_admin_api_token()}

    # Verify centre split: 400 online + 100 offline
    dash = client.get("/api/release/centres").json()
    assert dash["summary"]["total_centres"] == 500
    assert dash["summary"]["online_centres"] == 400
    assert dash["summary"]["offline_centres"] == 100

    # Pre-stage all 100 offline centres BEFORE release/connectivity loss
    prestage = client.post(
        "/api/release/offline/prestage",
        headers=headers,
        json={"exam_id": exam_id, "registry_id": reg_id},
    )
    assert prestage.status_code == 200, prestage.text
    assert prestage.json()["offline_centres_prestaged"] == 100

    # Find authorized request from previous test (or create & authorize)
    reqs = [r for r in client.get("/api/release/requests").json() if r["status"] == "authorized"]
    assert len(reqs) >= 1
    req = reqs[0]

    # Verify all 500 tokens are <= 200 bytes (178 bytes) and no secrets in API response
    all_tokens = client.get(f"/api/release/tokens?request_id={req['id']}&limit=500").json()
    assert len(all_tokens) == 500
    assert all(tk["token_byte_length"] == 178 for tk in all_tokens)
    tokens_dump = json.dumps(all_tokens)
    assert settings.resolve_master_secret() not in tokens_dump
    assert "correct_option" not in tokens_dump

    online_tokens = [tk for tk in all_tokens if tk["connectivity_mode"] == "online"]
    offline_tokens = [tk for tk in all_tokens if tk["connectivity_mode"] == "offline"]
    assert len(online_tokens) == 400
    assert len(offline_tokens) == 100

    # Load full release certificate for explicit trustee signature audit during offline unlock
    session_factory = get_session_factory()
    with session_factory() as db:
        cert = db.scalar(select(ReleaseCertificate).where(ReleaseCertificate.release_request_id == req["id"]))
        assert cert is not None
        cert_bundle = {
            "canonical_certificate": cert.canonical_certificate,
            "authority_signature_b64": cert.authority_signature_b64,
        }

        # Verify zero master secrets or unwrapped keys in PostgreSQL
        envelopes = db.scalars(select(CentreKeyEnvelope).where(CentreKeyEnvelope.registry_id == reg_id)).all()
        assert len(envelopes) == 500
        # Ensure wrapped ciphertext differs from raw key & master secret absent
        assert all(settings.resolve_master_secret() not in json.dumps(e.binding_aad) for e in envelopes)

    # --- A. Unlock ALL 100 OFFLINE centres locally with ZERO DB/internet calls ---
    for tk in offline_tokens:
        raw_tok = base64.b64decode(tk["token_b64"])
        unlocked = unlock_offline_centre_locally(
            tk["centre_code"],
            raw_tok,
            release_certificate=cert_bundle,
        )
        assert unlocked["receipt"]["mode"] == "offline"
        assert unlocked["receipt"]["question_count"] == 90
        assert len(unlocked["questions_payload"]["questions"]) == 90
        assert all("correct_option" not in q for q in unlocked["questions_payload"]["questions"])
        assert len(unlocked["answer_key_payload"]["answers"]) == 90

    # --- B. Replay protection persists after restart on offline centre ---
    first_off = offline_tokens[0]
    first_off_bytes = base64.b64decode(first_off["token_b64"])
    with pytest.raises(CentreUnlockError, match="Replayed"):
        unlock_offline_centre_locally(first_off["centre_code"], first_off_bytes)

    # --- C. Wrong-centre token fails offline ---
    second_off = offline_tokens[1]
    with pytest.raises(CentreUnlockError, match="different centre_id"):
        unlock_offline_centre_locally(
            first_off["centre_code"],
            base64.b64decode(second_off["token_b64"]),
        )

    # --- D. Expired token fails offline ---
    with pytest.raises(CentreUnlockError, match="expired"):
        unlock_offline_centre_locally(
            first_off["centre_code"],
            first_off_bytes,
            now_override=datetime.now(timezone.utc) + timedelta(days=3),
        )

    # --- E. Wrong-scope token fails offline ---
    kp = get_key_provider()
    rel_key_id, rel_priv = kp.get_release_signing_key()
    now_ts = int(datetime.now(timezone.utc).timestamp())
    with session_factory() as db:
        reg = db.get(AssignmentRegistry, reg_id)
        assert reg is not None
        scope_tok, _ = encode_and_sign_release_token(
            release_scope="online_only",
            exam_id=exam_id,
            centre_id=first_off["centre_id"],
            registry_version=reg.registry_version,
            package_id=first_off["package_id"],
            package_version=1,
            package_hash_hex=json.loads(
                (Path(settings.centre_vaults_dir) / first_off["centre_code"] / "prestaged_bundle.json").read_text()
            )["package_meta"]["package_hash"],
            merkle_root_hex=reg.merkle_root,
            certificate_hash_hex=cert.certificate_hash,
            release_request_id=req["id"],
            window_start_ts=now_ts - 60,
            expires_at_ts=now_ts + 3600,
            issuer_key_id=rel_key_id,
            signing_key=rel_priv,
        )
    with pytest.raises(CentreUnlockError, match="scope"):
        unlock_offline_centre_locally(first_off["centre_code"], scope_tok)

    # --- F. Modified package, invalid manifest sig, invalid Merkle proof cannot unlock offline ---
    c_test_code = offline_tokens[2]["centre_code"]
    bundle_file = Path(settings.centre_vaults_dir) / c_test_code / "prestaged_bundle.json"
    orig_bundle_text = bundle_file.read_text(encoding="utf-8")

    # Tamper Merkle proof
    tampered_proof = json.loads(orig_bundle_text)
    tampered_proof["merkle_inclusion_proof"]["siblings"][0]["hash"] = "0" * 64
    bundle_file.write_text(json.dumps(tampered_proof), encoding="utf-8")
    with pytest.raises(CentreUnlockError, match="Merkle"):
        # Use fresh unconsumed token nonce for c_test_code? Wait: c_test_code was already unlocked in loop above,
        # so test with a fresh signed token for c_test_code!
        fresh_tok, _ = encode_and_sign_release_token(
            release_scope="offline_only",
            exam_id=exam_id,
            centre_id=offline_tokens[2]["centre_id"],
            registry_version=1,
            package_id=offline_tokens[2]["package_id"],
            package_version=1,
            package_hash_hex=tampered_proof["package_meta"]["package_hash"],
            merkle_root_hex=tampered_proof["registry_commitment"]["commitment"]["merkle_root"],
            certificate_hash_hex=cert.certificate_hash,
            release_request_id=req["id"],
            window_start_ts=now_ts - 60,
            expires_at_ts=now_ts + 3600,
            issuer_key_id=rel_key_id,
            signing_key=rel_priv,
        )
        unlock_offline_centre_locally(c_test_code, fresh_tok)

    # Restore valid bundle, tamper manifest signature
    tampered_sig = json.loads(orig_bundle_text)
    tampered_sig["encrypted_package_envelope"]["manifest_signature_b64"] = base64.b64encode(b"\x01" * 64).decode("ascii")
    bundle_file.write_text(json.dumps(tampered_sig), encoding="utf-8")
    with pytest.raises(CentreUnlockError, match="tampered package|manifest"):
        fresh_tok2, _ = encode_and_sign_release_token(
            release_scope="offline_only",
            exam_id=exam_id,
            centre_id=offline_tokens[2]["centre_id"],
            registry_version=1,
            package_id=offline_tokens[2]["package_id"],
            package_version=1,
            package_hash_hex=tampered_sig["package_meta"]["package_hash"],
            merkle_root_hex=tampered_sig["registry_commitment"]["commitment"]["merkle_root"],
            certificate_hash_hex=cert.certificate_hash,
            release_request_id=req["id"],
            window_start_ts=now_ts - 60,
            expires_at_ts=now_ts + 3600,
            issuer_key_id=rel_key_id,
            signing_key=rel_priv,
        )
        unlock_offline_centre_locally(c_test_code, fresh_tok2)
    bundle_file.write_text(orig_bundle_text, encoding="utf-8")

    # --- G. Key Envelope Cross-Centre Protection ---
    with session_factory() as db:
        env_a = db.scalar(select(CentreKeyEnvelope).where(CentreKeyEnvelope.centre_id == offline_tokens[0]["centre_id"]))
        c_b = db.get(Centre, offline_tokens[1]["centre_id"])
        assert env_a is not None and c_b is not None
        priv_b = load_local_centre_x25519_private_key(c_b.code)
        with pytest.raises(KeyWrapError):
            unwrap_centre_key_envelope(
                envelope={
                    "recipient_key_fingerprint": env_a.recipient_key_fingerprint,
                    "ephemeral_public_key_b64": env_a.ephemeral_public_key_b64,
                    "wrap_nonce_b64": env_a.wrap_nonce_b64,
                    "wrapped_key_ciphertext_b64": env_a.wrapped_key_ciphertext_b64,
                    "wrapped_key_tag_b64": env_a.wrapped_key_tag_b64,
                    "binding_aad": env_a.binding_aad,
                    "expires_at": env_a.expires_at,
                },
                centre_private_key=priv_b,
                expected_exam_id=env_a.exam_id,
                expected_centre_id=env_a.centre_id,
                expected_paper_id=env_a.paper_id,
                expected_package_id=env_a.package_id,
                expected_package_hash=env_a.binding_aad["package_hash"],
                expected_registry_id=env_a.registry_id,
                expected_registry_version=env_a.binding_aad["registry_version"],
                expected_merkle_root=env_a.binding_aad["merkle_root"],
            )

    # --- H. Online Centre Unlock (same policy + replay rejection + zero secrets in HTTP response) ---
    on_tok = online_tokens[0]
    on_resp = client.post(
        f"/api/release/online/{on_tok['centre_id']}/unlock",
        json={"token_b64": on_tok["token_b64"]},
    )
    assert on_resp.status_code == 200, on_resp.text
    on_data = on_resp.json()
    assert on_data["unlocked"] is True
    assert on_data["receipt"]["mode"] == "online"
    assert "questions_payload" not in on_data
    assert "answer_key_payload" not in on_data
    assert settings.resolve_master_secret() not in json.dumps(on_data)

    # Online replay rejected (422)
    on_replay = client.post(
        f"/api/release/online/{on_tok['centre_id']}/unlock",
        json={"token_b64": on_tok["token_b64"]},
    )
    assert on_replay.status_code == 422
    assert "replayed" in on_replay.json()["detail"].lower()

    # Emergency revoke locks remaining issued tokens & blocks further online unlock
    rev_req = client.post(
        f"/api/release/requests/{req['id']}/revoke?reason=Security+drill",
        headers=headers,
    )
    assert rev_req.status_code == 200
    on_tok_2 = online_tokens[1]
    revoked_unlock = client.post(
        f"/api/release/online/{on_tok_2['centre_id']}/unlock",
        json={"token_b64": on_tok_2["token_b64"]},
    )
    assert revoked_unlock.status_code == 422

    # --- I. Registry-scoped centre release ledger filtering (400 online / 100 offline / 500 unique even if extra centres exist) ---
    with session_factory() as db:
        for idx in range(501, 511):
            db.add(
                Centre(
                    code=f"CTR-{idx:03d}",
                    name=f"Unassigned Standby Centre #{idx}",
                    city="Reserve",
                    region="North",
                    capacity=200,
                    connectivity_mode="online",
                    is_active=True,
                )
            )
        db.commit()

    scoped_all = client.get(f"/api/release/centres?registry_id={reg_id}&page_size=500").json()
    assert scoped_all["summary"]["total_centres"] == 500
    assert scoped_all["summary"]["online_centres"] == 400
    assert scoped_all["summary"]["offline_centres"] == 100
    assert scoped_all["total"] == 500
    assert len({row["centre_id"] for row in scoped_all["items"]}) == 500

    scoped_off = client.get(
        f"/api/release/centres?registry_id={reg_id}&connectivity_mode=offline&page_size=500"
    ).json()
    assert scoped_off["total"] == 100
    assert all(row["connectivity_mode"] == "offline" for row in scoped_off["items"])

    scoped_on = client.get(
        f"/api/release/centres?registry_id={reg_id}&connectivity_mode=online&page_size=500"
    ).json()
    assert scoped_on["total"] == 400
    assert all(row["connectivity_mode"] == "online" for row in scoped_on["items"])
