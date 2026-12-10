"""Stage 4: Question Exposure Ledger & Remaining Bank Capacity Verification."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any
import uuid

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Exam,
    PaperQuestion,
    Question,
    QuestionExposureEvent,
    Topic,
)
from app.services.rbac_service import record_audit_log

VALID_EXPOSURE_STATES = ("ACTIVE", "REVIEW_REQUIRED", "RESTRICTED", "RETIRED")
ELIGIBLE_FOR_SELECTION = ("ACTIVE", "REVIEW_REQUIRED")


def record_question_exposure_transition(
    db: Session,
    *,
    question_id: int,
    new_state: str,
    source_system: str,
    reason: str,
    actor_username: str = "system-custodian",
    exam_id: int | None = None,
    source_ref: str | None = None,
    metadata: dict[str, Any] | None = None,
    commit: bool = True,
) -> dict[str, Any]:
    if new_state not in VALID_EXPOSURE_STATES:
        raise HTTPException(status_code=422, detail=f"Invalid exposure_state '{new_state}'.")

    q = db.get(Question, question_id)
    if q is None:
        raise HTTPException(status_code=404, detail=f"Question #{question_id} not found.")

    prev = q.exposure_state or "ACTIVE"
    q.exposure_state = new_state
    if new_state == "RETIRED":
        q.status = "retired"
    elif q.status == "retired" and new_state == "ACTIVE":
        q.status = "active"

    ev = QuestionExposureEvent(
        event_code=f"QEXP-{q.id}-{uuid.uuid4().hex[:6].upper()}",
        question_id=q.id,
        exam_id=exam_id,
        source_system=source_system,
        source_ref=source_ref,
        previous_state=prev,
        new_state=new_state,
        reason=reason.strip(),
        actor_username=actor_username,
        metadata_json=dict(metadata or {}),
    )
    db.add(ev)
    record_audit_log(
        db,
        action="question_exposure_transition",
        resource_type="question",
        resource_id=q.code,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN",
        outcome="success",
        details={
            "previous_state": prev,
            "new_state": new_state,
            "source_system": source_system,
            "source_ref": source_ref,
        },
    )
    if commit:
        db.commit()
        db.refresh(ev)
    else:
        db.flush()

    return {
        "event_code": ev.event_code,
        "question_id": q.id,
        "question_code": q.code,
        "previous_state": prev,
        "new_state": new_state,
        "source_system": source_system,
        "source_ref": source_ref,
        "reason": ev.reason,
        "created_at": ev.created_at.isoformat(),
    }


def retire_paper_questions(
    db: Session,
    *,
    paper_id: int,
    new_state: str = "RETIRED",
    source_system: str = "ghost_lockdown",
    reason: str,
    actor_username: str = "system-lockdown",
    exam_id: int | None = None,
    source_ref: str | None = None,
    commit: bool = False,
) -> int:
    qids = list(
        db.scalars(select(PaperQuestion.question_id).where(PaperQuestion.paper_id == paper_id)).all()
    )
    transitioned = 0
    for qid in set(qids):
        q = db.get(Question, qid)
        if q is not None and q.exposure_state != new_state:
            record_question_exposure_transition(
                db,
                question_id=qid,
                new_state=new_state,
                source_system=source_system,
                reason=reason,
                actor_username=actor_username,
                exam_id=exam_id,
                source_ref=source_ref,
                metadata={"paper_id": paper_id},
                commit=False,
            )
            transitioned += 1
    if commit:
        db.commit()
    return transitioned


def check_bank_capacity_after_retirements(
    db: Session,
    *,
    exam_id: int | None = None,
    exclude_question_ids: set[int] | None = None,
) -> dict[str, Any]:
    """
    Compute exact remaining bank inventory counts and verify whether remaining healthy
    (ACTIVE + REVIEW_REQUIRED) questions satisfy examination topic & difficulty constraints.
    """
    counts_rows = db.execute(
        select(Question.exposure_state, func.count(Question.id)).group_by(Question.exposure_state)
    ).all()
    counts = {st: 0 for st in VALID_EXPOSURE_STATES}
    for st, cnt in counts_rows:
        counts[str(st)] = int(cnt or 0)

    total = sum(counts.values())
    usable_count = counts["ACTIVE"] + counts["REVIEW_REQUIRED"]
    retired_or_restricted = counts["RETIRED"] + counts["RESTRICTED"]

    exam = (
        db.get(Exam, exam_id)
        if exam_id is not None
        else db.scalar(select(Exam).order_by(Exam.id.asc()).limit(1))
    )

    topic_shortfalls: list[dict[str, Any]] = []
    difficulty_shortfalls: list[dict[str, Any]] = []
    can_satisfy = usable_count > 0

    if exam is not None:
        topics = list(
            db.scalars(select(Topic).where(Topic.is_active.is_(True)).order_by(Topic.display_order, Topic.id)).all()
        )
        eligible_qs = list(
            db.scalars(
                select(Question).where(
                    Question.status == "active",
                    Question.exposure_state.in_(ELIGIBLE_FOR_SELECTION),
                    Question.marks == exam.marks_per_question,
                )
            ).all()
        )
        if exclude_question_ids:
            eligible_qs = [q for q in eligible_qs if q.id not in exclude_question_ids]

        by_topic = defaultdict(int)
        by_diff = defaultdict(int)
        for q in eligible_qs:
            by_topic[q.topic_id] += 1
            by_diff[q.difficulty] += 1

        for t in topics:
            avail = by_topic.get(t.id, 0)
            if avail < exam.questions_per_topic:
                topic_shortfalls.append(
                    {
                        "topic_id": t.id,
                        "topic_code": t.code,
                        "required_per_paper": exam.questions_per_topic,
                        "remaining_eligible": avail,
                    }
                )

        diff_targets = {"easy": exam.target_easy, "medium": exam.target_medium, "hard": exam.target_hard}
        for d, req_cnt in diff_targets.items():
            avail = by_diff.get(d, 0)
            if avail < req_cnt:
                difficulty_shortfalls.append(
                    {
                        "difficulty": d,
                        "required_per_paper": req_cnt,
                        "remaining_eligible": avail,
                    }
                )

        can_satisfy = (
            len(eligible_qs) >= exam.total_questions
            and len(topic_shortfalls) == 0
            and len(difficulty_shortfalls) == 0
        )

    summary_line = (
        f"{counts['RETIRED']} questions retired from active bank; "
        f"{usable_count} eligible questions remaining"
        + (f" ({counts['RESTRICTED']} restricted)" if counts["RESTRICTED"] > 0 else "")
    )

    return {
        "exam_id": exam.id if exam else None,
        "exam_code": exam.code if exam else None,
        "total_questions": total,
        "counts_by_state": counts,
        "usable_remaining": usable_count,
        "retired_or_restricted": retired_or_restricted,
        "summary_line": summary_line,
        "can_satisfy_exam_constraints": can_satisfy,
        "topic_shortfalls": topic_shortfalls,
        "difficulty_shortfalls": difficulty_shortfalls,
    }
