"""Initial schema for Ghost Paper 2.0 Question Bank and Paper Factory

Revision ID: 001_initial_schema
Revises:
Create Date: 2026-12-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "topics",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
        sa.UniqueConstraint("name"),
    )
    op.create_index("ix_topics_code", "topics", ["code"], unique=True)

    op.create_table(
        "setters",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=180), nullable=False),
        sa.Column("department", sa.String(length=120), nullable=False),
        sa.Column("primary_topic_id", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["primary_topic_id"], ["topics.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
        sa.UniqueConstraint("email"),
    )
    op.create_index("ix_setters_code", "setters", ["code"], unique=True)

    op.create_table(
        "questions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("topic_id", sa.Integer(), nullable=False),
        sa.Column("setter_id", sa.Integer(), nullable=False),
        sa.Column("stem", sa.Text(), nullable=False),
        sa.Column("option_a", sa.Text(), nullable=False),
        sa.Column("option_b", sa.Text(), nullable=False),
        sa.Column("option_c", sa.Text(), nullable=False),
        sa.Column("option_d", sa.Text(), nullable=False),
        sa.Column("correct_option", sa.String(length=1), nullable=False),
        sa.Column("difficulty", sa.String(length=16), nullable=False),
        sa.Column("marks", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("usage_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("correct_option IN ('A', 'B', 'C', 'D')", name="ck_questions_correct_option"),
        sa.CheckConstraint("difficulty IN ('easy', 'medium', 'hard')", name="ck_questions_difficulty"),
        sa.CheckConstraint("status IN ('active', 'draft', 'retired')", name="ck_questions_status"),
        sa.CheckConstraint("marks > 0", name="ck_questions_marks_positive"),
        sa.CheckConstraint("usage_count >= 0", name="ck_questions_usage_non_negative"),
        sa.ForeignKeyConstraint(["setter_id"], ["setters.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
        sa.UniqueConstraint("content_hash"),
    )
    op.create_index("ix_questions_code", "questions", ["code"], unique=True)
    op.create_index("ix_questions_topic_status_diff", "questions", ["topic_id", "status", "difficulty"], unique=False)
    op.create_index("ix_questions_setter_status", "questions", ["setter_id", "status"], unique=False)
    op.create_index("ix_questions_usage_count", "questions", ["usage_count"], unique=False)

    op.create_table(
        "centres",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("region", sa.String(length=80), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False, server_default="300"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("capacity > 0", name="ck_centres_capacity_pos"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_index("ix_centres_code", "centres", ["code"], unique=True)

    op.create_table(
        "exams",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("total_questions", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("questions_per_topic", sa.Integer(), nullable=False, server_default="9"),
        sa.Column("max_per_setter", sa.Integer(), nullable=False, server_default="6"),
        sa.Column("marks_per_question", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("total_marks", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("target_centres", sa.Integer(), nullable=False, server_default="500"),
        sa.Column("target_easy", sa.Integer(), nullable=False, server_default="27"),
        sa.Column("target_medium", sa.Integer(), nullable=False, server_default="45"),
        sa.Column("target_hard", sa.Integer(), nullable=False, server_default="18"),
        sa.Column("difficulty_tolerance", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="configured"),
        sa.Column("active_job_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("total_questions > 0", name="ck_exams_total_questions_pos"),
        sa.CheckConstraint("questions_per_topic > 0", name="ck_exams_q_per_topic_pos"),
        sa.CheckConstraint("max_per_setter > 0", name="ck_exams_max_per_setter_pos"),
        sa.CheckConstraint("marks_per_question > 0", name="ck_exams_marks_per_q_pos"),
        sa.CheckConstraint("total_marks = total_questions * marks_per_question", name="ck_exams_total_marks_consistent"),
        sa.CheckConstraint("target_centres > 0", name="ck_exams_target_centres_pos"),
        sa.CheckConstraint("target_easy >= 0 AND target_medium >= 0 AND target_hard >= 0", name="ck_exams_diff_non_neg"),
        sa.CheckConstraint("target_easy + target_medium + target_hard = total_questions", name="ck_exams_diff_sum"),
        sa.CheckConstraint("difficulty_tolerance >= 0", name="ck_exams_diff_tol_non_neg"),
        sa.CheckConstraint("status IN ('configured', 'generating', 'completed', 'failed')", name="ck_exams_status"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_index("ix_exams_code", "exams", ["code"], unique=True)

    op.create_table(
        "generation_jobs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("seed", sa.Integer(), nullable=False, server_default="202601"),
        sa.Column("requested_papers", sa.Integer(), nullable=False),
        sa.Column("generated_papers", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("progress_pct", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("validation_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("overlap_metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("usage_metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("status IN ('pending', 'running', 'completed', 'failed')", name="ck_jobs_status"),
        sa.CheckConstraint("requested_papers > 0", name="ck_jobs_requested_pos"),
        sa.CheckConstraint("generated_papers >= 0", name="ck_jobs_generated_non_neg"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_generation_jobs_exam_created", "generation_jobs", ["exam_id", "created_at"], unique=False)

    op.create_foreign_key(
        "fk_exams_active_job_id",
        "exams",
        "generation_jobs",
        ["active_job_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.create_table(
        "papers",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("paper_code", sa.String(length=64), nullable=False),
        sa.Column("question_set_hash", sa.String(length=64), nullable=False),
        sa.Column("total_questions", sa.Integer(), nullable=False),
        sa.Column("total_marks", sa.Integer(), nullable=False),
        sa.Column("easy_count", sa.Integer(), nullable=False),
        sa.Column("medium_count", sa.Integer(), nullable=False),
        sa.Column("hard_count", sa.Integer(), nullable=False),
        sa.Column("max_setter_count", sa.Integer(), nullable=False),
        sa.Column("distinct_setters", sa.Integer(), nullable=False),
        sa.Column("max_overlap_with_other", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mean_overlap_with_other", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("is_valid", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("validation_details", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("total_questions > 0", name="ck_papers_total_q_pos"),
        sa.CheckConstraint("total_marks > 0", name="ck_papers_total_marks_pos"),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["job_id"], ["generation_jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", "centre_id", name="uq_papers_job_centre"),
        sa.UniqueConstraint("job_id", "paper_code", name="uq_papers_job_code"),
        sa.UniqueConstraint("job_id", "question_set_hash", name="uq_papers_job_hash"),
    )
    op.create_index("ix_papers_paper_code", "papers", ["paper_code"], unique=False)
    op.create_index("ix_papers_exam_job", "papers", ["exam_id", "job_id"], unique=False)
    op.create_index("ix_papers_centre", "papers", ["centre_id"], unique=False)

    op.create_table(
        "paper_questions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("paper_id", sa.Integer(), nullable=False),
        sa.Column("question_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("marks", sa.Integer(), nullable=False, server_default="1"),
        sa.CheckConstraint("position >= 1", name="ck_paper_questions_position_pos"),
        sa.CheckConstraint("marks > 0", name="ck_paper_questions_marks_pos"),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["question_id"], ["questions.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("paper_id", "position", name="uq_paper_questions_paper_position"),
        sa.UniqueConstraint("paper_id", "question_id", name="uq_paper_questions_paper_question"),
    )
    op.create_index("ix_paper_questions_question_id", "paper_questions", ["question_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_paper_questions_question_id", table_name="paper_questions")
    op.drop_table("paper_questions")
    op.drop_index("ix_papers_centre", table_name="papers")
    op.drop_index("ix_papers_exam_job", table_name="papers")
    op.drop_index("ix_papers_paper_code", table_name="papers")
    op.drop_table("papers")
    op.drop_constraint("fk_exams_active_job_id", "exams", type_="foreignkey")
    op.drop_index("ix_generation_jobs_exam_created", table_name="generation_jobs")
    op.drop_table("generation_jobs")
    op.drop_index("ix_exams_code", table_name="exams")
    op.drop_table("exams")
    op.drop_index("ix_centres_code", table_name="centres")
    op.drop_table("centres")
    op.drop_index("ix_questions_usage_count", table_name="questions")
    op.drop_index("ix_questions_setter_status", table_name="questions")
    op.drop_index("ix_questions_topic_status_diff", table_name="questions")
    op.drop_index("ix_questions_code", table_name="questions")
    op.drop_table("questions")
    op.drop_index("ix_setters_code", table_name="setters")
    op.drop_table("setters")
    op.drop_index("ix_topics_code", table_name="topics")
    op.drop_table("topics")
