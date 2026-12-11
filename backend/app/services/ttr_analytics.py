"""Stage 9: Live Time-to-Recover (TTR) Analytics computed strictly from real DB timestamps."""

from __future__ import annotations

import math
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    ContainmentRequest,
    RegenerationJob,
    SecurityIncident,
    SmsReleaseCapsule,
)


def _stats(durations_s: list[float]) -> dict[str, Any]:
    clean = sorted(max(0.0, float(x)) for x in durations_s)
    if not clean:
        return {"sample_count": 0, "median_s": None, "p95_s": None, "min_s": None, "max_s": None}
    n = len(clean)
    mid = n // 2
    median = clean[mid] if n % 2 == 1 else (clean[mid - 1] + clean[mid]) / 2.0
    p95_idx = min(n - 1, max(0, int(math.ceil(0.95 * n)) - 1))
    return {
        "sample_count": n,
        "median_s": round(median, 3),
        "p95_s": round(clean[p95_idx], 3),
        "min_s": round(clean[0], 3),
        "max_s": round(clean[-1], 3),
    }


def compute_live_ttr_metrics(db: Session, *, exam_id: int | None = None) -> dict[str, Any]:
    """
    Compute empirical detection, containment, regeneration, trustee approval, delivery,
    and activation turnaround times from actual persisted database timestamps.
    """
    inc_stmt = select(SecurityIncident)
    cr_stmt = select(ContainmentRequest)
    rj_stmt = select(RegenerationJob)
    cap_stmt = select(SmsReleaseCapsule)

    if exam_id is not None:
        inc_stmt = inc_stmt.where(SecurityIncident.exam_id == exam_id)
        cr_stmt = cr_stmt.where(ContainmentRequest.exam_id == exam_id)
        rj_stmt = rj_stmt.where(RegenerationJob.exam_id == exam_id)
        cap_stmt = cap_stmt.where(SmsReleaseCapsule.exam_id == exam_id)

    incidents = {r.id: r for r in db.scalars(inc_stmt).all()}
    containments = {r.id: r for r in db.scalars(cr_stmt).all()}
    regen_jobs = list(db.scalars(rj_stmt).all())
    capsules = list(db.scalars(cap_stmt).all())

    det_to_cr: list[float] = []
    cr_approval: list[float] = []
    regen_to_trustee: list[float] = []
    trustee_to_delivery: list[float] = []
    delivery_to_activation: list[float] = []
    e2e_recovery: list[float] = []
    sms_ack_latencies: list[float] = []

    for cr in containments.values():
        inc = incidents.get(cr.incident_id) if cr.incident_id else None
        if inc and inc.first_seen_at and cr.created_at and cr.created_at >= inc.first_seen_at:
            det_to_cr.append((cr.created_at - inc.first_seen_at).total_seconds())
        if cr.approved_at and cr.created_at and cr.approved_at >= cr.created_at:
            cr_approval.append((cr.approved_at - cr.created_at).total_seconds())

    for rj in regen_jobs:
        if rj.trustee_approved_at and rj.created_at and rj.trustee_approved_at >= rj.created_at:
            regen_to_trustee.append((rj.trustee_approved_at - rj.created_at).total_seconds())
        if rj.delivered_at and rj.trustee_approved_at and rj.delivered_at >= rj.trustee_approved_at:
            trustee_to_delivery.append((rj.delivered_at - rj.trustee_approved_at).total_seconds())
        if rj.activated_at and rj.delivered_at and rj.activated_at >= rj.delivered_at:
            delivery_to_activation.append((rj.activated_at - rj.delivered_at).total_seconds())
        if rj.activated_at:
            inc = incidents.get(rj.incident_id) if rj.incident_id else None
            origin_ts = inc.first_seen_at if (inc and inc.first_seen_at) else rj.created_at
            if origin_ts and rj.activated_at >= origin_ts:
                e2e_recovery.append((rj.activated_at - origin_ts).total_seconds())

    for cap in capsules:
        if cap.acknowledged_at and cap.created_at and cap.acknowledged_at >= cap.created_at:
            sms_ack_latencies.append((cap.acknowledged_at - cap.created_at).total_seconds())

    pending_offline_regen = sum(
        1 for rj in regen_jobs if rj.is_offline_centre and rj.activation_status != "active"
    )
    unack_capsules = sum(
        1 for cap in capsules if cap.delivery_status in ("pending", "sent") and not cap.centre_acknowledged
    )

    return {
        "exam_id": exam_id,
        "data_source": "live_postgresql_timestamps",
        "counts": {
            "total_incidents": len(incidents),
            "containment_requests": len(containments),
            "approved_containments": sum(1 for c in containments.values() if c.status == "approved"),
            "regeneration_jobs": len(regen_jobs),
            "activated_regeneration_jobs": sum(1 for r in regen_jobs if r.activation_status == "active"),
            "pending_offline_regeneration_jobs": pending_offline_regen,
            "total_sms_capsules": len(capsules),
            "unacknowledged_sms_capsules": unack_capsules,
        },
        "stages": {
            "detection_to_containment_request": _stats(det_to_cr),
            "containment_approval": _stats(cr_approval),
            "regeneration_to_trustee_approval": _stats(regen_to_trustee),
            "trustee_approval_to_delivery": _stats(trustee_to_delivery),
            "delivery_to_activation": _stats(delivery_to_activation),
            "end_to_end_recovery": _stats(e2e_recovery),
            "sms_capsule_acknowledgement": _stats(sms_ack_latencies),
        },
    }
