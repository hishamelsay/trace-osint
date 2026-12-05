"""Startup schema-version verification.

Alembic owns the database schema. The application never creates, alters, stamps
or migrates it at startup: it reads the revision the database records and either
starts or refuses to start with an actionable error.

Four states are distinguished, and only :attr:`SchemaState.CURRENT` allows the
application to serve traffic:

========================  ====================================================
``MISSING_VERSION_TABLE``  the database has no ``alembic_version`` table
``NO_REVISION``            the table exists but holds no row
``OUTDATED``               the recorded revision is not the head of the chain
``CURRENT``                the recorded revision is the head of the chain
========================  ====================================================

A revision that is not in the local chain at all (a database written by a newer
checkout) is reported as :attr:`SchemaState.UNKNOWN_REVISION`.

The head this code expects comes from :mod:`app.db.schema_head`, a module
generated from ``migrations/`` by ``scripts/write_schema_head.py``. That keeps
Alembic a development dependency: the startup check reads the database and
compares strings, it never imports or runs a migration.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from sqlalchemy import inspect as sqlalchemy_inspect
from sqlalchemy import text

from app.db.schema_head import KNOWN_REVISIONS, SCHEMA_HEAD
from app.db.session import Database

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = PROJECT_ROOT / "alembic.ini"
MIGRATIONS_DIR = PROJECT_ROOT / "migrations"
VERSION_TABLE = "alembic_version"


class SchemaState(str, Enum):
    """What the database says about its own schema version."""

    CURRENT = "current"
    MISSING_VERSION_TABLE = "missing_version_table"
    NO_REVISION = "no_revision"
    OUTDATED = "outdated"
    UNKNOWN_REVISION = "unknown_revision"


@dataclass(frozen=True)
class SchemaReport:
    """The result of reading the database's recorded revision."""

    state: SchemaState
    database_url: str
    head: str
    current: str | None = None
    known_revisions: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        """True only when the database is at the head of the chain."""
        return self.state is SchemaState.CURRENT

    def message(self) -> str:
        """A one-paragraph explanation with the command that fixes it."""
        url = self.database_url
        if self.state is SchemaState.CURRENT:
            return f"Database {url} is at the head revision {self.head}."
        if self.state is SchemaState.MISSING_VERSION_TABLE:
            return (
                f"Database schema is not managed by Alembic: there is no {VERSION_TABLE} "
                f"table in {url}. Alembic owns the schema and the application never creates "
                "it. Run `alembic upgrade head` for a new database, or, for a database that "
                "already has the tables from an earlier release, adopt it once with "
                "`alembic stamp head` after checking the schema matches. Verify with "
                "`alembic current`, then start the application."
            )
        if self.state is SchemaState.NO_REVISION:
            return (
                f"The {VERSION_TABLE} table in {url} holds no revision, so the schema "
                f"version is unknown. Expected head is {self.head}. Run `alembic stamp "
                f"{self.head}` once the schema is known to match, or `alembic upgrade head` "
                "if it is empty. Verify with `alembic current`, then start the application."
            )
        if self.state is SchemaState.OUTDATED:
            return (
                f"Database {url} is at revision {self.current} but this code expects "
                f"{self.head}. Apply the pending migrations with `alembic upgrade head`, "
                "review the plan first with `alembic history --verbose`, then start the "
                "application. The application will not migrate the database itself."
            )
        return (
            f"Database {url} records revision {self.current}, which is not in the migration "
            f"chain at {MIGRATIONS_DIR} (head {self.head}; known revisions: "
            f"{', '.join(self.known_revisions) or 'none'}). The database was probably "
            "written by a newer checkout. Update the code, or restore the matching revision, "
            "before starting the application."
        )


class SchemaNotMigrated(RuntimeError):
    """Startup refused: the database is not at the expected revision."""

    def __init__(self, report: SchemaReport) -> None:
        super().__init__(report.message())
        self.report = report

    @property
    def state(self) -> SchemaState:
        """The state that caused the refusal."""
        return self.report.state

    @property
    def current(self) -> str | None:
        """The revision the database records, when it records one."""
        return self.report.current


def expected_head() -> str:
    """The newest revision in the chain this code ships."""
    return SCHEMA_HEAD


def known_revisions() -> tuple[str, ...]:
    """Every revision id in the local chain, oldest first."""
    return KNOWN_REVISIONS


async def _table_names(database: Database) -> set[str]:
    """Table names present in the database."""
    async with database.engine.connect() as connection:
        return set(
            await connection.run_sync(
                lambda sync_connection: sqlalchemy_inspect(sync_connection).get_table_names()
            )
        )


async def _recorded_revisions(database: Database) -> list[str]:
    """Revision rows in ``alembic_version`` (more than one only with branches)."""
    async with database.engine.connect() as connection:
        result = await connection.execute(text(f"SELECT version_num FROM {VERSION_TABLE}"))
        return [row[0] for row in result if row[0] is not None]


async def inspect_schema(database: Database, *, head: str | None = None) -> SchemaReport:
    """Read the recorded revision and classify it. Never writes to the database."""
    expected = head or expected_head()
    revisions = known_revisions()
    tables = await _table_names(database)

    if VERSION_TABLE not in tables:
        return SchemaReport(
            SchemaState.MISSING_VERSION_TABLE,
            database_url=database.url,
            head=expected,
            known_revisions=revisions,
        )

    recorded = await _recorded_revisions(database)
    if not recorded:
        return SchemaReport(
            SchemaState.NO_REVISION,
            database_url=database.url,
            head=expected,
            known_revisions=revisions,
        )

    current = recorded[0]
    if current == expected and len(recorded) == 1:
        state = SchemaState.CURRENT
    elif current not in revisions:
        state = SchemaState.UNKNOWN_REVISION
    else:
        state = SchemaState.OUTDATED
    return SchemaReport(
        state,
        database_url=database.url,
        head=expected,
        current=current,
        known_revisions=revisions,
    )


async def verify_schema(database: Database, *, head: str | None = None) -> str:
    """Return the recorded revision, or raise :class:`SchemaNotMigrated`.

    Called once at startup, before the application serves anything.
    """
    report = await inspect_schema(database, head=head)
    if not report.ok:
        raise SchemaNotMigrated(report)
    assert report.current is not None
    return report.current
