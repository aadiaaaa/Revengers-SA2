from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.database import get_session_factory
from app.main import app
from app.models import (
    Centre,
    ContainmentRequest,
    EncryptedPackage,
    Exam,
    GenerationJob,
    GenerationOutbox,
    Paper,
    PaperQuestion,
    PaperVersion,
    PaperVersionQuestion,
    Question,
    QuestionExposureEvent,
    QuarantineRecord,
    RegenerationAuditEvent,
    RegenerationJob,
    Setter,
    Topic,
)
from app.services.exposure_ledger import (
    check_bank_capacity_after_retirements,
    record_question_exposure_transition,
)
from app.services.lockdown_service import approve_containment_request
from app.services.paper_generator import generate_papers_for_job
from app.services.rbac_service import seed_dev_rbac_accounts
from app.services.regeneration_service import RegenerationError, create_regeneration_job


def _login(client: TestClient, username: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"identifier": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _hdr(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


def test_stage4_question_exposure_ledger_and_capacity_enforcement() -> None:
    SessionFactory = get_session_factory()
    created_q_ids: list[int] = []
    exam_id: int | None = None

    try:
        with SessionFactory() as db:
            seed_dev_rbac_accounts(db)
            topic = db.scalar(select(Topic).where(Topic.is_active.is_(True)).order_by(Topic.id.asc()).limit(1))
            setter = db.scalar(select(Setter).where(Setter.is_active.is_(True)).order_by(Setter.id.asc()).limit(1))
            ctr = db.scalar(select(Centre).where(Centre.is_active.is_(True)).order_by(Centre.id.asc()).limit(1))
            assert topic is not None and setter is not None and ctr is not None

            suffix = uuid.uuid4().hex[:6].upper()

            # 1. Create dedicated test questions to mutate exposure states cleanly without polluting benchmark bank
            for idx in range(4):
                q = Question(
                    code=f"QEXP-T-{suffix}-{idx}",
                    topic_id=topic.id,
                    setter_id=setter.id,
                    stem=f"Exposure ledger isolated test stem {suffix}-{idx}",
                    option_a="A",
                    option_b="B",
                    option_c="C",
                    option_d="D",
                    correct_option="A",
                    difficulty="medium",
                    marks=1,
                    status="active",
                    exposure_state="ACTIVE",
                    content_hash=uuid.uuid4().hex * 2,
                )
                db.add(q)
                db.flush()
                created_q_ids.append(q.id)

            # Transition q[0] -> RESTRICTED and q[1] -> RETIRED
            ev0 = record_question_exposure_transition(
                db,
                question_id=created_q_ids[0],
                new_state="RESTRICTED",
                source_system="ghost_pulse",
                reason="Suspected pre-release leak exposure review",
                actor_username="superadmin",
                source_ref=f"PULSE-{suffix}",
            )
            assert ev0["new_state"] == "RESTRICTED"

            ev1 = record_question_exposure_transition(
                db,
                question_id=created_q_ids[1],
                new_state="RETIRED",
                source_system="ghost_lockdown",
                reason="Confirmed paper compromise retirement",
                actor_username="superadmin",
                source_ref=f"LCK-{suffix}",
            )
            assert ev1["new_state"] == "RETIRED"
            db.refresh(db.get(Question, created_q_ids[1]))
            assert db.get(Question, created_q_ids[1]).status == "retired"

            # 2. Verify bank capacity helper accurately counts retired/restricted vs remaining
            cap = check_bank_capacity_after_retirements(db)
            assert cap["counts_by_state"]["RETIRED"] >= 1
            assert cap["counts_by_state"]["RESTRICTED"] >= 1
            assert "retired from active bank" in cap["summary_line"]

            # 3. Verify Paper Generator & Validation exclude RESTRICTED/RETIRED questions strictly
            # Use full benchmark exam and generate 2 small papers -> confirm created_q_ids[0..1] NEVER appear!
            exam = Exam(
                code=f"GP-EXP-{suffix}",
                title="Stage 4 Exposure Ledger Exam",
                total_questions=90,
                questions_per_topic=9,
                max_per_setter=6,
                marks_per_question=1,
                total_marks=90,
                target_centres=2,
                target_easy=27,
                target_medium=45,
                target_hard=18,
                difficulty_tolerance=0,
                status="configured",
            )
            db.add(exam)
            db.flush()
            exam_id = exam.id
            job = GenerationJob(exam_id=exam.id, status="pending", seed=40401, requested_papers=2)
            db.add(job)
            db.commit()

            done_job = generate_papers_for_job(db, exam, job, seed=40401, paper_count=2)
            assert done_job.status == "completed"

            used_qids = set(
                db.scalars(
                    select(PaperQuestion.question_id)
                    .join(Paper, PaperQuestion.paper_id == Paper.id)
                    .where(Paper.exam_id == exam.id)
                ).all()
            )
            assert created_q_ids[0] not in used_qids  # RESTRICTED skipped
            assert created_q_ids[1] not in used_qids  # RETIRED skipped

            # 4. Verify Lockdown containment approval automatically retires compromised paper's questions
            p_comp = db.scalar(select(Paper).where(Paper.exam_id == exam.id).order_by(Paper.id.asc()).limit(1))
            assert p_comp is not None
            pv_comp = db.scalar(select(PaperVersion).where(PaperVersion.paper_id == p_comp.id).limit(1))
            assert pv_comp is not None
            comp_qids = list(
                db.scalars(select(PaperQuestion.question_id).where(PaperQuestion.paper_id == p_comp.id)).all()
            )

            creq = ContainmentRequest(
                request_uid=str(uuid.uuid4()),
                request_code=f"CNT-EXP-{suffix}",
                exam_id=exam.id,
                centre_id=p_comp.centre_id,
                paper_id=p_comp.id,
                paper_version_id=pv_comp.id,
                paper_version=1,
                reason="Confirmed breach trigger for Stage 4 test",
                trigger_classification="confirmed_compromise",
                status="pending_approval",
            )
            db.add(creq)
            db.commit()

            approve_containment_request(
                db,
                request_id=creq.id,
                approval_note="Approved compromise containment + question retirement",
                quarantine_device=False,
                quarantine_centre=False,
                actor_user=None,
                actor_username="superadmin",
            )

            retired_after = list(
                db.scalars(select(Question.exposure_state).where(Question.id.in_(comp_qids))).all()
            )
            assert all(st == "RETIRED" for st in retired_after)

            # Verify Regeneration capacity check cleanly refuses impossibility if remaining pool cannot meet targets
            too_big_cap = check_bank_capacity_after_retirements(
                db,
                exam_id=exam.id,
                exclude_question_ids=set(db.scalars(select(Question.id)).all()),
            )
            assert too_big_cap["can_satisfy_exam_constraints"] is False

            # Restore those 90 benchmark questions cleanly so benchmark bank stays 3,000 intact!
            for qid in comp_qids:
                record_question_exposure_transition(
                    db,
                    question_id=qid,
                    new_state="ACTIVE",
                    source_system="manual_admin",
                    reason="Test cleanup restoration to ACTIVE",
                    actor_username="pytest-cleanup",
                    commit=False,
                )
            db.commit()

            # 5. API & RBAC checks
            client = TestClient(app)
            admin_tok = _login(client, "superadmin", "GhostAdmin!2026")
            stu_tok = _login(client, "student1", "GhostStudent!2026")

            h_res = client.get(f"/api/exposure/health?exam_id={exam.id}", headers=_hdr(admin_tok))
            assert h_res.status_code == 200
            assert h_res.json()["can_satisfy_exam_constraints"] is True
            assert client.get("/api/exposure/health", headers=_hdr(stu_tok)).status_code == 403

            t_res = client.post(
                f"/api/exposure/questions/{created_q_ids[2]}/transition",
                headers=_hdr(admin_tok),
                json={"new_state": "REVIEW_REQUIRED", "reason": "Manual QA review flag"},
            )
            assert t_res.status_code == 200
            assert t_res.json()["event"]["new_state"] == "REVIEW_REQUIRED"

    finally:
        with SessionFactory() as db_clean:
            # Ensure any benchmark questions touched are restored ACTIVE
            if exam_id is not None:
                p_ids = list(db_clean.scalars(select(Paper.id).where(Paper.exam_id == exam_id)).all())
                if p_ids:
                    touched_qids = list(
                        db_clean.scalars(select(PaperQuestion.question_id).where(PaperQuestion.paper_id.in_(p_ids))).all()
                    )
                    for qid in set(touched_qids):
                        q_obj = db_clean.get(Question, qid)
                        if q_obj and q_obj.id not in created_q_ids:
                            q_obj.exposure_state = "ACTIVE"
                            q_obj.status = "active"
                db_clean.execute(delete(QuestionExposureEvent).where(QuestionExposureEvent.exam_id == exam_id))
                db_clean.execute(delete(ContainmentRequest).where(ContainmentRequest.exam_id == exam_id))
                db_clean.execute(delete(GenerationOutbox).where(GenerationOutbox.exam_id == exam_id))
                db_clean.execute(delete(PaperVersion).where(PaperVersion.exam_id == exam_id))
                if p_ids:
                    db_clean.execute(delete(PaperQuestion).where(PaperQuestion.paper_id.in_(p_ids)))
                    db_clean.execute(delete(Paper).where(Paper.id.in_(p_ids)))
                db_clean.execute(delete(GenerationJob).where(GenerationJob.exam_id == exam_id))
                db_clean.execute(delete(Exam).where(Exam.id == exam_id))
            if created_q_ids:
                db_clean.execute(
                    delete(QuestionExposureEvent).where(QuestionExposureEvent.question_id.in_(created_q_ids))
                )
                db_clean.execute(delete(Question).where(Question.id.in_(created_q_ids)))
            db_clean.commit()
