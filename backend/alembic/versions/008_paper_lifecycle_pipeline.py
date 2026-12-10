"""Add paper lifecycle metadata, Merkle/release foreign keys, and generation_outbox table

Revision ID: 008_paper_lifecycle_pipeline
Revises: 007_rbac_multi_portal
Create Date: 2026-12-10
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "008_paper_lifecycle_pipeline"
down_revision: Union[str, Sequence[str], None] = "007_rbac_multi_portal"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "papers",
        sa.Column("bank_version", sa.String(length=48), nullable=False, server_default="QB-V1"),
    )
    op.add_column(
        "papers",
        sa.Column("lifecycle_status", sa.String(length=32), nullable=False, server_default="GENERATED"),
    )
    op.add_column(
        "papers",
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
    )
    op.add_column(
        "papers",
        sa.Column("creator_username", sa.String(length=80), nullable=False, server_default="system-admin"),
    )
    op.add_column(
        "papers",
        sa.Column("merkle_registry_id", sa.Integer(), nullable=True),
    )
    op.add_column(
        "papers",
        sa.Column("merkle_leaf_hash", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "papers",
        sa.Column("merkle_root", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "papers",
        sa.Column("merkle_registered_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "papers",
        sa.Column("release_request_id", sa.Integer(), nullable=True),
    )
    op.add_column(
        "papers",
        sa.Column("authorized_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "papers",
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_papers_created_by_user_id",
        "papers",
        "users",
        ["created_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_papers_merkle_registry_id",
        "papers",
        "assignment_registries",
        ["merkle_registry_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_papers_release_request_id",
        "papers",
        "release_requests",
        ["release_request_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        "ck_papers_lifecycle_status",
        "papers",
        "lifecycle_status IN ('GENERATED', 'MERKLE_REGISTERED', 'AWAITING_AUTHORIZATION', 'AUTHORIZED', 'RELEASED')",
    )
    op.create_index("ix_papers_lifecycle_status", "papers", ["exam_id", "lifecycle_status"])

    op.create_table(
        "generation_outbox",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=48), nullable=False, server_default="PAPER_BATCH_CREATED"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "payload_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["job_id"], ["generation_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("job_id", "event_type", name="uq_generation_outbox_job_event"),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_generation_outbox_status",
        ),
    )
    op.create_index("ix_generation_outbox_status_created", "generation_outbox", ["status", "created_at"])

    # Backfill existing paper rows from existing Merkle registry leaves and release requests
    op.execute(
        """
        UPDATE papers AS p
        SET
            merkle_registry_id = sub.registry_id,
            merkle_leaf_hash = sub.leaf_hash,
            merkle_root = sub.merkle_root,
            merkle_registered_at = COALESCE(sub.reg_created_at, p.created_at),
            lifecycle_status = 'MERKLE_REGISTERED'
        FROM (
            SELECT DISTINCT ON (arl.paper_id)
                arl.paper_id,
                arl.registry_id,
                arl.leaf_hash,
                ar.merkle_root,
                ar.created_at AS reg_created_at
            FROM assignment_registry_leaves AS arl
            JOIN assignment_registries AS ar ON ar.id = arl.registry_id
            ORDER BY arl.paper_id, ar.registry_version DESC, arl.id DESC
        ) AS sub
        WHERE p.id = sub.paper_id
          AND p.merkle_registry_id IS NULL;
        """
    )

    op.execute(
        """
        UPDATE papers AS p
        SET
            release_request_id = req.id,
            authorized_at = CASE
                WHEN req.status = 'authorized' THEN COALESCE(rc.created_at, req.created_at)
                ELSE p.authorized_at
            END,
            lifecycle_status = CASE
                WHEN EXISTS (
                    SELECT 1 FROM centre_release_events AS cre
                    WHERE cre.release_request_id = req.id
                      AND cre.centre_id = p.centre_id
                      AND cre.event_type IN ('online_centre_unlocked', 'offline_centre_unlocked')
                      AND cre.outcome = 'success'
                ) THEN 'RELEASED'
                WHEN req.status = 'authorized' THEN 'AUTHORIZED'
                WHEN req.status IN ('pending', 'awaiting_quorum', 'quorum_reached') THEN 'AWAITING_AUTHORIZATION'
                ELSE p.lifecycle_status
            END,
            released_at = CASE
                WHEN EXISTS (
                    SELECT 1 FROM centre_release_events AS cre
                    WHERE cre.release_request_id = req.id
                      AND cre.centre_id = p.centre_id
                      AND cre.event_type IN ('online_centre_unlocked', 'offline_centre_unlocked')
                      AND cre.outcome = 'success'
                ) THEN NOW()
                ELSE p.released_at
            END
        FROM release_requests AS req
        LEFT JOIN release_certificates AS rc ON rc.release_request_id = req.id
        WHERE p.merkle_registry_id = req.registry_id
          AND (req.target_centre_id IS NULL OR req.target_centre_id = p.centre_id);
        """
    )


def downgrade() -> None:
    op.drop_index("ix_generation_outbox_status_created", table_name="generation_outbox")
    op.drop_table("generation_outbox")

    op.drop_index("ix_papers_lifecycle_status", table_name="papers")
    op.drop_constraint("ck_papers_lifecycle_status", "papers", type_="check")
    op.drop_constraint("fk_papers_release_request_id", "papers", type_="foreignkey")
    op.drop_constraint("fk_papers_merkle_registry_id", "papers", type_="foreignkey")
    op.drop_constraint("fk_papers_created_by_user_id", "papers", type_="foreignkey")
    op.drop_column("papers", "released_at")
    op.drop_column("papers", "authorized_at")
    op.drop_column("papers", "release_request_id")
    op.drop_column("papers", "merkle_registered_at")
    op.drop_column("papers", "merkle_root")
    op.drop_column("papers", "merkle_leaf_hash")
    op.drop_column("papers", "merkle_registry_id")
    op.drop_column("papers", "creator_username")
    op.drop_column("papers", "created_by_user_id")
    op.drop_column("papers", "lifecycle_status")
    op.drop_column("papers", "bank_version")
