"""Enforce the confidence score range in the database.

Revision ID: 0002_findings_confidence_range
Revises: 72b110d04877
Create Date: 2026-12-05

The repository already refuses a score outside 0..1. This adds the same rule to
the storage layer, so a writer that bypasses the repository - a maintenance
script, a later service, a hand-run statement - cannot store 1.4.

SQLite cannot add a constraint in place, so batch mode rebuilds the table: create
a new one with the constraint, copy every row, drop the old table, rename. No row
is lost and the database file is never deleted. ``downgrade`` removes the
constraint the same way.
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0002_findings_confidence_range"
down_revision: Union[str, None] = "72b110d04877"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# The model names this constraint "confidence_range"; the metadata naming
# convention expands it to ck_findings_confidence_range. Batch mode applies the
# same convention while it rebuilds the table, so the short name is what both
# create and drop take, and the database ends up with the expanded name.
CONSTRAINT_NAME = "confidence_range"
CONDITION = "confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)"


def upgrade() -> None:
    with op.batch_alter_table("findings", schema=None) as batch_op:
        batch_op.create_check_constraint(CONSTRAINT_NAME, CONDITION)


def downgrade() -> None:
    with op.batch_alter_table("findings", schema=None) as batch_op:
        batch_op.drop_constraint(CONSTRAINT_NAME, type_="check")
