"""Record which sources an investigation asked for.

Revision ID: 0004_investigation_selected_sources
Revises: 0003_engine_tasks

Phase 3.1 makes the set of checked sources a property of the investigation
instead of "every registered source". The column is additive and nullable: a
NULL value means the historical behaviour - every source the engine can
contact - so existing rows keep exactly the meaning they had, and the downgrade
drops only this column.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_investigation_selected_sources"
down_revision = "0003_engine_tasks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add the nullable selected-sources column."""
    op.add_column("investigations", sa.Column("selected_sources", sa.JSON(), nullable=True))


def downgrade() -> None:
    """Drop the selected-sources column."""
    with op.batch_alter_table("investigations") as batch:
        batch.drop_column("selected_sources")
