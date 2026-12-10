"""Stage 2: Provable Paper Traceability — Pairwise Overlap Audit, Pre-Exam Manifest Merkle Commits & Leak Matching."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
from pathlib import Path
import re
from typing import Any
import uuid

import numpy as np
from cryptography.exceptions import InvalidSignature
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import _restrict_file_permissions, settings
from app.models import (
    Centre,
    EncryptedPackage,
    Exam,
    GenerationJob,
    LeakMatchReport,
    Paper,
    PaperManifestCommit,
    PaperManifestLeaf,
    PaperQuestion,
    Question,
)
from app.services.integrity import canonical_json_bytes, sha256_hex
from app.services.key_manager import KeyProvider, get_key_provider
from app.services.merkle_tree import BinaryMerkleTree, hash_internal_node
from app.services.rbac_service import record_audit_log

MANIFEST_LEAF_DOMAIN = b"GHOST-MANIFEST-V1\x00"
MANIFEST_COMMIT_DOMAIN = b"GHOST-MANIFEST-COMMIT-V1\x00"


def _normalize_text(text: str) -> str:
    lowered = text.lower()
    cleaned = re.sub(r"[^a-z0-9\s]", " ", lowered)
    return re.sub(r"\s+", " ", cleaned).strip()


def _tokenize(norm_text: str) -> set[str]:
    return {tok for tok in norm_text.split(" ") if len(tok) >= 2}


def compute_manifest_leaf_hash(record: dict[str, Any]) -> str:
    ordered = {
        "exam_id": int(record["exam_id"]),
        "job_id": int(record["job_id"]),
        "centre_id": int(record["centre_id"]),
        "paper_id": int(record["paper_id"]),
        "paper_version": int(record["paper_version"]),
        "ordered_question_ids": [int(x) for x in record["ordered_question_ids"]],
        "question_set_hash": str(record["question_set_hash"]).lower(),
        "package_hash": str(record.get("package_hash") or "").lower(),
        "commit_version": int(record["commit_version"]),
    }
    return hashlib.sha256(MANIFEST_LEAF_DOMAIN + canonical_json_bytes(ordered)).hexdigest()


def _manifest_archive_dir(base_dir: str | Path | None = None) -> Path:
    root = Path(base_dir or settings.commitment_archive_dir) / "manifests"
    root.mkdir(parents=True, exist_ok=True)
    _restrict_file_permissions(root)
    return root


def _resolve_exam_and_papers(
    db: Session,
    *,
    exam_id: int,
    job_id: int | None = None,
) -> tuple[Exam, GenerationJob, list[tuple[Paper, Centre]]]:
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail=f"Exam #{exam_id} not found.")

    target_job_id = job_id or exam.active_job_id
    if target_job_id is not None:
        job = db.get(GenerationJob, target_job_id)
    else:
        job = db.scalar(
            select(GenerationJob)
            .where(GenerationJob.exam_id == exam.id, GenerationJob.status == "completed")
            .order_by(GenerationJob.id.desc())
            .limit(1)
        )
    if job is None:
        raise HTTPException(status_code=404, detail=f"Exam {exam.code} has no completed generation job.")

    rows = list(
        db.execute(
            select(Paper, Centre)
            .join(Centre, Paper.centre_id == Centre.id)
            .where(Paper.exam_id == exam.id, Paper.job_id == job.id)
            .order_by(Centre.id.asc(), Paper.id.asc())
        ).all()
    )
    if not rows:
        raise HTTPException(status_code=404, detail=f"No generated papers found for exam #{exam.id} job #{job.id}.")
    return exam, job, rows


def _load_paper_question_lists(
    db: Session,
    paper_ids: list[int],
) -> dict[int, list[int]]:
    if not paper_ids:
        return {}
    links = db.execute(
        select(PaperQuestion.paper_id, PaperQuestion.question_id)
        .where(PaperQuestion.paper_id.in_(paper_ids))
        .order_by(PaperQuestion.paper_id.asc(), PaperQuestion.position.asc())
    ).all()
    mapping: dict[int, list[int]] = {pid: [] for pid in paper_ids}
    for pid, qid in links:
        mapping[int(pid)].append(int(qid))
    return mapping


def compute_exam_overlap_analysis(
    db: Session,
    *,
    exam_id: int,
    job_id: int | None = None,
) -> dict[str, Any]:
    """
    Measure ACTUAL empirical pairwise overlap across all persisted papers for an exam/job.
    Computes min/max/mean/median/p95, exact histogram, theoretical unique-attribution
    threshold (max_overlap + 1), and empirical subset ambiguity analysis without fabrication.
    """
    exam, job, rows = _resolve_exam_and_papers(db, exam_id=exam_id, job_id=job_id)
    paper_ids = [p.id for p, _ in rows]
    pq_map = _load_paper_question_lists(db, paper_ids)

    all_qids = sorted({qid for qlist in pq_map.values() for qid in qlist})
    qid_to_col = {qid: idx for idx, qid in enumerate(all_qids)}
    n_p = len(rows)
    n_q = max(1, len(all_qids))

    mat = np.zeros((n_p, n_q), dtype=np.float32)
    for r_idx, (paper, _) in enumerate(rows):
        for qid in pq_map.get(paper.id, []):
            mat[r_idx, qid_to_col[qid]] = 1.0

    ov_mat = (mat @ mat.T).astype(np.int32)
    if n_p > 1:
        tri_r, tri_c = np.triu_indices(n_p, k=1)
        pair_vals = ov_mat[tri_r, tri_c]
        min_ov = int(pair_vals.min())
        max_ov = int(pair_vals.max())
        mean_ov = float(pair_vals.mean())
        median_ov = float(np.median(pair_vals))
        p95_ov = float(np.percentile(pair_vals, 95))
        std_ov = float(pair_vals.std())

        hist_counts = np.bincount(pair_vals, minlength=max_ov + 1)
        histogram = [
            {"shared_questions": int(v), "pair_count": int(cnt)}
            for v, cnt in enumerate(hist_counts)
            if cnt > 0
        ]

        top_k = min(15, len(pair_vals))
        top_idx = np.argpartition(pair_vals, -top_k)[-top_k:]
        top_idx = top_idx[np.argsort(-pair_vals[top_idx])]
        top_pairs = [
            {
                "paper_a_id": rows[int(tri_r[idx])][0].id,
                "paper_a_code": rows[int(tri_r[idx])][0].paper_code,
                "centre_a_code": rows[int(tri_r[idx])][1].code,
                "paper_b_id": rows[int(tri_c[idx])][0].id,
                "paper_b_code": rows[int(tri_c[idx])][0].paper_code,
                "centre_b_code": rows[int(tri_c[idx])][1].code,
                "shared_questions": int(pair_vals[idx]),
                "overlap_pct": round((int(pair_vals[idx]) / max(1, exam.total_questions)) * 100.0, 2),
            }
            for idx in top_idx
        ]
    else:
        min_ov = max_ov = 0
        mean_ov = median_ov = p95_ov = std_ov = 0.0
        histogram = []
        top_pairs = []

    unique_pairs_exceeding_half = sum(1 for item in histogram if item["shared_questions"] >= max(1, exam.total_questions // 2))
    latest_commit = db.scalar(
        select(PaperManifestCommit)
        .where(PaperManifestCommit.exam_id == exam.id, PaperManifestCommit.job_id == job.id)
        .order_by(PaperManifestCommit.commit_version.desc())
        .limit(1)
    )

    return {
        "exam_id": exam.id,
        "exam_code": exam.code,
        "job_id": job.id,
        "paper_count": n_p,
        "questions_per_paper": exam.total_questions,
        "configured_max_allowed_overlap": job.max_allowed_overlap if job.max_allowed_overlap is not None else exam.max_allowed_overlap,
        "total_pairs": int(n_p * (n_p - 1) // 2),
        "min_overlap": min_ov,
        "max_overlap": max_ov,
        "mean_overlap": round(mean_ov, 3),
        "median_overlap": round(median_ov, 2),
        "p95_overlap": round(p95_ov, 2),
        "std_overlap": round(std_ov, 3),
        "max_overlap_pct": round((max_ov / max(1, exam.total_questions)) * 100.0, 2),
        "mean_overlap_pct": round((mean_ov / max(1, exam.total_questions)) * 100.0, 2),
        "histogram": histogram,
        "top_pairs": top_pairs,
        "provable_uniqueness_k": max_ov + 1 if n_p > 1 else 1,
        "all_full_papers_unique": len({tuple(sorted(v)) for v in pq_map.values()}) == n_p,
        "high_overlap_pairs_count": unique_pairs_exceeding_half,
        "has_pre_exam_manifest_commit": latest_commit is not None,
        "latest_commit_id": latest_commit.id if latest_commit else None,
        "latest_commit_code": latest_commit.commit_code if latest_commit else None,
        "latest_merkle_root": latest_commit.merkle_root if latest_commit else None,
    }


def commit_paper_manifests(
    db: Session,
    *,
    exam_id: int,
    job_id: int | None = None,
    committed_by: str = "system-custodian",
    key_provider: KeyProvider | None = None,
    archive_dir: str | Path | None = None,
) -> PaperManifestCommit:
    """
    Build deterministic manifest leaves over ordered question IDs + hashes for every
    generated centre paper, commit a binary Merkle root BEFORE exam start, sign it with
    Ed25519, and write an external tamper-evident commitment anchor outside PostgreSQL.
    """
    exam, job, rows = _resolve_exam_and_papers(db, exam_id=exam_id, job_id=job_id)
    overlap_stats = compute_exam_overlap_analysis(db, exam_id=exam.id, job_id=job.id)
    paper_ids = [p.id for p, _ in rows]
    pq_map = _load_paper_question_lists(db, paper_ids)

    # Map latest encrypted package hash per paper where available
    pkg_rows = list(
        db.scalars(
            select(EncryptedPackage)
            .where(EncryptedPackage.paper_id.in_(paper_ids))
            .order_by(EncryptedPackage.package_version.desc())
        ).all()
    )
    pkg_by_paper: dict[int, str] = {}
    for pk in pkg_rows:
        if pk.paper_id not in pkg_by_paper:
            pkg_by_paper[pk.paper_id] = pk.package_hash

    last_ver = int(
        db.scalar(
            select(PaperManifestCommit.commit_version)
            .where(PaperManifestCommit.exam_id == exam.id)
            .order_by(PaperManifestCommit.commit_version.desc())
            .limit(1)
        )
        or 0
    )
    next_ver = last_ver + 1

    leaf_records: list[dict[str, Any]] = []
    leaf_hashes: list[str] = []
    for idx, (paper, centre) in enumerate(rows):
        q_ids = pq_map.get(paper.id, [])
        pkg_hash = pkg_by_paper.get(paper.id)
        rec = {
            "exam_id": exam.id,
            "job_id": job.id,
            "centre_id": centre.id,
            "centre_code": centre.code,
            "paper_id": paper.id,
            "paper_code": paper.paper_code,
            "paper_version": paper.current_version or 1,
            "ordered_question_ids": q_ids,
            "question_set_hash": paper.question_set_hash,
            "package_hash": pkg_hash,
            "commit_version": next_ver,
        }
        l_hash = compute_manifest_leaf_hash(rec)
        leaf_records.append(rec)
        leaf_hashes.append(l_hash)

    tree = BinaryMerkleTree(leaf_hashes)
    kp = key_provider or get_key_provider()
    signing_key_id, reg_priv = kp.get_registry_signing_key()
    _, reg_pub_pem = kp.get_registry_public_key_pem()

    now = datetime.now(timezone.utc)
    commit_code = f"PMAN-{exam.code}-V{next_ver:02d}-{uuid.uuid4().hex[:6].upper()}"
    commitment_payload = {
        "commit_code": commit_code,
        "exam_id": exam.id,
        "job_id": job.id,
        "commit_version": next_ver,
        "merkle_root": tree.root,
        "leaf_count": len(leaf_records),
        "max_pairwise_overlap": overlap_stats["max_overlap"],
        "mean_pairwise_overlap": overlap_stats["mean_overlap"],
        "signing_key_id": signing_key_id,
        "committed_by": committed_by,
        "committed_at": now.isoformat(),
    }
    sig_b64 = base64.b64encode(
        reg_priv.sign(MANIFEST_COMMIT_DOMAIN + canonical_json_bytes(commitment_payload))
    ).decode("ascii")

    arch_dir = _manifest_archive_dir(archive_dir)
    anchor_file = arch_dir / f"{commit_code}.json"
    anchor_file.write_text(
        json.dumps(
            {
                "format": "GHOST-MANIFEST-COMMITMENT-V1",
                "commitment": commitment_payload,
                "signature_b64": sig_b64,
                "signing_public_key_pem": reg_pub_pem,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    _restrict_file_permissions(anchor_file)

    commit_row = PaperManifestCommit(
        commit_code=commit_code,
        exam_id=exam.id,
        job_id=job.id,
        commit_version=next_ver,
        merkle_root=tree.root,
        leaf_count=len(leaf_records),
        max_pairwise_overlap=overlap_stats["max_overlap"],
        mean_pairwise_overlap=overlap_stats["mean_overlap"],
        signing_key_id=signing_key_id,
        signature_b64=sig_b64,
        external_anchor_ref=str(anchor_file),
        committed_by=committed_by,
        created_at=now,
    )
    db.add(commit_row)
    db.flush()

    for idx, (rec, l_hash) in enumerate(zip(leaf_records, leaf_hashes)):
        db.add(
            PaperManifestLeaf(
                commit_id=commit_row.id,
                paper_id=rec["paper_id"],
                paper_version=rec["paper_version"],
                centre_id=rec["centre_id"],
                leaf_index=idx,
                leaf_hash=l_hash,
                question_set_hash=rec["question_set_hash"],
                package_hash=rec["package_hash"],
                ordered_question_ids_json=rec["ordered_question_ids"],
                manifest_record_json=rec,
            )
        )

    record_audit_log(
        db,
        action="paper_manifests_committed",
        resource_type="paper_manifest_commit",
        resource_id=commit_code,
        actor_username=committed_by,
        actor_role="SUPER_ADMIN",
        outcome="success",
        details={
            "exam_id": exam.id,
            "job_id": job.id,
            "commit_version": next_ver,
            "merkle_root": tree.root,
            "leaf_count": len(leaf_records),
            "max_pairwise_overlap": overlap_stats["max_overlap"],
        },
    )
    db.commit()
    db.refresh(commit_row)
    return commit_row


def get_manifest_inclusion_proof(
    db: Session,
    *,
    commit_id: int,
    centre_id: int,
    key_provider: KeyProvider | None = None,
) -> dict[str, Any]:
    commit = db.get(PaperManifestCommit, commit_id)
    if commit is None:
        raise HTTPException(status_code=404, detail="Manifest commitment not found.")

    leaves = list(
        db.scalars(
            select(PaperManifestLeaf)
            .where(PaperManifestLeaf.commit_id == commit.id)
            .order_by(PaperManifestLeaf.leaf_index.asc())
        ).all()
    )
    target = next((lf for lf in leaves if lf.centre_id == centre_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail=f"Centre #{centre_id} not found in manifest commit {commit.commit_code}.")

    leaf_hashes = [lf.leaf_hash for lf in leaves]
    tree = BinaryMerkleTree(leaf_hashes)
    siblings = tree.get_proof_steps(target.leaf_index)

    # Recompute leaf hash & Merkle root from record + siblings independently
    recomputed_leaf = compute_manifest_leaf_hash(target.manifest_record_json)
    curr = recomputed_leaf
    for sib in siblings:
        if sib["position"] == "left":
            curr = hash_internal_node(sib["hash"], curr)
        else:
            curr = hash_internal_node(curr, sib["hash"])
    root_verified = hmac.compare_digest(curr, commit.merkle_root) and hmac.compare_digest(tree.root, commit.merkle_root)

    # Verify Ed25519 signature against external commitment archive file
    sig_verified = False
    anchor_exists = False
    anchor_path = Path(commit.external_anchor_ref)
    if anchor_path.exists():
        anchor_exists = True
        anchor_json = json.loads(anchor_path.read_text(encoding="utf-8"))
        from cryptography.hazmat.primitives import serialization as crypto_ser

        pub_obj = crypto_ser.load_pem_public_key(anchor_json["signing_public_key_pem"].encode("utf-8"))
        try:
            pub_obj.verify(
                base64.b64decode(anchor_json["signature_b64"]),
                MANIFEST_COMMIT_DOMAIN + canonical_json_bytes(anchor_json["commitment"]),
            )
            sig_verified = anchor_json["commitment"]["merkle_root"] == commit.merkle_root
        except (InvalidSignature, Exception):
            sig_verified = False

    return {
        "commit_id": commit.id,
        "commit_code": commit.commit_code,
        "commit_version": commit.commit_version,
        "exam_id": commit.exam_id,
        "centre_id": centre_id,
        "paper_id": target.paper_id,
        "leaf_index": target.leaf_index,
        "leaf_hash": target.leaf_hash,
        "recomputed_leaf_hash": recomputed_leaf,
        "merkle_root": commit.merkle_root,
        "siblings": siblings,
        "inclusion_verified": root_verified,
        "external_anchor_exists": anchor_exists,
        "external_signature_verified": sig_verified,
        "manifest_record": target.manifest_record_json,
    }


def _extract_ocr_or_text_lines(file_bytes: bytes, filename: str | None) -> tuple[list[str], str]:
    """Extract normalized lines from UTF-8 text OR image upload via optional Tesseract OCR."""
    ext = (Path(filename or "").suffix or "").lower()
    if ext in (".txt", ".csv", ".md", ".json"):
        text = file_bytes.decode("utf-8", errors="ignore")
        lines = [ln.strip() for ln in re.split(r"[\r\n]+", text) if len(ln.strip()) >= 8]
        return lines, "utf8_text_parse"

    # Attempt PIL + pytesseract OCR if image uploaded
    try:
        import io
        from PIL import Image  # type: ignore
        import pytesseract  # type: ignore

        img = Image.open(io.BytesIO(file_bytes))
        ocr_text = pytesseract.image_to_string(img)
        lines = [ln.strip() for ln in re.split(r"[\r\n]+", ocr_text) if len(ln.strip()) >= 8]
        return lines, "tesseract_ocr"
    except Exception:
        # Honest fallback: check if image bytes contain embedded ASCII question fragments
        decoded = file_bytes.decode("utf-8", errors="ignore")
        lines = [ln.strip() for ln in re.split(r"[\r\n]+", decoded) if len(ln.strip()) >= 10]
        return lines, "raw_byte_text_fallback_ocr_unavailable"


def match_leaked_questions(
    db: Session,
    *,
    exam_id: int,
    leaked_texts: list[str] | None = None,
    question_ids: list[int] | None = None,
    file_bytes: bytes | None = None,
    filename: str | None = None,
    commit_id: int | None = None,
    actor_username: str = "custodian-admin",
) -> dict[str, Any]:
    """
    Match leaked question excerpts / files / question IDs against committed or persisted
    centre manifests and rank candidate centres with explicit matching vs contradictory IDs.
    """
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail=f"Exam #{exam_id} not found.")

    extracted_snippets: list[str] = [s.strip() for s in (leaked_texts or []) if s and s.strip()]
    input_mode = "question_ids" if (question_ids and not extracted_snippets and file_bytes is None) else "text"
    extraction_method = "direct_input"
    if file_bytes is not None:
        input_mode = "file"
        file_lines, extraction_method = _extract_ocr_or_text_lines(file_bytes, filename)
        extracted_snippets.extend(file_lines)

    raw_digest_source = (
        file_bytes
        if file_bytes is not None
        else canonical_json_bytes({"texts": extracted_snippets, "question_ids": sorted(question_ids or [])})
    )
    raw_sha = sha256_hex(raw_digest_source)

    # Resolve target manifests (prefer pre-committed PaperManifestCommit if available)
    commit: PaperManifestCommit | None = None
    if commit_id is not None:
        commit = db.get(PaperManifestCommit, commit_id)
    else:
        commit = db.scalar(
            select(PaperManifestCommit)
            .where(PaperManifestCommit.exam_id == exam.id)
            .order_by(PaperManifestCommit.commit_version.desc())
            .limit(1)
        )

    centre_manifests: list[dict[str, Any]] = []
    if commit is not None:
        leaves = list(
            db.scalars(
                select(PaperManifestLeaf)
                .where(PaperManifestLeaf.commit_id == commit.id)
                .order_by(PaperManifestLeaf.centre_id.asc())
            ).all()
        )
        ctrs = {c.id: c for c in db.scalars(select(Centre).where(Centre.id.in_([lf.centre_id for lf in leaves]))).all()}
        for lf in leaves:
            c = ctrs.get(lf.centre_id)
            centre_manifests.append(
                {
                    "centre_id": lf.centre_id,
                    "centre_code": c.code if c else f"CTR-{lf.centre_id}",
                    "centre_name": c.name if c else "",
                    "paper_id": lf.paper_id,
                    "paper_code": (lf.manifest_record_json or {}).get("paper_code", f"PAPER-{lf.paper_id}"),
                    "paper_version": lf.paper_version,
                    "question_ids": set(int(x) for x in (lf.ordered_question_ids_json or [])),
                    "leaf_hash": lf.leaf_hash,
                }
            )
    else:
        _, _, rows = _resolve_exam_and_papers(db, exam_id=exam.id)
        pq_map = _load_paper_question_lists(db, [p.id for p, _ in rows])
        for p, c in rows:
            centre_manifests.append(
                {
                    "centre_id": c.id,
                    "centre_code": c.code,
                    "centre_name": c.name,
                    "paper_id": p.id,
                    "paper_code": p.paper_code,
                    "paper_version": p.current_version or 1,
                    "question_ids": set(pq_map.get(p.id, [])),
                    "leaf_hash": None,
                }
            )

    all_exam_qids = sorted({qid for m in centre_manifests for qid in m["question_ids"]})
    matched_qids: list[int] = sorted({int(qid) for qid in (question_ids or []) if int(qid) in set(all_exam_qids)})
    unmatched_snippets: list[str] = []

    if extracted_snippets and all_exam_qids:
        q_objs = list(db.scalars(select(Question).where(Question.id.in_(all_exam_qids))).all())
        norm_index = []
        for q in q_objs:
            n_stem = _normalize_text(q.stem)
            norm_index.append((q.id, q.code, n_stem, _tokenize(n_stem)))

        matched_set = set(matched_qids)
        for snippet in extracted_snippets:
            n_snip = _normalize_text(snippet)
            if len(n_snip) < 6:
                continue
            snip_toks = _tokenize(n_snip)
            best_qid: int | None = None
            best_score = 0.0
            for qid, qcode, n_stem, q_toks in norm_index:
                if qcode.lower() in snippet.lower():
                    best_qid = qid
                    best_score = 1.0
                    break
                if len(n_snip) >= 12 and (n_snip in n_stem or n_stem in n_snip):
                    best_qid = qid
                    best_score = 0.95
                    break
                if snip_toks and q_toks:
                    jacc = len(snip_toks & q_toks) / float(len(snip_toks | q_toks))
                    recall = len(snip_toks & q_toks) / float(len(snip_toks))
                    score = max(jacc, recall * 0.9 if len(snip_toks) >= 5 else jacc)
                    if score > best_score:
                        best_score = score
                        best_qid = qid
            if best_qid is not None and best_score >= 0.58:
                matched_set.add(best_qid)
            else:
                unmatched_snippets.append(snippet[:160])
        matched_qids = sorted(matched_set)

    matched_q_set = set(matched_qids)
    candidates: list[dict[str, Any]] = []
    if matched_q_set:
        for m in centre_manifests:
            overlap = sorted(matched_q_set & m["question_ids"])
            if not overlap:
                continue
            contradictions = sorted(matched_q_set - m["question_ids"])
            candidates.append(
                {
                    "centre_id": m["centre_id"],
                    "centre_code": m["centre_code"],
                    "centre_name": m["centre_name"],
                    "paper_id": m["paper_id"],
                    "paper_code": m["paper_code"],
                    "paper_version": m["paper_version"],
                    "matching_count": len(overlap),
                    "total_leaked_matched": len(matched_qids),
                    "contradiction_count": len(contradictions),
                    "consistent_subset": len(contradictions) == 0,
                    "matching_question_ids": overlap,
                    "contradictory_question_ids": contradictions,
                    "manifest_leaf_hash": m["leaf_hash"],
                }
            )
        candidates.sort(
            key=lambda x: (
                1 if x["consistent_subset"] else 0,
                x["matching_count"],
                -x["contradiction_count"],
                -x["centre_id"],
            ),
            reverse=True,
        )

    consistent_top = [c for c in candidates if c["consistent_subset"]]
    if not matched_qids:
        attr_status = "insufficient_questions"
        explanation = "No recognized exam questions could be matched from the supplied input."
    elif len(consistent_top) == 1:
        top = consistent_top[0]
        prov_k = (commit.max_pairwise_overlap + 1) if commit else None
        if prov_k is not None and top["matching_count"] >= prov_k:
            explanation = (
                f"Unique mathematical match: {top['centre_code']} ({top['paper_code']}) contains all "
                f"{top['matching_count']} leaked questions with 0 contradictions, exceeding the exam's "
                f"provable uniqueness threshold k >= {prov_k}."
            )
        else:
            explanation = (
                f"Unique empirical match across this exam's centres: only {top['centre_code']} contains "
                f"all {top['matching_count']} leaked questions with 0 contradictions."
            )
        attr_status = "unique_match"
    elif len(consistent_top) > 1:
        attr_status = "ambiguous_multiple"
        codes = ", ".join(c["centre_code"] for c in consistent_top[:6])
        explanation = (
            f"Ambiguous partial leak: {len(consistent_top)} centres ({codes}"
            f"{'...' if len(consistent_top) > 6 else ''}) contain all {len(matched_qids)} leaked questions "
            f"without contradictions. Additional distinct leaked questions are required for unique identification."
        )
    else:
        attr_status = "no_consistent_match"
        explanation = (
            "No single centre paper contains all matched questions without contradictions — possible multi-centre "
            "collusion, bank-level leak, or mixed excerpts."
        )

    merkle_verified = False
    top_proof = None
    if commit is not None and consistent_top:
        top_proof = get_manifest_inclusion_proof(db, commit_id=commit.id, centre_id=consistent_top[0]["centre_id"])
        merkle_verified = bool(top_proof["inclusion_verified"] and top_proof["external_signature_verified"])

    top_20 = candidates[:20]
    rep = LeakMatchReport(
        report_code=f"LMR-{exam.code}-{uuid.uuid4().hex[:6].upper()}",
        exam_id=exam.id,
        commit_id=commit.id if commit else None,
        input_mode=input_mode,
        raw_input_sha256=raw_sha,
        extracted_question_count=len(extracted_snippets) or len(matched_qids),
        matched_question_ids_json=matched_qids,
        unmatched_snippets_json=unmatched_snippets[:25],
        ranked_candidates_json=top_20,
        attribution_status=attr_status,
        merkle_proof_verified=merkle_verified,
        created_by_username=actor_username,
    )
    db.add(rep)
    record_audit_log(
        db,
        action="leak_traceability_match_executed",
        resource_type="leak_match_report",
        resource_id=rep.report_code,
        actor_username=actor_username,
        actor_role="INVESTIGATOR",
        outcome="success",
        details={
            "exam_id": exam.id,
            "matched_count": len(matched_qids),
            "attribution_status": attr_status,
            "consistent_candidates": len(consistent_top),
            "merkle_verified": merkle_verified,
        },
    )
    db.commit()
    db.refresh(rep)

    return {
        "report_id": rep.id,
        "report_code": rep.report_code,
        "exam_id": exam.id,
        "commit_id": commit.id if commit else None,
        "commit_code": commit.commit_code if commit else None,
        "merkle_root": commit.merkle_root if commit else None,
        "extraction_method": extraction_method,
        "input_mode": input_mode,
        "matched_question_ids": matched_qids,
        "unmatched_snippets": unmatched_snippets[:25],
        "attribution_status": attr_status,
        "explanation": explanation,
        "merkle_proof_verified": merkle_verified,
        "top_candidate_merkle_proof": top_proof,
        "consistent_candidate_count": len(consistent_top),
        "ranked_candidates": top_20,
        "created_at": rep.created_at.isoformat(),
    }
