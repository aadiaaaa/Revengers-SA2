"""Add Ghost Lockdown Phase 2 paper versions, containment requests, and quarantine tables

Revision ID: 012_ghost_lockdown_phase2
Revises: 011_ghost_sentinel_phase1
Create Date: 2026-12-10
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "012_ghost_lockdown_phase2"
down_revision: Union[str, Sequence[str], None] = "011_ghost_sentinel_phase1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("centres", sa.Column("quarantined", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("centres", sa.Column("quarantine_reason", sa.Text(), nullable=True))
    op.add_column("centres", sa.Column("quarantined_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("centres", sa.Column("quarantined_by_username", sa.String(length=80), nullable=True))

    op.add_column("papers", sa.Column("current_version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column(
        "papers",
        sa.Column("version_status", sa.String(length=24), nullable=False, server_default="prepared"),
    )
    op.create_check_constraint(
        "ck_papers_version_status",
        "papers",
        "version_status IN ('prepared', 'encrypted', 'released', 'active', 'flagged', 'revoked', 'superseded')",
    )

    op.add_column(
        "security_devices",
        sa.Column("quarantined", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("security_devices", sa.Column("quarantine_reason", sa.Text(), nullable=True))
    op.add_column("security_devices", sa.Column("quarantined_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("security_devices", sa.Column("quarantined_by_username", sa.String(length=80), nullable=True))

    op.create_table(
        "paper_versions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("paper_id", sa.Integer(), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("package_id", sa.Integer(), nullable=True),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("version_code", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="prepared"),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("forensic_package_hash", sa.String(length=64), nullable=True),
        sa.Column("prepared_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("encrypted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("flagged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revocation_reason", sa.Text(), nullable=True),
        sa.Column("revoked_by_user_id", sa.Integer(), nullable=True),
        sa.Column("revoked_by_username", sa.String(length=80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["package_id"], ["encrypted_packages.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["revoked_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("version_code"),
        sa.UniqueConstraint("paper_id", "version_number", name="uq_paper_versions_paper_num"),
        sa.CheckConstraint("version_number >= 1", name="ck_paper_versions_num_pos"),
        sa.CheckConstraint(
            "status IN ('prepared', 'encrypted', 'released', 'active', 'flagged', 'revoked', 'superseded')",
            name="ck_paper_versions_status",
        ),
    )
    op.create_index("ix_paper_versions_version_code", "paper_versions", ["version_code"])
    op.create_index("ix_paper_versions_exam_centre", "paper_versions", ["exam_id", "centre_id"])
    op.create_index("ix_paper_versions_status", "paper_versions", ["status"])

    op.create_table(
        "containment_requests",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("request_uid", sa.String(length=36), nullable=False),
        sa.Column("request_code", sa.String(length=48), nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=True),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=True),
        sa.Column("exam_id", sa.Integer(), nullable=True),
        sa.Column("paper_id", sa.Integer(), nullable=False),
        sa.Column("paper_version_id", sa.Integer(), nullable=False),
        sa.Column("paper_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("trigger_classification", sa.String(length=48), nullable=False, server_default="confirmed_compromise"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending_approval"),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "evidence_event_ids_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "evidence_hashes_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("quarantine_device_requested", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("quarantine_centre_requested", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("initiated_by_user_id", sa.Integer(), nullable=True),
        sa.Column("initiated_by_username", sa.String(length=80), nullable=False, server_default="ghost-sentinel-engine"),
        sa.Column("approved_by_user_id", sa.Integer(), nullable=True),
        sa.Column("approved_by_username", sa.String(length=80), nullable=True),
        sa.Column("approval_note", sa.Text(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_by_username", sa.String(length=80), nullable=True),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["incident_id"], ["security_incidents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["device_id"], ["security_devices.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["paper_version_id"], ["paper_versions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["initiated_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["approved_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("request_uid"),
        sa.UniqueConstraint("request_code"),
        sa.CheckConstraint(
            "status IN ('pending_approval', 'approved', 'rejected', 'executed')",
            name="ck_containment_requests_status",
        ),
        sa.CheckConstraint(
            "trigger_classification IN ('confirmed_compromise', 'manual_super_admin_escalation', 'forensic_review')",
            name="ck_containment_requests_trigger",
        ),
    )
    op.create_index("ix_containment_requests_uid", "containment_requests", ["request_uid"])
    op.create_index("ix_containment_requests_code", "containment_requests", ["request_code"])
    op.create_index("ix_containment_requests_centre_status", "containment_requests", ["centre_id", "status"])
    op.create_index("ix_containment_requests_paper", "containment_requests", ["paper_id", "paper_version"])

    op.create_table(
        "containment_actions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("containment_request_id", sa.Integer(), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("actor_username", sa.String(length=80), nullable=False),
        sa.Column("action_type", sa.String(length=48), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column(
            "details_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["containment_request_id"], ["containment_requests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_containment_actions_req_ts", "containment_actions", ["containment_request_id", "created_at"])

    op.create_table(
        "quarantine_records",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("quarantine_code", sa.String(length=48), nullable=False),
        sa.Column("scope", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=True),
        sa.Column("paper_version_id", sa.Integer(), nullable=True),
        sa.Column("containment_request_id", sa.Integer(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("quarantined_by_username", sa.String(length=80), nullable=False),
        sa.Column("quarantined_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("released_by_user_id", sa.Integer(), nullable=True),
        sa.Column("released_by_username", sa.String(length=80), nullable=True),
        sa.Column("release_reason", sa.Text(), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["device_id"], ["security_devices.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["paper_version_id"], ["paper_versions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["containment_request_id"], ["containment_requests.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["released_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("quarantine_code"),
        sa.CheckConstraint("scope IN ('device', 'centre', 'paper_version')", name="ck_quarantine_records_scope"),
        sa.CheckConstraint("status IN ('active', 'released')", name="ck_quarantine_records_status"),
    )
    op.create_index("ix_quarantine_records_code", "quarantine_records", ["quarantine_code"])
    op.create_index("ix_quarantine_records_centre_status", "quarantine_records", ["centre_id", "status"])

    # Backfill existing Paper rows safely without touching historical paper IDs or packages
    op.execute(
        """
        UPDATE papers p
        SET version_status = CASE
            WHEN p.lifecycle_status IN ('AUTHORIZED', 'RELEASED') THEN 'active'
            WHEN EXISTS (SELECT 1 FROM encrypted_packages ep WHERE ep.paper_id = p.id) THEN 'encrypted'
            ELSE 'prepared'
        END
        """
    )
    op.execute(
        """
        INSERT INTO paper_versions (
            paper_id, exam_id, centre_id, package_id, version_number, version_code,
            status, is_current, forensic_package_hash, prepared_at, encrypted_at, released_at, activated_at
        )
        SELECT
            p.id,
            p.exam_id,
            p.centre_id,
            ep.id,
            1,
            p.paper_code || '-V1',
            p.version_status,
            true,
            ep.package_hash,
            p.created_at,
            ep.created_at,
            p.authorized_at,
            CASE WHEN p.lifecycle_status IN ('AUTHORIZED', 'RELEASED') THEN COALESCE(p.released_at, p.authorized_at) ELSE NULL END
        FROM papers p
        LEFT JOIN LATERAL (
            SELECT id, package_hash, created_at
            FROM encrypted_packages
            WHERE paper_id = p.id
            ORDER BY package_version DESC
            LIMIT 1
        ) ep ON true
        ON CONFLICT (paper_id, version_number) DO NOTHING
        """
    )


def downgrade() -> None:
    op.drop_index("ix_quarantine_records_centre_status", table_name="quarantine_records")
    op.drop_index("ix_quarantine_records_code", table_name="quarantine_records")
    op.drop_table("quarantine_records")
    op.drop_index("ix_containment_actions_req_ts", table_name="containment_actions")
    op.drop_table("containment_actions")
    op.drop_index("ix_containment_requests_paper", table_name="containment_requests")
    op.drop_index("ix_containment_requests_centre_status", table_name="containment_requests")
    op.drop_index("ix_containment_requests_code", table_name="containment_requests")
    op.drop_index("ix_containment_requests_uid", table_name="containment_requests")
    op.drop_table("containment_requests")
    op.drop_index("ix_paper_versions_status", table_name="paper_versions")
    op.drop_index("ix_paper_versions_exam_centre", table_name="paper_versions")
    op.drop_index("ix_paper_versions_version_code", table_name="paper_versions")
    op.drop_table("paper_versions")
    op.drop_column("security_devices", "quarantined_by_username")
    op.drop_column("security_devices", "quarantined_at")
    op.drop_column("security_devices", "quarantine_reason")
    op.drop_column("security_devices", "quarantined")
    op.drop_constraint("ck_papers_version_status", "papers", type_="check")
    op.drop_column("papers", "version_status")
    op.drop_column("papers", "current_version")
    op.drop_column("centres", "quarantined_by_username")
    op.drop_column("centres", "quarantined_at")
    op.drop_column("centres", "quarantine_reason")
    op.drop_column("centres", "quarantined")
