"""Audit E: what the connection-pool teardown message means, reproduced on purpose.

The message is `ERROR [sqlalchemy.pool.impl.AsyncAdaptedQueuePool] Exception during
reset or similar` with a `CancelledError` raised inside `_finalize_fairy` ->
`_reset` -> `do_rollback` -> `aiosqlite.rollback`. This probe puts a task inside an
open transaction, cancels it there, and then disposes the engine, which is the
sequence the message comes from. It then reads the database from a fresh
connection to show what the cancelled transaction left behind.
"""

from __future__ import annotations

import asyncio
import logging
import pathlib
import tempfile

from sqlalchemy import text

from app.db.session import Database

URL = f"sqlite+aiosqlite:///{tempfile.mkdtemp()}/probe.db"

records: list[str] = []


class Capture(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        records.append(f"{record.levelname} [{record.name}] {record.getMessage()}")


async def main() -> int:
    logging.getLogger("sqlalchemy.pool").addHandler(Capture())
    logging.getLogger("sqlalchemy.pool").setLevel(logging.INFO)

    database = Database(URL)
    async with database.transaction() as session:
        await session.execute(text("CREATE TABLE probe (x integer)"))

    started = asyncio.Event()

    async def holder() -> None:
        async with database.transaction() as session:
            await session.execute(text("INSERT INTO probe VALUES (1)"))
            await session.execute(text("INSERT INTO probe VALUES (2)"))
            started.set()
            await asyncio.sleep(3600)  # hold the transaction open at an await

    task = asyncio.create_task(holder())
    await started.wait()
    # The engine's shutdown cancels a run that will not stop a second time. The
    # second cancellation is the one that can land while the connection is being
    # reset on its way back to the pool, which is the state the message reports.
    task.cancel()
    await asyncio.sleep(0)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        print("the holder was cancelled inside its open transaction (twice)")

    # Returning the cancelled task's connection is where the pool resets it.
    await asyncio.sleep(0)
    await database.dispose()

    pool_messages = [line for line in records if "Exception during reset" in line]
    print(f"pool teardown messages captured: {len(pool_messages)}")
    for line in pool_messages:
        print(f"  {line}")

    # Integrity: a fresh engine reads the table, and the uncommitted rows are gone.
    fresh = Database(URL)
    async with fresh.transaction() as session:
        rows = (await session.execute(text("SELECT count(*) FROM probe"))).scalar()
    await fresh.dispose()
    print(f"rows visible after the cancelled transaction: {rows} (expected 0)")
    print(f"database file exists: {pathlib.Path(URL.split('///')[-1]).exists()}")
    ok = rows == 0
    print("integrity: " + ("no partial write survived the cancelled transaction" if ok else "PARTIAL WRITE SURVIVED"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
