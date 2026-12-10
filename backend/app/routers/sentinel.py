"""FastAPI router for GHOST SENTINEL — Phase 1 agent ingestion, synchronization, and Super Admin console."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_role
from app.database import get_db
from app.models import SecurityDevice
from app.services.sentinel_service import (
    authenticate_sentinel_agent_request,
    enroll_security_device,
    get_centre_sentinel_status,
    get_security_incident_detail,
    get_sentinel_overview,
    ingest_agent_events,
    list_security_devices,
    list_security_events,
    list_security_incidents,
    record_agent_heartbeat,
    update_security_incident_status,
)
from app.services.lockdown_service import (
    approve_containment_request,
    create_manual_containment_request,
    get_containment_request_detail,
    get_lockdown_overview,
    list_containment_requests,
    list_paper_versions,
    list_quarantine_records,
    reject_containment_request,
    release_quarantine_record,
    supersede_paper_version,
)
from app.services.regeneration_service import (
    RegenerationError,
    activate_replacement_version,
    create_regeneration_job,
    deliver_replacement_package,
    get_regeneration_job_detail,
    get_regeneration_overview,
    list_regeneration_jobs,
    retry_failed_regeneration_job,
    verify_and_acknowledge_replacement,
)

router = APIRouter(prefix="/api/sentinel", tags=["ghost-sentinel"])


async def _authenticate_agent(
    request: Request,
    db: Session = Depends(get_db),
    x_sentinel_device: str | None = Header(default=None),
    x_sentinel_timestamp: str | None = Header(default=None),
    x_sentinel_nonce: str | None = Header(default=None),
    x_sentinel_signature: str | None = Header(default=None),
) -> SecurityDevice:
    body_bytes = await request.body()
    return authenticate_sentinel_agent_request(
        db,
        device_uid=x_sentinel_device,
        timestamp_iso=x_sentinel_timestamp,
        nonce=x_sentinel_nonce,
        signature_b64=x_sentinel_signature,
        method=request.method,
        path=request.url.path,
        body_bytes=body_bytes,
    )


def _admin_username(ctx: AuthContext) -> str:
    return ctx.user.username if ctx.user is not None else "admin_custodian"


# ---------------------------------------------------------------------------
# Request / Response Schemas
# ---------------------------------------------------------------------------
class EnrollDeviceIn(BaseModel):
    centre_id: int
    device_code: str = Field(min_length=3, max_length=64)
    hostname: str = Field(min_length=2, max_length=120)
    public_key_pem: str = Field(min_length=32, max_length=4096)
    os_platform: str = Field(default="windows", max_length=48)
    agent_version: str = Field(default="1.0.0", max_length=32)
    service_identity: str = Field(default="ghost-sentinel-svc", max_length=120)
    audit_capability: dict[str, Any] = Field(default_factory=dict)


class AgentHeartbeatIn(BaseModel):
    buffered_backlog_count: int = Field(default=0, ge=0)
    agent_version: str | None = Field(default=None, max_length=32)
    service_identity: str | None = Field(default=None, max_length=120)
    os_platform: str | None = Field(default=None, max_length=48)
    audit_capability: dict[str, Any] | None = None


class AgentSecurityEventIn(BaseModel):
    event_id: str = Field(min_length=8, max_length=36)
    centre_id: int
    paper_id: int | None = None
    paper_version: int | None = None
    sequence_number: int = Field(ge=1)
    event_type: str = Field(min_length=3, max_length=64)
    timestamp: datetime
    severity: Literal["info", "low", "medium", "high", "critical"] = "medium"
    actor_identity: str = Field(default="unknown", max_length=120)
    process_identity: str = Field(default="unknown", max_length=200)
    file_path_redacted: str | None = Field(default=None, max_length=260)
    description: str = Field(min_length=4, max_length=2000)
    metadata: dict[str, Any] = Field(default_factory=dict)
    evidence_hash: str = Field(min_length=64, max_length=64)
    previous_event_hash: str = Field(min_length=64, max_length=64)


class AgentEventBatchIn(BaseModel):
    sync_batch_id: str | None = Field(default=None, max_length=64)
    events: list[AgentSecurityEventIn] = Field(min_length=1, max_length=200)


class IncidentStatusUpdateIn(BaseModel):
    status: Literal["open", "investigating", "contained", "resolved", "false_positive"]
    investigation_notes: str | None = Field(default=None, max_length=2000)


# ---------------------------------------------------------------------------
# Authenticated Centre-Side Agent Endpoints (Ed25519 + Nonce Replay Guard)
# ---------------------------------------------------------------------------
@router.post("/agent/heartbeat")
def agent_heartbeat(
    payload: AgentHeartbeatIn,
    device: SecurityDevice = Depends(_authenticate_agent),
    db: Session = Depends(get_db),
):
    return record_agent_heartbeat(
        db,
        device=device,
        buffered_backlog_count=payload.buffered_backlog_count,
        agent_version=payload.agent_version,
        service_identity=payload.service_identity,
        os_platform=payload.os_platform,
        audit_capability=payload.audit_capability,
    )


@router.post("/agent/events")
def submit_agent_event(
    payload: AgentSecurityEventIn,
    device: SecurityDevice = Depends(_authenticate_agent),
    db: Session = Depends(get_db),
):
    return ingest_agent_events(
        db,
        device=device,
        events_payload=[payload.model_dump(mode="json")],
        is_offline_sync=False,
    )


@router.post("/agent/events/sync")
def sync_agent_events(
    payload: AgentEventBatchIn,
    device: SecurityDevice = Depends(_authenticate_agent),
    db: Session = Depends(get_db),
):
    return ingest_agent_events(
        db,
        device=device,
        events_payload=[ev.model_dump(mode="json") for ev in payload.events],
        sync_batch_id=payload.sync_batch_id,
        is_offline_sync=True,
    )


# ---------------------------------------------------------------------------
# Super Admin Command Console Endpoints
# ---------------------------------------------------------------------------
@router.post("/devices", status_code=status.HTTP_201_CREATED)
def register_sentinel_device(
    payload: EnrollDeviceIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return enroll_security_device(
        db,
        centre_id=payload.centre_id,
        device_code=payload.device_code,
        hostname=payload.hostname,
        public_key_pem=payload.public_key_pem,
        os_platform=payload.os_platform,
        agent_version=payload.agent_version,
        service_identity=payload.service_identity,
        audit_capability=payload.audit_capability,
        actor_user=ctx.user,
        actor_username=_admin_username(ctx),
    )


@router.get("/overview")
def sentinel_overview(
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return get_sentinel_overview(db)


@router.get("/devices")
def sentinel_devices(
    centre_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return list_security_devices(db, centre_id=centre_id)


@router.get("/events")
def sentinel_events(
    centre_id: int | None = Query(default=None),
    device_id: int | None = Query(default=None),
    paper_id: int | None = Query(default=None),
    severity: str | None = Query(default=None),
    event_type: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    search: str | None = Query(default=None),
    sort_by: str = Query(default="timestamp"),
    sort_dir: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return list_security_events(
        db,
        centre_id=centre_id,
        device_id=device_id,
        paper_id=paper_id,
        severity=severity,
        event_type=event_type,
        date_from=date_from,
        date_to=date_to,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )


@router.get("/incidents")
def sentinel_incidents(
    centre_id: int | None = Query(default=None),
    severity: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return list_security_incidents(
        db,
        centre_id=centre_id,
        severity=severity,
        status_filter=status_filter,
    )


@router.get("/incidents/{incident_id}")
def sentinel_incident_detail(
    incident_id: int,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return get_security_incident_detail(db, incident_id=incident_id)


@router.patch("/incidents/{incident_id}")
def sentinel_update_incident(
    incident_id: int,
    payload: IncidentStatusUpdateIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return update_security_incident_status(
        db,
        incident_id=incident_id,
        new_status=payload.status,
        investigation_notes=payload.investigation_notes,
        actor_user=ctx.user,
        actor_username=_admin_username(ctx),
    )


@router.get("/centres/{centre_id}/status")
def sentinel_centre_status(
    centre_id: int,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return get_centre_sentinel_status(db, centre_id=centre_id)


# ---------------------------------------------------------------------------
# Phase 2: GHOST LOCKDOWN — Paper Version Lifecycle, Containment & Quarantine
# ---------------------------------------------------------------------------
class ManualContainmentCreateIn(BaseModel):
    centre_id: int
    paper_id: int
    paper_version: int | None = None
    incident_id: int | None = None
    device_id: int | None = None
    reason: str = Field(min_length=5, max_length=1500)
    quarantine_device: bool = True
    quarantine_centre: bool = False
    flag_paper_version: bool = True


class ContainmentApproveIn(BaseModel):
    approval_note: str = Field(min_length=3, max_length=1500)
    quarantine_device: bool = True
    quarantine_centre: bool = False


class ContainmentRejectIn(BaseModel):
    rejection_reason: str = Field(min_length=3, max_length=1500)


class SupersedeVersionIn(BaseModel):
    reason: str = Field(min_length=5, max_length=1500)


class ReleaseQuarantineIn(BaseModel):
    release_reason: str = Field(min_length=5, max_length=1500)


@router.get("/lockdown/overview")
def lockdown_overview(
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return get_lockdown_overview(db)


@router.get("/lockdown/versions")
def lockdown_list_versions(
    centre_id: int | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return list_paper_versions(
        db,
        centre_id=centre_id,
        status_filter=status_filter,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.post("/lockdown/versions/{version_id}/supersede")
def lockdown_supersede_version(
    version_id: int,
    payload: SupersedeVersionIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return supersede_paper_version(
        db,
        version_id=version_id,
        reason=payload.reason,
        actor_user=ctx.user,
        actor_username=_admin_username(ctx),
    )


@router.get("/lockdown/requests")
def lockdown_list_requests(
    centre_id: int | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return list_containment_requests(db, centre_id=centre_id, status_filter=status_filter)


@router.post("/lockdown/requests", status_code=status.HTTP_201_CREATED)
def lockdown_create_request(
    payload: ManualContainmentCreateIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return create_manual_containment_request(
        db,
        centre_id=payload.centre_id,
        paper_id=payload.paper_id,
        paper_version=payload.paper_version,
        incident_id=payload.incident_id,
        device_id=payload.device_id,
        reason=payload.reason,
        quarantine_device=payload.quarantine_device,
        quarantine_centre=payload.quarantine_centre,
        flag_paper_version=payload.flag_paper_version,
        actor_user=ctx.user,
        actor_username=_admin_username(ctx),
    )


@router.get("/lockdown/requests/{request_id}")
def lockdown_request_detail(
    request_id: int,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return get_containment_request_detail(db, request_id)


@router.post("/lockdown/requests/{request_id}/approve")
def lockdown_approve_request(
    request_id: int,
    payload: ContainmentApproveIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return approve_containment_request(
        db,
        request_id=request_id,
        approval_note=payload.approval_note,
        quarantine_device=payload.quarantine_device,
        quarantine_centre=payload.quarantine_centre,
        actor_user=ctx.user,
        actor_username=_admin_username(ctx),
    )


@router.post("/lockdown/requests/{request_id}/reject")
def lockdown_reject_request(
    request_id: int,
    payload: ContainmentRejectIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return reject_containment_request(
        db,
        request_id=request_id,
        rejection_reason=payload.rejection_reason,
        actor_user=ctx.user,
        actor_username=_admin_username(ctx),
    )


@router.get("/lockdown/quarantine")
def lockdown_list_quarantines(
    centre_id: int | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return list_quarantine_records(db, centre_id=centre_id, status_filter=status_filter)


@router.post("/lockdown/quarantine/{quarantine_id}/release")
def lockdown_release_quarantine(
    quarantine_id: int,
    payload: ReleaseQuarantineIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return release_quarantine_record(
        db,
        quarantine_id=quarantine_id,
        release_reason=payload.release_reason,
        actor_user=ctx.user,
        actor_username=_admin_username(ctx),
    )


# ---------------------------------------------------------------------------
# Phase 3: GHOST REGENERATION — Replacement Papers, Distribution & Activation
# ---------------------------------------------------------------------------
class RegenerationCreateIn(BaseModel):
    paper_id: int
    original_version_number: int | None = None
    containment_request_id: int | None = None
    incident_id: int | None = None


class RegenerationDeliverIn(BaseModel):
    allow_offline_bundle_export_only: bool = False


class RegenerationActivateIn(BaseModel):
    activation_note: str | None = Field(default=None, max_length=500)


class AgentRegenerationAckIn(BaseModel):
    observed_package_hash: str = Field(min_length=64, max_length=64)
    nonce: str = Field(min_length=8, max_length=128)
    ack_signature_b64: str = Field(min_length=16, max_length=512)


@router.get("/regeneration/overview")
def regeneration_overview(
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return get_regeneration_overview(db)


@router.get("/regeneration/jobs")
def regeneration_jobs(
    centre_id: int | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return list_regeneration_jobs(db, centre_id=centre_id, status_filter=status_filter)


@router.post("/regeneration/jobs", status_code=status.HTTP_201_CREATED)
def regeneration_create_job(
    payload: RegenerationCreateIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    try:
        return create_regeneration_job(
            db,
            paper_id=payload.paper_id,
            original_version_number=payload.original_version_number,
            containment_request_id=payload.containment_request_id,
            incident_id=payload.incident_id,
            actor_user=ctx.user,
            actor_username=_admin_username(ctx),
            raise_on_generation_error=False,
        )
    except RegenerationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/regeneration/jobs/{job_id}")
def regeneration_job_detail(
    job_id: int,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return get_regeneration_job_detail(db, job_id)


@router.post("/regeneration/jobs/{job_id}/retry")
def regeneration_retry_job(
    job_id: int,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return retry_failed_regeneration_job(
        db,
        job_id=job_id,
        actor_user=ctx.user,
        actor_username=_admin_username(ctx),
    )


@router.post("/regeneration/jobs/{job_id}/deliver")
def regeneration_deliver_job(
    job_id: int,
    payload: RegenerationDeliverIn | None = None,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return deliver_replacement_package(
        db,
        job_id=job_id,
        allow_offline_bundle_export_only=(payload.allow_offline_bundle_export_only if payload else False),
        actor_user=ctx.user,
        actor_username=_admin_username(ctx),
    )


@router.post("/regeneration/jobs/{job_id}/activate")
def regeneration_activate_job(
    job_id: int,
    payload: RegenerationActivateIn | None = None,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="sentinel.manage")),
    db: Session = Depends(get_db),
):
    return activate_replacement_version(
        db,
        job_id=job_id,
        actor_user=ctx.user,
        actor_username=_admin_username(ctx),
        activation_note=payload.activation_note if payload else None,
    )


@router.post("/agent/regeneration/{job_id}/verify-ack")
def agent_regeneration_verify_ack(
    job_id: int,
    payload: AgentRegenerationAckIn,
    device: SecurityDevice = Depends(_authenticate_agent),
    db: Session = Depends(get_db),
):
    return verify_and_acknowledge_replacement(
        db,
        job_id=job_id,
        acting_centre_id=device.centre_id,
        device_uid=device.device_uid,
        observed_package_hash=payload.observed_package_hash,
        nonce=payload.nonce,
        ack_signature_b64=payload.ack_signature_b64,
        actor_user=None,
        actor_username=device.device_uid,
    )
