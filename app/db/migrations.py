"""Programmatic access to the migration chain.

Production changes the schema from the command line (``alembic upgrade head``).
Three callers cannot use a shell: the test suite, which has to bring a temporary
database to head before an application may start; ``scripts/run_local.py``, the
documented local run; and ``scripts/dev_create_schema.py``, the development
utility. All three go through this module.

Alembic is imported inside the functions, so the application's import and request
path never imports it. The local run and the container's start command do import
it, deliberately: both apply the chain.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def alembic_config(database_url: str):
    """Alembic configuration aimed at one database URL."""
    from alembic.config import Config

    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    # Alembic stores this option through configparser, where a bare ``%`` starts an
    # interpolation. SQLAlchemy renders a unix-socket host or a password containing
    # special characters as ``%2F``-style escapes, so an unescaped PostgreSQL URL
    # failed here with "invalid interpolation syntax" before any connection was
    # attempted. SQLite URLs carry no ``%``, which is why this never showed up.
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return config


async def upgrade_to_head(database_url: str) -> None:
    """Apply every pending migration to a database URL.

    Alembic's environment builds its own event loop, so the command runs in a
    worker thread and a caller inside a running loop keeps going.
    """
    from alembic import command

    await asyncio.to_thread(command.upgrade, alembic_config(database_url), "head")


async def downgrade_to_base(database_url: str) -> None:
    """Roll the schema back to an empty database (schema only, not the file)."""
    from alembic import command

    await asyncio.to_thread(command.downgrade, alembic_config(database_url), "base")


async def stamp_head(database_url: str) -> None:
    """Record the head revision without running migrations.

    The documented adoption route for a database that already has the tables.
    """
    from alembic import command

    await asyncio.to_thread(command.stamp, alembic_config(database_url), "head")
