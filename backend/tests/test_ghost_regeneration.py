from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app.database import get_session_factory
from app.models import (
    AssignmentRegistry,
    AssignmentRegistryCommitment,
    AssignmentRegistryLeaf,
    Centre,
    CentreKeyEnvelope,
    CentreReleaseEvent,
    ContainmentRequest,
    EncryptedPackage,
    Exam,
    ExaminationAssignment,
    ExamResultPublication,
    ExamSession,
    GenerationJob,
    GenerationOutbox,
    PackageAuditLog,
    Paper,
    PaperQuestion,
    PaperVersion,
    PaperVersionQuestion,
    QuarantineRecord,
    Question,
    RegenerationAuditEvent,
    RegenerationJob,
    ReleaseCertificate,
    ReleaseRequest,
    ReleaseToken,
    SecurityAgentNonce,
    SecurityDevice,
    SecurityEvent,
    SecurityEventSync,
    SecurityIncident,
    SecurityIncidentAction,
    StudentExamResult,
    TokenReplayRecord,
    TrusteeApproval,
    TrusteeRejection,
)
from app.sentinel_agent.monitor import SentinelAgentService
from app.services.package_storage import get_package_storage
from app.services.rbac_service import seed_dev_rbac_accounts
from app.services.regeneration_service import (
    activate_replacement_version,
    create_regeneration_job,
)
from app.services.sentinel_chain import sign_regeneration_ack
from app.services.sentinel_service import reset_sentinel_rate_limiter_for_tests
from app.services.validation import validate_single_paper_constraints


def _login(client: TestClient, username: str, password: str) -> dict:
    res = client.post("/api/auth/login", json={"identifier": username, "password": password})
    assert res.status_code == 200, f"Login failed for {username}: {res.text}"
    return res.json()


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _cleanup_exam_and_agents(
    db,
    exam_id: int | None,
    device_codes: list[str],
    centres: list[Centre],
) -> None:
    for c in centres:
        db.execute(delete(QuarantineRecord).where(QuarantineRecord.centre_id == c.id))
        db_c = db.get(Centre, c.id)
        if db_c is not None:
            db_c.quarantined = False
            db_c.quarantine_reason = None
            db_c.quarantined_at = None
            db_c.quarantined_by_username = None

    if exam_id is not None:
        job_ids = list(db.scalars(select(RegenerationJob.id).where(RegenerationJob.exam_id == exam_id)).all())
        if job_ids:
            db.execute(
                update(PaperVersion)
                .where(PaperVersion.regeneration_job_id.in_(job_ids))
                .values(regeneration_job_id=None)
            )
            db.execute(
                delete(RegenerationAuditEvent).where(
                    RegenerationAuditEvent.regeneration_job_id.in_(job_ids)
                )
            )
            db.execute(delete(RegenerationJob).where(RegenerationJob.id.in_(job_ids)))

        pv_ids = list(db.scalars(select(PaperVersion.id).where(PaperVersion.exam_id == exam_id)).all())
        if pv_ids:
            db.execute(
                delete(PaperVersionQuestion).where(PaperVersionQuestion.paper_version_id.in_(pv_ids))
            )
        db.execute(delete(ContainmentRequest).where(ContainmentRequest.exam_id == exam_id))
        db.execute(delete(PaperVersion).where(PaperVersion.exam_id == exam_id))
        db.execute(delete(StudentExamResult).where(StudentExamResult.exam_id == exam_id))
        db.execute(delete(ExamResultPublication).where(ExamResultPublication.exam_id == exam_id))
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

    dev_ids = list(db.scalars(select(SecurityDevice.id).where(SecurityDevice.device_code.in_(device_codes))).all())
    if dev_ids:
        inc_ids = list(db.scalars(select(SecurityIncident.id).where(SecurityIncident.device_id.in_(dev_ids))).all())
        if inc_ids:
            db.execute(delete(SecurityIncidentAction).where(SecurityIncidentAction.incident_id.in_(inc_ids)))
        db.execute(delete(SecurityEvent).where(SecurityEvent.device_id.in_(dev_ids)))
        db.execute(delete(SecurityEventSync).where(SecurityEventSync.device_id.in_(dev_ids)))
        db.execute(delete(SecurityAgentNonce).where(SecurityAgentNonce.device_id.in_(dev_ids)))
        db.execute(delete(SecurityIncident).where(SecurityIncident.device_id.in_(dev_ids)))
        db.execute(delete(SecurityDevice).where(SecurityDevice.id.in_(dev_ids)))
    db.commit()


def test_ghost_regeneration_end_to_end_and_security_invariants(
    client: TestClient,
    admin_client,
) -> None:
    reset_sentinel_rate_limiter_for_tests()
    assert admin_client.post("/api/factory/seed-benchmark?reset=false").status_code == 200

    with get_session_factory()() as db:
        seed_dev_rbac_accounts(db)
        old_ex = db.scalar(select(Exam).where(Exam.code == "GP-REGEN-TEST-01"))
        c_online = db.scalar(select(Centre).where(Centre.code == "CTR-001"))
        c_offline = db.scalar(select(Centre).where(Centre.code == "CTR-401"))
        assert c_online is not None and c_offline is not None
        _cleanup_exam_and_agents(
            db,
            old_ex.id if old_ex else None,
            ["REGEN-ONLINE-DEV", "REGEN-OFFLINE-DEV"],
            [c_online, c_offline],
        )

    admin_tok = _login(client, "superadmin", "GhostAdmin!2026")["access_token"]
    cadmin1_tok = _login(client, "centre1", "GhostCentre!2026")["access_token"]
    cadmin2_tok = _login(client, "centre2", "GhostCentre!2026")["access_token"]
    invig1_tok = _login(client, "invig1", "GhostInvig!2026")["access_token"]
    stu1_tok = _login(client, "student1", "GhostStudent!2026")["access_token"]
    stu2_tok = _login(client, "student2", "GhostStudent!2026")["access_token"]
    stu3_tok = _login(client, "student3", "GhostStudent!2026")["access_token"]
    tr1_tok = _login(client, "trustee1", "GhostTrustee!2026")["access_token"]
    tr2_tok = _login(client, "trustee2", "GhostTrustee!2026")["access_token"]
    tr3_tok = _login(client, "trustee3", "GhostTrustee!2026")["access_token"]

    ex_resp = client.post(
        "/api/exams",
        headers=_hdr(admin_tok),
        json={
            "code": "GP-REGEN-TEST-01",
            "title": "Ghost Regeneration Phase 3 Exam",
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

    tmp_root = Path(tempfile.mkdtemp(prefix="ghost_regen_test_"))
    watch_on = tmp_root / "vault_on"
    state_on = tmp_root / "agent_on"
    watch_off = tmp_root / "vault_off"
    state_off = tmp_root / "agent_off"
    watch_on.mkdir(parents=True, exist_ok=True)
    watch_off.mkdir(parents=True, exist_ok=True)

    try:
        assert client.post("/api/release/trustees/bootstrap", headers=_hdr(admin_tok)).status_code == 200
        gen = client.post(
            "/api/factory/generate",
            headers=_hdr(admin_tok),
            json={"exam_id": exam_id, "seed": 202677, "paper_count": 500, "run_async": False},
        )
        assert gen.status_code == 201, gen.text
        v1_req_id = gen.json()["release_request_id"]
        with get_session_factory()() as db:
            v1_req_obj = db.get(ReleaseRequest, v1_req_id)
            assert v1_req_obj is not None
            v1_reg_id = v1_req_obj.registry_id

        ov1 = client.get("/api/student/overview", headers=_hdr(stu1_tok)).json()
        ov2 = client.get("/api/student/overview", headers=_hdr(stu2_tok)).json()
        ov3 = client.get("/api/student/overview", headers=_hdr(stu3_tok)).json()
        assign1_id = ov1["assignment"]["assignment_id"]
        assign2_id = ov2["assignment"]["assignment_id"]
        assign3_id = ov3["assignment"]["assignment_id"]

        with get_session_factory()() as db:
            for aid in (assign1_id, assign2_id, assign3_id):
                row = db.get(ExaminationAssignment, aid)
                assert row is not None
                sess = db.get(ExamSession, row.session_id)
                assert sess is not None
                now_u = datetime.now(timezone.utc)
                sess.scheduled_start = now_u - timedelta(minutes=5)
                sess.scheduled_end = now_u + timedelta(minutes=175)
            p_on = db.scalar(select(Paper).where(Paper.exam_id == exam_id, Paper.centre_id == c_online.id))
            p_off = db.scalar(select(Paper).where(Paper.exam_id == exam_id, Paper.centre_id == c_offline.id))
            assert p_on is not None and p_off is not None
            p_on_id, p_off_id = p_on.id, p_off.id
            v1_q_ids_on = set(
                db.scalars(select(PaperQuestion.question_id).where(PaperQuestion.paper_id == p_on_id)).all()
            )
            assert len(v1_q_ids_on) == 90
            db.commit()

        # Release v1 via 3 trustees
        assert client.post(f"/api/trustee/requests/{v1_req_id}/verify-integrity", headers=_hdr(tr1_tok)).status_code == 200
        for t_tok in (tr1_tok, tr2_tok, tr3_tok):
            assert (
                client.post(
                    f"/api/trustee/requests/{v1_req_id}/approve",
                    json={"confirm_verification": True},
                    headers=_hdr(t_tok),
                ).status_code
                == 200
            )
        assert client.post(f"/api/release/requests/{v1_req_id}/authorize", headers=_hdr(admin_tok)).status_code == 200

        with get_session_factory()() as db:
            pkg_v1 = db.scalar(
                select(EncryptedPackage).where(
                    EncryptedPackage.paper_id == p_on_id, EncryptedPackage.package_version == 1
                )
            )
            assert pkg_v1 is not None
            v1_pkg_bytes_before = get_package_storage().get_package(pkg_v1.storage_key)
            v1_reg_row_before = db.get(AssignmentRegistry, v1_reg_id)
            assert v1_reg_row_before is not None
            v1_root_before = v1_reg_row_before.merkle_root

        # Student1 completes & submits on v1 before compromise; must stay preserved!
        assert client.post("/api/student/exam/start", headers=_hdr(stu1_tok)).status_code == 200
        assert (
            client.post(
                "/api/student/exam/submit",
                json={"responses": {"1": "A", "2": "B"}},
                headers=_hdr(stu1_tok),
            ).status_code
            == 200
        )

        # Enroll Sentinel agent at online centre (CTR-001) and offline centre (CTR-401)
        agent_on = SentinelAgentService(
            server_url="http://testserver",
            centre_id=c_online.id,
            device_uid="pending",
            device_code="REGEN-ONLINE-DEV",
            watch_paths=[watch_on],
            state_dir=state_on,
            http_client=client,
        )
        enr_on = client.post(
            "/api/sentinel/devices",
            headers=_hdr(admin_tok),
            json={
                "centre_id": c_online.id,
                "device_code": "REGEN-ONLINE-DEV",
                "hostname": "regen-on-host",
                "public_key_pem": agent_on.pub_pem,
            },
        )
        assert enr_on.status_code == 201, enr_on.text
        agent_on.device_uid = enr_on.json()["device_uid"]

        agent_off = SentinelAgentService(
            server_url="http://testserver",
            centre_id=c_offline.id,
            device_uid="pending",
            device_code="REGEN-OFFLINE-DEV",
            watch_paths=[watch_off],
            state_dir=state_off,
            http_client=client,
        )
        enr_off = client.post(
            "/api/sentinel/devices",
            headers=_hdr(admin_tok),
            json={
                "centre_id": c_offline.id,
                "device_code": "REGEN-OFFLINE-DEV",
                "hostname": "regen-off-host",
                "public_key_pem": agent_off.pub_pem,
            },
        )
        assert enr_off.status_code == 201, enr_off.text
        agent_off.device_uid = enr_off.json()["device_uid"]

        # Confirmed compromise at online centre -> ContainmentRequest pending -> Super Admin approves
        agent_on.record_local_event(
            event_type="unauthorized_key_access",
            severity="critical",
            actor_identity="rogue-proc",
            process_identity="dump.exe",
            paper_id=p_on_id,
            paper_version=1,
            description="Key exfiltration detected",
            metadata={"high_confidence_compromise": True},
        )
        assert agent_on.sync_pending_events()["accepted_count"] == 1

        reqs_on = client.get(
            f"/api/sentinel/lockdown/requests?centre_id={c_online.id}",
            headers=_hdr(admin_tok),
        ).json()
        assert len(reqs_on) == 1
        creq_on_id = reqs_on[0]["id"]

        # Approve containment (quarantines device only so delivery test can test centre quarantine too)
        appr = client.post(
            f"/api/sentinel/lockdown/requests/{creq_on_id}/approve",
            headers=_hdr(admin_tok),
            json={
                "approval_note": "Confirmed compromise: revoke v1 and trigger Phase 3 regeneration.",
                "quarantine_device": True,
                "quarantine_centre": False,
            },
        )
        assert appr.status_code == 200, appr.text

        # 1. Verify regeneration job automatically created and constraints satisfied
        jobs_resp = client.get(
            f"/api/sentinel/regeneration/jobs?centre_id={c_online.id}",
            headers=_hdr(admin_tok),
        )
        assert jobs_resp.status_code == 200, jobs_resp.text
        jobs = jobs_resp.json()
        assert isinstance(jobs, list) and len(jobs) == 1
        job = jobs[0]
        job_id = job["id"]
        assert job["containment_request_id"] == creq_on_id
        assert job["original_version_number"] == 1
        assert job["original_version_status"] == "revoked"
        assert job["replacement_version_number"] == 2, f"Regeneration failed: {job['failure_reason']}"
        assert job["replacement_version_status"] == "encrypted"
        assert job["overall_status"] == "awaiting_approval"
        assert job["overlap_with_compromised_count"] == 0
        assert job["constraints_summary"]["total_questions"] == 90
        assert job["constraints_summary"]["max_per_setter"] <= 6
        assert job["constraints_summary"]["per_topic_count"] == 9
        rep_req_id = job["replacement_release_request_id"]
        rep_reg_id = job["replacement_registry_id"]
        assert rep_req_id is not None and rep_reg_id is not None
        assert rep_reg_id != v1_reg_id

        # Duplicate active job for same original version rejected (409)
        dup_resp = client.post(
            "/api/sentinel/regeneration/jobs",
            headers=_hdr(admin_tok),
            json={"paper_id": p_on_id, "original_version_number": 1},
        )
        assert dup_resp.status_code == 409

        # RBAC check: student, invigilator, centre admin blocked from Super Admin regeneration endpoints
        assert client.get("/api/sentinel/regeneration/overview", headers=_hdr(stu2_tok)).status_code == 403
        assert client.get("/api/sentinel/regeneration/overview", headers=_hdr(invig1_tok)).status_code == 403
        assert client.get("/api/sentinel/regeneration/overview", headers=_hdr(cadmin1_tok)).status_code == 403
        # Cross-centre access rejected (403)
        assert client.post(
            f"/api/centre/sentinel/regeneration/{job_id}/deliver",
            headers=_hdr(cadmin2_tok),
        ).status_code == 403

        # Premature delivery & activation rejected (409) before 3-of-5 trustee approval
        assert client.post(
            f"/api/sentinel/regeneration/jobs/{job_id}/deliver",
            headers=_hdr(admin_tok),
        ).status_code == 409
        assert client.post(
            f"/api/sentinel/regeneration/jobs/{job_id}/activate",
            headers=_hdr(admin_tok),
        ).status_code == 409

        # Verify v2 question snapshot constraints, distinct package hash, preserved v1 bytes, immutable v1 Merkle root
        with get_session_factory()() as db:
            rep_pv = db.get(PaperVersion, job["replacement_version_id"])
            assert rep_pv is not None
            v2_q_rows = list(
                db.scalars(
                    select(Question)
                    .join(PaperVersionQuestion, PaperVersionQuestion.question_id == Question.id)
                    .where(PaperVersionQuestion.paper_version_id == rep_pv.id)
                ).all()
            )
            assert len(v2_q_rows) == 90
            assert len(v1_q_ids_on & {q.id for q in v2_q_rows}) == 0
            exam_row = db.get(Exam, exam_id)
            assert exam_row is not None
            active_tids = {q.topic_id for q in v2_q_rows}
            val_ok, val_res = validate_single_paper_constraints(v2_q_rows, exam_row, active_tids)
            assert val_ok, f"Constraint check failed on replacement: {val_res}"

            pkg_v2 = db.get(EncryptedPackage, job["replacement_package_id"])
            assert pkg_v2 is not None and pkg_v2.package_hash != pkg_v1.package_hash
            assert get_package_storage().get_package(pkg_v1.storage_key) == v1_pkg_bytes_before
            v1_reg_now = db.get(AssignmentRegistry, v1_reg_id)
            assert v1_reg_now is not None and v1_reg_now.merkle_root == v1_root_before
            rep_reg_now = db.get(AssignmentRegistry, rep_reg_id)
            assert rep_reg_now is not None and rep_reg_now.merkle_root != v1_root_before

        # 2. 3-of-5 Trustee Approval + Release Authorization for replacement release request
        assert client.post(f"/api/trustee/requests/{rep_req_id}/verify-integrity", headers=_hdr(tr1_tok)).status_code == 200
        for t_tok in (tr1_tok, tr2_tok, tr3_tok):
            assert (
                client.post(
                    f"/api/trustee/requests/{rep_req_id}/approve",
                    json={"confirm_verification": True},
                    headers=_hdr(t_tok),
                ).status_code
                == 200
            )
        assert client.post(f"/api/release/requests/{rep_req_id}/authorize", headers=_hdr(admin_tok)).status_code == 200

        job_after_auth = client.get(f"/api/sentinel/regeneration/jobs/{job_id}", headers=_hdr(admin_tok)).json()["job"]
        assert job_after_auth["overall_status"] == "approved"
        assert job_after_auth["trustee_approvals_count"] >= 3
        # Activation STILL blocked before delivery + signed ack
        assert client.post(
            f"/api/sentinel/regeneration/jobs/{job_id}/activate",
            headers=_hdr(admin_tok),
        ).status_code == 409

        # 3. Single-centre delivery + signed ack rejection checks
        assert client.post(
            f"/api/centre/sentinel/regeneration/{job_id}/deliver",
            headers=_hdr(cadmin1_tok),
        ).status_code == 200

        nonce_valid = f"ack-nonce-{uuid.uuid4().hex[:10]}"
        valid_sig = sign_regeneration_ack(
            private_key_pem=agent_on.priv_pem,
            job_uid=job_after_auth["job_uid"],
            centre_id=c_online.id,
            paper_id=p_on_id,
            replacement_version=2,
            package_hash=job_after_auth["approved_package_hash"],
            merkle_root=job_after_auth["approved_merkle_root"],
            nonce=nonce_valid,
        )
        # Quarantined device MUST be rejected from acknowledging replacement (403)
        assert (
            client.post(
                f"/api/centre/sentinel/regeneration/{job_id}/acknowledge",
                headers=_hdr(cadmin1_tok),
                json={
                    "device_uid": agent_on.device_uid,
                    "observed_package_hash": job_after_auth["approved_package_hash"],
                    "nonce": nonce_valid,
                    "ack_signature_b64": valid_sig,
                },
            ).status_code
            == 403
        )
        # Super Admin releases device quarantine after forensic remediation
        q_recs = client.get(
            f"/api/sentinel/lockdown/quarantine?centre_id={c_online.id}&status=active",
            headers=_hdr(admin_tok),
        ).json()
        for qr in q_recs:
            assert (
                client.post(
                    f"/api/sentinel/lockdown/quarantine/{qr['id']}/release",
                    headers=_hdr(admin_tok),
                    json={"release_reason": "Forensic cleanup verified; host cleared to verify v2 package."},
                ).status_code
                == 200
            )
        # Invalid signature rejected (422) even on un-quarantined device
        assert (
            client.post(
                f"/api/centre/sentinel/regeneration/{job_id}/acknowledge",
                headers=_hdr(cadmin1_tok),
                json={
                    "device_uid": agent_on.device_uid,
                    "observed_package_hash": job_after_auth["approved_package_hash"],
                    "nonce": nonce_valid,
                    "ack_signature_b64": "AAAA" + valid_sig[4:],
                },
            ).status_code
            == 422
        )
        # Valid signature succeeds
        ack_ok = client.post(
            f"/api/centre/sentinel/regeneration/{job_id}/acknowledge",
            headers=_hdr(cadmin1_tok),
            json={
                "device_uid": agent_on.device_uid,
                "observed_package_hash": job_after_auth["approved_package_hash"],
                "nonce": nonce_valid,
                "ack_signature_b64": valid_sig,
            },
        )
        assert ack_ok.status_code == 200, ack_ok.text
        assert ack_ok.json()["job"]["overall_status"] == "ready_for_activation"
        # Replayed nonce rejected (409)
        assert (
            client.post(
                f"/api/centre/sentinel/regeneration/{job_id}/acknowledge",
                headers=_hdr(cadmin1_tok),
                json={
                    "device_uid": agent_on.device_uid,
                    "observed_package_hash": job_after_auth["approved_package_hash"],
                    "nonce": nonce_valid,
                    "ack_signature_b64": valid_sig,
                },
            ).status_code
            == 409
        )

        # 4. Tampering detection check: corrupting approved_package_hash post-approval blocks activation
        with get_session_factory()() as db:
            j_row = db.get(RegenerationJob, job_id)
            assert j_row is not None
            saved_hash = j_row.approved_package_hash
            j_row.approved_package_hash = "0" * 64
            db.commit()
        assert client.post(
            f"/api/sentinel/regeneration/jobs/{job_id}/activate",
            headers=_hdr(admin_tok),
        ).status_code == 409
        # Restore legitimate hash
        with get_session_factory()() as db:
            j_row = db.get(RegenerationJob, job_id)
            assert j_row is not None
            j_row.approved_package_hash = saved_hash
            db.commit()

        # 5. Atomic rollback verification: failed commit leaves zero partial active state
        with get_session_factory()() as db:
            orig_commit = db.commit

            def _boom() -> None:
                raise RuntimeError("Simulated database failure mid-activation")

            db.commit = _boom  # type: ignore[method-assign]
            try:
                activate_replacement_version(
                    db,
                    job_id=job_id,
                    actor_user=None,
                    actor_username="rollback-check",
                    activation_note="should rollback cleanly",
                )
            except RuntimeError:
                db.rollback()
            finally:
                db.commit = orig_commit  # type: ignore[method-assign]

            p_chk = db.get(Paper, p_on_id)
            v2_chk = db.get(PaperVersion, job["replacement_version_id"])
            assert p_chk is not None and p_chk.current_version == 1
            assert v2_chk is not None and v2_chk.status == "released"

        # 6. Controlled Activation (genuine commit)
        act_res = client.post(
            f"/api/sentinel/regeneration/jobs/{job_id}/activate",
            headers=_hdr(admin_tok),
            json={"activation_note": "Verified v2 delivery & ack; activate for centre CTR-001."},
        )
        assert act_res.status_code == 200, act_res.text
        assert act_res.json()["job"]["overall_status"] == "active"

        with get_session_factory()() as db:
            p_now = db.get(Paper, p_on_id)
            v1_now = db.get(PaperVersion, job["original_version_id"])
            v2_now = db.get(PaperVersion, job["replacement_version_id"])
            a1_now = db.get(ExaminationAssignment, assign1_id)
            a2_now = db.get(ExaminationAssignment, assign2_id)
            assert p_now is not None and p_now.current_version == 2 and p_now.version_status == "active"
            assert v1_now is not None and v1_now.status == "revoked"
            assert v2_now is not None and v2_now.status == "active" and v2_now.is_current is True
            # Existing student1 v1 submission preserved with original paper_version_number=1!
            assert a1_now is not None and a1_now.submission_status == "submitted"
            assert a1_now.paper_version_number == 1
            # Unlocked pending student2 assignment updated to use v2 and can now start!
            assert a2_now is not None and a2_now.paper_version_number == 2

        assert client.post("/api/student/exam/start", headers=_hdr(stu2_tok)).status_code == 200

        # 6. Offline Centre (CTR-401) Contingency Test
        # Manual quarantine release isn't triggered; create offline compromise & approve
        agent_off.record_local_event(
            event_type="unexpected_file_modification",
            severity="critical",
            actor_identity="usb-tool",
            process_identity="copy.exe",
            paper_id=p_off_id,
            paper_version=1,
            description="Offline vault file modification detected upon sync",
            metadata={"high_confidence_compromise": True},
        )
        assert agent_off.sync_pending_events()["accepted_count"] == 1
        reqs_off = client.get(
            f"/api/sentinel/lockdown/requests?centre_id={c_offline.id}",
            headers=_hdr(admin_tok),
        ).json()
        assert len(reqs_off) == 1
        assert (
            client.post(
                f"/api/sentinel/lockdown/requests/{reqs_off[0]['id']}/approve",
                headers=_hdr(admin_tok),
                json={
                    "approval_note": "Offline centre compromise -> trigger replacement with offline contingency",
                    "quarantine_device": True,
                    "quarantine_centre": False,
                },
            ).status_code
            == 200
        )
        off_jobs = client.get(
            f"/api/sentinel/regeneration/jobs?centre_id={c_offline.id}",
            headers=_hdr(admin_tok),
        ).json()
        assert len(off_jobs) == 1
        off_job = off_jobs[0]
        off_job_id = off_job["id"]
        assert off_job["is_offline_centre"] is True
        off_req_id = off_job["replacement_release_request_id"]
        assert client.post(f"/api/trustee/requests/{off_req_id}/verify-integrity", headers=_hdr(tr1_tok)).status_code == 200
        for t_tok in (tr1_tok, tr2_tok, tr3_tok):
            assert (
                client.post(
                    f"/api/trustee/requests/{off_req_id}/approve",
                    json={"confirm_verification": True},
                    headers=_hdr(t_tok),
                ).status_code
                == 200
            )
        assert client.post(f"/api/release/requests/{off_req_id}/authorize", headers=_hdr(admin_tok)).status_code == 200

        # Online delivery attempt without offline export flag stays blocked / pending offline
        assert client.post(
            f"/api/sentinel/regeneration/jobs/{off_job_id}/deliver",
            headers=_hdr(admin_tok),
            json={"allow_offline_bundle_export_only": False},
        ).status_code == 409
        # Exporting offline contingency keeps status as 'distribution_pending', NOT 'delivered' or 'active'
        off_exp = client.post(
            f"/api/sentinel/regeneration/jobs/{off_job_id}/deliver",
            headers=_hdr(admin_tok),
            json={"allow_offline_bundle_export_only": True},
        )
        assert off_exp.status_code == 200
        assert off_exp.json()["job"]["overall_status"] == "distribution_pending"
        assert off_exp.json()["job"]["delivery_status"] == "distribution_pending"
        assert client.post(
            f"/api/sentinel/regeneration/jobs/{off_job_id}/activate",
            headers=_hdr(admin_tok),
        ).status_code == 409

        # 7. Insufficient Question Bank -> Safe failure + Retry recovery on a clean paper
        with get_session_factory()() as db:
            # Find another untouched online paper to test bank exhaustion failure + retry
            p_other = db.scalar(
                select(Paper)
                .join(Centre, Paper.centre_id == Centre.id)
                .where(
                    Paper.exam_id == exam_id,
                    Paper.id != p_on_id,
                    Paper.id != p_off_id,
                    Centre.connectivity_mode == "online",
                )
                .limit(1)
            )
            assert p_other is not None
            p_other_id = p_other.id
            # Revoke its v1 manually via update so we can test manual regeneration failure
            pv_other = db.scalar(select(PaperVersion).where(PaperVersion.paper_id == p_other_id))
            assert pv_other is not None
            pv_other.status = "revoked"
            p_other.version_status = "revoked"
            # Temporarily deactivate all but 5 questions in topic_id=1 to force bank failure
            q_topic1 = list(
                db.scalars(select(Question).where(Question.topic_id == 1, Question.status == "active")).all()
            )
            suspended_ids = [q.id for q in q_topic1[5:]]
            db.execute(update(Question).where(Question.id.in_(suspended_ids)).values(status="retired"))
            db.commit()

        fail_resp = client.post(
            "/api/sentinel/regeneration/jobs",
            headers=_hdr(admin_tok),
            json={"paper_id": p_other_id, "original_version_number": 1},
        )
        assert fail_resp.status_code == 201, fail_resp.text
        fail_job = fail_resp.json()["job"]
        assert fail_job["overall_status"] == "failed"
        assert fail_job["replacement_version_id"] is None

        # Restore questions and retry!
        with get_session_factory()() as db:
            db.execute(update(Question).where(Question.id.in_(suspended_ids)).values(status="active"))
            db.commit()

        retry_resp = client.post(
            f"/api/sentinel/regeneration/jobs/{fail_job['id']}/retry",
            headers=_hdr(admin_tok),
        )
        assert retry_resp.status_code == 200, retry_resp.text
        assert retry_resp.json()["job"]["overall_status"] == "awaiting_approval"
        assert retry_resp.json()["job"]["replacement_version_number"] == 2
        assert retry_resp.json()["job"]["retry_count"] >= 1
    finally:
        shutil_cleanup(tmp_root)


def shutil_cleanup(path: Path) -> None:
    import shutil

    shutil.rmtree(path, ignore_errors=True)
