"""investigations.consent_declared: the basis the operator declared

A run has a basis or it should not exist. The interface asks the operator to confirm
"This is my own account, or the owner agreed to this check." and that confirmation is
now stored with the investigation, as a boolean and the UTC moment it was given.

Two things this column is not. It is not a verification: the system cannot check
whether the declaration is true, and nothing in the API or the log may suggest it
did. It is not defaulted to false: a NULL says the basis was not recorded, which is
what every row created before this revision is, and "not recorded" must not be read
as "declined". A caller that does not declare a basis is refused before a row is
written, so a new row with a NULL here is a row from before the gate, not a run that
slipped through it.

Revision ID: 0009_investigation_consent
Revises: 0008_investigation_operator
"""

from __future__ import annotations

from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009_investigation_consent"
down_revision: Union[str, None] = "0008_investigation_operator"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "investigations",
        sa.Column("consent_declared", sa.Boolean(), nullable=True),
    )
    op.add_column(
        "investigations",
        sa.Column("consent_declared_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("investigations", "consent_declared_at")
    op.drop_column("investigations", "consent_declared")
