from __future__ import annotations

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
    ExamResultPublication,
    ExamSession,
    GenerationJob,
    GenerationOutbox,
    PackageAuditLog,
    Paper,
    PaperQuestion,
    Question,
    ReleaseCertificate,
    ReleaseRequest,
    ReleaseToken,
    StudentExamResult,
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
    db.commit()


def test_results_evaluation_publication_policy_and_student_isolation(
    client: TestClient, admin_client
) -> None:
    """
    Verify:
      1. Evaluation computes authoritative scores against actual PaperQuestion + Question keys.
      2. Results start UNPUBLISHED; student API hides scores & blocks detail with 403.
      3. RBAC blocks students from /api/results/* and blocks cross-student access with 403 + AuditLog.
      4. Controlled publication records publisher identity & rejects duplicate publish (409).
      5. Review policy 'scores_only' strips question_breakdown & correct_option from student detail.
      6. Audited post-publication correction updates policy to 'full_review' with AuditLog trail.
    """
    seed_r = admin_client.post("/api/factory/seed-benchmark?reset=false")
    assert seed_r.status_code == 200

    with get_session_factory()() as db:
        seed_dev_rbac_accounts(db)
        old = db.scalar(select(Exam).where(Exam.code == "GP-RES-TEST-01"))
        if old is not None:
            _cleanup_exam(db, old.id)

    admin_tok = _login(client, "superadmin", "GhostAdmin!2026")["access_token"]
    stu1_tok = _login(client, "student1", "GhostStudent!2026")["access_token"]
    stu2_tok = _login(client, "student2", "GhostStudent!2026")["access_token"]
    tr1_tok = _login(client, "trustee1", "GhostTrustee!2026")["access_token"]
    tr2_tok = _login(client, "trustee2", "GhostTrustee!2026")["access_token"]
    tr3_tok = _login(client, "trustee3", "GhostTrustee!2026")["access_token"]

    ex_resp = client.post(
        "/api/exams",
        headers=_hdr(admin_tok),
        json={
            "code": "GP-RES-TEST-01",
            "title": "Results Integration Verification Exam",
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

        gen = client.post(
            "/api/factory/generate",
            headers=_hdr(admin_tok),
            json={"exam_id": exam_id, "seed": 202688, "paper_count": 10, "run_async": False},
        )
        assert gen.status_code == 201, gen.text
        req_id = gen.json()["release_request_id"]
        assert req_id is not None

        ov1 = client.get("/api/student/overview", headers=_hdr(stu1_tok))
        assert ov1.status_code == 200
        assign1_id = ov1.json()["assignment"]["assignment_id"]

        # Open session window, obtain 3 trustee approvals, authorize release
        with get_session_factory()() as db:
            row = db.get(ExaminationAssignment, assign1_id)
            assert row is not None
            sess = db.get(ExamSession, row.session_id)
            assert sess is not None
            now_utc = datetime.now(timezone.utc)
            sess.scheduled_start = now_utc - timedelta(minutes=5)
            sess.scheduled_end = now_utc + timedelta(minutes=175)
            db.commit()

        assert client.post(f"/api/trustee/requests/{req_id}/verify-integrity", headers=_hdr(tr1_tok)).status_code == 200
        for t_tok in (tr1_tok, tr2_tok, tr3_tok):
            ap = client.post(
                f"/api/trustee/requests/{req_id}/approve",
                json={"confirm_verification": True},
                headers=_hdr(t_tok),
            )
            assert ap.status_code == 200, ap.text
        assert client.post(f"/api/release/requests/{req_id}/authorize", headers=_hdr(admin_tok)).status_code == 200

        # Student1 starts, checks /api/student/exam never leaks correct_option, submits controlled answers
        assert client.post("/api/student/exam/start", headers=_hdr(stu1_tok)).status_code == 200
        exam_payload_r = client.get("/api/student/exam", headers=_hdr(stu1_tok))
        assert exam_payload_r.status_code == 200
        assert "correct_option" not in json.dumps(exam_payload_r.json())

        # Determine exact answer keys on student1's assigned paper to craft known score:
        # 5 correct, 3 incorrect, 82 unanswered -> expected 5 / 90 marks
        with get_session_factory()() as db:
            a1 = db.get(ExaminationAssignment, assign1_id)
            assert a1 is not None and a1.paper_id is not None
            pq_rows = db.execute(
                select(PaperQuestion, Question)
                .join(Question, PaperQuestion.question_id == Question.id)
                .where(PaperQuestion.paper_id == a1.paper_id)
                .order_by(PaperQuestion.position.asc())
            ).all()
            assert len(pq_rows) == 90

        crafted_responses: dict[str, str] = {}
        options = ("A", "B", "C", "D")
        for idx, (pq, q) in enumerate(pq_rows[:8]):
            if idx < 5:
                crafted_responses[str(pq.position)] = q.correct_option
            else:
                wrong = next(opt for opt in options if opt != q.correct_option)
                crafted_responses[str(pq.position)] = wrong

        sub_r = client.post(
            "/api/student/exam/submit",
            json={"responses": crafted_responses},
            headers=_hdr(stu1_tok),
        )
        assert sub_r.status_code == 200, sub_r.text

        # RBAC check: student cannot access Super Admin results endpoints
        assert client.get(f"/api/results/overview?exam_id={exam_id}", headers=_hdr(stu1_tok)).status_code == 403
        assert (
            client.post("/api/results/evaluate", json={"exam_id": exam_id}, headers=_hdr(stu1_tok)).status_code
            == 403
        )

        # Evaluate submissions (must NOT auto-publish)
        ev_r = client.post(
            "/api/results/evaluate",
            json={"exam_id": exam_id, "re_evaluate": False},
            headers=_hdr(admin_tok),
        )
        assert ev_r.status_code == 200, ev_r.text
        ev_data = ev_r.json()
        assert ev_data["evaluated_now"] >= 1
        assert ev_data["publication_status"] == "unpublished"

        # Verify Super Admin overview & student report match exact backend score (5 / 90)
        adm_ov = client.get(f"/api/results/overview?exam_id={exam_id}", headers=_hdr(admin_tok)).json()["overview"]
        assert adm_ov["evaluated_count"] >= 1
        assert adm_ov["publication_status"] == "unpublished"
        assert adm_ov["grading_configured"] is False
        assert adm_ov["pass_count"] is None

        adm_rep = client.get(f"/api/results/students/{assign1_id}", headers=_hdr(admin_tok)).json()
        assert adm_rep["marks_obtained"] == 5
        assert adm_rep["maximum_marks"] == 90
        assert adm_rep["correct_count"] == 5
        assert adm_rep["incorrect_count"] == 3
        assert adm_rep["unanswered_count"] == 82
        assert len(adm_rep["topic_breakdown"]) == 10
        assert len(adm_rep["question_breakdown"]) == 90

        # Before publication: student sees pending_publication without scores, detail returns 403
        stu_list_pre = client.get("/api/student/results", headers=_hdr(stu1_tok))
        assert stu_list_pre.status_code == 200
        match_pre = next(it for it in stu_list_pre.json()["items"] if it["assignment_id"] == assign1_id)
        assert match_pre["is_published"] is False
        assert match_pre["availability_status"] == "pending_publication"
        assert "marks_obtained" not in match_pre
        assert client.get(f"/api/student/results/{assign1_id}", headers=_hdr(stu1_tok)).status_code == 403

        # Publish with review_policy='scores_only'
        pub_r = client.post(
            "/api/results/publish",
            json={"exam_id": exam_id, "review_policy": "scores_only"},
            headers=_hdr(admin_tok),
        )
        assert pub_r.status_code == 200, pub_r.text
        assert pub_r.json()["publication_status"] == "published"
        assert pub_r.json()["published_by_username"] == "superadmin"

        # Duplicate publication must be blocked (409)
        dup_pub = client.post(
            "/api/results/publish",
            json={"exam_id": exam_id, "review_policy": "full_review"},
            headers=_hdr(admin_tok),
        )
        assert dup_pub.status_code == 409

        # Cross-student isolation check: student2 MUST NOT view student1's published report
        cross_r = client.get(f"/api/student/results/{assign1_id}", headers=_hdr(stu2_tok))
        assert cross_r.status_code == 403
        with get_session_factory()() as db:
            deny_log = db.scalar(
                select(AuditLog)
                .where(
                    AuditLog.action == "student_cross_candidate_result_denied",
                    AuditLog.resource_id == str(assign1_id),
                )
                .order_by(AuditLog.id.desc())
            )
            assert deny_log is not None

        # Published with scores_only -> student1 sees marks & topics, NO question_breakdown / answer keys
        stu_det_scores_only = client.get(f"/api/student/results/{assign1_id}", headers=_hdr(stu1_tok))
        assert stu_det_scores_only.status_code == 200, stu_det_scores_only.text
        d_so = stu_det_scores_only.json()
        assert d_so["marks_obtained"] == 5
        assert d_so["correct_count"] == 5
        assert d_so["review_policy"] == "scores_only"
        assert len(d_so["topic_breakdown"]) == 10
        assert d_so["question_breakdown"] == []
        assert "correct_option" not in json.dumps(d_so)

        # Audited post-publication correction enabling full_review
        corr_r = client.post(
            "/api/results/correct",
            json={
                "exam_id": exam_id,
                "reason": "Academic board approved full candidate question-key review window",
                "review_policy": "full_review",
                "assignment_id": assign1_id,
            },
            headers=_hdr(admin_tok),
        )
        assert corr_r.status_code == 200, corr_r.text
        assert corr_r.json()["re_evaluated_count"] == 1
        assert corr_r.json()["review_policy"] == "full_review"

        stu_det_full = client.get(f"/api/student/results/{assign1_id}", headers=_hdr(stu1_tok)).json()
        assert stu_det_full["review_policy"] == "full_review"
        assert len(stu_det_full["question_breakdown"]) == 90
        assert stu_det_full["question_breakdown"][0]["correct_option"] in ("A", "B", "C", "D")
        assert stu_det_full["evaluation_status"] == "re_evaluated"
    finally:
        with get_session_factory()() as db:
            _cleanup_exam(db, exam_id)
