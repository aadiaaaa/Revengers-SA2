from __future__ import annotations

import json

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.database import get_session_factory
from app.models import (
    AssignmentRegistry,
    AssignmentRegistryCommitment,
    AssignmentRegistryLeaf,
    CentreKeyEnvelope,
    CentreReleaseEvent,
    EncryptedPackage,
    Exam,
    ExaminationAssignment,
    ExamSession,
    GenerationJob,
    GenerationOutbox,
    PackageAuditLog,
    Paper,
    PaperQuestion,
    ReleaseCertificate,
    ReleaseRequest,
    ReleaseToken,
    TokenReplayRecord,
    Topic,
    TrusteeApproval,
    TrusteeRejection,
)
from app.services.merkle_proof import verify_inclusion_proof
from app.services.rbac_service import seed_dev_rbac_accounts


def _login(client: TestClient, username: str, password: str) -> dict:
    res = client.post("/api/auth/login", json={"identifier": username, "password": password})
    assert res.status_code == 200, f"Login failed for {username}: {res.text}"
    return res.json()


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_failed_generation_never_creates_merkle_or_release(client: TestClient, admin_client) -> None:
    """Incomplete or failed generation jobs must never enter the Merkle Registry or Release Control."""
    seed_r = admin_client.post("/api/factory/seed-benchmark?reset=false")
    assert seed_r.status_code == 200

    with get_session_factory()() as db:
        topic = db.scalar(select(Topic).limit(1))
        assert topic is not None
        seed_dev_rbac_accounts(db)
        reg_before = int(db.scalar(select(func.count(AssignmentRegistry.id))) or 0)
        req_before = int(db.scalar(select(func.count(ReleaseRequest.id))) or 0)

    # Create an impossible exam constraint (questions_per_topic exceeds topic pool)
    ex_resp = admin_client.post(
        "/api/exams",
        json={
            "code": "GP-FAIL-TEST-01",
            "title": "Impossible Constraint Exam",
            "total_questions": 9990,
            "questions_per_topic": 999,
            "max_per_setter": 1,
            "marks_per_question": 1,
            "total_marks": 9990,
            "target_centres": 2,
            "target_easy": 3000,
            "target_medium": 4990,
            "target_hard": 2000,
            "difficulty_tolerance": 0,
        },
    )
    assert ex_resp.status_code == 201, ex_resp.text
    fail_exam_id = ex_resp.json()["id"]

    fail_gen = admin_client.post(
        "/api/factory/generate",
        json={"exam_id": fail_exam_id, "seed": 9911, "paper_count": 2, "run_async": False},
    )
    assert fail_gen.status_code == 422

    with get_session_factory()() as db:
        reg_after = int(db.scalar(select(func.count(AssignmentRegistry.id))) or 0)
        req_after = int(db.scalar(select(func.count(ReleaseRequest.id))) or 0)
        outbox_for_exam = db.scalar(select(GenerationOutbox).where(GenerationOutbox.exam_id == fail_exam_id))
        assert reg_after == reg_before
        assert req_after == req_before
        assert outbox_for_exam is None

        # Cleanup temporary failing exam
        failed_exam = db.get(Exam, fail_exam_id)
        if failed_exam is not None:
            db.delete(failed_exam)
            db.commit()


def test_end_to_end_paper_creation_propagation_across_all_modules(
    client: TestClient, admin_client
) -> None:
    """
    End-to-end verification of steps 1–11:
      1. Generate a fresh 10-paper batch via /api/factory/generate (default auto_integrate=True)
      2. Confirm central PostgreSQL persistence + outbox completion
      3. Confirm Super Admin feed shows papers, lifecycle, creator, bank version, Merkle & Release IDs
      4. Confirm Centre 1 Admin sees only Centre 1's assigned paper
      5. Confirm Centre 2 Admin cannot access Centre 1's data (403) and sees only Centre 2's paper
      6. Confirm Merkle Registry, leaf hashes, inclusion proof & tamper detection
      7. Confirm Release Control & Trustee portals show the pending release request automatically
      8. Confirm release remains blocked (422) and Student exam remains locked (403) before 3 approvals
      9. Approve via 3 distinct trustees (trustee1..3), then authorize
     10. Verify idempotent retry (/propagate) creates zero duplicate registries/requests
     11. Unlock Centre 1 via <=200B release token -> paper becomes RELEASED & Student completes exam
    """
    seed_r = admin_client.post("/api/factory/seed-benchmark?reset=false")
    assert seed_r.status_code == 200

    with get_session_factory()() as db:
        seed_dev_rbac_accounts(db)

    admin_tok = _login(client, "superadmin", "GhostAdmin!2026")["access_token"]
    c1_login = _login(client, "centre1", "GhostCentre!2026")
    c2_login = _login(client, "centre2", "GhostCentre!2026")
    c1_tok = c1_login["access_token"]
    c2_tok = c2_login["access_token"]
    c1_id = c1_login["user"]["centre_id"]
    c2_id = c2_login["user"]["centre_id"]
    assert c1_id != c2_id

    inv1_tok = _login(client, "invig1", "GhostInvig!2026")["access_token"]
    setter1_tok = _login(client, "setter1", "GhostSetter!2026")["access_token"]
    stu1_tok = _login(client, "student1", "GhostStudent!2026")["access_token"]
    tr1_tok = _login(client, "trustee1", "GhostTrustee!2026")["access_token"]
    tr2_tok = _login(client, "trustee2", "GhostTrustee!2026")["access_token"]
    tr3_tok = _login(client, "trustee3", "GhostTrustee!2026")["access_token"]
    tr4_tok = _login(client, "trustee4", "GhostTrustee!2026")["access_token"]
    tr5_tok = _login(client, "trustee5", "GhostTrustee!2026")["access_token"]
    assert tr4_tok and tr5_tok

    # Create a dedicated E2E exam so existing fixture state on GP-2026-MAIN is preserved cleanly
    with get_session_factory()() as db:
        old_e2e = db.scalar(select(Exam).where(Exam.code == "GP-E2E-2026"))
        if old_e2e is not None:
            _cleanup_exam(db, old_e2e.id)

    ex_resp = client.post(
        "/api/exams",
        headers=_hdr(admin_tok),
        json={
            "code": "GP-E2E-2026",
            "title": "Ghost Paper E2E Integration Exam",
            "total_questions": 90,
            "questions_per_topic": 9,
            "max_per_setter": 6,
            "marks_per_question": 1,
            "total_marks": 90,
            "target_centres": 500,
            "target_easy": 27,
            "target_medium": 45,
            "target_hard": 18,
            "difficulty_tolerance": 0,
        },
    )
    assert ex_resp.status_code == 201, ex_resp.text
    exam_id = ex_resp.json()["id"]

    # Ensure trustees exist for the 3-of-5 release policy
    boot = client.post("/api/release/trustees/bootstrap", headers=_hdr(admin_tok))
    assert boot.status_code == 200

    try:
        _run_e2e_lifecycle_assertions(
            client,
            exam_id=exam_id,
            admin_tok=admin_tok,
            c1_tok=c1_tok,
            c2_tok=c2_tok,
            c1_id=c1_id,
            c2_id=c2_id,
            inv1_tok=inv1_tok,
            setter1_tok=setter1_tok,
            stu1_tok=stu1_tok,
            tr1_tok=tr1_tok,
            tr2_tok=tr2_tok,
            tr3_tok=tr3_tok,
        )
    finally:
        with get_session_factory()() as db:
            _cleanup_exam(db, exam_id)


def _cleanup_exam(db, exam_id: int) -> None:
    req_ids = list(db.scalars(select(ReleaseRequest.id).where(ReleaseRequest.exam_id == exam_id)).all())
    if req_ids:
        tok_ids = list(
            db.scalars(select(ReleaseToken.id).where(ReleaseToken.release_request_id.in_(req_ids))).all()
        )
        if tok_ids:
            db.execute(delete(TokenReplayRecord).where(TokenReplayRecord.token_id.in_(tok_ids)))
        db.execute(delete(ReleaseToken).where(ReleaseToken.release_request_id.in_(req_ids)))
        db.execute(delete(CentreReleaseEvent).where(CentreReleaseEvent.exam_id == exam_id))
        db.execute(delete(TrusteeApproval).where(TrusteeApproval.release_request_id.in_(req_ids)))
        db.execute(delete(TrusteeRejection).where(TrusteeRejection.release_request_id.in_(req_ids)))
        db.execute(delete(ReleaseCertificate).where(ReleaseCertificate.release_request_id.in_(req_ids)))
        db.execute(delete(ReleaseRequest).where(ReleaseRequest.id.in_(req_ids)))
    db.execute(delete(CentreKeyEnvelope).where(CentreKeyEnvelope.exam_id == exam_id))
    reg_ids = list(
        db.scalars(select(AssignmentRegistry.id).where(AssignmentRegistry.exam_id == exam_id)).all()
    )
    if reg_ids:
        db.execute(delete(AssignmentRegistryLeaf).where(AssignmentRegistryLeaf.registry_id.in_(reg_ids)))
        db.execute(
            delete(AssignmentRegistryCommitment).where(AssignmentRegistryCommitment.registry_id.in_(reg_ids))
        )
        db.execute(delete(AssignmentRegistry).where(AssignmentRegistry.id.in_(reg_ids)))
    pkg_ids = list(
        db.scalars(select(EncryptedPackage.id).where(EncryptedPackage.exam_id == exam_id)).all()
    )
    if pkg_ids:
        db.execute(delete(PackageAuditLog).where(PackageAuditLog.package_id.in_(pkg_ids)))
        db.execute(delete(EncryptedPackage).where(EncryptedPackage.id.in_(pkg_ids)))
    db.execute(delete(ExaminationAssignment).where(ExaminationAssignment.exam_id == exam_id))
    db.execute(delete(ExamSession).where(ExamSession.exam_id == exam_id))
    db.execute(delete(GenerationOutbox).where(GenerationOutbox.exam_id == exam_id))
    paper_ids = list(db.scalars(select(Paper.id).where(Paper.exam_id == exam_id)).all())
    if paper_ids:
        db.execute(delete(PaperQuestion).where(PaperQuestion.paper_id.in_(paper_ids)))
        db.execute(delete(Paper).where(Paper.id.in_(paper_ids)))
    db.execute(delete(GenerationJob).where(GenerationJob.exam_id == exam_id))
    db.execute(delete(Exam).where(Exam.id == exam_id))
    db.commit()


def _run_e2e_lifecycle_assertions(
    client: TestClient,
    *,
    exam_id: int,
    admin_tok: str,
    c1_tok: str,
    c2_tok: str,
    c1_id: int,
    c2_id: int,
    inv1_tok: str,
    setter1_tok: str,
    stu1_tok: str,
    tr1_tok: str,
    tr2_tok: str,
    tr3_tok: str,
) -> None:

    # 1. Generate a full 500-centre paper batch using Super Admin session & auto_integrate=True
    gen_resp = client.post(
        "/api/factory/generate",
        headers=_hdr(admin_tok),
        json={
            "exam_id": exam_id,
            "seed": 202699,
            "paper_count": 500,
            "run_async": False,
            "bank_version": "QB-2026-E2E",
        },
    )
    assert gen_resp.status_code == 201, gen_resp.text
    job_data = gen_resp.json()
    job_id = job_data["id"]
    assert job_data["status"] == "completed"
    assert job_data["generated_papers"] == 500
    assert job_data["propagation_status"] == "completed", f"Propagation failed: {job_data.get('propagation_error')}"
    reg_id = job_data["merkle_registry_id"]
    req_id = job_data["release_request_id"]
    merkle_root = job_data["merkle_root"]
    assert reg_id is not None and req_id is not None and merkle_root

    # 2. Verify central DB persistence (papers, questions, outbox, no duplicate copies)
    with get_session_factory()() as db:
        job_papers = list(db.scalars(select(Paper).where(Paper.job_id == job_id)).all())
        assert len(job_papers) == 500
        assert all(p.bank_version == "QB-2026-E2E" for p in job_papers)
        assert all(p.creator_username == "superadmin" for p in job_papers)
        assert all(p.lifecycle_status == "AWAITING_AUTHORIZATION" for p in job_papers)
        assert all(p.merkle_registry_id == reg_id for p in job_papers)
        assert all(p.release_request_id == req_id for p in job_papers)
        assert all(p.merkle_leaf_hash and p.merkle_root == merkle_root for p in job_papers)

        pq_cnt = int(
            db.scalar(
                select(func.count(PaperQuestion.id)).where(
                    PaperQuestion.paper_id.in_([p.id for p in job_papers])
                )
            )
            or 0
        )
        assert pq_cnt == 45000

        outbox = db.scalar(select(GenerationOutbox).where(GenerationOutbox.job_id == job_id))
        assert outbox is not None and outbox.status == "completed"

        c1_paper = next(p for p in job_papers if p.centre_id == c1_id)
        c2_paper = next(p for p in job_papers if p.centre_id == c2_id)

    # 3. Verify Super Admin paper feed displays newly created papers & lifecycle
    admin_papers = client.get(
        f"/api/papers?job_id={job_id}&lifecycle_status=AWAITING_AUTHORIZATION",
        headers=_hdr(admin_tok),
    )
    assert admin_papers.status_code == 200, admin_papers.text
    ap_json = admin_papers.json()
    assert ap_json["total"] == 500
    assert ap_json["items"][0]["creator_username"] == "superadmin"
    assert ap_json["items"][0]["merkle_root"] == merkle_root

    # 4 & 5. Centre 1 sees Centre 1 paper; Centre 2 sees only Centre 2 & gets 403 for Centre 1
    c1_feed = client.get("/api/centre/papers", headers=_hdr(c1_tok))
    assert c1_feed.status_code == 200, c1_feed.text
    c1_items = c1_feed.json()
    assert any(item["paper_id"] == c1_paper.id and item["merkle_verified"] is True for item in c1_items)
    assert all(item["centre_id"] == c1_id for item in c1_items)
    assert all(item["paper_id"] != c2_paper.id for item in c1_items)

    assert client.get(f"/api/centre/papers?centre_id={c1_id}", headers=_hdr(c2_tok)).status_code == 403
    c2_feed = client.get("/api/centre/papers", headers=_hdr(c2_tok)).json()
    assert any(item["paper_id"] == c2_paper.id for item in c2_feed)
    assert all(item["centre_id"] == c2_id for item in c2_feed)

    # Invigilator & Setter feeds reflect newly generated job without answer keys
    inv_sessions = client.get("/api/invigilator/sessions", headers=_hdr(inv1_tok)).json()
    assert any(
        s["paper_code"] == c1_paper.paper_code and s["paper_lifecycle_status"] == "AWAITING_AUTHORIZATION"
        for s in inv_sessions
    )
    assert "correct_option" not in json.dumps(inv_sessions)

    setter_ov = client.get("/api/setter/overview", headers=_hdr(setter1_tok)).json()
    assert "papers_referenced" in setter_ov["totals"]
    assert "exam_contributions" in setter_ov

    # 6. Merkle registry integrity, Ed25519 commitment signature, inclusion proof & tamper detection
    reg_verify = client.post(f"/api/registry/{reg_id}/verify", headers=_hdr(admin_tok))
    assert reg_verify.status_code == 200, reg_verify.text
    rv = reg_verify.json()
    assert rv["is_valid"] is True
    assert rv["commitment_signature_valid"] is True
    assert rv["merkle_tree_reconstructed_valid"] is True
    assert rv["live_assignments_match"] is True
    assert rv["leaf_count"] == 500

    proof_resp = client.get(f"/api/registry/{reg_id}/proofs/{c1_id}", headers=_hdr(admin_tok))
    assert proof_resp.status_code == 200, proof_resp.text
    proof = proof_resp.json()
    assert proof["assignment_record"]["paper_id"] == c1_paper.id
    assert proof["assignment_record"]["question_set_hash"] == c1_paper.question_set_hash
    assert proof["leaf_hash"] == c1_paper.merkle_leaf_hash

    with get_session_factory()() as db:
        c1_pkg = db.scalar(
            select(EncryptedPackage).where(EncryptedPackage.paper_id == c1_paper.id)
        )
        assert c1_pkg is not None
        assert proof["assignment_record"]["encrypted_package_hash"] == c1_pkg.package_hash

    api_verify_ok = client.post(
        "/api/registry/proofs/verify",
        json={
            "registry_id": reg_id,
            "assignment_record": proof["assignment_record"],
            "leaf_hash": proof["leaf_hash"],
            "siblings": proof["siblings"],
            "trusted_merkle_root": merkle_root,
        },
        headers=_hdr(admin_tok),
    )
    assert api_verify_ok.status_code == 200, api_verify_ok.text
    assert api_verify_ok.json()["is_valid"] is True
    assert api_verify_ok.json()["commitment_signature_valid"] is True

    # Modifying question_set_hash detects tampering immediately
    tampered_record = dict(proof["assignment_record"], question_set_hash="f" * 64)
    verify_bad = verify_inclusion_proof(
        assignment_record=tampered_record,
        leaf_hash=proof["leaf_hash"],
        siblings=proof["siblings"],
        trusted_merkle_root=merkle_root,
    )
    assert verify_bad.is_valid is False

    # 7 & 8. Release Control + Trustee feed visibility; blocked before 3 approvals; Student blocked
    lc_resp = client.get(f"/api/release/papers-lifecycle?exam_id={exam_id}", headers=_hdr(admin_tok))
    assert lc_resp.status_code == 200, lc_resp.text
    lc = lc_resp.json()
    assert lc["total_papers"] == 500
    assert lc["awaiting_authorization_count"] == 500
    assert lc["latest_release_request_id"] == req_id

    rc_centres = client.get(
        f"/api/release/centres?request_id={req_id}&page=1&page_size=1000",
        headers=_hdr(admin_tok),
    )
    assert rc_centres.status_code == 200, rc_centres.text
    rc_summary = rc_centres.json()["summary"]
    assert rc_summary["total_centres"] == 500
    assert rc_summary["unlocked_centres"] == 0

    tr_reqs = client.get("/api/trustee/requests", headers=_hdr(tr1_tok)).json()
    req_row = next(r for r in tr_reqs if r["id"] == req_id)
    assert req_row["approval_count"] == 0
    assert req_row["package_summary"]["verified"] == 500

    # Verify integrity before trustee approvals
    assert (
        client.post(f"/api/trustee/requests/{req_id}/verify-integrity", headers=_hdr(tr1_tok)).status_code
        == 200
    )

    # Student pre-authorization overview hides questions/timer & denies /exam and /start
    stu_pre = client.get("/api/student/overview", headers=_hdr(stu1_tok)).json()["assignment"]
    assert stu_pre["exam_state"] == "AWAITING_AUTHORIZATION"
    assert stu_pre["can_start"] is False
    assert stu_pre["remaining_seconds"] is None
    assert "total_questions" not in stu_pre
    assert client.get("/api/student/exam", headers=_hdr(stu1_tok)).status_code == 403

    # Release authorization blocked with 0 approvals
    assert client.post(f"/api/release/requests/{req_id}/authorize", headers=_hdr(admin_tok)).status_code == 422

    # Reject invalid Ed25519 signature explicitly
    trustees_list = client.get("/api/release/trustees", headers=_hdr(admin_tok)).json()
    t4 = next(t for t in trustees_list if t["code"] == "TR-04")
    bad_sig = client.post(
        f"/api/release/requests/{req_id}/approvals",
        json={
            "trustee_id": t4["id"],
            "canonical_payload": {
                "release_request_id": req_id,
                "exam_id": exam_id,
                "registry_id": reg_id,
                "registry_version": req_row["registry_version"],
                "merkle_root": merkle_root,
                "release_scope": "all_centres",
                "target_centre_id": None,
                "trustee_id": t4["id"],
                "trustee_code": t4["code"],
                "key_id": t4["key_id"],
                "approval_nonce": "bad-nonce-e2e-001",
            },
            "signature_b64": "AAAA" * 16,
        },
        headers=_hdr(admin_tok),
    )
    assert bad_sig.status_code == 422

    # 9. Three distinct trustees approve via Trustee Portal; reject duplicates & block at 2/3
    ap1 = client.post(
        f"/api/trustee/requests/{req_id}/approve",
        json={"confirm_verification": True},
        headers=_hdr(tr1_tok),
    )
    assert ap1.status_code == 200, ap1.text
    assert (
        client.post(
            f"/api/trustee/requests/{req_id}/approve",
            json={"confirm_verification": True},
            headers=_hdr(tr1_tok),
        ).status_code
        == 409
    )

    ap2 = client.post(
        f"/api/trustee/requests/{req_id}/approve",
        json={"confirm_verification": True},
        headers=_hdr(tr2_tok),
    )
    assert ap2.status_code == 200, ap2.text
    assert client.post(f"/api/release/requests/{req_id}/authorize", headers=_hdr(admin_tok)).status_code == 422

    ap3 = client.post(
        f"/api/trustee/requests/{req_id}/approve",
        json={"confirm_verification": True},
        headers=_hdr(tr3_tok),
    )
    assert ap3.status_code == 200, ap3.text
    assert ap3.json()["approval_count"] == 3

    auth_resp = client.post(f"/api/release/requests/{req_id}/authorize", headers=_hdr(admin_tok))
    assert auth_resp.status_code == 200, auth_resp.text
    assert auth_resp.json()["max_token_bytes"] <= 200
    assert auth_resp.json()["tokens_issued"] == 500

    # Student after authorization BEFORE Start: sees READY, timer stopped, questions STILL blocked (403)
    stu_ready = client.get("/api/student/overview", headers=_hdr(stu1_tok)).json()["assignment"]
    assert stu_ready["exam_state"] == "READY"
    assert stu_ready["can_start"] is True
    assert stu_ready["remaining_seconds"] is None
    assert client.get("/api/student/exam", headers=_hdr(stu1_tok)).status_code == 403

    with get_session_factory()() as db:
        c1_refreshed = db.get(Paper, c1_paper.id)
        assert c1_refreshed is not None
        assert c1_refreshed.lifecycle_status == "AUTHORIZED"
        assert c1_refreshed.authorized_at is not None

    # 10. Idempotent propagation retry creates ZERO duplicate Merkle registries or Release Requests
    with get_session_factory()() as db:
        reg_before_retry = int(
            db.scalar(select(func.count(AssignmentRegistry.id)).where(AssignmentRegistry.job_id == job_id)) or 0
        )
        req_before_retry = int(
            db.scalar(select(func.count(ReleaseRequest.id)).where(ReleaseRequest.registry_id == reg_id)) or 0
        )

    retry_resp = client.post(f"/api/factory/jobs/{job_id}/propagate", headers=_hdr(admin_tok))
    assert retry_resp.status_code == 200, retry_resp.text

    with get_session_factory()() as db:
        reg_after_retry = int(
            db.scalar(select(func.count(AssignmentRegistry.id)).where(AssignmentRegistry.job_id == job_id)) or 0
        )
        req_after_retry = int(
            db.scalar(select(func.count(ReleaseRequest.id)).where(ReleaseRequest.registry_id == reg_id)) or 0
        )
        assert reg_before_retry == reg_after_retry == 1
        assert req_before_retry == req_after_retry == 1

    # 11. Unlock Centre 1 with its <=200B binary release token -> RELEASED & Student takes exam
    with get_session_factory()() as db:
        tok_row = db.scalar(
            select(ReleaseToken).where(
                ReleaseToken.release_request_id == req_id,
                ReleaseToken.centre_id == c1_id,
            )
        )
        assert tok_row is not None
        assert tok_row.token_byte_length <= 200
        c1_token_b64 = tok_row.token_b64

    unlock_resp = client.post(
        f"/api/release/online/{c1_id}/unlock",
        json={"token_b64": c1_token_b64},
        headers=_hdr(admin_tok),
    )
    assert unlock_resp.status_code == 200, unlock_resp.text

    with get_session_factory()() as db:
        c1_released = db.get(Paper, c1_paper.id)
        c2_still_auth = db.get(Paper, c2_paper.id)
        assert c1_released is not None and c1_released.lifecycle_status == "RELEASED"
        assert c1_released.released_at is not None
        assert c2_still_auth is not None and c2_still_auth.lifecycle_status == "AUTHORIZED"

    # Now Student 1 at Centre 1 is READY; questions still blocked before explicit Start, then accessible after Start
    assert client.get("/api/student/exam", headers=_hdr(stu1_tok)).status_code == 403
    start_r = client.post("/api/student/exam/start", headers=_hdr(stu1_tok))
    assert start_r.status_code == 200, start_r.text
    start_data = start_r.json()
    assert start_data["exam_state"] == "IN_PROGRESS"
    assert start_data["started_at"] is not None
    assert 7190 <= start_data["remaining_seconds"] <= 7200

    stu_exam = client.get("/api/student/exam", headers=_hdr(stu1_tok))
    assert stu_exam.status_code == 200, stu_exam.text
    stu_payload = stu_exam.json()
    assert len(stu_payload["questions"]) == 90
    assert 7185 <= stu_payload["remaining_seconds"] <= 7200
    assert "correct_option" not in json.dumps(stu_payload)
