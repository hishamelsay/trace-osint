"""Install the corrected audit guard on a database that is already at 0006.

0006 was edited in place after it had been committed, which fixes a fresh database
and does nothing for one that already ran the earlier version: Alembic records only
the revision name, so that database sits at 0006 and keeps the old guard. This
revision is the one that reaches it.

What it adds on top of 0006:

* ``investigation_deletions`` - a row per investigation the database itself saw
  deleted, written by an ``AFTER DELETE`` trigger on ``investigations``. A tombstone
  and a deletion entry both require one, so the row has to have existed and been
  deleted through the table, not merely been named in an insert;
* ``audit_log_no_replace`` - an insert that reuses an entry id is refused, which
  closes ``REPLACE INTO`` on a connection that leaves ``recursive_triggers`` off;
* ``audit_log_deletion_requires_record`` - an ``investigation.deleted`` entry is
  refused unless the deletion registry already holds that investigation;
* the tombstone condition now wraps its test in ``COALESCE(..., 1)``, so a condition
  that evaluates to NULL (``redacted_reason = NULL``, say) refuses the update instead
  of passing it, and it requires the registry row rather than an audit entry that a
  plain insert could fabricate.

**The limit, stated plainly.** A connection that can write to the file can insert a
row into ``investigation_deletions`` itself, and then the rest follows. No trigger can
tell an append it did not make from one it did: what this guard guarantees is that the
*application* cannot tombstone a row for an investigation that was not deleted, and
that the reviewer's two-statement path is no longer open. It does not defend the file
from someone who can write to it directly.

**Only SQLite has been exercised.** The PostgreSQL branch is written to the same rules
and has never been run against a server, exactly as 0006 says of itself.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007_audit_guard_upgrade"
down_revision = "0006_audit_guard_and_change_provenance"
branch_labels = None
depends_on = None

#: Frozen copy of the tombstone sentence, as 0006 carries it.
TOMBSTONE_SUMMARY = (
    "This entry described an investigation that has since been deleted. Its content was "
    "removed with that investigation; what remains is the record that this action took place."
)

_APPEND_ONLY = (
    "audit entries are append-only: the only permitted update is the redaction performed "
    "when an investigation is deleted"
)
_NO_DELETE = "audit entries cannot be deleted; a deleted investigation leaves a tombstone"
_NO_REPLACE = "audit entries are append-only: an existing entry cannot be replaced"
_DELETION_NEEDS_RECORD = (
    "a deletion cannot be recorded for an investigation the database never saw deleted"
)
_REGISTRY_LIVE = "a deletion can only be recorded for an investigation that is gone"


def _create_sqlite_guard() -> None:
    tombstone = TOMBSTONE_SUMMARY.replace("'", "''")
    statements = (
        """
        CREATE TABLE IF NOT EXISTS investigation_deletions (
            id VARCHAR(32) NOT NULL PRIMARY KEY,
            deleted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        f"""
        CREATE TRIGGER IF NOT EXISTS investigations_record_deletion
        AFTER DELETE ON investigations
        FOR EACH ROW
        BEGIN
            INSERT OR IGNORE INTO investigation_deletions (id) VALUES (OLD.id);
        END
        """,
        f"""
        CREATE TRIGGER IF NOT EXISTS investigation_deletions_no_live_row
        BEFORE INSERT ON investigation_deletions
        FOR EACH ROW
        WHEN EXISTS (SELECT 1 FROM investigations WHERE id = NEW.id)
        BEGIN
            SELECT RAISE(ABORT, '{_REGISTRY_LIVE}');
        END
        """,
        "DROP TRIGGER IF EXISTS audit_log_no_replace",
        f"""
        CREATE TRIGGER audit_log_no_replace
        BEFORE INSERT ON audit_log
        FOR EACH ROW
        WHEN EXISTS (SELECT 1 FROM audit_log WHERE id = NEW.id)
        BEGIN
            SELECT RAISE(ABORT, '{_NO_REPLACE}');
        END
        """,
        "DROP TRIGGER IF EXISTS audit_log_deletion_requires_record",
        f"""
        CREATE TRIGGER audit_log_deletion_requires_record
        BEFORE INSERT ON audit_log
        FOR EACH ROW
        WHEN NEW.action = 'investigation.deleted'
         AND NOT EXISTS (
             SELECT 1 FROM investigation_deletions WHERE id = NEW.investigation_id
         )
        BEGIN
            SELECT RAISE(ABORT, '{_DELETION_NEEDS_RECORD}');
        END
        """,
        "DROP TRIGGER IF EXISTS audit_log_no_update",
        f"""
        CREATE TRIGGER audit_log_no_update
        BEFORE UPDATE ON audit_log
        FOR EACH ROW
        WHEN COALESCE(NOT (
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
            AND NEW.redacted_at >= OLD.updated_at
            AND NEW.redacted_at <= datetime('now', '+1 second')
            AND NEW.updated_at >= OLD.updated_at
            AND NEW.updated_at <= datetime('now', '+1 second')
            AND NEW.investigation_id IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM investigations WHERE id = NEW.investigation_id
            )
            AND EXISTS (
                SELECT 1 FROM investigation_deletions WHERE id = NEW.investigation_id
            )
        ), 1)
        BEGIN
            SELECT RAISE(ABORT, '{_APPEND_ONLY}');
        END
        """,
        "DROP TRIGGER IF EXISTS audit_log_no_delete",
        f"""
        CREATE TRIGGER audit_log_no_delete
        BEFORE DELETE ON audit_log
        FOR EACH ROW
        BEGIN
            SELECT RAISE(ABORT, '{_NO_DELETE}');
        END
        """,
    )
    for statement in statements:
        op.execute(sa.text(statement))


def _create_postgres_guard() -> None:
    tombstone = TOMBSTONE_SUMMARY.replace("'", "''")
    op.execute(
        sa.text(
            """
            CREATE TABLE IF NOT EXISTS investigation_deletions (
                id VARCHAR(32) PRIMARY KEY,
                deleted_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
    )
    op.execute(
        sa.text(
            f"""
            CREATE OR REPLACE FUNCTION investigations_record_deletion() RETURNS trigger AS $$
            BEGIN
                INSERT INTO investigation_deletions (id) VALUES (OLD.id)
                ON CONFLICT (id) DO NOTHING;
                RETURN OLD;
            END;
            $$ LANGUAGE plpgsql
            """
        )
    )
    op.execute(sa.text("DROP TRIGGER IF EXISTS investigations_record_deletion ON investigations"))
    op.execute(
        sa.text(
            "CREATE TRIGGER investigations_record_deletion AFTER DELETE ON investigations "
            "FOR EACH ROW EXECUTE FUNCTION investigations_record_deletion()"
        )
    )
    op.execute(
        sa.text(
            f"""
            CREATE OR REPLACE FUNCTION audit_log_insert_guard() RETURNS trigger AS $$
            BEGIN
                IF EXISTS (SELECT 1 FROM audit_log WHERE id = NEW.id) THEN
                    RAISE EXCEPTION '{_NO_REPLACE}';
                END IF;
                IF NEW.action = 'investigation.deleted'
                   AND NOT EXISTS (
                       SELECT 1 FROM investigation_deletions WHERE id = NEW.investigation_id
                   ) THEN
                    RAISE EXCEPTION '{_DELETION_NEEDS_RECORD}';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql
            """
        )
    )
    op.execute(sa.text("DROP TRIGGER IF EXISTS audit_log_insert_guard ON audit_log"))
    op.execute(
        sa.text(
            "CREATE TRIGGER audit_log_insert_guard BEFORE INSERT ON audit_log "
            "FOR EACH ROW EXECUTE FUNCTION audit_log_insert_guard()"
        )
    )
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
                   AND NEW.summary = '{tombstone}'
                   AND NEW.subject IS NULL
                   AND (NEW.detail IS NULL OR NEW.detail = 'null'::jsonb)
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
        )
    )
    op.execute(sa.text("DROP TRIGGER IF EXISTS audit_log_no_update_delete ON audit_log"))
    op.execute(
        sa.text(
            "CREATE TRIGGER audit_log_no_update_delete BEFORE UPDATE OR DELETE ON audit_log "
            "FOR EACH ROW EXECUTE FUNCTION audit_log_guard()"
        )
    )


def upgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        _create_sqlite_guard()
    elif dialect == "postgresql":
        _create_postgres_guard()
    else:  # pragma: no cover - no other database is supported
        raise RuntimeError(f"the audit guard has no definition for dialect {dialect!r}")


def _restore_0006_sqlite() -> None:
    """Put back the guard 0006 defines, so a downgrade lands where 0006 left off."""
    tombstone = TOMBSTONE_SUMMARY.replace("'", "''")
    statements = (
        "DROP TRIGGER IF EXISTS audit_log_no_update",
        "DROP TRIGGER IF EXISTS audit_log_no_delete",
        "DROP TRIGGER IF EXISTS audit_log_no_replace",
        "DROP TRIGGER IF EXISTS audit_log_deletion_requires_record",
        "DROP TRIGGER IF EXISTS investigations_record_deletion",
        "DROP TRIGGER IF EXISTS investigation_deletions_no_live_row",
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
            AND NEW.redacted_at >= OLD.updated_at
            AND NEW.redacted_at <= datetime('now', '+1 second')
            AND NEW.updated_at >= OLD.updated_at
            AND NEW.updated_at <= datetime('now', '+1 second')
            AND NEW.investigation_id IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM investigations WHERE id = NEW.investigation_id
            )
            AND EXISTS (
                SELECT 1 FROM audit_log d
                WHERE d.investigation_id = NEW.investigation_id
                  AND d.action = 'investigation.deleted'
            )
        )
        BEGIN
            SELECT RAISE(ABORT, '{_APPEND_ONLY}');
        END
        """,
        f"""
        CREATE TRIGGER audit_log_no_replace
        BEFORE INSERT ON audit_log
        FOR EACH ROW
        WHEN EXISTS (SELECT 1 FROM audit_log WHERE id = NEW.id)
        BEGIN
            SELECT RAISE(ABORT, '{_NO_REPLACE}');
        END
        """,
        f"""
        CREATE TRIGGER audit_log_no_delete
        BEFORE DELETE ON audit_log
        FOR EACH ROW
        BEGIN
            SELECT RAISE(ABORT, '{_NO_DELETE}');
        END
        """,
        "DROP TABLE IF EXISTS investigation_deletions",
    )
    for statement in statements:
        op.execute(sa.text(statement))


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        _restore_0006_sqlite()
        return
    if dialect == "postgresql":  # pragma: no cover - never run against a server
        for statement in (
            "DROP TRIGGER IF EXISTS audit_log_insert_guard ON audit_log",
            "DROP FUNCTION IF EXISTS audit_log_insert_guard()",
            "DROP TRIGGER IF EXISTS investigations_record_deletion ON investigations",
            "DROP FUNCTION IF EXISTS investigations_record_deletion()",
            "DROP TABLE IF EXISTS investigation_deletions",
        ):
            op.execute(sa.text(statement))
        return
    raise RuntimeError(f"the audit guard has no downgrade for dialect {dialect!r}")
