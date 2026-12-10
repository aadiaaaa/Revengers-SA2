from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import logging
import time
from typing import Any, Callable

import numpy as np
from sqlalchemy import insert, select, text
from sqlalchemy.orm import Session

from app.models import Centre, Exam, GenerationJob, Paper, PaperQuestion, PaperVersion, Question, Setter, Topic
from app.services.validation import (
    compute_question_set_hash,
    validate_question_bank,
    validate_single_paper_constraints,
)

logger = logging.getLogger(__name__)

DIFF_TO_IDX = {"easy": 0, "medium": 1, "hard": 2}
IDX_TO_DIFF = ("easy", "medium", "hard")


class PaperGenerationError(Exception):
    """Raised when paper generation cannot satisfy all hard examination constraints."""


def _plan_topic_difficulty_quotas(
    avail: np.ndarray,
    q_per_topic: int,
    target_diff: np.ndarray,
    rng: np.random.Generator,
) -> np.ndarray:
    """
    Allocate integer difficulty counts `quota[T, 3]` such that:
    - 0 <= quota[t, d] <= avail[t, d]
    - quota.sum(axis=1) == q_per_topic for every topic t
    - quota.sum(axis=0) == target_diff
    Uses bounded IPF + greedy fractional rounding + augmenting swap repair.
    """
    num_topics = avail.shape[0]
    row_targets = np.full(num_topics, float(q_per_topic), dtype=np.float64)
    col_targets = target_diff.astype(np.float64)

    # Start with small jittered capacity weights so identical topics rotate remainders cleanly
    jitter = rng.uniform(0.995, 1.005, size=avail.shape)
    weights = np.where(avail > 0, np.minimum(avail, q_per_topic).astype(np.float64) * jitter, 0.0)

    # Bounded Iterative Proportional Fitting
    f = weights.copy()
    for _ in range(12):
        row_sums = f.sum(axis=1, keepdims=True)
        row_sums = np.where(row_sums > 0, row_sums, 1.0)
        f = f * (row_targets[:, None] / row_sums)
        f = np.minimum(f, avail)

        col_sums = f.sum(axis=0, keepdims=True)
        col_sums = np.where(col_sums > 0, col_sums, 1.0)
        f = f * (col_targets[None, :] / col_sums)
        f = np.minimum(f, avail)

    quota = np.floor(f).astype(np.int32)
    quota = np.minimum(quota, avail)

    # Trim any accidental overshoot
    for t in range(num_topics):
        while quota[t].sum() > q_per_topic:
            d_max = int(np.argmax(quota[t]))
            quota[t, d_max] -= 1
    for d in range(3):
        while quota[:, d].sum() > int(target_diff[d]):
            t_max = int(np.argmax(quota[:, d]))
            quota[t_max, d] -= 1

    # Greedy fill respecting row & col caps and availability
    while True:
        row_rem = q_per_topic - quota.sum(axis=1)
        col_rem = target_diff - quota.sum(axis=0)
        if row_rem.sum() == 0 and col_rem.sum() == 0:
            break

        best_score = -1e9
        best_cell: tuple[int, int] | None = None
        for t in range(num_topics):
            if row_rem[t] <= 0:
                continue
            for d in range(3):
                if col_rem[d] <= 0 or quota[t, d] >= avail[t, d]:
                    continue
                residual = float(f[t, d] - quota[t, d]) + 0.001 * float(rng.random())
                if residual > best_score:
                    best_score = residual
                    best_cell = (t, d)

        if best_cell is not None:
            quota[best_cell] += 1
            continue

        # Augmenting 4-cycle repair if direct cell is blocked by row/col mismatch
        repaired = False
        deficit_rows = [t for t in range(num_topics) if row_rem[t] > 0]
        deficit_cols = [d for d in range(3) if col_rem[d] > 0]
        for t_def in deficit_rows:
            for d_def in deficit_cols:
                # Find t_alt, d_alt such that quota[t_def, d_alt] < avail[t_def, d_alt]
                # or transfer from (t_alt, d_def) -> (t_alt, d_alt) where d_alt is not needed?
                for t_alt in range(num_topics):
                    if t_alt == t_def:
                        continue
                    for d_mid in range(3):
                        if (
                            quota[t_alt, d_mid] > 0
                            and quota[t_def, d_mid] < avail[t_def, d_mid]
                            and quota[t_alt, d_def] < avail[t_alt, d_def]
                        ):
                            quota[t_alt, d_mid] -= 1
                            quota[t_def, d_mid] += 1
                            quota[t_alt, d_def] += 1
                            repaired = True
                            break
                    if repaired:
                        break
                if repaired:
                    break
            if repaired:
                break

        if not repaired:
            # Fallback: fill row_rem ignoring exact col_rem; swap repair pass handles paper total later
            filled = False
            for t in deficit_rows:
                for d in range(3):
                    if quota[t, d] < avail[t, d]:
                        quota[t, d] += 1
                        filled = True
                        break
            if not filled:
                break

    return quota


def generate_papers_for_job(
    db: Session,
    exam: Exam,
    job: GenerationJob,
    seed: int,
    paper_count: int,
    progress_callback: Callable[[int, int], None] | None = None,
    created_by_user_id: int | None = None,
    creator_username: str = "system-admin",
    bank_version: str = "QB-V1",
    max_allowed_overlap: int | None = None,
) -> GenerationJob:
    """
    Execute constraint-aware paper generation for `paper_count` centres and persist
    results into PostgreSQL (`papers`, `paper_questions`, `generation_jobs`, `questions`).
    """
    t0 = time.perf_counter()
    job.status = "running"
    job.started_at = datetime.now(timezone.utc)
    progress_pct = 0.0
    effective_max_overlap = (
        max_allowed_overlap
        if max_allowed_overlap is not None
        else (job.max_allowed_overlap if job.max_allowed_overlap is not None else exam.max_allowed_overlap)
    )
    job.progress_pct = progress_pct
    exam.status = "generating"
    db.flush()

    try:
        report = validate_question_bank(db, exam, requested_papers=paper_count)
        if not report.is_valid:
            error_msgs = [i.message for i in report.issues if i.severity == "error"]
            raise PaperGenerationError("; ".join(error_msgs))

        active_topics = list(
            db.scalars(
                select(Topic).where(Topic.is_active.is_(True)).order_by(Topic.display_order, Topic.id)
            ).all()
        )
        active_setters = list(
            db.scalars(select(Setter).where(Setter.is_active.is_(True)).order_by(Setter.id)).all()
        )
        active_centres = list(
            db.scalars(
                select(Centre).where(Centre.is_active.is_(True)).order_by(Centre.code, Centre.id).limit(paper_count)
            ).all()
        )

        if len(active_centres) < paper_count:
            raise PaperGenerationError(
                f"Expected {paper_count} active centres, found {len(active_centres)}."
            )

        active_topic_ids = {t.id for t in active_topics}
        active_setter_ids = {s.id for s in active_setters}

        questions = list(
            db.scalars(
                select(Question)
                .where(
                    Question.status == "active",
                    Question.exposure_state.in_(("ACTIVE", "REVIEW_REQUIRED")),
                    Question.topic_id.in_(active_topic_ids),
                    Question.setter_id.in_(active_setter_ids),
                    Question.marks == exam.marks_per_question,
                )
                .order_by(Question.id)
            ).all()
        )

        n_q = len(questions)
        n_topics = len(active_topics)
        n_setters = len(active_setters)

        topic_id_to_idx = {t.id: idx for idx, t in enumerate(active_topics)}
        setter_id_to_idx = {s.id: idx for idx, s in enumerate(active_setters)}

        q_topic_idx = np.array([topic_id_to_idx[q.topic_id] for q in questions], dtype=np.int32)
        q_setter_idx = np.array([setter_id_to_idx[q.setter_id] for q in questions], dtype=np.int32)
        q_diff_idx = np.array([DIFF_TO_IDX[q.difficulty] for q in questions], dtype=np.int32)
        prior_usage = np.array([q.usage_count for q in questions], dtype=np.float32)
        job_usage = np.zeros(n_q, dtype=np.int32)

        topic_pools = [np.where(q_topic_idx == t)[0] for t in range(n_topics)]
        avail_matrix = np.zeros((n_topics, 3), dtype=np.int32)
        for t in range(n_topics):
            for d in range(3):
                avail_matrix[t, d] = int(np.sum(q_diff_idx[topic_pools[t]] == d))

        target_diff_arr = np.array([exam.target_easy, exam.target_medium, exam.target_hard], dtype=np.int32)

        # Binary selection matrix M[p, q] in float32 for fast BLAS overlap scoring
        selection_matrix = np.zeros((paper_count, n_q), dtype=np.float32)
        rng = np.random.default_rng(seed)

        seen_hashes: set[str] = set()
        generated_records: list[dict[str, Any]] = []

        W_USAGE = 260.0
        W_PRIOR = 0.15
        W_SETTER = 3.0
        W_OVERLAP = 1.0

        for p_idx in range(paper_count):
            quota = _plan_topic_difficulty_quotas(avail_matrix, exam.questions_per_topic, target_diff_arr, rng)
            setter_counts = np.zeros(n_setters, dtype=np.int32)
            selected_mask = np.zeros(n_q, dtype=bool)
            selected_indices: list[int] = []

            if p_idx > 0:
                paper_overlaps = np.zeros(p_idx, dtype=np.float32)
                m_prev = selection_matrix[:p_idx]
            else:
                paper_overlaps = None
                m_prev = None

            topic_order = rng.permutation(n_topics)

            for t_idx in topic_order:
                t_pool = topic_pools[t_idx]
                # Build exact difficulty slot sequence for this topic (hardest/rarest first)
                diff_slots: list[int] = []
                diff_order = sorted((0, 1, 2), key=lambda d: avail_matrix[t_idx, d])
                for d in diff_order:
                    diff_slots.extend([d] * int(quota[t_idx, d]))

                for desired_diff in diff_slots:
                    valid_topic_mask = (~selected_mask[t_pool]) & (
                        setter_counts[q_setter_idx[t_pool]] < exam.max_per_setter
                    )
                    cands = t_pool[valid_topic_mask & (q_diff_idx[t_pool] == desired_diff)]
                    if len(cands) == 0:
                        cands = t_pool[valid_topic_mask]
                    if len(cands) == 0:
                        raise PaperGenerationError(
                            f"Constraint deadlock at paper {p_idx + 1}, topic {active_topics[t_idx].code}: "
                            f"no eligible question satisfies max_per_setter={exam.max_per_setter}."
                        )

                    # Multi-objective constraint-aware scoring
                    u_vals = job_usage[cands].astype(np.float32)
                    scores = (u_vals - u_vals.min()) * W_USAGE
                    scores += prior_usage[cands] * W_PRIOR
                    scores += setter_counts[q_setter_idx[cands]].astype(np.float32) * W_SETTER

                    if p_idx > 0 and paper_overlaps is not None and m_prev is not None:
                        overlap_weights = (paper_overlaps + 1.0) ** 2
                        overlap_penalties = overlap_weights @ m_prev[:, cands]
                        scores += overlap_penalties * W_OVERLAP
                        if effective_max_overlap is not None:
                            projected = paper_overlaps[:, None] + m_prev[:, cands]
                            overflow = np.maximum(0.0, projected - float(effective_max_overlap)).sum(axis=0)
                            scores += overflow * 10000.0

                    scores += rng.uniform(0.0, 0.05, size=len(cands)).astype(np.float32)

                    chosen_idx = int(cands[int(np.argmin(scores))])
                    selected_mask[chosen_idx] = True
                    setter_counts[q_setter_idx[chosen_idx]] += 1
                    selected_indices.append(chosen_idx)

                    if p_idx > 0 and paper_overlaps is not None and m_prev is not None:
                        paper_overlaps += m_prev[:, chosen_idx]

            # Intra-topic difficulty repair pass (if fallback was triggered)
            selected_arr = np.array(selected_indices, dtype=np.int32)
            curr_diff = np.bincount(q_diff_idx[selected_arr], minlength=3)
            for _ in range(30):
                diff_delta = curr_diff - target_diff_arr
                if (
                    abs(int(diff_delta[0])) <= exam.difficulty_tolerance
                    and abs(int(diff_delta[1])) <= exam.difficulty_tolerance
                    and abs(int(diff_delta[2])) <= exam.difficulty_tolerance
                ):
                    break

                over_diffs = [d for d in range(3) if diff_delta[d] > exam.difficulty_tolerance]
                under_diffs = [d for d in range(3) if diff_delta[d] < -exam.difficulty_tolerance]
                if not over_diffs or not under_diffs:
                    over_diffs = [int(np.argmax(diff_delta))]
                    under_diffs = [int(np.argmin(diff_delta))]

                swapped = False
                for pos, q_out in enumerate(selected_indices):
                    d_out = int(q_diff_idx[q_out])
                    if d_out not in over_diffs:
                        continue
                    t_out = int(q_topic_idx[q_out])
                    s_out = int(q_setter_idx[q_out])
                    t_pool = topic_pools[t_out]

                    # Can swap q_out with q_in in same topic having d_in in under_diffs
                    in_mask = (
                        (~selected_mask[t_pool])
                        & np.isin(q_diff_idx[t_pool], under_diffs)
                        & ((q_setter_idx[t_pool] == s_out) | (setter_counts[q_setter_idx[t_pool]] < exam.max_per_setter))
                    )
                    in_cands = t_pool[in_mask]
                    if len(in_cands) == 0:
                        continue

                    # Pick lowest usage + overlap candidate
                    u_vals = job_usage[in_cands].astype(np.float32)
                    in_scores = (u_vals - u_vals.min()) * W_USAGE
                    if p_idx > 0 and paper_overlaps is not None and m_prev is not None:
                        paper_overlaps_wo = paper_overlaps - m_prev[:, q_out]
                        overlap_weights = (paper_overlaps_wo + 1.0) ** 2
                        in_scores += (overlap_weights @ m_prev[:, in_cands]) * W_OVERLAP

                    q_in = int(in_cands[int(np.argmin(in_scores))])
                    # Perform swap
                    selected_mask[q_out] = False
                    selected_mask[q_in] = True
                    setter_counts[s_out] -= 1
                    setter_counts[q_setter_idx[q_in]] += 1
                    selected_indices[pos] = q_in
                    curr_diff[d_out] -= 1
                    curr_diff[q_diff_idx[q_in]] += 1
                    if p_idx > 0 and paper_overlaps is not None and m_prev is not None:
                        paper_overlaps = paper_overlaps - m_prev[:, q_out] + m_prev[:, q_in]
                    swapped = True
                    break

                if not swapped:
                    break

            # Enforce configurable pairwise overlap ceiling (<= t) if configured
            if effective_max_overlap is not None and p_idx > 0 and paper_overlaps is not None and m_prev is not None:
                for _ in range(60):
                    curr_max_ov = int(paper_overlaps.max())
                    if curr_max_ov <= effective_max_overlap:
                        break
                    hot_papers = np.where(paper_overlaps > effective_max_overlap)[0]
                    best_swap: tuple[int, int, int, float] | None = None
                    curr_excess = float(np.maximum(0.0, paper_overlaps - float(effective_max_overlap)).sum())
                    for pos, q_out in enumerate(selected_indices):
                        hot_hits = int(m_prev[hot_papers, q_out].sum())
                        if hot_hits == 0:
                            continue
                        t_out = int(q_topic_idx[q_out])
                        d_out = int(q_diff_idx[q_out])
                        s_out = int(q_setter_idx[q_out])
                        t_pool = topic_pools[t_out]
                        in_mask = (
                            (~selected_mask[t_pool])
                            & (q_diff_idx[t_pool] == d_out)
                            & ((q_setter_idx[t_pool] == s_out) | (setter_counts[q_setter_idx[t_pool]] < exam.max_per_setter))
                        )
                        in_cands = t_pool[in_mask]
                        if len(in_cands) == 0:
                            continue
                        wo_overlaps = paper_overlaps - m_prev[:, q_out]
                        cand_overlaps = wo_overlaps[:, None] + m_prev[:, in_cands]
                        cand_excess = np.maximum(0.0, cand_overlaps - float(effective_max_overlap)).sum(axis=0)
                        cand_max = cand_overlaps.max(axis=0)
                        cand_u = job_usage[in_cands].astype(np.float32)
                        combined_rank = cand_excess * 10000.0 + cand_max * 100.0 + cand_u
                        b_idx = int(np.argmin(combined_rank))
                        b_excess = float(cand_excess[b_idx])
                        if b_excess < curr_excess - 1e-6:
                            gain = curr_excess - b_excess
                            if best_swap is None or gain > best_swap[3]:
                                best_swap = (pos, q_out, int(in_cands[b_idx]), gain)
                    if best_swap is None:
                        break
                    pos, q_out, q_in, _ = best_swap
                    selected_mask[q_out] = False
                    selected_mask[q_in] = True
                    setter_counts[q_setter_idx[q_out]] -= 1
                    setter_counts[q_setter_idx[q_in]] += 1
                    selected_indices[pos] = q_in
                    paper_overlaps = paper_overlaps - m_prev[:, q_out] + m_prev[:, q_in]

                final_max_ov = int(paper_overlaps.max())
                if final_max_ov > effective_max_overlap:
                    raise PaperGenerationError(
                        f"Pairwise overlap ceiling max_allowed_overlap={effective_max_overlap} cannot be satisfied "
                        f"at paper {p_idx + 1} (lowest achievable max overlap={final_max_ov}) under hard topic, "
                        f"difficulty, and max_per_setter={exam.max_per_setter} constraints."
                    )

            # Enforce paper uniqueness via canonical sorted question ID hash
            selected_q_objs = [questions[i] for i in selected_indices]
            q_hash = compute_question_set_hash([q.id for q in selected_q_objs])

            if q_hash in seen_hashes:
                resolved = False
                for pos, q_out in enumerate(selected_indices):
                    t_out = int(q_topic_idx[q_out])
                    d_out = int(q_diff_idx[q_out])
                    s_out = int(q_setter_idx[q_out])
                    t_pool = topic_pools[t_out]
                    alt_mask = (
                        (~selected_mask[t_pool])
                        & (q_diff_idx[t_pool] == d_out)
                        & ((q_setter_idx[t_pool] == s_out) | (setter_counts[q_setter_idx[t_pool]] < exam.max_per_setter))
                    )
                    alt_cands = t_pool[alt_mask]
                    for q_in in alt_cands:
                        cand_ids = [questions[i].id for i in selected_indices]
                        cand_ids[pos] = questions[int(q_in)].id
                        cand_hash = compute_question_set_hash(cand_ids)
                        if cand_hash not in seen_hashes:
                            selected_mask[q_out] = False
                            selected_mask[int(q_in)] = True
                            setter_counts[s_out] -= 1
                            setter_counts[q_setter_idx[int(q_in)]] += 1
                            selected_indices[pos] = int(q_in)
                            q_hash = cand_hash
                            resolved = True
                            break
                    if resolved:
                        break
                if not resolved:
                    raise PaperGenerationError(
                        f"Unable to produce a unique question set for paper {p_idx + 1} under current constraints."
                    )

            seen_hashes.add(q_hash)

            # Order questions cleanly by topic display_order then question id
            selected_indices.sort(key=lambda idx: (int(q_topic_idx[idx]), questions[idx].id))
            selected_q_objs = [questions[i] for i in selected_indices]

            # Strict per-paper validation before recording
            is_valid, validation_details = validate_single_paper_constraints(
                selected_q_objs, exam, active_topic_ids
            )
            if not is_valid:
                raise PaperGenerationError(
                    f"Generated paper {p_idx + 1} failed hard constraint validation: {validation_details}"
                )

            # Commit into selection matrix and usage counters
            selection_matrix[p_idx, selected_indices] = 1.0
            job_usage[selected_indices] += 1

            setter_counter = Counter(q.setter_id for q in selected_q_objs)
            diff_counter = Counter(q.difficulty for q in selected_q_objs)
            centre = active_centres[p_idx]

            generated_records.append(
                {
                    "centre": centre,
                    "paper_code": f"GP2-{exam.code}-{centre.code}-J{job.id:03d}",
                    "question_set_hash": q_hash,
                    "selected_indices": selected_indices,
                    "questions": selected_q_objs,
                    "easy_count": diff_counter["easy"],
                    "medium_count": diff_counter["medium"],
                    "hard_count": diff_counter["hard"],
                    "max_setter_count": max(setter_counter.values()),
                    "distinct_setters": len(setter_counter),
                    "validation_details": validation_details,
                }
            )

            if progress_callback and (p_idx + 1) % 25 == 0:
                progress_callback(p_idx + 1, paper_count)

        # Vectorized Pairwise Overlap Matrix across all papers
        overlap_matrix = (selection_matrix @ selection_matrix.T).astype(np.int32)
        if paper_count > 1:
            tri_rows, tri_cols = np.triu_indices(paper_count, k=1)
            pair_overlaps = overlap_matrix[tri_rows, tri_cols]

            min_ov = int(pair_overlaps.min())
            max_ov = int(pair_overlaps.max())
            mean_ov = float(pair_overlaps.mean())
            median_ov = float(np.median(pair_overlaps))
            p95_ov = float(np.percentile(pair_overlaps, 95))
            std_ov = float(pair_overlaps.std())

            hist_counts = np.bincount(pair_overlaps, minlength=max_ov + 1)
            overlap_histogram = [
                {"shared_questions": int(val), "pair_count": int(cnt)}
                for val, cnt in enumerate(hist_counts)
                if cnt > 0
            ]

            # Top 15 overlapping paper pairs
            top_k = min(15, len(pair_overlaps))
            top_pair_idx = np.argpartition(pair_overlaps, -top_k)[-top_k:]
            top_pair_idx = top_pair_idx[np.argsort(-pair_overlaps[top_pair_idx])]
            top_pairs = [
                {
                    "paper_a_code": generated_records[int(tri_rows[idx])]["paper_code"],
                    "centre_a_code": generated_records[int(tri_rows[idx])]["centre"].code,
                    "paper_b_code": generated_records[int(tri_cols[idx])]["paper_code"],
                    "centre_b_code": generated_records[int(tri_cols[idx])]["centre"].code,
                    "shared_questions": int(pair_overlaps[idx]),
                    "overlap_pct": round((int(pair_overlaps[idx]) / exam.total_questions) * 100.0, 2),
                }
                for idx in top_pair_idx
            ]

            # Per-paper overlap summary
            np.fill_diagonal(overlap_matrix, -1)
            per_paper_max_ov = overlap_matrix.max(axis=1)
            per_paper_mean_ov = (overlap_matrix.sum(axis=1) + 1.0) / float(paper_count - 1)
        else:
            min_ov = 0
            max_ov = 0
            mean_ov = 0.0
            median_ov = 0.0
            p95_ov = 0.0
            std_ov = 0.0
            overlap_histogram = []
            top_pairs = []
            per_paper_max_ov = np.zeros(paper_count, dtype=np.int32)
            per_paper_mean_ov = np.zeros(paper_count, dtype=np.float64)

        # Global Question Usage Analytics
        min_u = int(job_usage.min())
        max_u = int(job_usage.max())
        mean_u = float(job_usage.mean())
        std_u = float(job_usage.std())
        unused_count = int(np.sum(job_usage == 0))
        u_hist = np.bincount(job_usage, minlength=max_u + 1)
        usage_histogram = [
            {"usage_count": int(val), "question_count": int(cnt)}
            for val, cnt in enumerate(u_hist)
            if cnt > 0
        ]

        topic_usage_balance = []
        for t_idx, topic in enumerate(active_topics):
            t_u = job_usage[topic_pools[t_idx]]
            topic_usage_balance.append(
                {
                    "topic_code": topic.code,
                    "topic_name": topic.name,
                    "pool_size": int(len(t_u)),
                    "min_usage": int(t_u.min()),
                    "max_usage": int(t_u.max()),
                    "mean_usage": round(float(t_u.mean()), 2),
                }
            )

        # Bulk Insert Papers & PaperQuestions into PostgreSQL
        paper_rows = [
            {
                "exam_id": exam.id,
                "job_id": job.id,
                "centre_id": rec["centre"].id,
                "paper_code": rec["paper_code"],
                "question_set_hash": rec["question_set_hash"],
                "total_questions": exam.total_questions,
                "total_marks": exam.total_marks,
                "easy_count": rec["easy_count"],
                "medium_count": rec["medium_count"],
                "hard_count": rec["hard_count"],
                "max_setter_count": rec["max_setter_count"],
                "distinct_setters": rec["distinct_setters"],
                "max_overlap_with_other": int(per_paper_max_ov[idx]),
                "mean_overlap_with_other": round(float(per_paper_mean_ov[idx]), 2),
                "is_valid": True,
                "validation_details": rec["validation_details"],
                "bank_version": bank_version,
                "lifecycle_status": "GENERATED",
                "created_by_user_id": created_by_user_id,
                "creator_username": creator_username,
            }
            for idx, rec in enumerate(generated_records)
        ]

        inserted_paper_ids = list(
            db.scalars(insert(Paper).returning(Paper.id), paper_rows).all()
        )

        # Initialize authoritative PaperVersion v1 rows ('prepared') alongside every generated paper
        pv_rows = [
            {
                "paper_id": pid,
                "exam_id": exam.id,
                "centre_id": rec["centre"].id,
                "version_number": 1,
                "version_code": f"{rec['paper_code']}-V1",
                "status": "prepared",
                "is_current": True,
            }
            for pid, rec in zip(inserted_paper_ids, generated_records)
        ]
        if pv_rows:
            db.execute(insert(PaperVersion).values(pv_rows))

        pq_rows: list[dict[str, Any]] = []
        for paper_id, rec in zip(inserted_paper_ids, generated_records):
            for pos, q in enumerate(rec["questions"], start=1):
                pq_rows.append(
                    {
                        "paper_id": paper_id,
                        "question_id": q.id,
                        "position": pos,
                        "marks": q.marks,
                    }
                )

        # Multi-row INSERT for PaperQuestion (~23 statements for 45,000 rows)
        chunk_size = 2000
        for start in range(0, len(pq_rows), chunk_size):
            db.execute(insert(PaperQuestion).values(pq_rows[start : start + chunk_size]))

        # Bulk increment Question.usage_count in PostgreSQL with a single unnest update
        usage_ids = [questions[i].id for i in range(n_q) if job_usage[i] > 0]
        usage_deltas = [int(job_usage[i]) for i in range(n_q) if job_usage[i] > 0]
        if usage_ids:
            db.execute(
                text(
                    "UPDATE questions AS q "
                    "SET usage_count = q.usage_count + v.delta "
                    "FROM (SELECT unnest(CAST(:ids AS integer[])) AS id, unnest(CAST(:deltas AS integer[])) AS delta) AS v "
                    "WHERE q.id = v.id"
                ),
                {"ids": usage_ids, "deltas": usage_deltas},
            )

        duration_ms = int((time.perf_counter() - t0) * 1000)

        job.status = "completed"
        job.generated_papers = paper_count
        job.progress_pct = 100.0
        job.completed_at = datetime.now(timezone.utc)
        job.duration_ms = duration_ms
        job.validation_summary = {
            "all_papers_valid": True,
            "valid_papers": paper_count,
            "invalid_papers": 0,
            "unique_hashes": len(seen_hashes),
            "centres_assigned": paper_count,
            "hard_constraints": {
                "questions_per_paper": exam.total_questions,
                "questions_per_topic": exam.questions_per_topic,
                "max_per_setter": exam.max_per_setter,
                "marks_per_question": exam.marks_per_question,
                "total_marks": exam.total_marks,
                "difficulty_targets": {
                    "easy": exam.target_easy,
                    "medium": exam.target_medium,
                    "hard": exam.target_hard,
                    "tolerance": exam.difficulty_tolerance,
                },
            },
        }
        job.overlap_metrics = {
            "total_pairs": int(paper_count * (paper_count - 1) // 2),
            "min_overlap": min_ov,
            "max_overlap": max_ov,
            "mean_overlap": round(mean_ov, 3),
            "median_overlap": round(median_ov, 2),
            "p95_overlap": round(p95_ov, 2),
            "std_overlap": round(std_ov, 3),
            "mean_overlap_pct": round((mean_ov / exam.total_questions) * 100.0, 2),
            "max_overlap_pct": round((max_ov / exam.total_questions) * 100.0, 2),
            "configured_max_allowed_overlap": effective_max_overlap,
            "histogram": overlap_histogram,
            "top_pairs": top_pairs,
        }
        job.usage_metrics = {
            "eligible_pool_size": n_q,
            "total_question_slots": paper_count * exam.total_questions,
            "min_usage": min_u,
            "max_usage": max_u,
            "mean_usage": round(mean_u, 3),
            "std_usage": round(std_u, 3),
            "unused_count": unused_count,
            "usage_spread": max_u - min_u,
            "histogram": usage_histogram,
            "topic_balance": topic_usage_balance,
        }

        from app.services.paper_pipeline import enqueue_paper_batch_outbox

        exam.status = "completed"
        exam.active_job_id = job.id
        enqueue_paper_batch_outbox(
            db,
            job=job,
            exam=exam,
            creator_username=creator_username,
            created_by_user_id=created_by_user_id,
            bank_version=bank_version,
        )
        db.commit()
        db.refresh(job)
        return job

    except Exception as exc:
        db.rollback()
        duration_ms = int((time.perf_counter() - t0) * 1000)
        # Re-fetch job & exam cleanly to record failure state
        failed_job = db.get(GenerationJob, job.id)
        failed_exam = db.get(Exam, exam.id)
        if failed_job is not None:
            failed_job.status = "failed"
            failed_job.completed_at = datetime.now(timezone.utc)
            failed_job.duration_ms = duration_ms
            failed_job.error_message = str(exc)
        if failed_exam is not None:
            failed_exam.status = "failed"
        db.commit()
        if isinstance(exc, PaperGenerationError):
            raise
        raise PaperGenerationError(f"Paper generation failed unexpectedly: {exc}") from exc
