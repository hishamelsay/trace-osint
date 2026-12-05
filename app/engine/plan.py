"""The task plan: every (target, source) pair, described lazily.

A plan is a description, not a collection. An investigation with 500 targets and
100 sources is 50,000 units of work, and materialising them as objects costs
memory proportional to the work before a single request is made. :class:`TaskPlan`
keeps only the two small inputs - the targets and the approved sources - and
produces each :class:`~app.engine.models.TaskSpec` when a consumer asks for it.

Three properties are preserved deliberately, because the rest of the engine
depends on them:

* **Deterministic order.** Iteration is the same nested loop the engine used
  when it built a list: targets in their stored order, sources in registry
  order, and ``index`` counting from zero. Two runs over the same investigation
  produce the same sequence in the same order.
* **A known total.** ``len(plan)`` is ``targets x sources``, computed without
  building anything, so progress has a real denominator and the scheduler can
  size its consumer set before the first task.
* **Re-iterability.** The plan can be walked more than once - once to prepare the
  durable task rows in batches, once to execute them - without caching the pairs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator, Sequence

from app.engine.models import SourceSpec, TargetView, TaskSpec


@dataclass(frozen=True, slots=True)
class TaskPlan:
    """A re-iterable, length-known plan of (target, source) pairs."""

    targets: tuple[TargetView, ...]
    sources: tuple[SourceSpec, ...]

    def __len__(self) -> int:
        """How many tasks the plan contains, without building them."""
        return len(self.targets) * len(self.sources)

    def __iter__(self) -> Iterator[TaskSpec]:
        """Yield each pair in a deterministic order."""
        index = 0
        for target in self.targets:
            for source in self.sources:
                yield TaskSpec(index=index, target=target, source=source)
                index += 1

    def __bool__(self) -> bool:
        """Whether the plan contains any work."""
        return len(self) > 0

    @property
    def total_tasks(self) -> int:
        """The number of tasks, as progress reports it."""
        return len(self)

    @property
    def first_source(self) -> str | None:
        """The source of the first task, for the initial progress event."""
        return self.sources[0].name if self.targets and self.sources else None

    def batches(self, size: int) -> Iterator[list[TaskSpec]]:
        """Yield the plan in lists of at most ``size`` tasks.

        Only one batch is alive at a time, which is what keeps database
        preparation bounded for a plan of any length.
        """
        if size < 1:
            raise ValueError("batch size must be at least 1")
        batch: list[TaskSpec] = []
        for task in self:
            batch.append(task)
            if len(batch) >= size:
                yield batch
                batch = []
        if batch:
            yield batch


def plan_for(
    targets: Sequence[object], sources: Sequence[SourceSpec]
) -> TaskPlan:
    """Build a plan from stored targets and the approved source registry."""
    views = tuple(
        TargetView(id=target.id, kind=target.kind, value=target.value)  # type: ignore[attr-defined]
        for target in targets
    )
    return TaskPlan(targets=views, sources=tuple(sources))
