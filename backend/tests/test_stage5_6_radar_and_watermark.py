from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
import numpy as np
from sqlalchemy import delete, select

from app.database import get_session_factory
from app.main import app
from app.models import (
    Centre,
    EvidenceCustodyEvent,
    Exam,
    ExaminationAssignment,
    ExamSession,
    ForensicCase,
    ForensicEvidence,
    GenerationJob,
    Paper,
    PaperQuestion,
    Question,
    QuestionExposureEvent,
    RadarSighting,
    Role,
    SecurityIncident,
    Student,
    User,
    WatermarkSessionToken,
)
from app.services.exposure_ledger import record_question_exposure_transition
from app.services.ghost_radar import review_radar_sighting, scan_mock_public_channels
from app.services.rbac_service import hash_password, seed_dev_rbac_accounts
from app.services.screen_watermark import (
    _decode_png_to_gray,
    _encode_gray_png,
    decode_screenshot_watermark,
    issue_or_get_session_watermark,
    render_watermarked_test_png,
)


def _login(client: TestClient, username: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"identifier": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _hdr(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


def test_stage5_6_radar_and_screen_watermark_robustness() -> None:
    SessionFactory = get_session_factory()
    exam_id: int | None = None
    case_id: int | None = None
    student_ids: list[int] = []
    user_ids: list[int] = []

    try:
        with SessionFactory() as db:
            seed_dev_rbac_accounts(db)
            ctr = db.scalar(select(Centre).where(Centre.is_active.is_(True)).order_by(Centre.id.asc()).limit(1))
            q_sample = list(
                db.scalars(select(Question).where(Question.status == "active").order_by(Question.id.asc()).limit(4)).all()
            )
            student_role = db.scalar(select(Role).where(Role.code == "STUDENT"))
            assert ctr is not None and len(q_sample) >= 3 and student_role is not None

            suffix = uuid.uuid4().hex[:6].upper()
            exam = Exam(
                code=f"GP-RW56-{suffix}",
                title="Stage 5 & 6 Radar + Watermark Exam",
                total_questions=3,
                questions_per_topic=3,
                max_per_setter=3,
                total_marks=3,
                target_easy=0,
                target_medium=3,
                target_hard=0,
                status="completed",
            )
            db.add(exam)
            db.flush()
            exam_id = exam.id

            job = GenerationJob(exam_id=exam.id, status="completed", requested_papers=1, generated_papers=1)
            db.add(job)
            db.flush()
            paper = Paper(
                paper_code=f"PP-RW56-{suffix}",
                exam_id=exam.id,
                centre_id=ctr.id,
                job_id=job.id,
                question_set_hash=uuid.uuid4().hex * 2,
                total_questions=3,
                total_marks=3,
                easy_count=0,
                medium_count=3,
                hard_count=0,
                max_setter_count=3,
                distinct_setters=1,
                lifecycle_status="RELEASED",
                current_version=1,
            )
            db.add(paper)
            db.flush()
            for pos, q in enumerate(q_sample[:3], start=1):
                db.add(PaperQuestion(paper_id=paper.id, question_id=q.id, position=pos, marks=1))

            from datetime import datetime, timedelta, timezone

            now_utc = datetime.now(timezone.utc)
            sess = ExamSession(
                session_code=f"SES-RW56-{suffix}",
                exam_id=exam.id,
                centre_id=ctr.id,
                paper_id=paper.id,
                title="Stage 6 Session",
                status="live",
                scheduled_start=now_utc - timedelta(minutes=10),
                scheduled_end=now_utc + timedelta(hours=2),
                duration_minutes=120,
            )
            db.add(sess)
            db.flush()

            email = f"stu_wm_{suffix}@ghostpaper.local"
            u = User(
                username=f"stu_wm_{suffix}",
                email=email,
                full_name="Watermark Test Student",
                role_id=student_role.id,
                role_code="STUDENT",
                centre_id=ctr.id,
                password_hash=hash_password("TestPass!2026"),
                status="active",
            )
            db.add(u)
            db.flush()
            user_ids.append(u.id)
            st = Student(
                user_id=u.id,
                centre_id=ctr.id,
                candidate_code=f"CAN-WM-{suffix}",
                roll_number=f"R-WM-{suffix}",
                full_name="Watermark Test Student",
                email=email,
            )
            db.add(st)
            db.flush()
            student_ids.append(st.id)
            assign = ExaminationAssignment(
                exam_id=exam.id,
                session_id=sess.id,
                centre_id=ctr.id,
                student_id=st.id,
                paper_id=paper.id,
                seat_number="SEAT-42B",
                submission_status="in_progress",
                started_at=now_utc,
            )
            db.add(assign)
            db.flush()

            fcase = ForensicCase(
                case_uid=str(uuid.uuid4()),
                case_code=f"FC-WM-{suffix}",
                exam_id=exam.id,
                centre_id=ctr.id,
                title="Watermark Screenshot Attribution Case",
                description="Trace leaked student exam screenshot",
                severity="high",
                status="open",
            )
            db.add(fcase)
            db.commit()
            case_id = fcase.id

            # --- STAGE 5 TESTS: GHOST RADAR ---
            scan_1 = scan_mock_public_channels(
                db,
                exam_id=exam.id,
                inject_real_question_sample=True,
                actor_username="investigator1",
            )
            assert len(scan_1) == 2
            leak_item = next(s for s in scan_1 if len(s["matched_question_ids"]) >= 1)
            assert leak_item["is_mock_source"] is True
            assert leak_item["exposure_updated"] is True

            # Deduplication check on repeat scan of exact same feed
            scan_2 = scan_mock_public_channels(
                db,
                exam_id=exam.id,
                inject_real_question_sample=True,
                actor_username="investigator1",
            )
            dup_leak = next(s for s in scan_2 if s["sighting_code"] == leak_item["sighting_code"])
            assert dup_leak["deduplicated"] is True
            assert dup_leak["sighting_count"] == 2

            # Confirm leak transitions matched questions to RETIRED cleanly (then restore)
            confirmed = review_radar_sighting(
                db,
                sighting_id=leak_item["id"],
                decision="confirmed_leak",
                note="Confirmed leak sample for Stage 5 verification",
                reviewer_username="investigator1",
            )
            assert confirmed["review_status"] == "confirmed_leak"
            for qid in leak_item["matched_question_ids"]:
                assert db.get(Question, qid).exposure_state == "RETIRED"
                record_question_exposure_transition(
                    db,
                    question_id=qid,
                    new_state="ACTIVE",
                    source_system="manual_admin",
                    reason="Stage 5 test cleanup restoration",
                    actor_username="pytest-cleanup",
                    commit=False,
                )
            db.commit()

            # --- STAGE 6 TESTS: PER-STUDENT WATERMARK & ROBUSTNESS ---
            wm = issue_or_get_session_watermark(db, assignment=assign, paper=paper)
            assert len(wm["tile_grid"]) == 24
            full_png = render_watermarked_test_png(wm["payload_hex"], width=384, height=384, modulation_strength=20)

            # 6a. Exact PNG decode + ForensicCase attachment preserving original SHA-256
            res_exact = decode_screenshot_watermark(
                db,
                image_bytes=full_png,
                attach_case_id=case_id,
                actor_username="investigator1",
            )
            assert res_exact["decoded"] is True
            assert res_exact["student_id"] == st.id
            assert res_exact["seat_number"] == "SEAT-42B"
            assert res_exact["centre_id"] == ctr.id
            assert res_exact["forensic_evidence_code"] is not None

            # 6b. Crop robustness: crop 45% of screenshot from non-zero offset (e.g. rows 70..310, cols 55..295)
            gray_full = _decode_png_to_gray(full_png)
            cropped = gray_full[70:310, 55:295].astype(np.uint8)
            cropped_png = _encode_gray_png(cropped)
            res_crop = decode_screenshot_watermark(db, image_bytes=cropped_png)
            assert res_crop["decoded"] is True
            assert res_crop["assignment_id"] == assign.id

            # 6c. Quantization / noise robustness (simulates re-compression & phone camera noise)
            rng = np.random.default_rng(77)
            noisy = np.clip(gray_full + rng.normal(0.0, 4.0, size=gray_full.shape), 0, 255)
            quantized = np.clip(np.round(noisy / 4.0) * 4.0, 0, 255).astype(np.uint8)
            res_noisy = decode_screenshot_watermark(db, image_bytes=_encode_gray_png(quantized))
            assert res_noisy["decoded"] is True
            assert res_noisy["assignment_id"] == assign.id

            # 6d. Resize robustness (downscale 384x384 -> 288x288 = 0.75x nearest/bilinear sampling)
            new_h = int(round(gray_full.shape[0] * 0.75))
            new_w = int(round(gray_full.shape[1] * 0.75))
            ys_r = np.linspace(0, gray_full.shape[0] - 1, new_h).astype(int)
            xs_r = np.linspace(0, gray_full.shape[1] - 1, new_w).astype(int)
            resized = gray_full[np.ix_(ys_r, xs_r)].astype(np.uint8)
            res_resize = decode_screenshot_watermark(db, image_bytes=_encode_gray_png(resized))
            assert res_resize["decoded"] is True
            assert res_resize["assignment_id"] == assign.id

            # 6d. Forged payload rejected via HMAC check
            forged_hex = ("ff" * 16)
            res_forged = decode_screenshot_watermark(db, payload_hex_override=forged_hex)
            assert res_forged["decoded"] is False

            # 6e. API + RBAC verification
            client = TestClient(app)
            inv_tok = _login(client, "investigator1", "GhostForensics!2026")
            stu_tok = _login(client, "student1", "GhostStudent!2026")
            assert client.get("/api/radar/capability", headers=_hdr(inv_tok)).status_code == 200
            assert client.get("/api/radar/capability", headers=_hdr(stu_tok)).status_code == 403
            up_wm = client.post(
                "/api/watermark/decode-upload",
                headers=_hdr(inv_tok),
                files={"file": ("crop.png", cropped_png, "image/png")},
            )
            assert up_wm.status_code == 200
            assert up_wm.json()["decoded"] is True
            assert up_wm.json()["student_id"] == st.id

    finally:
        with SessionFactory() as db_clean:
            if case_id is not None:
                db_clean.execute(delete(EvidenceCustodyEvent).where(EvidenceCustodyEvent.case_id == case_id))
                db_clean.execute(delete(ForensicEvidence).where(ForensicEvidence.case_id == case_id))
                db_clean.execute(delete(ForensicCase).where(ForensicCase.id == case_id))
            if exam_id is not None:
                db_clean.execute(delete(QuestionExposureEvent).where(QuestionExposureEvent.exam_id == exam_id))
                db_clean.execute(delete(WatermarkSessionToken).where(WatermarkSessionToken.exam_id == exam_id))
                db_clean.execute(delete(RadarSighting).where(RadarSighting.exam_id == exam_id))
                db_clean.execute(delete(SecurityIncident).where(SecurityIncident.exam_id == exam_id))
                db_clean.execute(delete(ExaminationAssignment).where(ExaminationAssignment.exam_id == exam_id))
                db_clean.execute(delete(ExamSession).where(ExamSession.exam_id == exam_id))
                p_ids = list(db_clean.scalars(select(Paper.id).where(Paper.exam_id == exam_id)).all())
                if p_ids:
                    db_clean.execute(delete(PaperQuestion).where(PaperQuestion.paper_id.in_(p_ids)))
                    db_clean.execute(delete(Paper).where(Paper.id.in_(p_ids)))
                db_clean.execute(delete(GenerationJob).where(GenerationJob.exam_id == exam_id))
                db_clean.execute(delete(Exam).where(Exam.id == exam_id))
            if student_ids:
                db_clean.execute(delete(Student).where(Student.id.in_(student_ids)))
            if user_ids:
                db_clean.execute(delete(User).where(User.id.in_(user_ids)))
            db_clean.commit()
