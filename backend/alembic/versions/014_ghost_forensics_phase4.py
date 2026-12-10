"""Add Ghost Forensics Phase 4 cases, immutable evidence, custody chain, annotations, findings, and reports

Revision ID: 014_ghost_forensics_phase4
Revises: 013_ghost_regeneration_phase3
Create Date: 2026-12-11
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "014_ghost_forensics_phase4"
down_revision: Union[str, Sequence[str], None] = "013_ghost_regeneration_phase3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("ck_roles_code", "roles", type_="check")
    op.create_check_constraint(
        "ck_roles_code",
        "roles",
        "code IN ('SUPER_ADMIN', 'EXAM_TRUSTEE', 'SETTER', 'CENTRE_ADMIN', 'INVIGILATOR', 'STUDENT', 'INVESTIGATOR')",
    )
    op.drop_constraint("ck_users_role_code", "users", type_="check")
    op.create_check_constraint(
        "ck_users_role_code",
        "users",
        "role_code IN ('SUPER_ADMIN', 'EXAM_TRUSTEE', 'SETTER', 'CENTRE_ADMIN', 'INVIGILATOR', 'STUDENT', 'INVESTIGATOR')",
    )

    op.create_table(
        "forensic_cases",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("case_uid", sa.String(length=36), nullable=False),
        sa.Column("case_code", sa.String(length=48), nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=True),
        sa.Column("containment_request_id", sa.Integer(), nullable=True),
        sa.Column("exam_id", sa.Integer(), nullable=True),
        sa.Column("centre_id", sa.Integer(), nullable=True),
        sa.Column("paper_id", sa.Integer(), nullable=True),
        sa.Column("paper_version", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=220), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False, server_default="high"),
        sa.Column("trigger_source", sa.String(length=32), nullable=False, server_default="manual"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="open"),
        sa.Column("allow_multiple_for_incident", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("assigned_investigator_user_id", sa.Integer(), nullable=True),
        sa.Column("assigned_investigator_username", sa.String(length=80), nullable=True),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("created_by_username", sa.String(length=80), nullable=False, server_default="system-forensics"),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_by_username", sa.String(length=80), nullable=True),
        sa.Column("closure_reason", sa.Text(), nullable=True),
        sa.Column("final_findings_summary", sa.Text(), nullable=True),
        sa.Column("integrity_warning", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("integrity_warning_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["incident_id"], ["security_incidents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["containment_request_id"], ["containment_requests.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["assigned_investigator_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint("severity IN ('medium', 'high', 'critical')", name="ck_forensic_cases_severity"),
        sa.CheckConstraint(
            "status IN ('open', 'under_investigation', 'awaiting_review', 'closed')",
            name="ck_forensic_cases_status",
        ),
        sa.CheckConstraint(
            "trigger_source IN ('auto_compromise', 'auto_tamper', 'auto_containment', 'auto_critical_escalation', 'manual')",
            name="ck_forensic_cases_trigger_source",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_forensic_cases_case_uid", "forensic_cases", ["case_uid"], unique=True)
    op.create_index("ix_forensic_cases_case_code", "forensic_cases", ["case_code"], unique=True)
    op.create_index("ix_forensic_cases_status", "forensic_cases", ["status", "created_at"])
    op.create_index("ix_forensic_cases_centre", "forensic_cases", ["centre_id", "status"])
    op.create_index("ix_forensic_cases_investigator", "forensic_cases", ["assigned_investigator_user_id", "status"])
    op.create_index(
        "uq_forensic_cases_primary_incident",
        "forensic_cases",
        ["incident_id"],
        unique=True,
        postgresql_where=sa.text(
            "incident_id IS NOT NULL AND allow_multiple_for_incident = false AND status <> 'closed'"
        ),
    )

    op.create_table(
        "forensic_evidence",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("evidence_uid", sa.String(length=36), nullable=False),
        sa.Column("evidence_code", sa.String(length=48), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("source_system", sa.String(length=48), nullable=False),
        sa.Column("source_table", sa.String(length=64), nullable=False),
        sa.Column("source_record_id", sa.String(length=64), nullable=False),
        sa.Column("original_snapshot_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("original_content_hash", sa.String(length=64), nullable=False),
        sa.Column("evidence_integrity_hash", sa.String(length=64), nullable=False),
        sa.Column("collection_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("collector_user_id", sa.Integer(), nullable=True),
        sa.Column("collector_username", sa.String(length=80), nullable=False, server_default="system-forensics"),
        sa.Column("preservation_status", sa.String(length=24), nullable=False, server_default="preserved"),
        sa.Column("integrity_status", sa.String(length=24), nullable=False, server_default="verified"),
        sa.Column("sentinel_chain_verified", sa.Boolean(), nullable=True),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verification_note", sa.Text(), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["case_id"], ["forensic_cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["collector_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "integrity_status IN ('verified', 'unverified', 'compromised')",
            name="ck_forensic_evidence_integrity_status",
        ),
        sa.CheckConstraint(
            "preservation_status IN ('preserved', 'verified', 'unverified', 'compromised', 'missing_source')",
            name="ck_forensic_evidence_preservation_status",
        ),
        sa.UniqueConstraint("case_id", "source_table", "source_record_id", name="uq_forensic_evidence_case_source"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_forensic_evidence_evidence_uid", "forensic_evidence", ["evidence_uid"], unique=True)
    op.create_index("ix_forensic_evidence_evidence_code", "forensic_evidence", ["evidence_code"], unique=True)
    op.create_index("ix_forensic_evidence_case_id", "forensic_evidence", ["case_id"])
    op.create_index("ix_forensic_evidence_original_content_hash", "forensic_evidence", ["original_content_hash"])
    op.create_index("ix_forensic_evidence_evidence_integrity_hash", "forensic_evidence", ["evidence_integrity_hash"])
    op.create_index("ix_forensic_evidence_case_cat", "forensic_evidence", ["case_id", "category"])

    op.create_table(
        "evidence_custody_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("evidence_id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("actor_username", sa.String(length=80), nullable=False),
        sa.Column("actor_role", sa.String(length=32), nullable=False, server_default="SYSTEM"),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("previous_custody_hash", sa.String(length=64), nullable=False),
        sa.Column("current_custody_hash", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("signature_algorithm", sa.String(length=24), nullable=True),
        sa.Column("signature_b64", sa.Text(), nullable=True),
        sa.Column("signing_key_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["evidence_id"], ["forensic_evidence.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["case_id"], ["forensic_cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "action IN ('collected', 'inspected', 'verified', 'exported', 'transferred', 'annotated_ref', 'flagged_compromised')",
            name="ck_evidence_custody_action",
        ),
        sa.UniqueConstraint("evidence_id", "sequence_number", name="uq_evidence_custody_seq"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_evidence_custody_events_evidence_id", "evidence_custody_events", ["evidence_id"])
    op.create_index("ix_evidence_custody_events_case_id", "evidence_custody_events", ["case_id"])
    op.create_index("ix_evidence_custody_case_ts", "evidence_custody_events", ["case_id", "timestamp"])

    op.create_table(
        "forensic_annotations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("annotation_uid", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("evidence_id", sa.Integer(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("parent_annotation_id", sa.Integer(), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("author_user_id", sa.Integer(), nullable=True),
        sa.Column("author_username", sa.String(length=80), nullable=False),
        sa.Column("author_role", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["case_id"], ["forensic_cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["evidence_id"], ["forensic_evidence.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parent_annotation_id"], ["forensic_annotations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["author_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("annotation_uid", name="uq_forensic_annotations_uid"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_forensic_annotations_case_id", "forensic_annotations", ["case_id"])
    op.create_index("ix_forensic_annotations_evidence_id", "forensic_annotations", ["evidence_id"])
    op.create_index("ix_forensic_annotations_evidence", "forensic_annotations", ["evidence_id", "version_number"])

    op.create_table(
        "forensic_findings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("finding_uid", sa.String(length=36), nullable=False),
        sa.Column("finding_code", sa.String(length=48), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("supporting_evidence_ids_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("contradicting_evidence_ids_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("confidence_level", sa.String(length=32), nullable=False, server_default="low"),
        sa.Column("investigation_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("investigator_user_id", sa.Integer(), nullable=True),
        sa.Column("investigator_username", sa.String(length=80), nullable=False),
        sa.Column("review_status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column("reviewed_by_username", sa.String(length=80), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["case_id"], ["forensic_cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["investigator_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "confidence_level IN ('insufficient_evidence', 'low', 'moderate', 'high')",
            name="ck_forensic_findings_confidence",
        ),
        sa.CheckConstraint(
            "review_status IN ('draft', 'submitted_for_review', 'verified', 'rejected')",
            name="ck_forensic_findings_review_status",
        ),
        sa.UniqueConstraint("finding_uid", name="uq_forensic_findings_uid"),
        sa.UniqueConstraint("finding_code", name="uq_forensic_findings_code"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_forensic_findings_case_id", "forensic_findings", ["case_id"])
    op.create_index("ix_forensic_findings_case", "forensic_findings", ["case_id", "review_status"])

    op.create_table(
        "forensic_reports",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("report_uid", sa.String(length=36), nullable=False),
        sa.Column("report_code", sa.String(length=48), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("parent_report_id", sa.Integer(), nullable=True),
        sa.Column("report_content_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("evidence_ids_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("integrity_hash", sa.String(length=64), nullable=False),
        sa.Column("author_user_id", sa.Integer(), nullable=True),
        sa.Column("author_username", sa.String(length=80), nullable=False),
        sa.Column("review_status", sa.String(length=24), nullable=False, server_default="draft"),
        sa.Column("reviewed_by_user_id", sa.Integer(), nullable=True),
        sa.Column("reviewed_by_username", sa.String(length=80), nullable=True),
        sa.Column("approved_by_username", sa.String(length=80), nullable=True),
        sa.Column("finalization_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("amendment_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["case_id"], ["forensic_cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parent_report_id"], ["forensic_reports.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["author_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "review_status IN ('draft', 'under_review', 'finalized', 'superseded')",
            name="ck_forensic_reports_review_status",
        ),
        sa.UniqueConstraint("report_uid", name="uq_forensic_reports_uid"),
        sa.UniqueConstraint("report_code", name="uq_forensic_reports_code"),
        sa.UniqueConstraint("case_id", "version_number", name="uq_forensic_reports_case_ver"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_forensic_reports_case_id", "forensic_reports", ["case_id"])
    op.create_index("ix_forensic_reports_integrity_hash", "forensic_reports", ["integrity_hash"])
    op.create_index("ix_forensic_reports_case", "forensic_reports", ["case_id", "version_number"])


def downgrade() -> None:
    op.drop_table("forensic_reports")
    op.drop_table("forensic_findings")
    op.drop_table("forensic_annotations")
    op.drop_table("evidence_custody_events")
    op.drop_table("forensic_evidence")
    op.drop_index("uq_forensic_cases_primary_incident", table_name="forensic_cases")
    op.drop_table("forensic_cases")
    op.execute("DELETE FROM users WHERE role_code = 'INVESTIGATOR'")
    op.execute("DELETE FROM roles WHERE code = 'INVESTIGATOR'")
    op.drop_constraint("ck_users_role_code", "users", type_="check")
    op.create_check_constraint(
        "ck_users_role_code",
        "users",
        "role_code IN ('SUPER_ADMIN', 'EXAM_TRUSTEE', 'SETTER', 'CENTRE_ADMIN', 'INVIGILATOR', 'STUDENT')",
    )
    op.drop_constraint("ck_roles_code", "roles", type_="check")
    op.create_check_constraint(
        "ck_roles_code",
        "roles",
        "code IN ('SUPER_ADMIN', 'EXAM_TRUSTEE', 'SETTER', 'CENTRE_ADMIN', 'INVIGILATOR', 'STUDENT')",
    )
