from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.database import get_session_factory
from app.models import (
    AssignmentRegistry,
    AssignmentRegistryCommitment,
    AssignmentRegistryLeaf,
    AuditLog,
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
    TrusteeApproval,
    TrusteeRejection,
)
from app.services.rbac_service import seed_dev_rbac_accounts


def _login(client: TestClient, username: str, password: str) -> dict:
    res = client.post("/api/auth/login", json={"identifier": username, "password": password})
    assert res.status_code == 200, f"Login failed for {username}: {res.text}"
    return res.json()


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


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


def test_student_examination_authorization_timer_concurrency_and_expiry(
    client: TestClient, admin_client
) -> None:
    """
    Verify all required student examination authorization and timer guarantees:
      1. Before authorization: no questions, no timer, can_start=False, safe metadata only
      2. Direct question / start / save / submit APIs rejected with 403 before authorization
      3. AUTHORIZED but before scheduled_start: questions remain hidden, can_start=False
      4. READY (authorized + window open): Start available, questions still 403, timer not running
      5. Start Examination: server records started_at & expires_at, exact 120-min countdown begins
      6. Refresh preserves exact server deadline (does not reset to 7200s)
      7. Closing / logging back in restores remaining time and saved responses
      8. Two simultaneous /start requests: only one succeeds (200), duplicate gets 409
      9. Expired attempt: server finalizes EXPIRED, locks save/submit with 409, logs audit event
    """
    seed_r = admin_client.post("/api/factory/seed-benchmark?reset=false")
    assert seed_r.status_code == 200

    with get_session_factory()() as db:
        seed_dev_rbac_accounts(db)
        old = db.scalar(select(Exam).where(Exam.code == "GP-STU-LC-01"))
        if old is not None:
            _cleanup_exam(db, old.id)

    admin_tok = _login(client, "superadmin", "GhostAdmin!2026")["access_token"]
    stu1_tok = _login(client, "student1", "GhostStudent!2026")["access_token"]
    tr1_tok = _login(client, "trustee1", "GhostTrustee!2026")["access_token"]
    tr2_tok = _login(client, "trustee2", "GhostTrustee!2026")["access_token"]
    tr3_tok = _login(client, "trustee3", "GhostTrustee!2026")["access_token"]

    ex_resp = client.post(
        "/api/exams",
        headers=_hdr(admin_tok),
        json={
            "code": "GP-STU-LC-01",
            "title": "Student Lifecycle & Timer Exam",
            "total_questions": 90,
            "questions_per_topic": 9,
            "max_per_setter": 6,
            "marks_per_question": 1,
            "total_marks": 90,
            "target_centres": 10,
            "target_easy": 27,
            "target_medium": 45,
            "target_hard": 18,
            "difficulty_tolerance": 0,
        },
    )
    assert ex_resp.status_code == 201, ex_resp.text
    exam_id = ex_resp.json()["id"]

    try:
        assert client.post("/api/release/trustees/bootstrap", headers=_hdr(admin_tok)).status_code == 200

        # Generate 10-centre papers with auto_integrate=True -> AWAITING_AUTHORIZATION
        gen = client.post(
            "/api/factory/generate",
            headers=_hdr(admin_tok),
            json={"exam_id": exam_id, "seed": 202677, "paper_count": 10, "run_async": False},
        )
        assert gen.status_code == 201, gen.text
        req_id = gen.json()["release_request_id"]
        assert req_id is not None

        # Scenario 1: Before authorization -> overview hides questions, timer, answered_count, can_start
        ov1 = client.get("/api/student/overview", headers=_hdr(stu1_tok))
        assert ov1.status_code == 200, ov1.text
        asg1 = ov1.json()["assignment"]
        assert asg1["exam_state"] == "AWAITING_AUTHORIZATION"
        assert asg1["can_start"] is False
        assert asg1["remaining_seconds"] is None
        assert "answered_count" not in asg1
        assert asg1["availability_title"] == "Examination Not Yet Available"
        assert "questions" not in asg1
        assert "total_questions" not in asg1
        assert "stem" not in json.dumps(ov1.json())
        assign_id = asg1["assignment_id"]

        # Scenario 2: Direct API calls to question/start/save/submit before authorization fail (403)
        assert client.get("/api/student/exam", headers=_hdr(stu1_tok)).status_code == 403
        assert client.post("/api/student/exam/start", headers=_hdr(stu1_tok)).status_code == 403
        assert (
            client.post("/api/student/exam/save", json={"responses": {"1": "A"}}, headers=_hdr(stu1_tok)).status_code
            == 403
        )
        assert (
            client.post("/api/student/exam/submit", json={"responses": {"1": "A"}}, headers=_hdr(stu1_tok)).status_code
            == 403
        )

        # Shift session scheduled_start 30 minutes into the future BEFORE authorization completes
        with get_session_factory()() as db:
            row = db.get(ExaminationAssignment, assign_id)
            assert row is not None
            sess = db.get(ExamSession, row.session_id)
            assert sess is not None
            now_utc = datetime.now(timezone.utc)
            sess.scheduled_start = now_utc + timedelta(minutes=30)
            sess.scheduled_end = now_utc + timedelta(minutes=180)
            db.commit()

        # Approve via 3 trustees & authorize release
        assert (
            client.post(f"/api/trustee/requests/{req_id}/verify-integrity", headers=_hdr(tr1_tok)).status_code
            == 200
        )
        for t_tok in (tr1_tok, tr2_tok, tr3_tok):
            ap = client.post(
                f"/api/trustee/requests/{req_id}/approve",
                json={"confirm_verification": True},
                headers=_hdr(t_tok),
            )
            assert ap.status_code == 200, ap.text
        assert client.post(f"/api/release/requests/{req_id}/authorize", headers=_hdr(admin_tok)).status_code == 200

        # Scenario 3: Examination is AUTHORIZED, but scheduled_start is in future -> still hidden & cannot start
        ov2 = client.get("/api/student/overview", headers=_hdr(stu1_tok)).json()["assignment"]
        assert ov2["exam_state"] == "AUTHORIZED"
        assert ov2["can_start"] is False
        assert ov2["remaining_seconds"] is None
        assert client.get("/api/student/exam", headers=_hdr(stu1_tok)).status_code == 403
        assert client.post("/api/student/exam/start", headers=_hdr(stu1_tok)).status_code == 403

        # Open scheduled start window -> READY state
        with get_session_factory()() as db:
            row = db.get(ExaminationAssignment, assign_id)
            assert row is not None
            sess = db.get(ExamSession, row.session_id)
            assert sess is not None
            sess.scheduled_start = datetime.now(timezone.utc) - timedelta(seconds=10)
            db.commit()

        # Scenario 4: READY -> Start becomes available, but questions still blocked and timer NOT running
        ov3 = client.get("/api/student/overview", headers=_hdr(stu1_tok)).json()["assignment"]
        assert ov3["exam_state"] == "READY"
        assert ov3["can_start"] is True
        assert ov3["remaining_seconds"] is None
        assert client.get("/api/student/exam", headers=_hdr(stu1_tok)).status_code == 403

        # Scenario 5 & 8: Concurrent simultaneous Start requests -> atomic transaction allows strictly ONE 200 and ONE 409
        def _hit_start() -> int:
            return client.post("/api/student/exam/start", headers=_hdr(stu1_tok)).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_hit_start)
            f2 = pool.submit(_hit_start)
            codes = sorted([f1.result(), f2.result()])
        assert codes == [200, 409], f"Expected atomic [200, 409], got {codes}"

        # Also a subsequent /start must fail with 409
        assert client.post("/api/student/exam/start", headers=_hdr(stu1_tok)).status_code == 409

        # Questions now accessible in IN_PROGRESS with full 120-min (7200s) server-authoritative countdown
        ex_inprog = client.get("/api/student/exam", headers=_hdr(stu1_tok))
        assert ex_inprog.status_code == 200, ex_inprog.text
        ex_json = ex_inprog.json()
        assert ex_json["exam_state"] == "IN_PROGRESS"
        assert ex_json["duration_minutes"] == 120
        assert 7190 <= ex_json["remaining_seconds"] <= 7200
        assert len(ex_json["questions"]) == 90
        assert "correct_option" not in json.dumps(ex_json)

        # Save an answer
        save1 = client.post(
            "/api/student/exam/save",
            json={"responses": {"1": "B", "5": "D"}},
            headers=_hdr(stu1_tok),
        )
        assert save1.status_code == 200
        assert save1.json()["answered_count"] == 2

        # Scenario 6: Simulate 600s elapsed since started_at -> refresh returns ~6600s, does NOT reset to 7200s
        with get_session_factory()() as db:
            row = db.get(ExaminationAssignment, assign_id)
            assert row is not None and row.started_at is not None and row.expires_at is not None
            row.started_at = row.started_at - timedelta(seconds=600)
            row.expires_at = row.expires_at - timedelta(seconds=600)
            db.commit()

        refreshed = client.get("/api/student/exam", headers=_hdr(stu1_tok)).json()
        assert 6585 <= refreshed["remaining_seconds"] <= 6605

        # Scenario 7: Close / logout and reopen session -> restores timer & saved responses
        assert client.post("/api/auth/logout", headers=_hdr(stu1_tok)).status_code == 200
        stu1_relogin = _login(client, "student1", "GhostStudent!2026")["access_token"]
        reopened = client.get("/api/student/exam", headers=_hdr(stu1_relogin)).json()
        assert reopened["exam_state"] == "IN_PROGRESS"
        assert 6580 <= reopened["remaining_seconds"] <= 6605
        assert reopened["responses"] == {"1": "B", "5": "D"}

        # Scenario 9: Expire server deadline -> automatic EXPIRED transition locks saves & submits
        with get_session_factory()() as db:
            row = db.get(ExaminationAssignment, assign_id)
            assert row is not None
            row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
            db.commit()

        expired_exam = client.get("/api/student/exam", headers=_hdr(stu1_relogin))
        assert expired_exam.status_code == 200
        assert expired_exam.json()["exam_state"] == "EXPIRED"
        assert expired_exam.json()["submission_status"] == "expired"
        assert expired_exam.json()["questions"] == []

        assert (
            client.post(
                "/api/student/exam/save",
                json={"responses": {"2": "A"}},
                headers=_hdr(stu1_relogin),
            ).status_code
            == 409
        )
        assert (
            client.post(
                "/api/student/exam/submit",
                json={"responses": {"2": "A"}},
                headers=_hdr(stu1_relogin),
            ).status_code
            == 409
        )

        # Verify AuditLog recorded start, duplicate start denial, and expiry
        with get_session_factory()() as db:
            audit_actions = set(
                db.scalars(
                    select(AuditLog.action).where(AuditLog.resource_id == str(assign_id))
                ).all()
            )
            assert "student_exam_started" in audit_actions
            assert "student_duplicate_start_blocked" in audit_actions
            assert "student_exam_expired" in audit_actions
    finally:
        with get_session_factory()() as db:
            _cleanup_exam(db, exam_id)
