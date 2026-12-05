"""Compare the audit entry's detail as the type the column actually has.

0006 and 0007 define the PostgreSQL half of the append-only guard with

    AND (NEW.detail IS NULL OR NEW.detail = 'null'::jsonb)

``AuditEntry.detail`` is declared ``sa.JSON``, which PostgreSQL creates as
``json``, not ``jsonb``. There is no ``json = jsonb`` operator, so the condition
raises ``operator does not exist: json = jsonb`` the moment the trigger runs,
whatever the row holds. That made every redaction - and therefore every deletion
of an investigation - a 500 on PostgreSQL, while SQLite, which has no json type
and compares text, was happy. The class of defect is a comparison between a json
column and a jsonb literal; this revision is the only place in the guard where
that happens, so the fix is to cast the column, not to change the column type:
the column is read back by the application as a dict and nothing in the product
needs jsonb's indexing or normalisation.

SQLite needs no change: its guard compares the stored text to ``'null'``, which
is the same value its JSON column holds.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010_audit_guard_jsonb"
down_revision = "0009_investigation_consent"
branch_labels = None
depends_on = None

#: Frozen copy of the tombstone sentence, as 0006 and 0007 carry it.
TOMBSTONE_SUMMARY = (
    "This entry described an investigation that has since been deleted. Its content was "
    "removed with that investigation; what remains is the record that this action took place."
)

_APPEND_ONLY = (
    "audit entries are append-only: the only permitted update is the redaction performed "
    "when an investigation is deleted"
)
_NO_DELETE = "audit entries cannot be deleted; a deleted investigation leaves a tombstone"


def _postgres_guard(detail_test: str) -> str:
    tombstone = TOMBSTONE_SUMMARY.replace("'", "''")
    return f"""
        CREATE OR REPLACE FUNCTION audit_log_guard() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION '{_NO_DELETE}';
            END IF;
            IF OLD.redacted_at IS NULL
               AND NEW.redacted_at IS NOT NULL
               AND NEW.summary = '{tombstone}'
               AND NEW.subject IS NULL
               AND ({detail_test})
               AND NEW.redacted_reason = 'investigation_deleted'
               AND NEW.action = OLD.action
               AND NEW.actor = OLD.actor
               AND NEW.id = OLD.id
               AND NEW.investigation_id IS NOT DISTINCT FROM OLD.investigation_id
               AND NEW.created_at = OLD.created_at
               AND NEW.investigation_id IS NOT NULL
               AND NOT EXISTS (
                   SELECT 1 FROM investigations WHERE id = NEW.investigation_id
               )
               AND EXISTS (
                   SELECT 1 FROM investigation_deletions WHERE id = NEW.investigation_id
               ) THEN
                NEW.redacted_at := now();
                NEW.updated_at := now();
                RETURN NEW;
            END IF;
            RAISE EXCEPTION '{_APPEND_ONLY}';
        END;
        $$ LANGUAGE plpgsql
    """


#: The condition this revision installs: the column cast to the literal's type.
_FIXED_DETAIL_TEST = "NEW.detail IS NULL OR NEW.detail::jsonb = 'null'::jsonb"
#: What 0006 and 0007 install, restored on downgrade.
_ORIGINAL_DETAIL_TEST = "NEW.detail IS NULL OR NEW.detail = 'null'::jsonb"


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(sa.text(_postgres_guard(_FIXED_DETAIL_TEST)))


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(sa.text(_postgres_guard(_ORIGINAL_DETAIL_TEST)))
