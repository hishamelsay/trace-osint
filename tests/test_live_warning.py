"""The run-level warning while the run is still going.

An operator watching a run needs to see that something is systematically wrong
before it finishes, not in the report afterwards. These tests pin the mechanism
that makes that possible: the outcomes land one at a time, the warning is judged
on the ones that have landed, and every progress snapshot carries it.
"""

from __future__ import annotations

from app.engine.models import (
    FindingState,
    ProgressSnapshot,
    SourceSpec,
    TargetView,
    TaskOutcome,
    TaskSpec,
    TaskStatus,
)
from app.engine.progress import ProgressTracker
from app.engine.scheduler import TaskScheduler
from app.engine.session_health import MINIMUM_CHECKS, SAME_ERROR_SHARE, warning_for


class FailingWorker:
    """A worker whose checks all end in the same error class."""

    async def execute(
        self, task: TaskSpec, *, investigation_id: str, operator: str = "unattributed"
    ) -> TaskOutcome:
        return TaskOutcome(
            task=task,
            status=TaskStatus.FAILED,
            state=FindingState.ERROR,
            error="no response",
            error_class="transport_failure",
        )


def _tasks(count: int) -> list[TaskSpec]:
    source = SourceSpec(name="github", host="api.github.com", url_template="https://api.github.com/users/{value}")
    return [
        TaskSpec(index=index, target=TargetView(id=index + 1, kind="username", value=f"user{index}"), source=source)
        for index in range(count)
    ]


def test_a_snapshot_carries_the_warning_it_was_given() -> None:
    """The field is part of the snapshot, so the stream and the endpoint both carry it."""
    snapshot = ProgressSnapshot(investigation_id="inv", status="running", warning="something is wrong")

    assert snapshot.to_dict()["warning"] == "something is wrong"
    assert ProgressSnapshot(investigation_id="inv", status="running").to_dict()["warning"] is None


async def test_the_warning_is_judged_before_the_run_finishes() -> None:
    """Outcomes land one at a time, and the warning is computed on the ones that have."""
    seen: list[str | None] = []
    tasks = _tasks(6)
    scheduler: TaskScheduler

    def on_progress(snapshot: ProgressSnapshot) -> None:
        warning = warning_for(scheduler.outcomes_so_far())
        snapshot.warning = warning
        seen.append(warning)

    scheduler = TaskScheduler(  # type: ignore[arg-type]
        worker=FailingWorker(), concurrency=1, queue_size=4, on_progress=on_progress, collect_outcomes=True
    )
    tracker = ProgressTracker(investigation_id="inv", total_tasks=len(tasks))

    await scheduler.run(investigation_id="inv", tasks=tasks, tracker=tracker)

    assert len(scheduler.outcomes_so_far()) == len(tasks)
    # The warning has to appear while the run is incomplete, not only at its end:
    # at least one snapshot before the last one already carried it.
    warnings_before_the_end = [warning for warning in seen[:-1] if warning]
    assert warnings_before_the_end, seen


async def test_the_warning_does_not_fire_on_a_short_run() -> None:
    """A run with fewer checks than the minimum is not evidence of a pattern."""
    seen: list[str | None] = []
    tasks = _tasks(MINIMUM_CHECKS - 1)
    scheduler: TaskScheduler

    def on_progress(snapshot: ProgressSnapshot) -> None:
        snapshot.warning = warning_for(scheduler.outcomes_so_far())
        seen.append(snapshot.warning)

    scheduler = TaskScheduler(  # type: ignore[arg-type]
        worker=FailingWorker(), concurrency=1, queue_size=4, on_progress=on_progress, collect_outcomes=True
    )
    tracker = ProgressTracker(investigation_id="inv", total_tasks=len(tasks))

    await scheduler.run(investigation_id="inv", tasks=tasks, tracker=tracker)

    assert all(warning is None for warning in seen)


def test_the_thresholds_are_the_ones_the_warning_uses() -> None:
    """The share and the minimum are named constants, so a report can state them."""
    assert 0 < SAME_ERROR_SHARE < 1
    assert MINIMUM_CHECKS >= 2
