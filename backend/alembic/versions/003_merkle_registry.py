"""Add Merkle assignment registry tables for Feature 3

Revision ID: 003_merkle_registry
Revises: 002_cryptographic_packages
Create Date: 2026-12-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "003_merkle_registry"
down_revision: Union[str, Sequence[str], None] = "002_cryptographic_packages"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "assignment_registries",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("registry_code", sa.String(length=80), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("registry_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("merkle_root", sa.String(length=64), nullable=False),
        sa.Column("leaf_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="committed"),
        sa.Column("previous_registry_id", sa.Integer(), nullable=True),
        sa.Column("correction_reason", sa.Text(), nullable=True),
        sa.Column("initiated_by", sa.String(length=120), nullable=False, server_default="system-custodian"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("registry_version >= 1", name="ck_assignment_registries_version_pos"),
        sa.CheckConstraint("leaf_count >= 1", name="ck_assignment_registries_leaf_count_pos"),
        sa.CheckConstraint("status IN ('committed', 'superseded')", name="ck_assignment_registries_status"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["job_id"], ["generation_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["previous_registry_id"], ["assignment_registries.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("registry_code"),
        sa.UniqueConstraint("exam_id", "registry_version", name="uq_assignment_registries_exam_version"),
    )
    op.create_index("ix_assignment_registries_registry_code", "assignment_registries", ["registry_code"], unique=True)
    op.create_index(
        "ix_assignment_registries_exam_version",
        "assignment_registries",
        ["exam_id", "registry_version"],
        unique=False,
    )

    op.create_table(
        "assignment_registry_leaves",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("registry_id", sa.Integer(), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("paper_id", sa.Integer(), nullable=False),
        sa.Column("package_id", sa.Integer(), nullable=False),
        sa.Column("package_version", sa.Integer(), nullable=False),
        sa.Column("question_set_hash", sa.String(length=64), nullable=False),
        sa.Column("encrypted_package_hash", sa.String(length=64), nullable=False),
        sa.Column("canonical_record", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("leaf_hash", sa.String(length=64), nullable=False),
        sa.Column("leaf_index", sa.Integer(), nullable=False),
        sa.CheckConstraint("leaf_index >= 0", name="ck_registry_leaves_index_non_neg"),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["package_id"], ["encrypted_packages.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["registry_id"], ["assignment_registries.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("registry_id", "centre_id", name="uq_registry_leaves_centre"),
        sa.UniqueConstraint("registry_id", "leaf_hash", name="uq_registry_leaves_hash"),
        sa.UniqueConstraint("registry_id", "leaf_index", name="uq_registry_leaves_index"),
    )
    op.create_index(
        "ix_registry_leaves_registry_centre",
        "assignment_registry_leaves",
        ["registry_id", "centre_id"],
        unique=False,
    )

    op.create_table(
        "assignment_registry_commitments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("registry_id", sa.Integer(), nullable=False),
        sa.Column("signing_key_id", sa.String(length=64), nullable=False),
        sa.Column("signature_algorithm", sa.String(length=32), nullable=False, server_default="Ed25519"),
        sa.Column("signature_b64", sa.Text(), nullable=False),
        sa.Column("canonical_commitment", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("commitment_hash", sa.String(length=64), nullable=False),
        sa.Column("archive_ref", sa.String(length=128), nullable=False),
        sa.Column("verification_status", sa.String(length=32), nullable=False, server_default="verified"),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "verification_status IN ('verified', 'invalid', 'tampered')",
            name="ck_registry_commitments_status",
        ),
        sa.ForeignKeyConstraint(["registry_id"], ["assignment_registries.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("registry_id"),
    )


def downgrade() -> None:
    op.drop_table("assignment_registry_commitments")
    op.drop_index("ix_registry_leaves_registry_centre", table_name="assignment_registry_leaves")
    op.drop_table("assignment_registry_leaves")
    op.drop_index("ix_assignment_registries_exam_version", table_name="assignment_registries")
    op.drop_index("ix_assignment_registries_registry_code", table_name="assignment_registries")
    op.drop_table("assignment_registries")
