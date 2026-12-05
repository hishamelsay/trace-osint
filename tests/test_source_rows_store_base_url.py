"""The row each registration path writes must record the platform's base URL (2026-12-05).

The registry takes the request template from the platform catalog, so a source
row's ``base_url`` is a record of the platform root rather than the URL a request
goes to. Three places write that column - the startup bootstrap, the engine's own
source registration, and ``scripts/register_platforms.py`` - and in all three the
stored value could be swapped for the API template with the whole suite still
green. That is the demo defect in the other direction: the request would be right
and the record wrong, and nothing would notice.

Each test reads the row back from the database, and each one first asserts that
the platform's two catalog values differ, so no test can pass on a platform where
the swap would be invisible.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio

from app.collectors.bootstrap import register_catalog_sources
from app.collectors.platforms import platform_by_name
from app.db.migrations import upgrade_to_head
from app.db.repositories.findings import SourceRepository
from app.db.session import Database
from app.engine.manager import InvestigationEngine
from app.engine.models import SourceSpec

ROOT = Path(__file__).resolve().parents[1]


@pytest_asyncio.fixture
async def database(settings) -> Database:  # type: ignore[no-untyped-def]
    """A migrated database with no sources in it yet."""
    await upgrade_to_head(settings.database_url)
    handle = Database(settings.database_url)
    try:
        yield handle
    finally:
        await handle.dispose()


async def stored_rows(database: Database) -> dict[str, object]:
    """Every source row, by name."""
    async with database.transaction() as session:
        return {row.name: row for row in await SourceRepository(session).list()}


async def test_bootstrap_stores_the_catalog_base_url(database: Database) -> None:
    """Startup writes the platform root, not the request template."""
    registered = await register_catalog_sources(database)

    assert registered, "the catalog registered nothing, so this test proves nothing"
    rows = await stored_rows(database)
    for name in registered:
        platform = platform_by_name(name)
        assert platform is not None
        assert platform.base_url != platform.api_template, name
        assert rows[name].base_url == platform.base_url


async def test_the_engine_stores_the_base_url_it_was_given(
    settings, database: Database
) -> None:
    """The engine's own registration keeps base_url and url_template apart."""
    platform = platform_by_name("github")
    assert platform is not None
    assert platform.base_url != platform.api_template
    spec = SourceSpec(
        name=platform.name,
        host="api.github.com",
        url_template=platform.api_template,
        category=platform.category,
        base_url=platform.base_url,
    )
    engine = InvestigationEngine(settings=settings, database=database)
    try:
        ids = await engine._ensure_sources([spec])
    finally:
        await engine.shutdown()

    row = (await stored_rows(database))["github"]
    assert ids == {"github": row.id}
    assert row.base_url == platform.base_url


async def test_the_register_script_prints_the_base_url_it_stores(
    settings, database: Database
) -> None:
    """The report and the row agree: an earlier version printed the template."""
    environment = {
        **os.environ,
        "TRACE_DATABASE_URL": settings.database_url,
        "TRACE_ENVIRONMENT": "test",
        # The script imports the application package; a subprocess started from
        # the repository root needs the root on its path.
        "PYTHONPATH": str(ROOT),
    }
    result = subprocess.run(
        [sys.executable, "-m", "scripts.register_platforms"],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stderr

    printed: dict[str, str] = {}
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0] == "create":
            printed[parts[1]] = parts[-1]
    assert printed, result.stdout

    rows = await stored_rows(database)
    for name, printed_url in printed.items():
        platform = platform_by_name(name)
        assert platform is not None
        assert platform.base_url != platform.api_template, name
        assert printed_url == platform.base_url
        assert printed_url == rows[name].base_url


async def test_a_drifted_base_url_is_reported_and_left_alone(
    database: Database, caplog
) -> None:
    """A row that differs from the catalog warns at startup and is not rewritten."""
    platform = platform_by_name("github")
    assert platform is not None
    drifted = "https://mirror.example.test"
    async with database.transaction() as session:
        await SourceRepository(session).get_or_create(
            "github", category=platform.category, base_url=drifted
        )

    with caplog.at_level("WARNING"):
        await register_catalog_sources(database)

    warnings = [
        record
        for record in caplog.records
        if getattr(record, "source", None) == "github"
        and "differs from the catalog" in record.getMessage()
    ]
    assert warnings, [record.getMessage() for record in caplog.records]
    assert getattr(warnings[0], "stored_base_url", None) == drifted
    assert getattr(warnings[0], "catalog_base_url", None) == platform.base_url
    assert (await stored_rows(database))["github"].base_url == drifted


def test_the_warning_does_not_change_what_is_requested() -> None:
    """The row is a record: a drifted base URL leaves the template in place."""
    platform = platform_by_name("github")
    assert platform is not None
    spec = SourceSpec(
        name=platform.name,
        host="api.github.com",
        url_template=platform.api_template,
        category=platform.category,
        base_url="https://mirror.example.test",
    )
    assert spec.url_for("octocat") == "https://api.github.com/users/octocat"
