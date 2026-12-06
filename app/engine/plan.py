"""The task plan: every (target, source) pair a source can actually answer for.

A plan is a description, not a collection. An investigation with 500 targets and
100 sources is 50,000 units of work, and materialising them as objects costs
memory proportional to the work before a single request is made. :class:`TaskPlan`
keeps only the small inputs - the targets, the approved sources, and the rule
that decides which pairs are possible - and produces each
:class:`~app.engine.models.TaskSpec` when a consumer asks for it.

Four properties are preserved deliberately, because the rest of the engine
depends on them:

* **Kind-aware.** A target has a kind (``username``, ``email``, ``phone``) and a
  source can only answer for the kinds it declares. A pair the source cannot
  answer for is not in the plan at all: sending it would URL-encode the target
  value into a profile request, disclose it to that platform, and come back with
  a transport status that says nothing about the target. The target would be
  leaked for no result. ``kind_support`` is injected, so the engine passes the
  collector registry's answer and a test can pass its own.
* **Deterministic order.** Iteration is targets in their stored order, sources in
  registry order, and ``index`` counting from zero over the tasks that exist. Two
  runs over the same investigation produce the same sequence in the same order.
* **A known total.** ``len(plan)`` is the number of tasks that will run, computed
  without building anything, so progress has a real denominator and the scheduler
  can size its consumer set before the first task.
* **Re-iterability.** The plan can be walked more than once - once to prepare the
  durable task rows in batches, once to execute them - without caching the pairs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterator, Mapping, Sequence

from app.core.states import TargetKind
from app.engine.models import SourceSpec, TargetView, TaskSpec

KindSupport = Callable[[SourceSpec, str], bool]
"""Whether one source can answer for one target kind."""

USERNAME_KIND = TargetKind.USERNAME.value


def username_only_support(source: SourceSpec, kind: str) -> bool:
    """The engine's built-in capability: it can check a username and nothing else.

    This is the default when no collector registry is available, and it is the
    fallback for a source that has no collector. A kind the engine has no probe
    for is left out of the plan rather than sent, because the request would
    disclose the value and could only return a transport status.
    """
    return kind == USERNAME_KIND


@dataclass(frozen=True, slots=True)
class TaskPlan:
    """A re-iterable, length-known plan of the (target, source) pairs that exist."""

    targets: tuple[TargetView, ...]
    sources: tuple[SourceSpec, ...]
    kind_support: KindSupport = username_only_support
    # How many sources can answer for each kind present in the targets. Computed
    # once at construction, so ``len`` stays exact without walking the sources on
    # every progress read.
    _sources_per_kind: Mapping[str, int] = field(
        init=False, repr=False, compare=False, default_factory=dict
    )
    _total: int = field(init=False, repr=False, compare=False, default=0)
    _first_source: str | None = field(init=False, repr=False, compare=False, default=None)

    def __post_init__(self) -> None:
        kinds = sorted({target.kind for target in self.targets})
        counts = {
            kind: sum(1 for source in self.sources if self.kind_support(source, kind))
            for kind in kinds
        }
        object.__setattr__(self, "_sources_per_kind", counts)
        object.__setattr__(self, "_total", sum(counts[target.kind] for target in self.targets))
        first = next((target for target in self.targets if counts[target.kind]), None)
        first_source: str | None = None
        if first is not None:
            first_source = next(
                (
                    source.name
                    for source in self.sources
                    if self.kind_support(source, first.kind)
                ),
                None,
            )
        object.__setattr__(self, "_first_source", first_source)

    def __len__(self) -> int:
        """How many tasks the plan contains, without building them."""
        return self._total

    def __iter__(self) -> Iterator[TaskSpec]:
        """Yield each possible pair in a deterministic order."""
        index = 0
        for target in self.targets:
            for source in self.sources:
                if not self.kind_support(source, target.kind):
                    continue
                yield TaskSpec(index=index, target=target, source=source)
                index += 1

    def __bool__(self) -> bool:
        """Whether the plan contains any work."""
        return self._total > 0

    @property
    def total_tasks(self) -> int:
        """The number of tasks, as progress reports it."""
        return self._total

    @property
    def first_source(self) -> str | None:
        """The source of the first task, for the initial progress event."""
        return self._first_source

    @property
    def skipped_pairs(self) -> int:
        """Pairs left out because the source cannot answer for the target kind."""
        return len(self.targets) * len(self.sources) - self._total

    @property
    def skipped(self) -> tuple[tuple[str, str], ...]:
        """The pairs left out, as (source name, target kind), so a report can name them."""
        out: list[tuple[str, str]] = []
        for target in self.targets:
            for source in self.sources:
                if not self.kind_support(source, target.kind):
                    out.append((str(getattr(source, "name", "")), str(target.kind)))
        return tuple(out)

    @property
    def unplannable_kinds(self) -> tuple[str, ...]:
        """Kinds in this plan that no approved source can answer for."""
        return tuple(
            sorted(kind for kind, count in self._sources_per_kind.items() if count == 0)
        )

    @property
    def unplannable_targets(self) -> tuple[TargetView, ...]:
        """Targets no approved source can check."""
        return tuple(
            target
            for target in self.targets
            if self._sources_per_kind.get(target.kind, 0) == 0
        )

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
    targets: Sequence[object],
    sources: Sequence[SourceSpec],
    *,
    kind_support: KindSupport = username_only_support,
) -> TaskPlan:
    """Build a plan from stored targets and the approved source registry."""
    views = tuple(
        TargetView(id=target.id, kind=target.kind, value=target.value)  # type: ignore[attr-defined]
        for target in targets
    )
    return TaskPlan(targets=views, sources=tuple(sources), kind_support=kind_support)
