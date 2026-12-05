"""Bounded dispatch of tasks for one investigation.

The scheduler creates a fixed number of consumer coroutines - never one task per
unit of work - and feeds them from an :class:`asyncio.Queue`. That bounds the
number of live coroutines no matter how many targets and sources an
investigation has, and it means cancellation has a small, known set of things to
stop. Concurrency itself is enforced by the controller inside the request
manager, so the queue depth and the request limits cannot disagree.
"""

from __future__ import annotations

import asyncio
from typing import Callable, Sequence

from app.core.logging import get_logger
from app.core.states import FindingState
from app.engine.exceptions import EngineError
from app.engine.models import ProgressSnapshot, TaskOutcome, TaskSpec, TaskStatus
from app.engine.progress import ProgressTracker
from app.engine.worker import SourceWorker

logger = get_logger(__name__)


class TaskScheduler:
    """Run a task list with a fixed number of consumers."""

    def __init__(
        self,
        *,
        worker: SourceWorker,
        concurrency: int,
        on_progress: Callable[[ProgressSnapshot], None] | None = None,
    ) -> None:
        if concurrency < 1:
            raise ValueError("concurrency must be at least 1")
        self._worker = worker
        self._concurrency = concurrency
        self._on_progress = on_progress

    def _emit(self, snapshot: ProgressSnapshot) -> None:
        if self._on_progress is not None:
            self._on_progress(snapshot)

    async def run(
        self,
        *,
        investigation_id: str,
        tasks: Sequence[TaskSpec],
        tracker: ProgressTracker,
    ) -> list[TaskOutcome]:
        """Execute every task, isolating each failure from the others."""
        queue: asyncio.Queue[TaskSpec] = asyncio.Queue()
        for task in tasks:
            queue.put_nowait(task)
        outcomes: list[TaskOutcome] = []

        async def consume() -> None:
            while True:
                try:
                    task = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                self._emit(tracker.started(task.source.name))
                try:
                    outcome = await self._worker.execute(task, investigation_id=investigation_id)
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
                outcomes.append(outcome)
                self._emit(tracker.finished(outcome))

        consumers = [
            asyncio.create_task(consume(), name=f"trace-task-{index}")
            for index in range(min(self._concurrency, max(1, len(tasks))))
        ]
        try:
            await asyncio.gather(*consumers)
        finally:
            for consumer in consumers:
                if not consumer.done():
                    consumer.cancel()
            await asyncio.gather(*consumers, return_exceptions=True)
        return outcomes
