from __future__ import annotations

import hmac
import math

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import (
    AssignmentRegistry,
    AssignmentRegistryCommitment,
    AssignmentRegistryLeaf,
    Centre,
    Exam,
)
from app.schemas import (
    AssignmentInclusionProofOut,
    AssignmentRegistryOut,
    CreateRegistryRequest,
    ExportedCommitmentBundleOut,
    PublicVerificationKeyOut,
    RegistryCommitmentOut,
    RegistryIntegrityReportOut,
    RegistryLeafListResponse,
    RegistryLeafOut,
    VerifyInclusionProofRequest,
    VerifyInclusionProofResponse,
)
from app.services.assignment_registry import (
    RegistryConflictError,
    RegistryValidationError,
    commit_assignment_registry,
    generate_centre_inclusion_proof,
)
from app.services.key_manager import get_key_provider
from app.services.merkle_proof import verify_inclusion_proof
from app.services.registry_integrity import verify_registry_integrity
from app.services.root_signer import (
    CommitmentArchiveError,
    get_commitment_archive,
    verify_root_commitment_signature,
)

router = APIRouter(prefix="/api/registry", tags=["merkle-registry"])


def require_admin_custodian(
    authorization: str | None = Header(default=None),
    x_admin_token: str | None = Header(default=None),
) -> str:
    """
    Authenticate administrative custodian actions via Bearer token or X-Admin-Token.
    Returns an actor identifier for audit attribution.
    """
    token: str | None = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif x_admin_token:
        token = x_admin_token.strip()

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Administrative authorization token required.",
        )

    expected_token = settings.resolve_admin_api_token()
    if not hmac.compare_digest(token, expected_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid administrative authorization token.",
        )
    return "authenticated-custodian"


def _to_commitment_out(c: AssignmentRegistryCommitment | None) -> RegistryCommitmentOut | None:
    if c is None:
        return None
    return RegistryCommitmentOut(
        id=c.id,
        registry_id=c.registry_id,
        signing_key_id=c.signing_key_id,
        signature_algorithm=c.signature_algorithm,
        signature_b64=c.signature_b64,
        canonical_commitment=c.canonical_commitment,
        commitment_hash=c.commitment_hash,
        archive_ref=c.archive_ref,
        verification_status=c.verification_status,
        last_verified_at=c.last_verified_at,
        created_at=c.created_at,
    )


def _to_registry_out(reg: AssignmentRegistry, exam: Exam, comm: AssignmentRegistryCommitment | None) -> AssignmentRegistryOut:
    return AssignmentRegistryOut(
        id=reg.id,
        registry_code=reg.registry_code,
        exam_id=reg.exam_id,
        exam_code=exam.code,
        job_id=reg.job_id,
        registry_version=reg.registry_version,
        merkle_root=reg.merkle_root,
        leaf_count=reg.leaf_count,
        status=reg.status,
        previous_registry_id=reg.previous_registry_id,
        correction_reason=reg.correction_reason,
        initiated_by=reg.initiated_by,
        created_at=reg.created_at,
        commitment=_to_commitment_out(comm),
    )


@router.get("/public-key", response_model=PublicVerificationKeyOut)
def get_registry_public_key() -> PublicVerificationKeyOut:
    kp = get_key_provider()
    key_id, pem = kp.get_registry_public_key_pem()
    return PublicVerificationKeyOut(signing_key_id=key_id, public_key_pem=pem)


@router.get("", response_model=list[AssignmentRegistryOut])
def list_registries(
    exam_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[AssignmentRegistryOut]:
    stmt = (
        select(AssignmentRegistry, Exam, AssignmentRegistryCommitment)
        .join(Exam, AssignmentRegistry.exam_id == Exam.id)
        .outerjoin(
            AssignmentRegistryCommitment,
            AssignmentRegistryCommitment.registry_id == AssignmentRegistry.id,
        )
        .order_by(AssignmentRegistry.registry_version.desc(), AssignmentRegistry.id.desc())
    )
    if exam_id is not None:
        stmt = stmt.where(AssignmentRegistry.exam_id == exam_id)

    rows = db.execute(stmt).all()
    return [_to_registry_out(reg, ex, comm) for reg, ex, comm in rows]


@router.post("", response_model=AssignmentRegistryOut, status_code=status.HTTP_201_CREATED)
def create_registry(
    payload: CreateRegistryRequest,
    _actor: str = Depends(require_admin_custodian),
    db: Session = Depends(get_db),
) -> AssignmentRegistryOut:
    try:
        reg = commit_assignment_registry(
            db,
            exam_id=payload.exam_id,
            job_id=payload.job_id,
            create_new_version=payload.create_new_version,
            correction_reason=payload.correction_reason,
            initiated_by=payload.initiated_by,
        )
    except RegistryConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except RegistryValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    exam = db.get(Exam, reg.exam_id)
    comm = db.scalar(
        select(AssignmentRegistryCommitment).where(AssignmentRegistryCommitment.registry_id == reg.id)
    )
    assert exam is not None
    return _to_registry_out(reg, exam, comm)


@router.get("/{registry_id}", response_model=AssignmentRegistryOut)
def get_registry(registry_id: int, db: Session = Depends(get_db)) -> AssignmentRegistryOut:
    row = db.execute(
        select(AssignmentRegistry, Exam, AssignmentRegistryCommitment)
        .join(Exam, AssignmentRegistry.exam_id == Exam.id)
        .outerjoin(
            AssignmentRegistryCommitment,
            AssignmentRegistryCommitment.registry_id == AssignmentRegistry.id,
        )
        .where(AssignmentRegistry.id == registry_id)
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Assignment registry not found.")
    reg, ex, comm = row
    return _to_registry_out(reg, ex, comm)


@router.get("/{registry_id}/commitment", response_model=RegistryCommitmentOut)
def get_registry_commitment(registry_id: int, db: Session = Depends(get_db)) -> RegistryCommitmentOut:
    comm = db.scalar(
        select(AssignmentRegistryCommitment).where(AssignmentRegistryCommitment.registry_id == registry_id)
    )
    if comm is None:
        raise HTTPException(status_code=404, detail="Signed root commitment not found.")
    out = _to_commitment_out(comm)
    assert out is not None
    return out


@router.get("/{registry_id}/commitment/export", response_model=ExportedCommitmentBundleOut)
def export_registry_commitment(registry_id: int, db: Session = Depends(get_db)) -> ExportedCommitmentBundleOut:
    comm = db.scalar(
        select(AssignmentRegistryCommitment).where(AssignmentRegistryCommitment.registry_id == registry_id)
    )
    if comm is None:
        raise HTTPException(status_code=404, detail="Signed root commitment not found.")

    arch = get_commitment_archive()
    try:
        bundle = arch.load_commitment(comm.archive_ref)
    except CommitmentArchiveError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return ExportedCommitmentBundleOut(**bundle)


@router.get("/{registry_id}/leaves", response_model=RegistryLeafListResponse)
def list_registry_leaves(
    registry_id: int,
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
) -> RegistryLeafListResponse:
    reg = db.get(AssignmentRegistry, registry_id)
    if reg is None:
        raise HTTPException(status_code=404, detail="Assignment registry not found.")

    stmt = (
        select(AssignmentRegistryLeaf, Centre)
        .join(Centre, AssignmentRegistryLeaf.centre_id == Centre.id)
        .where(AssignmentRegistryLeaf.registry_id == registry_id)
    )
    count_stmt = (
        select(func.count(AssignmentRegistryLeaf.id))
        .join(Centre, AssignmentRegistryLeaf.centre_id == Centre.id)
        .where(AssignmentRegistryLeaf.registry_id == registry_id)
    )

    if search:
        term = f"%{search.strip()}%"
        cond = or_(
            Centre.code.ilike(term),
            Centre.name.ilike(term),
            AssignmentRegistryLeaf.leaf_hash.ilike(term),
            AssignmentRegistryLeaf.encrypted_package_hash.ilike(term),
        )
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = int(db.scalar(count_stmt) or 0)
    total_pages = max(1, math.ceil(total / page_size))

    rows = db.execute(
        stmt.order_by(AssignmentRegistryLeaf.leaf_index.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items = [
        RegistryLeafOut(
            id=lf.id,
            registry_id=lf.registry_id,
            leaf_index=lf.leaf_index,
            centre_id=lf.centre_id,
            centre_code=c.code,
            centre_name=c.name,
            paper_id=lf.paper_id,
            package_id=lf.package_id,
            package_version=lf.package_version,
            question_set_hash=lf.question_set_hash,
            encrypted_package_hash=lf.encrypted_package_hash,
            canonical_record=lf.canonical_record,
            leaf_hash=lf.leaf_hash,
        )
        for lf, c in rows
    ]
    return RegistryLeafListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{registry_id}/proofs/{centre_id}", response_model=AssignmentInclusionProofOut)
def get_assignment_inclusion_proof(
    registry_id: int,
    centre_id: int,
    db: Session = Depends(get_db),
) -> AssignmentInclusionProofOut:
    try:
        proof = generate_centre_inclusion_proof(db, registry_id, centre_id)
    except RegistryValidationError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return AssignmentInclusionProofOut(**proof)


@router.post("/proofs/verify", response_model=VerifyInclusionProofResponse)
def verify_assignment_inclusion_proof_endpoint(
    payload: VerifyInclusionProofRequest,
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
            if not sig_valid:
                return VerifyInclusionProofResponse(
                    is_valid=False,
                    leaf_hash_valid=False,
                    commitment_signature_valid=False,
                    reconstructed_root="",
                    expected_root=arch_commitment.get("merkle_root", ""),
                    failure_reason="Archived root commitment Ed25519 signature verification failed.",
                )
            trusted_root = arch_commitment["merkle_root"]
        except CommitmentArchiveError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    if not trusted_root:
        raise HTTPException(
            status_code=422,
            detail="Either registry_id or trusted_merkle_root must be provided.",
        )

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


@router.post("/{registry_id}/verify", response_model=RegistryIntegrityReportOut)
def verify_registry_integrity_endpoint(
    registry_id: int,
    db: Session = Depends(get_db),
) -> RegistryIntegrityReportOut:
    try:
        report = verify_registry_integrity(db, registry_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return RegistryIntegrityReportOut(
        registry_id=report.registry_id,
        registry_code=report.registry_code,
        exam_id=report.exam_id,
        registry_version=report.registry_version,
        is_valid=report.is_valid,
        commitment_signature_valid=report.commitment_signature_valid,
        archive_matches_db=report.archive_matches_db,
        merkle_tree_reconstructed_valid=report.merkle_tree_reconstructed_valid,
        live_assignments_match=report.live_assignments_match,
        trusted_merkle_root=report.trusted_merkle_root,
        reconstructed_merkle_root=report.reconstructed_merkle_root,
        leaf_count=report.leaf_count,
        mismatches=report.mismatches,
        failure_reasons=report.failure_reasons,
        verified_at=report.verified_at,
    )
