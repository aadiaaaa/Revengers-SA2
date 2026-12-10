"""GHOST LOCKDOWN Phase 2 — Authoritative paper-version lifecycle, revocation, quarantine, and containment enforcement."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    Centre,
    CentreReleaseEvent,
    ContainmentAction,
    ContainmentRequest,
    EncryptedPackage,
    Exam,
    ExamSession,
    Paper,
    PaperVersion,
    QuarantineRecord,
    ReleaseToken,
    SecurityDevice,
    SecurityIncident,
    SecurityIncidentAction,
    User,
)
from app.services.rbac_service import record_audit_log

PAPER_VERSION_STATES = (
    "prepared",
    "encrypted",
    "released",
    "active",
    "flagged",
    "revoked",
    "superseded",
)

# Normal pipeline forward progression must NEVER automatically clear containment/terminal states
_CONTAINMENT_STATES = frozenset({"flagged", "revoked", "superseded"})


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_paper_version_record(
    db: Session,
    paper: Paper,
    *,
    package: EncryptedPackage | None = None,
    target_status: str | None = None,
    version_number: int | None = None,
    at_time: datetime | None = None,
) -> PaperVersion:
    """
    Create or update the server-authoritative PaperVersion row matching `paper` without
    overwriting existing `flagged`, `revoked`, or `superseded` containment states during
    normal lifecycle progression.
    """
    now = at_time or _utc_now()
    ver_num = version_number or paper.current_version or 1
    pv = db.scalar(
        select(PaperVersion).where(
            PaperVersion.paper_id == paper.id,
            PaperVersion.version_number == ver_num,
        )
    )
    if package is None:
        package = db.scalar(
            select(EncryptedPackage)
            .where(
                EncryptedPackage.paper_id == paper.id,
                EncryptedPackage.package_version == ver_num,
            )
            .limit(1)
        )

    if pv is None:
        initial_status = target_status or (
            "active"
            if paper.lifecycle_status in ("AUTHORIZED", "RELEASED")
            else "encrypted"
            if package is not None
            else "prepared"
        )
        pv = PaperVersion(
            paper_id=paper.id,
            exam_id=paper.exam_id,
            centre_id=paper.centre_id,
            package_id=package.id if package else None,
            version_number=ver_num,
            version_code=f"{paper.paper_code}-V{ver_num}",
            status=initial_status,
            is_current=True,
            forensic_package_hash=package.package_hash if package else None,
            prepared_at=paper.created_at or now,
            encrypted_at=package.created_at if package else (now if initial_status != "prepared" else None),
            released_at=now if initial_status in ("released", "active") else None,
            activated_at=now if initial_status == "active" else None,
        )
        db.add(pv)
        db.flush()
    else:
        if package is not None:
            pv.package_id = package.id
            pv.forensic_package_hash = package.package_hash
            pv.encrypted_at = pv.encrypted_at or package.created_at or now
        if target_status and target_status in PAPER_VERSION_STATES:
            if pv.status not in _CONTAINMENT_STATES:
                pv.status = target_status
                if target_status == "encrypted":
                    pv.encrypted_at = pv.encrypted_at or now
                elif target_status == "released":
                    pv.encrypted_at = pv.encrypted_at or now
                    pv.released_at = pv.released_at or now
                elif target_status == "active":
                    pv.encrypted_at = pv.encrypted_at or now
                    pv.released_at = pv.released_at or now
                    pv.activated_at = pv.activated_at or now

    if pv.is_current:
        paper.current_version = pv.version_number
        paper.version_status = pv.status
    return pv


def _resolve_target_paper_and_version(
    db: Session,
    *,
    centre_id: int,
    paper_id: int | None = None,
    paper_version: int | None = None,
) -> tuple[Paper | None, PaperVersion | None]:
    paper = db.get(Paper, paper_id) if paper_id is not None else None
    if paper is None:
        paper = db.scalar(
            select(Paper)
            .where(Paper.centre_id == centre_id)
            .order_by(Paper.id.desc())
            .limit(1)
        )
    if paper is None:
        return None, None
    pv = ensure_paper_version_record(
        db,
        paper,
        version_number=paper_version or paper.current_version or 1,
    )
    return paper, pv


def create_confirmed_compromise_containment(
    db: Session,
    *,
    incident: SecurityIncident,
    device: SecurityDevice | None,
    trigger_event_id: str,
    trigger_evidence_hash: str,
) -> ContainmentRequest | None:
    """
    Called by GHOST SENTINEL strictly on confirmed / high-confidence compromise (never merely
    after 3 warnings): creates a pending-approval ContainmentRequest and flags the affected
    PaperVersion (`flagged`) without auto-revoking or auto-quarantining an entire centre.
    """
    paper, pv = _resolve_target_paper_and_version(
        db,
        centre_id=incident.centre_id,
        paper_id=incident.paper_id,
        paper_version=incident.paper_version,
    )
    if paper is None or pv is None:
        return None

    # Reuse an open pending containment request for the exact same paper version & centre
    existing = db.scalar(
        select(ContainmentRequest).where(
            ContainmentRequest.paper_version_id == pv.id,
            ContainmentRequest.centre_id == incident.centre_id,
            ContainmentRequest.status == "pending_approval",
        )
    )
    if existing is not None:
        ev_ids = list(existing.evidence_event_ids_json or [])
        if trigger_event_id not in ev_ids:
            ev_ids.append(trigger_event_id)
            existing.evidence_event_ids_json = ev_ids
        hashes = list(existing.evidence_hashes_json or [])
        if trigger_evidence_hash not in hashes:
            hashes.append(trigger_evidence_hash)
            existing.evidence_hashes_json = hashes
        return existing

    now = _utc_now()
    if pv.status not in ("revoked", "superseded"):
        pv.status = "flagged"
        pv.flagged_at = pv.flagged_at or now
        paper.version_status = "flagged"

    req = ContainmentRequest(
        request_uid=str(uuid.uuid4()),
        request_code=f"LKD-{incident.incident_code[-6:]}-{uuid.uuid4().hex[:5].upper()}",
        incident_id=incident.id,
        centre_id=incident.centre_id,
        device_id=device.id if device else incident.device_id,
        exam_id=paper.exam_id,
        paper_id=paper.id,
        paper_version_id=pv.id,
        paper_version=pv.version_number,
        trigger_classification="confirmed_compromise",
        status="pending_approval",
        reason=(
            f"Confirmed security compromise ({incident.category}) detected on "
            f"{device.device_code if device else 'centre host'} for paper {paper.paper_code} v{pv.version_number}."
        ),
        evidence_event_ids_json=[trigger_event_id],
        evidence_hashes_json=[trigger_evidence_hash],
        quarantine_device_requested=device is not None,
        quarantine_centre_requested=False,
        initiated_by_username="ghost-sentinel-engine",
    )
    db.add(req)
    db.flush()

    db.add(
        ContainmentAction(
            containment_request_id=req.id,
            actor_username="ghost-sentinel-engine",
            action_type="containment_requested",
            note=f"Flagged {pv.version_code} awaiting Super Admin revocation approval.",
            details_json={"incident_code": incident.incident_code, "evidence_event_id": trigger_event_id},
        )
    )
    record_audit_log(
        db,
        action="lockdown_containment_requested",
        resource_type="containment_request",
        resource_id=req.request_code,
        actor_username="ghost-sentinel-engine",
        actor_role="SYSTEM",
        centre_id=incident.centre_id,
        outcome="success",
        details={
            "paper_id": paper.id,
            "paper_version": pv.version_number,
            "incident_id": incident.id,
            "trigger_event_id": trigger_event_id,
        },
    )
    return req


def create_manual_containment_request(
    db: Session,
    *,
    centre_id: int,
    paper_id: int,
    paper_version: int | None,
    incident_id: int | None,
    device_id: int | None,
    reason: str,
    quarantine_device: bool,
    quarantine_centre: bool,
    flag_paper_version: bool,
    actor_user: User | None,
    actor_username: str,
) -> dict[str, Any]:
    paper = db.get(Paper, paper_id)
    if paper is None or paper.centre_id != centre_id:
        raise HTTPException(status_code=404, detail="Target paper not found at specified centre.")

    pv = ensure_paper_version_record(
        db,
        paper,
        version_number=paper_version or paper.current_version or 1,
    )
    if pv.status == "revoked":
        raise HTTPException(status_code=409, detail="Target paper version is already revoked.")

    incident = db.get(SecurityIncident, incident_id) if incident_id else None
    dev = db.get(SecurityDevice, device_id) if device_id else None
    if dev is not None and dev.centre_id != centre_id:
        raise HTTPException(status_code=422, detail="Device does not belong to specified centre.")

    now = _utc_now()
    if flag_paper_version and pv.status not in ("revoked", "superseded"):
        pv.status = "flagged"
        pv.flagged_at = pv.flagged_at or now
        if pv.is_current:
            paper.version_status = "flagged"

    req = ContainmentRequest(
        request_uid=str(uuid.uuid4()),
        request_code=f"LKD-MAN-{uuid.uuid4().hex[:6].upper()}",
        incident_id=incident.id if incident else None,
        centre_id=centre_id,
        device_id=dev.id if dev else None,
        exam_id=paper.exam_id,
        paper_id=paper.id,
        paper_version_id=pv.id,
        paper_version=pv.version_number,
        trigger_classification="manual_super_admin_escalation",
        status="pending_approval",
        reason=reason.strip(),
        evidence_event_ids_json=[],
        evidence_hashes_json=[pv.forensic_package_hash] if pv.forensic_package_hash else [],
        quarantine_device_requested=quarantine_device,
        quarantine_centre_requested=quarantine_centre,
        initiated_by_user_id=actor_user.id if actor_user else None,
        initiated_by_username=actor_username,
    )
    db.add(req)
    db.flush()

    db.add(
        ContainmentAction(
            containment_request_id=req.id,
            actor_user_id=actor_user.id if actor_user else None,
            actor_username=actor_username,
            action_type="containment_initiated",
            note=reason.strip(),
            details_json={"flag_paper_version": flag_paper_version},
        )
    )
    record_audit_log(
        db,
        action="lockdown_manual_containment_created",
        resource_type="containment_request",
        resource_id=req.request_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN",
        centre_id=centre_id,
        outcome="success",
        details={"paper_id": paper.id, "version": pv.version_number},
    )
    db.commit()
    return get_containment_request_detail(db, req.id)


def approve_containment_request(
    db: Session,
    *,
    request_id: int,
    approval_note: str,
    quarantine_device: bool,
    quarantine_centre: bool,
    actor_user: User | None,
    actor_username: str,
) -> dict[str, Any]:
    """
    Transactionally approve containment:
      1. Mark request approved and preserve cryptographic forensic hashes & files untouched.
      2. Revoke ONLY the targeted PaperVersion (`revoked`) and unconsumed ReleaseTokens for that paper/centre.
      3. Quarantine ONLY targeted device and/or explicitly authorized centre (never blanket-quarantine).
      4. Lock open non-completed sessions on that paper while preserving ALL already-submitted attempts.
    """
    req = db.get(ContainmentRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Containment request not found.")
    if req.status != "pending_approval":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Containment request {req.request_code} is already '{req.status}'.",
        )

    pv = db.get(PaperVersion, req.paper_version_id)
    paper = db.get(Paper, req.paper_id)
    centre = db.get(Centre, req.centre_id)
    if pv is None or paper is None or centre is None:
        raise HTTPException(status_code=404, detail="Referenced paper version or centre missing.")

    now = _utc_now()
    note_clean = approval_note.strip() or f"Super Admin approved containment for {pv.version_code}."

    try:
        # 1. Approve containment request
        req.status = "approved"
        req.approved_by_user_id = actor_user.id if actor_user else None
        req.approved_by_username = actor_username
        req.approval_note = note_clean
        req.approved_at = now
        req.quarantine_device_requested = quarantine_device
        req.quarantine_centre_requested = quarantine_centre

        # 2. Revoke authoritative paper version WITHOUT deleting files or historical assignments
        pkg = db.get(EncryptedPackage, pv.package_id) if pv.package_id else None
        pv.status = "revoked"
        pv.revoked_at = now
        pv.revocation_reason = req.reason
        pv.revoked_by_user_id = actor_user.id if actor_user else None
        pv.revoked_by_username = actor_username
        pv.forensic_package_hash = pv.forensic_package_hash or (pkg.package_hash if pkg else None)

        if pv.is_current:
            paper.version_status = "revoked"

        from app.services.exposure_ledger import retire_paper_questions

        retire_paper_questions(
            db,
            paper_id=paper.id,
            new_state="RETIRED",
            source_system="ghost_lockdown",
            reason=note_clean,
            actor_username=actor_username,
            exam_id=paper.exam_id,
            source_ref=req.request_code,
            commit=False,
        )

        # Revoke unconsumed release tokens bound to this centre/paper packages to prevent replay/unlock
        pkg_ids_for_paper = list(
            db.scalars(select(EncryptedPackage.id).where(EncryptedPackage.paper_id == paper.id)).all()
        )
        tokens = (
            list(
                db.scalars(
                    select(ReleaseToken).where(
                        ReleaseToken.centre_id == centre.id,
                        ReleaseToken.package_id.in_(pkg_ids_for_paper),
                        ReleaseToken.status == "issued",
                    )
                ).all()
            )
            if pkg_ids_for_paper
            else []
        )
        for tok in tokens:
            tok.status = "revoked"

        # Lock non-completed sessions for the revoked paper while keeping completed sessions & submitted answers intact
        sessions = list(
            db.scalars(
                select(ExamSession).where(
                    ExamSession.paper_id == paper.id,
                    ExamSession.centre_id == centre.id,
                    ExamSession.status.in_(("scheduled", "live")),
                )
            ).all()
        )
        for sess in sessions:
            sess.status = "locked"

        # 3. Selective quarantine
        created_quarantines: list[str] = []
        if quarantine_device and req.device_id is not None:
            dev = db.get(SecurityDevice, req.device_id)
            if dev is not None:
                dev.quarantined = True
                dev.quarantine_reason = f"Quarantined under {req.request_code}: {req.reason}"
                dev.quarantined_at = now
                dev.quarantined_by_username = actor_username
                q_rec = QuarantineRecord(
                    quarantine_code=f"QRN-DEV-{uuid.uuid4().hex[:6].upper()}",
                    scope="device",
                    status="active",
                    centre_id=centre.id,
                    device_id=dev.id,
                    paper_version_id=pv.id,
                    containment_request_id=req.id,
                    reason=req.reason,
                    quarantined_by_username=actor_username,
                    quarantined_at=now,
                )
                db.add(q_rec)
                created_quarantines.append(q_rec.quarantine_code)

        if quarantine_centre:
            centre.quarantined = True
            centre.quarantine_reason = f"Centre quarantine authorized under {req.request_code}: {req.reason}"
            centre.quarantined_at = now
            centre.quarantined_by_username = actor_username
            q_rec_c = QuarantineRecord(
                quarantine_code=f"QRN-CTR-{uuid.uuid4().hex[:6].upper()}",
                scope="centre",
                status="active",
                centre_id=centre.id,
                device_id=req.device_id,
                paper_version_id=pv.id,
                containment_request_id=req.id,
                reason=req.reason,
                quarantined_by_username=actor_username,
                quarantined_at=now,
            )
            db.add(q_rec_c)
            created_quarantines.append(q_rec_c.quarantine_code)

        if req.incident_id is not None:
            inc = db.get(SecurityIncident, req.incident_id)
            if inc is not None:
                if inc.status in ("open", "investigating"):
                    inc.status = "contained"
                db.add(
                    SecurityIncidentAction(
                        incident_id=inc.id,
                        actor_user_id=actor_user.id if actor_user else None,
                        actor_username=actor_username,
                        action_type="containment_approved",
                        to_status=inc.status,
                        note=(
                            f"Approved containment {req.request_code}: revoked {pv.version_code}. "
                            f"Quarantines: {', '.join(created_quarantines) if created_quarantines else 'none'}."
                        ),
                    )
                )

        db.add(
            ContainmentAction(
                containment_request_id=req.id,
                actor_user_id=actor_user.id if actor_user else None,
                actor_username=actor_username,
                action_type="containment_approved_revoked",
                note=note_clean,
                details_json={
                    "revoked_version": pv.version_code,
                    "revoked_tokens": len(tokens),
                    "locked_sessions": len(sessions),
                    "quarantines": created_quarantines,
                },
            )
        )
        db.add(
            CentreReleaseEvent(
                exam_id=paper.exam_id,
                centre_id=centre.id,
                package_id=pv.package_id,
                event_type="lockdown_paper_revoked",
                mode=centre.connectivity_mode,
                outcome="success",
                details={
                    "request_code": req.request_code,
                    "paper_id": paper.id,
                    "paper_version": pv.version_number,
                    "quarantines": created_quarantines,
                },
            )
        )
        record_audit_log(
            db,
            action="lockdown_paper_version_revoked",
            resource_type="paper_version",
            resource_id=pv.version_code,
            actor_user=actor_user,
            actor_username=actor_username,
            actor_role="SUPER_ADMIN",
            centre_id=centre.id,
            outcome="success",
            details={
                "containment_request_code": req.request_code,
                "forensic_package_hash": pv.forensic_package_hash,
                "quarantine_device": quarantine_device,
                "quarantine_centre": quarantine_centre,
                "locked_sessions": len(sessions),
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    # Phase 3 GHOST REGENERATION: automatically create replacement job for authorized containment
    from app.services.regeneration_service import create_regeneration_job

    create_regeneration_job(
        db,
        paper_id=paper.id,
        original_version_number=pv.version_number,
        containment_request_id=req.id,
        incident_id=req.incident_id,
        actor_user=actor_user,
        actor_username=actor_username,
        raise_on_generation_error=False,
    )

    # Phase 4 GHOST FORENSICS: auto-create or update forensic case upon authorized containment/revocation
    if req.incident_id is not None:
        inc_obj = db.get(SecurityIncident, req.incident_id)
        if inc_obj is not None:
            from app.services.forensics_service import maybe_create_auto_forensic_case

            maybe_create_auto_forensic_case(
                db,
                incident=inc_obj,
                trigger_source="auto_containment",
                containment_request_id=req.id,
                actor_user=actor_user,
                actor_username=actor_username,
                commit=True,
            )

    return get_containment_request_detail(db, req.id)


def reject_containment_request(
    db: Session,
    *,
    request_id: int,
    rejection_reason: str,
    actor_user: User | None,
    actor_username: str,
) -> dict[str, Any]:
    req = db.get(ContainmentRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Containment request not found.")
    if req.status != "pending_approval":
        raise HTTPException(status_code=409, detail=f"Containment request is already '{req.status}'.")

    pv = db.get(PaperVersion, req.paper_version_id)
    paper = db.get(Paper, req.paper_id)
    now = _utc_now()

    req.status = "rejected"
    req.rejected_by_username = actor_username
    req.rejected_at = now
    req.rejection_reason = rejection_reason.strip()

    # Restore flagged status only if no other pending containment request holds it flagged
    if pv is not None and paper is not None and pv.status == "flagged":
        other_pending = db.scalar(
            select(func.count(ContainmentRequest.id)).where(
                ContainmentRequest.paper_version_id == pv.id,
                ContainmentRequest.status == "pending_approval",
                ContainmentRequest.id != req.id,
            )
        ) or 0
        if other_pending == 0:
            restored = (
                "active"
                if paper.lifecycle_status in ("AUTHORIZED", "RELEASED")
                else "encrypted"
                if pv.package_id is not None
                else "prepared"
            )
            pv.status = restored
            if pv.is_current:
                paper.version_status = restored

    db.add(
        ContainmentAction(
            containment_request_id=req.id,
            actor_user_id=actor_user.id if actor_user else None,
            actor_username=actor_username,
            action_type="containment_rejected",
            note=rejection_reason.strip(),
        )
    )
    record_audit_log(
        db,
        action="lockdown_containment_rejected",
        resource_type="containment_request",
        resource_id=req.request_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN",
        centre_id=req.centre_id,
        outcome="success",
        details={"reason": rejection_reason.strip()},
    )
    db.commit()
    return get_containment_request_detail(db, req.id)


def supersede_paper_version(
    db: Session,
    *,
    version_id: int,
    reason: str,
    actor_user: User | None,
    actor_username: str,
) -> dict[str, Any]:
    pv = db.get(PaperVersion, version_id)
    if pv is None:
        raise HTTPException(status_code=404, detail="Paper version not found.")
    if pv.status == "revoked":
        raise HTTPException(status_code=409, detail="Revoked paper versions cannot be superseded.")
    if pv.status == "superseded":
        raise HTTPException(status_code=409, detail="Paper version is already superseded.")

    paper = db.get(Paper, pv.paper_id)
    assert paper is not None
    now = _utc_now()
    prev_status = pv.status
    pv.status = "superseded"
    pv.superseded_at = now
    pv.revocation_reason = reason.strip()
    if pv.is_current:
        paper.version_status = "superseded"

    record_audit_log(
        db,
        action="lockdown_paper_version_superseded",
        resource_type="paper_version",
        resource_id=pv.version_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN",
        centre_id=pv.centre_id,
        outcome="success",
        details={"previous_status": prev_status, "reason": reason.strip()},
    )
    db.commit()
    return _paper_version_to_dict(db, pv)


def release_quarantine_record(
    db: Session,
    *,
    quarantine_id: int,
    release_reason: str,
    actor_user: User | None,
    actor_username: str,
) -> dict[str, Any]:
    q_rec = db.get(QuarantineRecord, quarantine_id)
    if q_rec is None:
        raise HTTPException(status_code=404, detail="Quarantine record not found.")
    if q_rec.status != "active":
        raise HTTPException(status_code=409, detail="Quarantine record is already released.")

    now = _utc_now()
    q_rec.status = "released"
    q_rec.released_by_user_id = actor_user.id if actor_user else None
    q_rec.released_by_username = actor_username
    q_rec.release_reason = release_reason.strip()
    q_rec.released_at = now

    if q_rec.scope == "device" and q_rec.device_id is not None:
        remaining = db.scalar(
            select(func.count(QuarantineRecord.id)).where(
                QuarantineRecord.device_id == q_rec.device_id,
                QuarantineRecord.scope == "device",
                QuarantineRecord.status == "active",
                QuarantineRecord.id != q_rec.id,
            )
        ) or 0
        if remaining == 0:
            dev = db.get(SecurityDevice, q_rec.device_id)
            if dev is not None:
                dev.quarantined = False
                dev.quarantine_reason = None

    if q_rec.scope == "centre":
        remaining_c = db.scalar(
            select(func.count(QuarantineRecord.id)).where(
                QuarantineRecord.centre_id == q_rec.centre_id,
                QuarantineRecord.scope == "centre",
                QuarantineRecord.status == "active",
                QuarantineRecord.id != q_rec.id,
            )
        ) or 0
        if remaining_c == 0:
            centre = db.get(Centre, q_rec.centre_id)
            if centre is not None:
                centre.quarantined = False
                centre.quarantine_reason = None

    record_audit_log(
        db,
        action="lockdown_quarantine_released",
        resource_type="quarantine_record",
        resource_id=q_rec.quarantine_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN",
        centre_id=q_rec.centre_id,
        outcome="success",
        details={"scope": q_rec.scope, "release_reason": release_reason.strip()},
    )
    db.commit()
    return _quarantine_to_dict(db, q_rec)


def evaluate_paper_submission_boundary(
    db: Session,
    *,
    centre: Centre,
    paper: Paper | None,
) -> tuple[bool, str | None, PaperVersion | None]:
    """
    Authoritative server-side Lockdown check for session creation, attempt start,
    question delivery, answer auto-saving, and final submission.
    Returns (allowed, rejection_reason, paper_version_row).
    """
    if centre.quarantined:
        return (
            False,
            f"Centre {centre.code} is under Ghost Lockdown quarantine ({centre.quarantine_reason or 'investigation active'}).",
            None,
        )

    if paper is None:
        return False, "No examination paper is assigned to this session.", None

    pv = ensure_paper_version_record(db, paper, version_number=paper.current_version or 1)
    if pv.status != "active":
        return (
            False,
            f"Paper version {pv.version_code} is '{pv.status}' and cannot be used for active attempts or new submissions (requires 'active').",
            pv,
        )

    active_pv_quarantine = db.scalar(
        select(QuarantineRecord.id).where(
            QuarantineRecord.paper_version_id == pv.id,
            QuarantineRecord.status == "active",
            QuarantineRecord.scope == "paper_version",
        )
    )
    if active_pv_quarantine is not None:
        return (
            False,
            f"Paper version {pv.version_code} is quarantined under active containment.",
            pv,
        )

    return True, None, pv


def record_lockdown_rejection_audit(
    db: Session,
    *,
    action: str,
    centre: Centre,
    paper: Paper | None,
    pv: PaperVersion | None,
    actor_user: User | None,
    reason: str,
    resource_type: str = "paper_version",
    resource_id: str | int | None = None,
) -> None:
    record_audit_log(
        db,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id or (pv.version_code if pv else (paper.paper_code if paper else centre.code)),
        actor_user=actor_user,
        centre_id=centre.id,
        outcome="denied",
        details={
            "centre_code": centre.code,
            "paper_id": paper.id if paper else None,
            "paper_version": pv.version_number if pv else None,
            "version_status": pv.status if pv else None,
            "centre_quarantined": centre.quarantined,
            "reason": reason,
        },
        commit=True,
    )


def _paper_version_to_dict(db: Session, pv: PaperVersion) -> dict[str, Any]:
    paper = db.get(Paper, pv.paper_id)
    centre = db.get(Centre, pv.centre_id)
    exam = db.get(Exam, pv.exam_id)
    return {
        "id": pv.id,
        "paper_id": pv.paper_id,
        "paper_code": paper.paper_code if paper else None,
        "exam_id": pv.exam_id,
        "exam_code": exam.code if exam else None,
        "centre_id": pv.centre_id,
        "centre_code": centre.code if centre else None,
        "centre_name": centre.name if centre else None,
        "package_id": pv.package_id,
        "version_number": pv.version_number,
        "version_code": pv.version_code,
        "status": pv.status,
        "is_current": pv.is_current,
        "forensic_package_hash": pv.forensic_package_hash,
        "prepared_at": pv.prepared_at.isoformat(),
        "encrypted_at": pv.encrypted_at.isoformat() if pv.encrypted_at else None,
        "released_at": pv.released_at.isoformat() if pv.released_at else None,
        "activated_at": pv.activated_at.isoformat() if pv.activated_at else None,
        "flagged_at": pv.flagged_at.isoformat() if pv.flagged_at else None,
        "revoked_at": pv.revoked_at.isoformat() if pv.revoked_at else None,
        "superseded_at": pv.superseded_at.isoformat() if pv.superseded_at else None,
        "revocation_reason": pv.revocation_reason,
        "revoked_by_username": pv.revoked_by_username,
    }


def _containment_to_dict(db: Session, req: ContainmentRequest) -> dict[str, Any]:
    centre = db.get(Centre, req.centre_id)
    paper = db.get(Paper, req.paper_id)
    pv = db.get(PaperVersion, req.paper_version_id)
    dev = db.get(SecurityDevice, req.device_id) if req.device_id else None
    inc = db.get(SecurityIncident, req.incident_id) if req.incident_id else None
    return {
        "id": req.id,
        "request_uid": req.request_uid,
        "request_code": req.request_code,
        "incident_id": req.incident_id,
        "incident_code": inc.incident_code if inc else None,
        "centre_id": req.centre_id,
        "centre_code": centre.code if centre else None,
        "centre_name": centre.name if centre else None,
        "device_id": req.device_id,
        "device_code": dev.device_code if dev else None,
        "exam_id": req.exam_id,
        "paper_id": req.paper_id,
        "paper_code": paper.paper_code if paper else None,
        "paper_version_id": req.paper_version_id,
        "version_code": pv.version_code if pv else None,
        "paper_version": req.paper_version,
        "version_status": pv.status if pv else None,
        "trigger_classification": req.trigger_classification,
        "status": req.status,
        "reason": req.reason,
        "evidence_event_ids": list(req.evidence_event_ids_json or []),
        "evidence_hashes": list(req.evidence_hashes_json or []),
        "quarantine_device_requested": req.quarantine_device_requested,
        "quarantine_centre_requested": req.quarantine_centre_requested,
        "initiated_by_username": req.initiated_by_username,
        "approved_by_username": req.approved_by_username,
        "approval_note": req.approval_note,
        "approved_at": req.approved_at.isoformat() if req.approved_at else None,
        "rejected_by_username": req.rejected_by_username,
        "rejected_at": req.rejected_at.isoformat() if req.rejected_at else None,
        "rejection_reason": req.rejection_reason,
        "created_at": req.created_at.isoformat(),
    }


def _quarantine_to_dict(db: Session, q_rec: QuarantineRecord) -> dict[str, Any]:
    centre = db.get(Centre, q_rec.centre_id)
    dev = db.get(SecurityDevice, q_rec.device_id) if q_rec.device_id else None
    pv = db.get(PaperVersion, q_rec.paper_version_id) if q_rec.paper_version_id else None
    return {
        "id": q_rec.id,
        "quarantine_code": q_rec.quarantine_code,
        "scope": q_rec.scope,
        "status": q_rec.status,
        "centre_id": q_rec.centre_id,
        "centre_code": centre.code if centre else None,
        "centre_name": centre.name if centre else None,
        "device_id": q_rec.device_id,
        "device_code": dev.device_code if dev else None,
        "paper_version_id": q_rec.paper_version_id,
        "version_code": pv.version_code if pv else None,
        "containment_request_id": q_rec.containment_request_id,
        "reason": q_rec.reason,
        "quarantined_by_username": q_rec.quarantined_by_username,
        "quarantined_at": q_rec.quarantined_at.isoformat(),
        "released_by_username": q_rec.released_by_username,
        "release_reason": q_rec.release_reason,
        "released_at": q_rec.released_at.isoformat() if q_rec.released_at else None,
    }


def get_lockdown_overview(db: Session) -> dict[str, Any]:
    pending_containment = int(
        db.scalar(
            select(func.count(ContainmentRequest.id)).where(
                ContainmentRequest.status == "pending_approval"
            )
        )
        or 0
    )
    revoked_versions = int(
        db.scalar(select(func.count(PaperVersion.id)).where(PaperVersion.status == "revoked")) or 0
    )
    flagged_versions = int(
        db.scalar(select(func.count(PaperVersion.id)).where(PaperVersion.status == "flagged")) or 0
    )
    superseded_versions = int(
        db.scalar(select(func.count(PaperVersion.id)).where(PaperVersion.status == "superseded")) or 0
    )
    quarantined_devices = int(
        db.scalar(select(func.count(SecurityDevice.id)).where(SecurityDevice.quarantined.is_(True))) or 0
    )
    quarantined_centres = int(
        db.scalar(select(func.count(Centre.id)).where(Centre.quarantined.is_(True))) or 0
    )
    return {
        "pending_containment_requests": pending_containment,
        "flagged_versions": flagged_versions,
        "revoked_versions": revoked_versions,
        "superseded_versions": superseded_versions,
        "quarantined_devices": quarantined_devices,
        "quarantined_centres": quarantined_centres,
    }


def list_containment_requests(
    db: Session, *, centre_id: int | None = None, status_filter: str | None = None
) -> list[dict[str, Any]]:
    stmt = select(ContainmentRequest)
    if centre_id is not None:
        stmt = stmt.where(ContainmentRequest.centre_id == centre_id)
    if status_filter and status_filter != "all":
        stmt = stmt.where(ContainmentRequest.status == status_filter)
    rows = list(db.scalars(stmt.order_by(ContainmentRequest.created_at.desc(), ContainmentRequest.id.desc())).all())
    return [_containment_to_dict(db, r) for r in rows]


def get_containment_request_detail(db: Session, request_id: int) -> dict[str, Any]:
    req = db.get(ContainmentRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Containment request not found.")
    actions = list(
        db.scalars(
            select(ContainmentAction)
            .where(ContainmentAction.containment_request_id == req.id)
            .order_by(ContainmentAction.created_at.asc(), ContainmentAction.id.asc())
        ).all()
    )
    return {
        "request": _containment_to_dict(db, req),
        "actions": [
            {
                "id": a.id,
                "actor_username": a.actor_username,
                "action_type": a.action_type,
                "note": a.note,
                "details": a.details_json,
                "created_at": a.created_at.isoformat(),
            }
            for a in actions
        ],
    }


def list_paper_versions(
    db: Session,
    *,
    centre_id: int | None = None,
    status_filter: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    stmt = (
        select(PaperVersion)
        .join(Paper, PaperVersion.paper_id == Paper.id)
        .join(Centre, PaperVersion.centre_id == Centre.id)
    )
    if centre_id is not None:
        stmt = stmt.where(PaperVersion.centre_id == centre_id)
    if status_filter and status_filter != "all":
        stmt = stmt.where(PaperVersion.status == status_filter)
    if search:
        pat = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                PaperVersion.version_code.ilike(pat),
                Paper.paper_code.ilike(pat),
                Centre.code.ilike(pat),
            )
        )
    all_rows = list(
        db.scalars(stmt.order_by(PaperVersion.updated_at.desc(), PaperVersion.id.desc())).all()
    )
    total = len(all_rows)
    total_pages = max(1, (total + page_size - 1) // page_size)
    safe_page = min(max(1, page), total_pages)
    start = (safe_page - 1) * page_size
    page_rows = all_rows[start : start + page_size]
    return {
        "items": [_paper_version_to_dict(db, r) for r in page_rows],
        "total": total,
        "page": safe_page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


def list_quarantine_records(
    db: Session,
    *,
    centre_id: int | None = None,
    status_filter: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(QuarantineRecord)
    if centre_id is not None:
        stmt = stmt.where(QuarantineRecord.centre_id == centre_id)
    if status_filter and status_filter != "all":
        stmt = stmt.where(QuarantineRecord.status == status_filter)
    rows = list(db.scalars(stmt.order_by(QuarantineRecord.quarantined_at.desc())).all())
    return [_quarantine_to_dict(db, r) for r in rows]


def get_centre_lockdown_notifications(db: Session, *, centre_id: int) -> dict[str, Any]:
    """
    Sanitized Centre Admin & Invigilator containment status and operational instructions.
    Never discloses cryptographic secrets or sensitive investigation dumps.
    """
    centre = db.get(Centre, centre_id)
    if centre is None:
        raise HTTPException(status_code=404, detail="Centre not found.")

    reqs = list(
        db.scalars(
            select(ContainmentRequest)
            .where(
                ContainmentRequest.centre_id == centre.id,
                ContainmentRequest.status.in_(("pending_approval", "approved", "executed")),
            )
            .order_by(ContainmentRequest.created_at.desc())
            .limit(20)
        ).all()
    )
    active_quarantines = list(
        db.scalars(
            select(QuarantineRecord)
            .where(QuarantineRecord.centre_id == centre.id, QuarantineRecord.status == "active")
            .order_by(QuarantineRecord.quarantined_at.desc())
        ).all()
    )

    from app.models import RegenerationJob

    notifications: list[dict[str, Any]] = []
    for req in reqs:
        pv = db.get(PaperVersion, req.paper_version_id)
        paper = db.get(Paper, req.paper_id)
        inc = db.get(SecurityIncident, req.incident_id) if req.incident_id else None
        is_revoked = pv is not None and pv.status == "revoked"
        regen = db.scalar(
            select(RegenerationJob)
            .where(RegenerationJob.original_paper_id == req.paper_id)
            .order_by(RegenerationJob.id.desc())
            .limit(1)
        )
        if regen is not None:
            rep_status = f"Replacement v{regen.replacement_version_number or '?'} · {regen.overall_status}"
        elif is_revoked:
            rep_status = "Replacement generation initializing"
        else:
            rep_status = "Awaiting containment approval before regeneration"
        if regen is not None and regen.overall_status == "activated":
            instructions = (
                f"Compromised v{req.paper_version} remains revoked. Replacement v{regen.replacement_version_number} "
                "is verified and ACTIVE for authorized student sessions."
            )
        elif is_revoked:
            instructions = (
                "HALT new examination sessions and submissions for this revoked paper version immediately. "
                "Preserve local centre host logs and await authorized replacement instructions."
            )
        else:
            instructions = (
                "Paper version is flagged pending Super Admin containment review. "
                "Avoid new distribution and monitor invigilator room status."
            )
        notifications.append(
            {
                "request_code": req.request_code,
                "affected_paper_id": req.paper_id,
                "paper_code": paper.paper_code if paper else None,
                "paper_version": req.paper_version,
                "version_status": pv.status if pv else "flagged",
                "incident_code": inc.incident_code if inc else None,
                "containment_status": req.status,
                "operational_instructions": instructions,
                "replacement_status": rep_status,
                "replacement_job_id": regen.id if regen else None,
                "replacement_job_code": regen.job_code if regen else None,
                "replacement_overall_status": regen.overall_status if regen else None,
                "replacement_version": regen.replacement_version_number if regen else None,
                "updated_at": req.updated_at.isoformat(),
            }
        )

    return {
        "centre_quarantined": centre.quarantined,
        "centre_quarantine_reason": centre.quarantine_reason,
        "quarantined_devices_count": sum(1 for q in active_quarantines if q.scope == "device"),
        "notifications": notifications,
    }
