"""Backfill offline connectivity_mode for pre-existing Feature 1 centres CTR-401..CTR-500

Revision ID: 005_backfill_offline_centres
Revises: 004_trustee_release_unlock
Create Date: 2026-12-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "005_backfill_offline_centres"
down_revision: Union[str, Sequence[str], None] = "004_trustee_release_unlock"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE centres SET connectivity_mode = 'offline' "
            "WHERE code >= 'CTR-401' AND code <= 'CTR-500' AND connectivity_mode = 'online'"
        )
    )


def downgrade() -> None:
    # Keep data intact on downgrade; connectivity_mode remains valid under check constraint
    pass
