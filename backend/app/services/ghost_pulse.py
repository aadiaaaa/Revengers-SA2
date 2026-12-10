"""Stage 3: GHOST PULSE — 3PL IRT Calibration, Response-Time Residuals, Wrong-Answer Collusion & Advisory Signals."""

from __future__ import annotations

from collections import defaultdict
import math
from typing import Any
import uuid

import numpy as np
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Centre,
    Exam,
    ExaminationAssignment,
    PaperQuestion,
    PulseAnalysisRun,
    PulseFinding,
    Question,
    SecurityIncident,
)
from app.services.rbac_service import record_audit_log

DIFF_PRIOR_B = {"easy": -1.1, "medium": 0.0, "hard": 1.15}
IRT_GRID = np.linspace(-3.5, 3.5, 71)


def _normal_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def _irt_3pl_prob(theta: np.ndarray | float, a: float, b: float, c: float) -> np.ndarray | float:
    z = np.clip(-a * (theta - b), -30.0, 30.0)
    return c + (1.0 - c) / (1.0 + np.exp(z))


def _benjamini_hochberg(p_values: list[float]) -> list[float]:
    m = len(p_values)
    if m == 0:
        return []
    indexed = sorted(enumerate(p_values), key=lambda pair: pair[1])
    q_vals = [1.0] * m
    running_min = 1.0
    for rank_idx in range(m - 1, -1, -1):
        orig_idx, p = indexed[rank_idx]
        rank = rank_idx + 1
        val = min(running_min, (p * m) / float(rank))
        running_min = max(0.0, min(1.0, val))
        q_vals[orig_idx] = running_min
    return q_vals


def run_ghost_pulse_analysis(
    db: Session,
    *,
    exam_id: int,
    triggered_by: str = "custodian-admin",
    create_advisory_incidents: bool = True,
) -> dict[str, Any]:
    """
    Execute post-exam statistical integrity analysis:
      - 3PL IRT item parameter estimation with Fisher information uncertainty
      - Student ability & Drasgow l_z person-fit evaluation (protects genuine high scorers)
      - Log response-time residual analysis when real timings exist
      - Paper-difficulty-controlled centre anomaly scoring
      - Distractor-adjusted wrong-answer pair collusion with Benjamini-Hochberg FDR
      - Advisory Sentinel incident emission ONLY (never revokes papers directly)
    """
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail=f"Exam #{exam_id} not found.")

    assignments = list(
        db.scalars(
            select(ExaminationAssignment)
            .where(
                ExaminationAssignment.exam_id == exam.id,
                ExaminationAssignment.submission_status == "submitted",
            )
            .order_by(ExaminationAssignment.id.asc())
        ).all()
    )

    if len(assignments) < 3:
        run = PulseAnalysisRun(
            run_code=f"PULSE-{exam.code}-{uuid.uuid4().hex[:6].upper()}",
            exam_id=exam.id,
            status="insufficient_data",
            submission_count=len(assignments),
            centre_count=len({a.centre_id for a in assignments}),
            question_count=0,
            timing_coverage_pct=0.0,
            flagged_centres_count=0,
            flagged_pairs_count=0,
            summary_json={
                "note": "Minimum 3 submitted examination records required for statistical calibration.",
                "submission_count": len(assignments),
            },
            irt_items_json=[],
            advisory_incident_ids_json=[],
            triggered_by=triggered_by,
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        return _format_run_detail(db, run)

    paper_ids = sorted({a.paper_id for a in assignments if a.paper_id is not None})
    pq_rows = db.execute(
        select(PaperQuestion, Question)
        .join(Question, PaperQuestion.question_id == Question.id)
        .where(PaperQuestion.paper_id.in_(paper_ids))
        .order_by(PaperQuestion.paper_id.asc(), PaperQuestion.position.asc())
    ).all()

    paper_pos_map: dict[int, dict[int, Question]] = defaultdict(dict)
    q_by_id: dict[int, Question] = {}
    for pq, q in pq_rows:
        paper_pos_map[int(pq.paper_id)][int(pq.position)] = q
        q_by_id[int(q.id)] = q

    centre_ids = sorted({a.centre_id for a in assignments})
    centres = {c.id: c for c in db.scalars(select(Centre).where(Centre.id.in_(centre_ids))).all()}

    student_obs: list[dict[str, Any]] = []
    item_records: dict[int, list[tuple[int, str, float | None, float]]] = defaultdict(list)
    wrong_opt_counts: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    wrong_opt_counts_by_ctr: dict[int, dict[int, dict[str, int]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(int))
    )
    timed_items_count = 0
    total_answered_items = 0
    raw_scores_pct: dict[int, float] = {}

    for idx, assign in enumerate(assignments):
        pmap = paper_pos_map.get(assign.paper_id or -1, {})
        resps = assign.responses_json or {}
        timings = assign.question_timings_json or {}
        correct_cnt = 0
        ans_cnt = 0
        items_list: list[tuple[int, int, str, float | None]] = []

        for pos_str, chosen in resps.items():
            if not pos_str.isdigit():
                continue
            q = pmap.get(int(pos_str))
            if q is None:
                continue
            is_corr = 1 if str(chosen).upper() == q.correct_option else 0
            ans_cnt += 1
            correct_cnt += is_corr
            total_answered_items += 1
            t_val: float | None = None
            if pos_str in timings and float(timings[pos_str]) > 0.0:
                t_val = max(0.5, float(timings[pos_str]))
                timed_items_count += 1
            items_list.append((q.id, is_corr, str(chosen).upper(), t_val))
            if is_corr == 0:
                opt_u = str(chosen).upper()
                wrong_opt_counts[q.id][opt_u] += 1
                wrong_opt_counts_by_ctr[q.id][assign.centre_id][opt_u] += 1

        pct = float(correct_cnt) / float(max(1, ans_cnt))
        raw_scores_pct[assign.id] = pct
        student_obs.append(
            {
                "idx": idx,
                "assign": assign,
                "items": items_list,
                "correct_count": correct_cnt,
                "answered_count": ans_cnt,
                "accuracy": pct,
            }
        )
        for qid, is_corr, chosen_opt, t_val in items_list:
            item_records[qid].append((assign.id, chosen_opt, t_val, float(is_corr)))

    if total_answered_items < 10:
        run = PulseAnalysisRun(
            run_code=f"PULSE-{exam.code}-{uuid.uuid4().hex[:6].upper()}",
            exam_id=exam.id,
            status="insufficient_data",
            submission_count=len(assignments),
            centre_count=len(centre_ids),
            question_count=len(item_records),
            timing_coverage_pct=0.0,
            flagged_centres_count=0,
            flagged_pairs_count=0,
            summary_json={"note": "Insufficient answered items (<10) across submissions for IRT calibration."},
            irt_items_json=[],
            advisory_incident_ids_json=[],
            triggered_by=triggered_by,
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        return _format_run_detail(db, run)

    irt_params: dict[int, dict[str, Any]] = {}
    all_raw = np.array(list(raw_scores_pct.values()), dtype=np.float64)
    global_mean_score = float(all_raw.mean())
    global_std_score = float(all_raw.std()) or 0.15

    item_med_log_t: dict[int, float] = {}
    for qid, recs in item_records.items():
        q = q_by_id[qid]
        n_obs = len(recs)
        u_arr = np.array([r[3] for r in recs], dtype=np.float64)
        s_arr = np.array([raw_scores_pct[r[0]] for r in recs], dtype=np.float64)
        p_emp = float(u_arr.mean())
        c_j = 0.25

        prior_b = DIFF_PRIOR_B.get(q.difficulty, 0.0)
        p_adj = max(c_j + 0.04, min(0.96, p_emp))
        emp_b = -math.log((p_adj - c_j) / max(1e-4, 1.0 - p_adj))
        weight_emp = float(n_obs) / float(n_obs + 8.0)
        b_j = float(np.clip(weight_emp * emp_b + (1.0 - weight_emp) * prior_b, -3.2, 3.2))

        r_pb = 0.25
        if n_obs >= 5 and u_arr.std() > 1e-6 and s_arr.std() > 1e-6:
            corr = float(np.corrcoef(u_arr, s_arr)[0, 1])
            if not math.isnan(corr):
                r_pb = corr
        a_j = float(np.clip(0.85 + 1.15 * max(0.0, r_pb), 0.55, 2.2))

        fisher = 0.2
        for aid, _, _, _ in recs:
            th = (raw_scores_pct[aid] - global_mean_score) / global_std_score
            pr = float(_irt_3pl_prob(th, a_j, b_j, c_j))
            fisher += (a_j**2) * ((pr - c_j) ** 2) / max(1e-4, ((1.0 - c_j) ** 2) * pr * (1.0 - pr))
        b_se = round(1.0 / math.sqrt(fisher), 4)

        t_vals = [math.log(r[2]) for r in recs if r[2] is not None]
        if len(t_vals) >= 3:
            item_med_log_t[qid] = float(np.median(t_vals))

        w_map = wrong_opt_counts.get(qid, {})
        w_tot = sum(w_map.values())
        if w_tot >= 4:
            p_same_wrong = sum((cnt / float(w_tot)) ** 2 for cnt in w_map.values())
            p_same_wrong = max(1.0 / 3.0, min(0.85, p_same_wrong))
        else:
            p_same_wrong = 1.0 / 3.0

        irt_params[qid] = {
            "question_id": qid,
            "question_code": q.code,
            "difficulty": q.difficulty,
            "n_obs": n_obs,
            "a": round(a_j, 3),
            "b": round(b_j, 3),
            "c": round(c_j, 3),
            "b_std_err": b_se,
            "empirical_p": round(p_emp, 3),
            "wrong_agreement_prior": round(p_same_wrong, 3),
        }

    diff_med_log_t: dict[str, float] = {}
    for d in ("easy", "medium", "hard"):
        vals = [item_med_log_t[qid] for qid in item_med_log_t if q_by_id[qid].difficulty == d]
        if vals:
            diff_med_log_t[d] = float(np.median(vals))

    student_metrics: dict[int, dict[str, Any]] = {}
    for sobs in student_obs:
        assign: ExaminationAssignment = sobs["assign"]
        items = sobs["items"]
        if not items:
            continue

        total_lp = -0.5 * (IRT_GRID / 1.4) ** 2
        for qid, u_val, _, _ in items:
            p_par = irt_params[qid]
            probs = np.clip(_irt_3pl_prob(IRT_GRID, p_par["a"], p_par["b"], p_par["c"]), 1e-5, 1.0 - 1e-5)
            total_lp += np.log(probs) if u_val == 1 else np.log(1.0 - probs)
        theta_hat = float(IRT_GRID[int(np.argmax(total_lp))])

        l_obs = l_exp = l_var = 0.0
        unexpected_hard_hits = 0
        easy_misses = 0
        for qid, u_val, _, _ in items:
            p_par = irt_params[qid]
            p_val = float(np.clip(_irt_3pl_prob(theta_hat, p_par["a"], p_par["b"], p_par["c"]), 1e-5, 1.0 - 1e-5))
            l_obs += math.log(p_val) if u_val == 1 else math.log(1.0 - p_val)
            l_exp += p_val * math.log(p_val) + (1.0 - p_val) * math.log(1.0 - p_val)
            logit_p = math.log(p_val / (1.0 - p_val))
            l_var += p_val * (1.0 - p_val) * (logit_p ** 2)
            if q_by_id[qid].difficulty == "hard" and u_val == 1 and theta_hat < 0.8:
                unexpected_hard_hits += 1
            if q_by_id[qid].difficulty == "easy" and u_val == 0:
                easy_misses += 1

        z_fit = (l_obs - l_exp) / math.sqrt(max(0.08, l_var))

        timed_list = [(qid, u_val, t_val) for qid, u_val, _, t_val in items if t_val is not None]
        has_timing = len(timed_list) >= max(4, min(8, len(items) // 2))
        fast_items_count = fast_correct_count = fast_hard_hits = 0
        mean_z_rt = 0.0
        fast_leak_signal = 0.0
        rt_classification = "no_timing_telemetry"

        if has_timing:
            z_rts: list[float] = []
            for qid, u_val, t_val in timed_list:
                assert t_val is not None
                base_log_t = item_med_log_t.get(
                    qid,
                    diff_med_log_t.get(q_by_id[qid].difficulty, math.log(45.0)),
                )
                z_rt = (math.log(t_val) - base_log_t) / 0.55
                z_rts.append(z_rt)
                if z_rt <= -1.4:
                    fast_items_count += 1
                    if u_val == 1:
                        fast_correct_count += 1
                        if q_by_id[qid].difficulty == "hard":
                            fast_hard_hits += 1
            mean_z_rt = float(np.mean(z_rts))
            fast_acc = (fast_correct_count / float(fast_items_count)) if fast_items_count > 0 else 0.0
            if fast_items_count >= max(4, len(timed_list) // 3):
                if fast_acc >= 0.78:
                    fast_leak_signal = min(1.0, (fast_items_count / float(len(timed_list))) * fast_acc * 1.15)
                    rt_classification = "fast_high_accuracy"
                elif fast_acc <= 0.45:
                    fast_leak_signal = 0.0
                    rt_classification = "fast_low_accuracy_guessing"
                else:
                    rt_classification = "fast_mixed"
            else:
                rt_classification = "normal_pace"

        paper_baseline_expected = float(
            np.mean(
                [
                    float(_irt_3pl_prob(0.0, irt_params[qid]["a"], irt_params[qid]["b"], irt_params[qid]["c"]))
                    for qid, _, _, _ in items
                ]
            )
        )

        fit_anomaly = max(0.0, min(1.0, (-z_fit - 1.8) / 2.5))
        contradiction_bonus = 0.25 if (unexpected_hard_hits >= 3 and easy_misses >= 2) else 0.0
        combined_student_risk = round(
            min(1.0, 0.50 * fast_leak_signal + 0.45 * fit_anomaly + contradiction_bonus),
            4,
        )

        student_metrics[assign.id] = {
            "assignment_id": assign.id,
            "student_id": assign.student_id,
            "centre_id": assign.centre_id,
            "paper_id": assign.paper_id,
            "answered_count": sobs["answered_count"],
            "accuracy": round(sobs["accuracy"], 4),
            "paper_baseline_expected": round(paper_baseline_expected, 4),
            "theta_hat": round(theta_hat, 3),
            "person_fit_z": round(z_fit, 3),
            "has_timing": has_timing,
            "mean_z_rt": round(mean_z_rt, 3),
            "fast_items_count": fast_items_count,
            "fast_correct_count": fast_correct_count,
            "fast_hard_hits": fast_hard_hits,
            "rt_classification": rt_classification,
            "fast_leak_signal": round(fast_leak_signal, 4),
            "risk_score": combined_student_risk,
        }

    by_centre_obs: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for sobs in student_obs:
        if sobs["assign"].id in student_metrics:
            by_centre_obs[sobs["assign"].centre_id].append(sobs)

    raw_pair_candidates: list[dict[str, Any]] = []
    for cid, c_list in by_centre_obs.items():
        if len(c_list) < 2:
            continue
        item_maps = [
            (sobs["assign"], {qid: (is_corr, opt) for qid, is_corr, opt, _ in sobs["items"]})
            for sobs in c_list
        ]
        for i in range(len(item_maps)):
            a1, m1 = item_maps[i]
            for k in range(i + 1, len(item_maps)):
                a2, m2 = item_maps[k]
                shared_qids = set(m1.keys()) & set(m2.keys())
                if len(shared_qids) < 5:
                    continue
                both_wrong_qids: list[int] = []
                same_wrong_qids: list[int] = []
                exp_same = var_same = 0.0
                for qid in shared_qids:
                    c1, opt1 = m1[qid]
                    c2, opt2 = m2[qid]
                    if c1 == 0 and c2 == 0:
                        both_wrong_qids.append(qid)
                        # Leave-one-centre-out null distractor concentration so a colluding room doesn't inflate its own null
                        tot_map = wrong_opt_counts.get(qid, {})
                        ctr_map = wrong_opt_counts_by_ctr.get(qid, {}).get(cid, {})
                        other_w = {opt: tot_map.get(opt, 0) - ctr_map.get(opt, 0) for opt in ("A", "B", "C", "D")}
                        other_tot = sum(v for v in other_w.values() if v > 0)
                        if other_tot >= 4:
                            p_m = max(
                                1.0 / 3.0,
                                min(0.85, sum((v / float(other_tot)) ** 2 for v in other_w.values() if v > 0)),
                            )
                        else:
                            p_m = 1.0 / 3.0
                        exp_same += p_m
                        var_same += p_m * (1.0 - p_m)
                        if opt1 == opt2:
                            same_wrong_qids.append(qid)

                n_both_wrong = len(both_wrong_qids)
                n_same_wrong = len(same_wrong_qids)
                if n_both_wrong < 4 or n_same_wrong < 4:
                    p_val = 1.0
                    z_pair = 0.0
                else:
                    sd = math.sqrt(max(0.25, var_same))
                    z_pair = max(0.0, (n_same_wrong - 0.5 - exp_same) / sd)
                    p_val = max(1e-12, _normal_sf(z_pair))

                raw_pair_candidates.append(
                    {
                        "centre_id": cid,
                        "student_a_id": a1.student_id,
                        "student_b_id": a2.student_id,
                        "shared_questions": len(shared_qids),
                        "both_wrong_count": n_both_wrong,
                        "same_wrong_count": n_same_wrong,
                        "expected_same_wrong": round(exp_same, 2),
                        "z_score": round(z_pair, 3),
                        "p_value": p_val,
                    }
                )

    q_vals = _benjamini_hochberg([p["p_value"] for p in raw_pair_candidates])
    flagged_pairs: list[dict[str, Any]] = []
    pairs_by_centre: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for item, q_val in zip(raw_pair_candidates, q_vals):
        item["fdr_q_value"] = round(q_val, 6)
        is_sig = (
            item["same_wrong_count"] >= 4
            and (item["same_wrong_count"] - item["expected_same_wrong"]) >= 2.0
            and q_val < 0.05
            and item["z_score"] >= 2.2
        )
        item["is_significant"] = is_sig
        if is_sig:
            flagged_pairs.append(item)
            pairs_by_centre[item["centre_id"]].append(item)

    centre_summaries: list[dict[str, Any]] = []
    other_centres_acc_residuals: dict[int, float] = {}
    for cid, c_list in by_centre_obs.items():
        mets = [student_metrics[s["assign"].id] for s in c_list]
        obs_acc = float(np.mean([m["accuracy"] for m in mets]))
        exp_acc = float(np.mean([m["paper_baseline_expected"] for m in mets]))
        other_centres_acc_residuals[cid] = obs_acc - exp_acc

    global_res_mean = float(np.mean(list(other_centres_acc_residuals.values()))) if other_centres_acc_residuals else 0.0
    global_res_std = float(np.std(list(other_centres_acc_residuals.values()))) or 0.08

    advisory_incidents: list[int] = []
    findings_to_persist: list[PulseFinding] = []
    flagged_centres_count = 0

    for cid, c_list in by_centre_obs.items():
        ctr = centres.get(cid)
        mets = [student_metrics[s["assign"].id] for s in c_list]
        n_sub = len(mets)
        obs_acc = float(np.mean([m["accuracy"] for m in mets]))
        exp_acc = float(np.mean([m["paper_baseline_expected"] for m in mets]))
        acc_residual = obs_acc - exp_acc
        z_acc_ctr = (acc_residual - global_res_mean) / max(0.06, global_res_std)

        mean_fit_z = float(np.mean([m["person_fit_z"] for m in mets]))
        mean_fast_leak = float(np.mean([m["fast_leak_signal"] for m in mets]))
        aberrant_stu_frac = float(np.mean([1.0 if m["risk_score"] >= 0.45 else 0.0 for m in mets]))
        sig_pair_cnt = len(pairs_by_centre.get(cid, []))

        collusion_component = min(1.0, sig_pair_cnt / max(1.0, 0.25 * n_sub))
        fit_component = max(0.0, min(1.0, (-mean_fit_z - 1.0) / 2.2))
        leak_speed_component = min(1.0, mean_fast_leak * 1.4)
        residual_bonus = (
            max(0.0, min(0.25, (z_acc_ctr - 1.6) * 0.15))
            if (sig_pair_cnt > 0 or mean_fast_leak >= 0.35 or mean_fit_z <= -1.3)
            else 0.0
        )

        ctr_risk = round(
            min(
                1.0,
                0.40 * leak_speed_component
                + 0.30 * collusion_component
                + 0.25 * fit_component
                + 0.20 * aberrant_stu_frac
                + residual_bonus,
            ),
            4,
        )

        is_flagged_ctr = ctr_risk >= 0.45 and n_sub >= 3
        if is_flagged_ctr:
            flagged_centres_count += 1
        sev = "critical" if ctr_risk >= 0.78 else ("high" if ctr_risk >= 0.58 else ("medium" if ctr_risk >= 0.42 else "low"))
        ctr_p = max(1e-12, _normal_sf(max(0.0, z_acc_ctr))) if is_flagged_ctr else 0.5

        csum = {
            "centre_id": cid,
            "centre_code": ctr.code if ctr else f"CTR-{cid}",
            "centre_name": ctr.name if ctr else "",
            "submission_count": n_sub,
            "observed_accuracy": round(obs_acc, 4),
            "paper_difficulty_expected_accuracy": round(exp_acc, 4),
            "difficulty_controlled_residual": round(acc_residual, 4),
            "centre_residual_z": round(z_acc_ctr, 3),
            "mean_person_fit_z": round(mean_fit_z, 3),
            "mean_fast_leak_signal": round(mean_fast_leak, 4),
            "aberrant_student_fraction": round(aberrant_stu_frac, 4),
            "significant_collusion_pairs": sig_pair_cnt,
            "risk_score": ctr_risk,
            "severity": sev,
            "flagged": is_flagged_ctr,
        }
        centre_summaries.append(csum)

        if is_flagged_ctr:
            findings_to_persist.append(
                PulseFinding(
                    finding_code=f"PLSF-CTR-{cid}-{uuid.uuid4().hex[:6].upper()}",
                    run_id=0,
                    exam_id=exam.id,
                    finding_type="centre_anomaly",
                    centre_id=cid,
                    risk_score=ctr_risk,
                    z_score=round(z_acc_ctr, 3),
                    p_value=ctr_p,
                    fdr_q_value=ctr_p,
                    severity=sev,
                    review_status="advisory",
                    details_json=csum,
                )
            )
            if create_advisory_incidents:
                inc = SecurityIncident(
                    incident_uid=str(uuid.uuid4()),
                    incident_code=f"PULSE-ADV-{ctr.code if ctr else cid}-{uuid.uuid4().hex[:5].upper()}",
                    centre_id=cid,
                    exam_id=exam.id,
                    title=f"GHOST PULSE Advisory Statistical Anomaly at {ctr.code if ctr else cid}",
                    summary=(
                        f"Post-exam statistical analysis detected converging anomaly indicators "
                        f"(risk={ctr_risk:.2f}, fast_leak={mean_fast_leak:.2f}, pairs={sig_pair_cnt}). "
                        f"ADVISORY ONLY — requires human verification; never triggers automatic revocation."
                    ),
                    category="statistical_anomaly_advisory",
                    severity="high" if sev in ("high", "critical") else "medium",
                    escalation_level=2 if sev in ("high", "critical") else 1,
                    escalation_label="warning_2" if sev in ("high", "critical") else "warning_1",
                    status="open",
                    event_count=1,
                    flagged_centre=False,
                    confirmed_compromise=False,
                )
                db.add(inc)
                db.flush()
                advisory_incidents.append(inc.id)

    for pair in flagged_pairs:
        findings_to_persist.append(
            PulseFinding(
                finding_code=f"PLSF-PAIR-{pair['centre_id']}-{uuid.uuid4().hex[:6].upper()}",
                run_id=0,
                exam_id=exam.id,
                finding_type="collusion_pair",
                centre_id=pair["centre_id"],
                student_id=pair["student_a_id"],
                partner_student_id=pair["student_b_id"],
                risk_score=round(min(1.0, pair["z_score"] / 5.0), 4),
                z_score=pair["z_score"],
                p_value=pair["p_value"],
                fdr_q_value=pair["fdr_q_value"],
                severity="high" if pair["z_score"] >= 3.5 else "medium",
                review_status="advisory",
                details_json=pair,
            )
        )

    for m in student_metrics.values():
        if m["risk_score"] >= 0.45:
            findings_to_persist.append(
                PulseFinding(
                    finding_code=f"PLSF-STU-{m['student_id']}-{uuid.uuid4().hex[:6].upper()}",
                    run_id=0,
                    exam_id=exam.id,
                    finding_type="student_person_fit",
                    centre_id=m["centre_id"],
                    student_id=m["student_id"],
                    risk_score=m["risk_score"],
                    z_score=m["person_fit_z"],
                    p_value=max(1e-9, _normal_sf(max(0.0, -m["person_fit_z"]))),
                    fdr_q_value=max(1e-9, _normal_sf(max(0.0, -m["person_fit_z"]))),
                    severity="high" if m["risk_score"] >= 0.7 else "medium",
                    review_status="advisory",
                    details_json=m,
                )
            )

    timing_cov = round((timed_items_count / float(max(1, total_answered_items))) * 100.0, 2)
    run_row = PulseAnalysisRun(
        run_code=f"PULSE-{exam.code}-{uuid.uuid4().hex[:6].upper()}",
        exam_id=exam.id,
        status="completed",
        submission_count=len(assignments),
        centre_count=len(centre_ids),
        question_count=len(irt_params),
        timing_coverage_pct=timing_cov,
        flagged_centres_count=flagged_centres_count,
        flagged_pairs_count=len(flagged_pairs),
        summary_json={
            "timing_telemetry_available": timed_items_count > 0,
            "timing_coverage_pct": timing_cov,
            "policy_notice": "Statistical evidence is strictly advisory; papers and students are never automatically sanctioned without corroborated evidence.",
            "centre_summaries": sorted(centre_summaries, key=lambda x: x["risk_score"], reverse=True),
            "student_metrics": list(student_metrics.values()),
        },
        irt_items_json=list(irt_params.values())[:200],
        advisory_incident_ids_json=advisory_incidents,
        triggered_by=triggered_by,
    )
    db.add(run_row)
    db.flush()

    for f in findings_to_persist:
        f.run_id = run_row.id
        db.add(f)

    record_audit_log(
        db,
        action="ghost_pulse_analysis_run",
        resource_type="pulse_analysis_run",
        resource_id=run_row.run_code,
        actor_username=triggered_by,
        actor_role="SUPER_ADMIN",
        outcome="success",
        details={
            "exam_id": exam.id,
            "submissions": len(assignments),
            "flagged_centres": flagged_centres_count,
            "flagged_pairs": len(flagged_pairs),
            "advisory_incidents": len(advisory_incidents),
        },
    )
    db.commit()
    db.refresh(run_row)
    return _format_run_detail(db, run_row)


def _format_run_detail(db: Session, run: PulseAnalysisRun) -> dict[str, Any]:
    findings = list(
        db.scalars(
            select(PulseFinding)
            .where(PulseFinding.run_id == run.id)
            .order_by(PulseFinding.risk_score.desc(), PulseFinding.id.asc())
        ).all()
    )
    return {
        "id": run.id,
        "run_code": run.run_code,
        "exam_id": run.exam_id,
        "status": run.status,
        "submission_count": run.submission_count,
        "centre_count": run.centre_count,
        "question_count": run.question_count,
        "timing_coverage_pct": run.timing_coverage_pct,
        "flagged_centres_count": run.flagged_centres_count,
        "flagged_pairs_count": run.flagged_pairs_count,
        "summary": run.summary_json,
        "irt_items": run.irt_items_json,
        "advisory_incident_ids": run.advisory_incident_ids_json,
        "triggered_by": run.triggered_by,
        "created_at": run.created_at.isoformat(),
        "findings": [
            {
                "id": f.id,
                "finding_code": f.finding_code,
                "finding_type": f.finding_type,
                "centre_id": f.centre_id,
                "student_id": f.student_id,
                "partner_student_id": f.partner_student_id,
                "risk_score": f.risk_score,
                "z_score": f.z_score,
                "p_value": f.p_value,
                "fdr_q_value": f.fdr_q_value,
                "severity": f.severity,
                "review_status": f.review_status,
                "details": f.details_json,
                "reviewed_by": f.reviewed_by,
                "review_note": f.review_note,
            }
            for f in findings
        ],
    }


def review_pulse_finding(
    db: Session,
    *,
    finding_id: int,
    decision: str,
    note: str,
    reviewer_username: str,
) -> dict[str, Any]:
    finding = db.get(PulseFinding, finding_id)
    if finding is None:
        raise HTTPException(status_code=404, detail="GHOST PULSE finding not found.")
    if decision not in ("confirmed_review", "dismissed"):
        raise HTTPException(status_code=422, detail="decision must be 'confirmed_review' or 'dismissed'.")
    finding.review_status = decision
    finding.reviewed_by = reviewer_username
    finding.review_note = note.strip()
    record_audit_log(
        db,
        action="ghost_pulse_finding_reviewed",
        resource_type="pulse_finding",
        resource_id=finding.finding_code,
        actor_username=reviewer_username,
        actor_role="INVESTIGATOR",
        centre_id=finding.centre_id,
        outcome="success",
        details={"decision": decision, "note": note.strip()},
    )
    db.commit()
    db.refresh(finding)
    return {
        "id": finding.id,
        "finding_code": finding.finding_code,
        "review_status": finding.review_status,
        "reviewed_by": finding.reviewed_by,
        "review_note": finding.review_note,
    }
