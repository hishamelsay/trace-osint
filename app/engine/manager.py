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
from typing import Any, Awaitable, Callable, Sequence
from urllib.parse import urlsplit

from sqlalchemy import func, select

from app.audit import record_run_cancelled, record_run_finished, record_run_started
from app.collectors.platforms import platform_by_name
from app.collectors.registry import platform_in_catalog
from app.collectors.registry import CollectorRegistry
from app.core.logging import get_logger
from app.core.states import InvestigationStatus, TargetKind
from app.db.models import UNATTRIBUTED_OPERATOR, Finding, Investigation
from app.db.repositories.audit import AuditRepository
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
from app.engine.session_health import warning_for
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
    #: Who asked for the run. Copied from the investigation, and written onto every
    #: audit entry the run produces.
    operator: str = UNATTRIBUTED_OPERATOR
    task: asyncio.Task | None = None
    done_published: bool = False
    settled: bool = False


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
        self._shutdown_guard = asyncio.Lock()
        self._transport_close_task: asyncio.Task[None] | None = None
        # The platform catalog is static, so one registry serves every run. It includes
        # the identifier sources: an email address is only ever handed to a platform that
        # declares it answers for email, and gravatar is enabled, so the engine needs it.
        self._collectors = CollectorRegistry.with_identifiers()
        self._started = False
        self._shutting_down = False
        self._shutdown_complete = False
        self._transport_closed = False
        self._completed_runs = 0
        self._recovery: RecoveryReport | None = None
        self._last_scheduler_stats: dict[str, object] | None = None
        #: The run-level warning of the last finished run, if it had one.
        self._last_warning: str | None = None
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
        self._shutdown_complete = False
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
                counts = await tasks.count_by_status(investigation.id)
                await investigations.set_status(investigation.id, InvestigationStatus.FAILED)
                await record_run_finished(
                    AuditRepository(session),
                    investigation_id=investigation.id,
                    outcome="failed",
                    total_tasks=sum(counts.values()),
                    completed_tasks=counts.get("completed", 0),
                    failed_tasks=counts.get("failed", 0),
                    interrupted_tasks=len(unfinished),
                    operator=investigation.operator,
                    cause=(
                        "The process stopped while the run was in flight; startup recovery "
                        f"closed it at schema revision {revision}."
                    ),
                )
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
        """Stop every active run, then close the transport.

        The policy is explicit, because a stop and a worker's write can otherwise
        overlap (docs/engine.md, decision U):

        1. the engine refuses new work from this point on;
        2. every run task is cancelled once;
        3. each run gets ``engine_shutdown_grace_seconds`` to stop, measured from
           one shared deadline so shutdown stays bounded;
        4. a run that stopped is persisted as cancelled, its counters are read
           back from the rows, it gets its one terminal event, and it leaves the
           registry;
        5. a run that did not stop is cancelled once more and given a second
           window. If it is still alive after that it is left running and
           registered: nothing is reconciled, its stream is not closed and no
           counters are published, because a worker may still be writing. Its
           rows stay unfinished, so the next startup recovery closes them as
           ``interrupted``;
        6. the HTTP manager is closed only when no run is left alive.

        Two callers can arrive at once - the application lifespan and an operator -
        so the policy runs under ``_shutdown_guard``: the second call waits for the
        first and then finds the shutdown complete, which is what keeps the
        transport from being closed twice. The flag and the registry snapshot are
        taken under ``_lock``, the same lock a submit holds while it registers a
        run, so a run cannot be registered between the two.
        """
        if self._shutdown_complete:
            return
        async with self._shutdown_guard:
            if self._shutdown_complete:
                return
            await self._stop_all_runs()

    async def _stop_all_runs(self) -> None:
        """One pass of the shutdown policy, serialised by ``_shutdown_guard``."""
        async with self._lock:
            self._shutting_down = True
            runs = list(self._runs.values())
        for run in runs:
            if run.task is not None and not run.task.done():
                run.task.cancel()
        grace = float(getattr(self._settings, "engine_shutdown_grace_seconds", 5.0))
        loop = asyncio.get_running_loop()
        stopped: list[_Run] = []
        deadline = loop.time() + grace
        for run in runs:
            if await self._wait_for_run(run, deadline=deadline):
                stopped.append(run)
        stuck = [run for run in runs if all(run is not done for done in stopped)]
        if stuck:
            logger.error(
                "runs were still active after the shutdown grace window; cancelling again",
                extra={
                    "investigation_ids": [run.investigation_id for run in stuck],
                    "grace_seconds": grace,
                },
            )
            for run in stuck:
                if run.task is not None and not run.task.done():
                    run.task.cancel()
            deadline = loop.time() + grace
            remaining: list[_Run] = []
            for run in stuck:
                if await self._wait_for_run(run, deadline=deadline):
                    stopped.append(run)
                else:
                    remaining.append(run)
            stuck = remaining
        for run in stopped:
            if not run.settled:
                # The run never recorded its own ending (it was cancelled before
                # it started), so shutdown records it.
                await self._stop_persisted(run.investigation_id, run.tracker)
                self._publish_done(run, run.tracker.finish("cancelled"))
            self._forget(run.investigation_id, run)
        for run in stuck:
            logger.error(
                "a run did not stop inside the shutdown window and was left active",
                extra={"investigation_id": run.investigation_id, "grace_seconds": grace},
            )
        if self._runs:
            logger.error(
                "the HTTP manager was left open because runs are still active",
                extra={"active_runs": len(self._runs)},
            )
        else:
            await self._release_transport_if_idle()
        self._started = False
        # A shutdown that left a run alive is not final: another call retries the
        # cleanup, and the run itself closes the lifecycle if it finishes first.
        self._shutdown_complete = not self._runs
        logger.info(
            "engine stopped",
            extra={
                "runs_cancelled": len(stopped),
                "runs_left_active": len(stuck),
                "completed_runs": self._completed_runs,
            },
        )

    async def _wait_for_run(self, run: _Run, *, deadline: float) -> bool:
        """Wait for a cancelled run to stop. True when it is over."""
        task = run.task
        if task is None or task.done():
            return True
        remaining = max(0.0, deadline - asyncio.get_running_loop().time())
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=remaining)
        except asyncio.TimeoutError:
            return False
        except asyncio.CancelledError:
            if task.done():
                return True
            raise
        except Exception:  # the run failed instead of stopping, so it is over
            return True
        return True

    def _forget(self, investigation_id: str, run: _Run) -> None:
        """Drop a run from the registry, without evicting a newer one."""
        if self._runs.get(investigation_id) is run:
            self._runs.pop(investigation_id, None)

    def _start_transport_release(self) -> asyncio.Task[None] | None:
        """Start the shared close task if shutdown needs one; return it.

        The close is single-entry. Both callers used to test ``_transport_closed``
        and then await ``aclose()``, so both could pass the test before either set
        the flag, and shutdown cancelling the run that was already closing could
        abort the close half-way and leave it to be done again. The close is now
        one shared task: the first caller creates it, every caller awaits it behind
        ``asyncio.shield`` so a cancellation cannot abort the close or skip the
        flags, and the flags are set by the task that actually closed. A close that
        fails clears the task and leaves the flags unset, so the next
        ``shutdown()`` retries it.

        This half is synchronous on purpose. A run that is being cancelled has to
        be able to start the close without awaiting it: awaiting it from a cancelled
        task parks that task on work nobody else is cancelling, which is how a
        failing test used to hang the runner. There is no ``await`` between the
        ``None`` test and the assignment, so the single-threaded loop cannot
        interleave two creators and no lock is needed.
        """
        if (
            not self._shutting_down
            or self._runs
            or self._transport_closed
            or self._requests is None
        ):
            return None
        task = self._transport_close_task
        if task is None:
            task = asyncio.create_task(
                self._close_transport(), name="trace-transport-close"
            )
            self._transport_close_task = task
            # Nobody may be left to await a failed close (the run that started it
            # can be cancelled), so its exception is retrieved here as well as by
            # whoever awaits the shield.
            task.add_done_callback(
                lambda finished: finished.cancelled() or finished.exception()
            )
        return task

    async def _release_transport_if_idle(self) -> None:
        """Close the HTTP manager once shutdown has run and nothing uses it.

        Two callers reach this: ``shutdown()`` after its wait, and the run that
        was left alive and finishes later. The second one is why a partially shut
        down engine is not a permanent leak: the last run to end closes the
        transport, and a second ``shutdown()`` would do the same if nobody else
        did.
        """
        task = self._start_transport_release()
        if task is not None:
            await asyncio.shield(task)

    async def _close_transport(self) -> None:
        """Close the HTTP manager, or leave the engine able to retry the close."""
        assert self._requests is not None  # checked by the caller
        try:
            await self._requests.aclose()
        except BaseException:
            # A close that failed or was interrupted is not a closed transport:
            # forget the shared task so a later caller starts a new one.
            self._transport_close_task = None
            raise
        self._transport_closed = True
        self._shutdown_complete = True
        logger.info(
            "engine transport closed",
            extra={"reason": "no run is left alive after shutdown"},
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
        """Live progress when a run is active, otherwise the persisted state.

        When a reconciliation failed, the in-memory counters are not known to
        match the rows, so the answer is rebuilt from the database instead of
        presenting numbers nobody verified.
        """
        run = self._runs.get(investigation_id)
        if run is not None and run.task is not None and not run.task.done():
            if not run.tracker.reconciled:
                logger.warning(
                    "live counters are not reconciled with the task rows; serving the persisted state",
                    extra={
                        "investigation_id": investigation_id,
                        "reason": run.tracker.unreconciled_reason,
                    },
                )
                return await self._persisted_progress(investigation_id)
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
            # The fast check above is outside the lock, so a shutdown that started
            # while this call was waiting is re-checked here: registering a run
            # after shutdown took its snapshot would leave it active and uncancelled.
            if self._shutting_down:
                raise EngineShutdown("the engine is shutting down")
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
            else:
                # Each run starts with no host under a Retry-After deadline. The limiter
                # outlives a run, and a deferral one scan met was holding up the next
                # one minutes later, with its tasks waiting and nothing recorded.
                self._requests.limiter.reset()
            plan = self._plan(investigation, registry)
            self._last_prepare_stats = await self._prepare_plan(investigation_id, plan)
            tracker = ProgressTracker(
                investigation_id=investigation_id,
                total_tasks=len(plan),
                skipped_pairs=plan.skipped_pairs,
                not_asked_targets=len(plan.unplannable_targets),
            )
            run = _Run(
                investigation_id=investigation_id,
                tracker=tracker,
                operator=investigation.operator,
            )
            # The start entry, with the plan it describes, is written here, in the
            # same transaction that moves the run to running, and before the run is
            # registered or its task exists. A cancel therefore cannot get in front
            # of it: there is nothing to cancel until this has committed. Written
            # later, inside the run coroutine, a cancel that landed first left the
            # log with no record of the plan at all, and the target the plan could
            # not ask about disappeared from every record.
            await self._set_status(
                investigation_id,
                InvestigationStatus.RUNNING,
                audit=lambda audit: record_run_started(
                    audit,
                    investigation_id=investigation_id,
                    total_tasks=len(plan),
                    operator=investigation.operator,
                    skipped_pairs=plan.skipped_pairs,
                    not_asked=[
                        (target.kind, target.value) for target in plan.unplannable_targets
                    ],
                    skipped=plan.skipped,
                ),
            )
            self._runs[investigation_id] = run
            # The task is created under the lock as well: a shutdown that takes its
            # snapshot after the registry write must not see a run it cannot cancel.
            run.task = asyncio.create_task(
                self._execute(run, plan), name=f"trace-run-{investigation_id}"
            )
        logger.info(
            "investigation run submitted",
            extra={
                "investigation_id": investigation_id,
                "tasks": len(plan),
                "sources": len(registry),
                "skipped_pairs": plan.skipped_pairs,
                "unplannable_kinds": list(plan.unplannable_kinds),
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
        self._forget(investigation_id, run)
        tracker = run.tracker
        snapshot = tracker.snapshot()
        if snapshot.completed_tasks != snapshot.total_tasks or not tracker.reconciled:
            # The run stopped without reconciling (it had already finished, or it
            # was cancelled before it started). The persisted rows are the
            # record, so take the numbers from them.
            await self._stop_persisted(investigation_id, tracker)
        snapshot = tracker.finish("cancelled")
        self._publish_done(run, snapshot)
        logger.info("investigation run cancelled", extra={"investigation_id": investigation_id})
        return snapshot

    # ------------------------------------------------------------------ internals
    async def _execute(self, run: _Run, plan: TaskPlan) -> None:
        """Run every task of one investigation and persist the final status."""
        investigation_id = run.investigation_id
        tracker = run.tracker
        final = "failed"
        self._last_warning = None
        try:
            self._publish(investigation_id, tracker.started(plan.first_source or "engine"))
            worker = self._worker()
            announced: dict[str, str | None] = {"warning": None}

            def on_progress(snapshot: ProgressSnapshot) -> None:
                """Publish progress, and the run-level warning while it still matters.

                A systematic failure is only actionable while the run is going, so the
                warning is judged on the outcomes that have landed rather than on the
                finished list. It is published as its own event once, and carried on
                every snapshot afterwards so a late subscriber still sees it.
                """
                warning = warning_for(scheduler.outcomes_so_far())
                snapshot.warning = warning
                self._publish(investigation_id, snapshot)
                if warning and warning != announced["warning"]:
                    announced["warning"] = warning
                    self._bus.publish(
                        investigation_id, {"event": "warning", "data": {"warning": warning}}
                    )

            scheduler = TaskScheduler(
                worker=worker,
                concurrency=int(getattr(self._settings, "max_concurrent_requests", 1)),
                queue_size=int(getattr(self._settings, "task_queue_size", 64)),
                on_progress=on_progress,
                # The outcomes are kept so the run can be warned about as a whole:
                # one error class covering an unusual share of them is a property of
                # the run, not of the targets.
                collect_outcomes=True,
            )
            outcomes = await scheduler.run(
                investigation_id=investigation_id,
                tasks=plan,
                tracker=tracker,
                operator=run.operator,
            )
            # One error class covering an unusual share of the unanswered checks is
            # a property of the run, not of the targets. The warning is written to
            # the run's own audit entry, where a reader who skims the log will see it.
            self._last_warning = warning_for(outcomes)
            stats = scheduler.stats
            if stats is not None:
                self._last_scheduler_stats = stats.to_dict()
            if stats is None or stats.tasks_total == 0 or stats.successful > 0:
                final = "completed"
            counts = tracker.snapshot()
            await self._set_status(
                investigation_id,
                InvestigationStatus(final),
                audit=lambda audit: record_run_finished(
                    audit,
                    investigation_id=investigation_id,
                    outcome=final,
                    total_tasks=counts.total_tasks,
                    completed_tasks=counts.completed_tasks,
                    failed_tasks=counts.failed_tasks,
                    interrupted_tasks=counts.interrupted_tasks,
                    operator=run.operator,
                    warning=self._last_warning,
                ),
            )
        except asyncio.CancelledError:
            final = "cancelled"
            # Persist the stop, then take the counters from the rows rather than
            # from memory: a task can be persisted just before the coroutine is
            # cancelled, and it must not then be counted as cancelled as well.
            await self._stop_persisted(investigation_id, tracker)
            await self._audit_cancellation(investigation_id, tracker.snapshot(), run.operator)
            raise
        except Exception:
            final = "failed"
            logger.exception("investigation run failed", extra={"investigation_id": investigation_id})
            counts = tracker.snapshot()
            with suppress(Exception):
                await self._set_status(
                    investigation_id,
                    InvestigationStatus.FAILED,
                    audit=lambda audit: record_run_finished(
                        audit,
                        investigation_id=investigation_id,
                        outcome="failed",
                        total_tasks=counts.total_tasks,
                        completed_tasks=counts.completed_tasks,
                        failed_tasks=counts.failed_tasks,
                        interrupted_tasks=counts.interrupted_tasks,
                        operator=run.operator,
                        cause="The run raised an error before its plan was answered.",
                    ),
                )
        finally:
            try:
                snapshot = tracker.finish(final)
                self._publish_done(run, snapshot)
            finally:
                # The registry, the counter and the transport release are what make
                # the engine consistent after a run; nothing above may skip them.
                run.settled = True
                self._completed_runs += 1
                self._forget(investigation_id, run)
                try:
                    current = asyncio.current_task()
                    if current is not None and current.cancelling():
                        # This run is being cancelled, so shutdown (or whoever
                        # cancelled it) is on the way to the same release. Start the
                        # shared close and do not park here: a cancelled task that
                        # awaits work nobody else is cancelling never finishes
                        # cancelling, which is how a failing test hung the runner.
                        # The engine holds the only strong reference to the close
                        # task, so it still runs to completion and sets the flags.
                        self._start_transport_release()
                    else:
                        await self._release_transport_if_idle()
                except Exception:
                    logger.exception(
                        "the transport could not be closed after the last run stopped; "
                        "a later shutdown retries it",
                        extra={"investigation_id": investigation_id},
                    )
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
        settings = self._settings
        # One ceiling per task: the permit wait, the request, and five seconds of slack
        # for the parts neither of them owns. Read from the same settings the request
        # manager uses, so the two bounds cannot drift apart.
        deadline = (
            float(getattr(settings, "host_permit_timeout_seconds", 20.0))
            + float(getattr(settings, "request_timeout_seconds", 8.0))
            + 5.0
        )
        return SourceWorker(
            request_manager=self._requests,
            database=self._database,
            collectors=self._collectors,
            task_deadline_seconds=deadline,
        )

    def _publish(self, investigation_id: str, snapshot: ProgressSnapshot) -> None:
        """Push a progress snapshot to every subscriber."""
        self._bus.publish(investigation_id, {"event": "progress", "data": snapshot.to_dict()})

    def _publish_done(self, run: _Run, snapshot: ProgressSnapshot) -> None:
        """Send the terminal event once per run, then end the stream.

        A stop can be reached from two directions - the run's own ``finally`` and
        the caller that cancelled it - so the run remembers that its terminal
        event went out. One run publishes exactly one ``done``.

        The event is best effort and the stream close is not: a subscriber that
        cannot be handed the event is still owed an ending, and a failed fan-out
        must not travel back into the bookkeeping that settles the run.
        """
        if run.done_published:
            return
        run.done_published = True
        try:
            self._bus.publish(run.investigation_id, {"event": "done", "data": snapshot.to_dict()})
        except Exception:
            logger.exception(
                "could not publish the terminal event; the stream is closed anyway",
                extra={"investigation_id": run.investigation_id},
            )
        finally:
            self._bus.close(run.investigation_id)

    def _plan(self, investigation: Investigation, registry: SourceRegistry) -> TaskPlan:
        """Every (target, source) pair for one investigation, described lazily.

        An investigation that named its sources is planned over exactly those;
        one that named none keeps the historical behaviour of covering every
        source the engine can contact. The selection is applied here, at plan
        time, so a run can never contact a source it did not ask for.

        A pair is planned only when the source can answer for the target's kind.
        The alternative - sending an email address or a phone number to a source
        that only knows how to look up a username - discloses the target to that
        platform and records a transport status that says nothing about it, so
        the pair is left out and ``len(plan)`` reports the work that will happen.
        """
        sources = tuple(registry)
        selected = investigation.selected_sources
        if selected is not None:
            wanted = {name.casefold() for name in selected}
            sources = tuple(spec for spec in sources if spec.name.casefold() in wanted)
        return TaskPlan(
            targets=tuple(
                TargetView(id=target.id, kind=target.kind, value=target.value)
                for target in investigation.targets
            ),
            sources=sources,
            kind_support=self._can_answer,
        )

    def _can_answer(self, source: SourceSpec, kind: str) -> bool:
        """Whether this source can produce an answer for a target of this kind.

        The collector registry owns the answer: a platform declares the kinds it
        can check. A source with no collector keeps the engine's built-in
        capability, which is a username probe and nothing else.
        """
        if self._collectors is None:
            return kind == TargetKind.USERNAME.value
        return self._collectors.supports_kind(source.name, kind)

    async def _load(self, investigation_id: str) -> Investigation:
        """Load one investigation with its targets."""
        async with self._database.transaction() as session:
            investigation = await InvestigationRepository(session).get(investigation_id)
        if investigation is None:
            raise InvestigationNotFound(f"no investigation {investigation_id}")
        return investigation

    async def _load_registry(self) -> SourceRegistry:
        """Build the approved-source registry from the stored sources.

        A source becomes contactable by having an enabled row; the engine has no
        built-in list of platforms, which is what keeps this phase free of
        external scanning.

        The URL the engine requests is the platform's API template, not the base
        URL on the row, for every platform the catalog knows. The row's base URL
        is a record of where the platform lives, kept so a finding can point at
        the page it came from; editing it does not move a request, and the row is
        not a way to retarget a reviewed platform at another host. Using the base URL as the template sent
        every check to the API root with ``?q=<handle>``, a URL no platform
        answers with an account record, so every collector correctly refused to
        read it and the product returned nothing but UNKNOWN outside the test
        suite. The catalog is the only place that knows the template, so it is
        read here by name. A source whose name is not in the catalog keeps its
        base URL and is checked exactly as the operator configured it.
        """
        async with self._database.transaction() as session:
            rows = await SourceRepository(session).list()
        specs: list[SourceSpec] = []
        for row in rows:
            if not row.enabled or not row.base_url:
                continue
            platform = platform_in_catalog(row.name)
            template = platform.api_template if platform is not None else row.base_url
            host = (urlsplit(template).hostname or "").lower()
            # A per-user subdomain template ("{value}.site.tld") is approved as the
            # site's own domain; the policy then accepts the rendered subdomain.
            while host.startswith(("{value}.", "%7bvalue%7d.")):
                host = host.split(".", 1)[1]
            if not host or "{" in host:
                continue
            specs.append(
                SourceSpec(
                    name=row.name,
                    host=host,
                    url_template=template,
                    category=row.category,
                    base_url=row.base_url,
                )
            )
        return SourceRegistry(sources=tuple(specs))

    async def _approved_hosts(self) -> frozenset[str]:
        """Hosts the engine may contact, for the startup log line."""
        registry = self._registry or await self._load_registry()
        return registry.hosts

    async def _set_status(
        self,
        investigation_id: str,
        status: InvestigationStatus,
        *,
        audit: Callable[[AuditRepository], Awaitable[object]] | None = None,
    ) -> None:
        """Persist a lifecycle transition in its own short transaction.

        When an audit writer is given, its entry is written in the same
        transaction as the transition: a reader never sees the status change
        without the record of it, and a failure rolls both back together.
        """
        async with self._database.transaction() as session:
            await InvestigationRepository(session).set_status(investigation_id, status)
            if audit is not None:
                await audit(AuditRepository(session))

    async def _audit_cancellation(
        self,
        investigation_id: str,
        snapshot: ProgressSnapshot,
        operator: str = UNATTRIBUTED_OPERATOR,
    ) -> None:
        """Record the stop, with the counters the rows were just reconciled to.

        The entry needs the final counts, which only exist once the stop is
        persisted, so it is written immediately after in its own transaction. A
        failure is logged loudly and never re-raised: the run is already
        stopping, and its own bookkeeping must not turn a cancellation into an
        error. The reconciliation is the record of the counts; this is the
        sentence a person reads.
        """
        try:
            async with self._database.transaction() as session:
                await record_run_cancelled(
                    AuditRepository(session),
                    investigation_id=investigation_id,
                    completed_tasks=snapshot.completed_tasks,
                    failed_tasks=snapshot.failed_tasks,
                    total_tasks=snapshot.total_tasks,
                    operator=operator,
                )
        except Exception:
            logger.exception(
                "the cancellation was not written to the audit log",
                extra={"investigation_id": investigation_id},
            )

    async def _stop_persisted(self, investigation_id: str, tracker: ProgressTracker) -> None:
        """Record a stop, then take the counters from the persisted rows."""
        await self._persist_cancellation(investigation_id)
        await self._reconcile_tracker(investigation_id, tracker)

    async def _reconcile_tracker(
        self, investigation_id: str, tracker: ProgressTracker
    ) -> bool:
        """Bring the live counters onto the persisted task rows.

        A failed read is logged with the investigation it belongs to and marks
        the tracker unreconciled, so no caller is told that memory and the rows
        agree when the read that would prove it failed.
        """
        try:
            async with self._database.transaction() as session:
                counts = await EngineTaskRepository(session).count_by_status(investigation_id)
        except Exception as exc:
            tracker.mark_unreconciled(reason=repr(exc))
            logger.exception(
                "progress reconciliation failed; the counters were not verified against the rows",
                extra={"investigation_id": investigation_id},
            )
            return False
        tracker.reconcile(counts)
        return True

    async def _persist_cancellation(self, investigation_id: str) -> None:
        """Persist the cancelled investigation and its unfinished tasks.

        Each write is attempted on its own and a failure is logged rather than
        swallowed: the caller carries on to the reconciliation, and the log says
        which half of the stop did not land.
        """
        try:
            await self._set_status(investigation_id, InvestigationStatus.CANCELLED)
        except Exception:
            logger.exception(
                "could not persist the cancelled investigation status",
                extra={"investigation_id": investigation_id},
            )
        try:
            async with self._database.transaction() as session:
                await EngineTaskRepository(session).cancel_unfinished(investigation_id)
        except Exception:
            logger.exception(
                "could not persist the cancelled task rows",
                extra={"investigation_id": investigation_id},
            )

    async def _persisted_progress(self, investigation_id: str) -> ProgressSnapshot:
        """Rebuild a snapshot from the database for a run that is not active."""
        async with self._database.transaction() as session:
            investigation = await InvestigationRepository(session).get(investigation_id)
            if investigation is None:
                raise InvestigationNotFound(f"no investigation {investigation_id}")
            counts = await EngineTaskRepository(session).count_by_status(investigation_id)
            started = await AuditRepository(session).latest_for_action(
                investigation_id, "investigation.run_started"
            )
            plan_note = dict(started.detail or {}) if started is not None else {}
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
            skipped_pairs=int(plan_note.get("skipped_pairs") or 0),
            not_asked_targets=len(plan_note.get("not_asked") or []),
            current_source=None,
            started_at=investigation.started_at,
        )
