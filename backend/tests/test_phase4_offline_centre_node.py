"""Phase 4: offline centre node end-to-end (isolated test data, cleaned up afterwards).

provision (device-signed + centre admin, X25519-encrypted bundle) -> 3-of-5 trustee capsule ->
local two-person unlock without the central server -> student exam on the node ->
hash-chained records -> signed sync with duplicate prevention and tamper rejection.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import tempfile
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.centre_node.__main__ import _signed_post, provision_node, sync_node
from app.centre_node.exam_server import create_app
from app.centre_node.store import NodeStore
from app.config import settings
from app.database import get_session_factory
from app.main import app
from app.models import (
    AssignmentRegistry,
    Centre,
    CentreKeyProvisioning,
    Exam,
    ExaminationAssignment,
    ExamSession,
    GenerationJob,
    Incident,
    Paper,
    PaperQuestion,
    PaperVersion,
    PaperVersionQuestion,
    Question,
    ReleaseRequest,
    Student,
    Trustee,
    User,
)
from app.sentinel_agent.buffer import LocalSentinelBuffer
from app.services.rbac_service import _resolve_dev_demo_password, seed_dev_rbac_accounts
from app.services.sentinel_service import enroll_security_device, reset_sentinel_rate_limiter_for_tests
from app.services.sms_capsule import (
    MAX_CAPSULE_BYTES,
    issue_sms_capsules_for_exam,
    provision_centre_kc_and_advance_package,
    unlock_centre_package_with_capsule_locally,
)
from app.services.trustee_service import bootstrap_default_trustees, dev_sign_and_submit_trustee_approval
from tests.test_stage1_sms_offline_release import _cleanup_stage1


def test_offline_centre_node_end_to_end(monkeypatch) -> None:
    reset_sentinel_rate_limiter_for_tests()
    SessionFactory = get_session_factory()
    tmp_vaults = Path(tempfile.mkdtemp(prefix="gp_p4_vaults_"))
    tmp_keys = Path(tempfile.mkdtemp(prefix="gp_p4_keys_"))
    tmp_node = Path(tempfile.mkdtemp(prefix="gp_p4_node_"))
    monkeypatch.setattr(settings, "centre_vaults_dir", str(tmp_vaults))
    exam_id = None
    centre_ids: list[int] = []
    device_code = f"P4-NODE-{uuid.uuid4().hex[:6].upper()}"
    session_id = None
    assign_id = None
    kc_before: set[int] | None = None
    kc_status_before: dict[int, str] = {}

    try:
        with SessionFactory() as db:
            seed_dev_rbac_accounts(db)
            bootstrap_default_trustees(db)
            # Offline centre with a provisioned centre admin + invigilator + student.
            admin = db.scalar(select(User).where(User.role_code == "CENTRE_ADMIN").order_by(User.id).limit(1))
            centre = db.get(Centre, admin.centre_id)
            centre_ids = [centre.id]
            student = db.scalar(select(Student).where(Student.centre_id == centre.id).order_by(Student.id).limit(1))
            st_user = db.get(User, student.user_id)
            questions = list(db.scalars(select(Question).order_by(Question.id).limit(2)).all())
            assert len(questions) == 2

            sfx = uuid.uuid4().hex[:6].upper()
            exam = Exam(code=f"GP-P4-{sfx}", title="Phase 4 Offline Node Test", total_questions=2,
                        questions_per_topic=2, max_per_setter=6, total_marks=2, target_easy=0,
                        target_medium=2, target_hard=0, status="completed")
            db.add(exam)
            db.flush()
            exam_id = exam.id
            job = GenerationJob(exam_id=exam.id, status="completed", requested_papers=1, generated_papers=1)
            db.add(job)
            db.flush()
            qh = uuid.uuid4().hex * 2
            paper = Paper(paper_code=f"PP-P4-{sfx}", exam_id=exam.id, centre_id=centre.id, job_id=job.id,
                          question_set_hash=qh, total_questions=2, total_marks=2, easy_count=0, medium_count=2,
                          hard_count=0, max_setter_count=2, distinct_setters=1, lifecycle_status="GENERATED",
                          current_version=1, version_status="prepared")
            db.add(paper)
            db.flush()
            pv = PaperVersion(paper_id=paper.id, exam_id=exam.id, centre_id=centre.id, version_number=1,
                              version_code=f"PV-P4-{sfx}", status="prepared", question_set_hash=qh)
            db.add(pv)
            db.flush()
            for pos, q in enumerate(questions, start=1):
                db.add(PaperQuestion(paper_id=paper.id, question_id=q.id, position=pos, marks=1))
                db.add(PaperVersionQuestion(paper_version_id=pv.id, paper_id=paper.id, version_number=1,
                                            question_id=q.id, position=pos, marks=1))
            now = datetime.now(timezone.utc)
            sess = ExamSession(session_code=f"S-P4-{sfx}", exam_id=exam.id, centre_id=centre.id,
                               title="P4 offline session", scheduled_start=now, scheduled_end=now + timedelta(hours=3),
                               duration_minutes=60, status="scheduled")
            db.add(sess)
            db.flush()
            session_id = sess.id
            a = ExaminationAssignment(exam_id=exam.id, session_id=sess.id, centre_id=centre.id,
                                      student_id=student.id, seat_number="P4-01")
            db.add(a)
            db.commit()
            assign_id = a.id

            kc_status_before = {r.id: r.status for r in db.scalars(select(CentreKeyProvisioning)).all()}
            kc_before = set(kc_status_before)
            provision_centre_kc_and_advance_package(db, exam_id=exam.id, centre_ids=[centre.id],
                                                    vaults_dir=tmp_vaults, keys_dir=tmp_keys)

            # Node device key + enrollment (Super Admin step)
            store = NodeStore(tmp_node)
            _, pub_pem, _ = LocalSentinelBuffer(store.agent_dir).ensure_device_keypair()
            dev = enroll_security_device(db, centre_id=centre.id, device_code=device_code, hostname="p4-node",
                                         public_key_pem=pub_pem, os_platform="windows", agent_version="1.0.0",
                                         service_identity="pytest", audit_capability={}, actor_user=None,
                                         actor_username="pytest")
            device_uid = dev["device_uid"]
            db.commit()

        with TestClient(app) as central:
            # Wrong centre-admin password rejected
            store.set("pending_device_uid", device_uid)
            try:
                provision_node(store, "", exam_id, device_uid, admin.username, "wrong-password", client=central)
                raise AssertionError("provisioning with wrong password must fail")
            except RuntimeError as exc:
                assert "403" in str(exc)
            out = provision_node(store, "", exam_id, device_uid, admin.username,
                                 _resolve_dev_demo_password("CENTRE_ADMIN"), client=central)
            assert out["assignments"] == 1
            assert all(p["signature_ok"] and p["centre_bound"] and p["hash_ok"] for p in out["packages_verified"])

            # Paper is locked before the capsule
            node = TestClient(create_app(store))
            tok = node.post("/api/auth/login", json={"identifier": st_user.username,
                                                     "password": _resolve_dev_demo_password("STUDENT")})
            assert tok.status_code == 200, tok.text
            h = {"Authorization": f"Bearer {tok.json()['access_token']}"}
            assert node.get("/api/student/overview", headers=h).json()["assignment"]["exam_state"] == "AWAITING_AUTHORIZATION"
            assert node.get("/api/student/exam", headers=h).status_code == 403

            # Trustee 3-of-5 authorization, then capsule issuance (central)
            with SessionFactory() as db:
                reg = AssignmentRegistry(registry_code=f"REG-P4-{sfx}", exam_id=exam_id, job_id=job.id,
                                         registry_version=1, merkle_root=uuid.uuid4().hex * 2, leaf_count=1,
                                         status="committed")
                db.add(reg)
                db.flush()
                rr = ReleaseRequest(request_code=f"REQ-P4-{sfx}", exam_id=exam_id, registry_id=reg.id,
                                    registry_version=1, merkle_root=reg.merkle_root, release_scope="all_centres",
                                    quorum_required=3, window_start=now - timedelta(minutes=5),
                                    window_end=now + timedelta(hours=4), expires_at=now + timedelta(hours=4),
                                    initiated_by="pytest-p4", status="pending")
                db.add(rr)
                db.commit()
                for tr in db.scalars(select(Trustee).where(Trustee.status == "active").order_by(Trustee.id).limit(3)):
                    dev_sign_and_submit_trustee_approval(db, release_request_id=rr.id, trustee_id=tr.id)
                rr.status = "authorized"
                db.commit()
                caps = issue_sms_capsules_for_exam(db, exam_id=exam_id, centre_ids=[centre_ids[0]], valid_minutes=120,
                                                   valid_from_override=now - timedelta(minutes=5),
                                                   vaults_dir=tmp_vaults, keys_dir=tmp_keys)
            cap = caps[0]
            assert cap["capsule_byte_length"] <= MAX_CAPSULE_BYTES == 200

            # --- Central server no longer involved: local unlock on node storage only ---
            res = unlock_centre_package_with_capsule_locally(
                centre_code=out["centre"]["code"], capsule_input=cap["capsule_b64"], state_dir=store.agent_dir,
                vaults_dir=store.vault_dir, two_person_verified=True, device_uid=device_uid)
            assert res["unlocked"] and res["question_count"] == 2
            # Replay of the same capsule rejected (anti-replay)
            try:
                unlock_centre_package_with_capsule_locally(
                    centre_code=out["centre"]["code"], capsule_input=cap["capsule_b64"], state_dir=store.agent_dir,
                    vaults_dir=store.vault_dir, two_person_verified=True)
                raise AssertionError("replayed capsule must be rejected")
            except Exception as exc:
                assert "Replay" in type(exc).__name__ or "eplay" in str(exc)

            assert node.get("/api/student/overview", headers=h).json()["assignment"]["exam_state"] == "AUTHORIZED"
            store.set("exam_status", "live")
            assert node.post("/api/student/exam/start", headers=h).status_code == 200
            exam_payload = node.get("/api/student/exam", headers=h).json()
            assert len(exam_payload["questions"]) == 2
            assert "correct_option" not in str(exam_payload)
            assert node.post("/api/student/exam/save", headers=h, json={"responses": {"1": "B"}}).status_code == 200
            assert node.post("/api/student/exam/security-event", headers=h,
                             json={"event_type": "focus_lost", "duration_ms": 900}).status_code == 201
            sub = node.post("/api/student/exam/submit", headers=h, json={"responses": {"1": "B", "2": "C"}})
            assert sub.status_code == 200 and sub.json()["answered_count"] == 2
            assert store.verify_chain()[0]

            # --- Reconnect: signed sync ---
            r1 = sync_node(store, "", client=central, include_sentinel=False)
            assert r1["exam_records"]["rejected"] == 0 and r1["exam_records"]["accepted"] >= 5
            with SessionFactory() as db:
                ca = db.get(ExaminationAssignment, assign_id)
                assert ca.submission_status == "submitted" and ca.responses_json == {"1": "B", "2": "C"}
                assert db.scalar(select(Incident).where(Incident.session_id == session_id,
                                                        Incident.category == "lockdown_violation")) is not None

            # Re-sending already-synced records is reported as duplicate, not re-applied
            recs = [store._row_to_record(r) for r in store._conn().execute("SELECT * FROM records ORDER BY seq")]
            dup = _signed_post(store, "", "/api/sentinel/agent/exam-sync",
                               {"sync_batch_id": "DUP-TEST", "records": recs}, client=central).json()
            assert dup["duplicate_count"] == len(recs) and dup["accepted_count"] == 0

            # A tampered record is rejected by hash verification
            bad = dict(recs[-1], uid=uuid.uuid4().hex, payload={"responses": {"1": "A", "2": "A"}})
            tam = _signed_post(store, "", "/api/sentinel/agent/exam-sync",
                               {"sync_batch_id": "TAMPER-TEST", "records": [bad]}, client=central).json()
            assert tam["rejected_count"] == 1
    finally:
        with SessionFactory() as db:
            if session_id is not None:
                db.execute(delete(Incident).where(Incident.session_id == session_id))
                db.execute(delete(ExaminationAssignment).where(ExaminationAssignment.session_id == session_id))
                db.execute(delete(ExamSession).where(ExamSession.id == session_id))
                db.commit()
            _cleanup_stage1(db, exam_id, [], [device_code])
            if kc_before is not None:
                # Only remove centre keys created by this test; existing K_c provisioning is preserved.
                db.execute(delete(CentreKeyProvisioning).where(CentreKeyProvisioning.id.not_in(kc_before or {-1})))
                for kid, st in kc_status_before.items():
                    row = db.get(CentreKeyProvisioning, kid)
                    if row is not None and row.status != st:
                        row.status = st
                db.commit()
        shutil.rmtree(tmp_vaults, ignore_errors=True)
        shutil.rmtree(tmp_keys, ignore_errors=True)
        shutil.rmtree(tmp_node, ignore_errors=True)
