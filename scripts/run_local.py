"""Run TRACE locally with one command, on SQLite, with nothing to configure.

    ./.venv/bin/python scripts/run_local.py

That is the whole setup: no database server, no environment file, no manual
migration step. The script picks a SQLite file, applies the Alembic chain the same
way the deployed application does, and serves the app on http://127.0.0.1:8000.

Point it at PostgreSQL without changing anything else:

    TRACE_DATABASE_URL='postgresql+asyncpg://user:pass@host/db' \\
        ./.venv/bin/python scripts/run_local.py

or ``--database 'postgresql+asyncpg://...'``. The migrations are the same chain in
both modes; nothing in the verdict logic knows which database it is writing to.

Flags: ``--host``, ``--port``, ``--database``, ``--no-migrate`` (start only if the
database is already at head), ``--reload`` (development only; one worker is
required either way, because the in-process event bus does not span processes).
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path
from typing import Mapping

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

#: The file a local run uses when nothing else says otherwise. It sits in the
#: project directory and is ignored by git, so a run is repeatable between starts.
DEFAULT_DATABASE_URL = "sqlite+aiosqlite:///./trace_local.db"


def resolve_database_url(
    explicit: str | None = None, environ: Mapping[str, str] | None = None
) -> str:
    """The database URL this run should use: flag, then environment, then SQLite."""
    if explicit and explicit.strip():
        return explicit.strip()
    from_env = (environ if environ is not None else os.environ).get("TRACE_DATABASE_URL", "")
    if from_env.strip():
        return from_env.strip()
    return DEFAULT_DATABASE_URL


def prepare(database_url: str, *, migrate: bool = True) -> str:
    """Apply the migration chain, and say which database this is."""
    from app.db.migrations import upgrade_to_head

    if migrate:
        asyncio.run(upgrade_to_head(database_url))
    return database_url


def build_app(database_url: str):  # type: ignore[no-untyped-def]
    """The application, wired exactly as the deployed one is."""
    from app.core.config import Settings
    from app.main import create_app

    return create_app(
        Settings(
            _env_file=None,
            environment=os.environ.get("TRACE_ENVIRONMENT", "development"),
            database_url=database_url,
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run TRACE locally on SQLite.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--database", default=None, help="A SQLAlchemy URL; overrides TRACE_DATABASE_URL")
    parser.add_argument("--no-migrate", action="store_true", help="Do not run migrations first")
    parser.add_argument("--reload", action="store_true", help="Restart on file changes (development)")
    args = parser.parse_args(argv)

    database_url = resolve_database_url(args.database)
    print(f"TRACE OSINT - database: {database_url}")
    prepare(database_url, migrate=not args.no_migrate)

    app = build_app(database_url)
    url = f"http://{args.host}:{args.port}/"
    print(f"TRACE OSINT - open {url}")

    import uvicorn

    if args.reload:
        # Reload needs an import string, so the database is passed through the
        # environment for the reloaded process to pick up.
        os.environ["TRACE_DATABASE_URL"] = database_url
        uvicorn.run(
            "app.main:app", host=args.host, port=args.port, reload=True, log_level="info"
        )
    else:
        uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
