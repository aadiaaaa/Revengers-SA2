"""Authoritative backend examination evaluation, publication, and performance report service."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import asc, desc, func, select
from sqlalchemy.orm import Session

from app.models import (
    Centre,
    Exam,
    ExaminationAssignment,
    ExamResultPublication,
    ExamSession,
    Paper,
    PaperQuestion,
    Question,
    Student,
    StudentExamResult,
    Topic,
    User,
)
from app.services.rbac_service import record_audit_log


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _is_finalized_submission(assign: ExaminationAssignment) -> bool:
    if assign.submission_status == "submitted":
        return True
    if assign.submission_status == "expired" and assign.started_at is not None:
        return True
    return False


def _resolve_paper_id(db: Session, assign: ExaminationAssignment) -> int | None:
    if assign.paper_id is not None:
        return assign.paper_id
    sess = db.get(ExamSession, assign.session_id)
    if sess is not None and sess.paper_id is not None:
        return sess.paper_id
    paper = db.scalar(
        select(Paper)
        .where(Paper.exam_id == assign.exam_id, Paper.centre_id == assign.centre_id)
        .order_by(Paper.id.desc())
        .limit(1)
    )
    return paper.id if paper is not None else None


def _get_or_init_publication(db: Session, exam_id: int) -> ExamResultPublication | None:
    return db.scalar(
        select(ExamResultPublication).where(ExamResultPublication.exam_id == exam_id)
    )


def _evaluate_assignment_record(
    db: Session,
    assign: ExaminationAssignment,
    *,
    actor_username: str,
    mark_re_evaluated: bool = False,
    correction_note: str | None = None,
) -> StudentExamResult:
    if not _is_finalized_submission(assign):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Assignment #{assign.id} has status '{assign.submission_status}' and cannot be evaluated "
                "until the candidate submits or the attempt window expires."
            ),
        )

    paper_id = _resolve_paper_id(db, assign)
    if paper_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Assignment #{assign.id} does not reference an assigned examination paper.",
        )

    pq_rows = db.execute(
        select(PaperQuestion, Question, Topic)
        .join(Question, PaperQuestion.question_id == Question.id)
        .join(Topic, Question.topic_id == Topic.id)
        .where(PaperQuestion.paper_id == paper_id)
        .order_by(PaperQuestion.position.asc())
    ).all()

    if not pq_rows:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Paper #{paper_id} has no persisted question items to evaluate.",
        )

    responses = assign.responses_json or {}
    marks_obtained = 0
    maximum_marks = 0
    correct_count = 0
    incorrect_count = 0
    unanswered_count = 0

    topic_acc: dict[int, dict[str, Any]] = {}
    question_breakdown: list[dict[str, Any]] = []

    for pq, q, topic in pq_rows:
        possible = int(pq.marks)
        maximum_marks += possible
        raw_sel = responses.get(str(pq.position))
        selected = raw_sel if raw_sel in ("A", "B", "C", "D") else None

        if selected is None:
            q_status = "unanswered"
            awarded = 0
            unanswered_count += 1
        elif selected == q.correct_option:
            q_status = "correct"
            awarded = possible
            correct_count += 1
        else:
            q_status = "incorrect"
            awarded = 0
            incorrect_count += 1

        marks_obtained += awarded

        t_bucket = topic_acc.get(topic.id)
        if t_bucket is None:
            t_bucket = {
                "topic_id": topic.id,
                "topic_code": topic.code,
                "topic_name": topic.name,
                "display_order": topic.display_order,
                "total_questions": 0,
                "correct_count": 0,
                "incorrect_count": 0,
                "unanswered_count": 0,
                "marks_obtained": 0,
                "maximum_marks": 0,
            }
            topic_acc[topic.id] = t_bucket

        t_bucket["total_questions"] += 1
        t_bucket["marks_obtained"] += awarded
        t_bucket["maximum_marks"] += possible
        if q_status == "correct":
            t_bucket["correct_count"] += 1
        elif q_status == "incorrect":
            t_bucket["incorrect_count"] += 1
        else:
            t_bucket["unanswered_count"] += 1

        question_breakdown.append(
            {
                "position": pq.position,
                "question_id": q.id,
                "question_code": q.code,
                "topic_id": topic.id,
                "topic_code": topic.code,
                "topic_name": topic.name,
                "difficulty": q.difficulty,
                "stem": q.stem,
                "option_a": q.option_a,
                "option_b": q.option_b,
                "option_c": q.option_c,
                "option_d": q.option_d,
                "selected_option": selected,
                "correct_option": q.correct_option,
                "marks_possible": possible,
                "marks_awarded": awarded,
                "status": q_status,
            }
        )

    percentage = round((marks_obtained / maximum_marks) * 100.0, 2) if maximum_marks > 0 else 0.0

    topic_breakdown: list[dict[str, Any]] = []
    for bucket in sorted(topic_acc.values(), key=lambda x: (x["display_order"], x["topic_code"])):
        t_max = bucket["maximum_marks"]
        t_pct = round((bucket["marks_obtained"] / t_max) * 100.0, 2) if t_max > 0 else 0.0
        topic_breakdown.append(
            {
                "topic_id": bucket["topic_id"],
                "topic_code": bucket["topic_code"],
                "topic_name": bucket["topic_name"],
                "total_questions": bucket["total_questions"],
                "correct_count": bucket["correct_count"],
                "incorrect_count": bucket["incorrect_count"],
                "unanswered_count": bucket["unanswered_count"],
                "marks_obtained": bucket["marks_obtained"],
                "maximum_marks": t_max,
                "percentage": t_pct,
            }
        )

    now_dt = _utc_now()
    existing = db.scalar(
        select(StudentExamResult).where(StudentExamResult.assignment_id == assign.id)
    )
    if existing is None:
        result = StudentExamResult(
            exam_id=assign.exam_id,
            assignment_id=assign.id,
            student_id=assign.student_id,
            centre_id=assign.centre_id,
            paper_id=paper_id,
            evaluation_status="re_evaluated" if mark_re_evaluated else "evaluated",
            marks_obtained=marks_obtained,
            maximum_marks=maximum_marks,
            percentage=percentage,
            total_questions=len(pq_rows),
            correct_count=correct_count,
            incorrect_count=incorrect_count,
            unanswered_count=unanswered_count,
            topic_breakdown_json=topic_breakdown,
            question_breakdown_json=question_breakdown,
            evaluated_by_username=actor_username,
            evaluated_at=now_dt,
            correction_note=correction_note,
            corrected_by_username=actor_username if mark_re_evaluated else None,
            corrected_at=now_dt if mark_re_evaluated else None,
        )
        db.add(result)
        return result

    existing.paper_id = paper_id
    existing.evaluation_status = "re_evaluated" if mark_re_evaluated else "evaluated"
    existing.marks_obtained = marks_obtained
    existing.maximum_marks = maximum_marks
    existing.percentage = percentage
    existing.total_questions = len(pq_rows)
    existing.correct_count = correct_count
    existing.incorrect_count = incorrect_count
    existing.unanswered_count = unanswered_count
    existing.topic_breakdown_json = topic_breakdown
    existing.question_breakdown_json = question_breakdown
    if mark_re_evaluated:
        existing.correction_note = correction_note
        existing.corrected_by_username = actor_username
        existing.corrected_at = now_dt
    else:
        existing.evaluated_by_username = actor_username
        existing.evaluated_at = now_dt
    return existing


def get_exam_results_overview(db: Session, exam_id: int | None = None) -> dict[str, Any]:
    exams = db.scalars(select(Exam).order_by(Exam.id.asc())).all()
    if not exams:
        return {"exams": [], "overview": None}

    target_exam = db.get(Exam, exam_id) if exam_id is not None else exams[0]
    if target_exam is None:
        raise HTTPException(status_code=404, detail="Examination not found.")

    assignments = db.scalars(
        select(ExaminationAssignment).where(ExaminationAssignment.exam_id == target_exam.id)
    ).all()
    results = db.scalars(
        select(StudentExamResult).where(StudentExamResult.exam_id == target_exam.id)
    ).all()
    results_by_assign = {r.assignment_id: r for r in results}

    registered_students = len(assignments)
    finalized_assignments = [a for a in assignments if _is_finalized_submission(a)]
    submitted_count = len(finalized_assignments)
    evaluated_finalized = [a for a in finalized_assignments if a.id in results_by_assign]
    evaluated_count = len(evaluated_finalized)
    pending_evaluation_count = max(0, submitted_count - evaluated_count)
    not_submitted_count = max(0, registered_students - submitted_count)

    if results:
        marks_list = [r.marks_obtained for r in results]
        pct_list = [r.percentage for r in results]
        avg_marks: float | None = round(sum(marks_list) / len(marks_list), 2)
        avg_pct: float | None = round(sum(pct_list) / len(pct_list), 2)
        highest_marks: int | None = max(marks_list)
        lowest_marks: int | None = min(marks_list)
    else:
        avg_marks = None
        avg_pct = None
        highest_marks = None
        lowest_marks = None

    pub = _get_or_init_publication(db, target_exam.id)

    return {
        "exams": [
            {
                "id": e.id,
                "code": e.code,
                "title": e.title,
                "total_questions": e.total_questions,
                "total_marks": e.total_marks,
                "status": e.status,
            }
            for e in exams
        ],
        "overview": {
            "exam_id": target_exam.id,
            "exam_code": target_exam.code,
            "exam_title": target_exam.title,
            "total_questions": target_exam.total_questions,
            "maximum_marks": target_exam.total_marks,
            "registered_students": registered_students,
            "submitted_count": submitted_count,
            "evaluated_count": evaluated_count,
            "pending_evaluation_count": pending_evaluation_count,
            "not_submitted_count": not_submitted_count,
            "average_marks": avg_marks,
            "average_percentage": avg_pct,
            "highest_marks": highest_marks,
            "lowest_marks": lowest_marks,
            # Pass/fail threshold does not exist on Exam blueprint; never invent a cut-off
            "grading_configured": False,
            "pass_count": None,
            "fail_count": None,
            "publication_status": pub.publication_status if pub else "unpublished",
            "review_policy": pub.review_policy if pub else "full_review",
            "published_by_username": pub.published_by_username if pub else None,
            "published_at": pub.published_at.isoformat() if pub and pub.published_at else None,
            "last_correction_at": (
                pub.last_correction_at.isoformat() if pub and pub.last_correction_at else None
            ),
            "last_correction_reason": pub.last_correction_reason if pub else None,
        },
    }


def list_admin_student_results(
    db: Session,
    *,
    exam_id: int,
    search: str | None = None,
    evaluation_status: str | None = None,
    publication_status: str | None = None,
    sort_by: str = "submitted_at",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail="Examination not found.")

    pub = _get_or_init_publication(db, exam_id)
    pub_status = pub.publication_status if pub else "unpublished"

    stmt = (
        select(ExaminationAssignment, Student, Centre, ExamSession, Paper, StudentExamResult)
        .join(Student, ExaminationAssignment.student_id == Student.id)
        .join(Centre, ExaminationAssignment.centre_id == Centre.id)
        .join(ExamSession, ExaminationAssignment.session_id == ExamSession.id)
        .outerjoin(Paper, ExaminationAssignment.paper_id == Paper.id)
        .outerjoin(StudentExamResult, StudentExamResult.assignment_id == ExaminationAssignment.id)
        .where(ExaminationAssignment.exam_id == exam_id)
    )

    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            (Student.full_name.ilike(q))
            | (Student.candidate_code.ilike(q))
            | (Student.roll_number.ilike(q))
            | (Centre.code.ilike(q))
            | (Paper.paper_code.ilike(q))
        )

    rows = db.execute(stmt).all()

    formatted: list[dict[str, Any]] = []
    for assign, stu, centre, sess, paper, res in rows:
        finalized = _is_finalized_submission(assign)
        if res is not None:
            eval_state = res.evaluation_status  # evaluated | re_evaluated
        elif finalized:
            eval_state = "pending"
        else:
            eval_state = "not_submitted"

        if evaluation_status and evaluation_status != "all":
            if evaluation_status == "evaluated" and eval_state not in ("evaluated", "re_evaluated"):
                continue
            elif evaluation_status != "evaluated" and eval_state != evaluation_status:
                continue

        if publication_status and publication_status != "all":
            if pub_status != publication_status:
                continue

        paper_code = paper.paper_code if paper else None
        if paper_code is None and res is not None and res.paper_id is not None:
            resolved_p = db.get(Paper, res.paper_id)
            paper_code = resolved_p.paper_code if resolved_p else None

        formatted.append(
            {
                "assignment_id": assign.id,
                "result_id": res.id if res else None,
                "student_id": stu.id,
                "candidate_code": stu.candidate_code,
                "roll_number": stu.roll_number,
                "student_name": stu.full_name,
                "centre_code": centre.code,
                "exam_id": exam.id,
                "exam_code": exam.code,
                "exam_title": exam.title,
                "session_code": sess.session_code,
                "paper_id": res.paper_id if res else assign.paper_id,
                "paper_code": paper_code,
                "submission_status": assign.submission_status,
                "marks_obtained": res.marks_obtained if res else None,
                "maximum_marks": res.maximum_marks if res else exam.total_marks,
                "percentage": res.percentage if res else None,
                "correct_count": res.correct_count if res else None,
                "incorrect_count": res.incorrect_count if res else None,
                "unanswered_count": res.unanswered_count if res else None,
                "evaluation_status": eval_state,
                "publication_status": pub_status,
                "submitted_at": assign.submitted_at.isoformat() if assign.submitted_at else None,
                "evaluated_at": res.evaluated_at.isoformat() if res else None,
            }
        )

    reverse = sort_dir.lower() != "asc"
    if sort_by == "student_name":
        formatted.sort(key=lambda r: (r["student_name"].lower(), r["candidate_code"]), reverse=reverse)
    elif sort_by == "candidate_code":
        formatted.sort(key=lambda r: r["candidate_code"], reverse=reverse)
    elif sort_by == "marks_obtained":
        formatted.sort(
            key=lambda r: (r["marks_obtained"] is not None, r["marks_obtained"] or -1),
            reverse=reverse,
        )
    elif sort_by == "percentage":
        formatted.sort(
            key=lambda r: (r["percentage"] is not None, r["percentage"] or -1.0),
            reverse=reverse,
        )
    elif sort_by == "evaluation_status":
        formatted.sort(key=lambda r: r["evaluation_status"], reverse=reverse)
    else:
        formatted.sort(
            key=lambda r: (r["submitted_at"] is not None, r["submitted_at"] or ""),
            reverse=reverse,
        )

    total = len(formatted)
    total_pages = max(1, (total + page_size - 1) // page_size)
    safe_page = min(max(1, page), total_pages)
    start = (safe_page - 1) * page_size
    items = formatted[start : start + page_size]

    return {
        "items": items,
        "total": total,
        "page": safe_page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


def get_admin_student_report(db: Session, assignment_id: int) -> dict[str, Any]:
    row = db.execute(
        select(ExaminationAssignment, Student, Exam, Centre, ExamSession, Paper, StudentExamResult)
        .join(Student, ExaminationAssignment.student_id == Student.id)
        .join(Exam, ExaminationAssignment.exam_id == Exam.id)
        .join(Centre, ExaminationAssignment.centre_id == Centre.id)
        .join(ExamSession, ExaminationAssignment.session_id == ExamSession.id)
        .outerjoin(Paper, ExaminationAssignment.paper_id == Paper.id)
        .outerjoin(StudentExamResult, StudentExamResult.assignment_id == ExaminationAssignment.id)
        .where(ExaminationAssignment.id == assignment_id)
    ).first()

    if row is None:
        raise HTTPException(status_code=404, detail="Candidate examination record not found.")

    assign, stu, exam, centre, sess, paper, res = row
    pub = _get_or_init_publication(db, exam.id)
    pub_status = pub.publication_status if pub else "unpublished"
    review_policy = pub.review_policy if pub else "full_review"

    finalized = _is_finalized_submission(assign)
    if res is not None:
        eval_state = res.evaluation_status
    elif finalized:
        eval_state = "pending"
    else:
        eval_state = "not_submitted"

    if paper is None and res is not None and res.paper_id is not None:
        paper = db.get(Paper, res.paper_id)

    return {
        "assignment_id": assign.id,
        "result_id": res.id if res else None,
        "student": {
            "id": stu.id,
            "candidate_code": stu.candidate_code,
            "roll_number": stu.roll_number,
            "full_name": stu.full_name,
            "email": stu.email,
            "centre_code": centre.code,
            "centre_name": centre.name,
            "seat_number": assign.seat_number,
        },
        "exam": {
            "id": exam.id,
            "code": exam.code,
            "title": exam.title,
            "session_code": sess.session_code,
            "room_code": sess.room_code,
            "paper_id": paper.id if paper else None,
            "paper_code": paper.paper_code if paper else None,
            "total_questions": res.total_questions if res else exam.total_questions,
            "maximum_marks": res.maximum_marks if res else exam.total_marks,
        },
        "evaluation_status": eval_state,
        "publication_status": pub_status,
        "review_policy": review_policy,
        "submission_status": assign.submission_status,
        "started_at": assign.started_at.isoformat() if assign.started_at else None,
        "submitted_at": assign.submitted_at.isoformat() if assign.submitted_at else None,
        "evaluated_at": res.evaluated_at.isoformat() if res else None,
        "evaluated_by_username": res.evaluated_by_username if res else None,
        "corrected_at": res.corrected_at.isoformat() if res and res.corrected_at else None,
        "corrected_by_username": res.corrected_by_username if res else None,
        "correction_note": res.correction_note if res else None,
        "published_at": pub.published_at.isoformat() if pub and pub.published_at else None,
        "published_by_username": pub.published_by_username if pub else None,
        "marks_obtained": res.marks_obtained if res else None,
        "maximum_marks": res.maximum_marks if res else exam.total_marks,
        "percentage": res.percentage if res else None,
        "correct_count": res.correct_count if res else None,
        "incorrect_count": res.incorrect_count if res else None,
        "unanswered_count": res.unanswered_count if res else None,
        "topic_breakdown": list(res.topic_breakdown_json or []) if res else [],
        "question_breakdown": list(res.question_breakdown_json or []) if res else [],
    }


def evaluate_exam_submissions(
    db: Session,
    *,
    exam_id: int,
    assignment_ids: list[int] | None,
    re_evaluate: bool,
    actor_user: User | None,
    actor_username: str,
) -> dict[str, Any]:
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail="Examination not found.")

    pub = _get_or_init_publication(db, exam_id)
    if pub is not None and pub.publication_status == "published" and re_evaluate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Results for this examination are already published. "
                "Use the authorized post-publication correction workflow with an audit reason."
            ),
        )

    stmt = select(ExaminationAssignment).where(ExaminationAssignment.exam_id == exam_id)
    if assignment_ids:
        stmt = stmt.where(ExaminationAssignment.id.in_(assignment_ids))
    assignments = db.scalars(stmt.order_by(ExaminationAssignment.id.asc())).all()

    eligible = [a for a in assignments if _is_finalized_submission(a)]
    if not eligible:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No finalized student submissions found to evaluate for this examination.",
        )

    existing_ids = set(
        db.scalars(
            select(StudentExamResult.assignment_id).where(StudentExamResult.exam_id == exam_id)
        ).all()
    )

    evaluated_now = 0
    skipped_existing = 0
    for assign in eligible:
        already_done = assign.id in existing_ids
        if already_done and not re_evaluate:
            skipped_existing += 1
            continue
        _evaluate_assignment_record(
            db,
            assign,
            actor_username=actor_username,
            mark_re_evaluated=False,
        )
        evaluated_now += 1

    # Ensure publication record exists strictly as UNPUBLISHED (never auto-publish)
    if pub is None:
        pub = ExamResultPublication(
            exam_id=exam_id,
            publication_status="unpublished",
            review_policy="full_review",
        )
        db.add(pub)

    record_audit_log(
        db,
        action="results_evaluated",
        resource_type="exam",
        resource_id=exam.id,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN",
        outcome="success",
        details={
            "exam_code": exam.code,
            "evaluated_count": evaluated_now,
            "skipped_already_evaluated": skipped_existing,
            "publication_status": pub.publication_status,
        },
    )
    db.commit()

    return {
        "exam_id": exam.id,
        "exam_code": exam.code,
        "evaluated_now": evaluated_now,
        "skipped_existing": skipped_existing,
        "publication_status": pub.publication_status,
    }


def publish_exam_results(
    db: Session,
    *,
    exam_id: int,
    review_policy: str,
    actor_user: User | None,
    actor_username: str,
) -> dict[str, Any]:
    if review_policy not in ("full_review", "scores_only"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="review_policy must be 'full_review' or 'scores_only'.",
        )

    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail="Examination not found.")

    pub = _get_or_init_publication(db, exam_id)
    if pub is not None and pub.publication_status == "published":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Results for this examination are already published. Duplicate publication is blocked.",
        )

    evaluated_count = db.scalar(
        select(func.count(StudentExamResult.id)).where(StudentExamResult.exam_id == exam_id)
    ) or 0
    if evaluated_count == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Evaluate at least one finalized student submission before publishing results.",
        )

    now_dt = _utc_now()
    if pub is None:
        pub = ExamResultPublication(exam_id=exam_id)
        db.add(pub)

    pub.publication_status = "published"
    pub.review_policy = review_policy
    pub.published_by_user_id = actor_user.id if actor_user else None
    pub.published_by_username = actor_username
    pub.published_at = now_dt

    record_audit_log(
        db,
        action="results_published",
        resource_type="exam_result_publication",
        resource_id=exam.id,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN",
        outcome="success",
        details={
            "exam_code": exam.code,
            "evaluated_count": evaluated_count,
            "review_policy": review_policy,
            "published_at": now_dt.isoformat(),
        },
    )
    db.commit()
    db.refresh(pub)

    return {
        "exam_id": exam.id,
        "exam_code": exam.code,
        "publication_status": pub.publication_status,
        "review_policy": pub.review_policy,
        "published_by_username": pub.published_by_username,
        "published_at": pub.published_at.isoformat() if pub.published_at else None,
        "evaluated_count": evaluated_count,
    }


def correct_published_results(
    db: Session,
    *,
    exam_id: int,
    reason: str,
    review_policy: str | None,
    assignment_id: int | None,
    actor_user: User | None,
    actor_username: str,
) -> dict[str, Any]:
    cleaned_reason = reason.strip()
    if len(cleaned_reason) < 5:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A formal correction reason (minimum 5 characters) is required for auditability.",
        )
    if review_policy is not None and review_policy not in ("full_review", "scores_only"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="review_policy must be 'full_review' or 'scores_only'.",
        )

    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail="Examination not found.")

    pub = _get_or_init_publication(db, exam_id)
    if pub is None or pub.publication_status != "published":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Post-publication correction applies only after initial publication.",
        )

    stmt = select(ExaminationAssignment).where(ExaminationAssignment.exam_id == exam_id)
    if assignment_id is not None:
        stmt = stmt.where(ExaminationAssignment.id == assignment_id)
    assignments = [a for a in db.scalars(stmt.order_by(ExaminationAssignment.id.asc())).all() if _is_finalized_submission(a)]

    re_evaluated_count = 0
    for assign in assignments:
        _evaluate_assignment_record(
            db,
            assign,
            actor_username=actor_username,
            mark_re_evaluated=True,
            correction_note=cleaned_reason,
        )
        re_evaluated_count += 1

    now_dt = _utc_now()
    if review_policy is not None:
        pub.review_policy = review_policy
    pub.last_correction_at = now_dt
    pub.last_correction_reason = cleaned_reason

    record_audit_log(
        db,
        action="results_post_publication_correction",
        resource_type="exam_result_publication",
        resource_id=exam.id,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN",
        outcome="success",
        details={
            "exam_code": exam.code,
            "assignment_id": assignment_id,
            "re_evaluated_count": re_evaluated_count,
            "review_policy": pub.review_policy,
            "reason": cleaned_reason,
        },
    )
    db.commit()

    return {
        "exam_id": exam.id,
        "exam_code": exam.code,
        "publication_status": pub.publication_status,
        "review_policy": pub.review_policy,
        "re_evaluated_count": re_evaluated_count,
        "last_correction_at": now_dt.isoformat(),
        "last_correction_reason": cleaned_reason,
    }


def list_student_published_results(db: Session, *, student_id: int) -> dict[str, Any]:
    rows = db.execute(
        select(ExaminationAssignment, Exam, Centre, ExamSession, Paper, StudentExamResult, ExamResultPublication)
        .join(Exam, ExaminationAssignment.exam_id == Exam.id)
        .join(Centre, ExaminationAssignment.centre_id == Centre.id)
        .join(ExamSession, ExaminationAssignment.session_id == ExamSession.id)
        .outerjoin(Paper, ExaminationAssignment.paper_id == Paper.id)
        .outerjoin(StudentExamResult, StudentExamResult.assignment_id == ExaminationAssignment.id)
        .outerjoin(ExamResultPublication, ExamResultPublication.exam_id == Exam.id)
        .where(ExaminationAssignment.student_id == student_id)
        .order_by(ExaminationAssignment.id.desc())
    ).all()

    items: list[dict[str, Any]] = []
    for assign, exam, centre, sess, paper, res, pub in rows:
        finalized = _is_finalized_submission(assign)
        is_published = bool(pub is not None and pub.publication_status == "published" and res is not None)

        if not is_published:
            items.append(
                {
                    "assignment_id": assign.id,
                    "exam_id": exam.id,
                    "exam_code": exam.code,
                    "exam_title": exam.title,
                    "session_code": sess.session_code,
                    "centre_code": centre.code,
                    "submission_status": assign.submission_status,
                    "submitted_at": assign.submitted_at.isoformat() if assign.submitted_at else None,
                    "is_published": False,
                    "publication_status": "unpublished",
                    "availability_status": "pending_publication" if finalized else "not_submitted",
                    "availability_message": (
                        "Your examination responses have been recorded and are awaiting evaluation and official result publication."
                        if finalized
                        else "Results will become available after you complete the examination and official publication occurs."
                    ),
                }
            )
            continue

        assert res is not None and pub is not None
        items.append(
            {
                "assignment_id": assign.id,
                "exam_id": exam.id,
                "exam_code": exam.code,
                "exam_title": exam.title,
                "session_code": sess.session_code,
                "centre_code": centre.code,
                "paper_code": paper.paper_code if paper else None,
                "submission_status": assign.submission_status,
                "submitted_at": assign.submitted_at.isoformat() if assign.submitted_at else None,
                "is_published": True,
                "publication_status": "published",
                "availability_status": "published",
                "review_policy": pub.review_policy,
                "published_at": pub.published_at.isoformat() if pub.published_at else None,
                "marks_obtained": res.marks_obtained,
                "maximum_marks": res.maximum_marks,
                "percentage": res.percentage,
                "total_questions": res.total_questions,
                "correct_count": res.correct_count,
                "incorrect_count": res.incorrect_count,
                "unanswered_count": res.unanswered_count,
                "evaluation_status": res.evaluation_status,
            }
        )

    return {"items": items}


def get_student_published_result_detail(
    db: Session,
    *,
    student: Student,
    actor_user: User | None,
    assignment_id: int,
) -> dict[str, Any]:
    assign = db.get(ExaminationAssignment, assignment_id)
    if assign is None:
        raise HTTPException(status_code=404, detail="Examination result record not found.")

    if assign.student_id != student.id:
        record_audit_log(
            db,
            action="student_cross_candidate_result_denied",
            resource_type="student_exam_result",
            resource_id=assignment_id,
            actor_user=actor_user,
            centre_id=student.centre_id,
            outcome="denied",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: candidates may only view their own published results.",
        )

    pub = _get_or_init_publication(db, assign.exam_id)
    res = db.scalar(select(StudentExamResult).where(StudentExamResult.assignment_id == assign.id))

    if pub is None or pub.publication_status != "published" or res is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Examination results have not been published yet.",
        )

    exam = db.get(Exam, assign.exam_id)
    centre = db.get(Centre, assign.centre_id)
    sess = db.get(ExamSession, assign.session_id)
    paper = db.get(Paper, res.paper_id) if res.paper_id is not None else None
    assert exam is not None and centre is not None and sess is not None

    allow_full_review = pub.review_policy == "full_review"
    sanitized_questions: list[dict[str, Any]] = []
    if allow_full_review:
        sanitized_questions = [
            {
                "position": q["position"],
                "question_id": q["question_id"],
                "question_code": q["question_code"],
                "topic_code": q["topic_code"],
                "topic_name": q["topic_name"],
                "difficulty": q["difficulty"],
                "stem": q["stem"],
                "option_a": q["option_a"],
                "option_b": q["option_b"],
                "option_c": q["option_c"],
                "option_d": q["option_d"],
                "selected_option": q["selected_option"],
                "correct_option": q["correct_option"],
                "marks_possible": q["marks_possible"],
                "marks_awarded": q["marks_awarded"],
                "status": q["status"],
            }
            for q in (res.question_breakdown_json or [])
        ]

    return {
        "assignment_id": assign.id,
        "exam_code": exam.code,
        "exam_title": exam.title,
        "session_code": sess.session_code,
        "centre_code": centre.code,
        "centre_name": centre.name,
        "paper_code": paper.paper_code if paper else None,
        "candidate_code": student.candidate_code,
        "roll_number": student.roll_number,
        "student_name": student.full_name,
        "seat_number": assign.seat_number,
        "is_published": True,
        "publication_status": "published",
        "review_policy": pub.review_policy,
        "published_at": pub.published_at.isoformat() if pub.published_at else None,
        "submitted_at": assign.submitted_at.isoformat() if assign.submitted_at else None,
        "evaluated_at": res.evaluated_at.isoformat(),
        "evaluation_status": res.evaluation_status,
        "marks_obtained": res.marks_obtained,
        "maximum_marks": res.maximum_marks,
        "percentage": res.percentage,
        "total_questions": res.total_questions,
        "correct_count": res.correct_count,
        "incorrect_count": res.incorrect_count,
        "unanswered_count": res.unanswered_count,
        "topic_breakdown": list(res.topic_breakdown_json or []),
        "question_breakdown": sanitized_questions,
    }
