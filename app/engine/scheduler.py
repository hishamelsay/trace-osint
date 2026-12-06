"""Bounded dispatch of tasks for one investigation.

The scheduler is a producer/consumer pipeline with fixed ends:

* one producer walks the task list and pushes into a **bounded** queue, so a
  large investigation applies back-pressure instead of allocating one queue
  entry per target/source pair before anything runs;
* a fixed number of consumer coroutines (never one per unit of work) pull from
  the queue, so the number of live coroutines is known before the first request
  and does not grow with the size of the investigation.

Concurrency itself is still enforced by the controller inside the request
manager, so the queue depth and the request limits cannot disagree: the queue
bounds how much work is *waiting*, the controller bounds how much is *running*.

Cancellation has a small, closed set of things to stop: the producer and the
consumers. A producer blocked on a full queue is cancelled with them, so nothing
is left waiting on a queue nobody drains. Every task either produces exactly one
outcome or is counted exactly once as abandoned, and the two counts always add
up to the number of tasks.
"""

from __future__ import annotations

import asyncio
from contextlib import suppress
from dataclasses import dataclass
from typing import Callable, Iterable

from app.core.logging import get_logger
from app.core.states import FindingState
from app.db.models import UNATTRIBUTED_OPERATOR
from app.engine.exceptions import EngineError
from app.engine.models import ProgressSnapshot, TaskOutcome, TaskSpec, TaskStatus
from app.engine.progress import ProgressTracker
from app.engine.worker import SourceWorker

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class SchedulerStats:
    """What the scheduler actually did with one run."""

    tasks_total: int
    dispatched: int
    outcomes: int
    abandoned: int
    max_queue_depth: int
    queue_size: int
    consumers: int
    cancelled: bool
    successful: int = 0
    failed: int = 0

    def to_dict(self) -> dict[str, object]:
        """JSON-ready view, used by the stress evidence and the report."""
        return {
            "tasks_total": self.tasks_total,
            "dispatched": self.dispatched,
            "outcomes": self.outcomes,
            "abandoned": self.abandoned,
            "max_queue_depth": self.max_queue_depth,
            "queue_size": self.queue_size,
            "consumers": self.consumers,
            "cancelled": self.cancelled,
            "successful": self.successful,
            "failed": self.failed,
        }


class TaskScheduler:
    """Run a task list through a bounded queue and a fixed consumer set."""

    def __init__(
        self,
        *,
        worker: SourceWorker,
        concurrency: int,
        queue_size: int = 64,
        on_progress: Callable[[ProgressSnapshot], None] | None = None,
        collect_outcomes: bool = False,
    ) -> None:
        if concurrency < 1:
            raise ValueError("concurrency must be at least 1")
        if queue_size < 1:
            raise ValueError("queue_size must be at least 1")
        self._worker = worker
        self._concurrency = concurrency
        self._queue_size = queue_size
        self._on_progress = on_progress
        self._collect_outcomes = collect_outcomes
        #: Outcomes as they land, so a caller watching progress can judge the run
        #: while it is still running rather than only when it ends.
        self._outcomes: list[TaskOutcome] = []
        self._stats: SchedulerStats | None = None

    @property
    def collect_outcomes(self) -> bool:
        """Whether finished outcomes are kept, or only counted."""
        return self._collect_outcomes

    def outcomes_so_far(self) -> tuple[TaskOutcome, ...]:
        """The outcomes that have landed, in completion order.

        Read-only and live: a progress callback uses it to say what the run looks
        like now, which is what lets a systematic failure be visible while there is
        still time to stop it.
        """
        return tuple(self._outcomes)

    @property
    def queue_size(self) -> int:
        """The configured bound on queued work."""
        return self._queue_size

    @property
    def stats(self) -> SchedulerStats | None:
        """Statistics of the most recent run, or None before the first one."""
        return self._stats

    def _emit(self, snapshot: ProgressSnapshot) -> None:
        if self._on_progress is not None:
            self._on_progress(snapshot)

    async def run(
        self,
        *,
        investigation_id: str,
        tasks: Iterable[TaskSpec],
        tracker: ProgressTracker,
        operator: str = UNATTRIBUTED_OPERATOR,
    ) -> list[TaskOutcome]:
        """Execute every task, isolating each failure from the others.

        ``tasks`` must be re-iterable and must know its length: the plan is
        walked lazily by the producer, and the length is what sizes the consumer
        set and the denominator of progress. Outcomes are counted, not stored,
        unless the caller asks for them - keeping one object per task would put
        the whole run back in memory for a large investigation.
        """
        total = len(tasks)  # type: ignore[arg-type]
        if total == 0:
            self._stats = SchedulerStats(0, 0, 0, 0, 0, self._queue_size, 0, False)
            return []

        consumer_count = max(1, min(self._concurrency, total))
        bound = max(1, min(self._queue_size, total))
        queue: asyncio.Queue[TaskSpec | None] = asyncio.Queue(maxsize=bound)
        outcomes: list[TaskOutcome] = []
        self._outcomes = outcomes
        state = {"dispatched": 0, "depth": 0, "cancelled": False, "successful": 0, "failed": 0}

        def sample_depth() -> None:
            state["depth"] = max(state["depth"], queue.qsize())

        async def produce() -> None:
            for task in tasks:
                await queue.put(task)
                state["dispatched"] += 1
                sample_depth()
            for _ in range(consumer_count):
                await queue.put(None)

        async def consume() -> None:
            while True:
                task = await queue.get()
                try:
                    if task is None:
                        return
                    self._emit(tracker.started(task.source.name))
                    try:
                        outcome = await self._worker.execute(
                            task, investigation_id=investigation_id, operator=operator
                        )
                    except asyncio.CancelledError:
                        raise
                    except EngineError as exc:  # pragma: no cover - the worker classifies these
                        outcome = TaskOutcome(
                            task=task,
                            status=TaskStatus.FAILED,
                            state=FindingState.ERROR,
                            error=str(exc),
                        )
                    except Exception as exc:  # noqa: BLE001 - one task must not kill the run
                        logger.exception(
                            "task raised an unexpected error",
                            extra={"investigation_id": investigation_id, "task": task.key},
                        )
                        outcome = TaskOutcome(
                            task=task,
                            status=TaskStatus.FAILED,
                            state=FindingState.ERROR,
                            error=repr(exc),
                        )
                    if self._collect_outcomes:
                        outcomes.append(outcome)
                    if outcome.succeeded:
                        state["successful"] += 1
                    else:
                        state["failed"] += 1
                    self._emit(tracker.finished(outcome))
                finally:
                    queue.task_done()
                    sample_depth()

        producer = asyncio.create_task(produce(), name="trace-producer")
        consumers = [
            asyncio.create_task(consume(), name=f"trace-task-{index}")
            for index in range(consumer_count)
        ]
        jobs = [producer, *consumers]
        try:
            await asyncio.gather(*jobs)
        except asyncio.CancelledError:
            state["cancelled"] = True
            raise
        finally:
            for job in jobs:
                if not job.done():
                    job.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await asyncio.gather(*jobs, return_exceptions=True)
            self._stats = SchedulerStats(
                tasks_total=total,
                dispatched=state["dispatched"],
                outcomes=state["successful"] + state["failed"],
                abandoned=total - (state["successful"] + state["failed"]),
                max_queue_depth=state["depth"],
                queue_size=bound,
                consumers=consumer_count,
                cancelled=state["cancelled"],
                successful=state["successful"],
                failed=state["failed"],
            )
            logger.info("scheduler run finished", extra={"investigation_id": investigation_id, **self._stats.to_dict()})
        return outcomes
