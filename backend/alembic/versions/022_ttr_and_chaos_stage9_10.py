"""Stages 9 & 10: Chaos drill runs table (TTR metrics derive directly from live tables).

Revision ID: 022_ttr_and_chaos_stage9_10
Revises: 021_whistleblower_stage8
Create Date: 2026-12-10
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "022_ttr_and_chaos_stage9_10"
down_revision: Union[str, Sequence[str], None] = "021_whistleblower_stage8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "chaos_drill_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("drill_code", sa.String(length=64), nullable=False),
        sa.Column("scenario_type", sa.String(length=48), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="completed"),
        sa.Column("exam_id", sa.Integer(), nullable=True),
        sa.Column("config_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("results_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("detection_latency_ms", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("containment_latency_ms", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("recovery_latency_ms", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("total_ttr_ms", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("score_pct", sa.Float(), nullable=False, server_default="100.0"),
        sa.Column("created_by", sa.String(length=80), nullable=False, server_default="superadmin"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "scenario_type IN ('compromise_to_recovery', 'offline_sms_surge', 'watermark_attribution', 'duress_lockdown_drill')",
            name="ck_chaos_drill_scenario",
        ),
        sa.CheckConstraint("status IN ('completed', 'failed')", name="ck_chaos_drill_status"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("drill_code"),
    )
    op.create_index("ix_chaos_drill_runs_drill_code", "chaos_drill_runs", ["drill_code"], unique=True)
    op.create_index("ix_chaos_drill_created", "chaos_drill_runs", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_chaos_drill_created", table_name="chaos_drill_runs")
    op.drop_index("ix_chaos_drill_runs_drill_code", table_name="chaos_drill_runs")
    op.drop_table("chaos_drill_runs")
