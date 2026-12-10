from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import math

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    AssignmentRegistry,
    AssignmentRegistryLeaf,
    Centre,
    CentreKeyEnvelope,
    CentreReleaseEvent,
    Exam,
    GenerationOutbox,
    Paper,
    ReleaseCertificate,
    ReleaseRequest,
    ReleaseToken,
    TokenReplayRecord,
    Trustee,
    TrusteeApproval,
)
from app.routers.registry import require_admin_custodian
from app.schemas import (
    AuthorizeReleaseResponse,
    CentreReleaseDashboardResponse,
    CentreReleaseDashboardRow,
    CentreUnlockReceiptOut,
    CentreUnlockRequest,
    CreateReleaseRequestIn,
    PaperLifecycleSummaryOut,
    PrestageOfflineRequest,
    PrestageOfflineResponse,
    PublicVerificationKeyOut,
    ReleaseCertificateOut,
    ReleaseEventOut,
    ReleaseRequestOut,
    ReleaseTokenOut,
    TrusteeApprovalIn,
    TrusteeApprovalOut,
    TrusteeOut,
)
from app.services.centre_unlock import (
    CentreUnlockError,
    get_offline_vault_status,
    prestage_offline_centres,
    unlock_offline_centre_locally,
    unlock_online_centre,
)
from app.services.key_manager import get_key_provider
from app.services.trustee_service import (
    ReleaseAuthorizationError,
    ReleaseConflictError,
    authorize_release_request,
    bootstrap_default_trustees,
    create_release_request,
    dev_sign_and_submit_trustee_approval,
    revoke_release_request,
    revoke_trustee,
    submit_trustee_approval,
)

router = APIRouter(prefix="/api/release", tags=["release-and-unlock"])


def _to_request_out(db: Session, req: ReleaseRequest) -> ReleaseRequestOut:
    from app.models import Exam

    exam = db.get(Exam, req.exam_id)
    apprs = db.execute(
        select(TrusteeApproval, Trustee)
        .join(Trustee, TrusteeApproval.trustee_id == Trustee.id)
        .where(TrusteeApproval.release_request_id == req.id)
        .order_by(TrusteeApproval.approved_at.asc())
    ).all()

    cert = db.scalar(
        select(ReleaseCertificate).where(ReleaseCertificate.release_request_id == req.id)
    )

    appr_outs = [
        TrusteeApprovalOut(
            id=a.id,
            release_request_id=a.release_request_id,
            trustee_id=t.id,
            trustee_code=t.code,
            trustee_name=t.name,
            trustee_role=t.role,
            key_id=a.key_id,
            approval_nonce=a.approval_nonce,
            payload_hash=a.payload_hash,
            signature_verified=a.signature_verified,
            approved_at=a.approved_at,
        )
        for a, t in apprs
    ]
    cert_out = (
        ReleaseCertificateOut(
            id=cert.id,
            release_request_id=cert.release_request_id,
            certificate_code=cert.certificate_code,
            exam_id=cert.exam_id,
            registry_id=cert.registry_id,
            registry_version=cert.registry_version,
            merkle_root=cert.merkle_root,
            approval_count=cert.approval_count,
            trustee_approval_ids=cert.trustee_approval_ids,
            certificate_hash=cert.certificate_hash,
            authority_key_id=cert.authority_key_id,
            authority_signature_b64=cert.authority_signature_b64,
            created_at=cert.created_at,
        )
        if cert
        else None
    )

    return ReleaseRequestOut(
        id=req.id,
        request_code=req.request_code,
        exam_id=req.exam_id,
        exam_code=exam.code if exam else "",
        registry_id=req.registry_id,
        registry_version=req.registry_version,
        merkle_root=req.merkle_root,
        release_scope=req.release_scope,
        target_centre_id=req.target_centre_id,
        quorum_required=req.quorum_required,
        approval_count=sum(
            1 for a, t in apprs if a.signature_verified and t.status == "active"
        ),
        window_start=req.window_start,
        window_end=req.window_end,
        expires_at=req.expires_at,
        status=req.status,
        initiated_by=req.initiated_by,
        revoked_reason=req.revoked_reason,
        created_at=req.created_at,
        approvals=appr_outs,
        certificate=cert_out,
    )


@router.get("/authority-public-key", response_model=PublicVerificationKeyOut)
def get_release_authority_public_key() -> PublicVerificationKeyOut:
    kp = get_key_provider()
    key_id, pem = kp.get_release_public_key_pem()
    return PublicVerificationKeyOut(signing_key_id=key_id, public_key_pem=pem)


@router.get("/trustees", response_model=list[TrusteeOut])
def list_trustees(db: Session = Depends(get_db)) -> list[TrusteeOut]:
    rows = list(db.scalars(select(Trustee).order_by(Trustee.code.asc())).all())
    return [TrusteeOut.model_validate(t) for t in rows]


@router.post("/trustees/bootstrap", response_model=list[TrusteeOut])
def bootstrap_trustees_endpoint(
    _actor: str = Depends(require_admin_custodian),
    db: Session = Depends(get_db),
) -> list[TrusteeOut]:
    rows = bootstrap_default_trustees(db)
    return [TrusteeOut.model_validate(t) for t in rows]


@router.post("/trustees/{trustee_id}/revoke", response_model=TrusteeOut)
def revoke_trustee_endpoint(
    trustee_id: int,
    _actor: str = Depends(require_admin_custodian),
    db: Session = Depends(get_db),
) -> TrusteeOut:
    try:
        t = revoke_trustee(db, trustee_id)
    except ReleaseAuthorizationError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return TrusteeOut.model_validate(t)


@router.get("/requests", response_model=list[ReleaseRequestOut])
def list_release_requests(
    exam_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[ReleaseRequestOut]:
    stmt = select(ReleaseRequest).order_by(ReleaseRequest.id.desc())
    if exam_id is not None:
        stmt = stmt.where(ReleaseRequest.exam_id == exam_id)
    reqs = list(db.scalars(stmt).all())
    return [_to_request_out(db, r) for r in reqs]


@router.post("/requests", response_model=ReleaseRequestOut, status_code=status.HTTP_201_CREATED)
def create_release_request_endpoint(
    payload: CreateReleaseRequestIn,
    _actor: str = Depends(require_admin_custodian),
    db: Session = Depends(get_db),
) -> ReleaseRequestOut:
    now = datetime.now(timezone.utc)
    try:
        req = create_release_request(
            db,
            exam_id=payload.exam_id,
            registry_id=payload.registry_id,
            release_scope=payload.release_scope,
            target_centre_id=payload.target_centre_id,
            window_start=now - timedelta(minutes=2),
            window_end=now + timedelta(minutes=payload.window_minutes),
            expires_at=now + timedelta(minutes=payload.window_minutes),
            initiated_by=payload.initiated_by,
        )
    except ReleaseConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ReleaseAuthorizationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _to_request_out(db, req)


@router.post("/requests/{request_id}/approvals", response_model=TrusteeApprovalOut, status_code=status.HTTP_201_CREATED)
def submit_trustee_approval_endpoint(
    request_id: int,
    payload: TrusteeApprovalIn,
    db: Session = Depends(get_db),
) -> TrusteeApprovalOut:
    try:
        appr = submit_trustee_approval(
            db,
            release_request_id=request_id,
            trustee_id=payload.trustee_id,
            canonical_payload=payload.canonical_payload,
            signature_b64=payload.signature_b64,
        )
    except ReleaseConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ReleaseAuthorizationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    t = db.get(Trustee, appr.trustee_id)
    assert t is not None
    return TrusteeApprovalOut(
        id=appr.id,
        release_request_id=appr.release_request_id,
        trustee_id=t.id,
        trustee_code=t.code,
        trustee_name=t.name,
        trustee_role=t.role,
        key_id=appr.key_id,
        approval_nonce=appr.approval_nonce,
        payload_hash=appr.payload_hash,
        signature_verified=appr.signature_verified,
        approved_at=appr.approved_at,
    )


@router.post("/requests/{request_id}/trustee-sign/{trustee_id}", response_model=TrusteeApprovalOut, status_code=status.HTTP_201_CREATED)
def dev_trustee_sign_endpoint(
    request_id: int,
    trustee_id: int,
    _actor: str = Depends(require_admin_custodian),
    db: Session = Depends(get_db),
) -> TrusteeApprovalOut:
    try:
        appr = dev_sign_and_submit_trustee_approval(
            db, release_request_id=request_id, trustee_id=trustee_id
        )
    except ReleaseConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ReleaseAuthorizationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    t = db.get(Trustee, appr.trustee_id)
    assert t is not None
    return TrusteeApprovalOut(
        id=appr.id,
        release_request_id=appr.release_request_id,
        trustee_id=t.id,
        trustee_code=t.code,
        trustee_name=t.name,
        trustee_role=t.role,
        key_id=appr.key_id,
        approval_nonce=appr.approval_nonce,
        payload_hash=appr.payload_hash,
        signature_verified=appr.signature_verified,
        approved_at=appr.approved_at,
    )


@router.post("/requests/{request_id}/authorize", response_model=AuthorizeReleaseResponse)
def authorize_release_endpoint(
    request_id: int,
    _actor: str = Depends(require_admin_custodian),
    db: Session = Depends(get_db),
) -> AuthorizeReleaseResponse:
    try:
        cert, count = authorize_release_request(db, request_id)
    except ReleaseAuthorizationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return AuthorizeReleaseResponse(
        certificate=ReleaseCertificateOut(
            id=cert.id,
            release_request_id=cert.release_request_id,
            certificate_code=cert.certificate_code,
            exam_id=cert.exam_id,
            registry_id=cert.registry_id,
            registry_version=cert.registry_version,
            merkle_root=cert.merkle_root,
            approval_count=cert.approval_count,
            trustee_approval_ids=cert.trustee_approval_ids,
            certificate_hash=cert.certificate_hash,
            authority_key_id=cert.authority_key_id,
            authority_signature_b64=cert.authority_signature_b64,
            created_at=cert.created_at,
        ),
        tokens_issued=count,
        max_token_bytes=200,
    )


@router.post("/requests/{request_id}/revoke", response_model=ReleaseRequestOut)
def revoke_release_endpoint(
    request_id: int,
    reason: str = Query(default="Emergency custodian lock"),
    _actor: str = Depends(require_admin_custodian),
    db: Session = Depends(get_db),
) -> ReleaseRequestOut:
    try:
        req = revoke_release_request(db, request_id, reason)
    except ReleaseAuthorizationError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _to_request_out(db, req)


@router.post("/offline/prestage", response_model=PrestageOfflineResponse)
def prestage_offline_endpoint(
    payload: PrestageOfflineRequest,
    _actor: str = Depends(require_admin_custodian),
    db: Session = Depends(get_db),
) -> PrestageOfflineResponse:
    try:
        res = prestage_offline_centres(
            db,
            exam_id=payload.exam_id,
            registry_id=payload.registry_id,
            centre_codes=payload.centre_codes,
        )
    except CentreUnlockError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return PrestageOfflineResponse(**res)


@router.get("/tokens", response_model=list[ReleaseTokenOut])
def list_release_tokens(
    request_id: int = Query(...),
    search: str | None = Query(default=None),
    connectivity_mode: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[ReleaseTokenOut]:
    stmt = (
        select(ReleaseToken, Centre)
        .join(Centre, ReleaseToken.centre_id == Centre.id)
        .where(ReleaseToken.release_request_id == request_id)
        .order_by(Centre.code.asc())
        .limit(limit)
    )
    if connectivity_mode:
        stmt = stmt.where(Centre.connectivity_mode == connectivity_mode)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(or_(Centre.code.ilike(term), Centre.name.ilike(term)))

    rows = db.execute(stmt).all()
    return [
        ReleaseTokenOut(
            id=tk.id,
            release_request_id=tk.release_request_id,
            centre_id=c.id,
            centre_code=c.code,
            centre_name=c.name,
            connectivity_mode=c.connectivity_mode,
            package_id=tk.package_id,
            token_byte_length=tk.token_byte_length,
            token_sha256=tk.token_sha256,
            token_b64=tk.token_b64,
            issuer_key_id=tk.issuer_key_id,
            window_start=tk.window_start,
            expires_at=tk.expires_at,
            status=tk.status,
            created_at=tk.created_at,
        )
        for tk, c in rows
    ]


@router.get("/centres", response_model=CentreReleaseDashboardResponse)
def get_centre_release_dashboard(
    request_id: int | None = Query(default=None),
    registry_id: int | None = Query(default=None),
    connectivity_mode: str | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> CentreReleaseDashboardResponse:
    target_req = (
        db.get(ReleaseRequest, request_id)
        if request_id
        else db.scalar(select(ReleaseRequest).order_by(ReleaseRequest.id.desc()).limit(1))
    )
    target_reg_id = registry_id or (target_req.registry_id if target_req else None)
    if target_reg_id is None:
        reg = db.scalar(
            select(AssignmentRegistry)
            .where(AssignmentRegistry.status == "committed")
            .order_by(AssignmentRegistry.id.desc())
            .limit(1)
        )
        target_reg_id = reg.id if reg else None

    if target_reg_id is not None:
        all_centres = list(
            db.scalars(
                select(Centre)
                .join(AssignmentRegistryLeaf, AssignmentRegistryLeaf.centre_id == Centre.id)
                .where(
                    AssignmentRegistryLeaf.registry_id == target_reg_id,
                    Centre.is_active.is_(True),
                )
                .distinct()
                .order_by(Centre.code.asc())
            ).all()
        )
    else:
        all_centres = list(
            db.scalars(
                select(Centre).where(Centre.is_active.is_(True)).order_by(Centre.code.asc())
            ).all()
        )

    envelope_centres: set[int] = set()
    if target_reg_id is not None:
        envelope_centres = set(
            db.scalars(
                select(CentreKeyEnvelope.centre_id).where(CentreKeyEnvelope.registry_id == target_reg_id)
            ).all()
        )

    tokens_by_centre: dict[int, ReleaseToken] = {}
    if target_req is not None:
        for tk in db.scalars(
            select(ReleaseToken).where(ReleaseToken.release_request_id == target_req.id)
        ).all():
            tokens_by_centre[tk.centre_id] = tk

    token_ids = [tk.id for tk in tokens_by_centre.values()]
    replayed_token_ids = (
        set(db.scalars(select(TokenReplayRecord.token_id).where(TokenReplayRecord.token_id.in_(token_ids))).all())
        if token_ids
        else set()
    )

    # Latest event per centre (scoped to active request if selected)
    latest_event_by_centre: dict[int, CentreReleaseEvent] = {}
    ev_stmt = select(CentreReleaseEvent).where(CentreReleaseEvent.centre_id.is_not(None))
    if target_req is not None:
        ev_stmt = ev_stmt.where(CentreReleaseEvent.release_request_id == target_req.id)
    events = db.scalars(ev_stmt.order_by(CentreReleaseEvent.id.desc())).all()
    for ev in events:
        if ev.centre_id is not None and ev.centre_id not in latest_event_by_centre:
            latest_event_by_centre[ev.centre_id] = ev

    online_count = sum(1 for c in all_centres if c.connectivity_mode == "online")
    offline_count = sum(1 for c in all_centres if c.connectivity_mode == "offline")

    rows: list[CentreReleaseDashboardRow] = []
    prestaged_total = 0
    unlocked_total = 0
    for c in all_centres:
        is_offline = c.connectivity_mode == "offline"
        off_status = get_offline_vault_status(c.code) if is_offline else None
        prestaged = bool(off_status["prestaged"]) if off_status else False
        if prestaged:
            prestaged_total += 1

        tk = tokens_by_centre.get(c.id)
        unlocked = (
            bool(off_status["unlocked"])
            if is_offline and off_status
            else bool(tk is not None and (tk.id in replayed_token_ids or tk.status == "consumed"))
        )
        if unlocked:
            unlocked_total += 1

        ev = latest_event_by_centre.get(c.id)

        if connectivity_mode and c.connectivity_mode != connectivity_mode:
            continue
        if search:
            q = search.strip().lower()
            if q not in c.code.lower() and q not in c.name.lower() and q not in c.city.lower():
                continue

        rows.append(
            CentreReleaseDashboardRow(
                centre_id=c.id,
                centre_code=c.code,
                centre_name=c.name,
                city=c.city,
                region=c.region,
                connectivity_mode=c.connectivity_mode,
                key_provisioned=bool(c.key_fingerprint),
                envelope_ready=c.id in envelope_centres,
                prestaged_offline=prestaged,
                token_issued=tk is not None,
                token_byte_length=tk.token_byte_length if tk else None,
                token_status=tk.status if tk else None,
                unlocked=unlocked,
                last_event=ev.event_type if ev else None,
                last_event_outcome=ev.outcome if ev else None,
            )
        )

    total = len(rows)
    total_pages = max(1, math.ceil(total / page_size))
    offset = (page - 1) * page_size

    return CentreReleaseDashboardResponse(
        summary={
            "total_centres": len(all_centres),
            "online_centres": online_count,
            "offline_centres": offline_count,
            "envelopes_ready": len(envelope_centres),
            "offline_prestaged": prestaged_total,
            "tokens_issued": len(tokens_by_centre),
            "unlocked_centres": unlocked_total,
        },
        items=rows[offset : offset + page_size],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.post("/offline/{centre_code}/unlock", response_model=CentreUnlockReceiptOut)
def unlock_offline_centre_endpoint(
    centre_code: str,
    payload: CentreUnlockRequest,
    db: Session = Depends(get_db),
) -> CentreUnlockReceiptOut:
    """
    Simulate offline centre local server unlocking using ONLY pre-staged local vault
    data and the compact <=200-byte binary release token. Never returns plaintext
    questions, answer keys, or raw encryption keys.
    """
    try:
        token_bytes = base64.b64decode(payload.token_b64, validate=True)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Malformed Base64 release token.") from exc

    revoked_ids = set(
        db.scalars(select(ReleaseRequest.id).where(ReleaseRequest.status == "revoked")).all()
    )

    try:
        res = unlock_offline_centre_locally(
            centre_code,
            token_bytes,
            revoked_request_ids=revoked_ids,
        )
    except CentreUnlockError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    receipt = res["receipt"]
    centre = db.scalar(select(Centre).where(Centre.code == centre_code))
    if centre is not None:
        from app.services.paper_pipeline import sync_paper_on_release

        updated = sync_paper_on_release(
            db,
            centre_id=centre.id,
            release_request_id=receipt.get("release_request_id"),
        )
        if updated:
            db.commit()

    return CentreUnlockReceiptOut(unlocked=True, receipt=receipt)


@router.post("/online/{centre_id}/unlock", response_model=CentreUnlockReceiptOut)
def unlock_online_centre_endpoint(
    centre_id: int,
    payload: CentreUnlockRequest,
    db: Session = Depends(get_db),
) -> CentreUnlockReceiptOut:
    """
    Online centre unlocking enforcing the same trustee authorization, Merkle proof,
    manifest verification, replay protection, and key-unwrapping pipeline.
    Never returns plaintext questions, answer keys, or raw encryption keys.
    """
    try:
        token_bytes = base64.b64decode(payload.token_b64, validate=True)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Malformed Base64 release token.") from exc

    try:
        res = unlock_online_centre(db, centre_id=centre_id, token_bytes=token_bytes)
    except CentreUnlockError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return CentreUnlockReceiptOut(unlocked=True, receipt=res["receipt"])


@router.get("/events", response_model=list[ReleaseEventOut])
def list_release_events(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[ReleaseEventOut]:
    rows = list(
        db.scalars(
            select(CentreReleaseEvent).order_by(CentreReleaseEvent.id.desc()).limit(limit)
        ).all()
    )
    return [ReleaseEventOut.model_validate(r) for r in rows]


@router.get("/papers-lifecycle", response_model=PaperLifecycleSummaryOut)
def get_papers_lifecycle_summary(
    exam_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> PaperLifecycleSummaryOut:
    exam = db.get(Exam, exam_id) if exam_id is not None else db.scalar(select(Exam).order_by(Exam.id.asc()).limit(1))
    if exam is None:
        raise HTTPException(status_code=404, detail="No examination configured.")

    job_id = exam.active_job_id
    stmt = select(Paper.lifecycle_status, func.count(Paper.id)).where(Paper.exam_id == exam.id)
    if job_id is not None:
        stmt = stmt.where(Paper.job_id == job_id)
    rows = db.execute(stmt.group_by(Paper.lifecycle_status)).all()

    counts = {
        "GENERATED": 0,
        "MERKLE_REGISTERED": 0,
        "AWAITING_AUTHORIZATION": 0,
        "AUTHORIZED": 0,
        "RELEASED": 0,
    }
    for st, cnt in rows:
        counts[str(st)] = int(cnt or 0)
    total_papers = sum(counts.values())

    reg = (
        db.scalar(
            select(AssignmentRegistry)
            .where(AssignmentRegistry.exam_id == exam.id)
            .order_by(AssignmentRegistry.registry_version.desc())
            .limit(1)
        )
    )
    rel_req = db.scalar(
        select(ReleaseRequest)
        .where(ReleaseRequest.exam_id == exam.id)
        .order_by(ReleaseRequest.id.desc())
        .limit(1)
    )
    outbox = (
        db.scalar(
            select(GenerationOutbox)
            .where(GenerationOutbox.job_id == job_id)
            .order_by(GenerationOutbox.id.desc())
            .limit(1)
        )
        if job_id is not None
        else None
    )

    merkle_count = (
        counts["MERKLE_REGISTERED"]
        + counts["AWAITING_AUTHORIZATION"]
        + counts["AUTHORIZED"]
        + counts["RELEASED"]
    )
    return PaperLifecycleSummaryOut(
        exam_id=exam.id,
        exam_code=exam.code,
        active_job_id=job_id,
        total_papers=total_papers,
        lifecycle_counts=counts,
        merkle_registered_count=merkle_count,
        awaiting_authorization_count=counts["AWAITING_AUTHORIZATION"],
        authorized_count=counts["AUTHORIZED"],
        released_count=counts["RELEASED"],
        latest_registry_id=reg.id if reg else None,
        latest_registry_version=reg.registry_version if reg else None,
        latest_merkle_root=reg.merkle_root if reg else None,
        latest_release_request_id=rel_req.id if rel_req else None,
        latest_release_status=rel_req.status if rel_req else None,
        outbox_status=outbox.status if outbox else None,
        outbox_error=outbox.last_error if outbox else None,
    )


class ProvisionCapsulesIn(BaseModel):
    centre_ids: list[int] | None = None
    only_offline_centres: bool = False


class IssueCapsulesIn(BaseModel):
    centre_ids: list[int] | None = None
    only_offline_centres: bool = False
    valid_minutes: int = Field(default=240, ge=5, le=1440)
    provider_override: str | None = Field(default=None, max_length=32)


class RetryCapsuleIn(BaseModel):
    provider_override: str | None = Field(default=None, max_length=32)


class RevokeCapsuleIn(BaseModel):
    reason: str = Field(min_length=5, max_length=400)


class AckCapsuleIn(BaseModel):
    device_uid: str | None = Field(default=None, max_length=64)


@router.post("/{exam_id}/capsules/provision")
def provision_sms_capsules_endpoint(
    exam_id: int,
    payload: ProvisionCapsulesIn,
    _actor: str = Depends(require_admin_custodian),
    db: Session = Depends(get_db),
) -> dict:
    from app.services.sms_capsule import (
        CapsuleValidationError,
        provision_centre_kc_and_advance_package,
    )

    try:
        return provision_centre_kc_and_advance_package(
            db,
            exam_id=exam_id,
            centre_ids=payload.centre_ids,
            only_offline_centres=payload.only_offline_centres,
        )
    except CapsuleValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/{exam_id}/capsules")
def issue_sms_capsules_endpoint(
    exam_id: int,
    payload: IssueCapsulesIn,
    _actor: str = Depends(require_admin_custodian),
    db: Session = Depends(get_db),
) -> dict:
    from app.services.sms_capsule import (
        CapsuleValidationError,
        get_hardware_security_status,
        issue_sms_capsules_for_exam,
    )

    try:
        capsules = issue_sms_capsules_for_exam(
            db,
            exam_id=exam_id,
            centre_ids=payload.centre_ids,
            only_offline_centres=payload.only_offline_centres,
            valid_minutes=payload.valid_minutes,
            provider_override=payload.provider_override,
            actor_username=str(_actor),
        )
    except CapsuleValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {
        "exam_id": exam_id,
        "issued_count": len(capsules),
        "hardware_security": get_hardware_security_status(),
        "capsules": capsules,
    }


@router.get("/{exam_id}/capsules")
def list_sms_capsules_endpoint(
    exam_id: int,
    centre_id: int | None = Query(default=None),
    _actor: str = Depends(require_admin_custodian),
    db: Session = Depends(get_db),
) -> dict:
    from app.services.sms_capsule import get_hardware_security_status, list_sms_capsules

    items = list_sms_capsules(db, exam_id=exam_id, centre_id=centre_id)
    return {
        "exam_id": exam_id,
        "total": len(items),
        "hardware_security": get_hardware_security_status(),
        "capsules": items,
    }


@router.post("/capsules/{capsule_id}/retry")
def retry_sms_capsule_endpoint(
    capsule_id: int,
    payload: RetryCapsuleIn,
    _actor: str = Depends(require_admin_custodian),
    db: Session = Depends(get_db),
) -> dict:
    from app.services.sms_capsule import CapsuleValidationError, retry_sms_capsule

    try:
        return retry_sms_capsule(
            db,
            capsule_id=capsule_id,
            provider_override=payload.provider_override,
            actor_username=str(_actor),
        )
    except CapsuleValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/capsules/{capsule_id}/revoke")
def revoke_sms_capsule_endpoint(
    capsule_id: int,
    payload: RevokeCapsuleIn,
    _actor: str = Depends(require_admin_custodian),
    db: Session = Depends(get_db),
) -> dict:
    from app.services.sms_capsule import CapsuleValidationError, revoke_sms_capsule

    try:
        return revoke_sms_capsule(
            db,
            capsule_id=capsule_id,
            reason=payload.reason,
            actor_username=str(_actor),
        )
    except CapsuleValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/capsules/{capsule_id}/acknowledge")
def acknowledge_sms_capsule_endpoint(
    capsule_id: int,
    payload: AckCapsuleIn,
    _actor: str = Depends(require_admin_custodian),
    db: Session = Depends(get_db),
) -> dict:
    from app.services.sms_capsule import CapsuleValidationError, acknowledge_sms_capsule

    try:
        return acknowledge_sms_capsule(
            db,
            capsule_id=capsule_id,
            device_uid=payload.device_uid,
            actor_username=str(_actor),
        )
    except CapsuleValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
