from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import json
import time
from typing import Any

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.models import (
    Centre,
    EncryptedPackage,
    Exam,
    PackageAuditLog,
    Paper,
    PaperQuestion,
    Question,
    Topic,
)
from app.services.crypto_vault import (
    CRYPTO_ALGORITHM,
    CryptoVerificationError,
    EncryptedPayload,
    build_aad,
    decrypt_aes_gcm,
    encrypt_aes_gcm,
    generate_nonce_96bit,
)
from app.services.integrity import canonical_json_bytes, sha256_hex, verify_stored_package
from app.services.key_manager import (
    KDF_ALGORITHM,
    SIGNATURE_ALGORITHM,
    KeyProvider,
    compute_centre_credential_hash,
    get_key_provider,
)
from app.services.manifest import MANIFEST_VERSION, build_manifest, sign_manifest
from app.services.package_storage import PackageStorage, PackageStorageError, get_package_storage

PACKAGE_FORMAT_VERSION = "1.0"


class PackageBuildError(Exception):
    """Raised when an encrypted package cannot be constructed or verified."""


def _build_question_and_answer_payloads(
    paper: Paper,
    exam: Exam,
    centre: Centre,
    items: list[tuple[Any, Question, Topic]],
    *,
    question_set_hash_override: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Construct strictly separated payloads:
    1) Student-facing question payload (never includes correct_option / answer key).
    2) Answer-key payload (keys and marks only).
    """
    question_items = []
    answer_items = []
    for pq, q, t in items:
        question_items.append(
            {
                "position": pq.position,
                "marks": pq.marks,
                "question_code": q.code,
                "topic_code": t.code,
                "topic_name": t.name,
                "difficulty": q.difficulty,
                "stem": q.stem,
                "option_a": q.option_a,
                "option_b": q.option_b,
                "option_c": q.option_c,
                "option_d": q.option_d,
            }
        )
        answer_items.append(
            {
                "position": pq.position,
                "question_id": q.id,
                "question_code": q.code,
                "correct_option": q.correct_option,
                "marks": pq.marks,
            }
        )

    qset_hash = question_set_hash_override or paper.question_set_hash
    questions_payload = {
        "payload_type": "questions",
        "exam_id": exam.id,
        "exam_code": exam.code,
        "exam_title": exam.title,
        "centre_id": centre.id,
        "centre_code": centre.code,
        "paper_id": paper.id,
        "paper_code": paper.paper_code,
        "total_questions": paper.total_questions,
        "total_marks": paper.total_marks,
        "question_set_hash": qset_hash,
        "questions": question_items,
    }

    answer_key_payload = {
        "payload_type": "answer_key",
        "exam_id": exam.id,
        "centre_id": centre.id,
        "paper_id": paper.id,
        "paper_code": paper.paper_code,
        "total_marks": paper.total_marks,
        "question_set_hash": qset_hash,
        "answers": answer_items,
    }
    return questions_payload, answer_key_payload


def _encrypt_and_store_single_paper(
    *,
    paper: Paper,
    exam: Exam,
    centre: Centre,
    items: list[tuple[Any, Question, Topic]],
    package_version: int,
    key_provider: KeyProvider,
    storage: PackageStorage,
    question_set_hash_override: str | None = None,
) -> dict[str, Any]:
    if not paper.is_valid:
        raise PackageBuildError(f"Paper {paper.paper_code} is marked invalid and cannot be packaged.")
    if len(items) != paper.total_questions:
        raise PackageBuildError(
            f"Paper {paper.paper_code} expected {paper.total_questions} questions, found {len(items)}."
        )

    qset_hash = question_set_hash_override or paper.question_set_hash
    questions_payload, answer_key_payload = _build_question_and_answer_payloads(
        paper,
        exam,
        centre,
        items,
        question_set_hash_override=qset_hash,
    )

    centre_cred_hash = compute_centre_credential_hash(centre)
    centre_key = key_provider.derive_centre_encryption_key(
        exam_id=exam.id,
        centre_id=centre.id,
        centre_credential_hash=centre_cred_hash,
        key_version=1,
    )

    nonce_q = generate_nonce_96bit()
    nonce_ak = generate_nonce_96bit()
    while nonce_ak == nonce_q:
        nonce_ak = generate_nonce_96bit()

    aad_q = build_aad(exam.id, centre.id, paper.id, MANIFEST_VERSION, "questions")
    aad_ak = build_aad(exam.id, centre.id, paper.id, MANIFEST_VERSION, "answer_key")

    enc_q = encrypt_aes_gcm(centre_key, canonical_json_bytes(questions_payload), aad_q, nonce=nonce_q)
    enc_ak = encrypt_aes_gcm(centre_key, canonical_json_bytes(answer_key_payload), aad_ak, nonce=nonce_ak)

    # Clear ephemeral key reference promptly
    del centre_key

    enc_q_wire = enc_q.to_wire_dict()
    enc_ak_wire = enc_ak.to_wire_dict()

    enc_q_hash = sha256_hex(canonical_json_bytes(enc_q_wire))
    enc_ak_hash = sha256_hex(canonical_json_bytes(enc_ak_wire))

    package_code = f"PKG-{paper.paper_code}-V{package_version:02d}"
    signing_key_id, signing_priv_key = key_provider.get_signing_key()
    now = datetime.now(timezone.utc)

    manifest = build_manifest(
        exam_id=exam.id,
        exam_code=exam.code,
        centre_id=centre.id,
        centre_code=centre.code,
        paper_id=paper.id,
        paper_code=paper.paper_code,
        package_code=package_code,
        package_version=package_version,
        question_set_hash=qset_hash,
        encrypted_questions_hash=enc_q_hash,
        encrypted_answer_key_hash=enc_ak_hash,
        questions_nonce_b64=enc_q.nonce_b64,
        answer_key_nonce_b64=enc_ak.nonce_b64,
        signing_key_id=signing_key_id,
        encryption_algorithm=CRYPTO_ALGORITHM,
        kdf_algorithm=KDF_ALGORITHM,
        manifest_version=MANIFEST_VERSION,
        created_at=now,
    )
    signature_b64 = sign_manifest(manifest, signing_priv_key)

    envelope = {
        "package_format_version": PACKAGE_FORMAT_VERSION,
        "manifest": manifest,
        "manifest_signature_b64": signature_b64,
        "encrypted_questions": enc_q_wire,
        "encrypted_answer_key": enc_ak_wire,
    }
    raw_bytes = canonical_json_bytes(envelope)
    package_hash = sha256_hex(raw_bytes)

    storage_key = f"exam_{exam.id}/job_{paper.job_id}/{centre.code}_p{paper.id}_v{package_version}.gpkg.json"
    storage.put_package(storage_key, raw_bytes)

    return {
        "paper_id": paper.id,
        "exam_id": exam.id,
        "centre_id": centre.id,
        "package_code": package_code,
        "package_version": package_version,
        "manifest_version": MANIFEST_VERSION,
        "algorithm": CRYPTO_ALGORITHM,
        "kdf_algorithm": KDF_ALGORITHM,
        "signature_algorithm": SIGNATURE_ALGORITHM,
        "signing_key_id": signing_key_id,
        "question_set_hash": qset_hash,
        "encrypted_questions_hash": enc_q_hash,
        "encrypted_answer_key_hash": enc_ak_hash,
        "package_hash": package_hash,
        "questions_nonce_b64": enc_q.nonce_b64,
        "answer_key_nonce_b64": enc_ak.nonce_b64,
        "storage_key": storage_key,
        "manifest_json": manifest,
        "manifest_signature_b64": signature_b64,
        "encryption_status": "encrypted",
        "signature_status": "verified",
        "integrity_status": "verified",
        "release_status": "locked",
        "last_verified_at": now,
        "created_at": now,
    }


def build_package_for_paper(
    db: Session,
    paper_id: int,
    *,
    force_new_version: bool = False,
    key_provider: KeyProvider | None = None,
    storage: PackageStorage | None = None,
) -> tuple[EncryptedPackage, bool]:
    """
    Create (or safely return existing) encrypted package for a single paper.
    Returns `(EncryptedPackage, created_new: bool)`.
    """
    kp = key_provider or get_key_provider()
    store = storage or get_package_storage()

    row = db.execute(
        select(Paper, Exam, Centre)
        .join(Exam, Paper.exam_id == Exam.id)
        .join(Centre, Paper.centre_id == Centre.id)
        .where(Paper.id == paper_id)
    ).first()
    if row is None:
        raise PackageBuildError(f"Paper {paper_id} not found.")
    paper, exam, centre = row

    latest_pkg = db.scalar(
        select(EncryptedPackage)
        .where(EncryptedPackage.paper_id == paper.id)
        .order_by(EncryptedPackage.package_version.desc())
        .limit(1)
    )

    if latest_pkg is not None and not force_new_version and latest_pkg.encryption_status == "encrypted":
        db.add(
            PackageAuditLog(
                package_id=latest_pkg.id,
                paper_id=paper.id,
                exam_id=exam.id,
                centre_id=centre.id,
                event_type="package_reused",
                outcome="success",
                details={"package_code": latest_pkg.package_code, "version": latest_pkg.package_version},
            )
        )
        db.commit()
        db.refresh(latest_pkg)
        return latest_pkg, False

    next_version = (latest_pkg.package_version + 1) if latest_pkg else 1

    items = list(
        db.execute(
            select(PaperQuestion, Question, Topic)
            .join(Question, PaperQuestion.question_id == Question.id)
            .join(Topic, Question.topic_id == Topic.id)
            .where(PaperQuestion.paper_id == paper.id)
            .order_by(PaperQuestion.position.asc())
        ).all()
    )

    pkg_data = _encrypt_and_store_single_paper(
        paper=paper,
        exam=exam,
        centre=centre,
        items=items,
        package_version=next_version,
        key_provider=kp,
        storage=store,
    )

    pkg = EncryptedPackage(**pkg_data)
    db.add(pkg)
    db.flush()

    from app.services.lockdown_service import ensure_paper_version_record

    ensure_paper_version_record(
        db,
        paper,
        package=pkg,
        target_status="encrypted",
        version_number=pkg.package_version,
    )

    db.add(
        PackageAuditLog(
            package_id=pkg.id,
            paper_id=paper.id,
            exam_id=exam.id,
            centre_id=centre.id,
            event_type="package_created",
            outcome="success",
            details={
                "package_code": pkg.package_code,
                "version": pkg.package_version,
                "signing_key_id": pkg.signing_key_id,
                "package_hash": pkg.package_hash,
            },
        )
    )
    db.commit()
    db.refresh(pkg)
    return pkg, True


def build_packages_for_job(
    db: Session,
    job_id: int,
    *,
    force_new_version: bool = False,
    key_provider: KeyProvider | None = None,
    storage: PackageStorage | None = None,
) -> dict[str, Any]:
    """
    Bulk-encrypt all papers in a generation job (e.g., all 500 centres) with safe
    idempotency and batched PostgreSQL persistence.
    """
    t0 = time.perf_counter()
    kp = key_provider or get_key_provider()
    store = storage or get_package_storage()

    paper_rows = db.execute(
        select(Paper, Exam, Centre)
        .join(Exam, Paper.exam_id == Exam.id)
        .join(Centre, Paper.centre_id == Centre.id)
        .where(Paper.job_id == job_id)
        .order_by(Centre.code.asc(), Paper.id.asc())
    ).all()

    if not paper_rows:
        raise PackageBuildError(f"No papers found for generation job #{job_id}.")

    paper_ids = [p.id for p, _, _ in paper_rows]

    # Inspect latest package version per paper for safe retry / versioning
    existing_latest: dict[int, EncryptedPackage] = {}
    existing_pkgs = db.scalars(
        select(EncryptedPackage)
        .where(EncryptedPackage.paper_id.in_(paper_ids))
        .order_by(EncryptedPackage.paper_id.asc(), EncryptedPackage.package_version.desc())
    ).all()
    for ep in existing_pkgs:
        if ep.paper_id not in existing_latest:
            existing_latest[ep.paper_id] = ep

    to_create: list[tuple[Paper, Exam, Centre, int]] = []
    reused_logs: list[dict[str, Any]] = []

    for paper, exam, centre in paper_rows:
        existing = existing_latest.get(paper.id)
        if existing is not None and not force_new_version and existing.encryption_status == "encrypted":
            reused_logs.append(
                {
                    "package_id": existing.id,
                    "paper_id": paper.id,
                    "exam_id": exam.id,
                    "centre_id": centre.id,
                    "event_type": "package_reused",
                    "outcome": "success",
                    "details": {
                        "package_code": existing.package_code,
                        "version": existing.package_version,
                    },
                }
            )
        else:
            next_v = (existing.package_version + 1) if existing else 1
            to_create.append((paper, exam, centre, next_v))

    created_count = 0
    if to_create:
        create_paper_ids = [p.id for p, _, _, _ in to_create]
        all_pq_rows = db.execute(
            select(PaperQuestion, Question, Topic)
            .join(Question, PaperQuestion.question_id == Question.id)
            .join(Topic, Question.topic_id == Topic.id)
            .where(PaperQuestion.paper_id.in_(create_paper_ids))
            .order_by(PaperQuestion.paper_id.asc(), PaperQuestion.position.asc())
        ).all()

        items_by_paper: dict[int, list[tuple[PaperQuestion, Question, Topic]]] = defaultdict(list)
        for pq, q, t in all_pq_rows:
            items_by_paper[pq.paper_id].append((pq, q, t))

        pkg_rows_to_insert: list[dict[str, Any]] = []
        for paper, exam, centre, next_v in to_create:
            pkg_dict = _encrypt_and_store_single_paper(
                paper=paper,
                exam=exam,
                centre=centre,
                items=items_by_paper[paper.id],
                package_version=next_v,
                key_provider=kp,
                storage=store,
            )
            pkg_rows_to_insert.append(pkg_dict)

        inserted_ids = list(
            db.scalars(insert(EncryptedPackage).returning(EncryptedPackage.id), pkg_rows_to_insert).all()
        )
        created_count = len(inserted_ids)

        audit_rows = [
            {
                "package_id": pkg_id,
                "paper_id": row["paper_id"],
                "exam_id": row["exam_id"],
                "centre_id": row["centre_id"],
                "event_type": "package_created",
                "outcome": "success",
                "details": {
                    "package_code": row["package_code"],
                    "version": row["package_version"],
                    "signing_key_id": row["signing_key_id"],
                    "package_hash": row["package_hash"],
                },
            }
            for pkg_id, row in zip(inserted_ids, pkg_rows_to_insert)
        ]
        for start in range(0, len(audit_rows), 1000):
            db.execute(insert(PackageAuditLog).values(audit_rows[start : start + 1000]))

        from app.services.lockdown_service import ensure_paper_version_record

        papers_by_id = {paper.id: paper for paper, _, _, _ in to_create}
        for pkg_id, row in zip(inserted_ids, pkg_rows_to_insert):
            p_obj = papers_by_id.get(row["paper_id"])
            pkg_obj = db.get(EncryptedPackage, pkg_id)
            if p_obj is not None and pkg_obj is not None:
                ensure_paper_version_record(
                    db,
                    p_obj,
                    package=pkg_obj,
                    target_status="encrypted",
                    version_number=pkg_obj.package_version,
                )

    if reused_logs:
        for start in range(0, len(reused_logs), 1000):
            db.execute(insert(PackageAuditLog).values(reused_logs[start : start + 1000]))

    db.commit()
    duration_ms = int((time.perf_counter() - t0) * 1000)

    return {
        "job_id": job_id,
        "total_papers": len(paper_rows),
        "created_count": created_count,
        "reused_count": len(reused_logs),
        "duration_ms": duration_ms,
    }


def verify_package_by_id(
    db: Session,
    package_id: int,
    *,
    key_provider: KeyProvider | None = None,
    storage: PackageStorage | None = None,
):
    kp = key_provider or get_key_provider()
    store = storage or get_package_storage()

    pkg = db.get(EncryptedPackage, package_id)
    if pkg is None:
        raise PackageBuildError(f"Encrypted package {package_id} not found.")

    try:
        raw_bytes = store.get_package(pkg.storage_key)
    except PackageStorageError as exc:
        now = datetime.now(timezone.utc)
        pkg.integrity_status = "failed"
        pkg.last_verified_at = now
        db.add(
            PackageAuditLog(
                package_id=pkg.id,
                paper_id=pkg.paper_id,
                exam_id=pkg.exam_id,
                centre_id=pkg.centre_id,
                event_type="integrity_failed",
                outcome="failure",
                details={"reason": str(exc)},
            )
        )
        db.commit()
        raise PackageBuildError(str(exc)) from exc

    _, pub_key = kp.get_public_verification_key(pkg.signing_key_id)
    result = verify_stored_package(pkg, raw_bytes, pub_key)

    now = datetime.now(timezone.utc)
    pkg.signature_status = "verified" if result.signature_valid else "invalid"
    pkg.integrity_status = "verified" if result.is_valid else "failed"
    pkg.last_verified_at = now

    event_type = (
        "integrity_verified"
        if result.is_valid
        else ("signature_failed" if not result.signature_valid else "integrity_failed")
    )
    db.add(
        PackageAuditLog(
            package_id=pkg.id,
            paper_id=pkg.paper_id,
            exam_id=pkg.exam_id,
            centre_id=pkg.centre_id,
            event_type=event_type,
            outcome="success" if result.is_valid else "failure",
            details={
                "package_code": pkg.package_code,
                "signature_valid": result.signature_valid,
                "metadata_bound_valid": result.metadata_bound_valid,
                "questions_hash_valid": result.questions_hash_valid,
                "answer_key_hash_valid": result.answer_key_hash_valid,
                "package_hash_valid": result.package_hash_valid,
                "failure_reasons": result.failure_reasons,
            },
        )
    )
    db.commit()
    db.refresh(pkg)
    return result, pkg


def verify_all_packages_for_job(
    db: Session,
    job_id: int,
    *,
    key_provider: KeyProvider | None = None,
    storage: PackageStorage | None = None,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    kp = key_provider or get_key_provider()
    store = storage or get_package_storage()

    pkgs = db.scalars(
        select(EncryptedPackage)
        .join(Paper, EncryptedPackage.paper_id == Paper.id)
        .where(Paper.job_id == job_id)
        .order_by(EncryptedPackage.id.asc())
    ).all()

    # Keep only latest version per paper
    latest_by_paper: dict[int, EncryptedPackage] = {}
    for p in pkgs:
        if p.paper_id not in latest_by_paper or p.package_version > latest_by_paper[p.paper_id].package_version:
            latest_by_paper[p.paper_id] = p

    verified_count = 0
    failed_count = 0
    failed_packages: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc)
    audit_rows: list[dict[str, Any]] = []

    for pkg in latest_by_paper.values():
        _, pub_key = kp.get_public_verification_key(pkg.signing_key_id)
        try:
            raw_bytes = store.get_package(pkg.storage_key)
            res = verify_stored_package(pkg, raw_bytes, pub_key)
        except Exception as exc:
            pkg.integrity_status = "failed"
            pkg.last_verified_at = now
            failed_count += 1
            failed_packages.append({"package_code": pkg.package_code, "reasons": [str(exc)]})
            audit_rows.append(
                {
                    "package_id": pkg.id,
                    "paper_id": pkg.paper_id,
                    "exam_id": pkg.exam_id,
                    "centre_id": pkg.centre_id,
                    "event_type": "integrity_failed",
                    "outcome": "failure",
                    "details": {"reasons": [str(exc)]},
                }
            )
            continue

        pkg.signature_status = "verified" if res.signature_valid else "invalid"
        pkg.integrity_status = "verified" if res.is_valid else "failed"
        pkg.last_verified_at = now
        if res.is_valid:
            verified_count += 1
        else:
            failed_count += 1
            failed_packages.append({"package_code": pkg.package_code, "reasons": res.failure_reasons})

        audit_rows.append(
            {
                "package_id": pkg.id,
                "paper_id": pkg.paper_id,
                "exam_id": pkg.exam_id,
                "centre_id": pkg.centre_id,
                "event_type": "integrity_verified" if res.is_valid else "integrity_failed",
                "outcome": "success" if res.is_valid else "failure",
                "details": {
                    "package_code": pkg.package_code,
                    "failure_reasons": res.failure_reasons,
                },
            }
        )

    if audit_rows:
        for start in range(0, len(audit_rows), 1000):
            db.execute(insert(PackageAuditLog).values(audit_rows[start : start + 1000]))

    db.commit()
    return {
        "job_id": job_id,
        "total_verified_checked": len(latest_by_paper),
        "verified_count": verified_count,
        "failed_count": failed_count,
        "failed_packages": failed_packages,
        "duration_ms": int((time.perf_counter() - t0) * 1000),
    }


def _internal_decrypt_package_for_testing(
    *,
    raw_package_bytes: bytes,
    exam_id: int,
    centre: Centre,
    paper_id: int,
    key_provider: KeyProvider | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    PRIVATE INTERNAL TESTING UTILITY ONLY — NOT EXPOSED VIA ANY HTTP ROUTE.
    Verifies Ed25519 manifest signature first, derives the centre-specific HKDF key,
    and decrypts both questions and answer-key payloads with strict AAD + GCM tag verification.
    """
    kp = key_provider or get_key_provider()
    envelope = json.loads(raw_package_bytes.decode("utf-8"))
    manifest = envelope["manifest"]
    sig_b64 = envelope["manifest_signature_b64"]

    _, pub_key = kp.get_public_verification_key(manifest["signing_key_id"])
    from app.services.manifest import ManifestVerificationError, verify_manifest_signature

    if not verify_manifest_signature(manifest, sig_b64, pub_key):
        raise ManifestVerificationError("Invalid Ed25519 manifest signature.")

    cred_hash = compute_centre_credential_hash(centre)
    centre_key = kp.derive_centre_encryption_key(
        exam_id=exam_id,
        centre_id=centre.id,
        centre_credential_hash=cred_hash,
        key_version=1,
    )

    enc_q = EncryptedPayload.from_wire_dict(envelope["encrypted_questions"])
    enc_ak = EncryptedPayload.from_wire_dict(envelope["encrypted_answer_key"])

    aad_q = build_aad(exam_id, centre.id, paper_id, manifest["manifest_version"], "questions")
    aad_ak = build_aad(exam_id, centre.id, paper_id, manifest["manifest_version"], "answer_key")

    q_plain = decrypt_aes_gcm(centre_key, enc_q.nonce, enc_q.ciphertext, enc_q.tag, aad_q)
    ak_plain = decrypt_aes_gcm(centre_key, enc_ak.nonce, enc_ak.ciphertext, enc_ak.tag, aad_ak)

    return json.loads(q_plain.decode("utf-8")), json.loads(ak_plain.decode("utf-8"))
