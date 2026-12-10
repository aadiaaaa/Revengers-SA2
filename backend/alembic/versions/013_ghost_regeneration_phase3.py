"""Add Ghost Regeneration Phase 3 paper_version_questions, regeneration_jobs, and audit tables

Revision ID: 013_ghost_regeneration_phase3
Revises: 012_ghost_lockdown_phase2
Create Date: 2026-12-10
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "013_ghost_regeneration_phase3"
down_revision: Union[str, Sequence[str], None] = "012_ghost_lockdown_phase2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "examination_assignments",
        sa.Column("paper_version_number", sa.Integer(), nullable=False, server_default="1"),
    )

    op.add_column("paper_versions", sa.Column("parent_version_id", sa.Integer(), nullable=True))
    op.add_column("paper_versions", sa.Column("regeneration_job_id", sa.Integer(), nullable=True))
    op.add_column("paper_versions", sa.Column("question_set_hash", sa.String(length=64), nullable=True))
    op.add_column("paper_versions", sa.Column("easy_count", sa.Integer(), nullable=True))
    op.add_column("paper_versions", sa.Column("medium_count", sa.Integer(), nullable=True))
    op.add_column("paper_versions", sa.Column("hard_count", sa.Integer(), nullable=True))
    op.add_column("paper_versions", sa.Column("max_setter_count", sa.Integer(), nullable=True))
    op.add_column("paper_versions", sa.Column("distinct_setters", sa.Integer(), nullable=True))
    op.add_column("paper_versions", sa.Column("overlap_with_parent", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_paper_versions_parent_version",
        "paper_versions",
        "paper_versions",
        ["parent_version_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.create_table(
        "paper_version_questions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("paper_version_id", sa.Integer(), nullable=False),
        sa.Column("paper_id", sa.Integer(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("question_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("marks", sa.Integer(), nullable=False, server_default="1"),
        sa.ForeignKeyConstraint(["paper_version_id"], ["paper_versions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["question_id"], ["questions.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("paper_version_id", "question_id", name="uq_pvq_version_question"),
        sa.UniqueConstraint("paper_version_id", "position", name="uq_pvq_version_position"),
        sa.CheckConstraint("position >= 1", name="ck_pvq_position_pos"),
        sa.CheckConstraint("marks > 0", name="ck_pvq_marks_pos"),
    )
    op.create_index("ix_pvq_paper_ver", "paper_version_questions", ["paper_id", "version_number"])

    op.create_table(
        "regeneration_jobs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("job_uid", sa.String(length=36), nullable=False),
        sa.Column("job_code", sa.String(length=48), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("centre_id", sa.Integer(), nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=True),
        sa.Column("containment_request_id", sa.Integer(), nullable=True),
        sa.Column("original_paper_id", sa.Integer(), nullable=False),
        sa.Column("original_version_id", sa.Integer(), nullable=False),
        sa.Column("original_version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("replacement_version_id", sa.Integer(), nullable=True),
        sa.Column("replacement_version_number", sa.Integer(), nullable=True),
        sa.Column("replacement_package_id", sa.Integer(), nullable=True),
        sa.Column("replacement_registry_id", sa.Integer(), nullable=True),
        sa.Column("replacement_release_request_id", sa.Integer(), nullable=True),
        sa.Column("overall_status", sa.String(length=32), nullable=False, server_default="generation_pending"),
        sa.Column("generation_status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("approval_status", sa.String(length=24), nullable=False, server_default="not_started"),
        sa.Column("delivery_status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("verification_status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("activation_status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("is_offline_centre", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("offline_contingency_required", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("offline_contingency_note", sa.Text(), nullable=True),
        sa.Column("overlap_with_compromised_count", sa.Integer(), nullable=True),
        sa.Column(
            "constraints_summary_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("approved_package_hash", sa.String(length=64), nullable=True),
        sa.Column("approved_merkle_root", sa.String(length=64), nullable=True),
        sa.Column("trustee_approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("initiated_by_username", sa.String(length=80), nullable=False, server_default="system-admin"),
        sa.Column("activated_by_username", sa.String(length=80), nullable=True),
        sa.Column("ack_device_id", sa.Integer(), nullable=True),
        sa.Column("ack_nonce", sa.String(length=64), nullable=True),
        sa.Column("ack_signature_b64", sa.Text(), nullable=True),
        sa.Column(
            "ack_payload_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["incident_id"], ["security_incidents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["containment_request_id"], ["containment_requests.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["original_paper_id"], ["papers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["original_version_id"], ["paper_versions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["replacement_version_id"], ["paper_versions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["replacement_package_id"], ["encrypted_packages.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["replacement_registry_id"], ["assignment_registries.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["replacement_release_request_id"], ["release_requests.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["ack_device_id"], ["security_devices.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_uid"),
        sa.UniqueConstraint("job_code"),
        sa.CheckConstraint(
            "overall_status IN ("
            "'generation_pending', 'generated', 'awaiting_approval', 'approved', "
            "'distribution_pending', 'delivered', 'verification_pending', 'verified', "
            "'ready_for_activation', 'active', 'failed'"
            ")",
            name="ck_regen_jobs_overall_status",
        ),
        sa.CheckConstraint(
            "generation_status IN ('pending', 'generated', 'failed')",
            name="ck_regen_jobs_gen_status",
        ),
        sa.CheckConstraint(
            "approval_status IN ('not_started', 'awaiting_trustees', 'approved', 'rejected', 'invalidated')",
            name="ck_regen_jobs_approval_status",
        ),
        sa.CheckConstraint(
            "delivery_status IN ('pending', 'distribution_pending', 'delivered', 'failed')",
            name="ck_regen_jobs_delivery_status",
        ),
        sa.CheckConstraint(
            "verification_status IN ('pending', 'verification_pending', 'verified', 'failed')",
            name="ck_regen_jobs_verification_status",
        ),
        sa.CheckConstraint(
            "activation_status IN ('pending', 'ready_for_activation', 'active', 'blocked')",
            name="ck_regen_jobs_activation_status",
        ),
    )
    op.create_index("ix_regen_jobs_uid", "regeneration_jobs", ["job_uid"])
    op.create_index("ix_regen_jobs_code", "regeneration_jobs", ["job_code"])
    op.create_index("ix_regen_jobs_centre_status", "regeneration_jobs", ["centre_id", "overall_status"])
    op.create_index("ix_regen_jobs_orig_paper", "regeneration_jobs", ["original_paper_id", "original_version_id"])
    # Ensure at most ONE non-failed regeneration job exists for a given original_version_id
    op.execute(
        """
        CREATE UNIQUE INDEX uq_regen_jobs_active_orig_version
        ON regeneration_jobs (original_version_id)
        WHERE overall_status <> 'failed'
        """
    )

    op.create_foreign_key(
        "fk_paper_versions_regen_job_id",
        "paper_versions",
        "regeneration_jobs",
        ["regeneration_job_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.create_table(
        "regeneration_audit_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("regeneration_job_id", sa.Integer(), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("actor_username", sa.String(length=80), nullable=False),
        sa.Column("actor_role", sa.String(length=32), nullable=False, server_default="SYSTEM"),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=True),
        sa.Column("to_status", sa.String(length=32), nullable=True),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column(
            "details_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["regeneration_job_id"], ["regeneration_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_regen_audit_job_ts", "regeneration_audit_events", ["regeneration_job_id", "created_at"])

    # Backfill v1 question snapshots & hash metadata for all existing paper_versions
    op.execute(
        """
        UPDATE paper_versions pv
        SET
            question_set_hash = p.question_set_hash,
            easy_count = p.easy_count,
            medium_count = p.medium_count,
            hard_count = p.hard_count,
            max_setter_count = p.max_setter_count,
            distinct_setters = p.distinct_setters
        FROM papers p
        WHERE pv.paper_id = p.id AND pv.version_number = p.current_version
        """
    )
    op.execute(
        """
        INSERT INTO paper_version_questions (paper_version_id, paper_id, version_number, question_id, position, marks)
        SELECT pv.id, pq.paper_id, pv.version_number, pq.question_id, pq.position, pq.marks
        FROM paper_questions pq
        JOIN paper_versions pv ON pv.paper_id = pq.paper_id AND pv.version_number = 1
        ON CONFLICT DO NOTHING
        """
    )


def downgrade() -> None:
    op.drop_index("ix_regen_audit_job_ts", table_name="regeneration_audit_events")
    op.drop_table("regeneration_audit_events")
    op.drop_constraint("fk_paper_versions_regen_job_id", "paper_versions", type_="foreignkey")
    op.execute("DROP INDEX IF EXISTS uq_regen_jobs_active_orig_version")
    op.drop_index("ix_regen_jobs_orig_paper", table_name="regeneration_jobs")
    op.drop_index("ix_regen_jobs_centre_status", table_name="regeneration_jobs")
    op.drop_index("ix_regen_jobs_code", table_name="regeneration_jobs")
    op.drop_index("ix_regen_jobs_uid", table_name="regeneration_jobs")
    op.drop_table("regeneration_jobs")
    op.drop_index("ix_pvq_paper_ver", table_name="paper_version_questions")
    op.drop_table("paper_version_questions")
    op.drop_constraint("fk_paper_versions_parent_version", "paper_versions", type_="foreignkey")
    op.drop_column("paper_versions", "overlap_with_parent")
    op.drop_column("paper_versions", "distinct_setters")
    op.drop_column("paper_versions", "max_setter_count")
    op.drop_column("paper_versions", "hard_count")
    op.drop_column("paper_versions", "medium_count")
    op.drop_column("paper_versions", "easy_count")
    op.drop_column("paper_versions", "question_set_hash")
    op.drop_column("paper_versions", "regeneration_job_id")
    op.drop_column("paper_versions", "parent_version_id")
    op.drop_column("examination_assignments", "paper_version_number")
