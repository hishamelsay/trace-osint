"""Guard the audit log in the database, and record which run wrote each answer.

Phase 3.4. Three gaps this revision closes:

* the append-only promise held only for updates that went through the ORM, so a
  bulk ``UPDATE`` could rewrite a summary. The triggers created here refuse any
  update except the one redaction that turns a row into a tombstone, and refuse
  every delete, whoever issues it;
* a change row carried the earlier answer of a deleted investigation in its
  ``previous_*`` columns, because nothing recorded which run had written it.
  ``previous_investigation_id`` and ``last_investigation_id`` record that, so a
  deletion can find those values instead of guessing;
* ``previous_observed_at`` becomes nullable, so a deletion can remove the
  timestamp of an answer it is deleting.

The tombstone sentence is written out here as a literal because a migration is a
frozen record: ``tests/test_audit_log.py`` fails if it drifts from
``app.db.models.AUDIT_TOMBSTONE_SUMMARY``.

**Only SQLite has been exercised.** The trigger bodies are written per dialect and the
PostgreSQL branch is reviewed, but no PostgreSQL server has been run against it: the
tests and every deployment so far are SQLite. Before this migration is used on
PostgreSQL, run it there and prove three things on a real database - the tombstone
transition succeeds, an ordinary ``UPDATE`` is refused, and a ``DELETE`` is refused.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_audit_guard_and_change_provenance"
down_revision = "0005_audit_and_observations"
branch_labels = None
depends_on = None

#: Frozen copy of the tombstone sentence. A redaction may write this and nothing else.
TOMBSTONE_SUMMARY = (
    "This entry described an investigation that has since been deleted. Its content was "
    "removed with that investigation; what remains is the record that this action took place."
)

_APPEND_ONLY = (
    "audit entries are append-only: the only permitted update is the redaction performed "
    "when an investigation is deleted"
)
_NO_DELETE = "audit entries cannot be deleted; a deleted investigation leaves a tombstone"


def _create_triggers() -> None:
    """Create the update and delete guards for the database in use."""
    bind = op.get_bind()
    dialect = bind.dialect.name
    if dialect == "sqlite":
        tombstone = TOMBSTONE_SUMMARY.replace("'", "''")
        op.execute(
            sa.text(
                f"""
                CREATE TRIGGER audit_log_no_update
                BEFORE UPDATE ON audit_log
                FOR EACH ROW
                WHEN NOT (
                    OLD.redacted_at IS NULL
                    AND NEW.redacted_at IS NOT NULL
                    AND NEW.summary = '{tombstone}'
                    AND NEW.subject IS NULL
                    AND (NEW.detail IS NULL OR NEW.detail = 'null')
                    AND NEW.redacted_reason = 'investigation_deleted'
                    AND NEW.action = OLD.action
                    AND NEW.actor = OLD.actor
                    AND NEW.id = OLD.id
                    AND NEW.investigation_id IS OLD.investigation_id
                    AND NEW.created_at = OLD.created_at
                    AND NEW.updated_at IS NOT NULL
                    AND (
                        NEW.investigation_id IS NULL
                        OR NOT EXISTS (
                            SELECT 1 FROM investigations WHERE id = NEW.investigation_id
                        )
                    )
                )
                BEGIN
                    SELECT RAISE(ABORT, '{_APPEND_ONLY}');
                END
                """
            )
        )
        op.execute(
            sa.text(
                f"""
                CREATE TRIGGER audit_log_no_delete
                BEFORE DELETE ON audit_log
                FOR EACH ROW
                BEGIN
                    SELECT RAISE(ABORT, '{_NO_DELETE}');
                END
                """
            )
        )
    elif dialect == "postgresql":
        op.execute(
            sa.text(
                f"""
                CREATE OR REPLACE FUNCTION audit_log_guard() RETURNS trigger AS $$
                BEGIN
                    IF TG_OP = 'DELETE' THEN
                        RAISE EXCEPTION '{_NO_DELETE}';
                    END IF;
                    IF OLD.redacted_at IS NULL
                       AND NEW.redacted_at IS NOT NULL
                       AND NEW.summary = {sa.text(repr(TOMBSTONE_SUMMARY))}
                       AND NEW.subject IS NULL
                       AND (NEW.detail IS NULL OR NEW.detail = 'null'::jsonb)
                       AND NEW.redacted_reason = 'investigation_deleted'
                       AND NEW.action = OLD.action
                       AND NEW.actor = OLD.actor
                       AND NEW.id = OLD.id
                       AND NEW.investigation_id IS NOT DISTINCT FROM OLD.investigation_id
                       AND NEW.created_at = OLD.created_at
                       AND NEW.updated_at IS NOT NULL
                       AND (
                           NEW.investigation_id IS NULL
                           OR NOT EXISTS (
                               SELECT 1 FROM investigations WHERE id = NEW.investigation_id
                           )
                       ) THEN
                        RETURN NEW;
                    END IF;
                    RAISE EXCEPTION '{_APPEND_ONLY}';
                END;
                $$ LANGUAGE plpgsql
                """
            )
        )
        op.execute(
            sa.text(
                "CREATE TRIGGER audit_log_no_update_delete BEFORE UPDATE OR DELETE ON audit_log "
                "FOR EACH ROW EXECUTE FUNCTION audit_log_guard()"
            )
        )
    else:  # pragma: no cover - no other database is supported
        raise RuntimeError(f"the audit guard has no definition for dialect {dialect!r}")


def _drop_triggers() -> None:
    """Remove the guards this revision created."""
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute(sa.text("DROP TRIGGER IF EXISTS audit_log_no_update"))
        op.execute(sa.text("DROP TRIGGER IF EXISTS audit_log_no_delete"))
    elif dialect == "postgresql":
        op.execute(sa.text("DROP TRIGGER IF EXISTS audit_log_no_update_delete ON audit_log"))
        op.execute(sa.text("DROP FUNCTION IF EXISTS audit_log_guard()"))


def upgrade() -> None:
    """Add the provenance columns, relax one timestamp, and guard the log."""
    op.add_column(
        "finding_observations",
        sa.Column("last_investigation_id", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "finding_changes",
        sa.Column("previous_investigation_id", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "finding_changes",
        sa.Column("previous_redacted_at", sa.DateTime(timezone=True), nullable=True),
    )
    with op.batch_alter_table("finding_changes") as batch:
        batch.alter_column(
            "previous_observed_at",
            existing_type=sa.DateTime(timezone=True),
            nullable=True,
        )
    _create_triggers()


def downgrade() -> None:
    """Remove the guards and the provenance columns."""
    _drop_triggers()
    # A scrubbed row has no earlier timestamp. Restoring NOT NULL needs a value,
    # and the only honest one is the moment the change was detected, which is
    # when the earlier answer was last known to be absent.
    op.execute(
        sa.text(
            "UPDATE finding_changes SET previous_observed_at = detected_at "
            "WHERE previous_observed_at IS NULL"
        )
    )
    with op.batch_alter_table("finding_changes") as batch:
        batch.alter_column(
            "previous_observed_at",
            existing_type=sa.DateTime(timezone=True),
            nullable=False,
        )
    with op.batch_alter_table("finding_changes") as batch:
        batch.drop_column("previous_redacted_at")
        batch.drop_column("previous_investigation_id")
    with op.batch_alter_table("finding_observations") as batch:
        batch.drop_column("last_investigation_id")
