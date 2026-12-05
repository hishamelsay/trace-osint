"""Alembic migrations.

What is proved here, on temporary databases only:

* ``upgrade head`` produces the same schema the ORM models declare - columns,
  indexes, unique constraints, foreign keys and check constraints - so the
  migration chain and ``Base.metadata.create_all`` cannot drift apart;
* ``downgrade base`` removes exactly what the migrations created and leaves the
  database file itself in place;
* a database written before Alembic existed is adopted with ``stamp`` and keeps
  every row;
* the confidence constraint added by the second migration really rejects a score
  outside 0..1.

Alembic's environment runs an async engine, so each command is executed in a
worker thread: the thread gets its own event loop and the test loop keeps
running.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.db import schema_head
from app.db.base import Base
from app.db.models import Investigation  # noqa: F401  (registers the tables)
from app.db.session import Database

PROJECT_ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.integration


def alembic_config(database_path: Path) -> Config:
    """Alembic configuration aimed at one temporary database file."""
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{database_path}")
    return config


def head_revision(database_path: Path) -> str:
    """The newest revision in the migration chain."""
    return ScriptDirectory.from_config(alembic_config(database_path)).get_current_head()


def table_names(database_path: Path) -> set[str]:
    """Tables present in the file, ignoring Alembic's own bookkeeping table."""
    engine = create_engine(f"sqlite:///{database_path}")
    try:
        return set(inspect(engine).get_table_names()) - {"alembic_version"}
    finally:
        engine.dispose()


def test_generated_schema_head_matches_the_chain(tmp_path: Path) -> None:
    """``app/db/schema_head.py`` is generated; it must still match ``migrations/``.

    The application compares the database revision against that generated
    constant, so a forgotten ``scripts/write_schema_head.py`` run would make a
    correctly migrated database look outdated. This test fails first.
    """
    script = ScriptDirectory.from_config(alembic_config(tmp_path / "unused.db"))
    assert schema_head.SCHEMA_HEAD == script.get_current_head()
    assert set(schema_head.KNOWN_REVISIONS) == {
        revision.revision for revision in script.walk_revisions()
    }


async def test_upgrade_creates_the_schema_the_models_declare(tmp_path: Path) -> None:
    database_path = tmp_path / "migrated.db"
    await asyncio.to_thread(command.upgrade, alembic_config(database_path), "head")

    engine = create_engine(f"sqlite:///{database_path}")
    try:
        inspector = inspect(engine)
        assert set(inspector.get_table_names()) - {"alembic_version"} == set(Base.metadata.tables)

        for name, table in Base.metadata.tables.items():
            migrated_columns = {column["name"] for column in inspector.get_columns(name)}
            assert migrated_columns == {column.name for column in table.columns}, name

            migrated_indexes = {index["name"] for index in inspector.get_indexes(name)}
            expected_indexes = {index.name for index in table.indexes}
            assert migrated_indexes == expected_indexes, name

            migrated_unique = {
                constraint["name"] for constraint in inspector.get_unique_constraints(name)
            }
            expected_unique = {
                constraint.name
                for constraint in table.constraints
                if constraint.__class__.__name__ == "UniqueConstraint"
            }
            assert migrated_unique == expected_unique, name

            migrated_checks = {
                constraint["name"] for constraint in inspector.get_check_constraints(name)
            }
            expected_checks = {
                constraint.name
                for constraint in table.constraints
                if constraint.__class__.__name__ == "CheckConstraint"
            }
            assert migrated_checks == expected_checks, name

            migrated_fks = {
                (
                    tuple(fk["constrained_columns"]),
                    fk["referred_table"],
                    (fk.get("options") or {}).get("ondelete"),
                )
                for fk in inspector.get_foreign_keys(name)
            }
            expected_fks = {
                ((fk.parent.name,), fk.column.table.name, fk.ondelete)
                for fk in table.foreign_keys
            }
            assert migrated_fks == expected_fks, name
    finally:
        engine.dispose()

    # Running the same upgrade again is a no-op, not an error.
    await asyncio.to_thread(command.upgrade, alembic_config(database_path), "head")
    assert table_names(database_path) == set(Base.metadata.tables)


async def test_downgrade_removes_every_table_it_created(tmp_path: Path) -> None:
    database_path = tmp_path / "downgraded.db"

    await asyncio.to_thread(command.upgrade, alembic_config(database_path), "head")
    assert table_names(database_path) == set(Base.metadata.tables)

    await asyncio.to_thread(command.downgrade, alembic_config(database_path), "base")
    assert table_names(database_path) == set()

    # The file itself is untouched; only the schema objects are gone.
    assert database_path.exists()


async def test_existing_database_is_adopted_with_stamp_and_keeps_its_rows(tmp_path: Path) -> None:
    """A pre-Alembic database keeps its data when it joins the migration chain."""
    database_path = tmp_path / "legacy.db"

    database = Database(f"sqlite+aiosqlite:///{database_path}")
    try:
        await database.create_schema()
        async with database.transaction() as session:
            session.add(Investigation(label="written before alembic"))
            await session.flush()
    finally:
        await database.dispose()

    config = alembic_config(database_path)
    await asyncio.to_thread(command.stamp, config, "head")
    await asyncio.to_thread(command.upgrade, alembic_config(database_path), "head")

    engine = create_engine(f"sqlite:///{database_path}")
    try:
        with engine.connect() as connection:
            labels = [row[0] for row in connection.execute(text("SELECT label FROM investigations"))]
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    finally:
        engine.dispose()

    assert labels == ["written before alembic"]
    assert revision == head_revision(database_path)


async def test_confidence_constraint_rejects_a_score_outside_the_range(tmp_path: Path) -> None:
    """The rule the repository enforces also holds at the storage layer."""
    database_path = tmp_path / "constrained.db"
    await asyncio.to_thread(command.upgrade, alembic_config(database_path), "head")

    engine = create_engine(f"sqlite:///{database_path}")
    stamp = "2026-12-05 00:00:00"
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO investigations (id, status, created_at, updated_at) "
                    "VALUES ('abc', 'pending', :stamp, :stamp)"
                ),
                {"stamp": stamp},
            )
            connection.execute(
                text(
                    "INSERT INTO sources (id, name, category, enabled, created_at, updated_at) "
                    "VALUES (1, 'one', 'other', 1, :stamp, :stamp), (2, 'two', 'other', 1, :stamp, :stamp)"
                ),
                {"stamp": stamp},
            )
            connection.execute(
                text(
                    "INSERT INTO targets (id, investigation_id, kind, value, created_at, updated_at) "
                    "VALUES (1, 'abc', 'username', 'someone', :stamp, :stamp)"
                ),
                {"stamp": stamp},
            )
            # 0.5 is inside the range and is accepted.
            connection.execute(
                text(
                    "INSERT INTO findings (investigation_id, target_id, source_id, state, "
                    "verification_status, confidence, collected_at, created_at, updated_at) "
                    "VALUES ('abc', 1, 1, 'UNKNOWN', 'INCONCLUSIVE', 0.5, :stamp, :stamp, :stamp)"
                ),
                {"stamp": stamp},
            )

        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO findings (investigation_id, target_id, source_id, state, "
                        "verification_status, confidence, collected_at, created_at, updated_at) "
                        "VALUES ('abc', 1, 2, 'UNKNOWN', 'INCONCLUSIVE', 1.4, :stamp, :stamp, :stamp)"
                    ),
                    {"stamp": stamp},
                )
    finally:
        engine.dispose()


async def test_the_downgrade_refuses_while_the_audit_log_has_rows(tmp_path: Path) -> None:
    """A rollback must not quietly destroy the record of what the system did.

    Phase 3.4: the downgrade that drops ``audit_log`` stops and says why while the
    log holds rows, because the tombstones in it are the only evidence that a
    deleted investigation was ever investigated.
    """
    database_path = tmp_path / "audit_guard.db"
    await asyncio.to_thread(command.upgrade, alembic_config(database_path), "head")

    engine = create_engine(f"sqlite:///{database_path}")
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO audit_log (action, actor, summary, created_at, updated_at) "
                    "VALUES ('investigation.created', 'system', 'Created an investigation.', "
                    "'2026-12-05 10:00:00', '2026-12-05 10:00:00')"
                )
            )

        with pytest.raises(RuntimeError, match="audit_log holds 1 row"):
            await asyncio.to_thread(
                command.downgrade,
                alembic_config(database_path),
                "0004_investigation_selected_sources",
            )

        # With the log emptied deliberately, the same downgrade runs.
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM audit_log"))
        await asyncio.to_thread(
            command.downgrade, alembic_config(database_path), "0004_investigation_selected_sources"
        )
        assert "audit_log" not in table_names(database_path)
    finally:
        engine.dispose()


def test_the_migration_tombstone_matches_the_model() -> None:
    """The frozen sentence in the migration and the one the code writes are equal.

    A migration is a frozen record, so it carries its own copy; this fails the
    moment the two drift, which would make every redaction violate the trigger.
    """
    import importlib.util

    from app.db.models import AUDIT_TOMBSTONE_SUMMARY

    path = PROJECT_ROOT / "migrations" / "versions" / "0006_audit_guard_and_change_provenance.py"
    spec = importlib.util.spec_from_file_location("migration_0006", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.TOMBSTONE_SUMMARY == AUDIT_TOMBSTONE_SUMMARY


async def test_the_audit_guard_reaches_a_database_already_at_0006(tmp_path: Path) -> None:
    """0006 was edited in place, so a database that ran the earlier version kept the hole.

    0007 is the revision that reaches it. This builds a database at 0006, strips the
    objects 0007 adds (which is what the earlier build of 0006 produced), upgrades to
    head, and proves the guard is there afterwards.
    """
    database_path = tmp_path / "at-0006.db"
    config = alembic_config(database_path)
    await asyncio.to_thread(command.upgrade, config, "0006_audit_guard_and_change_provenance")

    engine = create_engine(f"sqlite:///{database_path}")
    try:
        with engine.begin() as connection:
            connection.execute(text("DROP TRIGGER IF EXISTS audit_log_no_replace"))
            connection.execute(text("DROP TRIGGER IF EXISTS audit_log_deletion_requires_record"))
            connection.execute(text("DROP TABLE IF EXISTS investigation_deletions"))
        with engine.connect() as connection:
            triggers = {
                row[0]
                for row in connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type='trigger'")
                )
            }
        assert "audit_log_no_replace" not in triggers
    finally:
        engine.dispose()

    await asyncio.to_thread(command.upgrade, config, "head")

    engine = create_engine(f"sqlite:///{database_path}")
    try:
        with engine.connect() as connection:
            triggers = {
                row[0]
                for row in connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type='trigger'")
                )
            }
        assert {
            "audit_log_no_update",
            "audit_log_no_delete",
            "audit_log_no_replace",
            "audit_log_deletion_requires_record",
            "investigations_record_deletion",
            "investigation_deletions_no_live_row",
        } <= triggers
        with engine.connect() as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type='table'")
                )
            }
        assert "investigation_deletions" in tables

        # The guard the earlier 0006 lacked now refuses the statement it used to allow.
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO audit_log (id, action, actor, summary, investigation_id, "
                    "created_at, updated_at) VALUES (1, 'probe.recorded', 'system', 'One entry.', "
                    "NULL, '2026-12-05 10:00:00', '2026-12-05 10:00:00')"
                )
            )
        with pytest.raises(IntegrityError, match="cannot be replaced"):
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO audit_log (id, action, actor, summary, investigation_id, "
                        "created_at, updated_at) VALUES (1, 'probe.recorded', 'system', "
                        "'Rewritten.', NULL, '2026-12-05 10:00:00', '2026-12-05 10:00:00')"
                    )
                )
    finally:
        engine.dispose()
