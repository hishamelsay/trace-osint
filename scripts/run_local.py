"""Run TRACE locally with one command, on SQLite, with nothing to configure.

    python3.12 scripts/run_local.py

That is the whole setup: no database server, no environment file, no manual
migration step, and no separate virtual environment to make or to install into.
If the dependencies are not importable, the script creates ``.venv`` beside the
project with the interpreter it is running under, installs ``requirements.txt``
into it, and re-runs itself there, so the first start does the three steps the
README used to list and every start after that goes straight to serving.

An interpreter older than 3.11 is refused with the sentence the README gives for
that trap, before pip can fail on a pinned wheel that has no build for it. The script picks a SQLite file, applies the Alembic chain the same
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

#: The interpreter this project needs. A pinned dependency has no wheel for anything
#: older, and the install failure that produces names the package rather than the
#: cause, so the version is checked here instead of being left to pip.
MINIMUM_PYTHON = (3, 11)

#: Said on an interpreter older than the floor. It is the README's own sentence for
#: this trap, so the terminal and the document cannot give two different accounts.
OLD_INTERPRETER = (
    "TRACE OSINT needs Python 3.11 or newer; this is "
    "{version}. On an older interpreter the install stops at "
    "'No matching distribution found for dnspython==2.9.2', which names the package "
    "and not the cause: the pinned dependency has no wheel for this interpreter. "
    "Run it with python3.12."
)

#: Where the script installs itself when it has to.
VENV_DIR = PROJECT_ROOT / ".venv"


def _venv_python() -> Path:
    """The interpreter inside the project's virtual environment."""
    return VENV_DIR / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _inside_own_venv() -> bool:
    """Whether this process already runs on the project's virtual environment."""
    try:
        return Path(sys.prefix).resolve() == VENV_DIR.resolve()
    except OSError:
        return False


def _dependencies_present() -> bool:
    """Whether the runtime set can be imported, which is what serving needs."""
    import importlib.util

    return all(
        importlib.util.find_spec(name) is not None
        for name in ("fastapi", "uvicorn", "alembic", "aiosqlite", "sqlalchemy")
    )


def bootstrap(argv: list[str]) -> None:
    """Make the environment this script needs, then hand over to it.

    Called only when the runtime set cannot be imported. It creates ``.venv`` with the
    interpreter running this file, installs the requirements into it, and re-executes
    this script there with the same arguments, so the caller's one command is the
    whole setup. Returns only when there is nothing to do.
    """
    import subprocess
    import venv

    if sys.version_info < MINIMUM_PYTHON:
        version = "%d.%d" % sys.version_info[:2]
        print(OLD_INTERPRETER.format(version=version), file=sys.stderr)
        raise SystemExit(2)

    if _inside_own_venv() or _dependencies_present():
        return
    if os.environ.get("TRACE_NO_BOOTSTRAP"):
        return

    python = _venv_python()
    if not python.exists():
        print(f"TRACE OSINT - creating {VENV_DIR.name} with Python "
              f"{sys.version_info.major}.{sys.version_info.minor}", flush=True)
        venv.EnvBuilder(with_pip=True, clear=False).create(str(VENV_DIR))
    print(f"TRACE OSINT - installing requirements into {VENV_DIR.name}", flush=True)
    install = subprocess.run(
        [str(python), "-m", "pip", "install", "-r", str(PROJECT_ROOT / "requirements.txt")],
        cwd=str(PROJECT_ROOT),
    )
    if install.returncode != 0:
        print("TRACE OSINT - the install failed; see pip's output above.", file=sys.stderr)
        raise SystemExit(install.returncode)
    os.execv(str(python), [str(python), str(Path(__file__).resolve()), *argv])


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
    # After the parser, so --help still answers on a bare interpreter, and before any
    # application import: the environment has to exist for those to work at all.
    bootstrap(list(sys.argv[1:] if argv is None else argv))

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
