from __future__ import annotations

from collections import Counter
import io

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.database import get_session_factory
from app.models import Centre, Exam, GenerationJob, Paper, PaperQuestion, Question, Setter, Topic


def test_health_postgres(client: TestClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["db_state"] == "online"
    assert data["migrations_current"] is True
    assert data["alembic_revision"] == data["alembic_head"]
    assert data["database"] == "postgresql"
    assert "PostgreSQL" in data["postgres_version"]


def test_seed_benchmark_dataset(admin_client) -> None:
    resp = admin_client.post("/api/factory/seed-benchmark?reset=true")
    assert resp.status_code == 200
    data = resp.json()
    assert data["seeded"] is True
    assert data["topics"] == 10
    assert data["setters"] == 40
    assert data["questions"] == 3000
    assert data["centres"] == 500

    # Verify DB totals via dashboard overview
    ov = admin_client.get("/api/dashboard/overview")
    assert ov.status_code == 200
    ov_data = ov.json()
    assert ov_data["bank_totals"]["total_questions"] == 3000
    assert ov_data["bank_totals"]["active_topics"] == 10
    assert ov_data["bank_totals"]["active_setters"] == 40
    assert ov_data["bank_totals"]["active_centres"] == 500
    assert ov_data["validation_snapshot"]["is_valid"] is True


def test_generate_500_papers_and_verify_all_constraints(admin_client) -> None:
    exams = admin_client.get("/api/exams").json()
    assert len(exams) >= 1
    exam = exams[0]

    # Pre-flight validation
    val_resp = admin_client.get(f"/api/exams/{exam['id']}/validate")
    assert val_resp.status_code == 200
    assert val_resp.json()["is_valid"] is True

    # Generate 500 papers synchronously
    gen_resp = admin_client.post(
        "/api/factory/generate",
        json={"exam_id": exam["id"], "seed": 202601, "paper_count": 500, "run_async": False},
    )
    assert gen_resp.status_code == 201, gen_resp.text
    job = gen_resp.json()
    print(
        f"\n[BENCHMARK] 500 papers generated & persisted in {job['duration_ms']} ms | "
        f"usage={job['usage_metrics']['min_usage']}..{job['usage_metrics']['max_usage']} "
        f"(mean={job['usage_metrics']['mean_usage']}, std={job['usage_metrics']['std_usage']}) | "
        f"overlap=min:{job['overlap_metrics']['min_overlap']}, "
        f"mean:{job['overlap_metrics']['mean_overlap']}, "
        f"p95:{job['overlap_metrics']['p95_overlap']}, "
        f"max:{job['overlap_metrics']['max_overlap']}"
    )
    assert job["status"] == "completed"
    assert job["requested_papers"] == 500
    assert job["generated_papers"] == 500
    assert job["validation_summary"]["all_papers_valid"] is True
    assert job["validation_summary"]["unique_hashes"] == 500
    assert job["validation_summary"]["centres_assigned"] == 500

    # Global usage balance assertions
    usage_metrics = job["usage_metrics"]
    assert usage_metrics["eligible_pool_size"] == 3000
    assert usage_metrics["total_question_slots"] == 45000
    assert usage_metrics["unused_count"] == 0
    assert abs(usage_metrics["mean_usage"] - 15.0) < 0.01
    assert usage_metrics["usage_spread"] <= 3, f"Expected tight usage spread, got {usage_metrics}"

    # Pairwise overlap assertions
    overlap_metrics = job["overlap_metrics"]
    assert overlap_metrics["total_pairs"] == 124750
    assert overlap_metrics["mean_overlap"] < 3.5
    assert overlap_metrics["max_overlap"] < 15

    # Verify directly in PostgreSQL across ALL 500 papers and 45,000 paper_questions
    session_factory = get_session_factory()
    with session_factory() as db:
        papers = db.scalars(select(Paper).where(Paper.job_id == job["id"])).all()
        assert len(papers) == 500

        # Centre assignment correctness: 500 distinct active centres
        centre_ids = [p.centre_id for p in papers]
        assert len(set(centre_ids)) == 500

        # Paper uniqueness: 500 distinct question_set_hash and paper_code
        assert len({p.question_set_hash for p in papers}) == 500
        assert len({p.paper_code for p in papers}) == 500

        active_topic_ids = set(db.scalars(select(Topic.id).where(Topic.is_active.is_(True))).all())
        assert len(active_topic_ids) == 10

        pq_rows = db.execute(
            select(
                PaperQuestion.paper_id,
                PaperQuestion.question_id,
                PaperQuestion.marks,
                Question.topic_id,
                Question.setter_id,
                Question.difficulty,
            )
            .join(Question, PaperQuestion.question_id == Question.id)
            .join(Paper, PaperQuestion.paper_id == Paper.id)
            .where(Paper.job_id == job["id"])
        ).all()
        assert len(pq_rows) == 45000

        per_paper_q: dict[int, list[int]] = {}
        per_paper_topics: dict[int, Counter[int]] = {}
        per_paper_setters: dict[int, Counter[int]] = {}
        per_paper_diffs: dict[int, Counter[str]] = {}
        per_paper_marks: dict[int, int] = {}

        for pid, qid, marks, tid, sid, diff in pq_rows:
            per_paper_q.setdefault(pid, []).append(qid)
            per_paper_topics.setdefault(pid, Counter())[tid] += 1
            per_paper_setters.setdefault(pid, Counter())[sid] += 1
            per_paper_diffs.setdefault(pid, Counter())[diff] += 1
            per_paper_marks[pid] = per_paper_marks.get(pid, 0) + marks

        for p in papers:
            q_list = per_paper_q[p.id]
            # Exactly 90 questions, no duplicates, 90 marks
            assert len(q_list) == 90
            assert len(set(q_list)) == 90
            assert per_paper_marks[p.id] == 90

            # Exactly 9 per topic across all 10 topics
            t_counts = per_paper_topics[p.id]
            assert set(t_counts.keys()) == active_topic_ids
            assert all(cnt == 9 for cnt in t_counts.values())

            # Maximum 6 per setter
            s_counts = per_paper_setters[p.id]
            assert max(s_counts.values()) <= 6

            # Exact difficulty distribution (27E, 45M, 18H)
            d_counts = per_paper_diffs[p.id]
            assert d_counts["easy"] == exam["target_easy"]
            assert d_counts["medium"] == exam["target_medium"]
            assert d_counts["hard"] == exam["target_hard"]


def test_paper_explorer_and_detail_endpoints(admin_client) -> None:
    list_resp = admin_client.get("/api/papers?page=1&page_size=10&search=CTR-001")
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    assert len(items) >= 1
    first = items[0]
    assert first["centre_code"] == "CTR-001"
    assert first["total_questions"] == 90

    detail_resp = admin_client.get(f"/api/papers/{first['id']}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert len(detail["questions"]) == 90
    assert len(detail["topic_breakdown"]) == 10
    assert all(tb["count"] == 9 for tb in detail["topic_breakdown"])
    assert all(sb["count"] <= 6 for sb in detail["setter_breakdown"])
    assert len(detail["nearest_neighbors"]) > 0


def test_question_crud_and_csv_import(admin_client) -> None:
    topics = admin_client.get("/api/topics").json()
    setters = admin_client.get("/api/setters").json()
    t = topics[0]
    s = setters[0]

    # Create single question
    create_resp = admin_client.post(
        "/api/questions",
        json={
            "code": "Q-CUSTOM-9001",
            "topic_id": t["id"],
            "setter_id": s["id"],
            "stem": "Custom verification question evaluating graph reachability invariant.",
            "option_a": "Reachable in O(V+E)",
            "option_b": "Requires O(V^3)",
            "option_c": "Undecidable",
            "option_d": "Exponential space",
            "correct_option": "A",
            "difficulty": "medium",
            "marks": 1,
            "status": "active",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["code"] == "Q-CUSTOM-9001"

    # CSV bulk import (1 new + 1 duplicate stem)
    csv_body = (
        "code,topic_code,setter_code,stem,option_a,option_b,option_c,option_d,correct_option,difficulty,marks,status\n"
        f"Q-CSV-9002,{t['code']},{s['code']},CSV imported question testing deterministic hash dedup.,A1,B1,C1,D1,B,easy,1,active\n"
        f"Q-CSV-DUP,{t['code']},{s['code']},Custom verification question evaluating graph reachability invariant.,A1,B1,C1,D1,A,medium,1,active\n"
    )
    imp_resp = admin_client.post(
        "/api/questions/import",
        files={"file": ("batch.csv", io.BytesIO(csv_body.encode("utf-8")), "text/csv")},
    )
    assert imp_resp.status_code == 200
    imp_data = imp_resp.json()
    assert imp_data["inserted"] == 1
    assert imp_data["skipped_duplicates"] == 1
    assert imp_data["errors"] == []


def test_generation_failure_handling_on_impossible_constraints(admin_client) -> None:
    # Create an exam requiring more centres than exist (600 > 500) -> must fail cleanly & persist failed job
    bad_exam_resp = admin_client.post(
        "/api/exams",
        json={
            "code": "EXAM-FAIL-TEST",
            "title": "Impossible Constraint Exam",
            "total_questions": 90,
            "questions_per_topic": 9,
            "max_per_setter": 6,
            "marks_per_question": 1,
            "total_marks": 90,
            "target_centres": 600,
            "target_easy": 27,
            "target_medium": 45,
            "target_hard": 18,
            "difficulty_tolerance": 0,
        },
    )
    assert bad_exam_resp.status_code == 201
    bad_exam = bad_exam_resp.json()

    val_resp = admin_client.get(f"/api/exams/{bad_exam['id']}/validate")
    assert val_resp.status_code == 200
    val_data = val_resp.json()
    assert val_data["is_valid"] is False
    assert any(issue["code"] == "INSUFFICIENT_CENTRES" for issue in val_data["issues"])

    gen_resp = admin_client.post(
        "/api/factory/generate",
        json={"exam_id": bad_exam["id"], "seed": 99, "paper_count": 600, "run_async": False},
    )
    assert gen_resp.status_code == 422

    # Verify failed job persisted with 0 papers created for that exam
    jobs = admin_client.get(f"/api/factory/jobs?exam_id={bad_exam['id']}").json()
    assert len(jobs) == 1
    assert jobs[0]["status"] == "failed"
    assert jobs[0]["generated_papers"] == 0
    assert "active examination centre" in (jobs[0]["error_message"] or "").lower()

    session_factory = get_session_factory()
    with session_factory() as db:
        p_count = db.scalar(select(func.count(Paper.id)).where(Paper.exam_id == bad_exam["id"]))
        assert p_count == 0


def test_setter_cap_infeasibility_failure_handling(admin_client) -> None:
    bad_setter_exam_resp = admin_client.post(
        "/api/exams",
        json={
            "code": "EXAM-SETTER-CAP-FAIL",
            "title": "Impossible Setter Cap Exam",
            "total_questions": 90,
            "questions_per_topic": 9,
            "max_per_setter": 1,
            "marks_per_question": 1,
            "total_marks": 90,
            "target_centres": 10,
            "target_easy": 27,
            "target_medium": 45,
            "target_hard": 18,
            "difficulty_tolerance": 0,
        },
    )
    assert bad_setter_exam_resp.status_code == 201
    bad_exam = bad_setter_exam_resp.json()

    val_resp = admin_client.get(f"/api/exams/{bad_exam['id']}/validate")
    assert val_resp.status_code == 200
    assert val_resp.json()["is_valid"] is False
    assert any(i["code"] == "INSUFFICIENT_SETTER_CAPACITY" for i in val_resp.json()["issues"])

    gen_resp = admin_client.post(
        "/api/factory/generate",
        json={"exam_id": bad_exam["id"], "seed": 77, "paper_count": 10, "run_async": False},
    )
    assert gen_resp.status_code == 422
    jobs = admin_client.get(f"/api/factory/jobs?exam_id={bad_exam['id']}").json()
    assert len(jobs) == 1
    assert jobs[0]["status"] == "failed"
    assert jobs[0]["generated_papers"] == 0

