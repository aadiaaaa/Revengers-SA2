"""FastAPI router for Stage 2: Provable Paper Traceability & Leak Matching."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_role
from app.database import get_db
from app.models import Exam, LeakMatchReport, PaperManifestCommit
from app.services.paper_traceability import (
    commit_paper_manifests,
    compute_exam_overlap_analysis,
    get_manifest_inclusion_proof,
    match_leaked_questions,
)

router = APIRouter(prefix="/api/traceability", tags=["paper-traceability"])


def _actor(ctx: AuthContext) -> str:
    return ctx.user.username if ctx.user is not None else "admin_custodian"


class CommitManifestsIn(BaseModel):
    job_id: int | None = None


class MatchLeakIn(BaseModel):
    texts: list[str] = Field(default_factory=list)
    question_ids: list[int] = Field(default_factory=list)
    commit_id: int | None = None


@router.get("/exams")
def list_traceable_exams(
    _ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = list(db.scalars(select(Exam).order_by(Exam.id.asc())).all())
    return [
        {
            "id": ex.id,
            "code": ex.code,
            "title": ex.title,
            "total_questions": ex.total_questions,
            "max_allowed_overlap": ex.max_allowed_overlap,
            "active_job_id": ex.active_job_id,
        }
        for ex in rows
    ]


@router.get("/exams/{exam_id}/overlap-stats")
def get_exam_overlap_stats(
    exam_id: int,
    job_id: int | None = Query(default=None),
    _ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> dict:
    return compute_exam_overlap_analysis(db, exam_id=exam_id, job_id=job_id)


@router.post("/exams/{exam_id}/commit-manifests")
def commit_exam_manifests_endpoint(
    exam_id: int,
    payload: CommitManifestsIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> dict:
    commit = commit_paper_manifests(
        db,
        exam_id=exam_id,
        job_id=payload.job_id,
        committed_by=_actor(ctx),
    )
    return {
        "id": commit.id,
        "commit_code": commit.commit_code,
        "exam_id": commit.exam_id,
        "job_id": commit.job_id,
        "commit_version": commit.commit_version,
        "merkle_root": commit.merkle_root,
        "leaf_count": commit.leaf_count,
        "max_pairwise_overlap": commit.max_pairwise_overlap,
        "mean_pairwise_overlap": commit.mean_pairwise_overlap,
        "signing_key_id": commit.signing_key_id,
        "external_anchor_ref": commit.external_anchor_ref,
        "committed_by": commit.committed_by,
        "created_at": commit.created_at.isoformat(),
    }


@router.get("/exams/{exam_id}/manifests")
def list_exam_manifest_commits(
    exam_id: int,
    _ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = list(
        db.scalars(
            select(PaperManifestCommit)
            .where(PaperManifestCommit.exam_id == exam_id)
            .order_by(PaperManifestCommit.commit_version.desc())
        ).all()
    )
    return [
        {
            "id": r.id,
            "commit_code": r.commit_code,
            "exam_id": r.exam_id,
            "job_id": r.job_id,
            "commit_version": r.commit_version,
            "merkle_root": r.merkle_root,
            "leaf_count": r.leaf_count,
            "max_pairwise_overlap": r.max_pairwise_overlap,
            "mean_pairwise_overlap": r.mean_pairwise_overlap,
            "signing_key_id": r.signing_key_id,
            "committed_by": r.committed_by,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/manifests/{commit_id}/proof/{centre_id}")
def verify_manifest_inclusion_proof_endpoint(
    commit_id: int,
    centre_id: int,
    _ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> dict:
    return get_manifest_inclusion_proof(db, commit_id=commit_id, centre_id=centre_id)


@router.post("/exams/{exam_id}/match-leak")
def match_leak_text_endpoint(
    exam_id: int,
    payload: MatchLeakIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> dict:
    if not payload.texts and not payload.question_ids:
        raise HTTPException(status_code=422, detail="Supply leaked question texts or question_ids.")
    return match_leaked_questions(
        db,
        exam_id=exam_id,
        leaked_texts=payload.texts,
        question_ids=payload.question_ids,
        commit_id=payload.commit_id,
        actor_username=_actor(ctx),
    )


@router.post("/exams/{exam_id}/match-leak-upload")
async def match_leak_upload_endpoint(
    exam_id: int,
    file: UploadFile = File(...),
    commit_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> dict:
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=422, detail="Uploaded leak artifact is empty.")
    return match_leaked_questions(
        db,
        exam_id=exam_id,
        file_bytes=raw,
        filename=file.filename,
        commit_id=commit_id,
        actor_username=_actor(ctx),
    )


@router.get("/exams/{exam_id}/reports")
def list_leak_match_reports(
    exam_id: int,
    limit: int = Query(default=25, ge=1, le=100),
    _ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = list(
        db.scalars(
            select(LeakMatchReport)
            .where(LeakMatchReport.exam_id == exam_id)
            .order_by(LeakMatchReport.created_at.desc())
            .limit(limit)
        ).all()
    )
    return [
        {
            "id": r.id,
            "report_code": r.report_code,
            "exam_id": r.exam_id,
            "commit_id": r.commit_id,
            "input_mode": r.input_mode,
            "raw_input_sha256": r.raw_input_sha256,
            "extracted_question_count": r.extracted_question_count,
            "matched_question_ids": r.matched_question_ids_json,
            "attribution_status": r.attribution_status,
            "merkle_proof_verified": r.merkle_proof_verified,
            "ranked_candidates": r.ranked_candidates_json,
            "created_by_username": r.created_by_username,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
