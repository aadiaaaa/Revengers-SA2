"""Add trustee release authorization, key envelopes, compact tokens & audit tables for Feature 4

Revision ID: 004_trustee_release_and_offline_unlock
Revises: 003_merkle_registry
Create Date: 2026-12-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "004_trustee_release_unlock"
down_revision: Union[str, Sequence[str], None] = "003_merkle_registry"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "centres",
        sa.Column("connectivity_mode", sa.String(length=16), nullable=False, server_default="online"),
    )
    op.add_column("centres", sa.Column("x25519_public_key_b64", sa.String(length=64), nullable=True))
    op.add_column("centres", sa.Column("key_fingerprint", sa.String(length=64), nullable=True))
    op.create_check_constraint(
        "ck_centres_connectivity_mode",
        "centres",
        "connectivity_mode IN ('online', 'offline')",
    )

    op.create_table(
        "trustees",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("role", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=180), nullable=False),
        sa.Column("key_id", sa.String(length=64), nullable=False),
        sa.Column("public_key_pem", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("status IN ('active', 'revoked')", name="ck_trustees_status"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
        sa.UniqueConstraint("email"),
        sa.UniqueConstraint("key_id"),
    )
    op.create_index("ix_trustees_code", "trustees", ["code"], unique=True)

    op.create_table(
        "release_requests",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("request_code", sa.String(length=80), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("registry_id", sa.Integer(), nullable=False),
        sa.Column("registry_version", sa.Integer(), nullable=False),
        sa.Column("merkle_root", sa.String(length=64), nullable=False),
        sa.Column("release_scope", sa.String(length=24), nullable=False, server_default="all_centres"),
        sa.Column("target_centre_id", sa.Integer(), nullable=True),
        sa.Column("quorum_required", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("initiated_by", sa.String(length=120), nullable=False, server_default="examination-controller"),
        sa.Column("revoked_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "release_scope IN ('all_centres', 'online_only', 'offline_only', 'single_centre')",
            name="ck_release_requests_scope",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'authorized', 'expired', 'revoked')",
            name="ck_release_requests_status",
        ),
        sa.CheckConstraint("quorum_required >= 3", name="ck_release_requests_quorum"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["registry_id"], ["assignment_registries.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["target_centre_id"], ["centres.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("request_code"),
    )
    op.create_index("ix_release_requests_request_code", "release_requests", ["request_code"], unique=True)
    op.create_index("ix_release_requests_exam", "release_requests", ["exam_id", "created_at"], unique=False)

    op.create_table(
        "trustee_approvals",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("release_request_id", sa.Integer(), nullable=False),
        sa.Column("trustee_id", sa.Integer(), nullable=False),
        sa.Column("key_id", sa.String(length=64), nullable=False),
        sa.Column("approval_nonce", sa.String(length=64), nullable=False),
        sa.Column("canonical_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("signature_b64", sa.Text(), nullable=False),
        sa.Column("signature_verified", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["release_request_id"], ["release_requests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["trustee_id"], ["trustees.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("approval_nonce", name="uq_trustee_approvals_nonce"),
        sa.UniqueConstraint("release_request_id", "trustee_id", name="uq_trustee_approvals_req_trustee"),
    )
    op.create_index("ix_trustee_approvals_req", "trustee_approvals", ["release_request_id"], unique=False)

    op.create_table(
        "release_certificates",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("release_request_id", sa.Integer(), nullable=False),
        sa.Column("certificate_code", sa.String(length=80), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("registry_id", sa.Integer(), nullable=False),
        sa.Column("registry_version", sa.Integer(), nullable=False),
        sa.Column("merkle_root", sa.String(length=64), nullable=False),
        sa.Column("approval_count", sa.Integer(), nullable=False),
        sa.Column("trustee_approval_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("canonical_certificate", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("certificate_hash", sa.String(length=64), nullable=False),
        sa.Column("authority_key_id", sa.String(length=64), nullable=False),
        sa.Column("authority_signature_b64", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["registry_id"], ["assignment_registries.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["release_request_id"], ["release_requests.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("certificate_code"),
        sa.UniqueConstraint("release_request_id"),
    )
    op.create_index("ix_release_certificates_certificate_code", "release_certificates", ["certificate_code"], unique=True)

    op.create_table(
        "centre_key_envelopes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("paper_id", sa.Integer(), nullable=False),
        sa.Column("package_id", sa.Integer(), nullable=False),
        sa.Column("registry_id", sa.Integer(), nullable=False),
        sa.Column("recipient_key_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("ephemeral_public_key_b64", sa.String(length=64), nullable=False),
        sa.Column("wrap_nonce_b64", sa.String(length=32), nullable=False),
        sa.Column("wrapped_key_ciphertext_b64", sa.String(length=128), nullable=False),
        sa.Column("wrapped_key_tag_b64", sa.String(length=32), nullable=False),
        sa.Column("binding_aad", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("envelope_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["package_id"], ["encrypted_packages.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["registry_id"], ["assignment_registries.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("package_id", "registry_id", name="uq_centre_key_envelopes_pkg_reg"),
    )
    op.create_index("ix_centre_key_envelopes_exam_centre", "centre_key_envelopes", ["exam_id", "centre_id"], unique=False)

    op.create_table(
        "release_tokens",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("certificate_id", sa.Integer(), nullable=False),
        sa.Column("release_request_id", sa.Integer(), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("package_id", sa.Integer(), nullable=False),
        sa.Column("registry_id", sa.Integer(), nullable=False),
        sa.Column("token_nonce_hex", sa.String(length=64), nullable=False),
        sa.Column("token_byte_length", sa.Integer(), nullable=False),
        sa.Column("token_sha256", sa.String(length=64), nullable=False),
        sa.Column("token_b64", sa.Text(), nullable=False),
        sa.Column("issuer_key_id", sa.String(length=64), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="issued"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("token_byte_length <= 200", name="ck_release_tokens_max_200_bytes"),
        sa.CheckConstraint("status IN ('issued', 'consumed', 'revoked')", name="ck_release_tokens_status"),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["certificate_id"], ["release_certificates.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["package_id"], ["encrypted_packages.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["registry_id"], ["assignment_registries.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["release_request_id"], ["release_requests.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("release_request_id", "centre_id", name="uq_release_tokens_req_centre"),
        sa.UniqueConstraint("token_nonce_hex", name="uq_release_tokens_nonce"),
    )
    op.create_index("ix_release_tokens_req_centre", "release_tokens", ["release_request_id", "centre_id"], unique=False)

    op.create_table(
        "token_replay_records",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("token_nonce_hex", sa.String(length=64), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("token_id", sa.Integer(), nullable=True),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["token_id"], ["release_tokens.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_nonce_hex", name="uq_token_replay_nonce"),
    )
    op.create_index("ix_token_replay_centre", "token_replay_records", ["centre_id"], unique=False)

    op.create_table(
        "centre_release_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=True),
        sa.Column("centre_id", sa.Integer(), nullable=True),
        sa.Column("release_request_id", sa.Integer(), nullable=True),
        sa.Column("package_id", sa.Integer(), nullable=True),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("mode IN ('central', 'online', 'offline')", name="ck_centre_release_events_mode"),
        sa.CheckConstraint("outcome IN ('success', 'failure')", name="ck_centre_release_events_outcome"),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["package_id"], ["encrypted_packages.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["release_request_id"], ["release_requests.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_centre_release_events_centre_created", "centre_release_events", ["centre_id", "created_at"], unique=False)
    op.create_index("ix_centre_release_events_req", "centre_release_events", ["release_request_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_centre_release_events_req", table_name="centre_release_events")
    op.drop_index("ix_centre_release_events_centre_created", table_name="centre_release_events")
    op.drop_table("centre_release_events")
    op.drop_index("ix_token_replay_centre", table_name="token_replay_records")
    op.drop_table("token_replay_records")
    op.drop_index("ix_release_tokens_req_centre", table_name="release_tokens")
    op.drop_table("release_tokens")
    op.drop_index("ix_centre_key_envelopes_exam_centre", table_name="centre_key_envelopes")
    op.drop_table("centre_key_envelopes")
    op.drop_index("ix_release_certificates_certificate_code", table_name="release_certificates")
    op.drop_table("release_certificates")
    op.drop_index("ix_trustee_approvals_req", table_name="trustee_approvals")
    op.drop_table("trustee_approvals")
    op.drop_index("ix_release_requests_exam", table_name="release_requests")
    op.drop_index("ix_release_requests_request_code", table_name="release_requests")
    op.drop_table("release_requests")
    op.drop_index("ix_trustees_code", table_name="trustees")
    op.drop_table("trustees")
    op.drop_constraint("ck_centres_connectivity_mode", "centres", type_="check")
    op.drop_column("centres", "key_fingerprint")
    op.drop_column("centres", "x25519_public_key_b64")
    op.drop_column("centres", "connectivity_mode")
