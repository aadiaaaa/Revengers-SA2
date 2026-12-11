"""Stages 9 & 10: Live TTR Analytics & Isolated Simulated Chaos Drill Router."""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_role
from app.database import get_db
from app.models import ChaosDrillRun
from app.services.chaos_drill import drill_to_dict, execute_chaos_drill, list_chaos_drills
from app.services.ttr_analytics import compute_live_ttr_metrics

router = APIRouter(tags=["metrics-and-chaos"])


@router.get("/api/metrics/ttr")
def get_live_ttr_metrics(
    exam_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compute_live_ttr_metrics(db, exam_id=exam_id)


class ChaosDrillExecuteIn(BaseModel):
    scenario_type: Literal[
        "compromise_to_recovery",
        "offline_sms_surge",
        "watermark_attribution",
        "duress_lockdown_drill",
    ]
    offline_centre_count: int = Field(default=50, ge=1, le=150)
    exam_id: int | None = None


@router.get("/api/chaos/drills")
def get_chaos_drills(
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return list_chaos_drills(db)


@router.post("/api/chaos/drills", status_code=status.HTTP_201_CREATED)
def run_simulated_chaos_drill(
    payload: ChaosDrillExecuteIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    actor = ctx.user.username if ctx.user else "admin_custodian"
    return execute_chaos_drill(
        db,
        scenario_type=payload.scenario_type,
        offline_centre_count=payload.offline_centre_count,
        exam_id=payload.exam_id,
        actor_username=actor,
    )


@router.get("/api/chaos/drills/{drill_id}/report")
def export_chaos_drill_report(
    drill_id: int,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR")),
    db: Session = Depends(get_db),
) -> Response:
    row = db.get(ChaosDrillRun, drill_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Chaos drill run not found.")
    body = json.dumps(drill_to_dict(row), indent=2, sort_keys=True)
    return Response(
        content=body,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{row.drill_code}.json"'},
    )
