"""Allow 'paused' exam session status for invigilator pause/resume.

Revision ID: 023_exam_session_paused
Revises: 022_ttr_and_chaos_stage9_10
"""
from typing import Sequence, Union

from alembic import op

revision: str = "023_exam_session_paused"
down_revision: Union[str, Sequence[str], None] = "022_ttr_and_chaos_stage9_10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_exam_sessions_status", "exam_sessions", type_="check")
    op.create_check_constraint(
        "ck_exam_sessions_status",
        "exam_sessions",
        "status IN ('scheduled', 'live', 'paused', 'completed', 'locked')",
    )


def downgrade() -> None:
    op.execute("UPDATE exam_sessions SET status = 'live' WHERE status = 'paused'")
    op.drop_constraint("ck_exam_sessions_status", "exam_sessions", type_="check")
    op.create_check_constraint(
        "ck_exam_sessions_status",
        "exam_sessions",
        "status IN ('scheduled', 'live', 'completed', 'locked')",
    )
