from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import tempfile
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.database import get_session_factory
from app.models import (
    AssignmentRegistry,
    AssignmentRegistryCommitment,
    AssignmentRegistryLeaf,
    AuditLog,
    Centre,
    CentreKeyEnvelope,
    CentreReleaseEvent,
    ContainmentAction,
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
    QuarantineRecord,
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
from app.services.lockdown_service import approve_containment_request
from app.services.package_storage import get_package_storage
from app.services.rbac_service import seed_dev_rbac_accounts
from app.services.sentinel_chain import normalize_utc_iso, sign_agent_request
from app.services.sentinel_service import reset_sentinel_rate_limiter_for_tests


def _login(client: TestClient, username: str, password: str) -> dict:
    res = client.post("/api/auth/login", json={"identifier": username, "password": password})
    assert res.status_code == 200, f"Login failed for {username}: {res.text}"
    return res.json()


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _cleanup_all(db, exam_id: int | None, device_codes: list[str], centres: list[Centre]) -> None:
    for c in centres:
        db.execute(delete(QuarantineRecord).where(QuarantineRecord.centre_id == c.id))
        db_c = db.get(Centre, c.id)
        if db_c is not None:
            db_c.quarantined = False
            db_c.quarantine_reason = None
            db_c.quarantined_at = None
            db_c.quarantined_by_username = None

    if exam_id is not None:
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


def test_ghost_lockdown_lifecycle_revocation_quarantine_and_boundaries(
    client: TestClient, admin_client
) -> None:
    reset_sentinel_rate_limiter_for_tests()
    assert admin_client.post("/api/factory/seed-benchmark?reset=false").status_code == 200

    with get_session_factory()() as db:
        seed_dev_rbac_accounts(db)
        old_ex = db.scalar(select(Exam).where(Exam.code == "GP-LKD-TEST-01"))
        c1 = db.scalar(select(Centre).where(Centre.code == "CTR-001"))
        c2 = db.scalar(select(Centre).where(Centre.code == "CTR-401"))
        assert c1 is not None and c2 is not None
        _cleanup_all(db, old_ex.id if old_ex else None, ["LKD-CTR1-AGENT"], [c1, c2])

    admin_tok = _login(client, "superadmin", "GhostAdmin!2026")["access_token"]
    cadmin1_tok = _login(client, "centre1", "GhostCentre!2026")["access_token"]
    cadmin2_tok = _login(client, "centre2", "GhostCentre!2026")["access_token"]
    invig1_tok = _login(client, "invig1", "GhostInvig!2026")["access_token"]
    setter1_tok = _login(client, "setter1", "GhostSetter!2026")["access_token"]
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
            "code": "GP-LKD-TEST-01",
            "title": "Lockdown Phase 2 Verification Exam",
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

    tmp_root = Path(tempfile.mkdtemp(prefix="ghost_lockdown_test_"))
    watch_dir = tmp_root / "vault"
    state_dir = tmp_root / "agent_state"
    watch_dir.mkdir(parents=True, exist_ok=True)

    try:
        assert client.post("/api/release/trustees/bootstrap", headers=_hdr(admin_tok)).status_code == 200
        gen = client.post(
            "/api/factory/generate",
            headers=_hdr(admin_tok),
            json={"exam_id": exam_id, "seed": 202699, "paper_count": 500, "run_async": False},
        )
        assert gen.status_code == 201, gen.text
        req_id = gen.json()["release_request_id"]

        # Find student1, student2 (centre1) and student3 (centre2) assignments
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
            p_c1 = db.scalar(select(Paper).where(Paper.exam_id == exam_id, Paper.centre_id == c1.id))
            p_c2 = db.scalar(select(Paper).where(Paper.exam_id == exam_id, Paper.centre_id == c2.id))
            assert p_c1 is not None and p_c2 is not None
            # Before trustee release authorization, version status must be 'encrypted', NOT 'active'
            pv1_pre = db.scalar(select(PaperVersion).where(PaperVersion.paper_id == p_c1.id))
            assert pv1_pre is not None and pv1_pre.status == "encrypted"
            db.commit()

        # Approve release via 3 trustees -> PaperVersion transitions to 'active'
        assert client.post(f"/api/trustee/requests/{req_id}/verify-integrity", headers=_hdr(tr1_tok)).status_code == 200
        for t_tok in (tr1_tok, tr2_tok, tr3_tok):
            assert client.post(
                f"/api/trustee/requests/{req_id}/approve",
                json={"confirm_verification": True},
                headers=_hdr(t_tok),
            ).status_code == 200
        assert client.post(f"/api/release/requests/{req_id}/authorize", headers=_hdr(admin_tok)).status_code == 200

        with get_session_factory()() as db:
            pv1_act = db.scalar(select(PaperVersion).where(PaperVersion.paper_id == p_c1.id))
            pkg1 = db.scalar(select(EncryptedPackage).where(EncryptedPackage.paper_id == p_c1.id))
            assert pv1_act is not None and pv1_act.status == "active"
            assert pkg1 is not None
            pkg1_storage_key = pkg1.storage_key

        # 1. Student1 starts & submits while paper version is ACTIVE (this submission MUST remain preserved!)
        assert client.post("/api/student/exam/start", headers=_hdr(stu1_tok)).status_code == 200
        assert client.post(
            "/api/student/exam/submit",
            json={"responses": {"1": "A", "2": "B"}},
            headers=_hdr(stu1_tok),
        ).status_code == 200

        # Enroll Sentinel agent at centre1
        agent = SentinelAgentService(
            server_url="http://testserver",
            centre_id=c1.id,
            device_uid="pending",
            device_code="LKD-CTR1-AGENT",
            watch_paths=[watch_dir],
            state_dir=state_dir,
            http_client=client,
        )
        enr = client.post(
            "/api/sentinel/devices",
            headers=_hdr(admin_tok),
            json={
                "centre_id": c1.id,
                "device_code": "LKD-CTR1-AGENT",
                "hostname": "ctr1-lockdown-host",
                "public_key_pem": agent.pub_pem,
            },
        )
        assert enr.status_code == 201
        agent.device_uid = enr.json()["device_uid"]

        # 2. Verify 3 warnings trigger critical_escalation ONLY — NO auto containment/revocation!
        t0 = datetime.now(timezone.utc) - timedelta(minutes=15)
        for idx in (1, 2, 3):
            agent.record_local_event(
                event_type="repeated_auth_failure",
                severity="medium",
                actor_identity=f"warn-actor-{idx}",
                process_identity="login.exe",
                paper_id=p_c1.id,
                paper_version=1,
                description=f"Warning threshold event #{idx}",
                timestamp=t0 + timedelta(seconds=90 * idx),
            )
        assert agent.sync_pending_events()["accepted_count"] == 3
        reqs_after_warnings = client.get(
            f"/api/sentinel/lockdown/requests?centre_id={c1.id}",
            headers=_hdr(admin_tok),
        ).json()
        assert len(reqs_after_warnings) == 0

        # 3. Confirmed compromise flags paper version ('flagged') and creates ContainmentRequest ('pending_approval')
        agent.record_local_event(
            event_type="unauthorized_key_access",
            severity="critical",
            actor_identity="intruder",
            process_identity="keydump.exe",
            file_path_redacted="keys/centre_x25519.pem",
            paper_id=p_c1.id,
            paper_version=1,
            description="High-confidence unauthorized centre decryption key access",
            metadata={"high_confidence_compromise": True},
        )
        assert agent.sync_pending_events()["accepted_count"] == 1

        reqs = client.get(
            f"/api/sentinel/lockdown/requests?centre_id={c1.id}",
            headers=_hdr(admin_tok),
        ).json()
        assert len(reqs) == 1
        lk_req = reqs[0]
        assert lk_req["status"] == "pending_approval"
        assert lk_req["version_status"] == "flagged"

        # 4. Transaction rollback test: invalid rejection after DB check or simulated commit error leaves no partial state
        with get_session_factory()() as db:
            # Force RuntimeError during commit via monkeypatched flush/commit hook on Session
            orig_commit = db.commit
            def _boom():
                raise RuntimeError("Simulated transactional commit failure")
            db.commit = _boom  # type: ignore[method-assign]
            try:
                try:
                    approve_containment_request(
                        db,
                        request_id=lk_req["id"],
                        approval_note="Should rollback",
                        quarantine_device=True,
                        quarantine_centre=False,
                        actor_user=None,
                        actor_username="superadmin",
                    )
                    assert False, "Expected rollback exception"
                except RuntimeError:
                    pass
            finally:
                db.commit = orig_commit  # type: ignore[method-assign]

            pv_after_rb = db.scalar(select(PaperVersion).where(PaperVersion.paper_id == p_c1.id))
            req_after_rb = db.get(ContainmentRequest, lk_req["id"])
            assert pv_after_rb is not None and pv_after_rb.status == "flagged"
            assert req_after_rb is not None and req_after_rb.status == "pending_approval"

        # 5. Super Admin approves containment: revokes ONLY centre1's paper version + quarantines ONLY the device
        appr_r = client.post(
            f"/api/sentinel/lockdown/requests/{lk_req['id']}/approve",
            headers=_hdr(admin_tok),
            json={
                "approval_note": "Confirmed key exfiltration; revoke paper v1 and quarantine device.",
                "quarantine_device": True,
                "quarantine_centre": False,
            },
        )
        assert appr_r.status_code == 200, appr_r.text
        assert appr_r.json()["request"]["status"] == "approved"
        assert appr_r.json()["request"]["version_status"] == "revoked"

        # Forensic encrypted package must STILL exist on disk (never deleted!)
        assert get_package_storage().exists(pkg1_storage_key)

        # Student1's ALREADY-SUBMITTED record MUST remain preserved!
        ov1_after = client.get("/api/student/overview", headers=_hdr(stu1_tok)).json()
        assert ov1_after["assignment"]["submission_status"] == "submitted"
        assert ov1_after["assignment"]["exam_state"] == "SUBMITTED"

        # Student2 (same revoked paper at centre1) is blocked from start, question fetch, save, submit with 403 + AuditLog
        assert client.post("/api/student/exam/start", headers=_hdr(stu2_tok)).status_code == 403
        assert client.get("/api/student/exam", headers=_hdr(stu2_tok)).status_code == 403
        assert client.post("/api/student/exam/save", json={"responses": {"1": "A"}}, headers=_hdr(stu2_tok)).status_code == 403
        assert client.post("/api/student/exam/submit", json={"responses": {"1": "A"}}, headers=_hdr(stu2_tok)).status_code == 403
        with get_session_factory()() as db:
            blk_log = db.scalar(
                select(AuditLog)
                .where(AuditLog.action == "lockdown_blocked_student_submission")
                .order_by(AuditLog.id.desc())
            )
            assert blk_log is not None

        # Centre1 Admin cannot start a new session using revoked paper, AND receives sanitized notification (no private keys!)
        c1_sess = client.post(
            "/api/centre/sessions",
            headers=_hdr(cadmin1_tok),
            json={"exam_id": exam_id, "title": "Blocked Session", "room_code": "HALL-Z", "duration_minutes": 120},
        )
        assert c1_sess.status_code == 403
        c1_snt = client.get("/api/centre/sentinel/status", headers=_hdr(cadmin1_tok)).json()
        assert c1_snt["centre_quarantined"] is False
        assert c1_snt["quarantined_devices_count"] == 1
        assert len(c1_snt["lockdown_notifications"]) == 1
        assert c1_snt["lockdown_notifications"][0]["version_status"] == "revoked"
        assert "BEGIN" not in json.dumps(c1_snt)

        inv1_alerts = client.get("/api/invigilator/sentinel/alerts", headers=_hdr(invig1_tok)).json()
        assert any(a.get("version_status") == "revoked" for a in inv1_alerts)

        # Selective isolation check: Unrelated centre2 is NOT quarantined and CAN still start sessions & student3 can attempt!
        c2_sess = client.post(
            "/api/centre/sessions",
            headers=_hdr(cadmin2_tok),
            json={"exam_id": exam_id, "title": "Clean Centre Session", "room_code": "HALL-B", "duration_minutes": 120},
        )
        assert c2_sess.status_code == 201
        assert client.post("/api/student/exam/start", headers=_hdr(stu3_tok)).status_code == 200

        # 6. Superseded version rejection: supersede centre2's paper version while student3 is in progress
        with get_session_factory()() as db:
            pv2 = db.scalar(select(PaperVersion).where(PaperVersion.paper_id == p_c2.id))
            assert pv2 is not None
            pv2_id = pv2.id
        sup_r = client.post(
            f"/api/sentinel/lockdown/versions/{pv2_id}/supersede",
            headers=_hdr(admin_tok),
            json={"reason": "Version superseded during integration test"},
        )
        assert sup_r.status_code == 200
        assert sup_r.json()["status"] == "superseded"
        # In-progress student3 can no longer save/submit once version is superseded
        assert client.post("/api/student/exam/submit", json={"responses": {"1": "C"}}, headers=_hdr(stu3_tok)).status_code == 403

        # 7. Quarantine listing & explicit Super Admin quarantine release
        q_list = client.get(f"/api/sentinel/lockdown/quarantine?centre_id={c1.id}&status=active", headers=_hdr(admin_tok)).json()
        assert len(q_list) == 1
        rel_q = client.post(
            f"/api/sentinel/lockdown/quarantine/{q_list[0]['id']}/release",
            headers=_hdr(admin_tok),
            json={"release_reason": "Forensic imaging finished; workstation wiped cleanly."},
        )
        assert rel_q.status_code == 200
        assert rel_q.json()["status"] == "released"

        # 8. RBAC checks on Lockdown endpoints
        assert client.get("/api/sentinel/lockdown/overview", headers=_hdr(stu1_tok)).status_code == 403
        assert client.get("/api/sentinel/lockdown/overview", headers=_hdr(setter1_tok)).status_code == 403
        assert client.get("/api/sentinel/lockdown/overview", headers=_hdr(cadmin1_tok)).status_code == 403
        assert client.get("/api/sentinel/lockdown/overview", headers=_hdr(invig1_tok)).status_code == 403
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)
        with get_session_factory()() as db:
            _cleanup_all(db, exam_id, ["LKD-CTR1-AGENT"], [c1, c2])
