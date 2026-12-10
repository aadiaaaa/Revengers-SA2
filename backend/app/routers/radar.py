"""FastAPI router for Stage 5: GHOST RADAR Leak Surveillance."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_role
from app.database import get_db
from app.models import RadarSighting
from app.services.ghost_radar import (
    DirectSubmissionAdapter,
    _sighting_to_dict,
    get_ocr_capability,
    ingest_radar_artifact,
    review_radar_sighting,
    scan_mock_public_channels,
)

router = APIRouter(prefix="/api/radar", tags=["ghost-radar"])


def _actor(ctx: AuthContext) -> str:
    return ctx.user.username if ctx.user is not None else "admin_custodian"


class SubmitRadarTextIn(BaseModel):
    text: str = Field(min_length=5, max_length=20000)
    source_channel: str = Field(default="direct_submission", max_length=120)
    source_url: str | None = Field(default=None, max_length=400)


class MockScanIn(BaseModel):
    inject_real_question_sample: bool = False


class ReviewRadarIn(BaseModel):
    decision: Literal["confirmed_leak", "false_positive"]
    note: str = Field(min_length=3, max_length=1000)


@router.get("/capability")
def radar_capability_endpoint(
    _ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
) -> dict:
    return get_ocr_capability()


@router.get("/exams/{exam_id}/sightings")
def list_radar_sightings(
    exam_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    _ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = list(
        db.scalars(
            select(RadarSighting)
            .where(RadarSighting.exam_id == exam_id)
            .order_by(RadarSighting.last_seen_at.desc(), RadarSighting.id.desc())
            .limit(limit)
        ).all()
    )
    return [_sighting_to_dict(r) for r in rows]


@router.post("/exams/{exam_id}/scan-mock")
def scan_mock_radar_endpoint(
    exam_id: int,
    payload: MockScanIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> list[dict]:
    return scan_mock_public_channels(
        db,
        exam_id=exam_id,
        inject_real_question_sample=payload.inject_real_question_sample,
        actor_username=_actor(ctx),
    )


@router.post("/exams/{exam_id}/submit-text")
def submit_radar_text_endpoint(
    exam_id: int,
    payload: SubmitRadarTextIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> dict:
    from app.models import Exam

    ex = db.get(Exam, exam_id)
    if ex is None:
        raise HTTPException(status_code=404, detail="Exam not found.")
    art = DirectSubmissionAdapter().collect(db, exam=ex, payload=payload.model_dump())[0]
    return ingest_radar_artifact(db, exam_id=exam_id, artifact=art, actor_username=_actor(ctx))


@router.post("/exams/{exam_id}/submit-upload")
async def submit_radar_upload_endpoint(
    exam_id: int,
    file: UploadFile = File(...),
    source_channel: str = Query(default="uploaded_leak_file"),
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> dict:
    from app.models import Exam

    ex = db.get(Exam, exam_id)
    if ex is None:
        raise HTTPException(status_code=404, detail="Exam not found.")
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=422, detail="Uploaded artifact is empty.")
    art = DirectSubmissionAdapter().collect(
        db,
        exam=ex,
        payload={"file_bytes": raw, "filename": file.filename, "source_channel": source_channel},
    )[0]
    return ingest_radar_artifact(db, exam_id=exam_id, artifact=art, actor_username=_actor(ctx))


@router.post("/sightings/{sighting_id}/review")
def review_radar_sighting_endpoint(
    sighting_id: int,
    payload: ReviewRadarIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> dict:
    return review_radar_sighting(
        db,
        sighting_id=sighting_id,
        decision=payload.decision,
        note=payload.note,
        reviewer_username=_actor(ctx),
    )
