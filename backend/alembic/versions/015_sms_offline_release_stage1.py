"""Add Stage 1 SMS-based offline release provisioning and capsule tracking

Revision ID: 015_sms_offline_release_stage1
Revises: 014_ghost_forensics_phase4
Create Date: 2026-12-11
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "015_sms_offline_release_stage1"
down_revision: Union[str, Sequence[str], None] = "014_ghost_forensics_phase4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("centres", sa.Column("contact_phone", sa.String(length=32), nullable=True))

    op.create_table(
        "centre_key_provisioning",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("kc_wrapped_b64", sa.Text(), nullable=False),
        sa.Column("kc_nonce_b64", sa.String(length=32), nullable=False),
        sa.Column("kc_tag_b64", sa.String(length=32), nullable=False),
        sa.Column("kc_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("tpm_backed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("keystore_type", sa.String(length=48), nullable=False, server_default="platform_file_keystore"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column("provisioned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="CASCADE"),
        sa.CheckConstraint("status IN ('active', 'rotated', 'revoked')", name="ck_centre_kc_status"),
        sa.UniqueConstraint("centre_id", "key_version", name="uq_centre_kc_version"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_centre_key_provisioning_centre_id", "centre_key_provisioning", ["centre_id"])
    op.create_index("ix_centre_kc_active", "centre_key_provisioning", ["centre_id", "status"])

    op.create_table(
        "sms_release_capsules",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("capsule_uid", sa.String(length=36), nullable=False),
        sa.Column("capsule_code", sa.String(length=48), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("paper_id", sa.Integer(), nullable=False),
        sa.Column("paper_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("release_request_id", sa.Integer(), nullable=False),
        sa.Column("epoch", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("package_hash", sa.String(length=64), nullable=False),
        sa.Column("capsule_sha256", sa.String(length=64), nullable=False),
        sa.Column("capsule_nonce_sha256", sa.String(length=64), nullable=False),
        sa.Column("capsule_byte_length", sa.Integer(), nullable=False),
        sa.Column("capsule_b64", sa.Text(), nullable=False),
        sa.Column("sms_segments_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("qr_payload", sa.Text(), nullable=False),
        sa.Column("provider_name", sa.String(length=32), nullable=False, server_default="mock"),
        sa.Column("recipient_phone", sa.String(length=32), nullable=False),
        sa.Column("provider_message_id", sa.String(length=120), nullable=True),
        sa.Column("delivery_status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("centre_acknowledged", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ack_device_uid", sa.String(length=64), nullable=True),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["release_request_id"], ["release_requests.id"], ondelete="CASCADE"),
        sa.CheckConstraint(
            "delivery_status IN ('pending', 'sent', 'failed', 'superseded', 'revoked')",
            name="ck_sms_capsule_delivery_status",
        ),
        sa.CheckConstraint("capsule_byte_length <= 200", name="ck_sms_capsule_max_200b"),
        sa.UniqueConstraint("exam_id", "centre_id", "paper_version", "epoch", name="uq_sms_capsule_epoch"),
        sa.UniqueConstraint("capsule_uid", name="uq_sms_capsules_uid"),
        sa.UniqueConstraint("capsule_code", name="uq_sms_capsules_code"),
        sa.UniqueConstraint("capsule_sha256", name="uq_sms_capsules_sha256"),
        sa.UniqueConstraint("capsule_nonce_sha256", name="uq_sms_capsules_nonce_sha256"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sms_capsule_exam_centre", "sms_release_capsules", ["exam_id", "centre_id"])


def downgrade() -> None:
    op.drop_table("sms_release_capsules")
    op.drop_table("centre_key_provisioning")
    op.drop_column("centres", "contact_phone")
