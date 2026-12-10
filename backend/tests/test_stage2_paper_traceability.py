from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete, select

from app.database import get_session_factory
from app.main import app
from app.models import (
    Centre,
    Exam,
    GenerationJob,
    GenerationOutbox,
    LeakMatchReport,
    Paper,
    PaperManifestCommit,
    PaperManifestLeaf,
    PaperQuestion,
    PaperVersion,
    Question,
    Setter,
    Topic,
)
from app.services.paper_generator import PaperGenerationError, generate_papers_for_job
from app.services.paper_traceability import (
    commit_paper_manifests,
    compute_exam_overlap_analysis,
    get_manifest_inclusion_proof,
    match_leaked_questions,
)
from app.services.rbac_service import seed_dev_rbac_accounts


def _login(client: TestClient, username: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"identifier": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _hdr(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


def _cleanup_stage2(db, exam_ids: list[int], anchor_dir: Path) -> None:
    for eid in exam_ids:
        db.execute(delete(LeakMatchReport).where(LeakMatchReport.exam_id == eid))
        commits = list(db.scalars(select(PaperManifestCommit).where(PaperManifestCommit.exam_id == eid)).all())
        for c in commits:
            db.execute(delete(PaperManifestLeaf).where(PaperManifestLeaf.commit_id == c.id))
            if c.external_anchor_ref:
                Path(c.external_anchor_ref).unlink(missing_ok=True)
        db.execute(delete(PaperManifestCommit).where(PaperManifestCommit.exam_id == eid))
        db.execute(delete(GenerationOutbox).where(GenerationOutbox.exam_id == eid))
        db.execute(delete(PaperVersion).where(PaperVersion.exam_id == eid))
        p_ids = list(db.scalars(select(Paper.id).where(Paper.exam_id == eid)).all())
        if p_ids:
            db.execute(delete(PaperQuestion).where(PaperQuestion.paper_id.in_(p_ids)))
            db.execute(delete(Paper).where(Paper.id.in_(p_ids)))
        db.execute(delete(GenerationJob).where(GenerationJob.exam_id == eid))
        db.execute(delete(Exam).where(Exam.id == eid))
    db.commit()
    shutil.rmtree(anchor_dir, ignore_errors=True)


def test_stage2_provable_paper_traceability_end_to_end() -> None:
    SessionFactory = get_session_factory()
    tmp_anchor = Path(tempfile.mkdtemp(prefix="gp_stage2_anchor_"))
    created_exam_ids: list[int] = []

    try:
        with SessionFactory() as db:
            seed_dev_rbac_accounts(db)
            topics = list(db.scalars(select(Topic).where(Topic.is_active.is_(True)).order_by(Topic.id.asc())).all())
            centres = list(db.scalars(select(Centre).where(Centre.is_active.is_(True)).order_by(Centre.id.asc()).limit(12)).all())
            assert len(topics) >= 10 and len(centres) >= 10

            # 1. Generate an isolated 10-paper exam using the real constraint-aware Paper Factory
            # and verify max_allowed_overlap ceiling enforcement
            suffix = uuid.uuid4().hex[:6].upper()
            exam_ok = Exam(
                code=f"GP-TR2-{suffix}",
                title="Stage 2 Traceability Exam",
                total_questions=90,
                questions_per_topic=9,
                max_per_setter=6,
                marks_per_question=1,
                total_marks=90,
                target_centres=10,
                target_easy=27,
                target_medium=45,
                target_hard=18,
                difficulty_tolerance=0,
                max_allowed_overlap=10,
                status="configured",
            )
            db.add(exam_ok)
            db.flush()
            created_exam_ids.append(exam_ok.id)

            job_ok = GenerationJob(
                exam_id=exam_ok.id,
                status="pending",
                seed=202609,
                max_allowed_overlap=10,
                requested_papers=10,
                generated_papers=0,
                progress_pct=0.0,
            )
            db.add(job_ok)
            db.commit()

            done_job = generate_papers_for_job(
                db,
                exam_ok,
                job_ok,
                seed=202609,
                paper_count=10,
                max_allowed_overlap=10,
            )
            assert done_job.status == "completed"
            assert done_job.overlap_metrics["max_overlap"] <= 10

            # 1b. Verify impossibility fails loudly when max_allowed_overlap is mathematically impossible
            # across many papers sharing active pool (e.g. 50 papers with max_allowed_overlap=0 vs 300 questions/topic)
            exam_imp = Exam(
                code=f"GP-IMP-{suffix}",
                title="Stage 2 Impossible Overlap Ceiling",
                total_questions=90,
                questions_per_topic=9,
                max_per_setter=6,
                marks_per_question=1,
                total_marks=90,
                target_centres=50,
                target_easy=27,
                target_medium=45,
                target_hard=18,
                difficulty_tolerance=0,
                max_allowed_overlap=0,
                status="configured",
            )
            db.add(exam_imp)
            db.flush()
            created_exam_ids.append(exam_imp.id)
            job_imp = GenerationJob(
                exam_id=exam_imp.id,
                status="pending",
                seed=202611,
                max_allowed_overlap=0,
                requested_papers=50,
                generated_papers=0,
                progress_pct=0.0,
            )
            db.add(job_imp)
            db.commit()

            with pytest.raises(PaperGenerationError):
                generate_papers_for_job(
                    db,
                    exam_imp,
                    job_imp,
                    seed=202611,
                    paper_count=50,
                    max_allowed_overlap=0,
                )

            # 2. Compute overlap stats & commit pre-exam Manifest Merkle Root
            stats = compute_exam_overlap_analysis(db, exam_id=exam_ok.id)
            assert stats["paper_count"] == 10
            assert stats["total_pairs"] == 45
            assert stats["all_full_papers_unique"] is True
            assert stats["provable_uniqueness_k"] == stats["max_overlap"] + 1

            commit = commit_paper_manifests(
                db,
                exam_id=exam_ok.id,
                committed_by="pytest-stage2",
                archive_dir=tmp_anchor,
            )
            assert Path(commit.external_anchor_ref).exists()
            assert commit.leaf_count == 10

            papers = list(db.scalars(select(Paper).where(Paper.exam_id == exam_ok.id).order_by(Paper.id.asc())).all())
            target_paper = papers[0]
            proof = get_manifest_inclusion_proof(db, commit_id=commit.id, centre_id=target_paper.centre_id)
            assert proof["inclusion_verified"] is True
            assert proof["external_anchor_exists"] is True
            assert proof["external_signature_verified"] is True

            # Tamper test: modify a leaf hash in memory check / file anchor
            orig_anchor = Path(commit.external_anchor_ref).read_text(encoding="utf-8")
            tampered = json.loads(orig_anchor)
            tampered["commitment"]["merkle_root"] = "0" * 64
            Path(commit.external_anchor_ref).write_text(json.dumps(tampered), encoding="utf-8")
            tamper_proof = get_manifest_inclusion_proof(db, commit_id=commit.id, centre_id=target_paper.centre_id)
            assert tamper_proof["external_signature_verified"] is False
            Path(commit.external_anchor_ref).write_text(orig_anchor, encoding="utf-8")

            # 3. Leak matching scenarios
            q_target = list(
                db.scalars(
                    select(Question)
                    .join(PaperQuestion, PaperQuestion.question_id == Question.id)
                    .where(PaperQuestion.paper_id == target_paper.id)
                    .order_by(PaperQuestion.position.asc())
                ).all()
            )
            k_thresh = stats["provable_uniqueness_k"]
            leak_stems = [q.stem[: max(24, len(q.stem) // 2)] for q in q_target[: max(k_thresh, 12)]]

            # 3a. Unique attribution via normalized text excerpts
            unique_res = match_leaked_questions(
                db,
                exam_id=exam_ok.id,
                leaked_texts=leak_stems,
                commit_id=commit.id,
                actor_username="investigator1",
            )
            assert unique_res["attribution_status"] == "unique_match"
            assert unique_res["merkle_proof_verified"] is True
            assert unique_res["ranked_candidates"][0]["centre_id"] == target_paper.centre_id
            assert unique_res["ranked_candidates"][0]["contradiction_count"] == 0

            # 3b. Ambiguous partial leak if we pick a question shared across multiple papers
            q_usage = {}
            all_links = db.execute(
                select(PaperQuestion.paper_id, PaperQuestion.question_id).where(PaperQuestion.paper_id.in_([p.id for p in papers]))
            ).all()
            for _, qid in all_links:
                q_usage[qid] = q_usage.get(qid, 0) + 1
            shared_qid = next((qid for qid, cnt in q_usage.items() if cnt >= 2), None)
            if shared_qid is not None:
                amb_res = match_leaked_questions(
                    db,
                    exam_id=exam_ok.id,
                    question_ids=[shared_qid],
                    commit_id=commit.id,
                )
                assert amb_res["attribution_status"] == "ambiguous_multiple"
                assert amb_res["consistent_candidate_count"] >= 2

            # 3c. Mixed/colluding leak across disjoint questions of paper[0] and paper[1]
            p0_qids = {qid for pid, qid in all_links if pid == papers[0].id}
            p1_qids = {qid for pid, qid in all_links if pid == papers[1].id}
            only_p0 = next(iter(p0_qids - p1_qids))
            only_p1 = next(iter(p1_qids - p0_qids))
            mixed_res = match_leaked_questions(
                db,
                exam_id=exam_ok.id,
                question_ids=[only_p0, only_p1],
                commit_id=commit.id,
            )
            # Only flag no_consistent_match if no single paper happens to hold both
            papers_holding_both = sum(
                1 for p in papers if only_p0 in {q for pid, q in all_links if pid == p.id} and only_p1 in {q for pid, q in all_links if pid == p.id}
            )
            if papers_holding_both == 0:
                assert mixed_res["attribution_status"] == "no_consistent_match"
                assert mixed_res["ranked_candidates"][0]["contradiction_count"] >= 1

            # 4. API + RBAC verification (Investigator allowed, Centre Admin denied 403, file upload works)
            client = TestClient(app)
            inv_tok = _login(client, "investigator1", "GhostForensics!2026")
            ctr_tok = _login(client, "centre1", "GhostCentre!2026")

            stats_r = client.get(f"/api/traceability/exams/{exam_ok.id}/overlap-stats", headers=_hdr(inv_tok))
            assert stats_r.status_code == 200
            assert stats_r.json()["paper_count"] == 10

            deny_r = client.get(f"/api/traceability/exams/{exam_ok.id}/overlap-stats", headers=_hdr(ctr_tok))
            assert deny_r.status_code == 403

            leak_txt_payload = "\n".join(leak_stems).encode("utf-8")
            up_r = client.post(
                f"/api/traceability/exams/{exam_ok.id}/match-leak-upload",
                headers=_hdr(inv_tok),
                files={"file": ("leak_sample.txt", leak_txt_payload, "text/plain")},
            )
            assert up_r.status_code == 200
            assert up_r.json()["attribution_status"] == "unique_match"
            assert up_r.json()["extraction_method"] == "utf8_text_parse"

    finally:
        with SessionFactory() as db_clean:
            _cleanup_stage2(db_clean, created_exam_ids, tmp_anchor)
