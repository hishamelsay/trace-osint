"""Batch-size preparation benchmark with one case per process.

The review finding was that the earlier batch-size comparison ran several cases
in one process while reading ``ru_maxrss``, which is a process high-water mark:
a later case can only ever measure at least what an earlier case reached. This
script runs exactly one batch-size case per process, so each case starts from a
fresh interpreter with its own high-water mark.

Each case:

1. starts a fresh process,
2. creates its own temporary SQLite database and migrates it,
3. builds the same workload (5,000 tasks) and prepares it with one batch size
   through the real ``InvestigationEngine._prepare_plan`` code path,
4. records the preparation duration, the number of batches, the tracemalloc
   allocation peak and the process peak RSS,
5. prints one JSON line and exits. Nothing is dispatched.

The two memory numbers measure different things and are reported separately:

* **allocation peak** (tracemalloc) counts Python object allocations made during
  preparation. It is the number that moves with the batch size, because a batch
  holds its rows in memory before the insert.
* **process peak RSS** (``ru_maxrss``) is everything the process touched,
  including the interpreter, SQLAlchemy, the SQLite page cache and the ORM
  identity map. It is a high-water mark for the whole process, so it can only
  rise; a small difference between two cases is not evidence that one of them
  used no memory.

    ./.venv/bin/python scripts/benchmark_batch_rss.py --all
    ./.venv/bin/python scripts/benchmark_batch_rss.py --batch-size 500
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import resource
import subprocess
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core.states import TargetKind
from app.db.migrations import upgrade_to_head
from app.db.repositories.investigations import InvestigationRepository, TargetSpec
from app.db.session import Database
from app.engine.manager import InvestigationEngine
from app.engine.models import SourceRegistry

from engine_e2e_stress import build_manager, make_settings, make_sources, relax_sqlite

BATCH_SIZES = (100, 500, 2_000)
TARGETS = 500
SOURCES = 10


def peak_rss_mib() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)


async def run_case(batch_size: int, workdir: Path) -> dict[str, object]:
    """Prepare one 5,000-task plan with one batch size, in this process."""
    database_path = workdir / f"batch-{batch_size}.db"
    database_url = f"sqlite+aiosqlite:///{database_path}"
    await upgrade_to_head(database_url)
    settings = make_settings(database_url, batch_size=batch_size)
    database = Database(database_url)
    relax_sqlite(database)
    manager = build_manager(_transport())
    engine = InvestigationEngine(
        settings=settings,
        database=database,
        registry=SourceRegistry(sources=make_sources(SOURCES)),
        request_manager=manager,
    )
    baseline_rss = peak_rss_mib()
    try:
        await engine.start()
        async with database.transaction() as session:
            investigation = await InvestigationRepository(session).create(
                [TargetSpec(kind=TargetKind.USERNAME, value=f"user{index}") for index in range(TARGETS)]
            )
            investigation_id = investigation.id

        plan = engine._plan(investigation, engine._registry)
        tracemalloc.start()
        started = time.perf_counter()
        stats = await engine._prepare_plan(investigation_id, plan)
        elapsed = time.perf_counter() - started
        allocation_peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        peak = peak_rss_mib()

        async with database.transaction() as session:
            from app.db.repositories.engine_tasks import EngineTaskRepository

            counts = await EngineTaskRepository(session).count_by_status(investigation_id)
        await engine.shutdown()
    finally:
        await manager.aclose()
        await database.dispose()

    return {
        "batch_size": batch_size,
        "targets": TARGETS,
        "sources": SOURCES,
        "planned_tasks": stats["planned"],
        "batches": stats["batches"],
        "rows_inserted": stats["rows_inserted"],
        "preparation_seconds": round(elapsed, 4),
        "allocation_peak_bytes": allocation_peak,
        "allocation_peak_mib": round(allocation_peak / (1024 * 1024), 3),
        "rss_baseline_mib": baseline_rss,
        "rss_peak_mib": peak,
        "rows_by_status": counts,
        "database": "temporary SQLite file, WAL, synchronous=OFF",
        "workload": "preparation only; nothing dispatched",
        "process_isolation": "one process per case (this process ran one case)",
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "command": " ".join([sys.executable, *sys.argv]),
    }


def _transport():
    """The in-process transport the preparation path needs but never uses."""
    from engine_e2e_stress import LoopbackTransport

    return LoopbackTransport()


def run_all() -> int:
    results = []
    for batch_size in BATCH_SIZES:
        command = [
            sys.executable,
            os.path.abspath(__file__),
            "--batch-size",
            str(batch_size),
        ]
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        if completed.returncode != 0:
            print(completed.stderr, file=sys.stderr)
            return completed.returncode
        results.append(json.loads(completed.stdout.strip().splitlines()[-1]))

    header = (
        f"{'batch':>6}{'batches':>9}{'rows':>8}{'prepare s':>11}{'alloc peak':>13}{'rss peak':>11}"
    )
    print(header)
    print("-" * len(header))
    for row in results:
        print(
            f"{row['batch_size']:>6}{row['batches']:>9}{row['rows_inserted']:>8}"
            f"{row['preparation_seconds']:>11}{str(row['allocation_peak_mib']) + ' MiB':>13}"
            f"{str(row['rss_peak_mib']) + ' MiB':>11}"
        )
    print()
    print("each row is a separate process; peak RSS is that process's high-water mark,")
    print("reported as an absolute value, never as a claim that a small delta means no memory use.")
    print()
    print(json.dumps(results, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch preparation benchmark, one case per process.")
    parser.add_argument("--batch-size", type=int, default=None, choices=BATCH_SIZES)
    parser.add_argument("--all", action="store_true", help="run every batch size, each in its own process")
    arguments = parser.parse_args()

    if arguments.all:
        return run_all()
    if arguments.batch_size is None:
        parser.error("pass --all or --batch-size")
    with tempfile.TemporaryDirectory(prefix="trace-batch-") as directory:
        result = asyncio.run(run_case(arguments.batch_size, Path(directory)))
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
