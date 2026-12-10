from __future__ import annotations

from datetime import datetime, timedelta, timezone
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.database import get_session_factory
from app.main import app
from app.models import (
    Centre,
    Exam,
    ExaminationAssignment,
    ExamSession,
    GenerationJob,
    Paper,
    PaperQuestion,
    PaperVersion,
    PulseAnalysisRun,
    PulseFinding,
    Question,
    Role,
    SecurityIncident,
    Setter,
    Student,
    Topic,
    User,
)
from app.services.ghost_pulse import review_pulse_finding, run_ghost_pulse_analysis
from app.services.rbac_service import hash_password, seed_dev_rbac_accounts


def _login(client: TestClient, username: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"identifier": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _hdr(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


def _cleanup_stage3(db, exam_id: int | None, student_ids: list[int], user_ids: list[int]) -> None:
    if exam_id is not None:
        db.execute(delete(PulseFinding).where(PulseFinding.exam_id == exam_id))
        db.execute(delete(PulseAnalysisRun).where(PulseAnalysisRun.exam_id == exam_id))
        db.execute(delete(SecurityIncident).where(SecurityIncident.exam_id == exam_id))
        db.execute(delete(ExaminationAssignment).where(ExaminationAssignment.exam_id == exam_id))
        db.execute(delete(ExamSession).where(ExamSession.exam_id == exam_id))
        db.execute(delete(PaperVersion).where(PaperVersion.exam_id == exam_id))
        p_ids = list(db.scalars(select(Paper.id).where(Paper.exam_id == exam_id)).all())
        if p_ids:
            db.execute(delete(PaperQuestion).where(PaperQuestion.paper_id.in_(p_ids)))
            db.execute(delete(Paper).where(Paper.id.in_(p_ids)))
        db.execute(delete(GenerationJob).where(GenerationJob.exam_id == exam_id))
        db.execute(delete(Exam).where(Exam.id == exam_id))
    if student_ids:
        db.execute(delete(Student).where(Student.id.in_(student_ids)))
    if user_ids:
        db.execute(delete(User).where(User.id.in_(user_ids)))
    db.commit()


def test_stage3_ghost_pulse_calibration_collusion_and_false_positive_scenarios() -> None:
    """
    Critical Stage 3 False-Positive + Leak Detection Verification (Scenarios A-E):
      - Scenario A: Honest genius / high-ability student (consistent across easy+hard) MUST NOT be flagged
      - Scenario B: Fast careless guesser (fast AND mostly wrong) MUST NOT trigger key-memorization flag
      - Scenario C: Strong cohort at clean centre taking normal/slightly easier paper MUST NOT trigger centre flag
      - Scenario D: Two independent high performers sharing 1-2 hard distractors MUST NOT trigger collusion flag
      - Scenario E: Insufficient submission count (<3) returns insufficient_data cleanly without fake flags
      - True Positive: Compromised centre with fast accurate key memorization AND clustered identical wrong answers IS flagged advisories only!
    """
    SessionFactory = get_session_factory()
    exam_id: int | None = None
    insufficient_exam_id: int | None = None
    student_ids: list[int] = []
    user_ids: list[int] = []

    try:
        with SessionFactory() as db:
            seed_dev_rbac_accounts(db)
            centres = list(
                db.scalars(select(Centre).where(Centre.is_active.is_(True)).order_by(Centre.id.asc()).limit(3)).all()
            )
            assert len(centres) == 3
            c_clean_honest, c_normal, c_compromised = centres

            easy_qs = list(db.scalars(select(Question).where(Question.difficulty == "easy", Question.status == "active").limit(6)).all())
            med_qs = list(db.scalars(select(Question).where(Question.difficulty == "medium", Question.status == "active").limit(6)).all())
            hard_qs = list(db.scalars(select(Question).where(Question.difficulty == "hard", Question.status == "active").limit(6)).all())
            assert len(easy_qs) >= 6 and len(med_qs) >= 6 and len(hard_qs) >= 6
            exam_qs = easy_qs + med_qs + hard_qs  # 18 questions (pos 1..6 easy, 7..12 med, 13..18 hard)

            suffix = uuid.uuid4().hex[:6].upper()

            # Scenario E: Insufficient submissions (<3) returns status='insufficient_data' cleanly
            ex_small = Exam(
                code=f"GP-PLS-SMALL-{suffix}",
                title="Pulse Insufficient Data Exam",
                total_questions=18,
                questions_per_topic=18,
                max_per_setter=18,
                total_marks=18,
                target_easy=6,
                target_medium=6,
                target_hard=6,
                status="completed",
            )
            db.add(ex_small)
            db.commit()
            insufficient_exam_id = ex_small.id
            small_res = run_ghost_pulse_analysis(db, exam_id=ex_small.id, create_advisory_incidents=False)
            assert small_res["status"] == "insufficient_data"
            assert small_res["flagged_centres_count"] == 0
            assert len(small_res["findings"]) == 0

            # Full Stage 3 exam setup
            exam = Exam(
                code=f"GP-PLS-{suffix}",
                title="Pulse Statistical Integrity Exam",
                total_questions=18,
                questions_per_topic=18,
                max_per_setter=18,
                total_marks=18,
                target_easy=6,
                target_medium=6,
                target_hard=6,
                status="completed",
            )
            db.add(exam)
            db.flush()
            exam_id = exam.id

            job = GenerationJob(exam_id=exam.id, status="completed", requested_papers=3, generated_papers=3)
            db.add(job)
            db.flush()
            exam.active_job_id = job.id

            sessions_by_ctr: dict[int, ExamSession] = {}
            papers_by_ctr: dict[int, Paper] = {}
            for idx, ctr in enumerate([c_clean_honest, c_normal, c_compromised], start=1):
                p = Paper(
                    paper_code=f"PP-PLS-{suffix}-{idx}",
                    exam_id=exam.id,
                    centre_id=ctr.id,
                    job_id=job.id,
                    question_set_hash=f"{uuid.uuid4().hex}{uuid.uuid4().hex}",
                    total_questions=18,
                    total_marks=18,
                    easy_count=6,
                    medium_count=6,
                    hard_count=6,
                    max_setter_count=6,
                    distinct_setters=3,
                    lifecycle_status="RELEASED",
                )
                db.add(p)
                db.flush()
                papers_by_ctr[ctr.id] = p
                for pos, q in enumerate(exam_qs, start=1):
                    db.add(PaperQuestion(paper_id=p.id, question_id=q.id, position=pos, marks=1))
                now_utc = datetime.now(timezone.utc)
                sess = ExamSession(
                    session_code=f"SES-PLS-{suffix}-{idx}",
                    exam_id=exam.id,
                    centre_id=ctr.id,
                    paper_id=p.id,
                    title=f"Session {ctr.code}",
                    status="completed",
                    scheduled_start=now_utc - timedelta(hours=2),
                    scheduled_end=now_utc - timedelta(hours=1),
                    duration_minutes=60,
                )
                db.add(sess)
                db.flush()
                sessions_by_ctr[ctr.id] = sess

            def _wrong_opt(q: Question, offset: int = 1) -> str:
                opts = ["A", "B", "C", "D"]
                return opts[(opts.index(q.correct_option) + offset) % 4]

            student_role = db.scalar(select(Role).where(Role.code == "STUDENT"))
            assert student_role is not None
            def _add_submission(
                ctr_id: int,
                tag: str,
                correct_positions: set[int],
                wrong_overrides: dict[int, str],
                timings_sec: dict[int, float],
            ) -> Student:
                email_str = f"stu_pls_{suffix}_{tag}@ghostpaper.local"
                full_str = f"Student {tag}"
                u = User(
                    username=f"stu_pls_{suffix}_{tag}",
                    email=email_str,
                    full_name=full_str,
                    role_id=student_role.id,
                    role_code="STUDENT",
                    centre_id=ctr_id,
                    password_hash=hash_password("TestPass!2026"),
                    status="active",
                )
                db.add(u)
                db.flush()
                user_ids.append(u.id)
                st = Student(
                    user_id=u.id,
                    centre_id=ctr_id,
                    candidate_code=f"CAN-{suffix}-{tag}",
                    roll_number=f"R-{suffix}-{tag}",
                    full_name=full_str,
                    email=email_str,
                )
                db.add(st)
                db.flush()
                student_ids.append(st.id)

                resps: dict[str, str] = {}
                tmap: dict[str, float] = {}
                for pos, q in enumerate(exam_qs, start=1):
                    if pos in correct_positions:
                        resps[str(pos)] = q.correct_option
                    elif pos in wrong_overrides:
                        resps[str(pos)] = wrong_overrides[pos]
                    else:
                        resps[str(pos)] = _wrong_opt(q, (st.id + pos) % 3 + 1)
                    tmap[str(pos)] = timings_sec.get(pos, 55.0 if q.difficulty != "hard" else 85.0)

                db.add(
                    ExaminationAssignment(
                        exam_id=exam.id,
                        session_id=sessions_by_ctr[ctr_id].id,
                        centre_id=ctr_id,
                        student_id=st.id,
                        paper_id=papers_by_ctr[ctr_id].id,
                        submission_status="submitted",
                        responses_json=resps,
                        question_timings_json=tmap,
                    )
                )
                return st

            # Normal timing profile
            normal_t = {pos: (35.0 if pos <= 6 else 55.0 if pos <= 12 else 95.0) for pos in range(1, 19)}

            # Centre 1 (Clean Strong Cohort — Scenarios A & D):
            # - genius_1 & genius_2 answer almost all easy/medium/hard accurately at realistic thoughtful pace,
            #   and share ONLY 1 common hard distractor (pos 18) -> Scenarios A & D MUST NOT trigger!
            genius_1 = _add_submission(
                c_clean_honest.id,
                "gen1",
                set(range(1, 18)),
                {18: _wrong_opt(exam_qs[17], 1)},
                normal_t,
            )
            genius_2 = _add_submission(
                c_clean_honest.id,
                "gen2",
                set(range(1, 17)),
                {17: _wrong_opt(exam_qs[16], 2), 18: _wrong_opt(exam_qs[17], 1)},
                normal_t,
            )
            _add_submission(c_clean_honest.id, "clean3", set(range(1, 14)), {}, normal_t)
            _add_submission(c_clean_honest.id, "clean4", set(range(1, 12)) | {14}, {}, normal_t)

            # Centre 2 (Baseline Normal + Scenario B Fast Careless Guesser):
            # - careless student answers rapidly (5 sec/q) AND misses most medium & hard items!
            fast_t = {pos: 5.0 for pos in range(1, 19)}
            careless = _add_submission(c_normal.id, "careless", {1, 2, 4, 14}, {}, fast_t)
            for k in range(1, 6):
                # Normal peers in baseline cohort
                corr = set(range(1, 7)) | {7, 8, 9, 10} | ({13} if k % 2 == 0 else set())
                _add_submission(c_normal.id, f"norm{k}", corr, {}, normal_t)

            # Centre 3 (Compromised Leaked Cohort — True Positive):
            # - 4 students hold an identical partial leaked key: fast (6 sec) & 100% accurate on hard Qs (13..18),
            #   weirdly miss easy items with IDENTICAL shared wrong choices (1..6), creating statistical collusion + fit anomalies!
            shared_wrong_key = {pos: _wrong_opt(exam_qs[pos - 1], 1) for pos in range(1, 7)}
            leaker_t = {pos: (50.0 if pos <= 6 else 55.0 if pos <= 12 else 5.0) for pos in range(1, 19)}
            for k in range(1, 5):
                _add_submission(
                    c_compromised.id,
                    f"leak{k}",
                    set(range(7, 19)),  # get all medium + hard right rapidly, miss all 6 easy identically!
                    shared_wrong_key,
                    leaker_t,
                )

            db.commit()

            # Execute GHOST PULSE analysis
            res = run_ghost_pulse_analysis(db, exam_id=exam.id, triggered_by="investigator1")
            assert res["status"] == "completed"
            assert res["submission_count"] == 14
            assert res["timing_coverage_pct"] == 100.0

            stu_map = {m["student_id"]: m for m in res["summary"]["student_metrics"]}
            ctr_map = {c["centre_id"]: c for c in res["summary"]["centre_summaries"]}

            # Scenario A check: genuine high-scoring genius MUST NOT look anomalous
            assert stu_map[genius_1.id]["risk_score"] < 0.45
            assert stu_map[genius_1.id]["person_fit_z"] > -1.8

            # Scenario B check: fast careless guesser gets low-accuracy fast classification & stays below leak risk
            assert stu_map[careless.id]["rt_classification"] == "fast_low_accuracy_guessing"
            assert stu_map[careless.id]["fast_leak_signal"] == 0.0
            assert stu_map[careless.id]["risk_score"] < 0.45

            # Scenario C & D check: Clean Strong Cohort NOT flagged and NO collusion pairs at clean centre
            assert ctr_map[c_clean_honest.id]["flagged"] is False
            assert ctr_map[c_clean_honest.id]["significant_collusion_pairs"] == 0
            assert ctr_map[c_normal.id]["flagged"] is False

            # True Positive check: Compromised centre IS flagged + significant collusion pairs + advisory Sentinel incident ONLY
            assert ctr_map[c_compromised.id]["flagged"] is True
            assert ctr_map[c_compromised.id]["significant_collusion_pairs"] >= 1
            assert len(res["advisory_incident_ids"]) >= 1

            # Verify paper version was NEVER automatically revoked or compromised by GHOST PULSE!
            comp_paper = db.get(Paper, papers_by_ctr[c_compromised.id].id)
            assert comp_paper is not None
            assert comp_paper.version_status != "revoked"
            adv_inc = db.get(SecurityIncident, res["advisory_incident_ids"][0])
            assert adv_inc is not None
            assert adv_inc.confirmed_compromise is False
            assert adv_inc.category == "statistical_anomaly_advisory"

            # Verify human review endpoint + RBAC
            client = TestClient(app)
            inv_tok = _login(client, "investigator1", "GhostForensics!2026")
            stu_tok = _login(client, "student1", "GhostStudent!2026")
            assert client.get(f"/api/pulse/exams/{exam.id}/runs", headers=_hdr(inv_tok)).status_code == 200
            assert client.get(f"/api/pulse/exams/{exam.id}/runs", headers=_hdr(stu_tok)).status_code == 403

            first_finding_id = res["findings"][0]["id"]
            rev_r = client.post(
                f"/api/pulse/findings/{first_finding_id}/review",
                headers=_hdr(inv_tok),
                json={"decision": "confirmed_review", "note": "Escalated for physical invigilation log check"},
            )
            assert rev_r.status_code == 200
            assert rev_r.json()["review_status"] == "confirmed_review"

    finally:
        with SessionFactory() as db_clean:
            _cleanup_stage3(db_clean, insufficient_exam_id, [], [])
            _cleanup_stage3(db_clean, exam_id, student_ids, user_ids)
