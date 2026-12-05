"""Create a throwaway development database from the ORM metadata.

Production schema changes belong to Alembic: ``alembic upgrade head`` is the only
way a deployed database changes. This utility exists for a local scratch
database, and it is explicit about what it does:

1. it creates the tables from ``Base.metadata``;
2. it records the head revision with ``alembic stamp head``, so the
   application's startup check accepts the database it just built.

It never touches a database that already holds data you care about, and the
application itself never calls it.

Usage:
    ./.venv/bin/python scripts/dev_create_schema.py --url sqlite+aiosqlite:///./scratch.db
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.db.migrations import stamp_head  # noqa: E402
from app.db.session import Database  # noqa: E402


async def build(url: str) -> None:
    database = Database(url)
    try:
        await database.create_schema()
    finally:
        await database.dispose()
    await stamp_head(url)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--url",
        default="sqlite+aiosqlite:///./scratch.db",
        help="database URL to build (default: a scratch file in the project root)",
    )
    arguments = parser.parse_args()
    asyncio.run(build(arguments.url))
    print(f"created schema and stamped head for {arguments.url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
