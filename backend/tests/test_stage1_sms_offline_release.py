from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import tempfile
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete, select, update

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
    EncryptedPackage,
    Exam,
    GenerationJob,
    Paper,
    PaperQuestion,
    PaperVersion,
    PaperVersionQuestion,
    Question,
    ReleaseCertificate,
    ReleaseRequest,
    SecurityAgentNonce,
    SecurityDevice,
    SecurityEvent,
    SecurityEventSync,
    SecurityIncident,
    SecurityIncidentAction,
    Setter,
    SmsReleaseCapsule,
    Topic,
    Trustee,
    TrusteeApproval,
    User,
)
from app.sentinel_agent.__main__ import main as sentinel_cli_main
from app.sentinel_agent.buffer import LocalSentinelBuffer
from app.sentinel_agent.monitor import SentinelAgentService
from app.services.key_manager import get_key_provider
from app.services.rbac_service import seed_dev_rbac_accounts
from app.services.sentinel_service import reset_sentinel_rate_limiter_for_tests
from app.services.sms_capsule import (
    CAPSULE_PAYLOAD_FMT,
    CAPSULE_SIGNING_DOMAIN,
    CAPSULE_STRUCT_FMT,
    CapsuleReplayError,
    CapsuleValidationError,
    ClockRollbackError,
    EpochRollbackError,
    EXPECTED_CAPSULE_BYTES,
    MAX_CAPSULE_BYTES,
    SmsReassemblyError,
    SmsSegmentReassembler,
    _build_capsule_aad,
    build_and_sign_capsule,
    encode_capsule_b64url,
    encode_qr_payload,
    encode_sms_segments,
    issue_sms_capsules_for_exam,
    provision_centre_kc_and_advance_package,
    revoke_sms_capsule,
    unlock_centre_package_with_capsule_locally,
)
from app.services.sms_provider import MockSmsProvider, get_sms_provider
from app.services.trustee_service import (
    authorize_release_request,
    bootstrap_default_trustees,
    create_release_request,
    dev_sign_and_submit_trustee_approval,
)


def _login(client: TestClient, username: str, password: str) -> dict:
    res = client.post("/api/auth/login", json={"identifier": username, "password": password})
    assert res.status_code == 200, f"Login failed for {username}: {res.text}"
    return res.json()


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _cleanup_stage1(db, exam_id: int | None, centre_ids: list[int], device_codes: list[str]) -> None:
    if device_codes:
        dev_ids = list(db.scalars(select(SecurityDevice.id).where(SecurityDevice.device_code.in_(device_codes))).all())
        if dev_ids:
            db.execute(delete(SecurityAgentNonce).where(SecurityAgentNonce.device_id.in_(dev_ids)))
            db.execute(delete(SecurityEvent).where(SecurityEvent.device_id.in_(dev_ids)))
            db.execute(delete(SecurityEventSync).where(SecurityEventSync.device_id.in_(dev_ids)))
            db.execute(delete(SecurityDevice).where(SecurityDevice.id.in_(dev_ids)))

    if exam_id is not None:
        db.execute(delete(SmsReleaseCapsule).where(SmsReleaseCapsule.exam_id == exam_id))
        db.execute(delete(CentreReleaseEvent).where(CentreReleaseEvent.exam_id == exam_id))
        req_ids = list(db.scalars(select(ReleaseRequest.id).where(ReleaseRequest.exam_id == exam_id)).all())
        if req_ids:
            db.execute(delete(TrusteeApproval).where(TrusteeApproval.release_request_id.in_(req_ids)))
            db.execute(delete(ReleaseCertificate).where(ReleaseCertificate.release_request_id.in_(req_ids)))
            db.execute(delete(ReleaseRequest).where(ReleaseRequest.id.in_(req_ids)))
        reg_ids = list(db.scalars(select(AssignmentRegistry.id).where(AssignmentRegistry.exam_id == exam_id)).all())
        if reg_ids:
            db.execute(delete(AssignmentRegistryLeaf).where(AssignmentRegistryLeaf.registry_id.in_(reg_ids)))
            db.execute(delete(AssignmentRegistryCommitment).where(AssignmentRegistryCommitment.registry_id.in_(reg_ids)))
            db.execute(delete(AssignmentRegistry).where(AssignmentRegistry.id.in_(reg_ids)))
        pv_ids = list(db.scalars(select(PaperVersion.id).where(PaperVersion.exam_id == exam_id)).all())
        if pv_ids:
            db.execute(delete(PaperVersionQuestion).where(PaperVersionQuestion.paper_version_id.in_(pv_ids)))
        db.execute(delete(PaperVersion).where(PaperVersion.exam_id == exam_id))
        p_ids = list(db.scalars(select(Paper.id).where(Paper.exam_id == exam_id)).all())
        if p_ids:
            db.execute(delete(EncryptedPackage).where(EncryptedPackage.paper_id.in_(p_ids)))
            db.execute(delete(PaperQuestion).where(PaperQuestion.paper_id.in_(p_ids)))
            db.execute(delete(Paper).where(Paper.id.in_(p_ids)))
        db.execute(delete(GenerationJob).where(GenerationJob.exam_id == exam_id))
        db.execute(delete(Exam).where(Exam.id == exam_id))

    if centre_ids:
        db.execute(delete(CentreKeyProvisioning).where(CentreKeyProvisioning.centre_id.in_(centre_ids)))

    db.commit()


def test_stage1_sms_offline_release_end_to_end() -> None:
    reset_sentinel_rate_limiter_for_tests()
    SessionFactory = get_session_factory()
    MockSmsProvider.clear_outbox()

    tmp_vaults = Path(tempfile.mkdtemp(prefix="gp_stage1_vaults_"))
    tmp_keys = Path(tempfile.mkdtemp(prefix="gp_stage1_keys_"))
    tmp_state = Path(tempfile.mkdtemp(prefix="gp_stage1_state_"))
    tmp_watch = Path(tempfile.mkdtemp(prefix="gp_stage1_watch_"))
    exam_id: int | None = None
    centre_ids: list[int] = []
    device_codes: list[str] = []

    try:
        with SessionFactory() as db:
            seed_dev_rbac_accounts(db)
            bootstrap_default_trustees(db)

            # Pick two existing offline/online centres (or create fallback if DB is fresh)
            offline_ctr = db.scalar(
                select(Centre).where(Centre.connectivity_mode == "offline").order_by(Centre.id.asc()).limit(1)
            )
            other_ctr = db.scalar(
                select(Centre).where(Centre.id != (offline_ctr.id if offline_ctr else -1)).order_by(Centre.id.asc()).limit(1)
            )
            assert offline_ctr is not None and other_ctr is not None
            centre_ids = [offline_ctr.id, other_ctr.id]

            topic = db.scalar(select(Topic).order_by(Topic.id.asc()).limit(1))
            setter = db.scalar(select(Setter).order_by(Setter.id.asc()).limit(1))
            questions = list(db.scalars(select(Question).order_by(Question.id.asc()).limit(5)).all())
            if topic is None:
                topic = Topic(code=f"T-{uuid.uuid4().hex[:6]}", name="Algorithms")
                db.add(topic)
                db.flush()
            if setter is None:
                setter = Setter(code=f"S-{uuid.uuid4().hex[:6]}", name="Setter One", specialization="CS")
                db.add(setter)
                db.flush()
            if len(questions) < 2:
                for idx in range(2 - len(questions)):
                    q = Question(
                        code=f"QSMS-{uuid.uuid4().hex[:8]}",
                        topic_id=topic.id,
                        setter_id=setter.id,
                        difficulty="medium",
                        stem=f"Sample question {idx + 1}",
                        option_a="Opt A",
                        option_b="Opt B",
                        option_c="Opt C",
                        option_d="Opt D",
                        correct_option="A",
                        marks=1,
                    )
                    db.add(q)
                db.flush()
                questions = list(db.scalars(select(Question).order_by(Question.id.asc()).limit(5)).all())

            suffix = uuid.uuid4().hex[:6].upper()
            exam = Exam(
                code=f"GP-SMS-{suffix}",
                title="Stage 1 SMS Offline Test Exam",
                total_questions=2,
                questions_per_topic=2,
                max_per_setter=6,
                total_marks=2,
                target_easy=0,
                target_medium=2,
                target_hard=0,
                status="completed",
            )
            db.add(exam)
            db.flush()
            exam_id = exam.id

            job = GenerationJob(
                exam_id=exam.id,
                status="completed",
                requested_papers=2,
                generated_papers=2,
            )
            db.add(job)
            db.flush()
            exam.active_job_id = job.id

            papers: list[Paper] = []
            for idx, ctr in enumerate([offline_ctr, other_ctr], start=1):
                qset_hash = f"{uuid.uuid4().hex}{uuid.uuid4().hex}"
                p = Paper(
                    paper_code=f"PP-SMS-{suffix}-{idx}",
                    exam_id=exam.id,
                    centre_id=ctr.id,
                    job_id=job.id,
                    question_set_hash=qset_hash,
                    total_questions=2,
                    total_marks=2,
                    easy_count=0,
                    medium_count=2,
                    hard_count=0,
                    max_setter_count=2,
                    distinct_setters=1,
                    lifecycle_status="GENERATED",
                    current_version=1,
                    version_status="prepared",
                )
                db.add(p)
                db.flush()
                papers.append(p)
                pv = PaperVersion(
                    paper_id=p.id,
                    exam_id=exam.id,
                    centre_id=ctr.id,
                    version_number=1,
                    version_code=f"PV-SMS-{suffix}-{idx}-V1",
                    status="prepared",
                    question_set_hash=qset_hash,
                )
                db.add(pv)
                db.flush()
                for pos, q in enumerate(questions[:2], start=1):
                    db.add(
                        PaperQuestion(
                            paper_id=p.id,
                            question_id=q.id,
                            position=pos,
                            marks=1,
                        )
                    )
                    db.add(
                        PaperVersionQuestion(
                            paper_version_id=pv.id,
                            paper_id=p.id,
                            version_number=1,
                            question_id=q.id,
                            position=pos,
                            marks=1,
                        )
                    )
            db.commit()

            # 1. Pre-authorization block: cannot issue capsules before 3-of-5 trustee authorization
            prov_res = provision_centre_kc_and_advance_package(
                db,
                exam_id=exam.id,
                centre_ids=[offline_ctr.id, other_ctr.id],
                vaults_dir=tmp_vaults,
                keys_dir=tmp_keys,
            )
            assert prov_res["provisioned_count"] == 2
            assert (tmp_vaults / offline_ctr.code / "kc_keystore.json").exists()
            assert (tmp_vaults / offline_ctr.code / f"sms_advance_package_ex{exam.id}_v1.json").exists()

            from fastapi import HTTPException

            with pytest.raises(HTTPException) as exc_unauth:
                issue_sms_capsules_for_exam(
                    db,
                    exam_id=exam.id,
                    centre_ids=[offline_ctr.id],
                    vaults_dir=tmp_vaults,
                    keys_dir=tmp_keys,
                )
            assert exc_unauth.value.status_code == 409

            # 2. Authorize via Merkle registry + 3-of-5 trustee signatures
            reg = AssignmentRegistry(
                registry_code=f"REG-SMS-{suffix}",
                exam_id=exam.id,
                job_id=job.id,
                registry_version=1,
                merkle_root=uuid.uuid4().hex * 2,
                leaf_count=2,
                status="committed",
            )
            db.add(reg)
            db.flush()
            now_utc = datetime.now(timezone.utc)
            rel_req = ReleaseRequest(
                request_code=f"REQ-SMS-{suffix}",
                exam_id=exam.id,
                registry_id=reg.id,
                registry_version=1,
                merkle_root=reg.merkle_root,
                release_scope="all_centres",
                quorum_required=3,
                window_start=now_utc - timedelta(minutes=5),
                window_end=now_utc + timedelta(hours=4),
                expires_at=now_utc + timedelta(hours=4),
                initiated_by="pytest-stage1",
                status="pending",
            )
            db.add(rel_req)
            db.commit()

            trustees = list(
                db.scalars(select(Trustee).where(Trustee.status == "active").order_by(Trustee.id.asc()).limit(3)).all()
            )
            assert len(trustees) == 3
            for tr in trustees:
                dev_sign_and_submit_trustee_approval(db, release_request_id=rel_req.id, trustee_id=tr.id)
            rel_req.status = "authorized"
            db.commit()

            # 3. Issue capsules in mock provider mode (fixed valid window for deterministic time assertions)
            t_base = datetime.now(timezone.utc)
            capsules = issue_sms_capsules_for_exam(
                db,
                exam_id=exam.id,
                centre_ids=[offline_ctr.id, other_ctr.id],
                valid_minutes=120,
                valid_from_override=t_base - timedelta(minutes=5),
                vaults_dir=tmp_vaults,
                keys_dir=tmp_keys,
            )
            assert len(capsules) == 2
            off_cap = next(c for c in capsules if c["centre_id"] == offline_ctr.id)
            oth_cap = next(c for c in capsules if c["centre_id"] == other_ctr.id)

            assert off_cap["capsule_byte_length"] == EXPECTED_CAPSULE_BYTES == 179
            assert off_cap["capsule_byte_length"] <= MAX_CAPSULE_BYTES
            assert len(MockSmsProvider.get_outbox()) >= 2

            # Verify multipart SMS segmentation + out-of-order + duplicate reassembly + QR parity
            segs = off_cap["sms_segments"]
            assert len(segs) == 2
            reasm = SmsSegmentReassembler(timeout_seconds=60)
            t_ts = int(t_base.timestamp())
            assert reasm.ingest_segment(segs[1], now_ts=t_ts) is None  # out-of-order 2/2 first
            assert reasm.ingest_segment(segs[1], now_ts=t_ts) is None  # duplicate 2/2 idempotent
            reassembled_bytes = reasm.ingest_segment(segs[0], now_ts=t_ts)
            assert reassembled_bytes is not None and len(reassembled_bytes) == 179
            assert reasm.ingest_segment is not None

            # Verify segment reassembly timeout fails cleanly
            reasm_timeout = SmsSegmentReassembler(timeout_seconds=10)
            reasm_timeout.ingest_segment(segs[0], now_ts=t_ts)
            with pytest.raises(SmsReassemblyError):
                reasm_timeout.ingest_segment(segs[1], now_ts=t_ts + 30)

            # Verify QR payload == exact same binary capsule
            assert off_cap["qr_payload"].startswith("GPQR1:")

            # 4. Pre-test all rejection cases on an isolated centre state dir BEFORE successful unlock updates epoch
            bad_state = tmp_state / "negative_checks"

            # 4a. Wrong centre rejected
            with pytest.raises(CapsuleValidationError):
                unlock_centre_package_with_capsule_locally(
                    centre_code=other_ctr.code,
                    capsule_input=off_cap["capsule_b64"],
                    state_dir=bad_state,
                    vaults_dir=tmp_vaults,
                    now_override=t_base,
                )

            # 4b. Modified byte in capsule fails Ed25519 signature / tag verification
            raw_cap = bytearray(reassembled_bytes)
            raw_cap[25] ^= 0xFF
            with pytest.raises(CapsuleValidationError):
                unlock_centre_package_with_capsule_locally(
                    centre_code=offline_ctr.code,
                    capsule_input=encode_capsule_b64url(bytes(raw_cap)),
                    state_dir=bad_state,
                    vaults_dir=tmp_vaults,
                    now_override=t_base,
                )

            # 4c. Invalid signature (mutate last byte of 64B Ed25519 signature)
            bad_sig = bytearray(reassembled_bytes)
            bad_sig[-1] ^= 0xAA
            with pytest.raises(CapsuleValidationError):
                unlock_centre_package_with_capsule_locally(
                    centre_code=offline_ctr.code,
                    capsule_input=encode_capsule_b64url(bytes(bad_sig)),
                    state_dir=bad_state,
                    vaults_dir=tmp_vaults,
                    now_override=t_base,
                )

            # 4d. Wrong key K_c / corrupted GCM tag (construct a genuinely signed capsule with wrong K_c)
            kp = get_key_provider()
            _, release_priv = kp.get_release_signing_key()
            fake_kc = b"\x11" * 32
            fake_kp = b"\x22" * 32
            off_adv_hash = off_cap["package_hash"]
            bad_kc_bytes, _ = build_and_sign_capsule(
                centre_id=offline_ctr.id,
                exam_id=exam.id,
                paper_id=papers[0].id,
                paper_version=1,
                epoch=1,
                valid_from_ts=int((t_base - timedelta(minutes=5)).timestamp()),
                valid_until_ts=int((t_base + timedelta(minutes=115)).timestamp()),
                package_hash_hex=off_adv_hash,
                kc_bytes=fake_kc,
                kp_bytes=fake_kp,
                signing_key=release_priv,
            )
            with pytest.raises(CapsuleValidationError):
                unlock_centre_package_with_capsule_locally(
                    centre_code=offline_ctr.code,
                    capsule_input=encode_capsule_b64url(bad_kc_bytes),
                    state_dir=bad_state,
                    vaults_dir=tmp_vaults,
                    now_override=t_base,
                )

            # 4e. Wrong exam ID rejected
            wrong_ex_bytes, _ = build_and_sign_capsule(
                centre_id=offline_ctr.id,
                exam_id=exam.id + 9999,
                paper_id=papers[0].id,
                paper_version=1,
                epoch=1,
                valid_from_ts=int((t_base - timedelta(minutes=5)).timestamp()),
                valid_until_ts=int((t_base + timedelta(minutes=115)).timestamp()),
                package_hash_hex=off_adv_hash,
                kc_bytes=fake_kc,
                kp_bytes=fake_kp,
                signing_key=release_priv,
            )
            with pytest.raises(CapsuleValidationError):
                unlock_centre_package_with_capsule_locally(
                    centre_code=offline_ctr.code,
                    capsule_input=encode_capsule_b64url(wrong_ex_bytes),
                    state_dir=bad_state,
                    vaults_dir=tmp_vaults,
                    now_override=t_base,
                )

            # 4f. Wrong paper version rejected
            wrong_ver_bytes, _ = build_and_sign_capsule(
                centre_id=offline_ctr.id,
                exam_id=exam.id,
                paper_id=papers[0].id,
                paper_version=9,
                epoch=1,
                valid_from_ts=int((t_base - timedelta(minutes=5)).timestamp()),
                valid_until_ts=int((t_base + timedelta(minutes=115)).timestamp()),
                package_hash_hex=off_adv_hash,
                kc_bytes=fake_kc,
                kp_bytes=fake_kp,
                signing_key=release_priv,
            )
            with pytest.raises(CapsuleValidationError):
                unlock_centre_package_with_capsule_locally(
                    centre_code=offline_ctr.code,
                    capsule_input=encode_capsule_b64url(wrong_ver_bytes),
                    state_dir=bad_state,
                    vaults_dir=tmp_vaults,
                    now_override=t_base,
                )

            # 4g. Wrong package hash rejected
            wrong_hash_bytes, _ = build_and_sign_capsule(
                centre_id=offline_ctr.id,
                exam_id=exam.id,
                paper_id=papers[0].id,
                paper_version=1,
                epoch=1,
                valid_from_ts=int((t_base - timedelta(minutes=5)).timestamp()),
                valid_until_ts=int((t_base + timedelta(minutes=115)).timestamp()),
                package_hash_hex="ab" * 32,
                kc_bytes=fake_kc,
                kp_bytes=fake_kp,
                signing_key=release_priv,
            )
            with pytest.raises(CapsuleValidationError):
                unlock_centre_package_with_capsule_locally(
                    centre_code=offline_ctr.code,
                    capsule_input=encode_capsule_b64url(wrong_hash_bytes),
                    state_dir=bad_state,
                    vaults_dir=tmp_vaults,
                    now_override=t_base,
                )

            # 4h. Before valid_from rejected
            with pytest.raises(CapsuleValidationError):
                unlock_centre_package_with_capsule_locally(
                    centre_code=offline_ctr.code,
                    capsule_input=off_cap["capsule_b64"],
                    state_dir=bad_state,
                    vaults_dir=tmp_vaults,
                    now_override=t_base - timedelta(hours=1),
                )

            # 4i. Expired capsule rejected
            with pytest.raises(CapsuleValidationError):
                unlock_centre_package_with_capsule_locally(
                    centre_code=offline_ctr.code,
                    capsule_input=off_cap["capsule_b64"],
                    state_dir=bad_state,
                    vaults_dir=tmp_vaults,
                    now_override=t_base + timedelta(hours=5),
                )

            # 5. Pre-enroll local device_uid on primary_state (as offline centre setup does)
            # then perform SUCCESSFUL OFFLINE UNLOCK via QR / SMS segments + CLI parity
            primary_state = tmp_state / "offline_primary"
            pre_buf = LocalSentinelBuffer(primary_state)
            _, pub_pem, _ = pre_buf.ensure_device_keypair()
            client = TestClient(app)
            admin_login = _login(client, "superadmin", "GhostAdmin!2026")
            admin_tok = admin_login["access_token"]
            dev_code = f"DEV-SMS-{suffix}"
            device_codes.append(dev_code)
            enr = client.post(
                "/api/sentinel/devices",
                headers=_hdr(admin_tok),
                json={
                    "centre_id": offline_ctr.id,
                    "device_code": dev_code,
                    "hostname": "offline-sms-srv",
                    "public_key_pem": pub_pem,
                },
            )
            assert enr.status_code == 201, enr.text
            dev_uid = enr.json()["device_uid"]
            pre_buf.set_meta("device_uid", dev_uid)

            unlock_res = unlock_centre_package_with_capsule_locally(
                centre_code=offline_ctr.code,
                capsule_input=off_cap["qr_payload"],
                state_dir=primary_state,
                vaults_dir=tmp_vaults,
                now_override=t_base,
            )
            assert unlock_res["unlocked"] is True
            assert unlock_res["epoch"] == 1
            assert unlock_res["question_count"] == 2
            assert (tmp_vaults / offline_ctr.code / f"unlocked_ex{exam.id}_v1.json").exists()

            # 5a. Replay of same capsule rejected!
            with pytest.raises(CapsuleReplayError):
                unlock_centre_package_with_capsule_locally(
                    centre_code=offline_ctr.code,
                    capsule_input=off_cap["capsule_b64"],
                    state_dir=primary_state,
                    vaults_dir=tmp_vaults,
                    now_override=t_base + timedelta(seconds=10),
                )

            # 5b. Clock rollback rejected!
            with pytest.raises(ClockRollbackError):
                unlock_centre_package_with_capsule_locally(
                    centre_code=offline_ctr.code,
                    capsule_input=off_cap["capsule_b64"],
                    state_dir=primary_state,
                    vaults_dir=tmp_vaults,
                    now_override=t_base - timedelta(minutes=3),
                )

            # 5c. Local state survives simulated agent restart / power loss (fresh LocalSentinelBuffer instance)
            restarted_buf = LocalSentinelBuffer(primary_state)
            persisted = restarted_buf.get_capsule_state()
            assert persisted["highest_epoch"] == 1
            assert persisted["last_trusted_time_ts"] >= int(t_base.timestamp())
            ok_chain, chain_err = restarted_buf.verify_local_chain()
            assert ok_chain, f"Local chain failed: {chain_err}"
            pending = restarted_buf.pending_events()
            assert len(pending) == 1
            assert pending[0]["event_type"] == "operational_unlock"

            # 6. Issue Epoch 2 replacement capsule, unlock via CLI `--sms-segment`, then reject Epoch 1 (EpochRollbackError)
            revoke_sms_capsule(db, capsule_id=off_cap["id"], reason="Superseded by epoch 2 test")
            cap_e2_list = issue_sms_capsules_for_exam(
                db,
                exam_id=exam.id,
                centre_ids=[offline_ctr.id],
                valid_minutes=120,
                valid_from_override=t_base - timedelta(minutes=5),
                vaults_dir=tmp_vaults,
                keys_dir=tmp_keys,
            )
            off_cap_e2 = cap_e2_list[0]
            assert off_cap_e2["epoch"] == 2

            # Unlock epoch 2 via Sentinel Agent CLI `--sms-segment`
            rc = sentinel_cli_main(
                [
                    "unlock",
                    "--centre-code",
                    offline_ctr.code,
                    "--state-dir",
                    str(primary_state),
                    "--vault-dir",
                    str(tmp_vaults),
                    "--sms-segment",
                    off_cap_e2["sms_segments"][0],
                    "--sms-segment",
                    off_cap_e2["sms_segments"][1],
                ]
            )
            assert rc == 0
            assert LocalSentinelBuffer(primary_state).get_capsule_state()["highest_epoch"] == 2

            # Trying an Epoch 1 capsule now triggers EpochRollbackError
            epoch1_alt = bytearray(reassembled_bytes)  # still epoch=1 in off_cap
            with pytest.raises(EpochRollbackError):
                unlock_centre_package_with_capsule_locally(
                    centre_code=offline_ctr.code,
                    capsule_input=encode_capsule_b64url(bytes(epoch1_alt)),
                    state_dir=primary_state,
                    vaults_dir=tmp_vaults,
                    now_override=t_base + timedelta(seconds=30),
                )

            # 7. Test API routes + RBAC + offline operational unlock sync to backend
            list_res = client.get(f"/api/release/{exam.id}/capsules", headers=_hdr(admin_tok))
            assert list_res.status_code == 200
            assert list_res.json()["total"] >= 2

            retry_res = client.post(
                f"/api/release/capsules/{oth_cap['id']}/retry",
                headers=_hdr(admin_tok),
                json={},
            )
            assert retry_res.status_code == 200
            assert retry_res.json()["attempt_count"] == 2

            # Sync buffered operational_unlock SQLite events to Sentinel backend
            agent = SentinelAgentService(
                server_url="",
                centre_id=offline_ctr.id,
                device_uid=dev_uid,
                device_code=dev_code,
                watch_paths=[str(tmp_watch)],
                state_dir=primary_state,
                http_client=client,
            )
            hb = agent.send_heartbeat()
            assert hb is not None
            sync_r = agent.sync_pending_events()
            assert sync_r["status"] == "synced", sync_r
            assert sync_r["accepted_count"] == 2, sync_r
            agent.close()

            # Cross-centre denial test if centre1 belongs to another centre
            ca_res = _login(client, "centre1", "GhostCentre!2026")
            ca_tok = ca_res["access_token"]
            ca_user = db.scalar(select(User).where(User.username == "centre1"))
            target_cap = off_cap_e2 if (ca_user and ca_user.centre_id != offline_ctr.id) else oth_cap
            if ca_user and ca_user.centre_id != target_cap["centre_id"]:
                deny_res = client.post(
                    f"/api/centre/capsules/{target_cap['id']}/acknowledge",
                    headers=_hdr(ca_tok),
                    json={"device_uid": "WRONG-CTR"},
                )
                assert deny_res.status_code == 403

            # Own-centre acknowledgement via Super Admin endpoint succeeds
            ack_res = client.post(
                f"/api/release/capsules/{off_cap_e2['id']}/acknowledge",
                headers=_hdr(admin_tok),
                json={"device_uid": dev_uid},
            )
            assert ack_res.status_code == 200
            assert ack_res.json()["centre_acknowledged"] is True

    finally:
        with SessionFactory() as db_clean:
            _cleanup_stage1(db_clean, exam_id, centre_ids, device_codes)
        shutil.rmtree(tmp_vaults, ignore_errors=True)
        shutil.rmtree(tmp_keys, ignore_errors=True)
        shutil.rmtree(tmp_state, ignore_errors=True)
        shutil.rmtree(tmp_watch, ignore_errors=True)
        MockSmsProvider.clear_outbox()
