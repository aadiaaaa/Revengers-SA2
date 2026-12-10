"""Stage 8: Anonymous Whistleblower Reports table.

Revision ID: 021_whistleblower_stage8
Revises: 020_duress_and_two_person_stage7
Create Date: 2026-12-10
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "021_whistleblower_stage8"
down_revision: Union[str, Sequence[str], None] = "020_duress_and_two_person_stage7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "whistleblower_reports",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("report_code", sa.String(length=48), nullable=False),
        sa.Column("tracking_hash", sa.String(length=64), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=True),
        sa.Column("centre_code_hint", sa.String(length=48), nullable=True),
        sa.Column("category", sa.String(length=48), nullable=False, server_default="paper_leak"),
        sa.Column("summary_text", sa.Text(), nullable=False),
        sa.Column("attachment_sha256", sa.String(length=64), nullable=True),
        sa.Column("attachment_excerpt", sa.Text(), nullable=True),
        sa.Column(
            "matched_question_ids_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
        sa.Column("receipt_signature_b64", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="submitted"),
        sa.Column("linked_case_id", sa.Integer(), nullable=True),
        sa.Column("reviewed_by", sa.String(length=80), nullable=True),
        sa.Column("reviewer_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('submitted', 'under_review', 'linked_to_case', 'dismissed')",
            name="ck_whistleblower_status",
        ),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["linked_case_id"], ["forensic_cases.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("report_code"),
        sa.UniqueConstraint("tracking_hash"),
    )
    op.create_index("ix_whistleblower_reports_report_code", "whistleblower_reports", ["report_code"], unique=True)
    op.create_index("ix_whistleblower_reports_tracking_hash", "whistleblower_reports", ["tracking_hash"], unique=True)
    op.create_index("ix_whistleblower_status_created", "whistleblower_reports", ["status", "created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_whistleblower_status_created", table_name="whistleblower_reports")
    op.drop_index("ix_whistleblower_reports_tracking_hash", table_name="whistleblower_reports")
    op.drop_index("ix_whistleblower_reports_report_code", table_name="whistleblower_reports")
    op.drop_table("whistleblower_reports")
