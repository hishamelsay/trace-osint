"""Lazy task planning and batched preparation (Phase 2.1.1).

The plan is a description, not a collection. These tests pin the three
properties the engine relies on - deterministic order, an exact total, and
re-iterability - and measure that walking a 50,000-task plan does not build it.
"""

from __future__ import annotations

import tracemalloc

import pytest

from app.engine.models import SourceSpec, TargetView
from app.engine.plan import TaskPlan, plan_for


def targets(count: int) -> tuple[TargetView, ...]:
    return tuple(
        TargetView(id=index + 1, kind="username", value=f"user{index}") for index in range(count)
    )


def sources(count: int) -> tuple[SourceSpec, ...]:
    return tuple(
        SourceSpec(
            name=f"src{index}",
            host=f"src{index}.example",
            url_template=f"https://src{index}.example/{{value}}",
            category="test",
        )
        for index in range(count)
    )


def test_the_length_is_the_product_and_builds_nothing() -> None:
    plan = TaskPlan(targets=targets(3), sources=sources(4))

    assert len(plan) == 12
    assert plan.total_tasks == 12
    assert bool(plan) is True


def test_iteration_is_target_major_and_deterministic() -> None:
    plan = TaskPlan(targets=targets(2), sources=sources(3))

    assert [(task.target.id, task.source.name, task.index) for task in plan] == [
        (1, "src0", 0),
        (1, "src1", 1),
        (1, "src2", 2),
        (2, "src0", 3),
        (2, "src1", 4),
        (2, "src2", 5),
    ]


def test_two_passes_over_one_plan_produce_the_same_sequence() -> None:
    """Preparation walks the plan, then execution walks it again."""
    plan = TaskPlan(targets=targets(4), sources=sources(3))

    first = [(task.index, task.key) for task in plan]
    second = [(task.index, task.key) for task in plan]

    assert first == second
    assert len(first) == 12


def test_batches_cover_the_plan_once_in_order() -> None:
    plan = TaskPlan(targets=targets(5), sources=sources(4))

    batches = list(plan.batches(6))

    assert [len(batch) for batch in batches] == [6, 6, 6, 2]
    assert [task.index for batch in batches for task in batch] == list(range(20))


def test_a_batch_size_below_one_is_rejected() -> None:
    plan = TaskPlan(targets=targets(1), sources=sources(1))

    with pytest.raises(ValueError):
        next(plan.batches(0))


def test_an_empty_plan_is_empty_in_every_direction() -> None:
    plan = TaskPlan(targets=(), sources=sources(3))

    assert len(plan) == 0
    assert plan.total_tasks == 0
    assert not plan
    assert list(plan) == []
    assert list(plan.batches(10)) == []
    assert plan.first_source is None


def test_plan_for_builds_from_stored_targets() -> None:
    class Row:
        id = 7
        kind = "username"
        value = "alice"

    plan = plan_for([Row()], sources(2))

    assert isinstance(plan, TaskPlan)
    assert len(plan) == 2
    assert [(task.target.id, task.target.value) for task in plan] == [
        (7, "alice"),
        (7, "alice"),
    ]


def test_plan_for_leaves_a_kind_no_source_can_answer_unplanned() -> None:
    """Phase 3.2.2: the default capability is a username probe, not everything."""

    class Row:
        id = 7
        kind = "email"
        value = "person@example.com"

    plan = plan_for([Row()], sources(2))

    assert isinstance(plan, TaskPlan)
    assert len(plan) == 0
    assert list(plan) == []
    assert plan.skipped_pairs == 2
    assert plan.unplannable_kinds == ("email",)


def test_fifty_thousand_tasks_are_not_materialised() -> None:
    """Walking 50,000 tasks allocates one task at a time and keeps none of them."""
    plan = TaskPlan(targets=targets(500), sources=sources(100))

    tracemalloc.start()
    try:
        baseline = tracemalloc.get_traced_memory()[0]
        walked = sum(1 for _ in plan)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()

    assert walked == 50_000
    # A materialised plan of the same size needs several megabytes; the lazy
    # plan never holds more than the batch a consumer asked for.
    assert peak - baseline < 1_000_000
