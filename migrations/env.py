"""Alembic environment for TRACE OSINT.

The application runs on SQLAlchemy's asyncio extension, so migrations run on an
async engine too: ``async_engine_from_config`` builds the engine and
``connection.run_sync`` hands a synchronous connection to Alembic.

The URL is resolved in this order: ``-x url=...`` on the command line, the
``sqlalchemy.url`` option if a caller set one programmatically, then
``TRACE_DATABASE_URL`` (or ``.env``), then the application default.
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import Settings
from app.db import models  # noqa: F401  (importing registers every table on the metadata)
from app.db.base import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata

# SQLite cannot ALTER most things in place. Batch mode rewrites a table through a
# temporary copy, which is what makes a future column change possible without
# deleting the database file.
RENDER_AS_BATCH = True


def _database_url() -> str:
    """Resolve the database URL for this run."""
    from_cli = context.get_x_argument(as_dictionary=True).get("url")
    if from_cli:
        return from_cli
    configured = config.get_main_option("sqlalchemy.url")
    if configured:
        return configured
    return Settings(_env_file=None).database_url


def run_migrations_offline() -> None:
    """Emit SQL to stdout instead of executing it (``--sql`` mode)."""
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=RENDER_AS_BATCH,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _widen_version_table(connection: Connection) -> None:
    """Give ``alembic_version.version_num`` room for long revision identifiers.

    Alembic creates that column as ``VARCHAR(32)``. SQLite ignores the length, so
    a long revision id only fails on PostgreSQL, where writing one raises
    "value too long for type character varying(32)" and the chain stops partway.
    Revision ids in this project are longer than 32 characters, so the column is
    widened before Alembic touches it, on PostgreSQL only.
    """
    if connection.dialect.name != "postgresql":
        return
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS alembic_version ("
        "version_num VARCHAR(255) NOT NULL, "
        "CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num))"
    )
    connection.exec_driver_sql(
        "ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(255)"
    )
    connection.commit()


def _run_migrations(connection: Connection) -> None:
    _widen_version_table(connection)
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=RENDER_AS_BATCH,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_async_migrations() -> None:
    section = config.get_section(config.config_ini_section, {}) or {}
    section["sqlalchemy.url"] = _database_url()
    connectable = async_engine_from_config(
        section, prefix="sqlalchemy.", poolclass=pool.NullPool
    )
    async with connectable.connect() as connection:
        await connection.run_sync(_run_migrations)
        # SQLAlchemy 2 begins a transaction on the connection as soon as the first
        # statement runs, and closing without committing rolls it back. On SQLite
        # that cost nothing, because SQLite's DDL is non-transactional and each
        # statement had already taken effect. On PostgreSQL, where Alembic assumes
        # transactional DDL, the whole chain - every table and the version row - was
        # rolled back at the end of a run that printed success, leaving an empty
        # database that the startup check then refused. This commit is what makes a
        # PostgreSQL migration survive the process.
        await connection.commit()
    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations against a live database."""
    asyncio.run(_run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
