"""Stage 8: Public Anonymous Whistleblower Portal Router."""

from __future__ import annotations

import base64
from typing import Any, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.whistleblower_service import (
    lookup_whistleblower_status,
    submit_whistleblower_report,
)

router = APIRouter(prefix="/api/whistleblower", tags=["whistleblower"])


class WhistleblowerSubmitIn(BaseModel):
    category: Literal[
        "paper_leak",
        "coercion",
        "impersonation",
        "bribery",
        "technical_tampering",
        "other",
    ] = "paper_leak"
    summary_text: str = Field(min_length=12, max_length=6000)
    exam_id: int | None = None
    centre_code_hint: str | None = Field(default=None, max_length=48)
    attachment_excerpt: str | None = Field(default=None, max_length=8000)
    attachment_b64: str | None = None


@router.post("/submit", status_code=status.HTTP_201_CREATED)
def submit_anonymous_tip(
    payload: WhistleblowerSubmitIn,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    raw_att = base64.b64decode(payload.attachment_b64) if payload.attachment_b64 else None
    return submit_whistleblower_report(
        db,
        category=payload.category,
        summary_text=payload.summary_text,
        exam_id=payload.exam_id,
        centre_code_hint=payload.centre_code_hint,
        attachment_excerpt=payload.attachment_excerpt,
        attachment_bytes=raw_att,
    )


@router.get("/status/{tracking_code}")
def get_anonymous_tip_status(
    tracking_code: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return lookup_whistleblower_status(db, tracking_code=tracking_code)
