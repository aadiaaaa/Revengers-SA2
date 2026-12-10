"""Add Stage 4 Question Exposure Ledger (questions.exposure_state + question_exposure_events)."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "018_exposure_ledger_stage4"
down_revision: Union[str, None] = "017_ghost_pulse_stage3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "questions",
        sa.Column("exposure_state", sa.String(length=24), nullable=False, server_default="ACTIVE"),
    )
    op.create_check_constraint(
        "ck_questions_exposure_state",
        "questions",
        "exposure_state IN ('ACTIVE', 'REVIEW_REQUIRED', 'RESTRICTED', 'RETIRED')",
    )

    op.create_table(
        "question_exposure_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("event_code", sa.String(length=64), nullable=False),
        sa.Column("question_id", sa.Integer(), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=True),
        sa.Column("source_system", sa.String(length=48), nullable=False),
        sa.Column("source_ref", sa.String(length=120), nullable=True),
        sa.Column("previous_state", sa.String(length=24), nullable=False),
        sa.Column("new_state", sa.String(length=24), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("actor_username", sa.String(length=80), nullable=False, server_default="system"),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["question_id"], ["questions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_code"),
        sa.CheckConstraint(
            "new_state IN ('ACTIVE', 'REVIEW_REQUIRED', 'RESTRICTED', 'RETIRED')",
            name="ck_q_exp_new_state",
        ),
    )
    op.create_index(
        "ix_q_exp_events_q_created",
        "question_exposure_events",
        ["question_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_q_exp_events_q_created", table_name="question_exposure_events")
    op.drop_table("question_exposure_events")
    op.drop_constraint("ck_questions_exposure_state", "questions", type_="check")
    op.drop_column("questions", "exposure_state")
