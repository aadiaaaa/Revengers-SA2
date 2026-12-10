"""Stage 7: Duress PIN hash on users & two-person local unlock co-sign sessions.

Revision ID: 020_duress_and_two_person_stage7
Revises: 019_radar_and_watermark_stage5_6
Create Date: 2026-12-10
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "020_duress_and_two_person_stage7"
down_revision: Union[str, Sequence[str], None] = "019_radar_and_watermark_stage5_6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("duress_pin_hash", sa.String(length=255), nullable=True),
    )

    op.create_table(
        "centre_unlock_cosign_sessions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("session_code", sa.String(length=64), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("paper_id", sa.Integer(), nullable=False),
        sa.Column("paper_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("challenge_nonce", sa.String(length=64), nullable=False),
        sa.Column("centre_admin_user_id", sa.Integer(), nullable=True),
        sa.Column("invigilator_user_id", sa.Integer(), nullable=True),
        sa.Column("centre_admin_signed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invigilator_signed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cosign_token_hash", sa.String(length=64), nullable=True),
        sa.Column("cosign_bundle_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("duress_triggered", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("consumed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending_invigilator"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending_invigilator', 'approved', 'consumed', 'expired')",
            name="ck_cosign_unlock_status",
        ),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["centre_admin_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invigilator_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_code"),
        sa.UniqueConstraint("cosign_token_hash"),
    )
    op.create_index(
        "ix_centre_unlock_cosign_sessions_session_code",
        "centre_unlock_cosign_sessions",
        ["session_code"],
        unique=True,
    )
    op.create_index(
        "ix_cosign_unlock_centre_status",
        "centre_unlock_cosign_sessions",
        ["centre_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_cosign_unlock_centre_status", table_name="centre_unlock_cosign_sessions")
    op.drop_index("ix_centre_unlock_cosign_sessions_session_code", table_name="centre_unlock_cosign_sessions")
    op.drop_table("centre_unlock_cosign_sessions")
    op.drop_column("users", "duress_pin_hash")
