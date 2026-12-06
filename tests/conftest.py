"""Shared test fixtures.

Each test gets its own application instance pointed at a temporary SQLite file.
The database is initialised the way production is: the Alembic chain runs
(``alembic upgrade head``), and only then does the application start, because
the lifespan verifies the recorded revision and refuses to start otherwise. The
ASGI lifespan runs for real, so the verification, the startup log line and
engine disposal are all exercised rather than mocked.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

os.environ.setdefault("TRACE_ENVIRONMENT", "test")

from app.core.config import Settings  # noqa: E402  (after env default)
from app.db.migrations import upgrade_to_head  # noqa: E402
from app.db.session import Database  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture
def migrate():
    """Initialise a database the way production is initialised."""

    async def _migrate(database_url: str) -> None:
        await upgrade_to_head(database_url)

    return _migrate


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings isolated from the developer's real .env and database."""
    return Settings(
        _env_file=None,
        environment="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'test.db'}",
        log_level="WARNING",
        log_format="text",
        max_targets_per_investigation=5,
    )


@pytest_asyncio.fixture
async def app(settings: Settings):  # type: ignore[no-untyped-def]
    """A running application with its lifespan started."""
    await upgrade_to_head(settings.database_url)
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest_asyncio.fixture
async def client(app) -> AsyncIterator[AsyncClient]:  # type: ignore[no-untyped-def]
    """HTTP client bound to the application, without a network socket."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://trace.test") as http_client:
        yield http_client


@pytest_asyncio.fixture
async def db(app) -> Database:  # type: ignore[no-untyped-def]
    """The application's database handle."""
    return app.state.db


@pytest_asyncio.fixture
async def session(db: Database) -> AsyncIterator[AsyncSession]:
    """A committed transaction for direct repository assertions."""
    async with db.transaction() as async_session:
        yield async_session


@pytest.fixture(autouse=True)
def _no_live_breach_lookups(monkeypatch):
    """No test reaches the breach source: its default fetch answers "unavailable"."""
    import app.results.breaches as breaches

    async def refuse(url: str):
        raise OSError("no network in tests")

    monkeypatch.setattr(breaches, "default_fetch", refuse)
    monkeypatch.setattr(breaches, "_default", None)
