from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import math
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Centre, Exam, Question, Setter, Topic
from app.schemas import BankValidationReport, ValidationIssue


def normalize_content_hash(stem: str) -> str:
    normalized = " ".join(stem.strip().lower().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def compute_question_set_hash(question_ids: list[int]) -> str:
    canonical = ",".join(str(qid) for qid in sorted(question_ids))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_question_bank(
    db: Session,
    exam: Exam,
    requested_papers: int | None = None,
) -> BankValidationReport:
    paper_count = requested_papers or exam.target_centres
    issues: list[ValidationIssue] = []

    active_topics = db.scalars(
        select(Topic).where(Topic.is_active.is_(True)).order_by(Topic.display_order, Topic.id)
    ).all()
    active_setters = db.scalars(
        select(Setter).where(Setter.is_active.is_(True)).order_by(Setter.id)
    ).all()
    active_centres_count = len(
        db.scalars(select(Centre.id).where(Centre.is_active.is_(True))).all()
    )

    active_topic_ids = {t.id for t in active_topics}
    active_setter_ids = {s.id for s in active_setters}

    all_active_questions = db.scalars(
        select(Question).where(
            Question.status == "active",
            Question.exposure_state.in_(("ACTIVE", "REVIEW_REQUIRED")),
        )
    ).all()

    eligible_questions = [
        q
        for q in all_active_questions
        if q.topic_id in active_topic_ids
        and q.setter_id in active_setter_ids
        and q.marks == exam.marks_per_question
    ]

    mismatched_marks_count = sum(
        1
        for q in all_active_questions
        if q.topic_id in active_topic_ids
        and q.setter_id in active_setter_ids
        and q.marks != exam.marks_per_question
    )
    if mismatched_marks_count > 0:
        issues.append(
            ValidationIssue(
                code="MARKS_MISMATCH_EXCLUDED",
                severity="warning",
                category="question_bank",
                message=(
                    f"{mismatched_marks_count} active question(s) have marks != "
                    f"{exam.marks_per_question} and will be excluded from selection."
                ),
                remediation="Update question marks to match the exam's marks_per_question.",
                details={"excluded_count": mismatched_marks_count},
            )
        )

    # 1. Topic & Total Question consistency
    if not active_topics:
        issues.append(
            ValidationIssue(
                code="NO_ACTIVE_TOPICS",
                severity="error",
                category="topics",
                message="No active topics exist in the question bank.",
                remediation="Create and activate topics matching the examination blueprint.",
            )
        )
    else:
        expected_total = len(active_topics) * exam.questions_per_topic
        if expected_total != exam.total_questions:
            issues.append(
                ValidationIssue(
                    code="TOPIC_QUOTA_MISMATCH",
                    severity="error",
                    category="exam_config",
                    message=(
                        f"{len(active_topics)} active topics × {exam.questions_per_topic} questions/topic "
                        f"= {expected_total}, which does not match exam total_questions ({exam.total_questions})."
                    ),
                    remediation=(
                        f"Adjust total_questions to {expected_total}, or adjust questions_per_topic / active topics."
                    ),
                    details={
                        "active_topics": len(active_topics),
                        "questions_per_topic": exam.questions_per_topic,
                        "expected_total": expected_total,
                        "configured_total": exam.total_questions,
                    },
                )
            )

    # 2. Per-topic eligible question counts & difficulty availability
    by_topic: dict[int, list[Question]] = {t.id: [] for t in active_topics}
    by_setter: Counter[int] = Counter()
    diff_totals: Counter[str] = Counter()

    for q in eligible_questions:
        by_topic[q.topic_id].append(q)
        by_setter[q.setter_id] += 1
        diff_totals[q.difficulty] += 1

    topic_summary: list[dict[str, Any]] = []
    max_achievable_diff = {"easy": 0, "medium": 0, "hard": 0}
    min_achievable_diff = {"easy": 0, "medium": 0, "hard": 0}

    for topic in active_topics:
        qs = by_topic[topic.id]
        t_diff = Counter(q.difficulty for q in qs)
        t_setters = {q.setter_id for q in qs}
        topic_summary.append(
            {
                "topic_id": topic.id,
                "code": topic.code,
                "name": topic.name,
                "eligible_count": len(qs),
                "easy": t_diff["easy"],
                "medium": t_diff["medium"],
                "hard": t_diff["hard"],
                "distinct_setters": len(t_setters),
            }
        )

        if len(qs) < exam.questions_per_topic:
            issues.append(
                ValidationIssue(
                    code="INSUFFICIENT_TOPIC_QUESTIONS",
                    severity="error",
                    category="topics",
                    message=(
                        f"Topic {topic.code} ({topic.name}) has {len(qs)} eligible question(s), "
                        f"fewer than required {exam.questions_per_topic}."
                    ),
                    remediation=f"Add at least {exam.questions_per_topic - len(qs)} active question(s) to {topic.code}.",
                    details={"topic_id": topic.id, "available": len(qs), "required": exam.questions_per_topic},
                )
            )

        if len(t_setters) * exam.max_per_setter < exam.questions_per_topic:
            issues.append(
                ValidationIssue(
                    code="INSUFFICIENT_TOPIC_SETTER_DIVERSITY",
                    severity="error",
                    category="setters",
                    message=(
                        f"Topic {topic.code} only spans {len(t_setters)} setter(s); with max {exam.max_per_setter}/setter, "
                        f"it cannot yield {exam.questions_per_topic} questions."
                    ),
                    remediation="Assign questions in this topic across more active setters.",
                    details={"topic_id": topic.id, "distinct_setters": len(t_setters)},
                )
            )

        for d in ("easy", "medium", "hard"):
            max_achievable_diff[d] += min(exam.questions_per_topic, t_diff[d])
            other_count = len(qs) - t_diff[d]
            min_achievable_diff[d] += max(0, exam.questions_per_topic - other_count)

    # 3. Global setter capacity check
    setter_effective_capacity = sum(min(exam.max_per_setter, by_setter[s.id]) for s in active_setters)
    if setter_effective_capacity < exam.total_questions:
        issues.append(
            ValidationIssue(
                code="INSUFFICIENT_SETTER_CAPACITY",
                severity="error",
                category="setters",
                message=(
                    f"Effective setter capacity across active setters is {setter_effective_capacity}, "
                    f"which is less than {exam.total_questions} required questions per paper "
                    f"(max {exam.max_per_setter} per setter)."
                ),
                remediation="Add active setters with eligible questions or increase max_per_setter.",
                details={
                    "effective_capacity": setter_effective_capacity,
                    "required_questions": exam.total_questions,
                    "active_setters": len(active_setters),
                },
            )
        )

    # 4. Difficulty feasibility check
    targets = {"easy": exam.target_easy, "medium": exam.target_medium, "hard": exam.target_hard}
    for d, target_val in targets.items():
        low_bound = target_val - exam.difficulty_tolerance
        high_bound = target_val + exam.difficulty_tolerance
        if max_achievable_diff[d] < low_bound:
            issues.append(
                ValidationIssue(
                    code="INSUFFICIENT_DIFFICULTY_SUPPLY",
                    severity="error",
                    category="difficulty",
                    message=(
                        f"Maximum achievable '{d}' questions per paper is {max_achievable_diff[d]}, "
                        f"below required minimum {low_bound} (target {target_val} ± {exam.difficulty_tolerance})."
                    ),
                    remediation=f"Add more '{d}' active questions across topics or adjust difficulty targets.",
                    details={"difficulty": d, "max_achievable": max_achievable_diff[d], "required_min": low_bound},
                )
            )
        elif min_achievable_diff[d] > high_bound:
            issues.append(
                ValidationIssue(
                    code="EXCESS_MANDATORY_DIFFICULTY",
                    severity="error",
                    category="difficulty",
                    message=(
                        f"Minimum forced '{d}' questions per paper is {min_achievable_diff[d]}, "
                        f"above allowed maximum {high_bound}."
                    ),
                    remediation=f"Add other difficulty tiers or increase difficulty_tolerance.",
                    details={"difficulty": d, "min_forced": min_achievable_diff[d], "allowed_max": high_bound},
                )
            )

    # 5. Centres count check
    if active_centres_count < paper_count:
        issues.append(
            ValidationIssue(
                code="INSUFFICIENT_CENTRES",
                severity="error",
                category="centres",
                message=(
                    f"Only {active_centres_count} active examination centre(s) available, "
                    f"fewer than requested {paper_count} paper(s)."
                ),
                remediation="Add/activate examination centres or reduce requested paper count.",
                details={"active_centres": active_centres_count, "requested_papers": paper_count},
            )
        )

    # 6. Combinatorial uniqueness capacity check
    if active_topics and all(len(by_topic[t.id]) >= exam.questions_per_topic for t in active_topics):
        log_combos = 0.0
        for t in active_topics:
            n_t = len(by_topic[t.id])
            c = math.comb(n_t, exam.questions_per_topic)
            log_combos += math.log10(max(c, 1))
        if log_combos < 12 and (10**log_combos) < paper_count:
            issues.append(
                ValidationIssue(
                    code="INSUFFICIENT_UNIQUE_COMBINATIONS",
                    severity="error",
                    category="question_bank",
                    message=(
                        f"Question pool only supports ~{int(10**log_combos)} combinations, "
                        f"fewer than {paper_count} unique papers."
                    ),
                    remediation="Increase the number of active questions per topic.",
                )
            )

    # 7. Total marks / blueprint sanity info
    if exam.total_questions > 0 and len(eligible_questions) > 0:
        expected_avg_usage = (paper_count * exam.total_questions) / len(eligible_questions)
        if expected_avg_usage > paper_count * 0.8 and paper_count > 10:
            issues.append(
                ValidationIssue(
                    code="HIGH_QUESTION_REUSE_RATIO",
                    severity="warning",
                    category="question_bank",
                    message=(
                        f"Expected average question usage is {expected_avg_usage:.1f} across {paper_count} papers "
                        f"(pool size {len(eligible_questions)}), which will increase pairwise overlap."
                    ),
                )
            )

    has_errors = any(issue.severity == "error" for issue in issues)
    return BankValidationReport(
        exam_id=exam.id,
        exam_code=exam.code,
        is_valid=not has_errors,
        checked_at=datetime.now(timezone.utc),
        summary={
            "active_topics": len(active_topics),
            "active_setters": len(active_setters),
            "active_centres": active_centres_count,
            "requested_papers": paper_count,
            "total_active_questions": len(all_active_questions),
            "eligible_questions": len(eligible_questions),
            "difficulty_supply": {
                "easy": diff_totals["easy"],
                "medium": diff_totals["medium"],
                "hard": diff_totals["hard"],
            },
            "setter_effective_capacity": setter_effective_capacity,
            "topics": topic_summary,
        },
        issues=issues,
    )


def validate_single_paper_constraints(
    questions: list[Question],
    exam: Exam,
    active_topic_ids: set[int],
) -> tuple[bool, dict[str, Any]]:
    """Validate all hard examination constraints for a single generated paper."""
    q_ids = [q.id for q in questions]
    unique_ids = set(q_ids)
    duplicate_count = len(q_ids) - len(unique_ids)

    topic_counts = Counter(q.topic_id for q in questions)
    setter_counts = Counter(q.setter_id for q in questions)
    diff_counts = Counter(q.difficulty for q in questions)
    total_marks = sum(q.marks for q in questions)

    topic_violations = [
        tid for tid in active_topic_ids if topic_counts.get(tid, 0) != exam.questions_per_topic
    ]
    unexpected_topics = [tid for tid in topic_counts if tid not in active_topic_ids]
    max_setter = max(setter_counts.values()) if setter_counts else 0
    setter_violations = {sid: cnt for sid, cnt in setter_counts.items() if cnt > exam.max_per_setter}

    diff_ok = (
        abs(diff_counts["easy"] - exam.target_easy) <= exam.difficulty_tolerance
        and abs(diff_counts["medium"] - exam.target_medium) <= exam.difficulty_tolerance
        and abs(diff_counts["hard"] - exam.target_hard) <= exam.difficulty_tolerance
    )

    checks = {
        "exact_question_count": len(questions) == exam.total_questions,
        "exact_total_marks": total_marks == exam.total_marks,
        "no_duplicates": duplicate_count == 0,
        "exact_topic_quotas": len(topic_violations) == 0 and len(unexpected_topics) == 0,
        "setter_cap_respected": max_setter <= exam.max_per_setter,
        "difficulty_balanced": diff_ok,
    }
    is_valid = all(checks.values())
    details = {
        "checks": checks,
        "total_questions": len(questions),
        "total_marks": total_marks,
        "duplicate_count": duplicate_count,
        "topic_violations": topic_violations,
        "unexpected_topics": unexpected_topics,
        "max_setter_count": max_setter,
        "setter_violations": setter_violations,
        "difficulty_counts": {
            "easy": diff_counts["easy"],
            "medium": diff_counts["medium"],
            "hard": diff_counts["hard"],
        },
        "difficulty_targets": {
            "easy": exam.target_easy,
            "medium": exam.target_medium,
            "hard": exam.target_hard,
            "tolerance": exam.difficulty_tolerance,
        },
    }
    return is_valid, details
