"""Prove that the application's own SQLite connections enforce foreign keys."""

import asyncio
import sys

from sqlalchemy import text

from app.db.session import Database


async def main() -> None:
    database = Database("sqlite+aiosqlite:///./trace_osint.db")
    async with database.engine.connect() as connection:
        value = (await connection.execute(text("PRAGMA foreign_keys"))).scalar()
    async with database.engine.connect() as connection:
        integrity = (await connection.execute(text("PRAGMA foreign_key_check"))).fetchall()
    print(f"PRAGMA foreign_keys on the application connection: {value}")
    print(f"PRAGMA foreign_key_check violations: {len(integrity)}")
    await database.dispose()


asyncio.run(main())
