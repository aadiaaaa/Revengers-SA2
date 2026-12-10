"""Add Stage 2 Provable Paper Traceability & Manifest Merkle Registry tables and max_allowed_overlap config."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "016_paper_traceability_stage2"
down_revision: Union[str, None] = "015_sms_offline_release_stage1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("exams", sa.Column("max_allowed_overlap", sa.Integer(), nullable=True))
    op.add_column("generation_jobs", sa.Column("max_allowed_overlap", sa.Integer(), nullable=True))

    op.create_table(
        "paper_manifest_commits",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("commit_code", sa.String(length=64), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("commit_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("merkle_root", sa.String(length=64), nullable=False),
        sa.Column("leaf_count", sa.Integer(), nullable=False),
        sa.Column("max_pairwise_overlap", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mean_pairwise_overlap", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("signing_key_id", sa.String(length=80), nullable=False),
        sa.Column("signature_b64", sa.Text(), nullable=False),
        sa.Column("external_anchor_ref", sa.String(length=260), nullable=False),
        sa.Column("committed_by", sa.String(length=120), nullable=False, server_default="system-custodian"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["job_id"], ["generation_jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("commit_code"),
        sa.UniqueConstraint("exam_id", "commit_version", name="uq_manifest_commit_exam_ver"),
        sa.CheckConstraint("commit_version >= 1", name="ck_manifest_commit_ver_pos"),
        sa.CheckConstraint("leaf_count >= 1", name="ck_manifest_commit_leaf_pos"),
    )
    op.create_index("ix_manifest_commits_exam", "paper_manifest_commits", ["exam_id", "commit_version"])

    op.create_table(
        "paper_manifest_leaves",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("commit_id", sa.Integer(), nullable=False),
        sa.Column("paper_id", sa.Integer(), nullable=False),
        sa.Column("paper_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("leaf_index", sa.Integer(), nullable=False),
        sa.Column("leaf_hash", sa.String(length=64), nullable=False),
        sa.Column("question_set_hash", sa.String(length=64), nullable=False),
        sa.Column("package_hash", sa.String(length=64), nullable=True),
        sa.Column("ordered_question_ids_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("manifest_record_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(["commit_id"], ["paper_manifest_commits.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("commit_id", "centre_id", name="uq_manifest_leaf_commit_centre"),
        sa.UniqueConstraint("commit_id", "leaf_index", name="uq_manifest_leaf_commit_idx"),
    )
    op.create_index("ix_manifest_leaves_commit", "paper_manifest_leaves", ["commit_id"])

    op.create_table(
        "leak_match_reports",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("report_code", sa.String(length=64), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("commit_id", sa.Integer(), nullable=True),
        sa.Column("input_mode", sa.String(length=24), nullable=False, server_default="text"),
        sa.Column("raw_input_sha256", sa.String(length=64), nullable=False),
        sa.Column("extracted_question_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("matched_question_ids_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("unmatched_snippets_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("ranked_candidates_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("attribution_status", sa.String(length=32), nullable=False, server_default="insufficient_questions"),
        sa.Column("merkle_proof_verified", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_by_username", sa.String(length=80), nullable=False, server_default="custodian-admin"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["commit_id"], ["paper_manifest_commits.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("report_code"),
        sa.CheckConstraint(
            "attribution_status IN ('unique_match', 'ambiguous_multiple', 'no_consistent_match', 'insufficient_questions')",
            name="ck_leak_match_attr_status",
        ),
    )
    op.create_index("ix_leak_match_exam_created", "leak_match_reports", ["exam_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_leak_match_exam_created", table_name="leak_match_reports")
    op.drop_table("leak_match_reports")
    op.drop_index("ix_manifest_leaves_commit", table_name="paper_manifest_leaves")
    op.drop_table("paper_manifest_leaves")
    op.drop_index("ix_manifest_commits_exam", table_name="paper_manifest_commits")
    op.drop_table("paper_manifest_commits")
    op.drop_column("generation_jobs", "max_allowed_overlap")
    op.drop_column("exams", "max_allowed_overlap")
