"""Add Stage 3 GHOST PULSE statistical analysis tables and student question_timings_json column."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "017_ghost_pulse_stage3"
down_revision: Union[str, None] = "016_paper_traceability_stage2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "examination_assignments",
        sa.Column(
            "question_timings_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
    )

    op.create_table(
        "pulse_analysis_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("run_code", sa.String(length=64), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="completed"),
        sa.Column("submission_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("centre_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("question_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("timing_coverage_pct", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("flagged_centres_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("flagged_pairs_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("summary_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("irt_items_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("advisory_incident_ids_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("triggered_by", sa.String(length=80), nullable=False, server_default="custodian-admin"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_code"),
        sa.CheckConstraint("status IN ('completed', 'insufficient_data', 'failed')", name="ck_pulse_run_status"),
    )
    op.create_index("ix_pulse_run_exam_created", "pulse_analysis_runs", ["exam_id", "created_at"])

    op.create_table(
        "pulse_findings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("finding_code", sa.String(length=64), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("finding_type", sa.String(length=32), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=True),
        sa.Column("partner_student_id", sa.Integer(), nullable=True),
        sa.Column("risk_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("z_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("p_value", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("fdr_q_value", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("severity", sa.String(length=16), nullable=False, server_default="low"),
        sa.Column("review_status", sa.String(length=24), nullable=False, server_default="advisory"),
        sa.Column("details_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("reviewed_by", sa.String(length=80), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["pulse_analysis_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["partner_student_id"], ["students.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("finding_code"),
        sa.CheckConstraint(
            "finding_type IN ('centre_anomaly', 'student_person_fit', 'collusion_pair')",
            name="ck_pulse_finding_type",
        ),
        sa.CheckConstraint("severity IN ('low', 'medium', 'high', 'critical')", name="ck_pulse_finding_severity"),
        sa.CheckConstraint(
            "review_status IN ('advisory', 'confirmed_review', 'dismissed')",
            name="ck_pulse_finding_review_status",
        ),
    )
    op.create_index("ix_pulse_findings_run_type", "pulse_findings", ["run_id", "finding_type"])


def downgrade() -> None:
    op.drop_index("ix_pulse_findings_run_type", table_name="pulse_findings")
    op.drop_table("pulse_findings")
    op.drop_index("ix_pulse_run_exam_created", table_name="pulse_analysis_runs")
    op.drop_table("pulse_analysis_runs")
    op.drop_column("examination_assignments", "question_timings_json")
