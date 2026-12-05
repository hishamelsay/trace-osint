"""Transaction handling.

The session dependency commits inside a function-scoped teardown, so the commit
completes before the response is sent. These tests pin that: a commit that fails
must surface as a 500, never as the 201 the handler was about to return, and the
rolled-back row must not be stored.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import Settings
from app.db.migrations import upgrade_to_head
from app.db.session import Database
from app.main import create_app


pytestmark = pytest.mark.integration


def make_settings(tmp_path: Path, name: str) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path / (name + '.db')}",
        log_level="CRITICAL",
        log_format="text",
    )


async def test_a_failed_commit_returns_500_and_stores_nothing(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, "commit-failure")
    await upgrade_to_head(settings.database_url)
    application = create_app(settings)

    async with application.router.lifespan_context(application):
        database: Database = application.state.db
        healthy_transaction = database.transaction

        @asynccontextmanager
        async def failing_transaction():  # type: ignore[no-untyped-def]
            """Roll back, then fail the way a broken commit would."""
            session = database.session()
            try:
                yield session
                await session.rollback()
                raise RuntimeError("simulated commit failure")
            finally:
                await session.close()

        database.transaction = failing_transaction  # type: ignore[method-assign]

        transport = ASGITransport(app=application, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://trace.test") as client:
            response = await client.post(
                "/api/investigations",
                json={"targets": [{"kind": "username", "value": "torvalds"}]},
            )

        assert response.status_code == 500
        assert response.json()["error"]["code"] == "internal_error"

        database.transaction = healthy_transaction  # type: ignore[method-assign]
        async with database.engine.connect() as connection:
            stored = await connection.scalar(text("SELECT COUNT(*) FROM investigations"))

    assert stored == 0


async def test_a_successful_write_is_committed_when_the_response_arrives(tmp_path: Path) -> None:
    """A separate connection sees the row as soon as the 201 is in hand."""
    settings = make_settings(tmp_path, "commit-success")
    await upgrade_to_head(settings.database_url)
    application = create_app(settings)
    database_url = settings.database_url

    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://trace.test") as client:
            response = await client.post(
                "/api/investigations",
                json={"targets": [{"kind": "username", "value": "torvalds"}]},
            )
            assert response.status_code == 201

            observer = Database(database_url)
            try:
                async with observer.engine.connect() as connection:
                    stored = await connection.scalar(text("SELECT COUNT(*) FROM investigations"))
            finally:
                await observer.dispose()

            assert stored == 1
