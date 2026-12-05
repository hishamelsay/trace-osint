"""End-to-end engine stress: planning, preparation, scheduling, completion.

Phase 2.1.1 asked for one measurement that covers the whole lifecycle at
5,000, 20,000 and 50,000 target/source combinations: the input, the plan, the
database preparation, the bounded dispatch and the completion, with peak memory
measured *including the plan*.

What runs here is the real engine: :class:`~app.engine.manager.InvestigationEngine`
plans, prepares in batches, schedules through the bounded queue and the fixed
consumer set, and the real :class:`~app.engine.worker.SourceWorker` persists each
task row and finding in short transactions. The only thing replaced is the
socket: :class:`LoopbackTransport` implements the transport interface and answers
in process, so the numbers measure the engine rather than the network. The
concurrency controller, the rate limiter, the retry policy and the queue are the
production ones.

Two workloads are possible and they are never mixed in one number:

* the default, **full lifecycle with real persistence**: the real worker runs,
  writes both short transactions per task, and every task ends in a terminal row;
* ``--no-persist``, **dispatch only with stubbed per-task persistence**: the
  worker is replaced by :class:`StubWorker`, so no task row is written or updated
  and every prepared row stays ``pending``. It exists for one case only - 50,000
  tasks - and the argument is refused for any other size.

Each result carries a ``workload`` block that says which of the two ran, whether
the real worker executed, and how many rows reached a terminal status, so a
table built from the JSON cannot describe a dispatch-only run as an execution.

    ./.venv/bin/python scripts/engine_e2e_stress.py

The public API caps one investigation at 20 targets, so these sizes are built
through the repository and driven straight into the engine. That is the layer
the directive asks about - the plan, the preparation and the dispatch - and the
cap itself is unchanged.

Concurrency is left at the production default of 10. Raising it does not move
the throughput on SQLite (the per-task write path is the binding cost) and it
does introduce sporadic lock contention, which would show up in the evidence as
failed tasks that are an artifact of the harness rather than of the engine.

Every number printed is measured during this run. Nothing is estimated, and the
script prints the raw JSON so a reader can check the report against it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import resource
import sqlite3
import sys
import tempfile
import time
import tracemalloc
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

# Run from the project root so ``app`` is importable without installing it.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import event

from app.core.config import Settings
from app.core.states import FindingState, TargetKind
from app.db.migrations import upgrade_to_head
from app.db.repositories.investigations import InvestigationRepository, TargetSpec
from app.db.session import Database
from app.engine.concurrency import ConcurrencyController
from app.engine.manager import InvestigationEngine
from app.engine.models import SourceRegistry, SourceSpec, TaskOutcome, TaskStatus
from app.engine.network import NetworkPolicy
from app.engine.plan import plan_for
from app.engine.rate_limiter import HostRateLimiter
from app.engine.request_manager import HttpRequestManager, TransportResponse
from app.engine.retry import RetryPolicy
from app.engine.timeout import Timeouts

#: combinations, targets, sources - the three sizes the directive names.
CASES = ((5_000, 500, 10), (20_000, 1_000, 20), (50_000, 2_000, 25))

#: batch sizes compared at the smallest size, to show preparation is configurable.
BATCH_SWEEP = ((5_000, 500, 10, 100), (5_000, 500, 10, 500), (5_000, 500, 10, 2_000))

CONCURRENCY = 10
PER_HOST = 10
QUEUE_SIZE = 64
CANCEL_AFTER_SECONDS = 0.15
RUN_TIMEOUT = 1_800.0


class LoopbackTransport:
    """The transport interface without a socket.

    It records how many fetches were in flight at once, so the concurrency in the
    evidence is measured at the transport rather than inferred from settings.
    """

    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.in_flight = 0
        self.max_in_flight = 0
        self.requests = 0

    async def fetch(
        self,
        url: str,
        *,
        headers: dict[str, str],
        timeouts: Timeouts,
        max_bytes: int,
    ) -> TransportResponse:
        self.requests += 1
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            return TransportResponse(url=url, status=200, headers={}, body=b"ok")
        finally:
            self.in_flight -= 1

    async def aclose(self) -> None:
        return None


async def loopback_resolver(host: str, port: int) -> tuple[str, ...]:
    """Resolve every stress host to loopback, so no name leaves the machine."""
    return ("127.0.0.1",)


def build_manager(
    transport: LoopbackTransport, *, concurrency: int = CONCURRENCY
) -> HttpRequestManager:
    """A request manager with the production pipeline and a stubbed transport."""
    hosts = frozenset(f"src{index}.stress" for index in range(64))
    policy = NetworkPolicy(allowed_hosts=hosts, allow_loopback=True, resolver=loopback_resolver)
    timeouts = Timeouts(connect_seconds=5.0, total_seconds=30.0)
    return HttpRequestManager(
        transport=transport,
        policy=policy,
        retry_policy=RetryPolicy(max_attempts=0, base_backoff_seconds=0.01, max_backoff_seconds=0.05),
        limiter=HostRateLimiter(),
        controller=ConcurrencyController(
            max_concurrent_requests=concurrency, per_host_max_concurrent=min(concurrency, PER_HOST)
        ),
        timeouts=timeouts,
        max_bytes=65536,
        user_agent="trace-stress",
    )


def make_sources(count: int) -> tuple[SourceSpec, ...]:
    return tuple(
        SourceSpec(
            name=f"src{index}",
            host=f"src{index}.stress",
            url_template=f"http://src{index}.stress/src{index}/{{value}}",
            category="stress",
        )
        for index in range(count)
    )


def make_settings(database_url: str, *, batch_size: int) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url=database_url,
        log_level="WARNING",
        log_format="text",
        task_prepare_batch_size=batch_size,
        max_concurrent_requests=CONCURRENCY,
        per_host_max_concurrent=PER_HOST,
        task_queue_size=QUEUE_SIZE,
    )


class StubWorker:
    """The worker's interface without the two per-task write transactions.

    Used only for the 50,000 case, where the ORM write path costs minutes of
    wall clock on SQLite and would make the dispatch measurement a measurement
    of the disk. Every task still goes through the real queue, the real consumer
    set and the real scheduler; only the persistence is skipped, and the
    evidence labels that run.
    """

    def __init__(self) -> None:
        self.executed = 0

    async def execute(self, task, *, investigation_id: str) -> TaskOutcome:  # type: ignore[no-untyped-def]
        self.executed += 1
        return TaskOutcome(task=task, status=TaskStatus.COMPLETED, state=FindingState.UNKNOWN)


def peak_rss_mib() -> float:
    """Peak resident memory of this process so far, in MiB.

    ``ru_maxrss`` is a high-water mark for the whole process, so the baseline is
    taken before the run starts and the difference is reported as the delta. It
    costs nothing, which matters: allocation tracing (tracemalloc) slows an
    ORM-heavy run several-fold, so it is used only around planning and
    preparation, where the plan lives.
    """
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)


def relax_sqlite(database: Database) -> None:
    """Make the throwaway stress database cheap to commit to.

    Every task writes two short transactions, so with SQLite's default
    durability a 50,000-task run measures the filesystem's fsync latency rather
    than the engine. This database is a temporary file that is deleted when the
    run ends, so WAL with ``synchronous=OFF`` is safe here. The engine's
    transaction structure is unchanged: it still opens and commits the same two
    short transactions per task, and the same number of them is counted in the
    evidence.
    """

    @event.listens_for(database.engine.sync_engine, "connect")
    def _pragmas(dbapi_connection, _record) -> None:  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=OFF")
        cursor.close()


def count_rows(database_path: Path, investigation_id: str) -> dict[str, object]:
    """Task and finding rows as the database actually holds them."""
    connection = sqlite3.connect(database_path)
    try:
        statuses = connection.execute(
            "SELECT status, count(*) FROM engine_tasks WHERE investigation_id = ? GROUP BY status",
            (investigation_id,),
        ).fetchall()
        findings = connection.execute(
            "SELECT count(*) FROM findings WHERE investigation_id = ?", (investigation_id,)
        ).fetchone()[0]
        total = connection.execute(
            "SELECT count(*) FROM engine_tasks WHERE investigation_id = ?", (investigation_id,)
        ).fetchone()[0]
    finally:
        connection.close()
    return {
        "task_rows": total,
        "task_rows_by_status": {status: count for status, count in statuses},
        "finding_rows": findings,
    }


def measure_materialised_plan(target_count: int, source_count: int) -> dict[str, object]:
    """What the same plan costs when it is built as a list, for comparison."""
    rows = [
        SimpleNamespace(id=index + 1, kind="username", value=f"user{index}")
        for index in range(target_count)
    ]
    plan = plan_for(rows, make_sources(source_count))
    tracemalloc.start()
    try:
        baseline = tracemalloc.get_traced_memory()[0]
        tasks = list(plan)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return {
        "tasks": len(tasks),
        "peak_bytes": peak - baseline,
        "bytes_per_task": round((peak - baseline) / max(len(tasks), 1), 1),
    }


async def measure_run(
    *,
    combinations: int,
    target_count: int,
    source_count: int,
    batch_size: int,
    workdir: Path,
    cancel: bool = False,
    stub_persistence: bool = False,
) -> dict[str, object]:
    """One full lifecycle at one size, with peak memory spanning the whole run."""
    suffix = f"{combinations}-{batch_size}" + ("-cancel" if cancel else "")
    database_path = workdir / f"stress-{suffix}.db"
    database_url = f"sqlite+aiosqlite:///{database_path}"
    await upgrade_to_head(database_url)
    settings = make_settings(database_url, batch_size=batch_size)
    database = Database(database_url)
    relax_sqlite(database)
    transport = LoopbackTransport()
    manager = build_manager(transport)
    sources = make_sources(source_count)
    engine = InvestigationEngine(
        settings=settings,
        database=database,
        registry=SourceRegistry(sources=sources),
        request_manager=manager,
    )
    result: dict[str, object] = {
        "persistence": "stubbed" if stub_persistence else "real",
        "combinations": combinations,
        "targets": target_count,
        "sources": source_count,
        "batch_size": batch_size,
        "cancelled_run": cancel,
        "workload": {
            "preparation": "real: pending rows inserted in batches",
            "per_task_persistence": "stubbed" if stub_persistence else "real",
            "transport": "loopback stub (no socket, no network)",
            "real_worker_execute": not stub_persistence,
            "tasks_reach_terminal_state": not stub_persistence,
        },
    }
    try:
        await engine.start()
        if stub_persistence:
            engine._worker = lambda: StubWorker()  # type: ignore[method-assign]
        async with database.transaction() as session:
            investigation = await InvestigationRepository(session).create(
                [
                    TargetSpec(kind=TargetKind.USERNAME, value=f"user{index}")
                    for index in range(target_count)
                ]
            )
            investigation_id = investigation.id

        baseline_rss = peak_rss_mib()
        tracemalloc.start()
        started = time.perf_counter()
        initial = await engine.submit(investigation_id)
        prepared_at = time.perf_counter()
        _current, plan_peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        if cancel:
            await asyncio.sleep(CANCEL_AFTER_SECONDS)
            final = await engine.cancel(investigation_id)
        else:
            final = await engine.wait(investigation_id, timeout=RUN_TIMEOUT)
        finished = time.perf_counter()
        peak = peak_rss_mib()

        scheduler_stats = engine.last_scheduler_stats or {}
        prepare_stats = engine.last_prepare_stats or {}
        result.update(
            {
                "reported_total_tasks": initial.total_tasks,
                "plan_seconds": round(prepared_at - started, 3),
                "total_seconds": round(finished - started, 3),
                "preparation": prepare_stats,
                "scheduling": scheduler_stats,
                "plan_prepare_peak_mib": round(plan_peak / (1024 * 1024), 2),
                "peak_rss_mib": peak,
                "peak_rss_delta_mib": round(peak - baseline_rss, 2),
                "final_status": final.status,
                "progress": {
                    "completed": final.completed_tasks,
                    "failed": final.failed_tasks,
                    "cancelled": final.cancelled_tasks,
                    "total": final.total_tasks,
                },
                "transport": {
                    "requests": transport.requests,
                    "max_in_flight": transport.max_in_flight,
                },
            }
        )
        await engine.shutdown()
        result.update(count_rows(database_path, investigation_id))
        statuses = result.get("task_rows_by_status") or {}
        terminal = sum(
            int(statuses.get(status, 0))  # type: ignore[union-attr]
            for status in ("completed", "failed", "cancelled", "interrupted")
        )
        workload = result["workload"]
        assert isinstance(workload, dict)
        workload["terminal_rows"] = terminal
        workload["every_task_terminal"] = terminal == int(result.get("task_rows") or 0)
    finally:
        await manager.aclose()
        await database.dispose()
    return result


def print_row(label: str, row: dict[str, object]) -> None:
    """One line of the human-readable table."""
    preparation = row.get("preparation") or {}
    scheduling = row.get("scheduling") or {}
    statuses = row.get("task_rows_by_status") or {}
    print(
        f"{label:<26} plan={row.get('plan_seconds')!s:>7}s  "
        f"prepare={preparation.get('seconds', 0)!s:>7}s  "
        f"run={row.get('total_seconds')!s:>7}s  "
        f"peak-rss={row.get('peak_rss_mib')!s:>7} MiB (+{row.get('peak_rss_delta_mib')})  "
        f"plan+prep={row.get('plan_prepare_peak_mib')!s:>6} MiB  "
        f"queue={scheduling.get('max_queue_depth')!s:>3}  "
        f"consumers={scheduling.get('consumers')!s:>2}  "
        f"rows={row.get('task_rows')!s:>6} {statuses}"
    )


def row_key(row: dict[str, object]) -> str:
    """A stable name for one measured row, so a rerun replaces its own result."""
    return (
        f"{row.get('combinations')}-{row.get('batch_size')}-"
        f"{row.get('cancelled_run')}-{row.get('persistence')}"
    )


def merge_results(path: Path, results: dict[str, object]) -> dict[str, object]:
    """Merge this invocation into a results file instead of overwriting it.

    The three sizes are measured in separate invocations (a 50,000-task run does
    not belong in the same process as a 5,000-task one), and this keeps them in
    one file for the report.
    """
    existing: dict[str, object] = {}
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            existing = {}
    for key in ("cases", "batch_sweep", "cancellation"):
        incoming = results.get(key) or []
        if not incoming:
            continue
        rows = {row_key(row): row for row in existing.get(key, [])}  # type: ignore[union-attr]
        for row in incoming:  # type: ignore[union-attr]
            rows[row_key(row)] = row
        existing[key] = list(rows.values())
    if results.get("materialised"):
        existing["materialised"] = results["materialised"]
    return existing


async def main() -> int:
    parser = argparse.ArgumentParser(description="End-to-end engine stress (Phase 2.1.1).")
    parser.add_argument(
        "--json-out", type=Path, default=None, help="merge the raw results into this file"
    )
    parser.add_argument("--case", type=int, default=None, help="run only this lifecycle size")
    parser.add_argument("--batch-sweep", action="store_true", help="run only the batch-size comparison")
    parser.add_argument("--cancel", action="store_true", help="run only the cancellation cases")
    parser.add_argument(
        "--no-persist",
        action="store_true",
        help="stub the per-task write path; refused unless --case 50000, and labelled in the result",
    )
    parser.add_argument("--quiet-json", action="store_true", help="do not print the raw JSON")
    arguments = parser.parse_args()

    if arguments.no_persist and arguments.case != 50_000:
        parser.error(
            "--no-persist is only for the 50,000 dispatch-only case; every other size runs "
            "the full lifecycle with real persistence"
        )

    selected = arguments.case is not None or arguments.batch_sweep or arguments.cancel
    lifecycle = [] if selected else list(CASES)
    if arguments.case is not None:
        lifecycle = [case for case in CASES if case[0] == arguments.case]
        if not lifecycle:
            parser.error(f"--case must be one of {[case[0] for case in CASES]}")

    results: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="trace-stress-") as directory:
        workdir = Path(directory)

        if lifecycle:
            print("== end-to-end lifecycle ==")
            results["cases"] = []
            results["materialised"] = []
            for combinations, target_count, source_count in lifecycle:
                materialised = measure_materialised_plan(target_count, source_count)
                materialised.update({"targets": target_count, "sources": source_count})
                results["materialised"].append(materialised)  # type: ignore[union-attr]
                row = await measure_run(
                    combinations=combinations,
                    target_count=target_count,
                    source_count=source_count,
                    batch_size=500,
                    workdir=workdir,
                    stub_persistence=arguments.no_persist,
                )
                row["materialised_plan"] = materialised
                results["cases"].append(row)  # type: ignore[union-attr]
                print_row(f"{combinations:,} combinations", row)

        if arguments.batch_sweep or not selected:
            print("\n== preparation batch size, 5,000 combinations ==")
            results["batch_sweep"] = []
            for combinations, target_count, source_count, batch_size in BATCH_SWEEP:
                row = await measure_run(
                    combinations=combinations,
                    target_count=target_count,
                    source_count=source_count,
                    batch_size=batch_size,
                    workdir=workdir,
                    stub_persistence=arguments.no_persist,
                )
                results["batch_sweep"].append(row)  # type: ignore[union-attr]
                print_row(f"batch={batch_size}", row)

        if arguments.cancel or not selected:
            print("\n== cancellation in the middle of a run ==")
            results["cancellation"] = []
            for combinations, target_count, source_count in CASES:
                row = await measure_run(
                    combinations=combinations,
                    target_count=target_count,
                    source_count=source_count,
                    batch_size=500,
                    workdir=workdir,
                    cancel=True,
                    stub_persistence=arguments.no_persist,
                )
                results["cancellation"].append(row)  # type: ignore[union-attr]
                print_row(f"{combinations:,} cancelled", row)

    payload = json.dumps(results, indent=2, default=str)
    if arguments.json_out is not None:
        merged = merge_results(arguments.json_out, results)
        arguments.json_out.write_text(json.dumps(merged, indent=2, default=str) + "\n", encoding="utf-8")
        print(f"\nraw results merged into {arguments.json_out}")
    if not arguments.quiet_json:
        print("\n== raw JSON ==")
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
