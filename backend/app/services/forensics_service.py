"""GHOST FORENSICS Phase 4 — Digital forensics case management, tamper-evident evidence custody, timeline reconstruction, correlation, attribution, and immutable reporting."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hmac
from typing import Any
import uuid

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AssignmentRegistry,
    AssignmentRegistryLeaf,
    AuditLog,
    Centre,
    ContainmentAction,
    ContainmentRequest,
    EncryptedPackage,
    EvidenceCustodyEvent,
    Exam,
    ForensicAnnotation,
    ForensicCase,
    ForensicEvidence,
    ForensicFinding,
    ForensicReport,
    Paper,
    PaperVersion,
    QuarantineRecord,
    RegenerationAuditEvent,
    RegenerationJob,
    ReleaseCertificate,
    ReleaseRequest,
    SecurityDevice,
    SecurityEvent,
    SecurityEventSync,
    SecurityIncident,
    SecurityIncidentAction,
    Trustee,
    TrusteeApproval,
    User,
)
from app.services.integrity import canonical_json_bytes, sha256_hex
from app.services.key_manager import KeyProvider, get_key_provider
from app.services.rbac_service import record_audit_log
from app.services.sentinel_chain import compute_event_evidence_hash, normalize_utc_iso

EVIDENCE_DOMAIN_TAG = b"GHOST-EVIDENCE-V1"
CUSTODY_DOMAIN_TAG = b"GHOST-CUSTODY-V1"
REPORT_DOMAIN_TAG = b"GHOST-FORENSIC-REPORT-V1"
GENESIS_CUSTODY_HASH = "0" * 64

HIGH_RISK_FORENSIC_EVENTS = {
    "monitoring_service_interruption_or_tampering",
    "unauthorized_key_access",
    "unauthorized_decryption_request",
}


class ForensicsError(Exception):
    """Domain error for Ghost Forensics operations."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _iso_utc(dt: datetime | None) -> str | None:
    u = _to_utc(dt)
    return u.isoformat() if u else None


def compute_content_hash(snapshot: dict[str, Any]) -> str:
    return sha256_hex(canonical_json_bytes(snapshot))


def compute_evidence_integrity_hash(
    *,
    source_table: str,
    source_record_id: str,
    original_content_hash: str,
    collection_timestamp_iso: str,
    collector_username: str,
) -> str:
    payload = {
        "schema": "GHOST-EVIDENCE-V1",
        "source_table": source_table,
        "source_record_id": str(source_record_id),
        "original_content_hash": original_content_hash.lower(),
        "collection_timestamp": collection_timestamp_iso,
        "collector_username": collector_username,
    }
    return sha256_hex(EVIDENCE_DOMAIN_TAG + canonical_json_bytes(payload))


def compute_custody_event_hash(
    *,
    evidence_uid: str,
    sequence_number: int,
    action: str,
    actor_username: str,
    timestamp_iso: str,
    previous_custody_hash: str,
    reason: str,
    evidence_integrity_hash: str,
) -> str:
    payload = {
        "schema": "GHOST-CUSTODY-V1",
        "evidence_uid": evidence_uid,
        "sequence_number": int(sequence_number),
        "action": action,
        "actor_username": actor_username,
        "timestamp": timestamp_iso,
        "previous_custody_hash": previous_custody_hash.lower(),
        "reason": reason,
        "evidence_integrity_hash": evidence_integrity_hash.lower(),
    }
    return sha256_hex(CUSTODY_DOMAIN_TAG + canonical_json_bytes(payload))


def compute_report_integrity_hash(report_content: dict[str, Any], evidence_ids: list[int], version_number: int) -> str:
    payload = {
        "schema": "GHOST-FORENSIC-REPORT-V1",
        "version_number": int(version_number),
        "evidence_ids": sorted(int(x) for x in evidence_ids),
        "content": report_content,
    }
    return sha256_hex(REPORT_DOMAIN_TAG + canonical_json_bytes(payload))


def _sign_custody_hash(custody_hash: str, kp: KeyProvider | None = None) -> tuple[str | None, str | None, str | None]:
    try:
        provider = kp or get_key_provider()
        key_id, priv = provider.get_signing_key()
        sig = priv.sign(CUSTODY_DOMAIN_TAG + custody_hash.encode("ascii"))
        return "Ed25519", base64.b64encode(sig).decode("ascii"), key_id
    except Exception:
        return "SHA256-CHAIN", None, None


def _verify_custody_signature(ev: EvidenceCustodyEvent, kp: KeyProvider | None = None) -> bool | None:
    if ev.signature_algorithm != "Ed25519" or not ev.signature_b64 or not ev.signing_key_id:
        return None
    try:
        provider = kp or get_key_provider()
        _, pub = provider.get_public_verification_key(ev.signing_key_id)
        if not isinstance(pub, Ed25519PublicKey):
            return False
        pub.verify(base64.b64decode(ev.signature_b64), CUSTODY_DOMAIN_TAG + ev.current_custody_hash.encode("ascii"))
        return True
    except (InvalidSignature, ValueError, Exception):
        return False


def _append_custody_event(
    db: Session,
    *,
    evidence: ForensicEvidence,
    actor_user: User | None,
    actor_username: str,
    actor_role: str,
    action: str,
    reason: str,
    at_time: datetime | None = None,
) -> EvidenceCustodyEvent:
    ts = _to_utc(at_time) or _utc_now()
    last_ev = db.scalar(
        select(EvidenceCustodyEvent)
        .where(EvidenceCustodyEvent.evidence_id == evidence.id)
        .order_by(EvidenceCustodyEvent.sequence_number.desc())
        .limit(1)
    )
    seq_no = (last_ev.sequence_number + 1) if last_ev is not None else 1
    prev_hash = last_ev.current_custody_hash if last_ev is not None else GENESIS_CUSTODY_HASH

    curr_hash = compute_custody_event_hash(
        evidence_uid=evidence.evidence_uid,
        sequence_number=seq_no,
        action=action,
        actor_username=actor_username,
        timestamp_iso=normalize_utc_iso(ts),
        previous_custody_hash=prev_hash,
        reason=reason,
        evidence_integrity_hash=evidence.evidence_integrity_hash,
    )
    sig_alg, sig_b64, key_id = _sign_custody_hash(curr_hash)
    row = EvidenceCustodyEvent(
        evidence_id=evidence.id,
        case_id=evidence.case_id,
        sequence_number=seq_no,
        actor_user_id=actor_user.id if actor_user else None,
        actor_username=actor_username,
        actor_role=actor_role,
        action=action,
        timestamp=ts,
        previous_custody_hash=prev_hash,
        current_custody_hash=curr_hash,
        reason=reason,
        signature_algorithm=sig_alg,
        signature_b64=sig_b64,
        signing_key_id=key_id,
        created_at=ts,
    )
    db.add(row)
    return row


def assert_case_access(
    db: Session,
    *,
    case_id: int,
    actor_user: User | None,
    actor_role: str,
    require_admin: bool = False,
) -> ForensicCase:
    case = db.get(ForensicCase, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Forensic case not found.")

    if actor_role == "SUPER_ADMIN":
        return case

    if require_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Super Administrators are authorized to perform this forensic governance action.",
        )

    if actor_role == "INVESTIGATOR":
        if actor_user is None or case.assigned_investigator_user_id != actor_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: Investigator may only inspect assigned forensic cases.",
            )
        return case

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"Role {actor_role} is not permitted to access forensic investigation records.",
    )


def _next_evidence_code(db: Session, case: ForensicCase, seq_offset: int = 0) -> str:
    cnt = int(
        db.scalar(select(func.count(ForensicEvidence.id)).where(ForensicEvidence.case_id == case.id)) or 0
    )
    return f"EVD-{case.id:03d}-{cnt + 1 + seq_offset:04d}-{uuid.uuid4().hex[:4].upper()}"


def _add_evidence_record(
    db: Session,
    *,
    case: ForensicCase,
    category: str,
    source_system: str,
    source_table: str,
    source_record_id: str,
    snapshot: dict[str, Any],
    source_timestamp: datetime | None,
    collector_user: User | None,
    collector_username: str,
    collector_role: str,
    sentinel_chain_verified: bool | None = None,
    metadata: dict[str, Any] | None = None,
    now: datetime | None = None,
    seq_offset: int = 0,
) -> ForensicEvidence | None:
    existing = db.scalar(
        select(ForensicEvidence).where(
            ForensicEvidence.case_id == case.id,
            ForensicEvidence.source_table == source_table,
            ForensicEvidence.source_record_id == str(source_record_id),
        )
    )
    if existing is not None:
        return None

    col_ts = _to_utc(now) or _utc_now()
    col_iso = normalize_utc_iso(col_ts)
    content_hash = compute_content_hash(snapshot)
    env_hash = compute_evidence_integrity_hash(
        source_table=source_table,
        source_record_id=str(source_record_id),
        original_content_hash=content_hash,
        collection_timestamp_iso=col_iso,
        collector_username=collector_username,
    )
    integrity_st = "verified" if sentinel_chain_verified is not False else "compromised"
    pres_st = "verified" if sentinel_chain_verified is not False else "compromised"

    ev = ForensicEvidence(
        evidence_uid=str(uuid.uuid4()),
        evidence_code=_next_evidence_code(db, case, seq_offset),
        case_id=case.id,
        category=category,
        source_system=source_system,
        source_table=source_table,
        source_record_id=str(source_record_id),
        original_snapshot_json=snapshot,
        original_content_hash=content_hash,
        evidence_integrity_hash=env_hash,
        collection_timestamp=col_ts,
        source_timestamp=_to_utc(source_timestamp),
        collector_user_id=collector_user.id if collector_user else None,
        collector_username=collector_username,
        preservation_status=pres_st,
        integrity_status=integrity_st,
        sentinel_chain_verified=sentinel_chain_verified,
        last_verified_at=col_ts,
        verification_note="Captured directly from authoritative source table with SHA-256 integrity envelope.",
        metadata_json=metadata or {},
        created_at=col_ts,
    )
    db.add(ev)
    db.flush()

    _append_custody_event(
        db,
        evidence=ev,
        actor_user=collector_user,
        actor_username=collector_username,
        actor_role=collector_role,
        action="collected",
        reason=f"Initial forensic collection from {source_system} ({source_table}#{source_record_id}).",
        at_time=col_ts,
    )
    if sentinel_chain_verified is False:
        case.integrity_warning = True
        case.integrity_warning_reason = (
            case.integrity_warning_reason
            or f"Source record {source_table}#{source_record_id} failed Sentinel hash-chain verification at collection."
        )
    return ev


def collect_case_evidence(
    db: Session,
    *,
    case: ForensicCase,
    actor_user: User | None,
    actor_username: str,
    actor_role: str = "SYSTEM",
) -> dict[str, Any]:
    """
    Collect and cryptographically seal relevant real evidence from Sentinel, Lockdown,
    Regeneration, Merkle Registry, Trustee Release, and Platform Audit tables.
    Never fabricates missing records and never exposes keys or plaintext questions/answers.
    """
    now = _utc_now()
    collected_count = 0
    missing_sources: list[str] = []

    inc = db.get(SecurityIncident, case.incident_id) if case.incident_id else None
    centre_id = case.centre_id or (inc.centre_id if inc else None)
    paper_id = case.paper_id or (inc.paper_id if inc else None)
    exam_id = case.exam_id or (inc.exam_id if inc else None)
    device_id = inc.device_id if inc else None

    if inc is not None:
        snap = {
            "incident_uid": inc.incident_uid,
            "incident_code": inc.incident_code,
            "centre_id": inc.centre_id,
            "device_id": inc.device_id,
            "paper_id": inc.paper_id,
            "paper_version": inc.paper_version,
            "exam_id": inc.exam_id,
            "title": inc.title,
            "category": inc.category,
            "severity": inc.severity,
            "escalation_level": inc.escalation_level,
            "escalation_label": inc.escalation_label,
            "status": inc.status,
            "confirmed_compromise": inc.confirmed_compromise,
            "first_seen_at": _iso_utc(inc.first_seen_at),
            "last_seen_at": _iso_utc(inc.last_seen_at),
            "escalated_at": _iso_utc(inc.escalated_at),
        }
        if _add_evidence_record(
            db,
            case=case,
            category="sentinel_incident",
            source_system="ghost_sentinel",
            source_table="security_incidents",
            source_record_id=str(inc.id),
            snapshot=snap,
            source_timestamp=inc.first_seen_at,
            collector_user=actor_user,
            collector_username=actor_username,
            collector_role=actor_role,
            now=now,
            seq_offset=collected_count,
        ):
            collected_count += 1

        for act in db.scalars(
            select(SecurityIncidentAction)
            .where(SecurityIncidentAction.incident_id == inc.id)
            .order_by(SecurityIncidentAction.created_at.asc())
        ).all():
            snap_a = {
                "incident_id": act.incident_id,
                "actor_username": act.actor_username,
                "action_type": act.action_type,
                "from_status": act.from_status,
                "to_status": act.to_status,
                "note": act.note,
                "created_at": _iso_utc(act.created_at),
            }
            if _add_evidence_record(
                db,
                case=case,
                category="sentinel_incident_action",
                source_system="ghost_sentinel",
                source_table="security_incident_actions",
                source_record_id=str(act.id),
                snapshot=snap_a,
                source_timestamp=act.created_at,
                collector_user=actor_user,
                collector_username=actor_username,
                collector_role=actor_role,
                now=now,
                seq_offset=collected_count,
            ):
                collected_count += 1

    # Sentinel device + events + offline sync batches
    dev_ids: set[int] = set()
    if device_id:
        dev_ids.add(device_id)
    if inc is not None:
        ev_rows = list(
            db.scalars(
                select(SecurityEvent)
                .where(
                    (SecurityEvent.incident_id == inc.id)
                    | ((SecurityEvent.centre_id == centre_id) & (SecurityEvent.paper_id == paper_id) if paper_id else False)
                )
                .order_by(SecurityEvent.sequence_number.asc(), SecurityEvent.timestamp.asc())
            ).all()
        )
    elif centre_id is not None:
        stmt_ev = select(SecurityEvent).where(SecurityEvent.centre_id == centre_id)
        if paper_id is not None:
            stmt_ev = stmt_ev.where(SecurityEvent.paper_id == paper_id)
        ev_rows = list(db.scalars(stmt_ev.order_by(SecurityEvent.timestamp.asc()).limit(50)).all())
    else:
        ev_rows = []

    if not ev_rows:
        missing_sources.append("No SecurityEvent telemetry records found for this case scope.")

    for sev in ev_rows:
        dev_ids.add(sev.device_id)
        dev_row = db.get(SecurityDevice, sev.device_id)
        recomputed_ev_hash = (
            compute_event_evidence_hash(
                event_id=sev.event_id,
                centre_id=sev.centre_id,
                device_uid=dev_row.device_uid,
                paper_id=sev.paper_id,
                paper_version=sev.paper_version,
                sequence_number=sev.sequence_number,
                event_type=sev.event_type,
                timestamp=sev.timestamp,
                severity=sev.severity,
                actor_identity=sev.actor_identity,
                process_identity=sev.process_identity,
                file_path_redacted=sev.file_path_redacted,
                description=sev.description,
                metadata_json=sev.metadata_json or {},
                previous_event_hash=sev.previous_event_hash,
            )
            if dev_row is not None
            else None
        )
        chain_ok = bool(
            sev.chain_verified
            and recomputed_ev_hash is not None
            and hmac.compare_digest(recomputed_ev_hash, sev.evidence_hash)
        )
        snap_ev = {
            "event_id": sev.event_id,
            "centre_id": sev.centre_id,
            "device_id": sev.device_id,
            "device_uid": dev_row.device_uid if dev_row else None,
            "sequence_number": sev.sequence_number,
            "event_type": sev.event_type,
            "timestamp": _iso_utc(sev.timestamp),
            "received_at": _iso_utc(sev.received_at),
            "severity": sev.severity,
            "classification": sev.classification,
            "escalation_stage": sev.escalation_stage,
            "actor_identity": sev.actor_identity,
            "process_identity": sev.process_identity,
            "file_path_redacted": sev.file_path_redacted,
            "description": sev.description,
            "evidence_hash": sev.evidence_hash,
            "previous_event_hash": sev.previous_event_hash,
            "synchronization_status": sev.synchronization_status,
            "sync_batch_id": sev.sync_batch_id,
            "sentinel_hash_reverified": chain_ok,
        }
        if _add_evidence_record(
            db,
            case=case,
            category="sentinel_event",
            source_system="ghost_sentinel",
            source_table="security_events",
            source_record_id=str(sev.id),
            snapshot=snap_ev,
            source_timestamp=sev.timestamp,
            collector_user=actor_user,
            collector_username=actor_username,
            collector_role=actor_role,
            sentinel_chain_verified=chain_ok,
            metadata={"device_uid": dev_row.device_uid if dev_row else None},
            now=now,
            seq_offset=collected_count,
        ):
            collected_count += 1

    for did in sorted(dev_ids):
        dev = db.get(SecurityDevice, did)
        if dev is None:
            continue
        snap_d = {
            "device_uid": dev.device_uid,
            "device_code": dev.device_code,
            "centre_id": dev.centre_id,
            "hostname": dev.hostname,
            "os_platform": dev.os_platform,
            "agent_version": dev.agent_version,
            "service_identity": dev.service_identity,
            "key_fingerprint": dev.key_fingerprint,
            "registration_status": dev.registration_status,
            "health_status": dev.health_status,
            "flagged_for_investigation": dev.flagged_for_investigation,
            "quarantined": dev.quarantined,
            "last_heartbeat_at": _iso_utc(dev.last_heartbeat_at),
            "last_sync_at": _iso_utc(dev.last_sync_at),
            "last_sequence_number": dev.last_sequence_number,
            "audit_capability": dev.audit_capability_json,
        }
        if _add_evidence_record(
            db,
            case=case,
            category="sentinel_device",
            source_system="ghost_sentinel",
            source_table="security_devices",
            source_record_id=str(dev.id),
            snapshot=snap_d,
            source_timestamp=dev.last_heartbeat_at or dev.created_at,
            collector_user=actor_user,
            collector_username=actor_username,
            collector_role=actor_role,
            now=now,
            seq_offset=collected_count,
        ):
            collected_count += 1

        for sync_row in db.scalars(
            select(SecurityEventSync)
            .where(SecurityEventSync.device_id == dev.id)
            .order_by(SecurityEventSync.synced_at.desc())
            .limit(10)
        ).all():
            snap_s = {
                "sync_batch_id": sync_row.sync_batch_id,
                "device_id": sync_row.device_id,
                "centre_id": sync_row.centre_id,
                "submitted_count": sync_row.submitted_count,
                "accepted_count": sync_row.accepted_count,
                "duplicate_count": sync_row.duplicate_count,
                "rejected_count": sync_row.rejected_count,
                "chain_verified": sync_row.chain_verified,
                "sync_status": sync_row.sync_status,
                "synced_at": _iso_utc(sync_row.synced_at),
            }
            if _add_evidence_record(
                db,
                case=case,
                category="sentinel_sync",
                source_system="ghost_sentinel",
                source_table="security_event_syncs",
                source_record_id=str(sync_row.id),
                snapshot=snap_s,
                source_timestamp=sync_row.synced_at,
                collector_user=actor_user,
                collector_username=actor_username,
                collector_role=actor_role,
                sentinel_chain_verified=sync_row.chain_verified,
                now=now,
                seq_offset=collected_count,
            ):
                collected_count += 1

    # GHOST LOCKDOWN records: ContainmentRequest, ContainmentAction, QuarantineRecord, PaperVersion
    creqs = list(
        db.scalars(
            select(ContainmentRequest).where(
                (ContainmentRequest.id == case.containment_request_id)
                | (ContainmentRequest.incident_id == inc.id if inc else False)
                | ((ContainmentRequest.paper_id == paper_id) & (ContainmentRequest.centre_id == centre_id) if paper_id and centre_id else False)
            )
        ).all()
    )
    for cr in creqs:
        snap_cr = {
            "request_uid": cr.request_uid,
            "request_code": cr.request_code,
            "incident_id": cr.incident_id,
            "centre_id": cr.centre_id,
            "device_id": cr.device_id,
            "paper_id": cr.paper_id,
            "paper_version": cr.paper_version,
            "trigger_classification": cr.trigger_classification,
            "status": cr.status,
            "reason": cr.reason,
            "evidence_event_ids": cr.evidence_event_ids_json,
            "evidence_hashes": cr.evidence_hashes_json,
            "initiated_by_username": cr.initiated_by_username,
            "approved_by_username": cr.approved_by_username,
            "approved_at": _iso_utc(cr.approved_at),
            "rejected_by_username": cr.rejected_by_username,
            "rejected_at": _iso_utc(cr.rejected_at),
            "created_at": _iso_utc(cr.created_at),
        }
        if _add_evidence_record(
            db,
            case=case,
            category="lockdown_containment",
            source_system="ghost_lockdown",
            source_table="containment_requests",
            source_record_id=str(cr.id),
            snapshot=snap_cr,
            source_timestamp=cr.created_at,
            collector_user=actor_user,
            collector_username=actor_username,
            collector_role=actor_role,
            now=now,
            seq_offset=collected_count,
        ):
            collected_count += 1

        for ca in db.scalars(
            select(ContainmentAction).where(ContainmentAction.containment_request_id == cr.id)
        ).all():
            snap_ca = {
                "containment_request_id": ca.containment_request_id,
                "actor_username": ca.actor_username,
                "action_type": ca.action_type,
                "note": ca.note,
                "details": ca.details_json,
                "created_at": _iso_utc(ca.created_at),
            }
            if _add_evidence_record(
                db,
                case=case,
                category="lockdown_action",
                source_system="ghost_lockdown",
                source_table="containment_actions",
                source_record_id=str(ca.id),
                snapshot=snap_ca,
                source_timestamp=ca.created_at,
                collector_user=actor_user,
                collector_username=actor_username,
                collector_role=actor_role,
                now=now,
                seq_offset=collected_count,
            ):
                collected_count += 1

    if centre_id is not None:
        for qr in db.scalars(
            select(QuarantineRecord).where(QuarantineRecord.centre_id == centre_id).order_by(QuarantineRecord.id.asc())
        ).all():
            snap_q = {
                "quarantine_code": qr.quarantine_code,
                "scope": qr.scope,
                "status": qr.status,
                "centre_id": qr.centre_id,
                "device_id": qr.device_id,
                "paper_version_id": qr.paper_version_id,
                "containment_request_id": qr.containment_request_id,
                "reason": qr.reason,
                "quarantined_by_username": qr.quarantined_by_username,
                "quarantined_at": _iso_utc(qr.quarantined_at),
                "released_by_username": qr.released_by_username,
                "released_at": _iso_utc(qr.released_at),
            }
            if _add_evidence_record(
                db,
                case=case,
                category="lockdown_quarantine",
                source_system="ghost_lockdown",
                source_table="quarantine_records",
                source_record_id=str(qr.id),
                snapshot=snap_q,
                source_timestamp=qr.quarantined_at,
                collector_user=actor_user,
                collector_username=actor_username,
                collector_role=actor_role,
                now=now,
                seq_offset=collected_count,
            ):
                collected_count += 1

    # Paper versions + encrypted package metadata (NO decryption keys, NO ciphertext, NO questions!)
    pkg_ids: set[int] = set()
    rel_req_ids: set[int] = set()
    reg_ids: set[int] = set()
    if paper_id is not None:
        paper_obj = db.get(Paper, paper_id)
        if paper_obj is not None:
            if paper_obj.merkle_registry_id:
                reg_ids.add(paper_obj.merkle_registry_id)
            if paper_obj.release_request_id:
                rel_req_ids.add(paper_obj.release_request_id)
        for pv in db.scalars(
            select(PaperVersion).where(PaperVersion.paper_id == paper_id).order_by(PaperVersion.version_number.asc())
        ).all():
            if pv.package_id:
                pkg_ids.add(pv.package_id)
            snap_pv = {
                "paper_id": pv.paper_id,
                "version_number": pv.version_number,
                "version_code": pv.version_code,
                "status": pv.status,
                "is_current": pv.is_current,
                "package_id": pv.package_id,
                "forensic_package_hash": pv.forensic_package_hash,
                "question_set_hash": pv.question_set_hash,
                "revoked_by_username": pv.revoked_by_username,
                "revocation_reason": pv.revocation_reason,
                "revoked_at": _iso_utc(pv.revoked_at),
                "activated_at": _iso_utc(pv.activated_at),
            }
            if _add_evidence_record(
                db,
                case=case,
                category="paper_version",
                source_system="ghost_lockdown",
                source_table="paper_versions",
                source_record_id=str(pv.id),
                snapshot=snap_pv,
                source_timestamp=pv.revoked_at or pv.activated_at or pv.created_at,
                collector_user=actor_user,
                collector_username=actor_username,
                collector_role=actor_role,
                now=now,
                seq_offset=collected_count,
            ):
                collected_count += 1

    # GHOST REGENERATION jobs + audits
    rjobs = list(
        db.scalars(
            select(RegenerationJob).where(
                (RegenerationJob.incident_id == inc.id if inc else False)
                | (RegenerationJob.original_paper_id == paper_id if paper_id else False)
            )
        ).all()
    )
    for rj in rjobs:
        if rj.replacement_package_id:
            pkg_ids.add(rj.replacement_package_id)
        if rj.replacement_registry_id:
            reg_ids.add(rj.replacement_registry_id)
        if rj.replacement_release_request_id:
            rel_req_ids.add(rj.replacement_release_request_id)
        snap_rj = {
            "job_uid": rj.job_uid,
            "job_code": rj.job_code,
            "centre_id": rj.centre_id,
            "original_paper_id": rj.original_paper_id,
            "original_version_number": rj.original_version_number,
            "replacement_version_number": rj.replacement_version_number,
            "replacement_package_id": rj.replacement_package_id,
            "replacement_registry_id": rj.replacement_registry_id,
            "replacement_release_request_id": rj.replacement_release_request_id,
            "overall_status": rj.overall_status,
            "approval_status": rj.approval_status,
            "delivery_status": rj.delivery_status,
            "verification_status": rj.verification_status,
            "activation_status": rj.activation_status,
            "is_offline_centre": rj.is_offline_centre,
            "overlap_with_compromised_count": rj.overlap_with_compromised_count,
            "approved_package_hash": rj.approved_package_hash,
            "approved_merkle_root": rj.approved_merkle_root,
            "ack_nonce": rj.ack_nonce,
            "ack_payload": rj.ack_payload_json,
            "created_at": _iso_utc(rj.created_at),
            "activated_at": _iso_utc(rj.activated_at),
        }
        if _add_evidence_record(
            db,
            case=case,
            category="regeneration_job",
            source_system="ghost_regeneration",
            source_table="regeneration_jobs",
            source_record_id=str(rj.id),
            snapshot=snap_rj,
            source_timestamp=rj.created_at,
            collector_user=actor_user,
            collector_username=actor_username,
            collector_role=actor_role,
            now=now,
            seq_offset=collected_count,
        ):
            collected_count += 1

        for ra in db.scalars(
            select(RegenerationAuditEvent)
            .where(RegenerationAuditEvent.regeneration_job_id == rj.id)
            .order_by(RegenerationAuditEvent.created_at.asc())
        ).all():
            snap_ra = {
                "regeneration_job_id": ra.regeneration_job_id,
                "actor_username": ra.actor_username,
                "actor_role": ra.actor_role,
                "event_type": ra.event_type,
                "from_status": ra.from_status,
                "to_status": ra.to_status,
                "note": ra.note,
                "details": ra.details_json,
                "created_at": _iso_utc(ra.created_at),
            }
            if _add_evidence_record(
                db,
                case=case,
                category="regeneration_audit",
                source_system="ghost_regeneration",
                source_table="regeneration_audit_events",
                source_record_id=str(ra.id),
                snapshot=snap_ra,
                source_timestamp=ra.created_at,
                collector_user=actor_user,
                collector_username=actor_username,
                collector_role=actor_role,
                now=now,
                seq_offset=collected_count,
            ):
                collected_count += 1

    # Encrypted package metadata + Merkle Registry leaves (strictly metadata & hashes only)
    for pid in sorted(pkg_ids):
        pkg = db.get(EncryptedPackage, pid)
        if pkg is None:
            continue
        snap_pkg = {
            "package_code": pkg.package_code,
            "paper_id": pkg.paper_id,
            "centre_id": pkg.centre_id,
            "package_version": pkg.package_version,
            "algorithm": pkg.algorithm,
            "kdf_algorithm": pkg.kdf_algorithm,
            "signature_algorithm": pkg.signature_algorithm,
            "signing_key_id": pkg.signing_key_id,
            "question_set_hash": pkg.question_set_hash,
            "package_hash": pkg.package_hash,
            "encryption_status": pkg.encryption_status,
            "signature_status": pkg.signature_status,
            "integrity_status": pkg.integrity_status,
            "created_at": _iso_utc(pkg.created_at),
        }
        if _add_evidence_record(
            db,
            case=case,
            category="encrypted_package",
            source_system="ghost_regeneration",
            source_table="encrypted_packages",
            source_record_id=str(pkg.id),
            snapshot=snap_pkg,
            source_timestamp=pkg.created_at,
            collector_user=actor_user,
            collector_username=actor_username,
            collector_role=actor_role,
            sentinel_chain_verified=(pkg.integrity_status == "verified"),
            now=now,
            seq_offset=collected_count,
        ):
            collected_count += 1

    for rid in sorted(reg_ids):
        reg = db.get(AssignmentRegistry, rid)
        if reg is None:
            continue
        leaf = (
            db.scalar(
                select(AssignmentRegistryLeaf).where(
                    AssignmentRegistryLeaf.registry_id == reg.id,
                    AssignmentRegistryLeaf.centre_id == centre_id,
                )
            )
            if centre_id
            else None
        )
        snap_reg = {
            "registry_code": reg.registry_code,
            "exam_id": reg.exam_id,
            "registry_version": reg.registry_version,
            "merkle_root": reg.merkle_root,
            "status": reg.status,
            "centre_leaf_hash": leaf.leaf_hash if leaf else None,
            "centre_package_hash": leaf.encrypted_package_hash if leaf else None,
            "created_at": _iso_utc(reg.created_at),
        }
        if _add_evidence_record(
            db,
            case=case,
            category="merkle_registry",
            source_system="merkle_registry",
            source_table="assignment_registries",
            source_record_id=str(reg.id),
            snapshot=snap_reg,
            source_timestamp=reg.created_at,
            collector_user=actor_user,
            collector_username=actor_username,
            collector_role=actor_role,
            now=now,
            seq_offset=collected_count,
        ):
            collected_count += 1

    # Trustee release approvals
    for rrq_id in sorted(rel_req_ids):
        rel = db.get(ReleaseRequest, rrq_id)
        if rel is None:
            continue
        approvals = list(
            db.scalars(
                select(TrusteeApproval)
                .where(TrusteeApproval.release_request_id == rel.id)
                .order_by(TrusteeApproval.approved_at.asc())
            ).all()
        )
        snap_rel = {
            "request_code": rel.request_code,
            "exam_id": rel.exam_id,
            "registry_version": rel.registry_version,
            "merkle_root": rel.merkle_root,
            "release_scope": rel.release_scope,
            "target_centre_id": rel.target_centre_id,
            "status": rel.status,
            "approval_count": len(approvals),
            "quorum_required": rel.quorum_required,
            "created_at": _iso_utc(rel.created_at),
        }
        if _add_evidence_record(
            db,
            case=case,
            category="trustee_release",
            source_system="trustee_release",
            source_table="release_requests",
            source_record_id=str(rel.id),
            snapshot=snap_rel,
            source_timestamp=rel.created_at,
            collector_user=actor_user,
            collector_username=actor_username,
            collector_role=actor_role,
            now=now,
            seq_offset=collected_count,
        ):
            collected_count += 1

    # Centre-scoped operational audit records
    if centre_id is not None:
        audit_rows = list(
            db.scalars(
                select(AuditLog)
                .where(AuditLog.centre_id == centre_id)
                .order_by(AuditLog.created_at.desc())
                .limit(25)
            ).all()
        )
        for au in audit_rows:
            snap_au = {
                "actor_username": au.actor_username,
                "actor_role": au.actor_role,
                "action": au.action,
                "resource_type": au.resource_type,
                "resource_id": au.resource_id,
                "centre_id": au.centre_id,
                "outcome": au.outcome,
                "details": au.details,
                "created_at": _iso_utc(au.created_at),
            }
            if _add_evidence_record(
                db,
                case=case,
                category="audit_log",
                source_system="platform_audit",
                source_table="audit_logs",
                source_record_id=str(au.id),
                snapshot=snap_au,
                source_timestamp=au.created_at,
                collector_user=actor_user,
                collector_username=actor_username,
                collector_role=actor_role,
                now=now,
                seq_offset=collected_count,
            ):
                collected_count += 1

    case.last_activity_at = now
    record_audit_log(
        db,
        action="forensics_evidence_collected",
        resource_type="forensic_case",
        resource_id=case.case_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_role,
        centre_id=case.centre_id,
        outcome="success",
        details={"collected_now": collected_count, "missing_sources": missing_sources},
    )
    db.flush()
    return {"collected_now": collected_count, "missing_sources": missing_sources}


def maybe_create_auto_forensic_case(
    db: Session,
    *,
    incident: SecurityIncident,
    trigger_source: str,
    containment_request_id: int | None = None,
    actor_user: User | None = None,
    actor_username: str = "ghost-forensics-engine",
    commit: bool = False,
) -> ForensicCase | None:
    """
    Automatically create a ForensicCase ONLY for eligible high-confidence incidents:
    confirmed compromise, agent tampering/key compromise, approved containment revocation,
    or critical multi-attempt escalation of high-risk compromise types.
    Ordinary warning_1 / warning_2 events MUST NOT create automatic cases.
    """
    eligible = (
        incident.confirmed_compromise
        or trigger_source in ("auto_compromise", "auto_tamper", "auto_containment")
        or (
            incident.escalation_label in ("critical_escalation", "confirmed_compromise")
            and incident.severity == "critical"
            and (
                incident.category in HIGH_RISK_FORENSIC_EVENTS
                or containment_request_id is not None
            )
        )
    )
    if not eligible:
        return None

    existing = db.scalar(
        select(ForensicCase).where(
            ForensicCase.incident_id == incident.id,
            ForensicCase.allow_multiple_for_incident.is_(False),
            ForensicCase.status != "closed",
        )
    )
    if existing is not None:
        if containment_request_id and existing.containment_request_id is None:
            existing.containment_request_id = containment_request_id
        collect_case_evidence(
            db,
            case=existing,
            actor_user=actor_user,
            actor_username=actor_username,
            actor_role="SYSTEM" if actor_user is None else actor_user.role_code,
        )
        if commit:
            db.commit()
        return existing

    now = _utc_now()
    sev = incident.severity if incident.severity in ("medium", "high", "critical") else "critical"
    case = ForensicCase(
        case_uid=str(uuid.uuid4()),
        case_code=f"FOR-{now.year}-{uuid.uuid4().hex[:6].upper()}",
        incident_id=incident.id,
        containment_request_id=containment_request_id,
        exam_id=incident.exam_id,
        centre_id=incident.centre_id,
        paper_id=incident.paper_id,
        paper_version=incident.paper_version,
        title=f"Forensic Investigation — {incident.incident_code}: {incident.category.replace('_', ' ')}",
        description=(
            f"Automated Ghost Forensics investigation initiated via '{trigger_source}'. "
            f"Source incident summary: {incident.summary}"
        ),
        severity=sev,
        trigger_source=trigger_source,
        status="open",
        allow_multiple_for_incident=False,
        created_by_user_id=actor_user.id if actor_user else None,
        created_by_username=actor_username,
        opened_at=now,
        last_activity_at=now,
    )
    db.add(case)
    db.flush()

    record_audit_log(
        db,
        action="forensics_case_auto_created",
        resource_type="forensic_case",
        resource_id=case.case_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SYSTEM",
        centre_id=case.centre_id,
        outcome="success",
        details={
            "incident_id": incident.id,
            "incident_code": incident.incident_code,
            "trigger_source": trigger_source,
            "containment_request_id": containment_request_id,
        },
    )
    collect_case_evidence(
        db,
        case=case,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SYSTEM",
    )
    if commit:
        db.commit()
        db.refresh(case)
    return case


def create_forensic_case(
    db: Session,
    *,
    title: str,
    description: str,
    severity: str = "high",
    incident_id: int | None = None,
    centre_id: int | None = None,
    paper_id: int | None = None,
    paper_version: int | None = None,
    containment_request_id: int | None = None,
    allow_multiple_for_incident: bool = False,
    assigned_investigator_user_id: int | None = None,
    actor_user: User | None,
    actor_username: str,
) -> dict[str, Any]:
    inc = db.get(SecurityIncident, incident_id) if incident_id is not None else None
    if incident_id is not None and inc is None:
        raise HTTPException(status_code=404, detail="Referenced SecurityIncident not found.")

    if inc is not None and not allow_multiple_for_incident:
        dup = db.scalar(
            select(ForensicCase).where(
                ForensicCase.incident_id == inc.id,
                ForensicCase.allow_multiple_for_incident.is_(False),
                ForensicCase.status != "closed",
            )
        )
        if dup is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Active forensic case {dup.case_code} already exists for incident {inc.incident_code}. "
                    "Pass allow_multiple_for_incident=true for an explicitly authorized separate investigation."
                ),
            )

    inv_user = None
    if assigned_investigator_user_id is not None:
        inv_user = db.get(User, assigned_investigator_user_id)
        if inv_user is None or not inv_user.is_active or inv_user.role_code not in ("INVESTIGATOR", "SUPER_ADMIN"):
            raise HTTPException(
                status_code=422,
                detail="Assigned investigator must be an active user with role INVESTIGATOR or SUPER_ADMIN.",
            )

    now = _utc_now()
    case = ForensicCase(
        case_uid=str(uuid.uuid4()),
        case_code=f"FOR-{now.year}-{uuid.uuid4().hex[:6].upper()}",
        incident_id=inc.id if inc else None,
        containment_request_id=containment_request_id,
        exam_id=inc.exam_id if inc else None,
        centre_id=centre_id if centre_id is not None else (inc.centre_id if inc else None),
        paper_id=paper_id if paper_id is not None else (inc.paper_id if inc else None),
        paper_version=paper_version if paper_version is not None else (inc.paper_version if inc else None),
        title=title.strip(),
        description=description.strip(),
        severity=severity,
        trigger_source="manual",
        status="under_investigation" if inv_user is not None else "open",
        allow_multiple_for_incident=allow_multiple_for_incident,
        assigned_investigator_user_id=inv_user.id if inv_user else None,
        assigned_investigator_username=inv_user.username if inv_user else None,
        assigned_at=now if inv_user is not None else None,
        created_by_user_id=actor_user.id if actor_user else None,
        created_by_username=actor_username,
        opened_at=now,
        last_activity_at=now,
    )
    db.add(case)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Duplicate primary forensic case conflict for this incident.",
        ) from exc

    record_audit_log(
        db,
        action="forensics_case_created",
        resource_type="forensic_case",
        resource_id=case.case_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_user.role_code if actor_user else "SUPER_ADMIN",
        centre_id=case.centre_id,
        outcome="success",
        details={
            "incident_id": case.incident_id,
            "allow_multiple": allow_multiple_for_incident,
            "assigned_investigator": case.assigned_investigator_username,
        },
    )
    collect_case_evidence(
        db,
        case=case,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_user.role_code if actor_user else "SUPER_ADMIN",
    )
    db.commit()
    return get_case_detail(db, case_id=case.id, actor_user=actor_user, actor_role=actor_user.role_code if actor_user else "SUPER_ADMIN")


def assign_case_investigator(
    db: Session,
    *,
    case_id: int,
    investigator_user_id: int,
    actor_user: User | None,
    actor_username: str,
) -> dict[str, Any]:
    case = assert_case_access(
        db,
        case_id=case_id,
        actor_user=actor_user,
        actor_role=actor_user.role_code if actor_user else "SUPER_ADMIN",
        require_admin=True,
    )
    if case.status == "closed":
        raise HTTPException(status_code=409, detail="Cannot assign investigator to a closed forensic case.")

    inv_user = db.get(User, investigator_user_id)
    if inv_user is None or not inv_user.is_active or inv_user.role_code not in ("INVESTIGATOR", "SUPER_ADMIN"):
        raise HTTPException(
            status_code=422,
            detail="Target user must be an active user with role INVESTIGATOR or SUPER_ADMIN.",
        )

    now = _utc_now()
    case.assigned_investigator_user_id = inv_user.id
    case.assigned_investigator_username = inv_user.username
    case.assigned_at = now
    if case.status == "open":
        case.status = "under_investigation"
    case.last_activity_at = now

    record_audit_log(
        db,
        action="forensics_case_assigned",
        resource_type="forensic_case",
        resource_id=case.case_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_user.role_code if actor_user else "SUPER_ADMIN",
        centre_id=case.centre_id,
        outcome="success",
        details={"assigned_investigator": inv_user.username, "assigned_user_id": inv_user.id},
    )
    db.commit()
    return get_case_detail(db, case_id=case.id, actor_user=actor_user, actor_role="SUPER_ADMIN")


def verify_evidence_integrity(
    db: Session,
    *,
    case_id: int,
    evidence_id: int,
    actor_user: User | None,
    actor_username: str,
    actor_role: str,
) -> dict[str, Any]:
    case = assert_case_access(db, case_id=case_id, actor_user=actor_user, actor_role=actor_role)
    ev = db.get(ForensicEvidence, evidence_id)
    if ev is None or ev.case_id != case.id:
        raise HTTPException(status_code=404, detail="Evidence item not found in this case.")

    now = _utc_now()
    failure_reasons: list[str] = []

    recomputed_content = compute_content_hash(ev.original_snapshot_json or {})
    content_hash_ok = hmac.compare_digest(recomputed_content, ev.original_content_hash.lower())
    if not content_hash_ok:
        failure_reasons.append("Captured evidence snapshot SHA-256 differs from recorded original_content_hash.")

    recomputed_env = compute_evidence_integrity_hash(
        source_table=ev.source_table,
        source_record_id=ev.source_record_id,
        original_content_hash=ev.original_content_hash,
        collection_timestamp_iso=normalize_utc_iso(ev.collection_timestamp),
        collector_username=ev.collector_username,
    )
    envelope_ok = hmac.compare_digest(recomputed_env, ev.evidence_integrity_hash.lower())
    if not envelope_ok:
        failure_reasons.append("Evidence integrity envelope hash mismatch.")

    # Verify full append-only custody chain
    custody_rows = list(
        db.scalars(
            select(EvidenceCustodyEvent)
            .where(EvidenceCustodyEvent.evidence_id == ev.id)
            .order_by(EvidenceCustodyEvent.sequence_number.asc())
        ).all()
    )
    custody_ok = len(custody_rows) > 0
    expected_prev = GENESIS_CUSTODY_HASH
    for idx, c_row in enumerate(custody_rows, start=1):
        if c_row.sequence_number != idx or not hmac.compare_digest(c_row.previous_custody_hash.lower(), expected_prev):
            custody_ok = False
            failure_reasons.append(f"Custody chain break at sequence #{c_row.sequence_number}.")
            break
        rec_c_hash = compute_custody_event_hash(
            evidence_uid=ev.evidence_uid,
            sequence_number=c_row.sequence_number,
            action=c_row.action,
            actor_username=c_row.actor_username,
            timestamp_iso=normalize_utc_iso(c_row.timestamp),
            previous_custody_hash=c_row.previous_custody_hash,
            reason=c_row.reason,
            evidence_integrity_hash=ev.evidence_integrity_hash,
        )
        if not hmac.compare_digest(rec_c_hash, c_row.current_custody_hash.lower()):
            custody_ok = False
            failure_reasons.append(f"Custody event hash tampered at sequence #{c_row.sequence_number}.")
            break
        sig_v = _verify_custody_signature(c_row)
        if sig_v is False:
            custody_ok = False
            failure_reasons.append(f"Custody event Ed25519 signature invalid at sequence #{c_row.sequence_number}.")
            break
        expected_prev = c_row.current_custody_hash.lower()

    # Source presence + Sentinel event hash re-check
    source_present = True
    sentinel_ok: bool | None = ev.sentinel_chain_verified
    if ev.source_table == "security_events":
        src = db.get(SecurityEvent, int(ev.source_record_id)) if ev.source_record_id.isdigit() else None
        if src is None:
            source_present = False
            failure_reasons.append("Original security_events source record missing from live database.")
        else:
            dev_row = db.get(SecurityDevice, src.device_id)
            re_h = (
                compute_event_evidence_hash(
                    event_id=src.event_id,
                    centre_id=src.centre_id,
                    device_uid=dev_row.device_uid,
                    paper_id=src.paper_id,
                    paper_version=src.paper_version,
                    sequence_number=src.sequence_number,
                    event_type=src.event_type,
                    timestamp=src.timestamp,
                    severity=src.severity,
                    actor_identity=src.actor_identity,
                    process_identity=src.process_identity,
                    file_path_redacted=src.file_path_redacted,
                    description=src.description,
                    metadata_json=src.metadata_json or {},
                    previous_event_hash=src.previous_event_hash,
                )
                if dev_row
                else None
            )
            sentinel_ok = bool(src.chain_verified and re_h and hmac.compare_digest(re_h, src.evidence_hash))
            if not sentinel_ok or not hmac.compare_digest(
                str(ev.original_snapshot_json.get("evidence_hash", "")), src.evidence_hash
            ):
                failure_reasons.append("Live Sentinel security_event hash drifted or failed hash-chain verification.")
    elif ev.source_table == "encrypted_packages":
        src_p = db.get(EncryptedPackage, int(ev.source_record_id)) if ev.source_record_id.isdigit() else None
        if src_p is None:
            source_present = False
            failure_reasons.append("Referenced EncryptedPackage missing.")
        elif str(ev.original_snapshot_json.get("package_hash", "")) != src_p.package_hash:
            failure_reasons.append("Live EncryptedPackage package_hash drifted from captured forensic snapshot.")

    all_ok = content_hash_ok and envelope_ok and custody_ok and source_present and (sentinel_ok is not False)
    if all_ok:
        ev.integrity_status = "verified"
        ev.preservation_status = "verified"
        ev.verification_note = (
            "SHA-256 content hash, domain envelope, and custody chain verified cleanly "
            "(proves integrity relative to captured record, not independent factual truth)."
        )
        cust_action = "verified"
    else:
        ev.integrity_status = "compromised" if (not content_hash_ok or not envelope_ok or not custody_ok or failure_reasons) else "unverified"
        ev.preservation_status = "missing_source" if not source_present else "compromised"
        ev.verification_note = "; ".join(failure_reasons) or "Evidence integrity could not be verified."
        case.integrity_warning = True
        case.integrity_warning_reason = ev.verification_note
        cust_action = "flagged_compromised"

    ev.sentinel_chain_verified = sentinel_ok
    ev.last_verified_at = now
    case.last_activity_at = now

    _append_custody_event(
        db,
        evidence=ev,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_role,
        action=cust_action,
        reason=ev.verification_note,
        at_time=now,
    )
    record_audit_log(
        db,
        action="forensics_evidence_verified",
        resource_type="forensic_evidence",
        resource_id=ev.evidence_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_role,
        centre_id=case.centre_id,
        outcome="success" if all_ok else "error",
        details={
            "case_code": case.case_code,
            "integrity_status": ev.integrity_status,
            "failure_reasons": failure_reasons,
        },
    )
    db.commit()
    db.refresh(ev)
    return {
        "evidence": _evidence_to_dict(db, ev, include_details=True),
        "content_hash_valid": content_hash_ok,
        "envelope_hash_valid": envelope_ok,
        "custody_chain_valid": custody_ok,
        "source_record_present": source_present,
        "sentinel_chain_valid": sentinel_ok,
        "failure_reasons": failure_reasons,
    }


def inspect_evidence(
    db: Session,
    *,
    case_id: int,
    evidence_id: int,
    actor_user: User | None,
    actor_username: str,
    actor_role: str,
) -> dict[str, Any]:
    case = assert_case_access(db, case_id=case_id, actor_user=actor_user, actor_role=actor_role)
    ev = db.get(ForensicEvidence, evidence_id)
    if ev is None or ev.case_id != case.id:
        raise HTTPException(status_code=404, detail="Evidence item not found.")

    now = _utc_now()
    _append_custody_event(
        db,
        evidence=ev,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_role,
        action="inspected",
        reason="Investigator/Admin inspected captured forensic snapshot and custody metadata.",
        at_time=now,
    )
    case.last_activity_at = now
    record_audit_log(
        db,
        action="forensics_evidence_inspected",
        resource_type="forensic_evidence",
        resource_id=ev.evidence_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_role,
        centre_id=case.centre_id,
        outcome="success",
        details={"case_code": case.case_code},
    )
    db.commit()
    return _evidence_to_dict(db, ev, include_details=True)


def add_evidence_annotation(
    db: Session,
    *,
    case_id: int,
    evidence_id: int,
    content: str,
    parent_annotation_id: int | None = None,
    actor_user: User | None,
    actor_username: str,
    actor_role: str,
) -> dict[str, Any]:
    case = assert_case_access(db, case_id=case_id, actor_user=actor_user, actor_role=actor_role)
    ev = db.get(ForensicEvidence, evidence_id)
    if ev is None or ev.case_id != case.id:
        raise HTTPException(status_code=404, detail="Evidence item not found.")
    if case.status == "closed":
        raise HTTPException(status_code=409, detail="Cannot annotate a closed forensic case.")

    max_v = int(
        db.scalar(
            select(func.max(ForensicAnnotation.version_number)).where(
                ForensicAnnotation.evidence_id == ev.id
            )
        )
        or 0
    )
    now = _utc_now()
    ann = ForensicAnnotation(
        annotation_uid=str(uuid.uuid4()),
        case_id=case.id,
        evidence_id=ev.id,
        version_number=max_v + 1,
        parent_annotation_id=parent_annotation_id,
        content=content.strip(),
        author_user_id=actor_user.id if actor_user else None,
        author_username=actor_username,
        author_role=actor_role,
        created_at=now,
    )
    db.add(ann)
    db.flush()

    _append_custody_event(
        db,
        evidence=ev,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_role,
        action="annotated_ref",
        reason=f"Added separate investigator annotation v{ann.version_number} (original snapshot untouched).",
        at_time=now,
    )
    case.last_activity_at = now
    record_audit_log(
        db,
        action="forensics_annotation_created",
        resource_type="forensic_annotation",
        resource_id=ann.annotation_uid,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_role,
        centre_id=case.centre_id,
        outcome="success",
        details={"case_code": case.case_code, "evidence_code": ev.evidence_code, "version": ann.version_number},
    )
    db.commit()
    return {
        "id": ann.id,
        "annotation_uid": ann.annotation_uid,
        "evidence_id": ann.evidence_id,
        "version_number": ann.version_number,
        "parent_annotation_id": ann.parent_annotation_id,
        "content": ann.content,
        "author_username": ann.author_username,
        "author_role": ann.author_role,
        "created_at": ann.created_at.isoformat(),
    }


def export_evidence_package(
    db: Session,
    *,
    case_id: int,
    evidence_id: int,
    reason: str,
    actor_user: User | None,
    actor_username: str,
    actor_role: str,
) -> dict[str, Any]:
    case = assert_case_access(db, case_id=case_id, actor_user=actor_user, actor_role=actor_role)
    ev = db.get(ForensicEvidence, evidence_id)
    if ev is None or ev.case_id != case.id:
        raise HTTPException(status_code=404, detail="Evidence item not found.")

    now = _utc_now()
    _append_custody_event(
        db,
        evidence=ev,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_role,
        action="exported",
        reason=reason.strip() or "Authorized sanitized forensic evidence export.",
        at_time=now,
    )
    case.last_activity_at = now
    record_audit_log(
        db,
        action="forensics_evidence_exported",
        resource_type="forensic_evidence",
        resource_id=ev.evidence_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_role,
        centre_id=case.centre_id,
        outcome="success",
        details={"case_code": case.case_code, "reason": reason.strip()},
    )
    db.commit()
    return {
        "exported_at": now.isoformat(),
        "case_code": case.case_code,
        "evidence": _evidence_to_dict(db, ev, include_details=True),
        "sanitization_notice": "No decryption keys, signing private keys, or plaintext examination questions included.",
    }


def reconstruct_case_timeline(db: Session, *, case: ForensicCase) -> dict[str, Any]:
    """
    Correlate chronological UTC timestamps across Sentinel, Device Syncs, Release/Trustees,
    Lockdown, Regeneration, and Platform Audit — flagging delayed offline sync and explicit
    unobserved timeline gaps without fabricating missing activity.
    """
    evidence_rows = list(
        db.scalars(select(ForensicEvidence).where(ForensicEvidence.case_id == case.id)).all()
    )
    ev_by_key = {(e.source_table, e.source_record_id): e for e in evidence_rows}

    entries: list[dict[str, Any]] = []

    def _ev_ref(table: str, rec_id: str | int) -> tuple[str | None, str]:
        e = ev_by_key.get((table, str(rec_id)))
        return (e.evidence_code, e.integrity_status) if e else (None, "uncollected")

    inc = db.get(SecurityIncident, case.incident_id) if case.incident_id else None
    centre_id = case.centre_id or (inc.centre_id if inc else None)
    paper_id = case.paper_id or (inc.paper_id if inc else None)
    centre_obj = db.get(Centre, centre_id) if centre_id else None
    centre_code = centre_obj.code if centre_obj else None

    if inc is not None:
        code_ref, int_st = _ev_ref("security_incidents", inc.id)
        entries.append(
            {
                "timestamp": _iso_utc(inc.first_seen_at),
                "source": "ghost_sentinel",
                "event_type": f"incident_opened:{inc.category}",
                "summary": inc.title,
                "actor_or_device": None,
                "centre_code": centre_code,
                "paper_id": inc.paper_id,
                "paper_version": inc.paper_version,
                "evidence_ref": code_ref,
                "integrity_status": int_st,
                "delayed_offline_sync": False,
                "original_timestamp": _iso_utc(inc.first_seen_at),
                "received_timestamp": None,
            }
        )

    # SecurityEvents & Sync batches
    stmt_sev = select(SecurityEvent)
    if inc is not None:
        stmt_sev = stmt_sev.where(SecurityEvent.incident_id == inc.id)
    elif centre_id is not None:
        stmt_sev = stmt_sev.where(SecurityEvent.centre_id == centre_id)
    else:
        stmt_sev = stmt_sev.where(False)  # empty safely

    for sev in db.scalars(stmt_sev.order_by(SecurityEvent.timestamp.asc())).all():
        dev = db.get(SecurityDevice, sev.device_id)
        code_ref, int_st = _ev_ref("security_events", sev.id)
        orig_ts = _to_utc(sev.timestamp)
        recv_ts = _to_utc(sev.received_at)
        lag_sec = int((recv_ts - orig_ts).total_seconds()) if (orig_ts and recv_ts) else 0
        delayed = sev.synchronization_status == "buffered_reconciled" or lag_sec > 120
        entries.append(
            {
                "timestamp": _iso_utc(orig_ts),
                "source": "ghost_sentinel",
                "event_type": sev.event_type,
                "summary": f"{sev.description}" + (f" [OFFLINE DELAYED SYNC +{lag_sec}s]" if delayed else ""),
                "actor_or_device": f"{sev.actor_identity} @ {dev.device_code if dev else sev.device_id}",
                "centre_code": centre_code,
                "paper_id": sev.paper_id,
                "paper_version": sev.paper_version,
                "evidence_ref": code_ref,
                "integrity_status": "compromised" if not sev.chain_verified else int_st,
                "delayed_offline_sync": delayed,
                "sync_lag_seconds": max(0, lag_sec),
                "original_timestamp": _iso_utc(orig_ts),
                "received_timestamp": _iso_utc(recv_ts),
            }
        )

    # Lockdown Containment & Quarantines
    for cr in db.scalars(
        select(ContainmentRequest).where(
            (ContainmentRequest.id == case.containment_request_id)
            | (ContainmentRequest.incident_id == inc.id if inc else False)
        )
    ).all():
        code_ref, int_st = _ev_ref("containment_requests", cr.id)
        entries.append(
            {
                "timestamp": _iso_utc(cr.created_at),
                "source": "ghost_lockdown",
                "event_type": "containment_requested",
                "summary": f"{cr.request_code}: {cr.reason}",
                "actor_or_device": cr.initiated_by_username,
                "centre_code": centre_code,
                "paper_id": cr.paper_id,
                "paper_version": cr.paper_version,
                "evidence_ref": code_ref,
                "integrity_status": int_st,
                "delayed_offline_sync": False,
                "original_timestamp": _iso_utc(cr.created_at),
                "received_timestamp": None,
            }
        )
        if cr.approved_at:
            entries.append(
                {
                    "timestamp": _iso_utc(cr.approved_at),
                    "source": "ghost_lockdown",
                    "event_type": "containment_approved_and_revoked",
                    "summary": f"{cr.request_code} approved; paper v{cr.paper_version} revoked.",
                    "actor_or_device": cr.approved_by_username,
                    "centre_code": centre_code,
                    "paper_id": cr.paper_id,
                    "paper_version": cr.paper_version,
                    "evidence_ref": code_ref,
                    "integrity_status": int_st,
                    "delayed_offline_sync": False,
                    "original_timestamp": _iso_utc(cr.approved_at),
                    "received_timestamp": None,
                }
            )

    # Paper Versions + Regeneration + Release Approvals
    if paper_id is not None:
        for pv in db.scalars(
            select(PaperVersion).where(PaperVersion.paper_id == paper_id).order_by(PaperVersion.version_number.asc())
        ).all():
            code_ref, int_st = _ev_ref("paper_versions", pv.id)
            for label, dt_val in [
                (f"paper_v{pv.version_number}_prepared", pv.prepared_at),
                (f"paper_v{pv.version_number}_encrypted", pv.encrypted_at),
                (f"paper_v{pv.version_number}_released", pv.released_at),
                (f"paper_v{pv.version_number}_flagged", pv.flagged_at),
                (f"paper_v{pv.version_number}_revoked", pv.revoked_at),
                (f"paper_v{pv.version_number}_activated", pv.activated_at),
            ]:
                if dt_val is not None:
                    entries.append(
                        {
                            "timestamp": _iso_utc(dt_val),
                            "source": "ghost_lockdown" if "revoked" in label or "flagged" in label else "paper_lifecycle",
                            "event_type": label,
                            "summary": f"{pv.version_code} entered '{label.split('_')[-1]}' state.",
                            "actor_or_device": pv.revoked_by_username if "revoked" in label else None,
                            "centre_code": centre_code,
                            "paper_id": pv.paper_id,
                            "paper_version": pv.version_number,
                            "evidence_ref": code_ref,
                            "integrity_status": int_st,
                            "delayed_offline_sync": False,
                            "original_timestamp": _iso_utc(dt_val),
                            "received_timestamp": None,
                        }
                    )

    for rj in db.scalars(
        select(RegenerationJob).where(
            (RegenerationJob.incident_id == inc.id if inc else False)
            | (RegenerationJob.original_paper_id == paper_id if paper_id else False)
        )
    ).all():
        for ra in db.scalars(
            select(RegenerationAuditEvent)
            .where(RegenerationAuditEvent.regeneration_job_id == rj.id)
            .order_by(RegenerationAuditEvent.created_at.asc())
        ).all():
            code_ref, int_st = _ev_ref("regeneration_audit_events", ra.id)
            entries.append(
                {
                    "timestamp": _iso_utc(ra.created_at),
                    "source": "ghost_regeneration",
                    "event_type": ra.event_type,
                    "summary": ra.note,
                    "actor_or_device": ra.actor_username,
                    "centre_code": centre_code,
                    "paper_id": rj.original_paper_id,
                    "paper_version": rj.replacement_version_number,
                    "evidence_ref": code_ref,
                    "integrity_status": int_st,
                    "delayed_offline_sync": False,
                    "original_timestamp": _iso_utc(ra.created_at),
                    "received_timestamp": None,
                }
            )
        if rj.replacement_release_request_id:
            for appr in db.scalars(
                select(TrusteeApproval)
                .where(TrusteeApproval.release_request_id == rj.replacement_release_request_id)
                .order_by(TrusteeApproval.approved_at.asc())
            ).all():
                tr = db.get(Trustee, appr.trustee_id)
                code_ref, int_st = _ev_ref("release_requests", rj.replacement_release_request_id)
                entries.append(
                    {
                        "timestamp": _iso_utc(appr.approved_at),
                        "source": "trustee_release",
                        "event_type": "trustee_approval_signed",
                        "summary": f"Trustee {tr.code if tr else appr.trustee_id} signed replacement release approval.",
                        "actor_or_device": tr.code if tr else str(appr.trustee_id),
                        "centre_code": centre_code,
                        "paper_id": rj.original_paper_id,
                        "paper_version": rj.replacement_version_number,
                        "evidence_ref": code_ref,
                        "integrity_status": int_st,
                        "delayed_offline_sync": False,
                        "original_timestamp": _iso_utc(appr.approved_at),
                        "received_timestamp": None,
                    }
                )

    entries.sort(key=lambda x: x["timestamp"] or "")

    # Identify explicit timeline gaps (>30 minutes between logged records) rather than inventing missing activity
    gaps: list[dict[str, Any]] = []
    for i in range(1, len(entries)):
        t_prev = datetime.fromisoformat(entries[i - 1]["timestamp"])
        t_curr = datetime.fromisoformat(entries[i]["timestamp"])
        gap_sec = int((t_curr - t_prev).total_seconds())
        if gap_sec >= 1800:
            gaps.append(
                {
                    "gap_start": entries[i - 1]["timestamp"],
                    "gap_end": entries[i]["timestamp"],
                    "duration_seconds": gap_sec,
                    "reason": "Unobserved activity gap (>30m) — no telemetry recorded; no events inferred.",
                }
            )

    return {
        "case_code": case.case_code,
        "timezone_note": "All timestamps normalized to UTC; render in user local timezone client-side.",
        "total_events": len(entries),
        "delayed_offline_events": sum(1 for e in entries if e["delayed_offline_sync"]),
        "timeline": entries,
        "unobserved_gaps": gaps,
    }


def build_event_correlation(db: Session, *, case: ForensicCase) -> dict[str, Any]:
    """
    Correlate entities across Sentinel, Lockdown, Regeneration, Packages, and Users.
    Explicitly separates cryptographically_verified, directly_observed, inferred, and unresolved links.
    Temporal proximity alone is never presented as causal proof.
    """
    evidence_rows = list(
        db.scalars(select(ForensicEvidence).where(ForensicEvidence.case_id == case.id)).all()
    )
    correlations: list[dict[str, Any]] = []

    inc = db.get(SecurityIncident, case.incident_id) if case.incident_id else None
    centre_id = case.centre_id or (inc.centre_id if inc else None)
    paper_id = case.paper_id or (inc.paper_id if inc else None)

    sevs = (
        list(
            db.scalars(
                select(SecurityEvent)
                .where(SecurityEvent.incident_id == inc.id)
                .order_by(SecurityEvent.timestamp.asc())
            ).all()
        )
        if inc
        else []
    )
    creqs = (
        list(
            db.scalars(
                select(ContainmentRequest).where(
                    (ContainmentRequest.incident_id == inc.id if inc else False)
                    | (ContainmentRequest.id == case.containment_request_id)
                )
            ).all()
        )
    )
    rjobs = (
        list(
            db.scalars(
                select(RegenerationJob).where(
                    (RegenerationJob.incident_id == inc.id if inc else False)
                    | (RegenerationJob.original_paper_id == paper_id if paper_id else False)
                )
            ).all()
        )
    )

    for s in sevs:
        dev = db.get(SecurityDevice, s.device_id)
        correlations.append(
            {
                "correlation_id": f"CORR-EV-{s.id}",
                "relationship_type": "cryptographically_verified" if s.chain_verified else "unresolved",
                "source_entity": f"Device:{dev.device_code if dev else s.device_id}",
                "target_entity": f"Paper:{s.paper_id or 'N/A'}:v{s.paper_version or '?'}",
                "why_linked": (
                    f"Signed device event {s.event_id} (seq #{s.sequence_number}) targets centre #{s.centre_id} "
                    f"and carries Sentinel SHA-256 hash {s.evidence_hash[:12]}..."
                ),
                "caveat": (
                    "Hash chain verifies telemetry integrity relative to device buffer — not actor culpability."
                    if s.chain_verified
                    else "Sentinel hash-chain verification FAILED; event authenticity unresolved."
                ),
            }
        )
        if s.synchronization_status == "buffered_reconciled":
            correlations.append(
                {
                    "correlation_id": f"CORR-OFF-{s.id}",
                    "relationship_type": "directly_observed",
                    "source_entity": f"OfflineSync:{s.sync_batch_id or 'buffered'}",
                    "target_entity": f"SecurityEvent:{s.event_id}",
                    "why_linked": (
                        f"Offline centre buffered event at {_iso_utc(s.timestamp)} and reconciled at {_iso_utc(s.received_at)}."
                    ),
                    "caveat": "Sync timestamp reflects connectivity restoration, not original event execution time.",
                }
            )

    for cr in creqs:
        correlations.append(
            {
                "correlation_id": f"CORR-LOCK-{cr.id}",
                "relationship_type": "directly_observed",
                "source_entity": f"Incident:{inc.incident_code if inc else cr.incident_id}",
                "target_entity": f"ContainmentRequest:{cr.request_code} (Paper:{cr.paper_id}:v{cr.paper_version})",
                "why_linked": f"Containment foreign-key link & evidence hashes bound to {cr.request_code}.",
                "caveat": "Direct operational state link in Ghost Lockdown.",
            }
        )

    for rj in rjobs:
        correlations.append(
            {
                "correlation_id": f"CORR-RGN-{rj.id}",
                "relationship_type": "cryptographically_verified" if rj.approved_merkle_root else "directly_observed",
                "source_entity": f"ContainmentRequest:{rj.containment_request_id or 'manual'}",
                "target_entity": f"RegenerationJob:{rj.job_code} (v{rj.replacement_version_number or '?'})",
                "why_linked": (
                    f"Replacement job bound to paper #{rj.original_paper_id}, Merkle root "
                    f"{(rj.approved_merkle_root or 'pending')[:12]}, and centre ack '{rj.verification_status}'."
                ),
                "caveat": "Replacement activation strictly gated behind 3-of-5 Ed25519 trustee quorum + centre receipt.",
            }
        )

    # Check account/temporal correlations without claiming causation
    actor_names = {s.actor_identity for s in sevs if s.actor_identity and s.actor_identity != "unknown"}
    for actor in sorted(actor_names):
        matched_user = db.scalar(select(User).where(User.username == actor))
        if matched_user is not None:
            correlations.append(
                {
                    "correlation_id": f"CORR-USR-{matched_user.id}",
                    "relationship_type": "inferred",
                    "source_entity": f"User:{matched_user.username} ({matched_user.role_code})",
                    "target_entity": f"Incident:{inc.incident_code if inc else case.case_code}",
                    "why_linked": f"Username '{actor}' matches local actor_identity string on device event.",
                    "caveat": "INFERRED ONLY (not proof of causation): string match may reflect spoofing, shared terminal, or compromised credentials.",
                }
            )
        else:
            correlations.append(
                {
                    "correlation_id": f"CORR-UNRES-{sha256_hex(actor.encode())[:8]}",
                    "relationship_type": "unresolved",
                    "source_entity": f"LocalActor:{actor}",
                    "target_entity": f"Centre:{centre_id or '?'}",
                    "why_linked": f"Event references local actor '{actor}', which does not map to a centralized RBAC account.",
                    "caveat": "Unresolved identity: OS process/account attribution requires host-level inspection.",
                }
            )

    return {
        "case_code": case.case_code,
        "evidence_count": len(evidence_rows),
        "correlations": correlations,
    }


def run_attribution_analysis(db: Session, *, case: ForensicCase) -> dict[str, Any]:
    """
    Structured, conservative attribution assessment.
    Never automatically assigns personal guilt; explicitly lists supporting, contradicting,
    and missing evidence alongside account-compromise/shared-device/offline-delay caveats.
    """
    evidence_rows = list(
        db.scalars(select(ForensicEvidence).where(ForensicEvidence.case_id == case.id)).all()
    )
    compromised_ev = [e for e in evidence_rows if e.integrity_status == "compromised"]
    inc = db.get(SecurityIncident, case.incident_id) if case.incident_id else None
    sevs = (
        list(db.scalars(select(SecurityEvent).where(SecurityEvent.incident_id == inc.id)).all())
        if inc
        else []
    )
    dev_ev_refs = [e.evidence_code for e in evidence_rows if e.category in ("sentinel_event", "sentinel_device")]

    assessments: list[dict[str, Any]] = []

    # 1. Device / Agent Host Attribution
    seen_devs: set[int] = set()
    for s in sevs:
        if s.device_id in seen_devs:
            continue
        seen_devs.add(s.device_id)
        dev = db.get(SecurityDevice, s.device_id)
        if dev is None:
            continue
        chain_all_ok = all(ev.chain_verified for ev in sevs if ev.device_id == dev.id)
        if compromised_ev or not chain_all_ok:
            conf = "low"
        elif len([ev for ev in sevs if ev.device_id == dev.id]) >= 1:
            conf = "moderate"
        else:
            conf = "insufficient_evidence"

        assessments.append(
            {
                "subject_type": "device",
                "subject_identity": f"{dev.device_code} ({dev.hostname})",
                "confidence_level": conf,
                "supporting_evidence": dev_ev_refs[:6],
                "contradicting_evidence": (
                    [f"{len(compromised_ev)} evidence item(s) flagged integrity compromised"] if compromised_ev else []
                ),
                "missing_evidence": [
                    "Full OS kernel audit / endpoint EDR memory capture not present in central store",
                    "Physical room CCTV / terminal console custody confirmation required",
                ],
                "explanation": (
                    f"Device {dev.device_code} produced signed Sentinel telemetry anchored by fingerprint {dev.key_fingerprint[:12]}. "
                    "Association indicates telemetry originated on this host — NOT who physically operated the console."
                ),
            }
        )

    # 2. Local Actor String / Account Attribution (conservative — never treats string match as guilt!)
    actor_ids = sorted({s.actor_identity for s in sevs if s.actor_identity and s.actor_identity != "unknown"})
    for act in actor_ids:
        matched_user = db.scalar(select(User).where(User.username == act))
        buffered = any(
            s.synchronization_status == "buffered_reconciled"
            for s in sevs
            if s.actor_identity == act
        )
        contradicting: list[str] = []
        if buffered:
            contradicting.append("Offline buffered sync delay weakens strict real-time user-presence inference.")
        if compromised_ev:
            contradicting.append("Upstream evidence integrity degradation present.")

        assessments.append(
            {
                "subject_type": "account_or_actor",
                "subject_identity": f"{matched_user.username} ({matched_user.role_code})" if matched_user else f"Local OS actor: {act}",
                "confidence_level": "low" if (matched_user and not compromised_ev) else "insufficient_evidence",
                "supporting_evidence": [e.evidence_code for e in evidence_rows if e.category == "sentinel_event"][:5],
                "contradicting_evidence": contradicting,
                "missing_evidence": [
                    "Independent MFA / workstation unlock proof at exact UTC second of file access",
                    "Proof ruling out credential theft, shared administrator session, or malware masquerading",
                ],
                "explanation": (
                    "Appearance of an actor string or account in endpoint logs establishes association ONLY. "
                    "Requires corroborating investigation to rule out compromised credentials, shared devices, or legitimate admin maintenance. "
                    "Final attribution must be determined by human investigator review."
                ),
            }
        )

    # 3. Centre Operational Scope Assessment
    if case.centre_id:
        ctr = db.get(Centre, case.centre_id)
        if ctr:
            assessments.append(
                {
                    "subject_type": "centre",
                    "subject_identity": f"{ctr.code} ({ctr.name})",
                    "confidence_level": "high" if (len(evidence_rows) >= 2 and not compromised_ev) else "moderate",
                    "supporting_evidence": [e.evidence_code for e in evidence_rows[:6]],
                    "contradicting_evidence": [],
                    "missing_evidence": (
                        ["Centre operated in offline mode during incident window; remote verification deferred until sync."]
                        if ctr.connectivity_mode == "offline"
                        else []
                    ),
                    "explanation": (
                        f"Multi-source Sentinel, Lockdown, and Registry records bind this incident to examination centre {ctr.code}. "
                        "Reflects operational containment scope, not culpability of centre staff."
                    ),
                }
            )

    if not assessments:
        assessments.append(
            {
                "subject_type": "system",
                "subject_identity": "Unattributed Scope",
                "confidence_level": "insufficient_evidence",
                "supporting_evidence": [],
                "contradicting_evidence": [],
                "missing_evidence": ["No device events, containment records, or audit entries linked yet."],
                "explanation": "Insufficient forensic evidence collected to attribute actor, device, or origin.",
            }
        )

    return {
        "case_code": case.case_code,
        "automated_guilt_determination": False,
        "policy_notice": (
            "Attribution assessments are advisory and require human investigator verification. "
            "Log appearance alone never establishes personal guilt."
        ),
        "assessments": assessments,
    }


def create_finding(
    db: Session,
    *,
    case_id: int,
    category: str,
    title: str,
    description: str,
    supporting_evidence_ids: list[int],
    contradicting_evidence_ids: list[int],
    confidence_level: str,
    investigation_notes: str,
    actor_user: User | None,
    actor_username: str,
    actor_role: str,
) -> dict[str, Any]:
    case = assert_case_access(db, case_id=case_id, actor_user=actor_user, actor_role=actor_role)
    if case.status == "closed":
        raise HTTPException(status_code=409, detail="Cannot add findings to a closed case.")

    case_ev_ids = set(
        db.scalars(select(ForensicEvidence.id).where(ForensicEvidence.case_id == case.id)).all()
    )
    for eid in supporting_evidence_ids + contradicting_evidence_ids:
        if eid not in case_ev_ids:
            raise HTTPException(status_code=422, detail=f"Evidence #{eid} does not belong to case {case.case_code}.")

    now = _utc_now()
    row = ForensicFinding(
        finding_uid=str(uuid.uuid4()),
        finding_code=f"FND-{case.id:03d}-{uuid.uuid4().hex[:5].upper()}",
        case_id=case.id,
        category=category,
        title=title.strip(),
        description=description.strip(),
        supporting_evidence_ids_json=sorted(set(int(x) for x in supporting_evidence_ids)),
        contradicting_evidence_ids_json=sorted(set(int(x) for x in contradicting_evidence_ids)),
        confidence_level=confidence_level,
        investigation_notes=investigation_notes.strip(),
        investigator_user_id=actor_user.id if actor_user else None,
        investigator_username=actor_username,
        review_status="draft",
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    if case.status == "open":
        case.status = "under_investigation"
    case.last_activity_at = now
    record_audit_log(
        db,
        action="forensics_finding_created",
        resource_type="forensic_finding",
        resource_id=row.finding_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_role,
        centre_id=case.centre_id,
        outcome="success",
        details={"case_code": case.case_code, "confidence_level": confidence_level},
    )
    db.commit()
    db.refresh(row)
    return _finding_to_dict(row)


def review_finding(
    db: Session,
    *,
    case_id: int,
    finding_id: int,
    review_status: str,
    review_note: str,
    actor_user: User | None,
    actor_username: str,
    actor_role: str,
) -> dict[str, Any]:
    case = assert_case_access(
        db,
        case_id=case_id,
        actor_user=actor_user,
        actor_role=actor_role,
        require_admin=(review_status in ("verified", "rejected")),
    )
    row = db.get(ForensicFinding, finding_id)
    if row is None or row.case_id != case.id:
        raise HTTPException(status_code=404, detail="Forensic finding not found.")

    if review_status == "verified":
        supp = list(row.supporting_evidence_ids_json or [])
        if not supp:
            raise HTTPException(
                status_code=422,
                detail="Cannot mark finding 'verified' without at least one supporting evidence record.",
            )
        valid_ev = db.scalars(
            select(ForensicEvidence).where(
                ForensicEvidence.case_id == case.id,
                ForensicEvidence.id.in_(supp),
            )
        ).all()
        if len(valid_ev) != len(supp):
            raise HTTPException(
                status_code=422,
                detail="One or more supporting evidence records are missing from this case.",
            )

    now = _utc_now()
    row.review_status = review_status
    row.reviewed_by_username = actor_username
    row.reviewed_at = now
    row.review_note = review_note.strip()
    case.last_activity_at = now

    record_audit_log(
        db,
        action="forensics_finding_reviewed",
        resource_type="forensic_finding",
        resource_id=row.finding_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_role,
        centre_id=case.centre_id,
        outcome="success",
        details={"review_status": review_status},
    )
    db.commit()
    db.refresh(row)
    return _finding_to_dict(row)


def generate_forensic_report(
    db: Session,
    *,
    case_id: int,
    executive_summary: str,
    recommendations: list[str],
    limitations_override: list[str] | None,
    amendment_reason: str | None,
    actor_user: User | None,
    actor_username: str,
    actor_role: str,
) -> dict[str, Any]:
    case = assert_case_access(db, case_id=case_id, actor_user=actor_user, actor_role=actor_role)

    evidence_rows = list(
        db.scalars(
            select(ForensicEvidence)
            .where(ForensicEvidence.case_id == case.id)
            .order_by(ForensicEvidence.collection_timestamp.asc())
        ).all()
    )
    findings = list(
        db.scalars(
            select(ForensicFinding)
            .where(ForensicFinding.case_id == case.id)
            .order_by(ForensicFinding.created_at.asc())
        ).all()
    )
    custody_all = list(
        db.scalars(
            select(EvidenceCustodyEvent)
            .where(EvidenceCustodyEvent.case_id == case.id)
            .order_by(EvidenceCustodyEvent.timestamp.asc())
        ).all()
    )

    latest_rep = db.scalar(
        select(ForensicReport)
        .where(ForensicReport.case_id == case.id)
        .order_by(ForensicReport.version_number.desc())
        .limit(1)
    )
    if latest_rep is not None and latest_rep.review_status == "finalized" and not amendment_reason:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Report {latest_rep.report_code} v{latest_rep.version_number} is finalized and immutable. "
                "Provide an explicit amendment_reason to create a new report version."
            ),
        )

    next_ver = (latest_rep.version_number + 1) if latest_rep is not None else 1
    parent_id = latest_rep.id if latest_rep is not None else None
    if latest_rep is not None and latest_rep.review_status == "finalized":
        latest_rep.review_status = "superseded"

    timeline_data = reconstruct_case_timeline(db, case=case)
    correlation_data = build_event_correlation(db, case=case)
    attribution_data = run_attribution_analysis(db, case=case)
    ctr = db.get(Centre, case.centre_id) if case.centre_id else None
    ev_ids = [e.id for e in evidence_rows]

    now = _utc_now()
    content: dict[str, Any] = {
        "executive_summary": executive_summary.strip(),
        "incident_description": case.description,
        "investigation_scope": {
            "case_code": case.case_code,
            "trigger_source": case.trigger_source,
            "severity": case.severity,
            "incident_id": case.incident_id,
            "paper_id": case.paper_id,
            "paper_version": case.paper_version,
        },
        "systems_and_centres_involved": {
            "centre_code": ctr.code if ctr else None,
            "centre_name": ctr.name if ctr else None,
            "connectivity_mode": ctr.connectivity_mode if ctr else None,
            "source_systems": sorted({e.source_system for e in evidence_rows}),
        },
        "timeline_reconstruction": timeline_data,
        "evidence_inventory": [
            {
                "evidence_code": e.evidence_code,
                "category": e.category,
                "source_system": e.source_system,
                "source_record": f"{e.source_table}#{e.source_record_id}",
                "original_content_hash": e.original_content_hash,
                "integrity_status": e.integrity_status,
                "collected_at": _iso_utc(e.collection_timestamp),
            }
            for e in evidence_rows
        ],
        "evidence_integrity_results": {
            "total_evidence": len(evidence_rows),
            "verified_count": sum(1 for e in evidence_rows if e.integrity_status == "verified"),
            "compromised_count": sum(1 for e in evidence_rows if e.integrity_status == "compromised"),
            "unverified_count": sum(1 for e in evidence_rows if e.integrity_status == "unverified"),
            "case_integrity_warning": case.integrity_warning,
        },
        "chain_of_custody_summary": {
            "total_custody_events": len(custody_all),
            "actions_breakdown": {
                act: sum(1 for c in custody_all if c.action == act)
                for act in sorted({c.action for c in custody_all})
            },
        },
        "correlated_events": correlation_data["correlations"],
        "attribution_assessment": attribution_data,
        "findings": [_finding_to_dict(f) for f in findings],
        "limitations_and_missing_evidence": limitations_override
        or [
            "Cryptographic hashes verify integrity relative to collected state — not truth of claims inside underlying logs.",
            "Central telemetry excludes workstation volatile memory and raw OS kernel dumps unless collected externally.",
        ],
        "recommendations": recommendations
        or [
            "Maintain Phase 2 revocation on compromised versions and rotate centre host credentials before un-quarantine.",
            "Enforce offline hardware/OS auditd logging before reconnecting affected centres.",
        ],
        "investigator_and_reviewer": {
            "author_username": actor_username,
            "assigned_investigator": case.assigned_investigator_username,
            "review_status": "draft",
        },
        "generated_at": now.isoformat(),
    }

    rep_hash = compute_report_integrity_hash(content, ev_ids, next_ver)
    rep = ForensicReport(
        report_uid=str(uuid.uuid4()),
        report_code=f"RPT-{case.case_code}-V{next_ver:02d}",
        case_id=case.id,
        version_number=next_ver,
        parent_report_id=parent_id,
        report_content_json=content,
        evidence_ids_json=ev_ids,
        integrity_hash=rep_hash,
        author_user_id=actor_user.id if actor_user else None,
        author_username=actor_username,
        review_status="draft",
        amendment_reason=amendment_reason.strip() if amendment_reason else None,
        created_at=now,
        updated_at=now,
    )
    db.add(rep)
    case.status = "awaiting_review"
    case.last_activity_at = now
    record_audit_log(
        db,
        action="forensics_report_generated",
        resource_type="forensic_report",
        resource_id=rep.report_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_role,
        centre_id=case.centre_id,
        outcome="success",
        details={"version": next_ver, "integrity_hash": rep_hash},
    )
    db.commit()
    db.refresh(rep)
    return _report_to_dict(rep)


def finalize_forensic_report(
    db: Session,
    *,
    case_id: int,
    report_id: int,
    approval_note: str | None,
    actor_user: User | None,
    actor_username: str,
) -> dict[str, Any]:
    case = assert_case_access(
        db,
        case_id=case_id,
        actor_user=actor_user,
        actor_role=actor_user.role_code if actor_user else "SUPER_ADMIN",
        require_admin=True,
    )
    rep = db.get(ForensicReport, report_id)
    if rep is None or rep.case_id != case.id:
        raise HTTPException(status_code=404, detail="Forensic report not found.")
    if rep.review_status == "finalized":
        raise HTTPException(
            status_code=409,
            detail=f"Report {rep.report_code} is already finalized and immutable.",
        )

    now = _utc_now()
    rep.review_status = "finalized"
    rep.reviewed_by_user_id = actor_user.id if actor_user else None
    rep.reviewed_by_username = actor_username
    rep.approved_by_username = actor_username
    rep.finalization_timestamp = now

    # Recompute authoritative integrity hash with finalized reviewer metadata
    updated_content = dict(rep.report_content_json or {})
    updated_content["investigator_and_reviewer"] = {
        **(updated_content.get("investigator_and_reviewer") or {}),
        "review_status": "finalized",
        "approved_by_username": actor_username,
        "finalization_timestamp": now.isoformat(),
        "approval_note": approval_note or "",
    }
    rep.report_content_json = updated_content
    rep.integrity_hash = compute_report_integrity_hash(
        updated_content, list(rep.evidence_ids_json or []), rep.version_number
    )
    case.last_activity_at = now

    record_audit_log(
        db,
        action="forensics_report_finalized",
        resource_type="forensic_report",
        resource_id=rep.report_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN",
        centre_id=case.centre_id,
        outcome="success",
        details={"version": rep.version_number, "integrity_hash": rep.integrity_hash},
    )
    db.commit()
    db.refresh(rep)
    return _report_to_dict(rep)


def close_forensic_case(
    db: Session,
    *,
    case_id: int,
    closure_reason: str,
    final_findings_summary: str,
    actor_user: User | None,
    actor_username: str,
) -> dict[str, Any]:
    case = assert_case_access(
        db,
        case_id=case_id,
        actor_user=actor_user,
        actor_role=actor_user.role_code if actor_user else "SUPER_ADMIN",
        require_admin=True,
    )
    if case.status == "closed":
        raise HTTPException(status_code=409, detail="Forensic case is already closed.")

    now = _utc_now()
    case.status = "closed"
    case.closed_at = now
    case.closed_by_username = actor_username
    case.closure_reason = closure_reason.strip()
    case.final_findings_summary = final_findings_summary.strip()
    case.last_activity_at = now

    record_audit_log(
        db,
        action="forensics_case_closed",
        resource_type="forensic_case",
        resource_id=case.case_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN",
        centre_id=case.centre_id,
        outcome="success",
        details={"closure_reason": case.closure_reason},
    )
    db.commit()
    return get_case_detail(db, case_id=case.id, actor_user=actor_user, actor_role="SUPER_ADMIN")


def render_forensic_report_pdf(report: dict[str, Any]) -> bytes:
    """Minimal self-contained valid PDF 1.4 generator for finalized/draft Forensic Reports."""
    content = report.get("report_content") or {}
    lines: list[str] = [
        f"GHOST PAPER 2.0 - FORENSIC REPORT ({report.get('report_code', '')})",
        f"Version: v{report.get('version_number', 1)} | Status: {report.get('review_status', '')}",
        f"Integrity Hash (SHA-256): {report.get('integrity_hash', '')}",
        f"Author: {report.get('author_username', '')} | Approved By: {report.get('approved_by_username') or 'Pending'}",
        "------------------------------------------------------------------------",
        "EXECUTIVE SUMMARY:",
        str(content.get("executive_summary", ""))[:180],
        "",
        "INCIDENT DESCRIPTION:",
        str(content.get("incident_description", ""))[:180],
        "",
        f"EVIDENCE INVENTORY ({len(content.get('evidence_inventory', []))} items):",
    ]
    for item in content.get("evidence_inventory", [])[:12]:
        lines.append(
            f" - {item.get('evidence_code')} [{item.get('integrity_status')}] "
            f"{item.get('source_record')} SHA256={str(item.get('original_content_hash', ''))[:16]}..."
        )
    lines.append("")
    lines.append(f"FINDINGS ({len(content.get('findings', []))}):")
    for fnd in content.get("findings", [])[:8]:
        lines.append(
            f" - {fnd.get('finding_code')} [{fnd.get('confidence_level')}/{fnd.get('review_status')}]: {fnd.get('title')}"
        )
    lines.append("")
    lines.append("RECOMMENDATIONS:")
    for rec in content.get("recommendations", [])[:6]:
        lines.append(f" - {str(rec)[:120]}")

    def _pdf_escape(s: str) -> str:
        clean = "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in s)
        return clean.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    text_ops = ["BT", "/F1 9 Tf", "42 750 Td", "13 TL"]
    for ln in lines[:52]:
        text_ops.append(f"({_pdf_escape(ln[:98])}) Tj T*")
    text_ops.append("ET")
    stream_bytes = "\n".join(text_ops).encode("ascii")

    objs: list[bytes] = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        f"4 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii") + stream_bytes + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


# ---------------------------------------------------------------------------
# Read & Serialization Helpers
# ---------------------------------------------------------------------------
def _case_to_dict(db: Session, c: ForensicCase) -> dict[str, Any]:
    ctr = db.get(Centre, c.centre_id) if c.centre_id else None
    inc = db.get(SecurityIncident, c.incident_id) if c.incident_id else None
    paper = db.get(Paper, c.paper_id) if c.paper_id else None
    ev_cnt = int(db.scalar(select(func.count(ForensicEvidence.id)).where(ForensicEvidence.case_id == c.id)) or 0)
    fnd_cnt = int(db.scalar(select(func.count(ForensicFinding.id)).where(ForensicFinding.case_id == c.id)) or 0)
    rep_cnt = int(db.scalar(select(func.count(ForensicReport.id)).where(ForensicReport.case_id == c.id)) or 0)
    return {
        "id": c.id,
        "case_uid": c.case_uid,
        "case_code": c.case_code,
        "incident_id": c.incident_id,
        "incident_code": inc.incident_code if inc else None,
        "containment_request_id": c.containment_request_id,
        "exam_id": c.exam_id,
        "centre_id": c.centre_id,
        "centre_code": ctr.code if ctr else None,
        "centre_name": ctr.name if ctr else None,
        "paper_id": c.paper_id,
        "paper_code": paper.paper_code if paper else None,
        "paper_version": c.paper_version,
        "title": c.title,
        "description": c.description,
        "severity": c.severity,
        "trigger_source": c.trigger_source,
        "status": c.status,
        "allow_multiple_for_incident": c.allow_multiple_for_incident,
        "assigned_investigator_user_id": c.assigned_investigator_user_id,
        "assigned_investigator_username": c.assigned_investigator_username,
        "created_by_username": c.created_by_username,
        "opened_at": _iso_utc(c.opened_at),
        "assigned_at": _iso_utc(c.assigned_at),
        "last_activity_at": _iso_utc(c.last_activity_at),
        "closed_at": _iso_utc(c.closed_at),
        "closed_by_username": c.closed_by_username,
        "closure_reason": c.closure_reason,
        "final_findings_summary": c.final_findings_summary,
        "integrity_warning": c.integrity_warning,
        "integrity_warning_reason": c.integrity_warning_reason,
        "evidence_count": ev_cnt,
        "findings_count": fnd_cnt,
        "reports_count": rep_cnt,
        "created_at": _iso_utc(c.created_at),
    }


def _evidence_to_dict(db: Session, ev: ForensicEvidence, *, include_details: bool = False) -> dict[str, Any]:
    custody = list(
        db.scalars(
            select(EvidenceCustodyEvent)
            .where(EvidenceCustodyEvent.evidence_id == ev.id)
            .order_by(EvidenceCustodyEvent.sequence_number.asc())
        ).all()
    )
    annotations = list(
        db.scalars(
            select(ForensicAnnotation)
            .where(ForensicAnnotation.evidence_id == ev.id)
            .order_by(ForensicAnnotation.version_number.asc())
        ).all()
    )
    data: dict[str, Any] = {
        "id": ev.id,
        "evidence_uid": ev.evidence_uid,
        "evidence_code": ev.evidence_code,
        "case_id": ev.case_id,
        "category": ev.category,
        "source_system": ev.source_system,
        "source_table": ev.source_table,
        "source_record_id": ev.source_record_id,
        "original_content_hash": ev.original_content_hash,
        "evidence_integrity_hash": ev.evidence_integrity_hash,
        "collection_timestamp": _iso_utc(ev.collection_timestamp),
        "source_timestamp": _iso_utc(ev.source_timestamp),
        "collector_username": ev.collector_username,
        "preservation_status": ev.preservation_status,
        "integrity_status": ev.integrity_status,
        "sentinel_chain_verified": ev.sentinel_chain_verified,
        "last_verified_at": _iso_utc(ev.last_verified_at),
        "verification_note": ev.verification_note,
        "custody_count": len(custody),
        "annotations_count": len(annotations),
    }
    if include_details:
        data["original_snapshot"] = ev.original_snapshot_json
        data["metadata"] = ev.metadata_json
        data["custody_events"] = [
            {
                "id": ce.id,
                "sequence_number": ce.sequence_number,
                "actor_username": ce.actor_username,
                "actor_role": ce.actor_role,
                "action": ce.action,
                "timestamp": _iso_utc(ce.timestamp),
                "previous_custody_hash": ce.previous_custody_hash,
                "current_custody_hash": ce.current_custody_hash,
                "reason": ce.reason,
                "signature_algorithm": ce.signature_algorithm,
                "signing_key_id": ce.signing_key_id,
            }
            for ce in custody
        ]
        data["annotations"] = [
            {
                "id": a.id,
                "annotation_uid": a.annotation_uid,
                "version_number": a.version_number,
                "parent_annotation_id": a.parent_annotation_id,
                "content": a.content,
                "author_username": a.author_username,
                "author_role": a.author_role,
                "created_at": _iso_utc(a.created_at),
            }
            for a in annotations
        ]
    return data


def _finding_to_dict(f: ForensicFinding) -> dict[str, Any]:
    return {
        "id": f.id,
        "finding_uid": f.finding_uid,
        "finding_code": f.finding_code,
        "case_id": f.case_id,
        "category": f.category,
        "title": f.title,
        "description": f.description,
        "supporting_evidence_ids": f.supporting_evidence_ids_json,
        "contradicting_evidence_ids": f.contradicting_evidence_ids_json,
        "confidence_level": f.confidence_level,
        "investigation_notes": f.investigation_notes,
        "investigator_username": f.investigator_username,
        "review_status": f.review_status,
        "reviewed_by_username": f.reviewed_by_username,
        "reviewed_at": _iso_utc(f.reviewed_at),
        "review_note": f.review_note,
        "created_at": _iso_utc(f.created_at),
        "updated_at": _iso_utc(f.updated_at),
    }


def _report_to_dict(r: ForensicReport) -> dict[str, Any]:
    return {
        "id": r.id,
        "report_uid": r.report_uid,
        "report_code": r.report_code,
        "case_id": r.case_id,
        "version_number": r.version_number,
        "parent_report_id": r.parent_report_id,
        "report_content": r.report_content_json,
        "evidence_ids": r.evidence_ids_json,
        "integrity_hash": r.integrity_hash,
        "author_username": r.author_username,
        "review_status": r.review_status,
        "reviewed_by_username": r.reviewed_by_username,
        "approved_by_username": r.approved_by_username,
        "finalization_timestamp": _iso_utc(r.finalization_timestamp),
        "amendment_reason": r.amendment_reason,
        "created_at": _iso_utc(r.created_at),
    }


def get_forensics_overview(db: Session, *, actor_user: User | None, actor_role: str) -> dict[str, Any]:
    stmt = select(ForensicCase)
    if actor_role == "INVESTIGATOR" and actor_user is not None:
        stmt = stmt.where(ForensicCase.assigned_investigator_user_id == actor_user.id)
    cases = list(db.scalars(stmt).all())
    investigators = list(
        db.scalars(
            select(User).where(
                User.is_active.is_(True),
                User.role_code.in_(("INVESTIGATOR", "SUPER_ADMIN")),
            ).order_by(User.role_code.asc(), User.username.asc())
        ).all()
    )
    return {
        "total_cases": len(cases),
        "open_cases": sum(1 for c in cases if c.status == "open"),
        "under_investigation": sum(1 for c in cases if c.status == "under_investigation"),
        "awaiting_review": sum(1 for c in cases if c.status == "awaiting_review"),
        "closed_cases": sum(1 for c in cases if c.status == "closed"),
        "integrity_warning_cases": sum(1 for c in cases if c.integrity_warning),
        "investigators": [
            {"id": u.id, "username": u.username, "full_name": u.full_name, "role_code": u.role_code}
            for u in investigators
        ],
    }


def list_forensic_cases(
    db: Session,
    *,
    actor_user: User | None,
    actor_role: str,
    status_filter: str | None = None,
    severity_filter: str | None = None,
    search: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(ForensicCase)
    if actor_role == "INVESTIGATOR" and actor_user is not None:
        stmt = stmt.where(ForensicCase.assigned_investigator_user_id == actor_user.id)
    if status_filter and status_filter != "all":
        stmt = stmt.where(ForensicCase.status == status_filter)
    if severity_filter and severity_filter != "all":
        stmt = stmt.where(ForensicCase.severity == severity_filter)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(ForensicCase.case_code.ilike(pat) | ForensicCase.title.ilike(pat))
    rows = list(db.scalars(stmt.order_by(ForensicCase.last_activity_at.desc(), ForensicCase.id.desc())).all())
    return [_case_to_dict(db, c) for c in rows]


def get_case_detail(
    db: Session,
    *,
    case_id: int,
    actor_user: User | None,
    actor_role: str,
) -> dict[str, Any]:
    case = assert_case_access(db, case_id=case_id, actor_user=actor_user, actor_role=actor_role)
    ev_rows = list(
        db.scalars(
            select(ForensicEvidence)
            .where(ForensicEvidence.case_id == case.id)
            .order_by(ForensicEvidence.collection_timestamp.asc())
        ).all()
    )
    custody_all = list(
        db.scalars(
            select(EvidenceCustodyEvent)
            .where(EvidenceCustodyEvent.case_id == case.id)
            .order_by(EvidenceCustodyEvent.timestamp.desc(), EvidenceCustodyEvent.sequence_number.desc())
        ).all()
    )
    findings = list(
        db.scalars(
            select(ForensicFinding)
            .where(ForensicFinding.case_id == case.id)
            .order_by(ForensicFinding.created_at.desc())
        ).all()
    )
    reports = list(
        db.scalars(
            select(ForensicReport)
            .where(ForensicReport.case_id == case.id)
            .order_by(ForensicReport.version_number.desc())
        ).all()
    )
    return {
        "case": _case_to_dict(db, case),
        "evidence": [_evidence_to_dict(db, ev, include_details=True) for ev in ev_rows],
        "custody_chain": [
            {
                "id": ce.id,
                "evidence_id": ce.evidence_id,
                "sequence_number": ce.sequence_number,
                "actor_username": ce.actor_username,
                "actor_role": ce.actor_role,
                "action": ce.action,
                "timestamp": _iso_utc(ce.timestamp),
                "previous_custody_hash": ce.previous_custody_hash,
                "current_custody_hash": ce.current_custody_hash,
                "reason": ce.reason,
                "signature_algorithm": ce.signature_algorithm,
            }
            for ce in custody_all
        ],
        "timeline": reconstruct_case_timeline(db, case=case),
        "correlation": build_event_correlation(db, case=case),
        "attribution": run_attribution_analysis(db, case=case),
        "findings": [_finding_to_dict(f) for f in findings],
        "reports": [_report_to_dict(r) for r in reports],
    }
