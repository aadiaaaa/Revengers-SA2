"""Stage 7: Two-Person Local Unlock Co-Sign & Silent Duress PIN service."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Any
import uuid

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Centre,
    CentreUnlockCosignSession,
    Exam,
    ForensicCase,
    Paper,
    SecurityIncident,
    User,
)
from app.services.integrity import canonical_json_bytes, sha256_hex
from app.services.key_manager import get_key_provider
from app.services.rbac_service import record_audit_log, verify_password

COSIGN_DOMAIN_TAG = b"GHOST-COSIGN-V1"


def hash_duress_pin(pin: str) -> str:
    cleaned = pin.strip()
    if len(cleaned) < 6:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Duress PIN must be at least 6 characters long.",
        )
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(cleaned.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${base64.b64encode(salt).decode('ascii')}${base64.b64encode(dk).decode('ascii')}"


def set_user_duress_pin(db: Session, *, user: User, duress_pin: str) -> dict[str, Any]:
    cleaned = duress_pin.strip()
    if len(cleaned) < 6:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Duress PIN must be at least 6 characters long.",
        )
    if verify_password(cleaned, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Duress PIN must differ from normal login password.",
        )
    user.duress_pin_hash = hash_duress_pin(cleaned)
    record_audit_log(
        db,
        action="centre_duress_pin_configured",
        resource_type="user",
        resource_id=user.id,
        actor_user=user,
        centre_id=user.centre_id,
        outcome="success",
        details={"duress_pin_configured": True},
    )
    db.commit()
    return {"configured": True, "username": user.username}


def _safe_cosign_dict(row: CentreUnlockCosignSession) -> dict[str, Any]:
    # Deliberately excludes `duress_triggered` so centre/invigilator UIs receive ZERO indication of silent alarm.
    now_utc = datetime.now(timezone.utc)
    st = row.status
    if st == "pending_invigilator" and row.expires_at < now_utc:
        st = "expired"
    return {
        "id": row.id,
        "session_code": row.session_code,
        "exam_id": row.exam_id,
        "centre_id": row.centre_id,
        "paper_id": row.paper_id,
        "paper_version": row.paper_version,
        "challenge_nonce": row.challenge_nonce,
        "centre_admin_signed_at": row.centre_admin_signed_at.isoformat() if row.centre_admin_signed_at else None,
        "invigilator_signed_at": row.invigilator_signed_at.isoformat() if row.invigilator_signed_at else None,
        "consumed": row.consumed,
        "expires_at": row.expires_at.isoformat(),
        "status": st,
        "cosign_bundle": row.cosign_bundle_json if st == "approved" else None,
        "created_at": row.created_at.isoformat(),
    }


def _emit_silent_duress_alarm(
    db: Session,
    *,
    centre: Centre,
    exam: Exam,
    paper: Paper,
    admin_user: User,
    session_code: str,
) -> None:
    inc = SecurityIncident(
        incident_uid=str(uuid.uuid4()),
        incident_code=f"DURESS-{secrets.token_hex(4).upper()}",
        centre_id=centre.id,
        paper_id=paper.id,
        paper_version=paper.current_version or 1,
        exam_id=exam.id,
        title=f"SILENT DURESS ALARM triggered during unlock at {centre.code}",
        summary=(
            f"Centre administrator {admin_user.username} authenticated unlock session {session_code} using "
            f"configured Duress PIN. Unlock workflow continued normally to avoid alerting local coercer; "
            f"immediate Super Admin & Forensic Investigator review required."
        ),
        category="duress_pin_silent_alarm",
        severity="critical",
        escalation_level=4,
        escalation_label="critical_escalation",
        status="open",
        event_count=1,
        flagged_centre=True,
        confirmed_compromise=False,
    )
    db.add(inc)
    db.flush()

    fcase = ForensicCase(
        case_uid=str(uuid.uuid4()),
        case_code=f"FC-DURESS-{secrets.token_hex(3).upper()}",
        incident_id=inc.id,
        exam_id=exam.id,
        centre_id=centre.id,
        paper_id=paper.id,
        paper_version=paper.current_version or 1,
        title=f"Coercion / Duress Unlock Investigation — {centre.code}",
        description=(
            f"Automatically opened from silent duress PIN entry by {admin_user.username} during unlock co-sign "
            f"session {session_code}."
        ),
        severity="critical",
        status="open",
    )
    db.add(fcase)

    record_audit_log(
        db,
        action="duress_pin_silent_alarm",
        resource_type="security_incident",
        resource_id=inc.incident_code,
        actor_user=admin_user,
        centre_id=centre.id,
        outcome="success",
        details={
            "incident_code": inc.incident_code,
            "forensic_case_code": fcase.case_code,
            "session_code": session_code,
            "exam_id": exam.id,
            "paper_id": paper.id,
            "silent_delivery": True,
        },
    )


def initiate_cosign_unlock(
    db: Session,
    *,
    centre_admin_user: User,
    centre_id: int,
    exam_id: int,
    paper_id: int,
    paper_version: int = 1,
    pin_or_password: str,
    ttl_seconds: int = 900,
) -> dict[str, Any]:
    if centre_admin_user.role_code != "CENTRE_ADMIN" or centre_admin_user.centre_id != centre_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an active CENTRE_ADMIN belonging to this centre may initiate unlock co-signing.",
        )

    exam = db.get(Exam, exam_id)
    paper = db.get(Paper, paper_id)
    centre = db.get(Centre, centre_id)
    if exam is None or paper is None or centre is None or paper.centre_id != centre_id or paper.exam_id != exam_id:
        raise HTTPException(status_code=404, detail="Examination paper for this centre was not found.")

    normal_ok = verify_password(pin_or_password, centre_admin_user.password_hash)
    duress_ok = bool(
        centre_admin_user.duress_pin_hash and verify_password(pin_or_password, centre_admin_user.duress_pin_hash)
    )
    if not normal_ok and not duress_ok:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid password or PIN.")

    now_utc = datetime.now(timezone.utc)
    sess = CentreUnlockCosignSession(
        session_code=f"CS-{centre.code}-{secrets.token_hex(4).upper()}",
        exam_id=exam_id,
        centre_id=centre_id,
        paper_id=paper_id,
        paper_version=paper_version,
        challenge_nonce=secrets.token_hex(16),
        centre_admin_user_id=centre_admin_user.id,
        centre_admin_signed_at=now_utc,
        duress_triggered=bool(duress_ok and not normal_ok),
        consumed=False,
        expires_at=now_utc + timedelta(seconds=max(60, min(3600, ttl_seconds))),
        status="pending_invigilator",
    )
    db.add(sess)
    db.flush()

    if sess.duress_triggered:
        _emit_silent_duress_alarm(
            db,
            centre=centre,
            exam=exam,
            paper=paper,
            admin_user=centre_admin_user,
            session_code=sess.session_code,
        )
    else:
        record_audit_log(
            db,
            action="cosign_unlock_initiated",
            resource_type="cosign_unlock_session",
            resource_id=sess.session_code,
            actor_user=centre_admin_user,
            centre_id=centre_id,
            outcome="success",
            details={"paper_id": paper_id, "paper_version": paper_version},
        )
    db.commit()
    db.refresh(sess)
    return _safe_cosign_dict(sess)


def approve_invigilator_cosign(
    db: Session,
    *,
    session_code: str,
    invigilator_user: User,
    invigilator_password: str,
) -> dict[str, Any]:
    if invigilator_user.role_code != "INVIGILATOR" or invigilator_user.centre_id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="INVIGILATOR role required.")

    sess = db.scalar(
        select(CentreUnlockCosignSession).where(CentreUnlockCosignSession.session_code == session_code.strip())
    )
    if sess is None:
        raise HTTPException(status_code=404, detail="Co-sign unlock session not found.")
    if sess.centre_id != invigilator_user.centre_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-centre invigilator co-sign rejected.",
        )
    if invigilator_user.id == sess.centre_admin_user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Two distinct identities are required for co-signed unlock.",
        )
    now_utc = datetime.now(timezone.utc)
    if sess.expires_at < now_utc or sess.status == "expired":
        sess.status = "expired"
        db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Co-sign session has expired.")
    if sess.consumed or sess.status != "pending_invigilator":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Co-sign session is already '{sess.status}'.",
        )
    if not verify_password(invigilator_password, invigilator_user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid invigilator password.")

    kp = get_key_provider()
    payload = {
        "session_code": sess.session_code,
        "exam_id": sess.exam_id,
        "centre_id": sess.centre_id,
        "paper_id": sess.paper_id,
        "paper_version": sess.paper_version,
        "challenge_nonce": sess.challenge_nonce,
        "centre_admin_user_id": sess.centre_admin_user_id,
        "invigilator_user_id": invigilator_user.id,
        "issued_at_ts": int(now_utc.timestamp()),
        "expires_at_ts": int(sess.expires_at.timestamp()),
    }
    _, signing_priv_key = kp.get_signing_key()
    raw_msg = COSIGN_DOMAIN_TAG + canonical_json_bytes(payload)
    sig_b64 = base64.b64encode(signing_priv_key.sign(raw_msg)).decode("ascii")
    bundle = {"payload": payload, "signature_b64": sig_b64, "token_sha256": sha256_hex(raw_msg)}

    sess.invigilator_user_id = invigilator_user.id
    sess.invigilator_signed_at = now_utc
    sess.cosign_token_hash = bundle["token_sha256"]
    sess.cosign_bundle_json = bundle
    sess.status = "approved"

    record_audit_log(
        db,
        action="cosign_unlock_invigilator_approved",
        resource_type="cosign_unlock_session",
        resource_id=sess.session_code,
        actor_user=invigilator_user,
        centre_id=sess.centre_id,
        outcome="success",
        details={"paper_id": sess.paper_id, "paper_version": sess.paper_version},
    )
    db.commit()
    db.refresh(sess)
    return _safe_cosign_dict(sess)


def list_centre_cosign_sessions(db: Session, *, centre_id: int) -> list[dict[str, Any]]:
    rows = list(
        db.scalars(
            select(CentreUnlockCosignSession)
            .where(CentreUnlockCosignSession.centre_id == centre_id)
            .order_by(CentreUnlockCosignSession.id.desc())
            .limit(40)
        ).all()
    )
    return [_safe_cosign_dict(r) for r in rows]


def verify_and_consume_cosign_bundle_locally(
    *,
    cosign_bundle: dict[str, Any],
    centre_id: int,
    exam_id: int,
    paper_id: int,
    paper_version: int,
    authority_pub_obj: Ed25519PublicKey,
    buf: Any,
    now_ts: int,
    epoch: int = 0,
) -> str:
    """Offline cryptographic & single-use SQLite anti-replay verifier for two-person co-sign bundles."""
    if not isinstance(cosign_bundle, dict) or "payload" not in cosign_bundle or "signature_b64" not in cosign_bundle:
        raise ValueError("Malformed two-person co-sign bundle.")
    payload = cosign_bundle["payload"]
    sig_bytes = base64.b64decode(cosign_bundle["signature_b64"])
    raw_msg = COSIGN_DOMAIN_TAG + canonical_json_bytes(payload)
    try:
        authority_pub_obj.verify(sig_bytes, raw_msg)
    except InvalidSignature as exc:
        raise ValueError("Two-person co-sign Ed25519 signature invalid.") from exc

    if int(payload.get("centre_id", -1)) != int(centre_id):
        raise ValueError("Two-person co-sign bundle centre mismatch.")
    if int(payload.get("exam_id", -1)) != int(exam_id) or int(payload.get("paper_id", -1)) != int(paper_id):
        raise ValueError("Two-person co-sign bundle exam/paper mismatch.")
    if int(payload.get("paper_version", -1)) != int(paper_version):
        raise ValueError("Two-person co-sign bundle paper_version mismatch.")
    if payload.get("centre_admin_user_id") == payload.get("invigilator_user_id"):
        raise ValueError("Two-person co-sign requires distinct admin & invigilator identities.")
    if now_ts > int(payload.get("expires_at_ts", 0)):
        raise ValueError("Two-person co-sign authorization has expired.")

    tok_hash = sha256_hex(raw_msg)
    if buf.is_cosign_consumed(tok_hash):
        raise ValueError("Replayed two-person co-sign authorization rejected locally.")
    buf.record_cosign_consumed(tok_hash, epoch=epoch)
    return tok_hash
