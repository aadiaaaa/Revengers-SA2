"""Add trustee portal auth profile fields, request rejected status, and trustee_rejections table

Revision ID: 006_trustee_portal_rejections
Revises: 005_backfill_offline_centres
Create Date: 2026-12-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "006_trustee_portal_rejections"
down_revision: Union[str, Sequence[str], None] = "005_backfill_offline_centres"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("trustees", sa.Column("api_token_hash", sa.String(length=64), nullable=True))
    op.add_column(
        "trustees",
        sa.Column("mfa_status", sa.String(length=32), nullable=False, server_default="totp_enrolled"),
    )
    op.add_column(
        "trustees",
        sa.Column("last_authenticated_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.drop_constraint("ck_release_requests_status", "release_requests", type_="check")
    op.create_check_constraint(
        "ck_release_requests_status",
        "release_requests",
        "status IN ('pending', 'authorized', 'rejected', 'expired', 'revoked')",
    )

    op.create_table(
        "trustee_rejections",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("release_request_id", sa.Integer(), nullable=False),
        sa.Column("trustee_id", sa.Integer(), nullable=False),
        sa.Column("key_id", sa.String(length=64), nullable=False),
        sa.Column("rejection_nonce", sa.String(length=64), nullable=False),
        sa.Column("canonical_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("signature_b64", sa.Text(), nullable=False),
        sa.Column("signature_verified", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("length(trim(reason)) >= 3", name="ck_trustee_rejections_reason_non_empty"),
        sa.ForeignKeyConstraint(["release_request_id"], ["release_requests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["trustee_id"], ["trustees.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("rejection_nonce", name="uq_trustee_rejections_nonce"),
        sa.UniqueConstraint("release_request_id", "trustee_id", name="uq_trustee_rejections_req_trustee"),
    )
    op.create_index("ix_trustee_rejections_req", "trustee_rejections", ["release_request_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_trustee_rejections_req", table_name="trustee_rejections")
    op.drop_table("trustee_rejections")
    op.drop_constraint("ck_release_requests_status", "release_requests", type_="check")
    op.create_check_constraint(
        "ck_release_requests_status",
        "release_requests",
        "status IN ('pending', 'authorized', 'expired', 'revoked')",
    )
    op.drop_column("trustees", "last_authenticated_at")
    op.drop_column("trustees", "mfa_status")
    op.drop_column("trustees", "api_token_hash")
