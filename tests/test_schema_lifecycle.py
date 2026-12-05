"""Startup schema lifecycle.

Alembic owns the schema; the application only verifies it. These tests are the
reviewer's list in the reviewer's order, each on a temporary database:

A  a fresh database becomes usable after ``alembic upgrade head``;
B  starting against an unmigrated database fails safely, creating no tables;
C  starting against an outdated revision produces a clear error;
D  starting at the current head succeeds;
E  an existing database is adopted with ``alembic stamp head`` and keeps its rows;
F  the application never silently creates or changes the schema;
G  a revision this code does not know is refused too (the code was written by a
   newer checkout).

Every application here starts through its real ASGI lifespan, so the check the
reviewer asked for is the check under test, not a stand-in for it.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import AsyncIterator

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, inspect

from app.core.config import Settings
from app.db.models import Investigation
from app.db.schema_guard import SchemaNotMigrated, SchemaState, expected_head
from app.db.schema_head import KNOWN_REVISIONS
from app.db.session import Database
from app.main import create_app

PROJECT_ROOT = Path(__file__).resolve().parents[1]
APP_DIR = PROJECT_ROOT / "app"

pytestmark = pytest.mark.integration


def make_settings(database_path: Path, name: str = "lifecycle") -> Settings:
    """Settings for one application pointed at one temporary database file."""
    return Settings(
        _env_file=None,
        environment="test",
        database_url=f"sqlite+aiosqlite:///{database_path}",
        log_level="CRITICAL",
        log_format="text",
    )


def alembic_config(database_url: str) -> Config:
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


async def upgrade(database_url: str) -> None:
    await asyncio.to_thread(command.upgrade, alembic_config(database_url), "head")


async def downgrade_one(database_url: str) -> None:
    await asyncio.to_thread(command.downgrade, alembic_config(database_url), "-1")


async def stamp_head(database_url: str) -> None:
    await asyncio.to_thread(command.stamp, alembic_config(database_url), "head")


def table_names(database_path: Path) -> set[str]:
    """Tables in the file, including Alembic's bookkeeping table."""
    engine = create_engine(f"sqlite:///{database_path}")
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


async def make_legacy_database(database_path: Path, label: str) -> None:
    """A database the pre-Alembic application would have written."""
    database = Database(f"sqlite+aiosqlite:///{database_path}")
    try:
        await database.create_schema()
        async with database.transaction() as session:
            session.add(Investigation(label=label))
            await session.flush()
    finally:
        await database.dispose()


async def test_a_a_fresh_database_is_usable_after_upgrade_head(tmp_path: Path) -> None:
    database_path = tmp_path / "fresh.db"
    settings = make_settings(database_path)

    # Before the migration there is no schema at all, so the application refuses.
    application = create_app(settings)
    with pytest.raises(SchemaNotMigrated):
        async with application.router.lifespan_context(application):
            pass

    await upgrade(settings.database_url)

    application = create_app(settings)
    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://trace.test") as client:
            health = await client.get("/api/health")
            created = await client.post(
                "/api/investigations",
                json={"targets": [{"kind": "username", "value": "torvalds"}]},
            )
            listed = await client.get("/api/investigations")

    assert health.status_code == 200
    assert health.json()["database"]["status"] == "ok"
    assert created.status_code == 201
    assert listed.json()["total"] == 1
    assert application.state.schema_revision == expected_head()
    assert "alembic_version" in table_names(database_path)


async def test_b_startup_against_an_unmigrated_database_creates_no_tables(
    tmp_path: Path,
) -> None:
    # An empty database file: the application must refuse and leave it empty.
    empty_path = tmp_path / "empty.db"
    application = create_app(make_settings(empty_path, "empty"))

    with pytest.raises(SchemaNotMigrated) as refusal:
        async with application.router.lifespan_context(application):
            pass

    assert refusal.value.state is SchemaState.MISSING_VERSION_TABLE
    assert "alembic upgrade head" in str(refusal.value)
    assert table_names(empty_path) == set()

    # A database written before Alembic: the tables are there, the version table
    # is not. Startup must refuse, keep every row, and add nothing.
    legacy_path = tmp_path / "legacy-unmigrated.db"
    await make_legacy_database(legacy_path, "written before alembic")
    before = table_names(legacy_path)

    application = create_app(make_settings(legacy_path, "legacy"))
    with pytest.raises(SchemaNotMigrated) as refusal:
        async with application.router.lifespan_context(application):
            pass

    assert refusal.value.state is SchemaState.MISSING_VERSION_TABLE
    assert "stamp" in str(refusal.value)
    assert table_names(legacy_path) == before
    assert "alembic_version" not in before

    engine = create_engine(f"sqlite:///{legacy_path}")
    try:
        with engine.connect() as connection:
            labels = [
                row[0]
                for row in connection.exec_driver_sql("SELECT label FROM investigations")
            ]
    finally:
        engine.dispose()
    assert labels == ["written before alembic"]


async def test_c_startup_against_an_outdated_revision_reports_both_revisions(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "outdated.db"
    settings = make_settings(database_path, "outdated")
    await upgrade(settings.database_url)
    await downgrade_one(settings.database_url)

    application = create_app(settings)
    with pytest.raises(SchemaNotMigrated) as refusal:
        async with application.router.lifespan_context(application):
            pass

    report = refusal.value.report
    assert report.state is SchemaState.OUTDATED
    # One step behind the head this code ships, whatever that step is now.
    assert report.current == KNOWN_REVISIONS[-2]
    assert report.head == expected_head()
    message = str(refusal.value)
    assert report.current in message and report.head in message
    assert "alembic upgrade head" in message
    assert "will not migrate the database itself" in message


async def test_d_startup_at_the_current_head_succeeds(tmp_path: Path) -> None:
    database_path = tmp_path / "at-head.db"
    settings = make_settings(database_path, "at-head")
    await upgrade(settings.database_url)

    application = create_app(settings)
    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://trace.test") as client:
            health = await client.get("/api/health")

    assert health.status_code == 200
    assert application.state.schema_revision == expected_head()
    assert application.state.db.dialect == "sqlite"


async def test_e_an_existing_database_is_adopted_by_stamp_and_keeps_its_rows(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "adopted.db"
    settings = make_settings(database_path, "adopted")
    await make_legacy_database(database_path, "row that must survive")

    # The documented adoption route: verify the schema by hand, then stamp once.
    await stamp_head(settings.database_url)

    application = create_app(settings)
    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://trace.test") as client:
            listed = await client.get("/api/investigations")

    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["label"] == "row that must survive"
    assert application.state.schema_revision == expected_head()


async def test_f_the_application_never_creates_or_changes_the_schema(
    tmp_path: Path,
) -> None:
    # Source audit: no schema mutation anywhere in the application package.
    # Alembic is driven from the command line and from tests, never from a
    # request path or a lifespan.
    # Calls that would create, drop, stamp or migrate a schema. Definitions are
    # allowed: ``Database.create_schema`` exists for tests and dev utilities.
    forbidden = re.compile(
        r"(\.create_all\(|\.drop_all\(|\.create_schema\(|command\.(stamp|upgrade)\(|\.stamp\()"
    )
    offenders: list[str] = []
    for path in sorted(APP_DIR.rglob("*.py")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            stripped = line.lstrip()
            if stripped.startswith("#") or stripped.startswith(("def ", "async def ")):
                continue
            if forbidden.search(line):
                offenders.append(f"{path.relative_to(PROJECT_ROOT)}:{number}: {line.strip()}")
    assert offenders == []

    # Behavioural proof: a refused startup leaves an empty database empty, and a
    # database already at head is not restamped or altered by being started twice.
    empty_path = tmp_path / "never-created.db"
    application = create_app(make_settings(empty_path, "never-created"))
    with pytest.raises(SchemaNotMigrated):
        async with application.router.lifespan_context(application):
            pass
    assert table_names(empty_path) == set()

    migrated_path = tmp_path / "started-twice.db"
    settings = make_settings(migrated_path, "started-twice")
    await upgrade(settings.database_url)
    revision = expected_head()
    # The tables the migration chain produced, whatever the chain contains now.
    before = table_names(migrated_path)

    for _ in range(2):
        application = create_app(settings)
        async with application.router.lifespan_context(application):
            assert application.state.schema_revision == revision
    # Starting the application twice adds and removes nothing.
    assert table_names(migrated_path) == before


async def test_g_a_revision_this_code_does_not_know_is_refused(tmp_path: Path) -> None:
    """A database written by a newer checkout must not be served by this one."""
    database_path = tmp_path / "from-the-future.db"
    settings = make_settings(database_path, "from-the-future")
    await upgrade(settings.database_url)

    engine = create_engine(f"sqlite:///{database_path}")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "UPDATE alembic_version SET version_num = 'ffffffffffff'"
            )
    finally:
        engine.dispose()

    application = create_app(settings)
    with pytest.raises(SchemaNotMigrated) as refusal:
        async with application.router.lifespan_context(application):
            pass

    report = refusal.value.report
    assert report.state is SchemaState.UNKNOWN_REVISION
    assert report.current == "ffffffffffff"
    message = str(refusal.value)
    assert "not in the migration chain" in message
    assert report.head in message
