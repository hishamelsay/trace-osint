"""Store the catalog self-check result, so the deployed service can state it.

The self-check wrote ``reports/selfcheck-latest.json`` to the local filesystem, and
the health endpoint read that file. On a host with no shell, no pre-deploy command
and no persistent disk, the file is never written: the page then says "checked 0 of
13 platforms", which reads as a broken tool rather than as a tool that has not been
verified yet.

A row is the same fact in the place the project already trusts. One row is the
current result; older rows are kept so the age of the last real run can be stated
after a failed attempt, rather than dropping to zero.

The full report is stored as JSON text rather than as one column per platform: the
report's shape is the self-check's own contract, and a reader of the table wants the
numbers and the payload, not a schema that has to grow with every platform.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0011_selfcheck_results"
down_revision = "0010_audit_guard_jsonb"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "selfcheck_results",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("checked_at", sa.String(length=40), nullable=False),
        sa.Column("tier", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("checked", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("verified", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("blocked", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("no_fixture", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("green", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("payload", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_selfcheck_results_checked_at", "selfcheck_results", ["checked_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_selfcheck_results_checked_at", table_name="selfcheck_results")
    op.drop_table("selfcheck_results")
