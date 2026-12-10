"""FastAPI router for Stage 6: Per-Student Screen Watermark Decoder & Forensics Attachment."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_role
from app.database import get_db
from app.services.screen_watermark import decode_screenshot_watermark

router = APIRouter(prefix="/api/watermark", tags=["screen-watermark"])


def _actor(ctx: AuthContext) -> str:
    return ctx.user.username if ctx.user is not None else "admin_custodian"


class DecodePayloadHexIn(BaseModel):
    payload_hex: str = Field(min_length=32, max_length=32)
    attach_case_id: int | None = None


@router.post("/decode-upload")
async def decode_watermark_upload_endpoint(
    file: UploadFile = File(...),
    attach_case_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> dict:
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=422, detail="Uploaded PNG screenshot is empty.")
    return decode_screenshot_watermark(
        db,
        image_bytes=raw,
        attach_case_id=attach_case_id,
        actor_username=_actor(ctx),
    )


@router.post("/decode-payload")
def decode_watermark_payload_endpoint(
    payload: DecodePayloadHexIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> dict:
    return decode_screenshot_watermark(
        db,
        payload_hex_override=payload.payload_hex,
        attach_case_id=payload.attach_case_id,
        actor_username=_actor(ctx),
    )
