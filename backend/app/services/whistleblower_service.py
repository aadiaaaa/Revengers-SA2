"""Stage 8: Anonymous Whistleblower Intake, Signed Receipt & Investigator Triage Service."""

from __future__ import annotations

import base64
from collections import deque
from datetime import datetime, timezone
import secrets
import time
from typing import Any
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Centre,
    Exam,
    ForensicCase,
    ForensicEvidence,
    Question,
    User,
    WhistleblowerReport,
)
from app.services.forensics_service import (
    _append_custody_event,
    compute_evidence_integrity_hash,
)
from app.services.integrity import canonical_json_bytes, sha256_hex
from app.services.key_manager import get_key_provider
from app.services.rbac_service import record_audit_log
from app.services.sentinel_chain import normalize_utc_iso

RECEIPT_DOMAIN_TAG = b"GHOST-WB-RECEIPT-V1"
_RATE_LIMIT_WINDOW_S = 60.0
_RATE_LIMIT_MAX_PER_MIN = 20
_SUBMISSION_TIMESTAMPS: deque[float] = deque()


def check_anonymous_rate_limit() -> None:
    """In-memory global sliding window limiter without storing any submitter IP or User-Agent in PostgreSQL."""
    now = time.monotonic()
    while _SUBMISSION_TIMESTAMPS and (now - _SUBMISSION_TIMESTAMPS[0]) > _RATE_LIMIT_WINDOW_S:
        _SUBMISSION_TIMESTAMPS.popleft()
    if len(_SUBMISSION_TIMESTAMPS) >= _RATE_LIMIT_MAX_PER_MIN:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many whistleblower submissions in this interval; retry shortly.",
        )
    _SUBMISSION_TIMESTAMPS.append(now)


def _match_questions_from_text(db: Session, *, summary_text: str, excerpt: str | None) -> list[int]:
    combined = " ".join(f"{summary_text}\n{excerpt or ''}".lower().split())
    if len(combined) < 16:
        return []
    matched: list[int] = []
    rows = db.execute(
        select(Question.id, Question.stem).where(Question.status == "active").order_by(Question.id.asc())
    ).all()
    for q_id, q_stem in rows:
        stem_norm = " ".join((q_stem or "").lower().split())
        if len(stem_norm) >= 18 and stem_norm[:32] in combined:
            matched.append(int(q_id))
    return matched


def submit_whistleblower_report(
    db: Session,
    *,
    category: str,
    summary_text: str,
    exam_id: int | None = None,
    centre_code_hint: str | None = None,
    attachment_excerpt: str | None = None,
    attachment_bytes: bytes | None = None,
) -> dict[str, Any]:
    check_anonymous_rate_limit()
    if exam_id is not None and db.get(Exam, exam_id) is None:
        raise HTTPException(status_code=404, detail="Referenced examination not found.")

    tracking_code = f"WBTRK-{secrets.token_hex(8).upper()}"
    tracking_hash = sha256_hex(tracking_code.encode("utf-8"))
    report_code = f"WB-{secrets.token_hex(4).upper()}"
    att_sha = sha256_hex(attachment_bytes) if attachment_bytes else (
        sha256_hex(attachment_excerpt.encode("utf-8")) if attachment_excerpt else None
    )

    matched_qids = _match_questions_from_text(
        db,
        summary_text=summary_text,
        excerpt=attachment_excerpt,
    )

    kp = get_key_provider()
    _, priv_key = kp.get_signing_key()
    receipt_payload = {
        "report_code": report_code,
        "tracking_hash": tracking_hash,
        "category": category,
        "attachment_sha256": att_sha,
    }
    sig_b64 = base64.b64encode(
        priv_key.sign(RECEIPT_DOMAIN_TAG + canonical_json_bytes(receipt_payload))
    ).decode("ascii")

    row = WhistleblowerReport(
        report_code=report_code,
        tracking_hash=tracking_hash,
        exam_id=exam_id,
        centre_code_hint=centre_code_hint.strip() if centre_code_hint else None,
        category=category.strip(),
        summary_text=summary_text.strip(),
        attachment_sha256=att_sha,
        attachment_excerpt=attachment_excerpt.strip() if attachment_excerpt else None,
        matched_question_ids_json=matched_qids,
        receipt_signature_b64=sig_b64,
        status="submitted",
    )
    db.add(row)
    db.flush()

    # Record privacy-preserving audit event (explicitly zero IP, zero headers, zero user identity)
    record_audit_log(
        db,
        action="whistleblower_report_received",
        resource_type="whistleblower_report",
        resource_id=report_code,
        actor_username="anonymous_intake",
        actor_role="PUBLIC_ANONYMOUS",
        outcome="success",
        details={
            "category": category,
            "matched_question_count": len(matched_qids),
            "pii_stored": False,
        },
    )
    db.commit()
    db.refresh(row)
    return {
        "report_code": row.report_code,
        "tracking_code": tracking_code,
        "status": row.status,
        "attachment_sha256": row.attachment_sha256,
        "receipt_signature_b64": row.receipt_signature_b64,
        "submitted_at": row.created_at.isoformat(),
    }


def lookup_whistleblower_status(db: Session, *, tracking_code: str) -> dict[str, Any]:
    thash = sha256_hex(tracking_code.strip().encode("utf-8"))
    row = db.scalar(select(WhistleblowerReport).where(WhistleblowerReport.tracking_hash == thash))
    if row is None:
        raise HTTPException(status_code=404, detail="Invalid tracking code or report not found.")
    return {
        "report_code": row.report_code,
        "category": row.category,
        "status": row.status,
        "linked_case_id": row.linked_case_id,
        "reviewer_note": row.reviewer_note,
        "submitted_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
    }


def list_whistleblower_reports(db: Session) -> list[dict[str, Any]]:
    rows = list(db.scalars(select(WhistleblowerReport).order_by(WhistleblowerReport.id.desc()).limit(100)).all())
    return [
        {
            "id": r.id,
            "report_code": r.report_code,
            "exam_id": r.exam_id,
            "centre_code_hint": r.centre_code_hint,
            "category": r.category,
            "summary_text": r.summary_text,
            "attachment_sha256": r.attachment_sha256,
            "matched_question_ids": r.matched_question_ids_json or [],
            "status": r.status,
            "linked_case_id": r.linked_case_id,
            "reviewed_by": r.reviewed_by,
            "reviewer_note": r.reviewer_note,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


def triage_whistleblower_report(
    db: Session,
    *,
    report_id: int,
    new_status: str,
    note: str | None = None,
    link_case_id: int | None = None,
    create_case: bool = False,
    actor_user: User | None = None,
    actor_username: str = "investigator",
) -> dict[str, Any]:
    row = db.get(WhistleblowerReport, report_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Whistleblower report not found.")

    target_case: ForensicCase | None = None
    if link_case_id is not None:
        target_case = db.get(ForensicCase, link_case_id)
        if target_case is None:
            raise HTTPException(status_code=404, detail="Target forensic case not found.")
    elif create_case or new_status == "linked_to_case":
        ctr_id = None
        if row.centre_code_hint:
            ctr = db.scalar(select(Centre).where(Centre.code == row.centre_code_hint.strip()))
            if ctr:
                ctr_id = ctr.id
        target_case = ForensicCase(
            case_uid=str(uuid.uuid4()),
            case_code=f"FC-WB-{secrets.token_hex(3).upper()}",
            exam_id=row.exam_id,
            centre_id=ctr_id,
            title=f"Whistleblower Triage — {row.report_code} ({row.category})",
            description=row.summary_text[:1000],
            severity="high",
            status="under_investigation",
            assigned_investigator_user_id=actor_user.id if actor_user else None,
            assigned_investigator_username=actor_username,
        )
        db.add(target_case)
        db.flush()

    if target_case is not None:
        row.linked_case_id = target_case.id
        snap = {
            "report_code": row.report_code,
            "category": row.category,
            "centre_code_hint": row.centre_code_hint,
            "summary_text": row.summary_text,
            "attachment_sha256": row.attachment_sha256,
            "matched_question_ids": row.matched_question_ids_json or [],
        }
        orig_hash = row.attachment_sha256 or sha256_hex(canonical_json_bytes(snap))
        ev_uid = str(uuid.uuid4())
        now_utc = datetime.now(timezone.utc)
        integ_hash = compute_evidence_integrity_hash(
            source_table="whistleblower_reports",
            source_record_id=str(row.id),
            original_content_hash=orig_hash,
            collection_timestamp_iso=normalize_utc_iso(now_utc),
            collector_username=actor_username,
        )
        ev = ForensicEvidence(
            evidence_uid=ev_uid,
            evidence_code=f"EV-WB-{secrets.token_hex(4).upper()}",
            case_id=target_case.id,
            category="whistleblower_tip",
            source_system="whistleblower_intake",
            source_table="whistleblower_reports",
            source_record_id=str(row.id),
            original_snapshot_json=snap,
            original_content_hash=orig_hash,
            evidence_integrity_hash=integ_hash,
            collection_timestamp=now_utc,
            collector_user_id=actor_user.id if actor_user else None,
            collector_username=actor_username,
            preservation_status="preserved",
            integrity_status="verified",
            metadata_json=snap,
        )
        db.add(ev)
        db.flush()
        _append_custody_event(
            db,
            evidence=ev,
            actor_user=actor_user,
            actor_username=actor_username,
            actor_role=actor_user.role_code if actor_user else "INVESTIGATOR",
            action="collected",
            reason=f"Attached anonymous whistleblower submission {row.report_code}",
        )
        row.status = "linked_to_case"
    else:
        row.status = new_status

    row.reviewed_by = actor_username
    row.reviewer_note = note.strip() if note else row.reviewer_note
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "report_code": row.report_code,
        "status": row.status,
        "linked_case_id": row.linked_case_id,
        "reviewed_by": row.reviewed_by,
        "reviewer_note": row.reviewer_note,
    }
