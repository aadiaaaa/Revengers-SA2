"""Add Stage 5 GHOST RADAR sightings & Stage 6 Per-Student Screen Watermark session tokens."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "019_radar_and_watermark_stage5_6"
down_revision: Union[str, None] = "018_exposure_ledger_stage4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "radar_sightings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("sighting_code", sa.String(length=64), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("source_adapter", sa.String(length=48), nullable=False),
        sa.Column("source_channel", sa.String(length=120), nullable=False, server_default="direct_submission"),
        sa.Column("source_url", sa.String(length=400), nullable=True),
        sa.Column("is_mock_source", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("raw_excerpt", sa.Text(), nullable=False),
        sa.Column("extraction_method", sa.String(length=64), nullable=False, server_default="direct_text"),
        sa.Column("matched_question_ids_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("candidate_centres_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("attribution_status", sa.String(length=32), nullable=False, server_default="insufficient_questions"),
        sa.Column("confidence_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("severity", sa.String(length=16), nullable=False, server_default="low"),
        sa.Column("review_status", sa.String(length=24), nullable=False, server_default="queued"),
        sa.Column("sighting_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("incident_id", sa.Integer(), nullable=True),
        sa.Column("exposure_updated", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("reviewed_by", sa.String(length=80), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["incident_id"], ["security_incidents.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sighting_code"),
        sa.UniqueConstraint("exam_id", "content_sha256", name="uq_radar_exam_content_hash"),
        sa.CheckConstraint(
            "review_status IN ('queued', 'confirmed_leak', 'false_positive')",
            name="ck_radar_review_status",
        ),
    )
    op.create_index("ix_radar_exam_seen", "radar_sightings", ["exam_id", "last_seen_at"])

    op.create_table(
        "watermark_session_tokens",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("token_code", sa.String(length=64), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("assignment_id", sa.Integer(), nullable=False),
        sa.Column("paper_id", sa.Integer(), nullable=False),
        sa.Column("paper_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("seat_number", sa.String(length=24), nullable=False, server_default="S-001"),
        sa.Column("payload_hex", sa.String(length=32), nullable=False),
        sa.Column("payload_sha256", sa.String(length=64), nullable=False),
        sa.Column("hmac_tag_hex", sa.String(length=16), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assignment_id"], ["examination_assignments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_code"),
        sa.UniqueConstraint("payload_sha256"),
        sa.UniqueConstraint("assignment_id", "paper_version", name="uq_wm_assign_paper_ver"),
    )
    op.create_index("ix_wm_tokens_exam_student", "watermark_session_tokens", ["exam_id", "student_id"])


def downgrade() -> None:
    op.drop_index("ix_wm_tokens_exam_student", table_name="watermark_session_tokens")
    op.drop_table("watermark_session_tokens")
    op.drop_index("ix_radar_exam_seen", table_name="radar_sightings")
    op.drop_table("radar_sightings")
