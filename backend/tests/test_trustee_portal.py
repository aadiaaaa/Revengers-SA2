from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import json
import secrets

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import settings
from app.database import get_session_factory
from app.models import (
    AssignmentRegistry,
    Centre,
    EncryptedPackage,
    ReleaseRequest,
    Trustee,
)
from app.services.trustee_service import (
    build_trustee_approval_payload,
    load_dev_trustee_private_key,
    load_or_create_dev_trustee_token,
    sign_trustee_approval_payload,
)


def _setup_through_registry_and_trustees(client: TestClient) -> tuple[int, int, int, list[dict]]:
    admin_headers = {"Authorization": f"Bearer {settings.resolve_admin_api_token()}"}

    regs = client.get("/api/registry").json()
    if regs:
        reg = regs[0]
        exam_id, job_id, registry_id = reg["exam_id"], reg["job_id"], reg["id"]
    else:
        jobs = client.get("/api/factory/jobs", headers=admin_headers).json()
        completed = [j for j in jobs if j["status"] == "completed" and j["generated_papers"] == 500]
        if completed:
            exam_id = completed[0]["exam_id"]
            job_id = completed[0]["id"]
        else:
            seed_resp = client.post("/api/factory/seed-benchmark?reset=true", headers=admin_headers)
            assert seed_resp.status_code == 200, seed_resp.text
            exams = client.get("/api/exams", headers=admin_headers).json()
            exam_id = exams[0]["id"]
            gen_resp = client.post(
                "/api/factory/generate",
                headers=admin_headers,
                json={"exam_id": exam_id, "seed": 202601, "paper_count": 500, "run_async": False},
            )
            assert gen_resp.status_code == 201, gen_resp.text
            job_id = gen_resp.json()["id"]

        pkg_resp = client.post(
            "/api/crypto/packages/generate-bulk",
            headers=admin_headers,
            json={"job_id": job_id, "force_new_version": False},
        )
        assert pkg_resp.status_code == 200, pkg_resp.text

        reg_resp = client.post(
            "/api/registry",
            json={"exam_id": exam_id, "job_id": job_id, "initiated_by": "test-suite"},
            headers=admin_headers,
        )
        assert reg_resp.status_code == 201, reg_resp.text
        registry_id = reg_resp.json()["id"]

    boot = client.post("/api/release/trustees/bootstrap", headers=admin_headers)
    assert boot.status_code == 200, boot.text
    trustees = boot.json()
    assert len(trustees) == 5
    return exam_id, job_id, registry_id, trustees


def _trustee_headers(code: str) -> dict[str, str]:
    tok = load_or_create_dev_trustee_token(code)
    return {"X-Trustee-Token": tok}


def test_trustee_portal_role_isolation_and_security_boundaries(client: TestClient):
    exam_id, job_id, registry_id, trustees = _setup_through_registry_and_trustees(client)
    admin_token = settings.resolve_admin_api_token()
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    tr1 = next(t for t in trustees if t["code"] == "TR-01")
    tr2 = next(t for t in trustees if t["code"] == "TR-02")
    tr3 = next(t for t in trustees if t["code"] == "TR-03")
    tr4 = next(t for t in trustees if t["code"] == "TR-04")
    tr5 = next(t for t in trustees if t["code"] == "TR-05")

    tr1_token = load_or_create_dev_trustee_token("TR-01")
    tr1_headers = _trustee_headers("TR-01")
    tr2_headers = _trustee_headers("TR-02")
    tr3_headers = _trustee_headers("TR-03")
    tr4_headers = _trustee_headers("TR-04")
    tr5_headers = _trustee_headers("TR-05")

    # 1. Create a valid Release Request as SUPER_ADMIN
    req_resp = client.post(
        "/api/release/requests",
        json={
            "exam_id": exam_id,
            "registry_id": registry_id,
            "release_scope": "all_centres",
            "window_minutes": 180,
            "initiated_by": "exam-controller-test",
        },
        headers=admin_headers,
    )
    assert req_resp.status_code == 201, req_resp.text
    release_req = req_resp.json()
    req_id = release_req["id"]

    # 2. Trustee auth login succeeds with EXAM_TRUSTEE role & rejects invalid / SUPER_ADMIN creds
    bad_login = client.post(
        "/api/trustee/auth/login",
        json={"trustee_code": "TR-01", "token": "wrong-token"},
    )
    assert bad_login.status_code == 401

    admin_as_trustee_login = client.post(
        "/api/trustee/auth/login",
        json={"trustee_code": "TR-01", "token": admin_token},
    )
    assert admin_as_trustee_login.status_code in (401, 403)

    ok_login = client.post(
        "/api/trustee/auth/login",
        json={"trustee_code": "TR-01", "token": tr1_token},
    )
    assert ok_login.status_code == 200, ok_login.text
    assert ok_login.json()["role"] == "EXAM_TRUSTEE"
    assert ok_login.json()["profile"]["code"] == "TR-01"

    # 3. SUPER_ADMIN cannot access / approve / reject as EXAM_TRUSTEE
    assert client.get("/api/trustee/overview", headers=admin_headers).status_code == 403
    assert (
        client.post(
            f"/api/trustee/requests/{req_id}/approve",
            json={"trustee_id": tr1["id"], "confirm_verification": True},
            headers=admin_headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/trustee/requests/{req_id}/reject",
            json={"trustee_id": tr1["id"], "reason": "Unauthorized super admin override"},
            headers=admin_headers,
        ).status_code
        == 403
    )

    # 4. EXAM_TRUSTEE is denied all SUPER_ADMIN / question / paper / exam / centre mutation / unlock endpoints
    denied_calls = [
        ("GET", "/api/questions"),
        ("POST", "/api/questions"),
        ("GET", "/api/papers"),
        ("GET", "/api/papers/1"),
        ("POST", "/api/exams"),
        ("POST", "/api/topics"),
        ("POST", "/api/setters"),
        ("POST", "/api/factory/generate"),
        ("POST", "/api/crypto/packages/generate-bulk"),
        ("POST", "/api/registry"),
        ("POST", "/api/release/requests"),
        ("POST", "/api/release/trustees/bootstrap"),
        ("POST", f"/api/release/requests/{req_id}/authorize"),
        ("POST", "/api/release/centres/1/unlock"),
    ]
    for method, url in denied_calls:
        for hdr in (tr1_headers, {"Authorization": f"Bearer {tr1_token}"}):
            r = client.request(method, url, json={}, headers=hdr)
            assert r.status_code == 403, f"Expected 403 for {method} {url}, got {r.status_code}: {r.text}"

    # 5. Trustee cannot approve or reject on behalf of another trustee
    cross_app = client.post(
        f"/api/trustee/requests/{req_id}/approve",
        json={"trustee_id": tr2["id"], "confirm_verification": True},
        headers=tr1_headers,
    )
    assert cross_app.status_code == 403

    cross_rej = client.post(
        f"/api/trustee/requests/{req_id}/reject",
        json={"trustee_id": tr2["id"], "reason": "Attempting cross-trustee rejection"},
        headers=tr1_headers,
    )
    assert cross_rej.status_code == 403

    # 6. Merkle integrity failure blocks approval until fixed
    with get_session_factory()() as db:
        reg_row = db.get(AssignmentRegistry, registry_id)
        assert reg_row is not None
        original_root = reg_row.merkle_root
        reg_row.merkle_root = "f" * 64
        db.commit()

    try:
        bad_integrity = client.post(
            f"/api/trustee/requests/{req_id}/verify-integrity",
            headers=tr1_headers,
        )
        assert bad_integrity.status_code == 200
        assert bad_integrity.json()["overall_status"] == "failed"

        blocked_app = client.post(
            f"/api/trustee/requests/{req_id}/approve",
            json={"trustee_id": tr1["id"], "confirm_verification": True},
            headers=tr1_headers,
        )
        assert blocked_app.status_code == 422
    finally:
        with get_session_factory()() as db:
            reg_row = db.get(AssignmentRegistry, registry_id)
            assert reg_row is not None
            reg_row.merkle_root = original_root
            db.commit()

    # 7. Valid integrity verification + Merkle inclusion proof inspection succeed
    ok_integrity = client.post(
        f"/api/trustee/requests/{req_id}/verify-integrity",
        headers=tr1_headers,
    )
    assert ok_integrity.status_code == 200, ok_integrity.text
    rep = ok_integrity.json()
    assert rep["overall_status"] == "verified"
    assert all(val == "verified" for val in rep["checks"].values())

    with get_session_factory()() as db:
        c1 = db.scalar(select(Centre).order_by(Centre.id.asc()).limit(1))
        assert c1 is not None
        c1_id = c1.id

    proof_resp = client.get(f"/api/trustee/requests/{req_id}/proofs/{c1_id}", headers=tr1_headers)
    assert proof_resp.status_code == 200, proof_resp.text
    proof_body = proof_resp.json()
    ver_resp = client.post(
        "/api/trustee/proofs/verify",
        json={
            "registry_id": registry_id,
            "assignment_record": proof_body["assignment_record"],
            "leaf_hash": proof_body["leaf_hash"],
            "siblings": proof_body["siblings"],
        },
        headers=tr1_headers,
    )
    assert ver_resp.status_code == 200
    assert ver_resp.json()["is_valid"] is True

    # 8. Invalid signature rejected
    with get_session_factory()() as db:
        req_db = db.get(ReleaseRequest, req_id)
        reg_db = db.get(AssignmentRegistry, registry_id)
        tr_db = db.get(Trustee, tr1["id"])
        assert req_db and reg_db and tr_db
        bad_payload = build_trustee_approval_payload(
            release_request_id=req_db.id,
            exam_id=req_db.exam_id,
            registry_id=reg_db.id,
            registry_version=reg_db.registry_version,
            merkle_root=reg_db.merkle_root,
            release_scope=req_db.release_scope,
            target_centre_id=req_db.target_centre_id,
            window_start=req_db.window_start,
            window_end=req_db.window_end,
            trustee_id=tr_db.id,
            trustee_code=tr_db.code,
            key_id=tr_db.key_id,
            approved_at=datetime.now(timezone.utc),
            approval_nonce=secrets.token_hex(12),
        )

    bad_sig = client.post(
        f"/api/trustee/requests/{req_id}/approve",
        json={
            "trustee_id": tr1["id"],
            "canonical_payload": bad_payload,
            "signature_b64": base64.b64encode(b"0" * 64).decode("ascii"),
            "confirm_verification": True,
        },
        headers=tr1_headers,
    )
    assert bad_sig.status_code == 422

    # 9. Expired release request rejected
    exp_resp = client.post(
        "/api/release/requests",
        json={
            "exam_id": exam_id,
            "registry_id": registry_id,
            "release_scope": "single_centre",
            "target_centre_id": c1_id,
            "window_minutes": 10,
            "initiated_by": "test-expiry",
        },
        headers=admin_headers,
    )
    assert exp_resp.status_code == 201, exp_resp.text
    exp_id = exp_resp.json()["id"]
    with get_session_factory()() as db:
        exp_row = db.get(ReleaseRequest, exp_id)
        assert exp_row is not None
        exp_row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        exp_row.window_end = exp_row.expires_at
        db.commit()

    assert (
        client.post(
            f"/api/trustee/requests/{exp_id}/approve",
            json={"trustee_id": tr1["id"], "confirm_verification": True},
            headers=tr1_headers,
        ).status_code
        == 422
    )

    # 10. Rejection workflow on separate single-centre request works and persists
    rej_req_resp = client.post(
        "/api/release/requests",
        json={
            "exam_id": exam_id,
            "registry_id": registry_id,
            "release_scope": "single_centre",
            "target_centre_id": c1_id,
            "window_minutes": 60,
            "initiated_by": "test-rejection",
        },
        headers=admin_headers,
    )
    assert rej_req_resp.status_code == 201, rej_req_resp.text
    rej_req_id = rej_req_resp.json()["id"]
    rej_out = client.post(
        f"/api/trustee/requests/{rej_req_id}/reject",
        json={"trustee_id": tr4["id"], "reason": "Scheduled maintenance conflicts with exam window"},
        headers=tr4_headers,
    )
    assert rej_out.status_code == 200, rej_out.text
    assert rej_out.json()["rejection_count"] == 1
    assert rej_out.json()["approval_count"] == 0
    assert rej_out.json()["my_decision"] == "rejected"

    # 11. 2 approvals fail quorum; 3 distinct valid approvals satisfy quorum; duplicate rejected; replay rejected
    app1 = client.post(
        f"/api/trustee/requests/{req_id}/approve",
        json={"trustee_id": tr1["id"], "confirm_verification": True},
        headers=tr1_headers,
    )
    assert app1.status_code == 200, app1.text
    assert app1.json()["approval_count"] == 1
    assert app1.json()["display_status"] == "awaiting_quorum"

    # Duplicate approval by TR-01 rejected
    dup1 = client.post(
        f"/api/trustee/requests/{req_id}/approve",
        json={"trustee_id": tr1["id"], "confirm_verification": True},
        headers=tr1_headers,
    )
    assert dup1.status_code == 409

    # Replay check using exact canonical payload + valid signature from TR-02
    with get_session_factory()() as db:
        req_db = db.get(ReleaseRequest, req_id)
        reg_db = db.get(AssignmentRegistry, registry_id)
        tr2_db = db.get(Trustee, tr2["id"])
        assert req_db and reg_db and tr2_db
        p2 = build_trustee_approval_payload(
            release_request_id=req_db.id,
            exam_id=req_db.exam_id,
            registry_id=reg_db.id,
            registry_version=reg_db.registry_version,
            merkle_root=reg_db.merkle_root,
            release_scope=req_db.release_scope,
            target_centre_id=req_db.target_centre_id,
            window_start=req_db.window_start,
            window_end=req_db.window_end,
            trustee_id=tr2_db.id,
            trustee_code=tr2_db.code,
            key_id=tr2_db.key_id,
            approved_at=datetime.now(timezone.utc),
            approval_nonce=secrets.token_hex(12),
        )
        s2 = sign_trustee_approval_payload(p2, load_dev_trustee_private_key("TR-02"))

    app2 = client.post(
        f"/api/trustee/requests/{req_id}/approve",
        json={
            "trustee_id": tr2["id"],
            "canonical_payload": p2,
            "signature_b64": s2,
            "confirm_verification": True,
        },
        headers=tr2_headers,
    )
    assert app2.status_code == 200, app2.text
    assert app2.json()["approval_count"] == 2

    # Replay of exact same payload & signature rejected
    replay2 = client.post(
        f"/api/trustee/requests/{req_id}/approve",
        json={
            "trustee_id": tr2["id"],
            "canonical_payload": p2,
            "signature_b64": s2,
            "confirm_verification": True,
        },
        headers=tr2_headers,
    )
    assert replay2.status_code == 409

    # Only 2 approvals -> SUPER_ADMIN authorize still fails (422)
    too_early_auth = client.post(f"/api/release/requests/{req_id}/authorize", headers=admin_headers)
    assert too_early_auth.status_code == 422

    # 3rd approval satisfies 3-of-5 quorum
    app3 = client.post(
        f"/api/trustee/requests/{req_id}/approve",
        json={"trustee_id": tr3["id"], "confirm_verification": True},
        headers=tr3_headers,
    )
    assert app3.status_code == 200, app3.text
    assert app3.json()["approval_count"] == 3
    assert app3.json()["display_status"] == "quorum_reached"

    # Refreshing request preserves persisted approvals
    refreshed = client.get(f"/api/trustee/requests/{req_id}", headers=tr1_headers)
    assert refreshed.status_code == 200
    assert refreshed.json()["approval_count"] == 3
    assert len(refreshed.json()["approvals"]) == 3

    # Release authorization now succeeds as SUPER_ADMIN
    auth_ok = client.post(f"/api/release/requests/{req_id}/authorize", headers=admin_headers)
    assert auth_ok.status_code == 200, auth_ok.text

    # 12. Revoked trustee credential is rejected (restore TR-05 afterwards for downstream test modules)
    try:
        rev_self = client.post("/api/trustee/profile/revoke-self", headers=tr5_headers)
        assert rev_self.status_code == 200
        assert rev_self.json()["status"] == "revoked"
        assert client.get("/api/trustee/overview", headers=tr5_headers).status_code == 403
    finally:
        from app.services.trustee_credentials import update_trustee_credential_status

        with get_session_factory()() as db:
            tr5_row = db.get(Trustee, tr5["id"])
            if tr5_row is not None:
                tr5_row.status = "active"
                tr5_row.revoked_at = None
                db.commit()
        update_trustee_credential_status("TR-05", "Active")

    # 13. Centre readiness, Monitoring, Audit Trail, Alerts & Profile contain no secret leaks
    centres = client.get("/api/trustee/centres?page=1&page_size=25", headers=tr1_headers)
    assert centres.status_code == 200
    c_body = centres.json()
    assert c_body["summary"]["total"] == 500

    mon = client.get(f"/api/trustee/monitoring?request_id={req_id}", headers=tr1_headers)
    assert mon.status_code == 200
    assert mon.json()["summary"]["approvals"] == 3

    audit = client.get("/api/trustee/audit", headers=tr1_headers)
    assert audit.status_code == 200
    event_types = {row["event_type"] for row in audit.json()}
    assert "trustee_approval_verified" in event_types
    assert "trustee_rejection_recorded" in event_types
    assert "unauthorized_cross_trustee_approval_attempt" in event_types

    alerts = client.get("/api/trustee/alerts", headers=tr1_headers)
    assert alerts.status_code == 200
    assert len(alerts.json()) >= 1

    prof = client.get("/api/trustee/profile", headers=tr1_headers)
    assert prof.status_code == 200

    # Ensure zero leaked secrets / question stems / answer keys across all Trustee Portal payloads
    combined_json = json.dumps(
        [ok_login.json(), refreshed.json(), c_body, mon.json(), audit.json(), alerts.json(), prof.json()]
    ).lower()
    for forbidden in ("master_secret", "private_key_pem", "correct_option", "option_a", "answer_key"):
        assert forbidden not in combined_json
