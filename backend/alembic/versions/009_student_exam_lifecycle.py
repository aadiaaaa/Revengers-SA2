"""Add student exam expires_at, expired_at columns and expired submission status

Revision ID: 009_student_exam_lifecycle
Revises: 008_paper_lifecycle_pipeline
Create Date: 2026-12-10
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "009_student_exam_lifecycle"
down_revision: Union[str, Sequence[str], None] = "008_paper_lifecycle_pipeline"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "examination_assignments",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "examination_assignments",
        sa.Column("expired_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.drop_constraint("ck_exam_assign_submission", "examination_assignments", type_="check")
    op.create_check_constraint(
        "ck_exam_assign_submission",
        "examination_assignments",
        "submission_status IN ('not_started', 'in_progress', 'submitted', 'expired')",
    )

    op.execute(
        """
        UPDATE examination_assignments AS ea
        SET expires_at = ea.started_at + (COALESCE(es.duration_minutes, 120) * INTERVAL '1 minute')
        FROM exam_sessions AS es
        WHERE ea.session_id = es.id
          AND ea.started_at IS NOT NULL
          AND ea.expires_at IS NULL;
        """
    )


def downgrade() -> None:
    op.execute(
        "UPDATE examination_assignments SET submission_status = 'submitted' WHERE submission_status = 'expired';"
    )
    op.drop_constraint("ck_exam_assign_submission", "examination_assignments", type_="check")
    op.create_check_constraint(
        "ck_exam_assign_submission",
        "examination_assignments",
        "submission_status IN ('not_started', 'in_progress', 'submitted')",
    )
    op.drop_column("examination_assignments", "expired_at")
    op.drop_column("examination_assignments", "expires_at")
