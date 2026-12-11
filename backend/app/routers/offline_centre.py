"""Phase 4: offline examination centre node — provisioning and post-exam reconciliation.

Both endpoints are authenticated with the existing Sentinel device scheme (enrolled
Ed25519 device key, timestamp window, single-use nonce) and are bound to the device's
centre. Provisioning additionally requires the centre administrator's credentials.

Nothing here releases a paper: the provisioning bundle carries only the encrypted
advance package and the centre key store written by the existing Stage 1 advance
provisioning. The paper can only be decrypted on the node with a release capsule that
is issued after the existing 3-of-5 trustee authorization.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import os
from typing import Any, Literal

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import (
    AuditLog,
    Centre,
    Exam,
    ExaminationAssignment,
    ExamSession,
    Incident,
    Invigilator,
    SecurityDevice,
    Student,
    User,
)
from app.routers.sentinel import _authenticate_agent
from app.services.offline_records import canonical, record_hash
from app.services.rbac_service import record_audit_log, verify_password

router = APIRouter(prefix="/api/sentinel/agent", tags=["offline-centre"])

PROVISION_INFO = b"GHOST-OFFLINE-CENTRE-PROVISION-V1"


# ---------------------------------------------------------------------------
# Provisioning
# ---------------------------------------------------------------------------


class ProvisionIn(BaseModel):
    exam_id: int
    admin_identifier: str = Field(min_length=2, max_length=120)
    admin_password: str = Field(min_length=1, max_length=256)
    x25519_public_key_b64: str = Field(min_length=40, max_length=64)


def _vault_dir(centre_code: str):
    from app.services.sms_capsule import _centre_vault_path

    return _centre_vault_path(centre_code, settings.centre_vaults_dir)


@router.post("/offline-provisioning")
def offline_provisioning(
    payload: ProvisionIn,
    device: SecurityDevice = Depends(_authenticate_agent),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    centre = db.get(Centre, device.centre_id)
    exam = db.get(Exam, payload.exam_id)
    if centre is None or exam is None:
        raise HTTPException(status_code=404, detail="Centre or exam not found.")

    ident = payload.admin_identifier.strip().lower()
    admin = db.scalar(select(User).where(or_(User.username == ident, User.email == ident)))
    if (
        admin is None
        or not verify_password(payload.admin_password, admin.password_hash)
        or admin.role_code != "CENTRE_ADMIN"
        or admin.centre_id != centre.id
        or admin.status != "active"
        or not admin.is_active
    ):
        record_audit_log(
            db,
            action="offline_provisioning_denied",
            resource_type="security_device",
            resource_id=device.device_uid,
            actor_username=ident,
            actor_role="CENTRE_ADMIN",
            centre_id=centre.id,
            outcome="denied",
            details={"reason": "centre_admin_auth_failed"},
            commit=True,
        )
        raise HTTPException(status_code=403, detail="Centre administrator authorization failed for this device's centre.")

    c_dir = _vault_dir(centre.code)
    kc_file = c_dir / "kc_keystore.json"
    adv_files = sorted(c_dir.glob(f"sms_advance_package_ex{exam.id}_v*.json"))
    if not kc_file.exists() or not adv_files:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Centre {centre.code} has no advance provisioning for exam {exam.code}. "
                "Super Admin must run SMS advance provisioning (Release Control) first."
            ),
        )

    sessions = list(
        db.scalars(
            select(ExamSession).where(ExamSession.centre_id == centre.id, ExamSession.exam_id == exam.id)
        ).all()
    )
    session_ids = [s.id for s in sessions]
    rows = (
        db.execute(
            select(ExaminationAssignment, Student, User)
            .join(Student, ExaminationAssignment.student_id == Student.id)
            .join(User, User.id == Student.user_id)
            .where(ExaminationAssignment.session_id.in_(session_ids or [-1]))
        ).all()
        if hasattr(Student, "user_id")
        else []
    )
    staff = list(
        db.scalars(
            select(User).where(
                User.centre_id == centre.id,
                User.role_code.in_(("CENTRE_ADMIN", "INVIGILATOR")),
                User.status == "active",
            )
        ).all()
    )
    # Invigilators may be bound through the invigilators table only.
    inv_user_ids = [
        i.user_id for i in db.scalars(select(Invigilator).where(Invigilator.centre_id == centre.id)).all()
    ]
    if inv_user_ids:
        staff_ids = {u.id for u in staff}
        staff += [
            u
            for u in db.scalars(select(User).where(User.id.in_(inv_user_ids), User.status == "active")).all()
            if u.id not in staff_ids
        ]

    sess_map = {s.id: s for s in sessions}
    bundle = {
        "format": "GHOST-OFFLINE-CENTRE-BUNDLE-V1",
        "issued_at": datetime.now(timezone.utc).isoformat(),
        "device_uid": device.device_uid,
        "centre": {
            "id": centre.id,
            "code": centre.code,
            "name": centre.name,
            "connectivity_mode": centre.connectivity_mode,
        },
        "exam": {"id": exam.id, "code": exam.code, "title": exam.title},
        "vault_files": {
            "kc_keystore.json": kc_file.read_text(encoding="utf-8"),
            **{f.name: f.read_text(encoding="utf-8") for f in adv_files},
        },
        "assignments": [
            {
                "assignment_id": a.id,
                "session_id": a.session_id,
                "session_code": sess_map[a.session_id].session_code,
                "session_title": sess_map[a.session_id].title,
                "room_code": sess_map[a.session_id].room_code,
                "scheduled_start": sess_map[a.session_id].scheduled_start.isoformat(),
                "duration_minutes": sess_map[a.session_id].duration_minutes,
                "instructions": getattr(sess_map[a.session_id], "instructions", "") or "",
                "seat_number": a.seat_number,
                "submission_status": a.submission_status,
                "responses": a.responses_json or {},
                "student": {
                    "id": st.id,
                    "candidate_code": st.candidate_code,
                    "roll_number": st.roll_number,
                    "full_name": st.full_name,
                },
                "user": {
                    "id": u.id,
                    "username": u.username,
                    "email": u.email,
                    "full_name": u.full_name,
                    "role_code": u.role_code,
                    "password_hash": u.password_hash,
                    "active": bool(u.is_active and u.status == "active"),
                },
            }
            for a, st, u in rows
        ],
        "staff": [
            {
                "id": u.id,
                "username": u.username,
                "email": u.email,
                "full_name": u.full_name,
                "role_code": u.role_code,
                "password_hash": u.password_hash,
            }
            for u in staff
        ],
    }

    # Encrypt the bundle to the node's ephemeral X25519 key (ECDH + HKDF-SHA256 + AES-256-GCM),
    # bound to the device and centre via AAD. Only that node process can open it.
    try:
        node_pub = X25519PublicKey.from_public_bytes(base64.b64decode(payload.x25519_public_key_b64))
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Invalid X25519 public key.") from exc
    eph = X25519PrivateKey.generate()
    shared = eph.exchange(node_pub)
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=PROVISION_INFO).derive(shared)
    nonce = os.urandom(12)
    aad = canonical({"device_uid": device.device_uid, "centre_id": centre.id, "exam_id": exam.id})
    plaintext = canonical(bundle)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, aad)

    record_audit_log(
        db,
        action="offline_centre_provisioned",
        resource_type="security_device",
        resource_id=device.device_uid,
        actor_user=admin,
        centre_id=centre.id,
        outcome="success",
        details={
            "exam_id": exam.id,
            "assignments": len(bundle["assignments"]),
            "packages": [f.name for f in adv_files],
            "bundle_sha256": hashlib.sha256(plaintext).hexdigest(),
        },
        commit=True,
    )
    return {
        "server_x25519_public_key_b64": base64.b64encode(
            eph.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        ).decode("ascii"),
        "nonce_b64": base64.b64encode(nonce).decode("ascii"),
        "aad": aad.decode("utf-8"),
        "ciphertext_b64": base64.b64encode(ciphertext).decode("ascii"),
        "bundle_sha256": hashlib.sha256(plaintext).hexdigest(),
    }


# ---------------------------------------------------------------------------
# Post-exam reconciliation
# ---------------------------------------------------------------------------


class ExamRecordIn(BaseModel):
    seq: int = Field(ge=1)
    uid: str = Field(min_length=8, max_length=64)
    type: Literal[
        "exam_started",
        "answers_saved",
        "exam_submitted",
        "security_event",
        "authorized_exit",
        "staff_action",
        "student_login",
    ]
    assignment_id: int | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    prev_hash: str = Field(min_length=64, max_length=64)
    hash: str = Field(min_length=64, max_length=64)


class ExamSyncIn(BaseModel):
    sync_batch_id: str = Field(min_length=4, max_length=64)
    pending_before: int | None = Field(default=None, ge=0)
    records: list[ExamRecordIn] = Field(max_length=500)


def _parse_ts(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


@router.post("/exam-sync")
def sync_offline_exam_records(
    payload: ExamSyncIn,
    device: SecurityDevice = Depends(_authenticate_agent),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    counts = {"accepted": 0, "duplicate": 0, "rejected": 0}

    for rec in sorted(payload.records, key=lambda r: r.seq):
        rd = rec.model_dump()
        # Integrity: every record must hash-chain from its predecessor.
        if record_hash(rec.prev_hash, rd) != rec.hash:
            results.append({"uid": rec.uid, "status": "rejected", "reason": "hash_mismatch"})
            counts["rejected"] += 1
            continue

        already = db.scalar(
            select(AuditLog.id).where(
                AuditLog.action == "offline_record_synced", AuditLog.resource_id == rec.uid
            )
        )
        if already is not None:
            results.append({"uid": rec.uid, "status": "duplicate"})
            counts["duplicate"] += 1
            continue

        assign = db.get(ExaminationAssignment, rec.assignment_id) if rec.assignment_id else None
        if rec.assignment_id is not None and (assign is None or assign.centre_id != device.centre_id):
            results.append({"uid": rec.uid, "status": "rejected", "reason": "centre_binding"})
            counts["rejected"] += 1
            continue

        note = None
        p = rec.payload
        if rec.type in ("answers_saved", "exam_submitted", "exam_started") and assign is not None:
            if assign.submission_status == "submitted" and rec.type != "exam_started":
                note = "central_already_submitted"
            else:
                if rec.type == "exam_started":
                    if assign.started_at is None:
                        assign.started_at = _parse_ts(p.get("started_at"))
                        assign.expires_at = _parse_ts(p.get("expires_at"))
                    if assign.submission_status == "not_started":
                        assign.submission_status = "in_progress"
                else:
                    responses = {
                        str(k): v for k, v in (p.get("responses") or {}).items() if v in ("A", "B", "C", "D")
                    }
                    assign.responses_json = responses
                    if p.get("question_timings"):
                        assign.question_timings_json = p["question_timings"]
                    if rec.type == "exam_submitted":
                        assign.submission_status = "submitted"
                        assign.submitted_at = _parse_ts(p.get("submitted_at")) or datetime.now(timezone.utc)
                    elif assign.submission_status == "not_started":
                        assign.submission_status = "in_progress"
        elif rec.type == "security_event" and assign is not None:
            db.add(
                Incident(
                    incident_code=f"OFF-{rec.uid[:12].upper()}",
                    centre_id=device.centre_id,
                    session_id=assign.session_id,
                    student_id=assign.student_id,
                    severity=str(p.get("severity", "medium"))[:16],
                    category="lockdown_violation",
                    title=str(p.get("title", "Offline lockdown event"))[:160],
                    description=(
                        f"[offline centre] {p.get('description', '')} (local_time={rec.created_at})"
                    )[:2000],
                    status="open",
                )
            )

        record_audit_log(
            db,
            action="offline_record_synced",
            resource_type="offline_exam_record",
            resource_id=rec.uid,
            actor_username=f"centre-node:{device.device_uid[:8]}",
            actor_role="CENTRE_NODE",
            centre_id=device.centre_id,
            outcome="success",
            details={
                "type": rec.type,
                "seq": rec.seq,
                "hash": rec.hash,
                "assignment_id": rec.assignment_id,
                "batch": payload.sync_batch_id,
                "local_created_at": rec.created_at,
                "note": note,
            },
        )
        db.commit()
        results.append({"uid": rec.uid, "status": "accepted", "note": note})
        counts["accepted"] += 1

    # Batch summary for the Operations Monitor (last sync result per device).
    reasons: dict[str, int] = {}
    for r in results:
        if r["status"] == "rejected":
            reasons[r.get("reason", "unknown")] = reasons.get(r.get("reason", "unknown"), 0) + 1
    device.last_sync_at = datetime.now(timezone.utc)
    record_audit_log(
        db,
        action="offline_sync_batch",
        resource_type="security_device",
        resource_id=device.device_uid,
        actor_username=f"centre-node:{device.device_uid[:8]}",
        actor_role="CENTRE_NODE",
        centre_id=device.centre_id,
        outcome="success" if counts["rejected"] == 0 else "error",
        details={**counts, "batch": payload.sync_batch_id, "pending_before": payload.pending_before,
                 "rejected_reasons": reasons},
    )
    db.commit()
    return {
        "sync_batch_id": payload.sync_batch_id,
        "accepted_count": counts["accepted"],
        "duplicate_count": counts["duplicate"],
        "rejected_count": counts["rejected"],
        "results": results,
        "synced_at": datetime.now(timezone.utc).isoformat(),
    }
