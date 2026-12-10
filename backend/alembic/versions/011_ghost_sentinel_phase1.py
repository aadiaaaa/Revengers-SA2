"""Add Ghost Sentinel Phase 1 security monitoring tables

Revision ID: 011_ghost_sentinel_phase1
Revises: 010_exam_results_and_reports
Create Date: 2026-12-10
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "011_ghost_sentinel_phase1"
down_revision: Union[str, Sequence[str], None] = "010_exam_results_and_reports"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "security_devices",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("device_uid", sa.String(length=36), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("centre_device_id", sa.Integer(), nullable=True),
        sa.Column("device_code", sa.String(length=64), nullable=False),
        sa.Column("hostname", sa.String(length=120), nullable=False),
        sa.Column("os_platform", sa.String(length=48), nullable=False, server_default="unknown"),
        sa.Column("agent_version", sa.String(length=32), nullable=False, server_default="1.0.0"),
        sa.Column("service_identity", sa.String(length=120), nullable=False, server_default="sentinel-agent"),
        sa.Column("public_key_pem", sa.Text(), nullable=False),
        sa.Column("key_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("registration_status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column("health_status", sa.String(length=24), nullable=False, server_default="healthy"),
        sa.Column("flagged_for_investigation", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("flag_reason", sa.Text(), nullable=True),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_event_hash", sa.String(length=64), nullable=True),
        sa.Column("last_sequence_number", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("buffered_backlog_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "audit_capability_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["centre_device_id"], ["centre_devices.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("device_uid"),
        sa.UniqueConstraint("device_code"),
        sa.CheckConstraint(
            "registration_status IN ('active', 'suspended', 'revoked')",
            name="ck_security_devices_reg_status",
        ),
        sa.CheckConstraint(
            "health_status IN ('healthy', 'degraded', 'offline', 'tampered', 'flagged')",
            name="ck_security_devices_health",
        ),
    )
    op.create_index("ix_security_devices_device_uid", "security_devices", ["device_uid"])
    op.create_index("ix_security_devices_device_code", "security_devices", ["device_code"])
    op.create_index("ix_security_devices_centre", "security_devices", ["centre_id"])

    op.create_table(
        "security_incidents",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("incident_uid", sa.String(length=36), nullable=False),
        sa.Column("incident_code", sa.String(length=48), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=True),
        sa.Column("paper_id", sa.Integer(), nullable=True),
        sa.Column("paper_version", sa.Integer(), nullable=True),
        sa.Column("exam_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False, server_default="medium"),
        sa.Column("escalation_level", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("escalation_label", sa.String(length=48), nullable=False, server_default="warning_1"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="open"),
        sa.Column("event_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("flagged_centre", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("confirmed_compromise", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("assigned_to_user_id", sa.Integer(), nullable=True),
        sa.Column("investigation_notes", sa.Text(), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["device_id"], ["security_devices.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["assigned_to_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("incident_uid"),
        sa.UniqueConstraint("incident_code"),
        sa.CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')",
            name="ck_security_incidents_severity",
        ),
        sa.CheckConstraint(
            "escalation_label IN ('warning_1', 'warning_2', 'critical_escalation', 'confirmed_compromise')",
            name="ck_security_incidents_escalation_label",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'investigating', 'contained', 'resolved', 'false_positive')",
            name="ck_security_incidents_status",
        ),
    )
    op.create_index("ix_security_incidents_uid", "security_incidents", ["incident_uid"])
    op.create_index("ix_security_incidents_centre_status", "security_incidents", ["centre_id", "status"])
    op.create_index("ix_security_incidents_severity_created", "security_incidents", ["severity", "created_at"])

    op.create_table(
        "security_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("event_id", sa.String(length=36), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=True),
        sa.Column("paper_id", sa.Integer(), nullable=True),
        sa.Column("paper_version", sa.Integer(), nullable=True),
        sa.Column("exam_id", sa.Integer(), nullable=True),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("severity", sa.String(length=16), nullable=False, server_default="medium"),
        sa.Column("classification", sa.String(length=32), nullable=False, server_default="suspicious"),
        sa.Column("escalation_stage", sa.String(length=32), nullable=False, server_default="none"),
        sa.Column("actor_identity", sa.String(length=120), nullable=False, server_default="unknown"),
        sa.Column("process_identity", sa.String(length=200), nullable=False, server_default="unknown"),
        sa.Column("file_path_redacted", sa.String(length=260), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("evidence_hash", sa.String(length=64), nullable=False),
        sa.Column("previous_event_hash", sa.String(length=64), nullable=False),
        sa.Column("chain_verified", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("synchronization_status", sa.String(length=24), nullable=False, server_default="synced"),
        sa.Column("sync_batch_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["device_id"], ["security_devices.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["incident_id"], ["security_incidents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id"),
        sa.UniqueConstraint("device_id", "sequence_number", name="uq_security_events_device_seq"),
        sa.CheckConstraint(
            "severity IN ('info', 'low', 'medium', 'high', 'critical')",
            name="ck_security_events_severity",
        ),
        sa.CheckConstraint(
            "classification IN ('suspicious', 'confirmed_compromise', 'benign_system', 'operational')",
            name="ck_security_events_classification",
        ),
        sa.CheckConstraint(
            "escalation_stage IN ('none', 'warning_1', 'warning_2', 'critical_escalation', 'confirmed_compromise')",
            name="ck_security_events_escalation_stage",
        ),
        sa.CheckConstraint(
            "synchronization_status IN ('synced', 'buffered_reconciled', 'verified')",
            name="ck_security_events_sync_status",
        ),
    )
    op.create_index("ix_security_events_event_id", "security_events", ["event_id"])
    op.create_index("ix_security_events_event_type", "security_events", ["event_type"])
    op.create_index("ix_security_events_timestamp", "security_events", ["timestamp"])
    op.create_index("ix_security_events_evidence_hash", "security_events", ["evidence_hash"])
    op.create_index("ix_security_events_centre_ts", "security_events", ["centre_id", "timestamp"])
    op.create_index("ix_security_events_device_ts", "security_events", ["device_id", "timestamp"])
    op.create_index("ix_security_events_severity_ts", "security_events", ["severity", "timestamp"])

    op.create_table(
        "security_incident_actions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("actor_username", sa.String(length=80), nullable=False),
        sa.Column("action_type", sa.String(length=48), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=True),
        sa.Column("to_status", sa.String(length=32), nullable=True),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["incident_id"], ["security_incidents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_security_incident_actions_inc", "security_incident_actions", ["incident_id", "created_at"])

    op.create_table(
        "security_event_syncs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("sync_batch_id", sa.String(length=64), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("submitted_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("accepted_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duplicate_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rejected_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("chain_verified", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("sync_status", sa.String(length=24), nullable=False, server_default="completed"),
        sa.Column(
            "details_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["device_id"], ["security_devices.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sync_batch_id"),
    )
    op.create_index("ix_security_event_syncs_device_ts", "security_event_syncs", ["device_id", "synced_at"])

    op.create_table(
        "security_agent_nonces",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("nonce", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["device_id"], ["security_devices.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("device_id", "nonce", name="uq_security_agent_nonce"),
    )
    op.create_index("ix_security_agent_nonces_expires", "security_agent_nonces", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_security_agent_nonces_expires", table_name="security_agent_nonces")
    op.drop_table("security_agent_nonces")
    op.drop_index("ix_security_event_syncs_device_ts", table_name="security_event_syncs")
    op.drop_table("security_event_syncs")
    op.drop_index("ix_security_incident_actions_inc", table_name="security_incident_actions")
    op.drop_table("security_incident_actions")
    op.drop_index("ix_security_events_severity_ts", table_name="security_events")
    op.drop_index("ix_security_events_device_ts", table_name="security_events")
    op.drop_index("ix_security_events_centre_ts", table_name="security_events")
    op.drop_index("ix_security_events_evidence_hash", table_name="security_events")
    op.drop_index("ix_security_events_timestamp", table_name="security_events")
    op.drop_index("ix_security_events_event_type", table_name="security_events")
    op.drop_index("ix_security_events_event_id", table_name="security_events")
    op.drop_table("security_events")
    op.drop_index("ix_security_incidents_severity_created", table_name="security_incidents")
    op.drop_index("ix_security_incidents_centre_status", table_name="security_incidents")
    op.drop_index("ix_security_incidents_uid", table_name="security_incidents")
    op.drop_table("security_incidents")
    op.drop_index("ix_security_devices_centre", table_name="security_devices")
    op.drop_index("ix_security_devices_device_code", table_name="security_devices")
    op.drop_index("ix_security_devices_device_uid", table_name="security_devices")
    op.drop_table("security_devices")
