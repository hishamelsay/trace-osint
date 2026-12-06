"""Record when the self-check was last re-run for coverage, so a restart cannot storm it.

The coverage refresh runs when the stored result no longer covers the catalog: a
platform added since the row was written leaves the page unable to state a verdict
for it. The guard that keeps that to about once an hour has to survive a restart,
because a deploy is exactly when a burst of requests arrives and a guard held in
process memory reads "never attempted" at that moment.

The attempt is written before the run starts, so a platform that cannot be reached
cannot turn every request into a fresh attempt either.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012_catalog_refresh_attempts"
down_revision = "0011_selfcheck_results"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "catalog_refresh_attempts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("trigger", sa.String(length=40), nullable=False, server_default="coverage"),
    )
    op.create_index(
        "ix_catalog_refresh_attempts_attempted_at",
        "catalog_refresh_attempts",
        ["attempted_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_catalog_refresh_attempts_attempted_at", table_name="catalog_refresh_attempts"
    )
    op.drop_table("catalog_refresh_attempts")
