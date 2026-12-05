"""investigations.operator: who asked for an investigation

Phase 4. The audit log has always had an actor column, but nothing ever wrote a
person into it: every entry said "system". This revision gives the investigation
the name of the operator who created it, so every entry written for that
investigation can carry it.

The width is the audit log's actor width (``audit_log.actor``, 32 characters).
Anything the API accepts has to be recordable as an actor, so the two are the
same size rather than merely similar.

``audit_log.actor`` keeps the server default of "system" it was created with in
revision 0005. SQLite cannot drop a column default in place, and a migration that
did it only on PostgreSQL would leave two different schemas claiming the same
revision. The default is unreachable from the application instead: the only
writer, ``AuditRepository.append``, requires an actor, and the ORM column has no
default of its own, so an entry that names nobody fails before it reaches the
database.

The default is the literal string "unattributed" rather than NULL. A row that
says "unattributed" states what the system knows; a NULL would be read as
"missing data" and invite someone to fill it in later with a guess.

Revision ID: 0008_investigation_operator
Revises: 0007_audit_guard_upgrade
"""

from __future__ import annotations

from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008_investigation_operator"
down_revision: Union[str, None] = "0007_audit_guard_upgrade"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None

UNATTRIBUTED = "unattributed"


def upgrade() -> None:
    op.add_column(
        "investigations",
        sa.Column(
            "operator",
            sa.String(length=32),
            nullable=False,
            server_default=UNATTRIBUTED,
        ),
    )
def downgrade() -> None:
    op.drop_column("investigations", "operator")
