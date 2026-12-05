"""The investigation engine: submit, run, cancel, report.

One engine instance lives on ``app.state`` for the life of the process. It owns
the run registry (one entry per investigation currently executing), the event
bus, the request manager and the worker. Everything it needs is injected, so a
test builds an engine against a temporary database and a local server without
patching a module global.

Rules the implementation follows:

* a run is a single ``asyncio.Task`` per investigation, so cancellation has one
  thing to stop and duplicate execution is impossible;
* the registry is guarded by a lock and cleared in ``finally``;
* database sessions are opened per persistence step, never across a request;
* a failing task cannot end another investigation's run, because each run has
  its own task and its own error handling.
"""

from __future__ import annotations

import asyncio
import time
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, Sequence
from urllib.parse import urlsplit

from sqlalchemy import func, select

from app.core.logging import get_logger
from app.core.states import InvestigationStatus
from app.db.models import Finding, Investigation
from app.db.repositories.engine_tasks import EngineTaskRepository
from app.db.repositories.findings import SourceRepository
from app.db.repositories.investigations import InvestigationRepository
from app.db.session import Database
from app.engine.events import EventBus, Subscription
from app.engine.exceptions import (
    EngineShutdown,
    InvestigationAlreadyRunning,
    InvestigationNotFound,
)
from app.engine.models import (
    ProgressSnapshot,
    SourceRegistry,
    SourceSpec,
    TargetView,
    TaskStatus,
)
from app.engine.plan import TaskPlan
from app.engine.progress import ProgressTracker
from app.engine.request_manager import HttpRequestManager, build_request_manager
from app.engine.scheduler import TaskScheduler
from app.engine.worker import SourceWorker

logger = get_logger(__name__)

TERMINAL_STATUSES = {
    InvestigationStatus.COMPLETED,
    InvestigationStatus.FAILED,
    InvestigationStatus.CANCELLED,
}


@dataclass(frozen=True, slots=True)
class RecoveryReport:
    """What one startup recovery pass found and changed."""

    schema_revision: str
    investigations_recovered: int = 0
    tasks_interrupted: int = 0
    findings_preserved: int = 0

    def to_dict(self) -> dict[str, object]:
        """JSON-ready view, used by the startup log line and the report."""
        return {
            "schema_revision": self.schema_revision,
            "investigations_recovered": self.investigations_recovered,
            "tasks_interrupted": self.tasks_interrupted,
            "findings_preserved": self.findings_preserved,
        }


@dataclass
class _Run:
    """One active run of one investigation."""

    investigation_id: str
    tracker: ProgressTracker
    task: asyncio.Task | None = None


class InvestigationEngine:
    """Execute investigation jobs with bounded concurrency and live progress."""

    def __init__(
        self,
        *,
        settings: Any,
        database: Database,
        registry: SourceRegistry | None = None,
        request_manager: HttpRequestManager | None = None,
        bus: EventBus | None = None,
    ) -> None:
        self._settings = settings
        self._database = database
        self._registry = registry
        self._requests = request_manager
        self._bus = bus or EventBus(
            queue_size=int(getattr(settings, "sse_queue_size", 64)),
            heartbeat_seconds=float(getattr(settings, "sse_heartbeat_seconds", 15.0)),
            max_subscribers=int(getattr(settings, "sse_max_subscribers", 8)),
        )
        self._runs: dict[str, _Run] = {}
        self._lock = asyncio.Lock()
        self._started = False
        self._shutting_down = False
        self._completed_runs = 0
        self._recovery: RecoveryReport | None = None
        self._last_scheduler_stats: dict[str, object] | None = None
        self._last_prepare_stats: dict[str, object] | None = None

    # ------------------------------------------------------------------ lifecycle
    async def start(self, *, schema_verified_revision: str | None = None) -> None:
        """Mark the engine ready, then recover runs a previous process abandoned.

        Recovery is only attempted once the database has been verified against
        the head revision this code ships: repairing rows through a schema the
        engine does not expect could write a state nobody can read back. The
        application passes the verified revision from its lifespan. A caller that
        passes nothing gets no recovery and a warning, never an unguarded repair.
        """
        self._started = True
        self._shutting_down = False
        if schema_verified_revision is None:
            logger.warning(
                "startup recovery skipped: the schema revision was not verified",
                extra={"reason": "no verified revision supplied by the caller"},
            )
            self._recovery = None
        else:
            self._recovery = await self.recover_interrupted(revision=schema_verified_revision)
        logger.info(
            "engine started",
            extra={
                "approved_hosts": len(await self._approved_hosts()),
                "recovery": self._recovery.to_dict() if self._recovery else None,
            },
        )

    @property
    def recovery(self) -> RecoveryReport | None:
        """The report of the last startup recovery, if one ran."""
        return self._recovery

    async def recover_interrupted(self, *, revision: str) -> RecoveryReport:
        """Close out investigations a previous process left marked as running.

        Only the bookkeeping is repaired: an unfinished task row becomes
        ``interrupted`` with an explicit reason, and its investigation becomes
        ``failed``. Completed task rows and every finding are left exactly as
        they were, and nothing is re-run, so a recovered investigation keeps the
        evidence it had and never repeats work that already finished.

        The pass is idempotent: it selects investigations that are still marked
        running and task rows that are still pending or running, so a second run
        against the same database finds nothing to do and changes nothing.
        """
        reason = (
            "interrupted: the process stopped while this task was in flight "
            f"(closed by startup recovery at schema revision {revision})"
        )
        recovered = 0
        interrupted = 0
        preserved = 0
        async with self._database.transaction() as session:
            investigations = InvestigationRepository(session)
            tasks = EngineTaskRepository(session)
            abandoned = await investigations.list_by_status(InvestigationStatus.RUNNING)
            for investigation in abandoned:
                unfinished = await tasks.list_unfinished(investigation.id)
                for row in unfinished:
                    await tasks.mark_interrupted(row, reason=reason)
                preserved += int(
                    await session.scalar(
                        select(func.count())
                        .select_from(Finding)
                        .where(Finding.investigation_id == investigation.id)
                    )
                    or 0
                )
                await investigations.set_status(investigation.id, InvestigationStatus.FAILED)
                recovered += 1
                interrupted += len(unfinished)
                logger.warning(
                    "recovered an interrupted investigation",
                    extra={
                        "investigation_id": investigation.id,
                        "tasks_interrupted": len(unfinished),
                        "schema_revision": revision,
                    },
                )
        report = RecoveryReport(
            schema_revision=revision,
            investigations_recovered=recovered,
            tasks_interrupted=interrupted,
            findings_preserved=preserved,
        )
        logger.info("startup recovery finished", extra=report.to_dict())
        return report

    async def shutdown(self) -> None:
        """Cancel every active run and close the transport.

        A run interrupted by shutdown is recorded as cancelled, with the tasks
        that never finished marked cancelled, so a later reader is not told the
        work completed.
        """
        self._shutting_down = True
        runs = list(self._runs.values())
        for run in runs:
            if run.task is not None and not run.task.done():
                run.task.cancel()
        grace = float(getattr(self._settings, "engine_shutdown_grace_seconds", 5.0))
        for run in runs:
            if run.task is None:
                continue
            with suppress(asyncio.CancelledError, Exception):
                await asyncio.wait_for(asyncio.shield(run.task), timeout=grace)
        for run in runs:
            await self._persist_cancellation(run.investigation_id)
            with suppress(Exception):
                await self._reconcile_tracker(run.investigation_id, run.tracker)
            run.tracker.finish("cancelled")
            self._bus.close(run.investigation_id)
        self._runs.clear()
        if self._requests is not None:
            await self._requests.aclose()
        self._started = False
        logger.info(
            "engine stopped",
            extra={"runs_cancelled": len(runs), "completed_runs": self._completed_runs},
        )

    # ------------------------------------------------------------------ queries
    @property
    def bus(self) -> EventBus:
        """The event bus in use."""
        return self._bus

    @property
    def active_runs(self) -> int:
        """How many investigations are running right now."""
        return len(self._runs)

    @property
    def completed_runs(self) -> int:
        """How many runs reached a terminal state since start."""
        return self._completed_runs

    @property
    def last_scheduler_stats(self) -> dict[str, object] | None:
        """Queue and consumer numbers of the most recent run."""
        return self._last_scheduler_stats

    @property
    def last_prepare_stats(self) -> dict[str, object] | None:
        """Batching numbers of the most recent plan preparation."""
        return self._last_prepare_stats

    def is_running(self, investigation_id: str) -> bool:
        """Whether this investigation has an active run."""
        run = self._runs.get(investigation_id)
        return run is not None and run.task is not None and not run.task.done()

    async def progress(self, investigation_id: str) -> ProgressSnapshot:
        """Live progress when a run is active, otherwise the persisted state."""
        run = self._runs.get(investigation_id)
        if run is not None and run.task is not None and not run.task.done():
            return run.tracker.snapshot()
        return await self._persisted_progress(investigation_id)

    async def subscribe(self, investigation_id: str) -> Subscription:
        """Attach an event subscriber, starting from the current state.

        When no run is active - the investigation is finished, or was never
        started - the stream delivers the snapshot and ends, so a client cannot
        wait forever on a run that will never publish again.
        """
        snapshot = await self.progress(investigation_id)
        subscription = self._bus.subscribe(investigation_id, initial=snapshot.to_dict())
        if not self.is_running(investigation_id):
            subscription._push({"event": "done", "data": snapshot.to_dict()})
            subscription.close()
        return subscription

    async def wait(self, investigation_id: str, *, timeout: float | None = None) -> ProgressSnapshot:
        """Wait for the active run of an investigation to finish."""
        run = self._runs.get(investigation_id)
        if run is None or run.task is None:
            return await self.progress(investigation_id)
        if timeout is None:
            await asyncio.shield(run.task)
        else:
            await asyncio.wait_for(asyncio.shield(run.task), timeout=timeout)
        return run.tracker.snapshot()

    # ------------------------------------------------------------------ commands
    async def submit(self, investigation_id: str) -> ProgressSnapshot:
        """Start a run for one investigation and return its initial progress."""
        if self._shutting_down:
            raise EngineShutdown("the engine is shutting down")
        async with self._lock:
            if self.is_running(investigation_id):
                raise InvestigationAlreadyRunning(
                    f"investigation {investigation_id} is already running"
                )
            investigation = await self._load(investigation_id)
            if investigation.status == InvestigationStatus.RUNNING.value:
                raise InvestigationAlreadyRunning(
                    f"investigation {investigation_id} is already running"
                )
            registry = self._registry or await self._load_registry()
            if self._requests is None:
                self._requests = build_request_manager(
                    settings=self._settings, registry_hosts=registry.hosts
                )
            plan = self._plan(investigation, registry)
            self._last_prepare_stats = await self._prepare_plan(investigation_id, plan)
            tracker = ProgressTracker(investigation_id=investigation_id, total_tasks=len(plan))
            run = _Run(investigation_id=investigation_id, tracker=tracker)
            self._runs[investigation_id] = run
        run.task = asyncio.create_task(
            self._execute(investigation_id, plan, tracker), name=f"trace-run-{investigation_id}"
        )
        logger.info(
            "investigation run submitted",
            extra={
                "investigation_id": investigation_id,
                "tasks": len(plan),
                "sources": len(registry),
            },
        )
        return tracker.snapshot()

    async def cancel(self, investigation_id: str) -> ProgressSnapshot:
        """Cancel an active run and persist the cancelled state."""
        async with self._lock:
            run = self._runs.get(investigation_id)
        if run is None or run.task is None or run.task.done():
            return await self._persisted_progress(investigation_id)
        run.task.cancel()
        with suppress(asyncio.CancelledError):
            await run.task
        async with self._lock:
            self._runs.pop(investigation_id, None)
        tracker = run.tracker
        snapshot = tracker.snapshot()
        if snapshot.completed_tasks != snapshot.total_tasks:
            # The run stopped without reconciling (it had already finished, or it
            # was cancelled before it started). The persisted rows are the
            # record, so take the numbers from them.
            with suppress(Exception):
                await self._persist_cancellation(investigation_id)
                await self._reconcile_tracker(investigation_id, tracker)
        snapshot = tracker.finish("cancelled")
        self._publish_done(investigation_id, snapshot)
        logger.info("investigation run cancelled", extra={"investigation_id": investigation_id})
        return snapshot

    # ------------------------------------------------------------------ internals
    async def _execute(
        self, investigation_id: str, plan: TaskPlan, tracker: ProgressTracker
    ) -> None:
        """Run every task of one investigation and persist the final status."""
        final = "failed"
        try:
            await self._set_status(investigation_id, InvestigationStatus.RUNNING)
            self._publish(investigation_id, tracker.started(plan.first_source or "engine"))
            worker = self._worker()
            scheduler = TaskScheduler(
                worker=worker,
                concurrency=int(getattr(self._settings, "max_concurrent_requests", 1)),
                queue_size=int(getattr(self._settings, "task_queue_size", 64)),
                on_progress=lambda snapshot: self._publish(investigation_id, snapshot),
            )
            await scheduler.run(investigation_id=investigation_id, tasks=plan, tracker=tracker)
            stats = scheduler.stats
            if stats is not None:
                self._last_scheduler_stats = stats.to_dict()
            if stats is None or stats.tasks_total == 0 or stats.successful > 0:
                final = "completed"
            await self._set_status(investigation_id, InvestigationStatus(final))
        except asyncio.CancelledError:
            final = "cancelled"
            # Persist the stop, then take the counters from the rows rather than
            # from memory: a task can be persisted just before the coroutine is
            # cancelled, and it must not then be counted as cancelled as well.
            with suppress(Exception):
                await self._persist_cancellation(investigation_id)
                await self._reconcile_tracker(investigation_id, tracker)
            raise
        except Exception:
            final = "failed"
            logger.exception("investigation run failed", extra={"investigation_id": investigation_id})
            with suppress(Exception):
                await self._set_status(investigation_id, InvestigationStatus.FAILED)
        finally:
            snapshot = tracker.finish(final)
            self._publish_done(investigation_id, snapshot)
            self._completed_runs += 1
            async with self._lock:
                self._runs.pop(investigation_id, None)
            logger.info(
                "investigation run finished",
                extra={
                    "investigation_id": investigation_id,
                    "status": final,
                    "tasks": tracker.snapshot().total_tasks,
                    "successful": tracker.snapshot().successful_tasks,
                    "failed": tracker.snapshot().failed_tasks,
                },
            )

    async def _prepare_plan(self, investigation_id: str, plan: TaskPlan) -> dict[str, object]:
        """Persist the source rows and the pending task rows in bounded batches.

        The plan is durable from the first moment - a run cancelled before its
        tasks start still leaves a record of what it intended to do - but it is
        written a batch at a time: one multi-row insert per short transaction,
        with no ORM object per task and no single transaction covering the whole
        plan. A batch that fails rolls back on its own; the batches already
        committed are valid pending rows, and re-preparing the plan inserts
        nothing because the unique constraint is honoured with ON CONFLICT DO
        NOTHING.
        """
        started = time.perf_counter()
        source_ids = await self._ensure_sources(plan.sources)
        batch_size = int(getattr(self._settings, "task_prepare_batch_size", 500))
        batches = 0
        inserted = 0
        if source_ids:
            for batch in plan.batches(batch_size):
                rows = [
                    {
                        "investigation_id": investigation_id,
                        "target_id": task.target.id,
                        "source_id": source_ids[task.source.name],
                        "status": TaskStatus.PENDING.value,
                        "attempts": 0,
                    }
                    for task in batch
                ]
                async with self._database.transaction() as session:
                    inserted += await EngineTaskRepository(session).insert_pending(
                        investigation_id, rows
                    )
                batches += 1
        return {
            "planned": len(plan),
            "batches": batches,
            "batch_size": batch_size,
            "rows_inserted": inserted,
            "seconds": round(time.perf_counter() - started, 3),
        }

    async def _ensure_sources(self, sources: Sequence[SourceSpec]) -> dict[str, int]:
        """Create the source rows once and return their identifiers.

        Sources are few - one row per registered platform - so they stay in one
        short transaction even when the plan has tens of thousands of tasks.
        """
        if not sources:
            return {}
        async with self._database.transaction() as session:
            repository = SourceRepository(session)
            ids: dict[str, int] = {}
            for spec in sources:
                row = await repository.get_or_create(
                    spec.name,
                    category=spec.category,
                    base_url=spec.base_url or spec.url_template,
                )
                ids[spec.name] = row.id
            return ids

    def _worker(self) -> SourceWorker:
        """The worker in use, created from the request manager."""
        if self._requests is None:
            raise EngineShutdown("no request manager is configured")
        return SourceWorker(request_manager=self._requests, database=self._database)

    def _publish(self, investigation_id: str, snapshot: ProgressSnapshot) -> None:
        """Push a progress snapshot to every subscriber."""
        self._bus.publish(investigation_id, {"event": "progress", "data": snapshot.to_dict()})

    def _publish_done(self, investigation_id: str, snapshot: ProgressSnapshot) -> None:
        """Send the terminal event, then end the stream."""
        self._bus.publish(investigation_id, {"event": "done", "data": snapshot.to_dict()})
        self._bus.close(investigation_id)

    def _plan(self, investigation: Investigation, registry: SourceRegistry) -> TaskPlan:
        """Every (target, source) pair for one investigation, described lazily."""
        return TaskPlan(
            targets=tuple(
                TargetView(id=target.id, kind=target.kind, value=target.value)
                for target in investigation.targets
            ),
            sources=tuple(registry),
        )

    async def _load(self, investigation_id: str) -> Investigation:
        """Load one investigation with its targets."""
        async with self._database.transaction() as session:
            investigation = await InvestigationRepository(session).get(investigation_id)
        if investigation is None:
            raise InvestigationNotFound(f"no investigation {investigation_id}")
        return investigation

    async def _load_registry(self) -> SourceRegistry:
        """Build the approved-source registry from the stored sources.

        A source becomes contactable only once an operator registers it with a
        base URL; the engine has no built-in list of platforms, which is what
        keeps this phase free of external scanning.
        """
        async with self._database.transaction() as session:
            rows = await SourceRepository(session).list()
        specs: list[SourceSpec] = []
        for row in rows:
            if not row.enabled or not row.base_url:
                continue
            host = (urlsplit(row.base_url).hostname or "").lower()
            if not host:
                continue
            specs.append(
                SourceSpec(
                    name=row.name,
                    host=host,
                    url_template=row.base_url,
                    category=row.category,
                    base_url=row.base_url,
                )
            )
        return SourceRegistry(sources=tuple(specs))

    async def _approved_hosts(self) -> frozenset[str]:
        """Hosts the engine may contact, for the startup log line."""
        registry = self._registry or await self._load_registry()
        return registry.hosts

    async def _set_status(self, investigation_id: str, status: InvestigationStatus) -> None:
        """Persist a lifecycle transition in its own short transaction."""
        async with self._database.transaction() as session:
            await InvestigationRepository(session).set_status(investigation_id, status)

    async def _reconcile_tracker(
        self, investigation_id: str, tracker: ProgressTracker
    ) -> None:
        """Bring the live counters onto the persisted task rows."""
        async with self._database.transaction() as session:
            counts = await EngineTaskRepository(session).count_by_status(investigation_id)
        tracker.reconcile(counts)

    async def _persist_cancellation(self, investigation_id: str) -> None:
        """Persist the cancelled investigation and its unfinished tasks."""
        with suppress(Exception):
            await self._set_status(investigation_id, InvestigationStatus.CANCELLED)
        with suppress(Exception):
            async with self._database.transaction() as session:
                await EngineTaskRepository(session).cancel_unfinished(investigation_id)

    async def _persisted_progress(self, investigation_id: str) -> ProgressSnapshot:
        """Rebuild a snapshot from the database for a run that is not active."""
        async with self._database.transaction() as session:
            investigation = await InvestigationRepository(session).get(investigation_id)
            if investigation is None:
                raise InvestigationNotFound(f"no investigation {investigation_id}")
            counts = await EngineTaskRepository(session).count_by_status(investigation_id)
        total = sum(counts.values())
        completed = sum(
            counts.get(status, 0)
            for status in ("completed", "failed", "cancelled", "interrupted")
        )
        return ProgressSnapshot(
            investigation_id=investigation_id,
            status=investigation.status,
            total_tasks=total,
            completed_tasks=completed,
            successful_tasks=counts.get("completed", 0),
            failed_tasks=counts.get("failed", 0),
            cancelled_tasks=counts.get("cancelled", 0),
            interrupted_tasks=counts.get("interrupted", 0),
            current_source=None,
            started_at=investigation.started_at,
        )
