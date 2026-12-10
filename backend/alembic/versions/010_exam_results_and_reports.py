"""Add exam_result_publications and student_exam_results tables

Revision ID: 010_exam_results_and_reports
Revises: 009_student_exam_lifecycle
Create Date: 2026-12-10
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "010_exam_results_and_reports"
down_revision: Union[str, Sequence[str], None] = "009_student_exam_lifecycle"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "exam_result_publications",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("publication_status", sa.String(length=24), nullable=False, server_default="unpublished"),
        sa.Column("review_policy", sa.String(length=24), nullable=False, server_default="full_review"),
        sa.Column("published_by_user_id", sa.Integer(), nullable=True),
        sa.Column("published_by_username", sa.String(length=80), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_correction_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_correction_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["published_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("exam_id"),
        sa.CheckConstraint("publication_status IN ('unpublished', 'published')", name="ck_exam_result_pub_status"),
        sa.CheckConstraint("review_policy IN ('full_review', 'scores_only')", name="ck_exam_result_review_policy"),
    )

    op.create_table(
        "student_exam_results",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("assignment_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("paper_id", sa.Integer(), nullable=True),
        sa.Column("evaluation_status", sa.String(length=24), nullable=False, server_default="evaluated"),
        sa.Column("marks_obtained", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("maximum_marks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("percentage", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("total_questions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("correct_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("incorrect_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unanswered_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "topic_breakdown_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "question_breakdown_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("evaluated_by_username", sa.String(length=80), nullable=False, server_default="system-admin"),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("correction_note", sa.Text(), nullable=True),
        sa.Column("corrected_by_username", sa.String(length=80), nullable=True),
        sa.Column("corrected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["assignment_id"], ["examination_assignments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("assignment_id"),
        sa.CheckConstraint("evaluation_status IN ('evaluated', 're_evaluated')", name="ck_student_exam_result_status"),
    )
    op.create_index("ix_student_exam_results_exam", "student_exam_results", ["exam_id"], unique=False)
    op.create_index("ix_student_exam_results_student", "student_exam_results", ["student_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_student_exam_results_student", table_name="student_exam_results")
    op.drop_index("ix_student_exam_results_exam", table_name="student_exam_results")
    op.drop_table("student_exam_results")
    op.drop_table("exam_result_publications")
