"""Add encrypted_packages and package_audit_logs for Feature 2

Revision ID: 002_cryptographic_packages
Revises: 001_initial_schema
Create Date: 2026-12-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "002_cryptographic_packages"
down_revision: Union[str, Sequence[str], None] = "001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "encrypted_packages",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("paper_id", sa.Integer(), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("package_code", sa.String(length=80), nullable=False),
        sa.Column("package_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("manifest_version", sa.String(length=16), nullable=False, server_default="1.0"),
        sa.Column("algorithm", sa.String(length=32), nullable=False, server_default="AES-256-GCM"),
        sa.Column("kdf_algorithm", sa.String(length=32), nullable=False, server_default="HKDF-SHA256"),
        sa.Column("signature_algorithm", sa.String(length=32), nullable=False, server_default="Ed25519"),
        sa.Column("signing_key_id", sa.String(length=64), nullable=False),
        sa.Column("question_set_hash", sa.String(length=64), nullable=False),
        sa.Column("encrypted_questions_hash", sa.String(length=64), nullable=False),
        sa.Column("encrypted_answer_key_hash", sa.String(length=64), nullable=False),
        sa.Column("package_hash", sa.String(length=64), nullable=False),
        sa.Column("questions_nonce_b64", sa.String(length=32), nullable=False),
        sa.Column("answer_key_nonce_b64", sa.String(length=32), nullable=False),
        sa.Column("storage_key", sa.String(length=255), nullable=False),
        sa.Column("manifest_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("manifest_signature_b64", sa.Text(), nullable=False),
        sa.Column("encryption_status", sa.String(length=32), nullable=False, server_default="encrypted"),
        sa.Column("signature_status", sa.String(length=32), nullable=False, server_default="verified"),
        sa.Column("integrity_status", sa.String(length=32), nullable=False, server_default="verified"),
        sa.Column("release_status", sa.String(length=32), nullable=False, server_default="locked"),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("package_version >= 1", name="ck_encrypted_packages_version_pos"),
        sa.CheckConstraint("encryption_status IN ('encrypted', 'failed')", name="ck_encrypted_packages_enc_status"),
        sa.CheckConstraint("signature_status IN ('verified', 'invalid', 'unverified')", name="ck_encrypted_packages_sig_status"),
        sa.CheckConstraint("integrity_status IN ('verified', 'failed', 'unverified')", name="ck_encrypted_packages_int_status"),
        sa.CheckConstraint("release_status IN ('locked')", name="ck_encrypted_packages_release_locked"),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("package_code"),
        sa.UniqueConstraint("paper_id", "package_version", name="uq_encrypted_packages_paper_version"),
    )
    op.create_index("ix_encrypted_packages_package_code", "encrypted_packages", ["package_code"], unique=True)
    op.create_index("ix_encrypted_packages_exam_centre", "encrypted_packages", ["exam_id", "centre_id"], unique=False)
    op.create_index("ix_encrypted_packages_paper", "encrypted_packages", ["paper_id"], unique=False)

    op.create_table(
        "package_audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("package_id", sa.Integer(), nullable=True),
        sa.Column("paper_id", sa.Integer(), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("outcome", sa.String(length=24), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("outcome IN ('success', 'failure')", name="ck_pkg_audit_outcome"),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["package_id"], ["encrypted_packages.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pkg_audit_package_created", "package_audit_logs", ["package_id", "created_at"], unique=False)
    op.create_index("ix_pkg_audit_exam_centre", "package_audit_logs", ["exam_id", "centre_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_pkg_audit_exam_centre", table_name="package_audit_logs")
    op.drop_index("ix_pkg_audit_package_created", table_name="package_audit_logs")
    op.drop_table("package_audit_logs")
    op.drop_index("ix_encrypted_packages_paper", table_name="encrypted_packages")
    op.drop_index("ix_encrypted_packages_exam_centre", table_name="encrypted_packages")
    op.drop_index("ix_encrypted_packages_package_code", table_name="encrypted_packages")
    op.drop_table("encrypted_packages")
