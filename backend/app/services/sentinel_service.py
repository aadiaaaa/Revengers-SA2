"""Central GHOST SENTINEL Phase 1 security monitoring, escalation, sync, and RBAC query service."""

from __future__ import annotations

from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import hmac
from threading import Lock
from typing import Any
import uuid

from fastapi import HTTPException, status
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    Centre,
    CentreDevice,
    EncryptedPackage,
    Exam,
    Paper,
    SecurityAgentNonce,
    SecurityDevice,
    SecurityEvent,
    SecurityEventSync,
    SecurityIncident,
    SecurityIncidentAction,
    User,
)
from app.services.rbac_service import record_audit_log
from app.services.sentinel_chain import (
    CANONICAL_EVENT_TYPES,
    GENESIS_EVENT_HASH,
    SentinelValidationError,
    assert_no_sensitive_material,
    compute_event_evidence_hash,
    public_key_fingerprint,
    verify_agent_request_signature,
)

# Thread-safe in-memory sliding-window rate limiter per device_uid
_RATE_LOCK = Lock()
_DEVICE_REQ_WINDOWS: dict[str, deque[float]] = defaultdict(deque)

# Process signatures commonly associated with normal OS/AV/backup operations
_BENIGN_PROCESS_MARKERS = (
    "msmpeng.exe",
    "windowsdefender",
    "clamd",
    "freshclam",
    "searchindexer.exe",
    "wbengine.exe",
    "restic",
    "borg",
    "systemd-journald",
    "svchost.exe",
    "ghostpaper-authorized-vault",
)

# High-confidence compromise event types / triggers that bypass the 3-attempt threshold
_CONFIRMED_COMPROMISE_EVENT_TYPES = frozenset(
    {
        "unauthorized_key_access",
        "unauthorized_decryption_request",
        "monitoring_service_interruption_or_tampering",
    }
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_ts(ts: datetime | str) -> datetime:
    if isinstance(ts, str):
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    else:
        dt = ts
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _check_device_rate_limit(device_uid: str) -> None:
    now_s = _utc_now().timestamp()
    cutoff = now_s - 60.0
    max_rpm = max(10, int(settings.sentinel_agent_rate_limit_per_min))
    with _RATE_LOCK:
        dq = _DEVICE_REQ_WINDOWS[device_uid]
        while dq and dq[0] < cutoff:
            dq.popleft()
        if len(dq) >= max_rpm:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Sentinel agent rate limit exceeded. Retry after backoff.",
            )
        dq.append(now_s)


def reset_sentinel_rate_limiter_for_tests() -> None:
    with _RATE_LOCK:
        _DEVICE_REQ_WINDOWS.clear()


def _effective_device_health(dev: SecurityDevice, *, now: datetime | None = None) -> str:
    ref_now = now or _utc_now()
    if dev.health_status in ("tampered", "flagged"):
        return dev.health_status
    if dev.last_heartbeat_at is None:
        return "offline"
    age_s = (ref_now - _parse_ts(dev.last_heartbeat_at)).total_seconds()
    if age_s > settings.sentinel_offline_heartbeat_timeout_seconds:
        return "offline"
    return dev.health_status


def _device_to_dict(dev: SecurityDevice, centre: Centre | None, *, now: datetime | None = None) -> dict[str, Any]:
    return {
        "id": dev.id,
        "device_uid": dev.device_uid,
        "centre_id": dev.centre_id,
        "centre_code": centre.code if centre else None,
        "centre_name": centre.name if centre else None,
        "connectivity_mode": centre.connectivity_mode if centre else None,
        "device_code": dev.device_code,
        "hostname": dev.hostname,
        "os_platform": dev.os_platform,
        "agent_version": dev.agent_version,
        "service_identity": dev.service_identity,
        "key_fingerprint": dev.key_fingerprint,
        "registration_status": dev.registration_status,
        "health_status": _effective_device_health(dev, now=now),
        "persisted_health_status": dev.health_status,
        "flagged_for_investigation": dev.flagged_for_investigation,
        "flag_reason": dev.flag_reason,
        "quarantined": dev.quarantined,
        "quarantine_reason": dev.quarantine_reason,
        "last_heartbeat_at": dev.last_heartbeat_at.isoformat() if dev.last_heartbeat_at else None,
        "last_sync_at": dev.last_sync_at.isoformat() if dev.last_sync_at else None,
        "last_event_hash": dev.last_event_hash,
        "last_sequence_number": dev.last_sequence_number,
        "buffered_backlog_count": dev.buffered_backlog_count,
        "audit_capability": dev.audit_capability_json,
        "created_at": dev.created_at.isoformat(),
    }


def _event_to_dict(
    ev: SecurityEvent,
    *,
    centre: Centre | None,
    device: SecurityDevice | None,
    paper: Paper | None,
) -> dict[str, Any]:
    return {
        "id": ev.id,
        "event_id": ev.event_id,
        "centre_id": ev.centre_id,
        "centre_code": centre.code if centre else None,
        "centre_name": centre.name if centre else None,
        "device_id": ev.device_id,
        "device_uid": device.device_uid if device else None,
        "device_code": device.device_code if device else None,
        "incident_id": ev.incident_id,
        "paper_id": ev.paper_id,
        "paper_code": paper.paper_code if paper else None,
        "paper_version": ev.paper_version,
        "exam_id": ev.exam_id,
        "sequence_number": ev.sequence_number,
        "event_type": ev.event_type,
        "timestamp": ev.timestamp.isoformat(),
        "received_at": ev.received_at.isoformat(),
        "severity": ev.severity,
        "classification": ev.classification,
        "escalation_stage": ev.escalation_stage,
        "actor_identity": ev.actor_identity,
        "process_identity": ev.process_identity,
        "file_path_redacted": ev.file_path_redacted,
        "description": ev.description,
        "metadata": ev.metadata_json,
        "evidence_hash": ev.evidence_hash,
        "previous_event_hash": ev.previous_event_hash,
        "chain_verified": ev.chain_verified,
        "synchronization_status": ev.synchronization_status,
        "sync_batch_id": ev.sync_batch_id,
    }


def _incident_to_dict(
    inc: SecurityIncident,
    *,
    centre: Centre | None,
    device: SecurityDevice | None,
    paper: Paper | None,
) -> dict[str, Any]:
    return {
        "id": inc.id,
        "incident_uid": inc.incident_uid,
        "incident_code": inc.incident_code,
        "centre_id": inc.centre_id,
        "centre_code": centre.code if centre else None,
        "centre_name": centre.name if centre else None,
        "device_id": inc.device_id,
        "device_uid": device.device_uid if device else None,
        "device_code": device.device_code if device else None,
        "paper_id": inc.paper_id,
        "paper_code": paper.paper_code if paper else None,
        "paper_version": inc.paper_version,
        "exam_id": inc.exam_id,
        "title": inc.title,
        "summary": inc.summary,
        "category": inc.category,
        "severity": inc.severity,
        "escalation_level": inc.escalation_level,
        "escalation_label": inc.escalation_label,
        "status": inc.status,
        "event_count": inc.event_count,
        "flagged_centre": inc.flagged_centre,
        "confirmed_compromise": inc.confirmed_compromise,
        "investigation_notes": inc.investigation_notes,
        "first_seen_at": inc.first_seen_at.isoformat(),
        "last_seen_at": inc.last_seen_at.isoformat(),
        "escalated_at": inc.escalated_at.isoformat() if inc.escalated_at else None,
        "resolved_at": inc.resolved_at.isoformat() if inc.resolved_at else None,
        "created_at": inc.created_at.isoformat(),
    }


def authenticate_sentinel_agent_request(
    db: Session,
    *,
    device_uid: str | None,
    timestamp_iso: str | None,
    nonce: str | None,
    signature_b64: str | None,
    method: str,
    path: str,
    body_bytes: bytes,
) -> SecurityDevice:
    """
    Authenticate an incoming centre-side monitoring agent request using its registered
    Ed25519 public key, fresh timestamp window, and one-time replay nonce.
    """
    if not device_uid or not timestamp_iso or not nonce or not signature_b64:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Sentinel device authentication headers.",
        )

    dev = db.scalar(select(SecurityDevice).where(SecurityDevice.device_uid == device_uid.strip()))
    if dev is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unregistered Sentinel monitoring device.",
        )
    if dev.registration_status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Sentinel device {dev.device_code} is {dev.registration_status}.",
        )

    _check_device_rate_limit(dev.device_uid)

    try:
        req_ts = _parse_ts(timestamp_iso.strip())
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid X-Sentinel-Timestamp format.",
        ) from exc

    now = _utc_now()
    skew = abs((now - req_ts).total_seconds())
    if skew > settings.sentinel_timestamp_skew_seconds:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sentinel request timestamp is outside the permitted clock-skew window.",
        )

    if len(nonce.strip()) < 8 or len(nonce.strip()) > 64:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid X-Sentinel-Nonce length.",
        )

    sig_ok = verify_agent_request_signature(
        public_key_pem=dev.public_key_pem,
        signature_b64=signature_b64.strip(),
        method=method,
        path=path,
        device_uid=dev.device_uid,
        timestamp_iso=timestamp_iso.strip(),
        nonce=nonce.strip(),
        body_bytes=body_bytes,
    )
    if not sig_ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sentinel agent Ed25519 signature verification failed.",
        )

    # Anti-replay nonce check
    existing_nonce = db.scalar(
        select(SecurityAgentNonce.id).where(
            SecurityAgentNonce.device_id == dev.id,
            SecurityAgentNonce.nonce == nonce.strip(),
        )
    )
    if existing_nonce is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Replayed Sentinel agent request nonce rejected.",
        )

    db.add(
        SecurityAgentNonce(
            device_id=dev.id,
            nonce=nonce.strip(),
            expires_at=now + timedelta(seconds=settings.sentinel_timestamp_skew_seconds * 2),
        )
    )
    db.flush()
    return dev


def enroll_security_device(
    db: Session,
    *,
    centre_id: int,
    device_code: str,
    hostname: str,
    public_key_pem: str,
    os_platform: str,
    agent_version: str,
    service_identity: str,
    audit_capability: dict[str, Any] | None,
    actor_user: User | None,
    actor_username: str,
) -> dict[str, Any]:
    centre = db.get(Centre, centre_id)
    if centre is None:
        raise HTTPException(status_code=404, detail="Centre not found.")

    clean_code = device_code.strip().upper()
    existing = db.scalar(select(SecurityDevice).where(SecurityDevice.device_code == clean_code))
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"Security device '{clean_code}' is already registered.")

    try:
        fp = public_key_fingerprint(public_key_pem.strip())
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid Ed25519 device public key: {exc}") from exc

    linked_centre_dev = db.scalar(
        select(CentreDevice).where(
            CentreDevice.centre_id == centre.id,
            CentreDevice.device_code == clean_code,
        )
    )

    dev = SecurityDevice(
        device_uid=str(uuid.uuid4()),
        centre_id=centre.id,
        centre_device_id=linked_centre_dev.id if linked_centre_dev else None,
        device_code=clean_code,
        hostname=hostname.strip(),
        os_platform=os_platform.strip() or "unknown",
        agent_version=agent_version.strip() or "1.0.0",
        service_identity=service_identity.strip() or "sentinel-agent",
        public_key_pem=public_key_pem.strip(),
        key_fingerprint=fp,
        registration_status="active",
        health_status="healthy",
        last_heartbeat_at=_utc_now(),
        audit_capability_json=audit_capability or {},
    )
    db.add(dev)
    db.flush()

    record_audit_log(
        db,
        action="sentinel_device_enrolled",
        resource_type="security_device",
        resource_id=dev.device_uid,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN",
        centre_id=centre.id,
        outcome="success",
        details={"device_code": dev.device_code, "key_fingerprint": fp},
    )
    db.commit()
    db.refresh(dev)
    return _device_to_dict(dev, centre)


def record_agent_heartbeat(
    db: Session,
    *,
    device: SecurityDevice,
    buffered_backlog_count: int,
    agent_version: str | None,
    service_identity: str | None,
    os_platform: str | None,
    audit_capability: dict[str, Any] | None,
) -> dict[str, Any]:
    now = _utc_now()
    device.last_heartbeat_at = now
    device.buffered_backlog_count = max(0, int(buffered_backlog_count))
    if agent_version:
        device.agent_version = agent_version[:32]
    if service_identity:
        device.service_identity = service_identity[:120]
    if os_platform:
        device.os_platform = os_platform[:48]
    if audit_capability is not None:
        device.audit_capability_json = audit_capability
    if device.health_status == "offline":
        device.health_status = "flagged" if device.flagged_for_investigation else "healthy"

    db.commit()
    db.refresh(device)
    return {
        "device_uid": device.device_uid,
        "device_code": device.device_code,
        "centre_id": device.centre_id,
        "health_status": _effective_device_health(device, now=now),
        "last_heartbeat_at": device.last_heartbeat_at.isoformat() if device.last_heartbeat_at else None,
        "last_sync_at": device.last_sync_at.isoformat() if device.last_sync_at else None,
        "last_sequence_number": device.last_sequence_number,
        "last_event_hash": device.last_event_hash or GENESIS_EVENT_HASH,
        "server_time": now.isoformat(),
    }


def _resolve_paper_and_version(
    db: Session,
    *,
    centre_id: int,
    paper_id: int | None,
    paper_version: int | None,
) -> tuple[Paper | None, int | None, int | None]:
    if paper_id is not None:
        paper = db.get(Paper, paper_id)
        if paper is not None:
            resolved_ver = paper_version
            if resolved_ver is None:
                pkg = db.scalar(
                    select(EncryptedPackage)
                    .where(EncryptedPackage.paper_id == paper.id)
                    .order_by(EncryptedPackage.package_version.desc())
                    .limit(1)
                )
                resolved_ver = pkg.package_version if pkg else 1
            return paper, resolved_ver, paper.exam_id
    latest_pkg = db.scalar(
        select(EncryptedPackage)
        .where(EncryptedPackage.centre_id == centre_id)
        .order_by(EncryptedPackage.id.desc())
        .limit(1)
    )
    if latest_pkg is not None:
        paper = db.get(Paper, latest_pkg.paper_id)
        return paper, paper_version or latest_pkg.package_version, latest_pkg.exam_id
    return None, paper_version, None


def _classify_event(
    *,
    event_type: str,
    reported_severity: str,
    process_identity: str,
    metadata_json: dict[str, Any],
) -> tuple[str, str, bool]:
    """
    Classify event into (classification, effective_severity, confirmed_compromise).
    Distinguishes normal OS/antivirus/backup operations from malicious activity unless the
    operation involves key compromise, unauthorized decryption, deletion, or tampering.
    """
    proc_low = process_identity.strip().lower()
    is_benign_proc = any(marker in proc_low for marker in _BENIGN_PROCESS_MARKERS)

    if event_type == "benign_system_activity":
        return "benign_system", "info", False

    if event_type == "operational_unlock":
        return "operational", "info", False

    if (
        is_benign_proc
        and event_type in ("unauthorized_file_access", "unexpected_file_copy_export")
        and metadata_json.get("trusted_os_binary", True)
        and not metadata_json.get("high_confidence_compromise", False)
    ):
        return "benign_system", "info", False

    if event_type in _CONFIRMED_COMPROMISE_EVENT_TYPES:
        if reported_severity in ("high", "critical") or metadata_json.get("high_confidence_compromise"):
            return "confirmed_compromise", "critical", True

    if metadata_json.get("high_confidence_compromise") is True:
        return "confirmed_compromise", "critical", True

    return "suspicious", reported_severity if reported_severity in ("low", "medium", "high", "critical") else "medium", False


def _apply_escalation_policy(
    db: Session,
    *,
    device: SecurityDevice,
    centre: Centre,
    event: SecurityEvent,
    paper: Paper | None,
) -> tuple[SecurityIncident | None, str]:
    """
    Implement configurable 3-attempt escalation policy + immediate confirmed compromise:
      - benign_system -> no incident created, return stage='none'
      - confirmed_compromise -> Level 4 critical incident immediately + flag centre & device
      - dedup window hit -> attach to existing open incident without incrementing attempt count
      - Attempt 1 -> Warning 1 (level 1, stage='warning_1')
      - Attempt 2 -> Warning 2 (level 2, stage='warning_2', elevated severity)
      - Attempt >= threshold (default 3) -> Critical Escalation (level 3, stage='critical_escalation',
        flagged centre + device + Super Admin audit notification)
    """
    if event.classification in ("benign_system", "operational"):
        event.escalation_stage = "none"
        return None, "none"

    now = event.timestamp
    dedup_cutoff = now - timedelta(seconds=max(5, int(settings.sentinel_dedup_window_seconds)))
    window_cutoff = now - timedelta(minutes=max(5, int(settings.sentinel_warning_window_minutes)))

    # Locate an active (unresolved) incident for this centre + device within the monitoring window
    active_inc = db.scalar(
        select(SecurityIncident)
        .where(
            SecurityIncident.centre_id == centre.id,
            SecurityIncident.device_id == device.id,
            SecurityIncident.status.in_(("open", "investigating")),
            SecurityIncident.last_seen_at >= window_cutoff,
        )
        .order_by(SecurityIncident.id.desc())
        .limit(1)
    )

    if event.classification == "confirmed_compromise":
        if active_inc is None:
            inc = SecurityIncident(
                incident_uid=str(uuid.uuid4()),
                incident_code=f"SNT-{centre.code}-{uuid.uuid4().hex[:6].upper()}",
                centre_id=centre.id,
                device_id=device.id,
                paper_id=paper.id if paper else event.paper_id,
                paper_version=event.paper_version,
                exam_id=event.exam_id,
                title=f"CRITICAL: Confirmed security breach ({event.event_type}) on {device.device_code}",
                summary=event.description,
                category=event.event_type,
                severity="critical",
                escalation_level=4,
                escalation_label="confirmed_compromise",
                status="open",
                event_count=1,
                flagged_centre=True,
                confirmed_compromise=True,
                first_seen_at=now,
                last_seen_at=now,
                escalated_at=now,
            )
            db.add(inc)
            db.flush()
        else:
            inc = active_inc
            inc.event_count += 1
            inc.severity = "critical"
            inc.escalation_level = 4
            inc.escalation_label = "confirmed_compromise"
            inc.flagged_centre = True
            inc.confirmed_compromise = True
            inc.last_seen_at = now
            inc.escalated_at = inc.escalated_at or now
            if paper and inc.paper_id is None:
                inc.paper_id = paper.id
                inc.paper_version = event.paper_version

        device.flagged_for_investigation = True
        device.flag_reason = f"Confirmed compromise detected: {event.event_type}"
        device.health_status = (
            "tampered" if event.event_type == "monitoring_service_interruption_or_tampering" else "flagged"
        )
        event.incident_id = inc.id
        event.escalation_stage = "confirmed_compromise"

        db.add(
            SecurityIncidentAction(
                incident_id=inc.id,
                actor_username="ghost-sentinel-engine",
                action_type="escalation",
                to_status=inc.status,
                note=(
                    f"Immediate confirmed-compromise critical escalation triggered by event {event.event_id} "
                    f"({event.event_type}) on device {device.device_code}."
                ),
            )
        )
        record_audit_log(
            db,
            action="sentinel_confirmed_compromise",
            resource_type="security_incident",
            resource_id=inc.incident_code,
            actor_username="ghost-sentinel-engine",
            actor_role="SYSTEM",
            centre_id=centre.id,
            outcome="success",
            details={
                "incident_id": inc.id,
                "device_code": device.device_code,
                "event_type": event.event_type,
                "event_id": event.event_id,
            },
        )
        from app.services.lockdown_service import create_confirmed_compromise_containment

        create_confirmed_compromise_containment(
            db,
            incident=inc,
            device=device,
            trigger_event_id=event.event_id,
            trigger_evidence_hash=event.evidence_hash,
        )
        from app.services.forensics_service import maybe_create_auto_forensic_case

        maybe_create_auto_forensic_case(
            db,
            incident=inc,
            trigger_source=(
                "auto_tamper"
                if event.event_type == "monitoring_service_interruption_or_tampering"
                else "auto_compromise"
            ),
            commit=False,
        )
        return inc, "confirmed_compromise"

    # Check duplicate burst within dedup_window_seconds (excluding current event before flush or matching prior)
    dup_recent = db.scalar(
        select(SecurityEvent.id).where(
            SecurityEvent.device_id == device.id,
            SecurityEvent.event_type == event.event_type,
            SecurityEvent.actor_identity == event.actor_identity,
            SecurityEvent.file_path_redacted == event.file_path_redacted,
            SecurityEvent.timestamp >= dedup_cutoff,
            SecurityEvent.timestamp <= now,
            SecurityEvent.event_id != event.event_id,
        )
    )
    if dup_recent is not None and active_inc is not None:
        active_inc.event_count += 1
        active_inc.last_seen_at = now
        event.incident_id = active_inc.id
        event.escalation_stage = active_inc.escalation_label
        return active_inc, active_inc.escalation_label

    # Count distinct suspicious (non-deduplicated) events on this device within escalation window
    prior_events = list(
        db.scalars(
            select(SecurityEvent)
            .where(
                SecurityEvent.device_id == device.id,
                SecurityEvent.classification == "suspicious",
                SecurityEvent.timestamp >= window_cutoff,
                SecurityEvent.timestamp <= now,
                SecurityEvent.event_id != event.event_id,
            )
            .order_by(SecurityEvent.timestamp.asc())
        ).all()
    )
    # Collapse back-to-back identical events separated by < dedup_window_seconds
    distinct_attempts = 1
    last_counted: dict[tuple[str, str, str | None], datetime] = {}
    for prev in prior_events:
        k = (prev.event_type, prev.actor_identity, prev.file_path_redacted)
        prev_ts = _parse_ts(prev.timestamp)
        if k not in last_counted or (prev_ts - last_counted[k]).total_seconds() >= settings.sentinel_dedup_window_seconds:
            distinct_attempts += 1
            last_counted[k] = prev_ts

    threshold = max(2, int(settings.sentinel_escalation_attempt_threshold))

    if distinct_attempts >= threshold:
        stage = "critical_escalation"
        level = 3
        inc_severity = "critical"
    elif distinct_attempts == 2:
        stage = "warning_2"
        level = 2
        inc_severity = "high"
    else:
        stage = "warning_1"
        level = 1
        inc_severity = "medium" if event.severity in ("medium", "high", "critical") else "low"

    if active_inc is None:
        inc = SecurityIncident(
            incident_uid=str(uuid.uuid4()),
            incident_code=f"SNT-{centre.code}-{uuid.uuid4().hex[:6].upper()}",
            centre_id=centre.id,
            device_id=device.id,
            paper_id=paper.id if paper else event.paper_id,
            paper_version=event.paper_version,
            exam_id=event.exam_id,
            title=f"Security activity ({event.event_type}) on {device.device_code}",
            summary=event.description,
            category=event.event_type,
            severity=inc_severity,
            escalation_level=level,
            escalation_label=stage,
            status="open",
            event_count=1,
            flagged_centre=(level >= 3),
            confirmed_compromise=False,
            first_seen_at=now,
            last_seen_at=now,
            escalated_at=now if level >= 3 else None,
        )
        db.add(inc)
        db.flush()
    else:
        inc = active_inc
        inc.event_count += 1
        inc.last_seen_at = now
        if level > inc.escalation_level:
            inc.escalation_level = level
            inc.escalation_label = stage
        severity_rank = {"low": 1, "medium": 2, "high": 3, "critical": 4}
        if severity_rank.get(inc_severity, 1) > severity_rank.get(inc.severity, 1):
            inc.severity = inc_severity
        if level >= 3:
            inc.flagged_centre = True
            inc.escalated_at = inc.escalated_at or now
            inc.title = f"CRITICAL ESCALATION ({distinct_attempts} attempts): {event.event_type} on {device.device_code}"

    if level >= 3:
        device.flagged_for_investigation = True
        device.flag_reason = (
            f"Escalated after {distinct_attempts} suspicious attempts (threshold {threshold}): {event.event_type}"
        )
        if device.health_status != "tampered":
            device.health_status = "flagged"
        record_audit_log(
            db,
            action="sentinel_critical_incident_escalated",
            resource_type="security_incident",
            resource_id=inc.incident_code,
            actor_username="ghost-sentinel-engine",
            actor_role="SYSTEM",
            centre_id=centre.id,
            outcome="success",
            details={
                "incident_id": inc.id,
                "device_code": device.device_code,
                "attempts": distinct_attempts,
                "threshold": threshold,
            },
        )
        from app.services.forensics_service import maybe_create_auto_forensic_case

        maybe_create_auto_forensic_case(
            db,
            incident=inc,
            trigger_source="auto_critical_escalation",
            commit=False,
        )

    event.incident_id = inc.id
    event.escalation_stage = stage

    db.add(
        SecurityIncidentAction(
            incident_id=inc.id,
            actor_username="ghost-sentinel-engine",
            action_type="escalation",
            to_status=inc.status,
            note=(
                f"Attempt {distinct_attempts}: {stage} recorded for event {event.event_id} "
                f"({event.event_type}) by actor '{event.actor_identity}'."
            ),
        )
    )
    return inc, stage


def ingest_agent_events(
    db: Session,
    *,
    device: SecurityDevice,
    events_payload: list[dict[str, Any]],
    sync_batch_id: str | None = None,
    is_offline_sync: bool = False,
) -> dict[str, Any]:
    """
    Verify hash-chain integrity, validate payloads, deduplicate replayed/buffered events,
    classify & escalate, and persist batch sync telemetry cleanly (handling partial failures).
    """
    centre = db.get(Centre, device.centre_id)
    assert centre is not None

    ordered = sorted(
        events_payload,
        key=lambda e: (int(e["sequence_number"]), _parse_ts(e["timestamp"])),
    )

    accepted = 0
    duplicates = 0
    rejected = 0
    results: list[dict[str, Any]] = []
    batch_id = sync_batch_id or f"SYNC-{device.device_code}-{uuid.uuid4().hex[:8].upper()}"
    batch_chain_ok = True
    now = _utc_now()

    expected_prev_hash = device.last_event_hash or GENESIS_EVENT_HASH
    expected_seq = device.last_sequence_number

    for item in ordered:
        ev_uuid = str(item.get("event_id", "")).strip()
        try:
            if not ev_uuid:
                raise SentinelValidationError("Missing event_id UUID.")

            ev_type = str(item.get("event_type", "")).strip()
            if ev_type not in CANONICAL_EVENT_TYPES:
                raise SentinelValidationError(f"Unsupported event_type '{ev_type}'.")

            if int(item["centre_id"]) != device.centre_id:
                raise SentinelValidationError("Event centre_id does not match authenticated device centre.")

            # Duplicate protection by event_id OR (device_id, sequence_number)
            dup = db.scalar(
                select(SecurityEvent).where(
                    or_(
                        SecurityEvent.event_id == ev_uuid,
                        (
                            (SecurityEvent.device_id == device.id)
                            & (SecurityEvent.sequence_number == int(item["sequence_number"]))
                        ),
                    )
                )
            )
            if dup is not None:
                duplicates += 1
                if hmac.compare_digest(dup.evidence_hash, str(item.get("evidence_hash", ""))):
                    results.append(
                        {
                            "event_id": ev_uuid,
                            "status": "duplicate",
                            "sequence_number": int(item["sequence_number"]),
                        }
                    )
                    continue
                raise SentinelValidationError(
                    f"Conflicting duplicate for sequence {item['sequence_number']} with mismatched evidence_hash."
                )

            meta = dict(item.get("metadata") or {})
            desc_text = str(item.get("description", "")).strip()
            assert_no_sensitive_material(meta, field_path="metadata")
            assert_no_sensitive_material(desc_text, field_path="description")

            seq_no = int(item["sequence_number"])
            prev_hash = str(item.get("previous_event_hash", "")).strip().lower()
            provided_hash = str(item.get("evidence_hash", "")).strip().lower()
            ev_ts = _parse_ts(item["timestamp"])

            expected_hash = compute_event_evidence_hash(
                event_id=ev_uuid,
                centre_id=device.centre_id,
                device_uid=device.device_uid,
                paper_id=item.get("paper_id"),
                paper_version=item.get("paper_version"),
                sequence_number=seq_no,
                event_type=ev_type,
                timestamp=ev_ts,
                severity=str(item.get("severity", "medium")),
                actor_identity=str(item.get("actor_identity", "unknown")),
                process_identity=str(item.get("process_identity", "unknown")),
                file_path_redacted=item.get("file_path_redacted"),
                description=desc_text,
                metadata_json=meta,
                previous_event_hash=prev_hash,
            )
            if not hmac.compare_digest(expected_hash, provided_hash):
                batch_chain_ok = False
                raise SentinelValidationError(
                    "Tamper-evident hash verification failed: evidence_hash mismatch."
                )

            # Enforce continuous hash chain against server's last committed link
            chain_linked = seq_no == expected_seq + 1 and hmac.compare_digest(prev_hash, expected_prev_hash)
            if not chain_linked:
                batch_chain_ok = False
                raise SentinelValidationError(
                    f"Broken hash chain at seq={seq_no} (expected seq={expected_seq + 1}, "
                    f"expected prev_hash={expected_prev_hash[:12]}...)."
                )

            paper_obj, resolved_ver, resolved_exam_id = _resolve_paper_and_version(
                db,
                centre_id=device.centre_id,
                paper_id=item.get("paper_id"),
                paper_version=item.get("paper_version"),
            )

            classification, eff_severity, _ = _classify_event(
                event_type=ev_type,
                reported_severity=str(item.get("severity", "medium")),
                process_identity=str(item.get("process_identity", "unknown")),
                metadata_json=meta,
            )

            ev_row = SecurityEvent(
                event_id=ev_uuid,
                centre_id=centre.id,
                device_id=device.id,
                paper_id=paper_obj.id if paper_obj else item.get("paper_id"),
                paper_version=resolved_ver,
                exam_id=resolved_exam_id,
                sequence_number=seq_no,
                event_type=ev_type,
                timestamp=ev_ts,
                received_at=now,
                severity=eff_severity,
                classification=classification,
                escalation_stage="none",
                actor_identity=str(item.get("actor_identity", "unknown"))[:120],
                process_identity=str(item.get("process_identity", "unknown"))[:200],
                file_path_redacted=(
                    str(item["file_path_redacted"])[:260]
                    if item.get("file_path_redacted") is not None
                    else None
                ),
                description=desc_text,
                metadata_json=meta,
                evidence_hash=provided_hash,
                previous_event_hash=prev_hash,
                chain_verified=True,
                synchronization_status="buffered_reconciled" if is_offline_sync else "synced",
                sync_batch_id=batch_id,
            )
            db.add(ev_row)
            db.flush()

            inc_obj, stage = _apply_escalation_policy(
                db,
                device=device,
                centre=centre,
                event=ev_row,
                paper=paper_obj,
            )

            expected_prev_hash = provided_hash
            expected_seq = seq_no
            device.last_event_hash = provided_hash
            device.last_sequence_number = seq_no
            accepted += 1
            results.append(
                {
                    "event_id": ev_uuid,
                    "status": "accepted",
                    "sequence_number": seq_no,
                    "classification": classification,
                    "escalation_stage": stage,
                    "incident_code": inc_obj.incident_code if inc_obj else None,
                }
            )
        except SentinelValidationError as exc:
            rejected += 1
            results.append(
                {
                    "event_id": ev_uuid or "unknown",
                    "status": "rejected",
                    "reason": str(exc),
                }
            )

    device.last_sync_at = now
    device.last_heartbeat_at = now
    if is_offline_sync:
        device.buffered_backlog_count = max(0, device.buffered_backlog_count - accepted)

    sync_status = "completed" if rejected == 0 else ("partial" if accepted > 0 or duplicates > 0 else "failed")
    if is_offline_sync or ordered:
        db.add(
            SecurityEventSync(
                sync_batch_id=batch_id,
                centre_id=centre.id,
                device_id=device.id,
                submitted_count=len(ordered),
                accepted_count=accepted,
                duplicate_count=duplicates,
                rejected_count=rejected,
                chain_verified=batch_chain_ok,
                sync_status=sync_status,
                details_json={"results": results[:50]},
                synced_at=now,
            )
        )

    db.commit()
    return {
        "sync_batch_id": batch_id,
        "device_uid": device.device_uid,
        "device_code": device.device_code,
        "submitted_count": len(ordered),
        "accepted_count": accepted,
        "duplicate_count": duplicates,
        "rejected_count": rejected,
        "chain_verified": batch_chain_ok,
        "sync_status": sync_status,
        "last_sequence_number": device.last_sequence_number,
        "last_event_hash": device.last_event_hash or GENESIS_EVENT_HASH,
        "synced_at": now.isoformat(),
        "results": results,
    }


def get_sentinel_overview(db: Session) -> dict[str, Any]:
    now = _utc_now()
    devices = list(db.scalars(select(SecurityDevice)).all())
    total_devices = len(devices)
    healthy_agents = 0
    offline_agents = 0
    flagged_devices = 0
    for d in devices:
        eff = _effective_device_health(d, now=now)
        if eff == "healthy":
            healthy_agents += 1
        elif eff == "offline":
            offline_agents += 1
        if d.flagged_for_investigation or eff in ("flagged", "tampered"):
            flagged_devices += 1

    warning_events = int(
        db.scalar(
            select(func.count(SecurityEvent.id)).where(
                SecurityEvent.escalation_stage.in_(("warning_1", "warning_2"))
            )
        )
        or 0
    )
    total_events = int(db.scalar(select(func.count(SecurityEvent.id))) or 0)
    critical_incidents = int(
        db.scalar(
            select(func.count(SecurityIncident.id)).where(
                SecurityIncident.severity == "critical",
                SecurityIncident.status.in_(("open", "investigating")),
            )
        )
        or 0
    )
    active_incidents = int(
        db.scalar(
            select(func.count(SecurityIncident.id)).where(
                SecurityIncident.status.in_(("open", "investigating", "contained"))
            )
        )
        or 0
    )
    centres_flagged = int(
        db.scalar(
            select(func.count(func.distinct(SecurityIncident.centre_id))).where(
                SecurityIncident.flagged_centre.is_(True),
                SecurityIncident.status.in_(("open", "investigating")),
            )
        )
        or 0
    )

    return {
        "total_devices": total_devices,
        "healthy_agents": healthy_agents,
        "offline_agents": offline_agents,
        "flagged_devices": flagged_devices,
        "total_events": total_events,
        "warning_events": warning_events,
        "critical_incidents": critical_incidents,
        "active_incidents": active_incidents,
        "centres_flagged": centres_flagged,
        "escalation_policy": {
            "warning_window_minutes": settings.sentinel_warning_window_minutes,
            "attempt_threshold": settings.sentinel_escalation_attempt_threshold,
            "dedup_window_seconds": settings.sentinel_dedup_window_seconds,
            "offline_heartbeat_timeout_seconds": settings.sentinel_offline_heartbeat_timeout_seconds,
        },
    }


def list_security_devices(db: Session, *, centre_id: int | None = None) -> list[dict[str, Any]]:
    now = _utc_now()
    stmt = select(SecurityDevice, Centre).join(Centre, SecurityDevice.centre_id == Centre.id)
    if centre_id is not None:
        stmt = stmt.where(SecurityDevice.centre_id == centre_id)
    rows = db.execute(stmt.order_by(SecurityDevice.id.desc())).all()
    return [_device_to_dict(d, c, now=now) for d, c in rows]


def list_security_events(
    db: Session,
    *,
    centre_id: int | None = None,
    device_id: int | None = None,
    paper_id: int | None = None,
    severity: str | None = None,
    event_type: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    search: str | None = None,
    sort_by: str = "timestamp",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    stmt = (
        select(SecurityEvent, Centre, SecurityDevice, Paper)
        .join(Centre, SecurityEvent.centre_id == Centre.id)
        .join(SecurityDevice, SecurityEvent.device_id == SecurityDevice.id)
        .outerjoin(Paper, SecurityEvent.paper_id == Paper.id)
    )
    if centre_id is not None:
        stmt = stmt.where(SecurityEvent.centre_id == centre_id)
    if device_id is not None:
        stmt = stmt.where(SecurityEvent.device_id == device_id)
    if paper_id is not None:
        stmt = stmt.where(SecurityEvent.paper_id == paper_id)
    if severity and severity != "all":
        stmt = stmt.where(SecurityEvent.severity == severity)
    if event_type and event_type != "all":
        stmt = stmt.where(SecurityEvent.event_type == event_type)
    if date_from:
        stmt = stmt.where(SecurityEvent.timestamp >= _parse_ts(date_from))
    if date_to:
        stmt = stmt.where(SecurityEvent.timestamp <= _parse_ts(date_to))
    if search:
        pat = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                SecurityEvent.event_id.ilike(pat),
                SecurityEvent.actor_identity.ilike(pat),
                SecurityEvent.process_identity.ilike(pat),
                SecurityEvent.description.ilike(pat),
                Centre.code.ilike(pat),
                SecurityDevice.device_code.ilike(pat),
                Paper.paper_code.ilike(pat),
            )
        )

    sort_col_map = {
        "timestamp": SecurityEvent.timestamp,
        "severity": SecurityEvent.severity,
        "event_type": SecurityEvent.event_type,
        "centre_code": Centre.code,
        "sequence_number": SecurityEvent.sequence_number,
    }
    col = sort_col_map.get(sort_by, SecurityEvent.timestamp)
    order_fn = asc if sort_dir.lower() == "asc" else desc

    all_rows = db.execute(stmt.order_by(order_fn(col), SecurityEvent.id.desc())).all()
    total = len(all_rows)
    total_pages = max(1, (total + page_size - 1) // page_size)
    safe_page = min(max(1, page), total_pages)
    start = (safe_page - 1) * page_size
    page_rows = all_rows[start : start + page_size]

    return {
        "items": [_event_to_dict(ev, centre=c, device=d, paper=p) for ev, c, d, p in page_rows],
        "total": total,
        "page": safe_page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


def list_security_incidents(
    db: Session,
    *,
    centre_id: int | None = None,
    severity: str | None = None,
    status_filter: str | None = None,
) -> list[dict[str, Any]]:
    stmt = (
        select(SecurityIncident, Centre, SecurityDevice, Paper)
        .join(Centre, SecurityIncident.centre_id == Centre.id)
        .outerjoin(SecurityDevice, SecurityIncident.device_id == SecurityDevice.id)
        .outerjoin(Paper, SecurityIncident.paper_id == Paper.id)
    )
    if centre_id is not None:
        stmt = stmt.where(SecurityIncident.centre_id == centre_id)
    if severity and severity != "all":
        stmt = stmt.where(SecurityIncident.severity == severity)
    if status_filter and status_filter != "all":
        stmt = stmt.where(SecurityIncident.status == status_filter)
    rows = db.execute(stmt.order_by(SecurityIncident.last_seen_at.desc(), SecurityIncident.id.desc())).all()
    return [_incident_to_dict(inc, centre=c, device=d, paper=p) for inc, c, d, p in rows]


def get_security_incident_detail(db: Session, incident_id: int) -> dict[str, Any]:
    row = db.execute(
        select(SecurityIncident, Centre, SecurityDevice, Paper)
        .join(Centre, SecurityIncident.centre_id == Centre.id)
        .outerjoin(SecurityDevice, SecurityIncident.device_id == SecurityDevice.id)
        .outerjoin(Paper, SecurityIncident.paper_id == Paper.id)
        .where(SecurityIncident.id == incident_id)
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Security incident not found.")

    inc, centre, dev, paper = row
    events = list(
        db.scalars(
            select(SecurityEvent)
            .where(SecurityEvent.incident_id == inc.id)
            .order_by(SecurityEvent.timestamp.asc(), SecurityEvent.sequence_number.asc())
        ).all()
    )
    actions = list(
        db.scalars(
            select(SecurityIncidentAction)
            .where(SecurityIncidentAction.incident_id == inc.id)
            .order_by(SecurityIncidentAction.created_at.asc(), SecurityIncidentAction.id.asc())
        ).all()
    )
    now = _utc_now()
    return {
        "incident": _incident_to_dict(inc, centre=centre, device=dev, paper=paper),
        "device": _device_to_dict(dev, centre, now=now) if dev else None,
        "events": [_event_to_dict(ev, centre=centre, device=dev, paper=paper) for ev in events],
        "actions": [
            {
                "id": a.id,
                "actor_username": a.actor_username,
                "action_type": a.action_type,
                "from_status": a.from_status,
                "to_status": a.to_status,
                "note": a.note,
                "created_at": a.created_at.isoformat(),
            }
            for a in actions
        ],
    }


def update_security_incident_status(
    db: Session,
    *,
    incident_id: int,
    new_status: str,
    investigation_notes: str | None,
    actor_user: User | None,
    actor_username: str,
) -> dict[str, Any]:
    if new_status not in ("open", "investigating", "contained", "resolved", "false_positive"):
        raise HTTPException(status_code=422, detail="Invalid incident status.")

    inc = db.get(SecurityIncident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Security incident not found.")

    prev_status = inc.status
    inc.status = new_status
    if investigation_notes is not None:
        inc.investigation_notes = investigation_notes.strip() or inc.investigation_notes
    if new_status in ("resolved", "false_positive"):
        inc.resolved_at = _utc_now()
        if inc.device_id is not None:
            dev = db.get(SecurityDevice, inc.device_id)
            if dev is not None:
                remaining_flagged = db.scalar(
                    select(func.count(SecurityIncident.id)).where(
                        SecurityIncident.device_id == dev.id,
                        SecurityIncident.flagged_centre.is_(True),
                        SecurityIncident.status.in_(("open", "investigating")),
                        SecurityIncident.id != inc.id,
                    )
                ) or 0
                if remaining_flagged == 0:
                    dev.flagged_for_investigation = False
                    dev.flag_reason = None
                    if dev.health_status in ("flagged", "tampered"):
                        dev.health_status = "healthy"
    else:
        inc.resolved_at = None

    db.add(
        SecurityIncidentAction(
            incident_id=inc.id,
            actor_user_id=actor_user.id if actor_user else None,
            actor_username=actor_username,
            action_type="status_change",
            from_status=prev_status,
            to_status=new_status,
            note=(investigation_notes or f"Status transitioned from {prev_status} to {new_status}.").strip(),
        )
    )
    record_audit_log(
        db,
        action="sentinel_incident_updated",
        resource_type="security_incident",
        resource_id=inc.incident_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN",
        centre_id=inc.centre_id,
        outcome="success",
        details={"from_status": prev_status, "to_status": new_status},
    )
    db.commit()
    return get_security_incident_detail(db, inc.id)


def get_centre_sentinel_status(db: Session, *, centre_id: int) -> dict[str, Any]:
    centre = db.get(Centre, centre_id)
    if centre is None:
        raise HTTPException(status_code=404, detail="Centre not found.")

    now = _utc_now()
    devices = list(
        db.scalars(
            select(SecurityDevice)
            .where(SecurityDevice.centre_id == centre.id)
            .order_by(SecurityDevice.id.asc())
        ).all()
    )
    incidents = list_security_incidents(db, centre_id=centre.id)
    recent_events = list_security_events(db, centre_id=centre.id, page=1, page_size=25)["items"]
    last_sync = db.scalar(
        select(SecurityEventSync)
        .where(SecurityEventSync.centre_id == centre.id)
        .order_by(SecurityEventSync.synced_at.desc())
        .limit(1)
    )

    warnings_count = int(
        db.scalar(
            select(func.count(SecurityEvent.id)).where(
                SecurityEvent.centre_id == centre.id,
                SecurityEvent.escalation_stage.in_(("warning_1", "warning_2")),
            )
        )
        or 0
    )
    critical_count = sum(
        1 for inc in incidents if inc["severity"] == "critical" and inc["status"] in ("open", "investigating")
    )

    last_hb = max((d.last_heartbeat_at for d in devices if d.last_heartbeat_at), default=None)
    agent_status = "unregistered"
    if devices:
        statuses = [_effective_device_health(d, now=now) for d in devices]
        if "tampered" in statuses or "flagged" in statuses:
            agent_status = "flagged"
        elif "offline" in statuses and "healthy" not in statuses:
            agent_status = "offline"
        elif "degraded" in statuses:
            agent_status = "degraded"
        else:
            agent_status = "healthy"

    from app.services.lockdown_service import get_centre_lockdown_notifications

    lockdown_info = get_centre_lockdown_notifications(db, centre_id=centre.id)

    return {
        "centre_id": centre.id,
        "centre_code": centre.code,
        "centre_name": centre.name,
        "connectivity_mode": centre.connectivity_mode,
        "agent_status": agent_status,
        "registered_agents": len(devices),
        "last_heartbeat_at": last_hb.isoformat() if last_hb else None,
        "last_sync_at": last_sync.synced_at.isoformat() if last_sync else None,
        "last_sync_status": last_sync.sync_status if last_sync else None,
        "warnings_count": warnings_count,
        "critical_alerts_count": critical_count,
        "centre_quarantined": lockdown_info["centre_quarantined"],
        "centre_quarantine_reason": lockdown_info["centre_quarantine_reason"],
        "quarantined_devices_count": lockdown_info["quarantined_devices_count"],
        "lockdown_notifications": lockdown_info["notifications"],
        "devices": [_device_to_dict(d, centre, now=now) for d in devices],
        "incidents": incidents,
        "recent_events": recent_events,
    }


def list_invigilator_critical_alerts(db: Session, *, centre_id: int) -> list[dict[str, Any]]:
    """
    Invigilators receive ONLY active examination-critical security alerts & containment
    notifications scoped to their assigned centre — never raw logs, evidence hashes, or internal host details.
    """
    from app.services.lockdown_service import get_centre_lockdown_notifications

    lockdown_info = get_centre_lockdown_notifications(db, centre_id=centre_id)
    notif_by_inc = {
        n["incident_code"]: n for n in lockdown_info["notifications"] if n.get("incident_code")
    }

    rows = db.execute(
        select(SecurityIncident, Paper)
        .outerjoin(Paper, SecurityIncident.paper_id == Paper.id)
        .where(
            SecurityIncident.centre_id == centre_id,
            SecurityIncident.severity.in_(("high", "critical")),
            SecurityIncident.status.in_(("open", "investigating", "contained")),
        )
        .order_by(SecurityIncident.last_seen_at.desc())
        .limit(20)
    ).all()
    alerts: list[dict[str, Any]] = []
    seen_inc_codes: set[str] = set()
    for inc, paper in rows:
        seen_inc_codes.add(inc.incident_code)
        lk = notif_by_inc.get(inc.incident_code)
        alerts.append(
            {
                "incident_code": inc.incident_code,
                "severity": inc.severity,
                "status": inc.status,
                "affected_paper_id": lk["affected_paper_id"] if lk else inc.paper_id,
                "paper_code": (lk["paper_code"] if lk else None) or (paper.paper_code if paper else None),
                "paper_version": (lk["paper_version"] if lk else None) or inc.paper_version,
                "version_status": lk["version_status"] if lk else None,
                "containment_status": lk["containment_status"] if lk else None,
                "operational_instructions": lk["operational_instructions"] if lk else None,
                "replacement_status": lk["replacement_status"] if lk else None,
                "alert_message": (
                    f"Security alert ({inc.escalation_label.replace('_', ' ')}): "
                    f"{inc.category.replace('_', ' ')} detected at examination centre."
                ),
                "last_seen_at": inc.last_seen_at.isoformat(),
            }
        )

    # Also include any manual containment notifications not tied to a high/critical SecurityIncident row
    for n in lockdown_info["notifications"]:
        code = n.get("incident_code") or n["request_code"]
        if n.get("incident_code") and n["incident_code"] in seen_inc_codes:
            continue
        alerts.append(
            {
                "incident_code": code,
                "severity": "critical" if n["version_status"] == "revoked" else "high",
                "status": n["containment_status"],
                "affected_paper_id": n["affected_paper_id"],
                "paper_code": n["paper_code"],
                "paper_version": n["paper_version"],
                "version_status": n["version_status"],
                "containment_status": n["containment_status"],
                "operational_instructions": n["operational_instructions"],
                "replacement_status": n["replacement_status"],
                "alert_message": f"Paper containment active ({n['version_status']}): {n['paper_code'] or 'Paper'} v{n['paper_version']}.",
                "last_seen_at": n["updated_at"],
            }
        )
    return alerts
