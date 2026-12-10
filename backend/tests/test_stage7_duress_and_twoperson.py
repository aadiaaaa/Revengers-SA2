from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.database import get_session_factory
from app.main import app
from app.models import (
    AssignmentRegistry,
    AssignmentRegistryCommitment,
    AssignmentRegistryLeaf,
    AuditLog,
    Centre,
    CentreKeyProvisioning,
    CentreReleaseEvent,
    CentreUnlockCosignSession,
    EncryptedPackage,
    Exam,
    ForensicCase,
    GenerationJob,
    Paper,
    PaperQuestion,
    PaperVersion,
    PaperVersionQuestion,
    Question,
    ReleaseRequest,
    Role,
    SecurityIncident,
    SmsReleaseCapsule,
    Trustee,
    TrusteeApproval,
    User,
)
from app.services.duress_cosign import set_user_duress_pin
from app.services.integrity import canonical_json_bytes, sha256_hex
from app.services.rbac_service import seed_dev_rbac_accounts
from app.services.sms_capsule import (
    CapsuleValidationError,
    issue_sms_capsules_for_exam,
    provision_centre_kc_and_advance_package,
    revoke_sms_capsule,
    unlock_centre_package_with_capsule_locally,
)
from app.services.trustee_service import bootstrap_default_trustees, dev_sign_and_submit_trustee_approval


def test_stage7_duress_pin_and_two_person_cosign_unlock(tmp_path: Path) -> None:
    SessionFactory = get_session_factory()
    exam_id: int | None = None
    inc_ids: list[int] = []
    case_ids: list[int] = []
    wrong_invig_uid: int | None = None
    c1_uid: int | None = None
    c1_id: int | None = None
    prev_duress_hash: str | None = None

    try:
        with SessionFactory() as db:
            seed_dev_rbac_accounts(db)
            bootstrap_default_trustees(db)
            centres = list(
                db.scalars(select(Centre).where(Centre.is_active.is_(True)).order_by(Centre.id.asc()).limit(2)).all()
            )
            q_sample = list(
                db.scalars(select(Question).where(Question.status == "active").order_by(Question.id.asc()).limit(4)).all()
            )
            centre1_user = db.scalar(select(User).where(User.username == "centre1"))
            invig1_user = db.scalar(select(User).where(User.username == "invig1"))
            invig2_user = db.scalar(select(User).where(User.username == "invig2"))
            assert len(centres) == 2 and len(q_sample) >= 3 and centre1_user and invig1_user and invig2_user
            c1 = centres[0]
            assert invig2_user.centre_id != c1.id
            c1_id = c1.id
            c1_code = c1.code
            c1_uid = centre1_user.id
            prev_duress_hash = centre1_user.duress_pin_hash

            # Reject setting duress PIN identical to normal password
            rejected_collision = False
            try:
                set_user_duress_pin(db, user=centre1_user, duress_pin="GhostCentre!2026")
            except Exception:
                rejected_collision = True
            assert rejected_collision is True

            # Set distinct duress PIN (scrypt hashed)
            set_user_duress_pin(db, user=centre1_user, duress_pin="991144")
            assert centre1_user.duress_pin_hash is not None
            assert centre1_user.duress_pin_hash.startswith("scrypt$")
            assert "991144" not in centre1_user.duress_pin_hash

            suffix = uuid.uuid4().hex[:6].upper()
            exam = Exam(
                code=f"GP-DUR7-{suffix}",
                title="Stage 7 Duress & Co-Sign Exam",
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
            qset_hash = sha256_hex(canonical_json_bytes({"exam": exam.id, "q": [q.id for q in q_sample[:3]]}))
            paper = Paper(
                paper_code=f"PP-DUR7-{suffix}",
                exam_id=exam.id,
                centre_id=c1.id,
                job_id=job.id,
                question_set_hash=qset_hash,
                total_questions=3,
                total_marks=3,
                easy_count=0,
                medium_count=3,
                hard_count=0,
                max_setter_count=3,
                distinct_setters=1,
                lifecycle_status="GENERATED",
                current_version=1,
                version_status="prepared",
            )
            db.add(paper)
            db.flush()
            pv = PaperVersion(
                paper_id=paper.id,
                exam_id=exam.id,
                centre_id=c1.id,
                version_number=1,
                version_code=f"PV-DUR7-{suffix}-V1",
                status="prepared",
                question_set_hash=qset_hash,
            )
            db.add(pv)
            db.flush()
            for pos, q in enumerate(q_sample[:3], start=1):
                db.add(PaperQuestion(paper_id=paper.id, question_id=q.id, position=pos, marks=1))
                db.add(
                    PaperVersionQuestion(
                        paper_version_id=pv.id,
                        paper_id=paper.id,
                        version_number=1,
                        question_id=q.id,
                        position=pos,
                        marks=1,
                    )
                )

            reg = AssignmentRegistry(
                registry_code=f"REG-DUR7-{suffix}",
                exam_id=exam.id,
                job_id=job.id,
                registry_version=1,
                leaf_count=1,
                merkle_root=uuid.uuid4().hex * 2,
                status="committed",
            )
            db.add(reg)
            db.flush()
            now_utc = datetime.now(timezone.utc)
            rel_req = ReleaseRequest(
                request_code=f"REQ-DUR7-{suffix}",
                exam_id=exam.id,
                registry_id=reg.id,
                registry_version=1,
                merkle_root=reg.merkle_root,
                release_scope="all_centres",
                quorum_required=3,
                window_start=now_utc - timedelta(minutes=5),
                window_end=now_utc + timedelta(hours=4),
                expires_at=now_utc + timedelta(hours=4),
                initiated_by="pytest-stage7",
                status="pending",
            )
            db.add(rel_req)
            db.flush()
            for tr in db.scalars(select(Trustee).where(Trustee.status == "active").order_by(Trustee.id.asc()).limit(3)).all():
                dev_sign_and_submit_trustee_approval(db, release_request_id=rel_req.id, trustee_id=tr.id)
            rel_req.status = "authorized"

            db.commit()
            paper_id = paper.id

        client = TestClient(app)
        admin_tok = client.post(
            "/api/auth/login",
            json={"identifier": "centre1", "password": "GhostCentre!2026"},
        ).json()["access_token"]
        invig_tok = client.post(
            "/api/auth/login",
            json={"identifier": "invig1", "password": "GhostInvig!2026"},
        ).json()["access_token"]
        r_li2 = client.post(
            "/api/auth/login",
            json={"identifier": "invig2", "password": "GhostInvig!2026"},
        )
        assert r_li2.status_code == 200, r_li2.text
        wrong_invig_tok = r_li2.json()["access_token"]

        # 1. Duress PIN initiation: identical normal UI response, ZERO `duress_triggered` leaked, silent incident created
        r_dur = client.post(
            "/api/centre/unlock-cosign/initiate",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"exam_id": exam_id, "paper_id": paper_id, "paper_version": 1, "pin_or_password": "991144"},
        )
        assert r_dur.status_code == 201
        dur_body = r_dur.json()
        assert "duress_triggered" not in dur_body
        assert dur_body["status"] == "pending_invigilator"
        assert dur_body["cosign_bundle"] is None

        with SessionFactory() as db:
            dur_inc = db.scalar(
                select(SecurityIncident)
                .where(SecurityIncident.exam_id == exam_id, SecurityIncident.category == "duress_pin_silent_alarm")
            )
            assert dur_inc is not None and dur_inc.severity == "critical"
            inc_ids.append(dur_inc.id)
            dur_case = db.scalar(select(ForensicCase).where(ForensicCase.incident_id == dur_inc.id))
            assert dur_case is not None
            case_ids.append(dur_case.id)

        # 2. Normal password initiation
        r_norm = client.post(
            "/api/centre/unlock-cosign/initiate",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"exam_id": exam_id, "paper_id": paper_id, "paper_version": 1, "pin_or_password": "GhostCentre!2026"},
        )
        assert r_norm.status_code == 201
        norm_sess = r_norm.json()
        assert norm_sess["status"] == "pending_invigilator"

        # 3. Provision isolated local vault & issue SMS capsule, then verify two-person offline co-sign gate
        vaults_dir = tmp_path / "vaults"
        keys_dir = tmp_path / "keys"
        state_dir = tmp_path / "agent_state"
        t_base = datetime.now(timezone.utc)
        with SessionFactory() as db:
            provision_centre_kc_and_advance_package(
                db,
                exam_id=exam_id,
                centre_ids=[c1_id],
                vaults_dir=vaults_dir,
                keys_dir=keys_dir,
            )
            capsules = issue_sms_capsules_for_exam(
                db,
                exam_id=exam_id,
                centre_ids=[c1_id],
                valid_minutes=120,
                valid_from_override=t_base - timedelta(minutes=5),
                vaults_dir=vaults_dir,
                keys_dir=keys_dir,
            )
            assert len(capsules) == 1
            cap_b64_1 = capsules[0]["capsule_b64"]

            # 3a. Single-person attempt (require_cosign=True, no bundle) rejected locally
            blocked_single = False
            try:
                unlock_centre_package_with_capsule_locally(
                    centre_code=c1_code,
                    capsule_input=cap_b64_1,
                    state_dir=state_dir,
                    vaults_dir=vaults_dir,
                    now_override=t_base,
                    require_cosign=True,
                )
            except CapsuleValidationError:
                blocked_single = True
            assert blocked_single is True

            # 4. Cross-centre invigilator co-sign rejected (HTTP 403)
            r_wrong = client.post(
                "/api/invigilator/unlock-cosign/approve",
                headers={"Authorization": f"Bearer {wrong_invig_tok}"},
                json={"session_code": norm_sess["session_code"], "password": "GhostInvig!2026"},
            )
            assert r_wrong.status_code == 403

            # 5. Same-centre invigilator approves -> receives Ed25519 signed cosign_bundle
            r_ok = client.post(
                "/api/invigilator/unlock-cosign/approve",
                headers={"Authorization": f"Bearer {invig_tok}"},
                json={"session_code": norm_sess["session_code"], "password": "GhostInvig!2026"},
            )
            assert r_ok.status_code == 200
            bundle = r_ok.json()["cosign_bundle"]
            assert bundle is not None

            # 6. Tampered bundle rejected offline
            tampered_bundle = dict(bundle)
            tampered_bundle["payload"] = dict(bundle["payload"])
            tampered_bundle["payload"]["centre_id"] = 99999
            blocked_tamper = False
            try:
                unlock_centre_package_with_capsule_locally(
                    centre_code=c1_code,
                    capsule_input=cap_b64_1,
                    state_dir=state_dir,
                    vaults_dir=vaults_dir,
                    now_override=t_base,
                    cosign_bundle=tampered_bundle,
                    require_cosign=True,
                )
            except CapsuleValidationError:
                blocked_tamper = True
            assert blocked_tamper is True

            # 7. Valid two-person co-signed offline unlock succeeds!
            res_unlock = unlock_centre_package_with_capsule_locally(
                centre_code=c1_code,
                capsule_input=cap_b64_1,
                state_dir=state_dir,
                vaults_dir=vaults_dir,
                now_override=t_base,
                cosign_bundle=bundle,
                require_cosign=True,
            )
            assert res_unlock["unlocked"] is True

            # 8. Replay of same co-sign bundle with a fresh epoch-2 capsule MUST be rejected locally!
            revoke_sms_capsule(
                db,
                capsule_id=capsules[0]["id"],
                reason="Test reissue epoch bump for Stage 7 co-sign anti-replay",
                actor_username="pytest-stage7",
            )
            capsules_2 = issue_sms_capsules_for_exam(
                db,
                exam_id=exam_id,
                centre_ids=[c1_id],
                valid_minutes=120,
                valid_from_override=t_base - timedelta(minutes=5),
                vaults_dir=vaults_dir,
                keys_dir=keys_dir,
            )
            blocked_replay = False
            try:
                unlock_centre_package_with_capsule_locally(
                    centre_code=c1_code,
                    capsule_input=capsules_2[0]["capsule_b64"],
                    state_dir=state_dir,
                    vaults_dir=vaults_dir,
                    now_override=t_base,
                    cosign_bundle=bundle,
                    require_cosign=True,
                )
            except CapsuleValidationError as exc:
                assert "Replayed two-person co-sign" in str(exc), f"Unexpected CapsuleValidationError: {exc}"
                blocked_replay = True
            assert blocked_replay is True
    finally:
        with SessionFactory() as db:
            if c1_uid is not None:
                c1u = db.get(User, c1_uid)
                if c1u is not None:
                    c1u.duress_pin_hash = prev_duress_hash
            if case_ids:
                db.execute(delete(ForensicCase).where(ForensicCase.id.in_(case_ids)))
            if inc_ids:
                db.execute(delete(SecurityIncident).where(SecurityIncident.id.in_(inc_ids)))
            if exam_id is not None:
                if c1_id is not None:
                    db.execute(delete(CentreKeyProvisioning).where(CentreKeyProvisioning.centre_id == c1_id))
                db.execute(delete(SmsReleaseCapsule).where(SmsReleaseCapsule.exam_id == exam_id))
                db.execute(delete(CentreReleaseEvent).where(CentreReleaseEvent.exam_id == exam_id))
                db.execute(
                    delete(TrusteeApproval).where(
                        TrusteeApproval.release_request_id.in_(
                            select(ReleaseRequest.id).where(ReleaseRequest.exam_id == exam_id)
                        )
                    )
                )
                db.execute(delete(ReleaseRequest).where(ReleaseRequest.exam_id == exam_id))
                db.execute(
                    delete(AssignmentRegistryCommitment).where(
                        AssignmentRegistryCommitment.registry_id.in_(
                            select(AssignmentRegistry.id).where(AssignmentRegistry.exam_id == exam_id)
                        )
                    )
                )
                db.execute(delete(AssignmentRegistryLeaf).where(AssignmentRegistryLeaf.exam_id == exam_id))
                db.execute(delete(AssignmentRegistry).where(AssignmentRegistry.exam_id == exam_id))
                db.execute(delete(EncryptedPackage).where(EncryptedPackage.exam_id == exam_id))
                db.execute(delete(CentreUnlockCosignSession).where(CentreUnlockCosignSession.exam_id == exam_id))
                db.execute(
                    delete(AuditLog).where(
                        AuditLog.action.in_(
                            [
                                "centre_duress_pin_configured",
                                "duress_pin_silent_alarm",
                                "cosign_unlock_initiated",
                                "cosign_unlock_invigilator_approved",
                            ]
                        )
                    )
                )
                db.execute(delete(Exam).where(Exam.id == exam_id))
            if wrong_invig_uid is not None:
                db.execute(delete(User).where(User.id == wrong_invig_uid))
            db.commit()
        shutil.rmtree(tmp_path, ignore_errors=True)
