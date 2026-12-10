from __future__ import annotations

import json
import math

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.auth import require_admin_custodian
from app.database import get_db
from app.models import Centre, EncryptedPackage, Exam, GenerationJob, PackageAuditLog, Paper
from app.schemas import (
    BulkGeneratePackagesRequest,
    BulkGeneratePackagesResponse,
    BulkVerifyPackagesRequest,
    BulkVerifyPackagesResponse,
    CentrePackageListResponse,
    CentrePackageRowOut,
    CryptoStatusOut,
    EncryptedPackageDetailOut,
    GeneratePackageRequest,
    PackageAuditLogOut,
    PackageVerificationOut,
    PublicVerificationKeyOut,
    StudentEncryptedBundleOut,
)
from app.services.key_manager import get_key_provider
from app.services.package_builder import (
    PackageBuildError,
    build_package_for_paper,
    build_packages_for_job,
    verify_all_packages_for_job,
    verify_package_by_id,
)
from app.services.package_storage import PackageStorageError, get_package_storage

router = APIRouter(
    prefix="/api/crypto",
    tags=["cryptography"],
    dependencies=[Depends(require_admin_custodian)],
)


def _resolve_job_and_exam(
    db: Session, exam_id: int | None, job_id: int | None
) -> tuple[Exam | None, int | None]:
    if job_id is not None:
        job = db.get(GenerationJob, job_id)
        if job is None:
            return None, None
        exam = db.get(Exam, job.exam_id)
        return exam, job.id

    if exam_id is not None:
        exam = db.get(Exam, exam_id)
        if exam is None:
            return None, None
        target_job_id = exam.active_job_id or db.scalar(
            select(GenerationJob.id)
            .where(GenerationJob.exam_id == exam.id, GenerationJob.status == "completed")
            .order_by(GenerationJob.id.desc())
            .limit(1)
        )
        return exam, target_job_id

    latest_job = db.scalar(
        select(GenerationJob)
        .where(GenerationJob.status == "completed")
        .order_by(GenerationJob.id.desc())
        .limit(1)
    )
    if latest_job is not None:
        return db.get(Exam, latest_job.exam_id), latest_job.id

    first_exam = db.scalar(select(Exam).order_by(Exam.id.asc()).limit(1))
    return first_exam, None


def _latest_packages_map(db: Session, paper_ids: list[int]) -> dict[int, EncryptedPackage]:
    if not paper_ids:
        return {}
    rows = db.scalars(
        select(EncryptedPackage)
        .where(EncryptedPackage.paper_id.in_(paper_ids))
        .order_by(EncryptedPackage.paper_id.asc(), EncryptedPackage.package_version.desc())
    ).all()
    latest: dict[int, EncryptedPackage] = {}
    for row in rows:
        if row.paper_id not in latest:
            latest[row.paper_id] = row
    return latest


@router.get("/status", response_model=CryptoStatusOut)
def get_crypto_status(
    exam_id: int | None = Query(default=None),
    job_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> CryptoStatusOut:
    kp = get_key_provider()
    exam, resolved_job_id = _resolve_job_and_exam(db, exam_id, job_id)

    if resolved_job_id is None:
        return CryptoStatusOut(
            provider_metadata=kp.provider_metadata(),
            active_exam_id=exam.id if exam else None,
            active_exam_code=exam.code if exam else None,
            active_job_id=None,
        )

    paper_ids = list(db.scalars(select(Paper.id).where(Paper.job_id == resolved_job_id)).all())
    latest = _latest_packages_map(db, paper_ids)

    encrypted_count = sum(1 for p in latest.values() if p.encryption_status == "encrypted")
    sig_verified = sum(1 for p in latest.values() if p.signature_status == "verified")
    int_verified = sum(1 for p in latest.values() if p.integrity_status == "verified")
    failed_count = sum(
        1
        for p in latest.values()
        if p.integrity_status == "failed" or p.signature_status == "invalid"
    )
    locked_count = sum(1 for p in latest.values() if p.release_status == "locked")

    return CryptoStatusOut(
        provider_metadata=kp.provider_metadata(),
        active_exam_id=exam.id if exam else None,
        active_exam_code=exam.code if exam else None,
        active_job_id=resolved_job_id,
        total_papers=len(paper_ids),
        encrypted_count=encrypted_count,
        not_generated_count=max(0, len(paper_ids) - len(latest)),
        signature_verified_count=sig_verified,
        integrity_verified_count=int_verified,
        verification_failed_count=failed_count,
        locked_count=locked_count,
    )


@router.get("/public-key", response_model=PublicVerificationKeyOut)
def get_public_verification_key() -> PublicVerificationKeyOut:
    kp = get_key_provider()
    key_id, pem = kp.get_public_key_pem()
    return PublicVerificationKeyOut(signing_key_id=key_id, public_key_pem=pem)


@router.get("/packages", response_model=CentrePackageListResponse)
def list_centre_packages(
    exam_id: int | None = Query(default=None),
    job_id: int | None = Query(default=None),
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
) -> CentrePackageListResponse:
    exam, resolved_job_id = _resolve_job_and_exam(db, exam_id, job_id)
    if resolved_job_id is None:
        return CentrePackageListResponse(items=[], total=0, page=page, page_size=page_size, total_pages=1)

    stmt = (
        select(Paper, Centre, Exam)
        .join(Centre, Paper.centre_id == Centre.id)
        .join(Exam, Paper.exam_id == Exam.id)
        .where(Paper.job_id == resolved_job_id)
        .order_by(Centre.code.asc(), Paper.id.asc())
    )
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Centre.code.ilike(term),
                Centre.name.ilike(term),
                Centre.city.ilike(term),
                Paper.paper_code.ilike(term),
            )
        )

    rows = db.execute(stmt).all()
    paper_ids = [p.id for p, _, _ in rows]
    latest_map = _latest_packages_map(db, paper_ids)

    combined: list[CentrePackageRowOut] = []
    for paper, centre, ex in rows:
        pkg = latest_map.get(paper.id)
        row_out = CentrePackageRowOut(
            paper_id=paper.id,
            paper_code=paper.paper_code,
            job_id=paper.job_id,
            exam_id=ex.id,
            exam_code=ex.code,
            centre_id=centre.id,
            centre_code=centre.code,
            centre_name=centre.name,
            centre_city=centre.city,
            centre_region=centre.region,
            package_id=pkg.id if pkg else None,
            package_code=pkg.package_code if pkg else None,
            package_version=pkg.package_version if pkg else None,
            manifest_version=pkg.manifest_version if pkg else None,
            algorithm=pkg.algorithm if pkg else None,
            kdf_algorithm=pkg.kdf_algorithm if pkg else None,
            signature_algorithm=pkg.signature_algorithm if pkg else None,
            signing_key_id=pkg.signing_key_id if pkg else None,
            encryption_status=pkg.encryption_status if pkg else "not_generated",
            signature_status=pkg.signature_status if pkg else "not_generated",
            integrity_status=pkg.integrity_status if pkg else "not_generated",
            release_status=pkg.release_status if pkg else "not_generated",
            last_verified_at=pkg.last_verified_at if pkg else None,
            created_at=pkg.created_at if pkg else None,
        )

        if status_filter == "not_generated" and pkg is not None:
            continue
        if status_filter == "encrypted" and (pkg is None or pkg.encryption_status != "encrypted"):
            continue
        if status_filter == "verified" and (
            pkg is None or pkg.integrity_status != "verified" or pkg.signature_status != "verified"
        ):
            continue
        if status_filter == "failed" and (
            pkg is None or (pkg.integrity_status != "failed" and pkg.signature_status != "invalid")
        ):
            continue

        combined.append(row_out)

    total = len(combined)
    total_pages = max(1, math.ceil(total / page_size))
    offset = (page - 1) * page_size
    page_items = combined[offset : offset + page_size]

    return CentrePackageListResponse(
        items=page_items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/packages/{package_id}", response_model=EncryptedPackageDetailOut)
def get_package_detail(package_id: int, db: Session = Depends(get_db)) -> EncryptedPackageDetailOut:
    row = db.execute(
        select(EncryptedPackage, Paper, Exam, Centre)
        .join(Paper, EncryptedPackage.paper_id == Paper.id)
        .join(Exam, EncryptedPackage.exam_id == Exam.id)
        .join(Centre, EncryptedPackage.centre_id == Centre.id)
        .where(EncryptedPackage.id == package_id)
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Encrypted package not found.")
    pkg, paper, exam, centre = row

    logs = list(
        db.scalars(
            select(PackageAuditLog)
            .where(PackageAuditLog.package_id == pkg.id)
            .order_by(PackageAuditLog.created_at.desc(), PackageAuditLog.id.desc())
            .limit(25)
        ).all()
    )

    return EncryptedPackageDetailOut(
        id=pkg.id,
        paper_id=pkg.paper_id,
        paper_code=paper.paper_code,
        exam_id=pkg.exam_id,
        exam_code=exam.code,
        centre_id=pkg.centre_id,
        centre_code=centre.code,
        centre_name=centre.name,
        centre_city=centre.city,
        centre_region=centre.region,
        package_code=pkg.package_code,
        package_version=pkg.package_version,
        manifest_version=pkg.manifest_version,
        algorithm=pkg.algorithm,
        kdf_algorithm=pkg.kdf_algorithm,
        signature_algorithm=pkg.signature_algorithm,
        signing_key_id=pkg.signing_key_id,
        question_set_hash=pkg.question_set_hash,
        encrypted_questions_hash=pkg.encrypted_questions_hash,
        encrypted_answer_key_hash=pkg.encrypted_answer_key_hash,
        package_hash=pkg.package_hash,
        questions_nonce_b64=pkg.questions_nonce_b64,
        answer_key_nonce_b64=pkg.answer_key_nonce_b64,
        manifest_json=pkg.manifest_json,
        manifest_signature_b64=pkg.manifest_signature_b64,
        encryption_status=pkg.encryption_status,
        signature_status=pkg.signature_status,
        integrity_status=pkg.integrity_status,
        release_status=pkg.release_status,
        last_verified_at=pkg.last_verified_at,
        created_at=pkg.created_at,
        audit_logs=[PackageAuditLogOut.model_validate(l) for l in logs],
    )


@router.get("/packages/{package_id}/distribution", response_model=StudentEncryptedBundleOut)
def get_student_distribution_bundle(package_id: int, db: Session = Depends(get_db)) -> StudentEncryptedBundleOut:
    """
    Centre/student-facing encrypted distribution endpoint.
    Returns ONLY ciphertext + signed manifest. Never returns plaintext questions,
    plaintext answer keys, master secrets, or derived encryption keys.
    """
    pkg = db.get(EncryptedPackage, package_id)
    if pkg is None:
        raise HTTPException(status_code=404, detail="Encrypted package not found.")

    storage = get_package_storage()
    try:
        raw_bytes = storage.get_package(pkg.storage_key)
    except PackageStorageError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    envelope = json.loads(raw_bytes.decode("utf-8"))
    return StudentEncryptedBundleOut(
        package_format_version=envelope["package_format_version"],
        package_code=pkg.package_code,
        release_status=pkg.release_status,
        manifest=envelope["manifest"],
        manifest_signature_b64=envelope["manifest_signature_b64"],
        encrypted_questions=envelope["encrypted_questions"],
        encrypted_answer_key_present=bool(envelope.get("encrypted_answer_key")),
    )


@router.post("/packages/generate/{paper_id}", response_model=EncryptedPackageDetailOut, status_code=status.HTTP_201_CREATED)
def generate_single_package(
    paper_id: int,
    payload: GeneratePackageRequest | None = None,
    db: Session = Depends(get_db),
) -> EncryptedPackageDetailOut:
    force_new = payload.force_new_version if payload else False
    try:
        pkg, _ = build_package_for_paper(db, paper_id, force_new_version=force_new)
    except PackageBuildError as exc:
        raise HTTPException(status_code=404 if "not found" in str(exc).lower() else 422, detail=str(exc)) from exc
    return get_package_detail(pkg.id, db)


@router.post("/packages/generate-bulk", response_model=BulkGeneratePackagesResponse)
def generate_bulk_packages(
    payload: BulkGeneratePackagesRequest,
    db: Session = Depends(get_db),
) -> BulkGeneratePackagesResponse:
    _, resolved_job_id = _resolve_job_and_exam(db, payload.exam_id, payload.job_id)
    if resolved_job_id is None:
        raise HTTPException(
            status_code=404,
            detail="No completed Paper Factory generation job found to encrypt.",
        )
    try:
        res = build_packages_for_job(db, resolved_job_id, force_new_version=payload.force_new_version)
    except PackageBuildError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return BulkGeneratePackagesResponse(**res)


@router.post("/packages/{package_id}/verify", response_model=PackageVerificationOut)
def verify_single_package(package_id: int, db: Session = Depends(get_db)) -> PackageVerificationOut:
    try:
        res, pkg = verify_package_by_id(db, package_id)
    except PackageBuildError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return PackageVerificationOut(
        package_id=pkg.id,
        package_code=pkg.package_code,
        is_valid=res.is_valid,
        signature_valid=res.signature_valid,
        metadata_bound_valid=res.metadata_bound_valid,
        questions_hash_valid=res.questions_hash_valid,
        answer_key_hash_valid=res.answer_key_hash_valid,
        package_hash_valid=res.package_hash_valid,
        failure_reasons=res.failure_reasons,
        signature_status=pkg.signature_status,
        integrity_status=pkg.integrity_status,
        release_status=pkg.release_status,
        last_verified_at=pkg.last_verified_at,
    )


@router.post("/packages/verify-bulk", response_model=BulkVerifyPackagesResponse)
def verify_bulk_packages(
    payload: BulkVerifyPackagesRequest,
    db: Session = Depends(get_db),
) -> BulkVerifyPackagesResponse:
    _, resolved_job_id = _resolve_job_and_exam(db, payload.exam_id, payload.job_id)
    if resolved_job_id is None:
        raise HTTPException(status_code=404, detail="No generation job found for verification.")
    res = verify_all_packages_for_job(db, resolved_job_id)
    return BulkVerifyPackagesResponse(**res)
