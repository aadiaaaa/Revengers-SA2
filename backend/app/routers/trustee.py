from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import math
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import require_exam_trustee
from app.config import settings
from app.database import get_db
from app.models import (
    AssignmentRegistry,
    AssignmentRegistryCommitment,
    AssignmentRegistryLeaf,
    Centre,
    CentreKeyEnvelope,
    CentreReleaseEvent,
    EncryptedPackage,
    Exam,
    PackageAuditLog,
    Paper,
    ReleaseCertificate,
    ReleaseRequest,
    ReleaseToken,
    TokenReplayRecord,
    Trustee,
    TrusteeApproval,
    TrusteeRejection,
)
from app.schemas import (
    AssignedExamSummaryOut,
    AssignmentInclusionProofOut,
    ReleaseCertificateOut,
    TrusteeApprovalOut,
    TrusteeApproveRequestIn,
    TrusteeAuditRecordOut,
    TrusteeAuthLoginIn,
    TrusteeAuthLoginOut,
    TrusteeCentreReadinessResponse,
    TrusteeCentreReadinessRowOut,
    TrusteeIntegrityCheckResponse,
    TrusteeMonitoringOut,
    TrusteeOut,
    TrusteeOverviewOut,
    TrusteePortalProfileOut,
    TrusteePortalRequestRowOut,
    TrusteeRejectRequestIn,
    TrusteeRejectionOut,
    TrusteeSecurityAlertOut,
    VerifyInclusionProofRequest,
    VerifyInclusionProofResponse,
)
from app.services.assignment_registry import RegistryValidationError, generate_centre_inclusion_proof
from app.services.centre_unlock import get_offline_vault_status
from app.services.key_manager import get_key_provider
from app.services.merkle_proof import verify_inclusion_proof
from app.services.package_builder import verify_all_packages_for_job
from app.services.registry_integrity import verify_registry_integrity
from app.services.root_signer import CommitmentArchiveError, get_commitment_archive, verify_root_commitment_signature
from app.services.trustee_service import (
    ReleaseAuthorizationError,
    ReleaseConflictError,
    _record_event,
    authenticate_trustee_token,
    dev_sign_and_submit_trustee_approval,
    rotate_trustee_signing_key,
    sign_and_submit_trustee_rejection,
    submit_trustee_approval,
    submit_trustee_rejection,
)

router = APIRouter(prefix="/api/trustee", tags=["trustee-portal"])


def _pub_fingerprint(public_key_pem: str) -> str:
    return hashlib.sha256(public_key_pem.encode("utf-8")).hexdigest()[:24]


def _approval_out(appr: TrusteeApproval, tr: Trustee) -> TrusteeApprovalOut:
    return TrusteeApprovalOut(
        id=appr.id,
        release_request_id=appr.release_request_id,
        trustee_id=tr.id,
        trustee_code=tr.code,
        trustee_name=tr.name,
        trustee_role=tr.role,
        key_id=appr.key_id,
        approval_nonce=appr.approval_nonce,
        payload_hash=appr.payload_hash,
        signature_verified=appr.signature_verified,
        approved_at=appr.approved_at,
    )


def _rejection_out(rej: TrusteeRejection, tr: Trustee) -> TrusteeRejectionOut:
    return TrusteeRejectionOut(
        id=rej.id,
        release_request_id=rej.release_request_id,
        trustee_id=tr.id,
        trustee_code=tr.code,
        trustee_name=tr.name,
        trustee_role=tr.role,
        key_id=rej.key_id,
        rejection_nonce=rej.rejection_nonce,
        payload_hash=rej.payload_hash,
        signature_verified=rej.signature_verified,
        reason=rej.reason,
        rejected_at=rej.rejected_at,
    )


def _build_profile_out(db: Session, trustee: Trustee) -> TrusteePortalProfileOut:
    exams = list(db.scalars(select(Exam).order_by(Exam.id.asc())).all())
    assigned_exams = [
        AssignedExamSummaryOut(
            id=ex.id,
            code=ex.code,
            title=ex.title,
            total_questions=ex.total_questions,
            total_marks=ex.total_marks,
            target_centres=ex.target_centres,
            status=ex.status,
        )
        for ex in exams
    ]
    apprs = list(
        db.scalars(
            select(TrusteeApproval)
            .where(TrusteeApproval.trustee_id == trustee.id)
            .order_by(TrusteeApproval.approved_at.desc())
        ).all()
    )
    rejs = list(
        db.scalars(
            select(TrusteeRejection)
            .where(TrusteeRejection.trustee_id == trustee.id)
            .order_by(TrusteeRejection.rejected_at.desc())
        ).all()
    )
    return TrusteePortalProfileOut(
        id=trustee.id,
        code=trustee.code,
        name=trustee.name,
        role=trustee.role,
        email=trustee.email,
        key_id=trustee.key_id,
        key_fingerprint=_pub_fingerprint(trustee.public_key_pem),
        public_key_pem=trustee.public_key_pem,
        status=trustee.status,
        signing_key_status=trustee.status,
        mfa_status=trustee.mfa_status,
        last_authenticated_at=trustee.last_authenticated_at,
        assigned_exams=assigned_exams,
        revoked_at=trustee.revoked_at,
        created_at=trustee.created_at,
        approval_history=[_approval_out(a, trustee) for a in apprs],
        rejection_history=[_rejection_out(r, trustee) for r in rejs],
    )


def _compute_display_status(
    req: ReleaseRequest, approval_count: int, rejection_count: int
) -> str:
    now = datetime.now(timezone.utc)
    if req.status == "authorized":
        return "authorized"
    if req.status == "revoked":
        return "revoked"
    if req.status == "rejected":
        return "rejected"
    if req.status == "expired" or now > req.expires_at:
        return "expired"
    if approval_count >= req.quorum_required:
        return "quorum_reached"
    if approval_count > 0 or rejection_count > 0:
        return "awaiting_quorum"
    return "pending"


def _build_request_row(
    db: Session,
    req: ReleaseRequest,
    current_trustee: Trustee,
) -> TrusteePortalRequestRowOut:
    exam = db.get(Exam, req.exam_id)
    reg = db.get(AssignmentRegistry, req.registry_id)
    comm = db.scalar(
        select(AssignmentRegistryCommitment).where(AssignmentRegistryCommitment.registry_id == req.registry_id)
    )
    all_trustees = list(db.scalars(select(Trustee).order_by(Trustee.code.asc())).all())
    apprs = db.execute(
        select(TrusteeApproval, Trustee)
        .join(Trustee, TrusteeApproval.trustee_id == Trustee.id)
        .where(TrusteeApproval.release_request_id == req.id)
        .order_by(TrusteeApproval.approved_at.asc())
    ).all()
    rejs = db.execute(
        select(TrusteeRejection, Trustee)
        .join(Trustee, TrusteeRejection.trustee_id == Trustee.id)
        .where(TrusteeRejection.release_request_id == req.id)
        .order_by(TrusteeRejection.rejected_at.asc())
    ).all()
    cert = db.scalar(select(ReleaseCertificate).where(ReleaseCertificate.release_request_id == req.id))

    # Scope-aware centre counts from committed registry leaves
    leaf_centres = db.execute(
        select(Centre, AssignmentRegistryLeaf.package_id)
        .join(AssignmentRegistryLeaf, AssignmentRegistryLeaf.centre_id == Centre.id)
        .where(AssignmentRegistryLeaf.registry_id == req.registry_id)
    ).all()
    scoped_centres: list[tuple[Centre, int]] = []
    for c, pkg_id in leaf_centres:
        if req.release_scope == "online_only" and c.connectivity_mode != "online":
            continue
        if req.release_scope == "offline_only" and c.connectivity_mode != "offline":
            continue
        if req.release_scope == "single_centre" and c.id != req.target_centre_id:
            continue
        scoped_centres.append((c, int(pkg_id)))

    pkg_ids = [pid for _, pid in scoped_centres]
    pkgs = (
        list(db.scalars(select(EncryptedPackage).where(EncryptedPackage.id.in_(pkg_ids))).all())
        if pkg_ids
        else []
    )
    pkg_verified = sum(
        1 for p in pkgs if p.signature_status == "verified" and p.integrity_status == "verified"
    )
    pkg_failed = sum(
        1 for p in pkgs if p.signature_status == "invalid" or p.integrity_status == "failed"
    )

    approval_count = sum(1 for a, t in apprs if a.signature_verified and t.status == "active")
    rejection_count = sum(1 for r, _ in rejs if r.signature_verified)
    display_status = _compute_display_status(req, approval_count, rejection_count)

    my_decision = "pending"
    if any(t.id == current_trustee.id for _, t in apprs):
        my_decision = "approved"
    elif any(t.id == current_trustee.id for _, t in rejs):
        my_decision = "rejected"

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

    return TrusteePortalRequestRowOut(
        id=req.id,
        request_code=req.request_code,
        exam_id=req.exam_id,
        exam_code=exam.code if exam else "",
        exam_title=exam.title if exam else "",
        exam_total_questions=exam.total_questions if exam else 90,
        exam_total_marks=exam.total_marks if exam else 90,
        registry_id=req.registry_id,
        registry_code=reg.registry_code if reg else "",
        registry_version=req.registry_version,
        merkle_root=req.merkle_root,
        commitment_status=comm.verification_status if comm else "not_available",
        release_scope=req.release_scope,
        target_centre_id=req.target_centre_id,
        total_assigned_centres=len(scoped_centres),
        online_centres=sum(1 for c, _ in scoped_centres if c.connectivity_mode == "online"),
        offline_centres=sum(1 for c, _ in scoped_centres if c.connectivity_mode == "offline"),
        quorum_required=req.quorum_required,
        approval_count=approval_count,
        rejection_count=rejection_count,
        display_status=display_status,  # type: ignore[arg-type]
        raw_status=req.status,
        window_start=req.window_start,
        window_end=req.window_end,
        expires_at=req.expires_at,
        initiated_by=req.initiated_by,
        revoked_reason=req.revoked_reason,
        created_at=req.created_at,
        my_decision=my_decision,  # type: ignore[arg-type]
        approvals=[_approval_out(a, t) for a, t in apprs],
        rejections=[_rejection_out(r, t) for r, t in rejs],
        certificate=cert_out,
        package_summary={
            "total": len(pkgs),
            "verified": pkg_verified,
            "failed": pkg_failed,
        },
        trustees=[TrusteeOut.model_validate(t) for t in all_trustees],
    )


def _run_integrity_verification(
    db: Session,
    req: ReleaseRequest,
    *,
    centre_id: int | None = None,
    record_audit: bool = True,
    actor_trustee: Trustee | None = None,
) -> TrusteeIntegrityCheckResponse:
    now = datetime.now(timezone.utc)
    reg = db.get(AssignmentRegistry, req.registry_id)
    if reg is None:
        return TrusteeIntegrityCheckResponse(
            release_request_id=req.id,
            exam_id=req.exam_id,
            registry_id=req.registry_id,
            registry_code="",
            registry_version=req.registry_version,
            merkle_root=req.merkle_root,
            overall_status="not_available",
            checked_at=now,
            checks={
                "merkle_root_signature": "not_available",
                "merkle_inclusion_proof": "not_available",
                "assignment_integrity": "not_available",
                "package_sha256_hashes": "not_available",
                "registry_version_consistency": "failed",
                "release_manifest_verification": "not_available",
            },
            failure_reasons=[f"Committed registry #{req.registry_id} not found."],
        )

    kp = get_key_provider()
    reg_report = verify_registry_integrity(db, reg.id, key_provider=kp)
    failure_reasons = list(reg_report.failure_reasons)

    version_ok = (
        reg.exam_id == req.exam_id
        and reg.registry_version == req.registry_version
        and reg.merkle_root.lower() == req.merkle_root.lower()
        and reg.status == "committed"
    )
    if not version_ok:
        failure_reasons.append(
            f"Release request registry binding mismatch (req v{req.registry_version}, registry status={reg.status})."
        )

    # Verify a concrete centre Merkle inclusion proof against the trusted root
    sample_centre_id = centre_id
    if sample_centre_id is None:
        first_leaf = db.scalar(
            select(AssignmentRegistryLeaf)
            .where(AssignmentRegistryLeaf.registry_id == reg.id)
            .order_by(AssignmentRegistryLeaf.leaf_index.asc())
            .limit(1)
        )
        sample_centre_id = first_leaf.centre_id if first_leaf else None

    proof_valid: bool | None = None
    sample_centre_code: str | None = None
    if sample_centre_id is not None:
        try:
            proof = generate_centre_inclusion_proof(db, reg.id, sample_centre_id)
            sample_centre_code = proof.get("centre_code")
            pv = verify_inclusion_proof(
                assignment_record=proof["assignment_record"],
                leaf_hash=proof["leaf_hash"],
                siblings=proof["siblings"],
                trusted_merkle_root=reg_report.trusted_merkle_root,
            )
            proof_valid = pv.is_valid
            if not pv.is_valid and pv.failure_reason:
                failure_reasons.append(f"Sample inclusion proof failed: {pv.failure_reason}")
        except RegistryValidationError as exc:
            proof_valid = False
            failure_reasons.append(str(exc))

    # Verify all Feature 2 encrypted packages for this job (SHA-256 + Ed25519 manifest)
    pkg_res = verify_all_packages_for_job(db, reg.job_id)
    pkg_verified = int(pkg_res["verified_count"])
    pkg_total = int(pkg_res["total_verified_checked"])
    pkg_failed = int(pkg_res["failed_count"])
    if pkg_failed > 0 or pkg_total == 0:
        failure_reasons.append(f"{pkg_failed} encrypted package(s) failed SHA-256 or manifest verification.")

    checks: dict[str, Any] = {
        "merkle_root_signature": (
            "verified"
            if (reg_report.commitment_signature_valid and reg_report.archive_matches_db)
            else "failed"
        ),
        "merkle_inclusion_proof": (
            "verified"
            if proof_valid is True
            else ("not_available" if proof_valid is None else "failed")
        ),
        "assignment_integrity": (
            "verified"
            if (reg_report.merkle_tree_reconstructed_valid and reg_report.live_assignments_match)
            else "failed"
        ),
        "package_sha256_hashes": "verified" if (pkg_total > 0 and pkg_failed == 0) else "failed",
        "registry_version_consistency": "verified" if version_ok else "failed",
        "release_manifest_verification": (
            "verified"
            if (pkg_total > 0 and pkg_failed == 0 and reg_report.commitment_signature_valid)
            else "failed"
        ),
    }

    overall_ok = (
        all(v == "verified" for v in checks.values())
        and reg_report.is_valid
        and len(failure_reasons) == 0
    )

    if record_audit:
        _record_event(
            db,
            event_type="trustee_integrity_verified" if overall_ok else "trustee_integrity_failed",
            outcome="success" if overall_ok else "failure",
            exam_id=req.exam_id,
            release_request_id=req.id,
            details={
                "trustee_code": actor_trustee.code if actor_trustee else "system",
                "registry_code": reg.registry_code,
                "registry_version": reg.registry_version,
                "package_verified_count": pkg_verified,
                "package_total_count": pkg_total,
                "failure_reasons": failure_reasons,
            },
        )
        db.commit()

    return TrusteeIntegrityCheckResponse(
        release_request_id=req.id,
        exam_id=req.exam_id,
        registry_id=reg.id,
        registry_code=reg.registry_code,
        registry_version=reg.registry_version,
        merkle_root=reg.merkle_root,
        overall_status="verified" if overall_ok else "failed",
        checked_at=now,
        checks=checks,
        sample_proof_centre_code=sample_centre_code,
        sample_proof_valid=proof_valid,
        package_verified_count=pkg_verified,
        package_total_count=pkg_total,
        failure_reasons=failure_reasons,
    )


def _collect_audit_records(db: Session, *, limit: int = 100) -> list[TrusteeAuditRecordOut]:
    # Reserve the majority of the feed for governance/release/security events so bulk
    # 500-package verification logs never crowd out trustee approvals, rejections, or alerts.
    rel_limit = limit
    pkg_limit = min(20, max(5, limit // 5))
    rel_events = list(
        db.scalars(select(CentreReleaseEvent).order_by(CentreReleaseEvent.id.desc()).limit(rel_limit)).all()
    )
    pkg_logs = list(
        db.scalars(select(PackageAuditLog).order_by(PackageAuditLog.id.desc()).limit(pkg_limit)).all()
    )

    records: list[TrusteeAuditRecordOut] = []
    for ev in rel_events:
        actor = str(
            ev.details.get("trustee_code")
            or ev.details.get("initiated_by")
            or ("offline-centre" if ev.mode == "offline" else "release-system")
        )
        records.append(
            TrusteeAuditRecordOut(
                id=ev.id,
                source="release_event",
                event_id=f"REL-EV-{ev.id:05d}",
                actor=actor,
                event_type=ev.event_type,
                mode=ev.mode,
                verification_status="verified" if ev.outcome == "success" else "failed",
                details=ev.details or {},
                timestamp=ev.created_at,
            )
        )
    for log in pkg_logs:
        records.append(
            TrusteeAuditRecordOut(
                id=log.id,
                source="package_audit",
                event_id=f"PKG-EV-{log.id:05d}",
                actor="crypto-vault",
                event_type=log.event_type,
                mode="central",
                verification_status="verified" if log.outcome == "success" else "failed",
                details=log.details or {},
                timestamp=log.created_at,
            )
        )

    records.sort(key=lambda r: r.timestamp, reverse=True)
    return records[:limit]


def _collect_security_alerts(db: Session) -> list[TrusteeSecurityAlertOut]:
    failed_events = list(
        db.scalars(
            select(CentreReleaseEvent)
            .where(CentreReleaseEvent.outcome == "failure")
            .order_by(CentreReleaseEvent.id.desc())
            .limit(100)
        ).all()
    )
    alerts: list[TrusteeSecurityAlertOut] = []
    for ev in failed_events:
        etype = ev.event_type
        if any(k in etype for k in ("signature", "replay", "tamper", "integrity", "merkle", "unauthorized")):
            severity = "critical"
        elif any(k in etype for k in ("duplicate", "rejected", "denied", "expired")):
            severity = "high"
        else:
            severity = "medium"

        alerts.append(
            TrusteeSecurityAlertOut(
                id=ev.id,
                severity=severity,  # type: ignore[arg-type]
                alert_type=etype,
                title=etype.replace("_", " ").title(),
                description=str(ev.details.get("reason") or ev.details.get("error") or ev.details),
                investigation_status="open",
                exam_id=ev.exam_id,
                release_request_id=ev.release_request_id,
                centre_id=ev.centre_id,
                timestamp=ev.created_at,
            )
        )
    return alerts


@router.post("/auth/login", response_model=TrusteeAuthLoginOut)
def trustee_login(payload: TrusteeAuthLoginIn, db: Session = Depends(get_db)) -> TrusteeAuthLoginOut:
    token = payload.token.strip()
    expected_admin = settings.resolve_admin_api_token()
    if hmac.compare_digest(token.encode("utf-8"), expected_admin.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="SUPER_ADMIN credentials cannot sign into the EXAM_TRUSTEE portal.",
        )

    code = payload.trustee_code.strip().upper()
    trustee = authenticate_trustee_token(db, token, trustee_code=code)
    if trustee is None:
        _record_event(
            db,
            event_type="trustee_auth_failed",
            outcome="failure",
            details={"trustee_code": code, "reason": "invalid_credential"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid trustee code or authentication token.",
        )

    if trustee.status != "active":
        _record_event(
            db,
            event_type="trustee_auth_revoked_rejected",
            outcome="failure",
            details={"trustee_code": trustee.code, "reason": "trustee_revoked"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Trustee {trustee.code} account is revoked.",
        )

    trustee.last_authenticated_at = datetime.now(timezone.utc)
    _record_event(
        db,
        event_type="trustee_authenticated",
        outcome="success",
        details={"trustee_code": trustee.code, "role": "EXAM_TRUSTEE", "key_id": trustee.key_id},
    )
    db.commit()
    db.refresh(trustee)
    return TrusteeAuthLoginOut(role="EXAM_TRUSTEE", authenticated=True, profile=_build_profile_out(db, trustee))


@router.get("/overview", response_model=TrusteeOverviewOut)
def get_trustee_overview(
    trustee: Trustee = Depends(require_exam_trustee),
    db: Session = Depends(get_db),
) -> TrusteeOverviewOut:
    reqs = list(db.scalars(select(ReleaseRequest).order_by(ReleaseRequest.id.desc())).all())
    rows = [_build_request_row(db, r, trustee) for r in reqs]

    pending = sum(1 for r in rows if r.display_status == "pending")
    awaiting = sum(1 for r in rows if r.display_status in ("awaiting_quorum", "quorum_reached"))
    approved = sum(1 for r in rows if r.display_status == "authorized")
    rejected = sum(1 for r in rows if r.display_status == "rejected")

    exams = list(db.scalars(select(Exam).order_by(Exam.id.asc())).all())
    active_exams = [
        AssignedExamSummaryOut(
            id=ex.id,
            code=ex.code,
            title=ex.title,
            total_questions=ex.total_questions,
            total_marks=ex.total_marks,
            target_centres=ex.target_centres,
            status=ex.status,
        )
        for ex in exams
    ]
    alerts = _collect_security_alerts(db)
    return TrusteeOverviewOut(
        pending_requests=pending,
        awaiting_quorum_requests=awaiting,
        approved_releases=approved,
        rejected_requests=rejected,
        active_exams=active_exams,
        active_request=rows[0] if rows else None,
        open_alerts_count=len(alerts),
        recent_activity=_collect_audit_records(db, limit=15),
        trustee=_build_profile_out(db, trustee),
    )


@router.get("/requests", response_model=list[TrusteePortalRequestRowOut])
def list_trustee_requests(
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    trustee: Trustee = Depends(require_exam_trustee),
    db: Session = Depends(get_db),
) -> list[TrusteePortalRequestRowOut]:
    reqs = list(db.scalars(select(ReleaseRequest).order_by(ReleaseRequest.id.desc())).all())
    rows = [_build_request_row(db, r, trustee) for r in reqs]
    if status_filter:
        rows = [r for r in rows if r.display_status == status_filter]
    if search:
        q = search.strip().lower()
        rows = [
            r
            for r in rows
            if q in r.request_code.lower()
            or q in r.exam_code.lower()
            or q in r.exam_title.lower()
            or q in r.merkle_root.lower()
            or q in r.initiated_by.lower()
        ]
    return rows


@router.get("/requests/{request_id}", response_model=TrusteePortalRequestRowOut)
def get_trustee_request_detail(
    request_id: int,
    trustee: Trustee = Depends(require_exam_trustee),
    db: Session = Depends(get_db),
) -> TrusteePortalRequestRowOut:
    req = db.get(ReleaseRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Release request not found.")
    return _build_request_row(db, req, trustee)


@router.post("/requests/{request_id}/verify-integrity", response_model=TrusteeIntegrityCheckResponse)
def verify_request_integrity_for_trustee(
    request_id: int,
    centre_id: int | None = Query(default=None),
    trustee: Trustee = Depends(require_exam_trustee),
    db: Session = Depends(get_db),
) -> TrusteeIntegrityCheckResponse:
    req = db.get(ReleaseRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Release request not found.")
    return _run_integrity_verification(db, req, centre_id=centre_id, record_audit=True, actor_trustee=trustee)


@router.get("/requests/{request_id}/proofs/{centre_id}", response_model=AssignmentInclusionProofOut)
def get_trustee_centre_inclusion_proof(
    request_id: int,
    centre_id: int,
    trustee: Trustee = Depends(require_exam_trustee),
    db: Session = Depends(get_db),
) -> AssignmentInclusionProofOut:
    req = db.get(ReleaseRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Release request not found.")
    try:
        proof = generate_centre_inclusion_proof(db, req.registry_id, centre_id)
    except RegistryValidationError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return AssignmentInclusionProofOut(**proof)


@router.post("/proofs/verify", response_model=VerifyInclusionProofResponse)
def verify_trustee_inclusion_proof(
    payload: VerifyInclusionProofRequest,
    trustee: Trustee = Depends(require_exam_trustee),
    db: Session = Depends(get_db),
) -> VerifyInclusionProofResponse:
    trusted_root = payload.trusted_merkle_root
    sig_valid: bool | None = None
    if payload.registry_id is not None:
        comm = db.scalar(
            select(AssignmentRegistryCommitment).where(
                AssignmentRegistryCommitment.registry_id == payload.registry_id
            )
        )
        if comm is None:
            raise HTTPException(status_code=404, detail="Registry commitment not found.")
        arch = get_commitment_archive()
        kp = get_key_provider()
        try:
            bundle = arch.load_commitment(comm.archive_ref)
            arch_commitment = bundle["commitment"]
            _, pub_key = kp.get_registry_public_verification_key(arch_commitment["signing_key_id"])
            sig_valid = verify_root_commitment_signature(
                arch_commitment, bundle["signature_b64"], pub_key
            )
            trusted_root = arch_commitment["merkle_root"]
        except CommitmentArchiveError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not trusted_root:
        raise HTTPException(status_code=422, detail="trusted_merkle_root or registry_id is required.")
    res = verify_inclusion_proof(
        assignment_record=payload.assignment_record,
        leaf_hash=payload.leaf_hash,
        siblings=[s.model_dump() for s in payload.siblings],
        trusted_merkle_root=trusted_root,
    )
    return VerifyInclusionProofResponse(
        is_valid=res.is_valid and (sig_valid is not False),
        leaf_hash_valid=res.leaf_hash_valid,
        commitment_signature_valid=sig_valid,
        reconstructed_root=res.reconstructed_root,
        expected_root=res.expected_root,
        failure_reason=res.failure_reason,
    )


@router.post("/requests/{request_id}/approve", response_model=TrusteePortalRequestRowOut)
def approve_release_as_trustee(
    request_id: int,
    payload: TrusteeApproveRequestIn,
    trustee: Trustee = Depends(require_exam_trustee),
    db: Session = Depends(get_db),
) -> TrusteePortalRequestRowOut:
    # Strict identity check: trustee cannot approve on behalf of another trustee
    if payload.trustee_id is not None and payload.trustee_id != trustee.id:
        _record_event(
            db,
            event_type="unauthorized_cross_trustee_approval_attempt",
            outcome="failure",
            release_request_id=request_id,
            details={"actor_trustee": trustee.code, "attempted_trustee_id": payload.trustee_id},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Trustee {trustee.code} cannot sign or submit approvals on behalf of another trustee.",
        )

    req = db.get(ReleaseRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Release request not found.")

    # Mandatory pre-approval server-side integrity check
    integrity = _run_integrity_verification(db, req, record_audit=False)
    if integrity.overall_status != "verified":
        _record_event(
            db,
            event_type="approval_blocked_integrity_failure",
            outcome="failure",
            exam_id=req.exam_id,
            release_request_id=req.id,
            details={"trustee_code": trustee.code, "reasons": integrity.failure_reasons},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Approval blocked because integrity verification failed: {'; '.join(integrity.failure_reasons)}",
        )

    try:
        if payload.canonical_payload is not None and payload.signature_b64 is not None:
            submit_trustee_approval(
                db,
                release_request_id=req.id,
                trustee_id=trustee.id,
                canonical_payload=payload.canonical_payload,
                signature_b64=payload.signature_b64,
            )
        else:
            if not payload.confirm_verification:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Explicit verification confirmation (confirm_verification=true) or signed payload is required.",
                )
            dev_sign_and_submit_trustee_approval(
                db,
                release_request_id=req.id,
                trustee_id=trustee.id,
            )
    except ReleaseConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ReleaseAuthorizationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    db.refresh(req)
    return _build_request_row(db, req, trustee)


@router.post("/requests/{request_id}/reject", response_model=TrusteePortalRequestRowOut)
def reject_release_as_trustee(
    request_id: int,
    payload: TrusteeRejectRequestIn,
    trustee: Trustee = Depends(require_exam_trustee),
    db: Session = Depends(get_db),
) -> TrusteePortalRequestRowOut:
    if payload.trustee_id is not None and payload.trustee_id != trustee.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Trustee {trustee.code} cannot reject on behalf of another trustee.",
        )

    req = db.get(ReleaseRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Release request not found.")

    try:
        if payload.canonical_payload is not None and payload.signature_b64 is not None:
            submit_trustee_rejection(
                db,
                release_request_id=req.id,
                trustee_id=trustee.id,
                reason=payload.reason,
                canonical_payload=payload.canonical_payload,
                signature_b64=payload.signature_b64,
            )
        else:
            sign_and_submit_trustee_rejection(
                db,
                release_request_id=req.id,
                trustee_id=trustee.id,
                reason=payload.reason,
            )
    except ReleaseConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ReleaseAuthorizationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    db.refresh(req)
    return _build_request_row(db, req, trustee)


@router.get("/centres", response_model=TrusteeCentreReadinessResponse)
def get_trustee_centre_readiness(
    registry_id: int | None = Query(default=None),
    connectivity_mode: str | None = Query(default=None),
    readiness: str | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=500),
    trustee: Trustee = Depends(require_exam_trustee),
    db: Session = Depends(get_db),
) -> TrusteeCentreReadinessResponse:
    target_reg = (
        db.get(AssignmentRegistry, registry_id)
        if registry_id
        else db.scalar(
            select(AssignmentRegistry)
            .where(AssignmentRegistry.status == "committed")
            .order_by(AssignmentRegistry.id.desc())
            .limit(1)
        )
    )
    if target_reg is None:
        return TrusteeCentreReadinessResponse(
            summary={
                "total": 0,
                "online": 0,
                "offline": 0,
                "ready": 0,
                "not_ready": 0,
                "verification_failed": 0,
            },
            items=[],
            total=0,
            page=page,
            page_size=page_size,
            total_pages=1,
        )

    leaf_rows = db.execute(
        select(AssignmentRegistryLeaf, Centre, Paper, EncryptedPackage)
        .join(Centre, AssignmentRegistryLeaf.centre_id == Centre.id)
        .join(Paper, AssignmentRegistryLeaf.paper_id == Paper.id)
        .join(EncryptedPackage, AssignmentRegistryLeaf.package_id == EncryptedPackage.id)
        .where(AssignmentRegistryLeaf.registry_id == target_reg.id)
        .order_by(Centre.code.asc())
    ).all()

    envelope_by_centre = {
        env.centre_id: env
        for env in db.scalars(
            select(CentreKeyEnvelope).where(CentreKeyEnvelope.registry_id == target_reg.id)
        ).all()
    }

    latest_sync_by_centre: dict[int, datetime] = {}
    for ev in db.scalars(
        select(CentreReleaseEvent)
        .where(CentreReleaseEvent.centre_id.is_not(None))
        .order_by(CentreReleaseEvent.id.desc())
    ).all():
        if ev.centre_id is not None and ev.centre_id not in latest_sync_by_centre:
            latest_sync_by_centre[ev.centre_id] = ev.created_at

    all_items: list[TrusteeCentreReadinessRowOut] = []
    seen_centres: set[int] = set()
    online_cnt = 0
    offline_cnt = 0
    ready_cnt = 0
    not_ready_cnt = 0
    failed_cnt = 0

    for lf, centre, paper, pkg in leaf_rows:
        if centre.id in seen_centres:
            continue
        seen_centres.add(centre.id)

        if centre.connectivity_mode == "offline":
            offline_cnt += 1
            vault = get_offline_vault_status(centre.code)
            prestaged = bool(vault["prestaged"])
            vault_status = "ready" if prestaged else "not_staged"
        else:
            online_cnt += 1
            prestaged = False
            vault_status = "not_applicable"

        env = envelope_by_centre.get(centre.id)
        env_ready = env is not None

        if pkg.signature_status == "invalid" or pkg.integrity_status == "failed":
            pkg_ver_status = "failed"
        elif pkg.signature_status == "verified" and pkg.integrity_status == "verified":
            pkg_ver_status = "verified"
        else:
            pkg_ver_status = "pending"

        if pkg_ver_status == "failed":
            eligible = "verification_failed"
            failed_cnt += 1
        elif pkg_ver_status == "verified" and (
            centre.connectivity_mode == "online" or prestaged
        ):
            eligible = "ready"
            ready_cnt += 1
        else:
            eligible = "not_ready"
            not_ready_cnt += 1

        last_sync = latest_sync_by_centre.get(centre.id) or pkg.last_verified_at or pkg.created_at

        row = TrusteeCentreReadinessRowOut(
            centre_id=centre.id,
            centre_code=centre.code,
            centre_name=centre.name,
            city=centre.city,
            region=centre.region,
            connectivity_mode=centre.connectivity_mode,
            assigned_paper_id=paper.id,
            assigned_paper_code=paper.paper_code,
            package_code=pkg.package_code,
            package_sha256_prefix=pkg.package_hash[:16],
            package_verification_status=pkg_ver_status,  # type: ignore[arg-type]
            prestaged_offline=prestaged,
            offline_vault_status=vault_status,  # type: ignore[arg-type]
            envelope_ready=env_ready,
            last_sync_at=last_sync,
            release_eligible=eligible,  # type: ignore[arg-type]
        )
        all_items.append(row)

    filtered = all_items
    if connectivity_mode:
        filtered = [r for r in filtered if r.connectivity_mode == connectivity_mode]
    if readiness:
        filtered = [r for r in filtered if r.release_eligible == readiness]
    if search:
        q = search.strip().lower()
        filtered = [
            r
            for r in filtered
            if q in r.centre_code.lower()
            or q in r.centre_name.lower()
            or q in r.city.lower()
            or q in r.assigned_paper_code.lower()
            or q in r.package_code.lower()
        ]

    total = len(filtered)
    total_pages = max(1, math.ceil(total / page_size))
    offset = (page - 1) * page_size

    return TrusteeCentreReadinessResponse(
        summary={
            "total": len(all_items),
            "online": online_cnt,
            "offline": offline_cnt,
            "ready": ready_cnt,
            "not_ready": not_ready_cnt,
            "verification_failed": failed_cnt,
        },
        items=filtered[offset : offset + page_size],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/monitoring", response_model=TrusteeMonitoringOut)
def get_trustee_monitoring(
    request_id: int | None = Query(default=None),
    trustee: Trustee = Depends(require_exam_trustee),
    db: Session = Depends(get_db),
) -> TrusteeMonitoringOut:
    req = (
        db.get(ReleaseRequest, request_id)
        if request_id
        else db.scalar(select(ReleaseRequest).order_by(ReleaseRequest.id.desc()).limit(1))
    )
    req_out = _build_request_row(db, req, trustee) if req else None

    tokens_issued = int(
        db.scalar(
            select(func.count(ReleaseToken.id)).where(
                ReleaseToken.release_request_id == req.id if req else True
            )
        )
        or 0
    )
    online_unlocks = int(
        db.scalar(
            select(func.count(CentreReleaseEvent.id)).where(
                CentreReleaseEvent.event_type == "centre_unlocked",
                CentreReleaseEvent.mode == "online",
                CentreReleaseEvent.outcome == "success",
            )
        )
        or 0
    )
    offline_unlocks = int(
        db.scalar(
            select(func.count(CentreReleaseEvent.id)).where(
                CentreReleaseEvent.event_type == "centre_unlocked",
                CentreReleaseEvent.mode == "offline",
                CentreReleaseEvent.outcome == "success",
            )
        )
        or 0
    )
    failed_attempts = int(
        db.scalar(
            select(func.count(CentreReleaseEvent.id)).where(CentreReleaseEvent.outcome == "failure")
        )
        or 0
    )
    expired_windows = int(
        db.scalar(select(func.count(ReleaseRequest.id)).where(ReleaseRequest.status == "expired"))
        or 0
    )

    return TrusteeMonitoringOut(
        summary={
            "approvals": req_out.approval_count if req_out else 0,
            "quorum_required": req_out.quorum_required if req_out else 3,
            "tokens_issued": tokens_issued,
            "online_unlocks": online_unlocks,
            "offline_unlocks": offline_unlocks,
            "failed_attempts": failed_attempts,
            "expired_windows": expired_windows,
        },
        active_request=req_out,
        events=_collect_audit_records(db, limit=60),
    )


@router.get("/audit", response_model=list[TrusteeAuditRecordOut])
def get_trustee_audit_trail(
    search: str | None = Query(default=None),
    outcome: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    trustee: Trustee = Depends(require_exam_trustee),
    db: Session = Depends(get_db),
) -> list[TrusteeAuditRecordOut]:
    records = _collect_audit_records(db, limit=limit)
    if outcome:
        records = [r for r in records if r.verification_status == outcome]
    if search:
        q = search.strip().lower()
        records = [
            r
            for r in records
            if q in r.event_id.lower()
            or q in r.event_type.lower()
            or q in r.actor.lower()
            or q in str(r.details).lower()
        ]
    return records


@router.get("/alerts", response_model=list[TrusteeSecurityAlertOut])
def get_trustee_security_alerts(
    severity: str | None = Query(default=None),
    trustee: Trustee = Depends(require_exam_trustee),
    db: Session = Depends(get_db),
) -> list[TrusteeSecurityAlertOut]:
    alerts = _collect_security_alerts(db)
    if severity:
        alerts = [a for a in alerts if a.severity == severity]
    return alerts


@router.get("/profile", response_model=TrusteePortalProfileOut)
def get_my_trustee_profile(
    trustee: Trustee = Depends(require_exam_trustee),
    db: Session = Depends(get_db),
) -> TrusteePortalProfileOut:
    return _build_profile_out(db, trustee)


@router.post("/profile/rotate-key", response_model=TrusteePortalProfileOut)
def rotate_my_signing_key(
    trustee: Trustee = Depends(require_exam_trustee),
    db: Session = Depends(get_db),
) -> TrusteePortalProfileOut:
    try:
        updated = rotate_trustee_signing_key(db, trustee.id)
    except ReleaseAuthorizationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    return _build_profile_out(db, updated)


@router.post("/profile/revoke-self", response_model=TrusteePortalProfileOut)
def revoke_my_signing_key(
    trustee: Trustee = Depends(require_exam_trustee),
    db: Session = Depends(get_db),
) -> TrusteePortalProfileOut:
    from app.services.trustee_service import revoke_trustee

    updated = revoke_trustee(db, trustee.id)
    return _build_profile_out(db, updated)
