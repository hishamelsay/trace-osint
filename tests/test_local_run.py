"""The one-command local run: SQLite by default, the same code paths as deployment."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_local  # noqa: E402

from app.collectors.registry import CollectorRegistry  # noqa: E402
from app.db.migrations import upgrade_to_head  # noqa: E402


def test_the_default_is_a_sqlite_file_and_nothing_else() -> None:
    """No database server, no environment variable, no key."""
    assert run_local.resolve_database_url(None, {}) == run_local.DEFAULT_DATABASE_URL
    assert run_local.DEFAULT_DATABASE_URL.startswith("sqlite+aiosqlite:///")


def test_the_environment_points_it_at_postgres_without_other_changes() -> None:
    url = "postgresql+asyncpg://user:pass@db.example/trace"
    assert run_local.resolve_database_url(None, {"TRACE_DATABASE_URL": url}) == url


def test_the_flag_wins_over_the_environment() -> None:
    assert (
        run_local.resolve_database_url(
            "sqlite+aiosqlite:////tmp/x.db", {"TRACE_DATABASE_URL": "postgresql+asyncpg://a/b"}
        )
        == "sqlite+aiosqlite:////tmp/x.db"
    )


async def test_the_local_run_applies_the_same_migration_chain(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """The chain, not a create_all: the local file ends at the shipped head."""
    from app.db.schema_guard import inspect_schema
    from app.db.schema_head import SCHEMA_HEAD
    from app.db.session import Database

    url = f"sqlite+aiosqlite:///{tmp_path / 'local.db'}"
    await upgrade_to_head(url)
    database = Database(url)
    try:
        report = await inspect_schema(database)
        assert report.ok
        assert report.current == SCHEMA_HEAD
    finally:
        await database.dispose()


def test_gravatar_is_the_one_identifier_source_the_engine_will_ask() -> None:
    """Enabled and reachable for an email; no username platform is handed one."""
    registry = CollectorRegistry.with_identifiers()
    assert registry.supports_kind("gravatar", "email")
    assert not registry.supports_kind("github", "email")
    assert not registry.supports_kind("github", "phone")
    statuses = {row["name"]: row["status"] for row in registry.catalog_status()}
    assert statuses["gravatar"] == "enabled"
    assert statuses["haveibeenpwned"] == "disabled"
    assert statuses["twilio_lookup"] == "disabled"
