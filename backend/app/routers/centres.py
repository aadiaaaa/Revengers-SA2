from __future__ import annotations

import math

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import require_admin_custodian
from app.database import get_db
from app.models import Centre
from app.schemas import CentreCreate, CentreListResponse, CentreOut

router = APIRouter(
    prefix="/api/centres",
    tags=["centres"],
    dependencies=[Depends(require_admin_custodian)],
)


@router.get("", response_model=CentreListResponse)
def list_centres(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    search: str | None = Query(default=None),
    region: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> CentreListResponse:
    stmt = select(Centre)
    count_stmt = select(func.count(Centre.id))

    filters = []
    if region:
        filters.append(Centre.region == region)
    if search:
        term = f"%{search.strip()}%"
        filters.append(
            or_(Centre.code.ilike(term), Centre.name.ilike(term), Centre.city.ilike(term))
        )
    if filters:
        stmt = stmt.where(*filters)
        count_stmt = count_stmt.where(*filters)

    total = int(db.scalar(count_stmt) or 0)
    total_pages = max(1, math.ceil(total / page_size))

    items = list(
        db.scalars(
            stmt.order_by(Centre.code.asc()).offset((page - 1) * page_size).limit(page_size)
        ).all()
    )
    return CentreListResponse(
        items=[CentreOut.model_validate(c) for c in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.post("", response_model=CentreOut, status_code=status.HTTP_201_CREATED)
def create_centre(payload: CentreCreate, db: Session = Depends(get_db)) -> CentreOut:
    centre = Centre(**payload.model_dump())
    db.add(centre)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Centre code already exists.") from exc
    db.refresh(centre)
    return CentreOut.model_validate(centre)
