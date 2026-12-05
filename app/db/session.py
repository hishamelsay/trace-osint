"""Async engine and session management.

One :class:`Database` instance lives on ``app.state`` for the lifetime of the
process. It owns the SQLAlchemy engine, the session factory and schema
creation, so no module has to build an engine of its own.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.logging import get_logger
from app.db.base import Base

logger = get_logger(__name__)


class Database:
    """Owns the async engine and hands out sessions."""

    def __init__(self, url: str, *, echo: bool = False) -> None:
        connect_args: dict[str, object] = {}
        if url.startswith("sqlite"):
            connect_args["check_same_thread"] = False
        self._engine: AsyncEngine = create_async_engine(
            url, echo=echo, pool_pre_ping=True, connect_args=connect_args
        )
        if url.startswith("sqlite"):
            # SQLite ignores foreign keys unless the pragma is set per connection.
            @event.listens_for(self._engine.sync_engine, "connect")
            def _enable_foreign_keys(dbapi_connection, _record) -> None:  # type: ignore[no-untyped-def]
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                # Without this, ``REPLACE INTO`` resolves its conflict by deleting the
                # row without firing the delete trigger, which would let a statement
                # rewrite an audit entry. The append-only guard depends on it.
                cursor.execute("PRAGMA recursive_triggers=ON")
                cursor.close()

        self._session_factory = async_sessionmaker(
            bind=self._engine, expire_on_commit=False, autoflush=False
        )
        self.url = url

    @property
    def engine(self) -> AsyncEngine:
        """The underlying async engine."""
        return self._engine

    @property
    def dialect(self) -> str:
        """Database dialect name, reported by the health endpoint."""
        return self._engine.dialect.name

    def session(self) -> AsyncSession:
        """Return a new session. The caller owns its lifecycle."""
        return self._session_factory()

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        """Yield a session inside a transaction, committing or rolling back."""
        session = self._session_factory()
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()

    async def create_schema(self) -> None:
        """Create any missing tables from the ORM metadata.

        Test and development utility only. Production schema changes belong to
        Alembic (``alembic upgrade head``); the application never calls this on
        startup, and a database built this way is not migrated until it is
        stamped (see :mod:`app.db.schema_guard`).
        """
        async with self._engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        logger.info("database schema created from metadata", extra={"dialect": self.dialect})

    async def drop_schema(self) -> None:
        """Drop every table. Used by tests and local resets only."""
        async with self._engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)

    async def ping(self) -> bool:
        """Return True when the database answers a trivial query."""
        try:
            async with self._engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
            return True
        except Exception:  # pragma: no cover - exercised by failure injection
            logger.exception("database ping failed")
            return False

    async def dispose(self) -> None:
        """Close pooled connections."""
        await self._engine.dispose()
