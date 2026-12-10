from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import tempfile

from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app.database import get_session_factory
from app.models import (
    AssignmentRegistry,
    AssignmentRegistryCommitment,
    AssignmentRegistryLeaf,
    AuditLog,
    Centre,
    CentreKeyEnvelope,
    CentreReleaseEvent,
    ContainmentRequest,
    EncryptedPackage,
    EvidenceCustodyEvent,
    Exam,
    ExaminationAssignment,
    ExamResultPublication,
    ExamSession,
    ForensicAnnotation,
    ForensicCase,
    ForensicEvidence,
    ForensicFinding,
    ForensicReport,
    GenerationJob,
    GenerationOutbox,
    PackageAuditLog,
    Paper,
    PaperQuestion,
    PaperVersion,
    PaperVersionQuestion,
    QuarantineRecord,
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
    User,
)
from app.sentinel_agent.monitor import SentinelAgentService
from app.services.rbac_service import seed_dev_rbac_accounts
from app.services.sentinel_service import reset_sentinel_rate_limiter_for_tests


def _login(client: TestClient, username: str, password: str) -> dict:
    res = client.post("/api/auth/login", json={"identifier": username, "password": password})
    assert res.status_code == 200, f"Login failed for {username}: {res.text}"
    return res.json()


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _cleanup_forensics_test(
    db,
    exam_id: int | None,
    device_codes: list[str],
    centres: list[Centre],
) -> None:
    dev_ids = list(db.scalars(select(SecurityDevice.id).where(SecurityDevice.device_code.in_(device_codes))).all())
    inc_ids = (
        list(db.scalars(select(SecurityIncident.id).where(SecurityIncident.device_id.in_(dev_ids))).all())
        if dev_ids
        else []
    )
    if exam_id is not None:
        inc_ids.extend(list(db.scalars(select(SecurityIncident.id).where(SecurityIncident.exam_id == exam_id)).all()))
    inc_ids = list(set(inc_ids))

    case_ids = []
    if inc_ids:
        case_ids.extend(list(db.scalars(select(ForensicCase.id).where(ForensicCase.incident_id.in_(inc_ids))).all()))
    if exam_id is not None:
        case_ids.extend(list(db.scalars(select(ForensicCase.id).where(ForensicCase.exam_id == exam_id)).all()))
    case_ids = list(set(case_ids))
    if case_ids:
        db.execute(delete(ForensicReport).where(ForensicReport.case_id.in_(case_ids)))
        db.execute(delete(ForensicFinding).where(ForensicFinding.case_id.in_(case_ids)))
        db.execute(delete(ForensicAnnotation).where(ForensicAnnotation.case_id.in_(case_ids)))
        db.execute(delete(EvidenceCustodyEvent).where(EvidenceCustodyEvent.case_id.in_(case_ids)))
        db.execute(delete(ForensicEvidence).where(ForensicEvidence.case_id.in_(case_ids)))
        db.execute(delete(ForensicCase).where(ForensicCase.id.in_(case_ids)))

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

    if dev_ids:
        if inc_ids:
            db.execute(delete(SecurityIncidentAction).where(SecurityIncidentAction.incident_id.in_(inc_ids)))
        db.execute(delete(SecurityEvent).where(SecurityEvent.device_id.in_(dev_ids)))
        db.execute(delete(SecurityEventSync).where(SecurityEventSync.device_id.in_(dev_ids)))
        db.execute(delete(SecurityAgentNonce).where(SecurityAgentNonce.device_id.in_(dev_ids)))
        db.execute(delete(SecurityIncident).where(SecurityIncident.device_id.in_(dev_ids)))
        db.execute(delete(SecurityDevice).where(SecurityDevice.id.in_(dev_ids)))
    db.commit()


def test_ghost_forensics_end_to_end_custody_correlation_rbac_and_reports(
    client: TestClient,
    admin_client,
) -> None:
    reset_sentinel_rate_limiter_for_tests()
    assert admin_client.post("/api/factory/seed-benchmark?reset=false").status_code == 200

    with get_session_factory()() as db:
        seed_dev_rbac_accounts(db)
        old_ex = db.scalar(select(Exam).where(Exam.code == "GP-FOR-TEST-01"))
        c_online = db.scalar(select(Centre).where(Centre.code == "CTR-001"))
        c_offline = db.scalar(select(Centre).where(Centre.code == "CTR-401"))
        inv_user = db.scalar(select(User).where(User.username == "investigator1"))
        assert c_online is not None and c_offline is not None and inv_user is not None
        inv_user_id = inv_user.id
        _cleanup_forensics_test(
            db,
            old_ex.id if old_ex else None,
            ["FOR-CTR1-AGENT"],
            [c_online, c_offline],
        )

    admin_tok = _login(client, "superadmin", "GhostAdmin!2026")["access_token"]
    invst_tok = _login(client, "investigator1", "GhostForensics!2026")["access_token"]
    cadmin1_tok = _login(client, "centre1", "GhostCentre!2026")["access_token"]
    setter1_tok = _login(client, "setter1", "GhostSetter!2026")["access_token"]
    stu1_tok = _login(client, "student1", "GhostStudent!2026")["access_token"]
    invig1_tok = _login(client, "invig1", "GhostInvig!2026")["access_token"]
    tr1_tok = _login(client, "trustee1", "GhostTrustee!2026")["access_token"]
    tr2_tok = _login(client, "trustee2", "GhostTrustee!2026")["access_token"]
    tr3_tok = _login(client, "trustee3", "GhostTrustee!2026")["access_token"]

    ex_resp = client.post(
        "/api/exams",
        headers=_hdr(admin_tok),
        json={
            "code": "GP-FOR-TEST-01",
            "title": "Ghost Forensics Phase 4 Exam",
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

    tmp_root = Path(tempfile.mkdtemp(prefix="ghost_forensics_test_"))
    watch_dir = tmp_root / "vault"
    state_dir = tmp_root / "agent_state"
    watch_dir.mkdir(parents=True, exist_ok=True)

    try:
        assert client.post("/api/release/trustees/bootstrap", headers=_hdr(admin_tok)).status_code == 200
        gen = client.post(
            "/api/factory/generate",
            headers=_hdr(admin_tok),
            json={"exam_id": exam_id, "seed": 202688, "paper_count": 500, "run_async": False},
        )
        assert gen.status_code == 201, gen.text
        v1_req_id = gen.json()["release_request_id"]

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
            p_on = db.scalar(select(Paper).where(Paper.exam_id == exam_id, Paper.centre_id == c_online.id))
            assert p_on is not None
            p_on_id = p_on.id

        agent = SentinelAgentService(
            server_url="http://testserver",
            centre_id=c_online.id,
            device_uid="pending",
            device_code="FOR-CTR1-AGENT",
            watch_paths=[watch_dir],
            state_dir=state_dir,
            http_client=client,
        )
        enr = client.post(
            "/api/sentinel/devices",
            headers=_hdr(admin_tok),
            json={
                "centre_id": c_online.id,
                "device_code": "FOR-CTR1-AGENT",
                "hostname": "for-ctr1-host",
                "public_key_pem": agent.pub_pem,
            },
        )
        assert enr.status_code == 201, enr.text
        agent.device_uid = enr.json()["device_uid"]

        # 1. Ordinary warning_1 event MUST NOT automatically create a ForensicCase
        t_warn = datetime.now(timezone.utc) - timedelta(hours=2)
        agent.record_local_event(
            event_type="repeated_auth_failure",
            severity="medium",
            actor_identity="centre1",
            process_identity="ssh.exe",
            paper_id=p_on_id,
            paper_version=1,
            description="Single failed login warning",
            timestamp=t_warn,
        )
        assert agent.sync_pending_events()["accepted_count"] == 1
        assert (
            len(
                client.get("/api/forensics/cases", headers=_hdr(admin_tok)).json()
            )
            == 0
        )

        # 2. Confirmed compromise (offline-delayed event > 30m earlier) MUST auto-create ForensicCase
        #    AND Containment approval -> Regeneration adds evidence across Sentinel + Lockdown + Regeneration!
        t_comp = datetime.now(timezone.utc) - timedelta(minutes=45)
        agent.record_local_event(
            event_type="unauthorized_key_access",
            severity="critical",
            actor_identity="centre1",
            process_identity="dump.exe",
            paper_id=p_on_id,
            paper_version=1,
            description="Buffered offline key read prior to sync",
            timestamp=t_comp,
            metadata={"high_confidence_compromise": True},
        )
        sync_res = agent.sync_pending_events()
        assert sync_res["accepted_count"] == 1

        reqs = client.get(
            f"/api/sentinel/lockdown/requests?centre_id={c_online.id}",
            headers=_hdr(admin_tok),
        ).json()
        assert len(reqs) == 1
        assert (
            client.post(
                f"/api/sentinel/lockdown/requests/{reqs[0]['id']}/approve",
                headers=_hdr(admin_tok),
                json={
                    "approval_note": "Approve containment -> trigger Regeneration + Forensics evidence refresh",
                    "quarantine_device": True,
                    "quarantine_centre": False,
                },
            ).status_code
            == 200
        )

        cases = client.get("/api/forensics/cases", headers=_hdr(admin_tok)).json()
        assert len(cases) == 1
        fc = cases[0]
        case_id = fc["id"]
        inc_id = fc["incident_id"]
        assert fc["trigger_source"] in ("auto_compromise", "auto_containment")

        # 3. Duplicate primary case prevention (409) & authorized separate case creation
        dup_r = client.post(
            "/api/forensics/cases",
            headers=_hdr(admin_tok),
            json={
                "title": "Duplicate attempt",
                "description": "Should fail duplicate check",
                "incident_id": inc_id,
                "allow_multiple_for_incident": False,
            },
        )
        assert dup_r.status_code == 409
        sep_r = client.post(
            "/api/forensics/cases",
            headers=_hdr(admin_tok),
            json={
                "title": "Parallel Independent Forensics Check",
                "description": "Explicitly authorized separate investigation",
                "incident_id": inc_id,
                "allow_multiple_for_incident": True,
            },
        )
        assert sep_r.status_code == 201

        # 4. RBAC Enforcement:
        #    - Unassigned investigator denied (403)
        #    - Centre Admin, Student, Setter, Invigilator, Trustee denied (403)
        assert client.get(f"/api/forensics/cases/{case_id}", headers=_hdr(invst_tok)).status_code == 403
        for tok in (cadmin1_tok, stu1_tok, setter1_tok, invig1_tok, tr1_tok):
            assert client.get("/api/forensics/overview", headers=_hdr(tok)).status_code == 403
            assert client.get(f"/api/forensics/cases/{case_id}", headers=_hdr(tok)).status_code == 403
        # Centre Admin retains operational status on /api/centre/sentinel/status
        assert client.get("/api/centre/sentinel/status", headers=_hdr(cadmin1_tok)).status_code == 200

        # Assign investigator1 -> investigator1 now accesses assigned case cleanly,
        # but CANNOT perform admin-only governance (assign/close/finalize)
        asg_r = client.post(
            f"/api/forensics/cases/{case_id}/assign",
            headers=_hdr(admin_tok),
            json={"investigator_user_id": inv_user_id},
        )
        assert asg_r.status_code == 200
        assert (
            client.post(
                f"/api/forensics/cases/{case_id}/close",
                headers=_hdr(invst_tok),
                json={"closure_reason": "Unauthorized try", "final_findings_summary": "Should fail"},
            ).status_code
            == 403
        )

        # Collect fresh evidence as assigned investigator
        col_r = client.post(f"/api/forensics/cases/{case_id}/collect", headers=_hdr(invst_tok))
        assert col_r.status_code == 200
        detail = col_r.json()["case_detail"]
        ev_list = detail["evidence"]
        sources = {e["source_system"] for e in ev_list}
        assert "ghost_sentinel" in sources
        assert "ghost_lockdown" in sources
        assert "ghost_regeneration" in sources
        # Ensure zero plaintext keys / questions exposed in any snapshot
        serialized = str(ev_list)
        assert "BEGIN PRIVATE KEY" not in serialized

        # 5. Evidence inspection, separate versioned annotation, export, verify & custody chain
        ev0 = ev_list[0]
        ev0_id = ev0["id"]
        assert client.post(f"/api/forensics/cases/{case_id}/evidence/{ev0_id}/inspect", headers=_hdr(invst_tok)).status_code == 200
        ann_r = client.post(
            f"/api/forensics/cases/{case_id}/evidence/{ev0_id}/annotations",
            headers=_hdr(invst_tok),
            json={"content": "Verified buffered event sequence matches device boot window."},
        )
        assert ann_r.status_code == 201 and ann_r.json()["version_number"] == 1
        exp_r = client.post(
            f"/api/forensics/cases/{case_id}/evidence/{ev0_id}/export",
            headers=_hdr(invst_tok),
            json={"reason": "Courtroom verification export"},
        )
        assert exp_r.status_code == 200
        ver_r = client.post(
            f"/api/forensics/cases/{case_id}/evidence/{ev0_id}/verify",
            headers=_hdr(invst_tok),
        )
        assert ver_r.status_code == 200
        ver_body = ver_r.json()
        assert ver_body["evidence"]["integrity_status"] == "verified"
        assert ver_body["custody_chain_valid"] is True
        cust_events = ver_body["evidence"]["custody_events"]
        assert [c["action"] for c in cust_events][:5] == ["collected", "inspected", "annotated_ref", "exported", "verified"]

        # 6. Timeline ordering, delayed offline sync & gap handling, Correlation & Attribution
        tl = detail["timeline"]
        timestamps = [e["timestamp"] for e in tl["timeline"]]
        assert timestamps == sorted(timestamps)
        assert tl["delayed_offline_events"] >= 1
        corr_types = {c["relationship_type"] for c in detail["correlation"]["correlations"]}
        assert "directly_observed" in corr_types or "cryptographically_verified" in corr_types
        attr = detail["attribution"]
        assert attr["automated_guilt_determination"] is False
        assert any(len(a["missing_evidence"]) > 0 for a in attr["assessments"])

        # 7. Findings traceability: cannot verify without supporting evidence
        fnd_empty = client.post(
            f"/api/forensics/cases/{case_id}/findings",
            headers=_hdr(invst_tok),
            json={
                "category": "key_exposure",
                "title": "Unsupported draft",
                "description": "Missing evidence links",
                "supporting_evidence_ids": [],
                "contradicting_evidence_ids": [],
                "confidence_level": "insufficient_evidence",
                "investigation_notes": "None",
            },
        )
        assert fnd_empty.status_code == 201
        assert (
            client.patch(
                f"/api/forensics/cases/{case_id}/findings/{fnd_empty.json()['id']}/review",
                headers=_hdr(admin_tok),
                json={"review_status": "verified", "review_note": "Attempt unsupported verify"},
            ).status_code
            == 422
        )

        fnd_ok = client.post(
            f"/api/forensics/cases/{case_id}/findings",
            headers=_hdr(invst_tok),
            json={
                "category": "key_exposure",
                "title": "Confirmed key exfiltration attempt verified",
                "description": "Evidence demonstrates signed device key event prior to offline reconnection.",
                "supporting_evidence_ids": [ev0_id],
                "contradicting_evidence_ids": [],
                "confidence_level": "moderate",
                "investigation_notes": "Requires physical host inspection to identify console operator.",
            },
        )
        assert fnd_ok.status_code == 201
        # Investigator cannot mark finding verified; Super Admin can!
        assert (
            client.patch(
                f"/api/forensics/cases/{case_id}/findings/{fnd_ok.json()['id']}/review",
                headers=_hdr(invst_tok),
                json={"review_status": "verified", "review_note": "Investigator cannot self-verify"},
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/forensics/cases/{case_id}/findings/{fnd_ok.json()['id']}/review",
                headers=_hdr(admin_tok),
                json={"review_status": "verified", "review_note": "Approved against sealed evidence."},
            ).status_code
            == 200
        )

        # 8. Report generation, finalization immutability, versioning & PDF export
        rep1 = client.post(
            f"/api/forensics/cases/{case_id}/reports",
            headers=_hdr(invst_tok),
            json={
                "executive_summary": "Phase 4 investigation confirmed unauthorized key event with clean Phase 3 replacement.",
                "recommendations": ["Rotate centre keypair"],
            },
        )
        assert rep1.status_code == 201
        rep1_id = rep1.json()["id"]
        # Investigator cannot finalize
        assert client.post(f"/api/forensics/cases/{case_id}/reports/{rep1_id}/finalize", headers=_hdr(invst_tok)).status_code == 403
        fin_r = client.post(
            f"/api/forensics/cases/{case_id}/reports/{rep1_id}/finalize",
            headers=_hdr(admin_tok),
            json={"approval_note": "Signed off by Super Admin."},
        )
        assert fin_r.status_code == 200 and fin_r.json()["review_status"] == "finalized"
        # Re-finalizing or overwriting without amendment_reason is blocked (409)
        assert client.post(f"/api/forensics/cases/{case_id}/reports/{rep1_id}/finalize", headers=_hdr(admin_tok)).status_code == 409
        assert (
            client.post(
                f"/api/forensics/cases/{case_id}/reports",
                headers=_hdr(invst_tok),
                json={"executive_summary": "Silent overwrite should fail", "recommendations": []},
            ).status_code
            == 409
        )
        # Explicit amendment creates v2 & marks v1 superseded while preserving v1
        rep2 = client.post(
            f"/api/forensics/cases/{case_id}/reports",
            headers=_hdr(invst_tok),
            json={
                "executive_summary": "Amended findings after custodian review.",
                "recommendations": ["Complete OS auditd log archival"],
                "amendment_reason": "Add secondary OS audit trail caveat",
            },
        )
        assert rep2.status_code == 201 and rep2.json()["version_number"] == 2
        pdf_r = client.get(
            f"/api/forensics/cases/{case_id}/reports/{rep2.json()['id']}/pdf",
            headers=_hdr(invst_tok),
        )
        assert pdf_r.status_code == 200 and pdf_r.content.startswith(b"%PDF-1.4")

        # 9. Tamper detection test: corrupting ForensicEvidence snapshot triggers compromised detection
        with get_session_factory()() as db:
            tampered_ev = db.get(ForensicEvidence, ev0_id)
            assert tampered_ev is not None
            snap_copy = dict(tampered_ev.original_snapshot_json)
            snap_copy["tampered_field"] = "injected_by_attacker"
            tampered_ev.original_snapshot_json = snap_copy
            db.commit()

        ver_tamper = client.post(
            f"/api/forensics/cases/{case_id}/evidence/{ev0_id}/verify",
            headers=_hdr(invst_tok),
        )
        assert ver_tamper.status_code == 200
        assert ver_tamper.json()["content_hash_valid"] is False
        assert ver_tamper.json()["evidence"]["integrity_status"] == "compromised"

        # Close case + verify forensic audit trail completeness
        cls_r = client.post(
            f"/api/forensics/cases/{case_id}/close",
            headers=_hdr(admin_tok),
            json={
                "closure_reason": "Containment verified, replacement activated, forensic dossier complete.",
                "final_findings_summary": "Tamper test triggered post-finalization; documented cleanly.",
            },
        )
        assert cls_r.status_code == 200 and cls_r.json()["case"]["status"] == "closed"

        with get_session_factory()() as db:
            actions = set(
                db.scalars(
                    select(AuditLog.action).where(AuditLog.action.like("forensics_%"))
                ).all()
            )
            for expected_act in (
                "forensics_case_auto_created",
                "forensics_case_assigned",
                "forensics_evidence_collected",
                "forensics_evidence_inspected",
                "forensics_evidence_verified",
                "forensics_annotation_created",
                "forensics_evidence_exported",
                "forensics_finding_created",
                "forensics_finding_reviewed",
                "forensics_report_generated",
                "forensics_report_finalized",
                "forensics_case_closed",
            ):
                assert expected_act in actions, f"Missing audit log action: {expected_act}"
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)
