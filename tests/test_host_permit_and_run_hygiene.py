"""A check that never gets its turn fails, instead of holding the run open.

A run stalled at 94% on the live host: eleven tasks sat in ``running`` with
``attempts: 0`` for minutes. Their host had a ``Retry-After`` deferral, and the wait
for that deferral had no ceiling, so nothing was ever sent, nothing was ever recorded,
and the run could not close. These tests pin the three answers:

* the wait for a turn is bounded, and the check is recorded as a permit timeout;
* the deferral does not survive into the next run;
* the permit timeout is a failed check, never an answer about an account.
"""

from __future__ import annotations

import time

import pytest

from app.collectors import UsernameCollector
from app.collectors.platforms import platform_by_name
from app.core.states import FindingState
from app.engine.concurrency import ConcurrencyController
from app.engine.network import NetworkPolicy
from app.engine.rate_limiter import HostRateLimiter
from app.engine.request_manager import HttpRequestManager
from app.engine.retry import RetryPolicy
from app.engine.timeout import Timeouts
from tests.collectors_shared import response
from tests.engine_support import FailingTransport

URL = "http://127.0.0.1/check"
HOST = "127.0.0.1"


def manager_for(
    *, limiter: HostRateLimiter, permit_wait: float = 0.2, transport=None
) -> HttpRequestManager:
    return HttpRequestManager(
        transport=transport or FailingTransport(RuntimeError("the request must not be sent")),
        policy=NetworkPolicy(allowed_hosts={HOST}, allow_loopback=True),
        retry_policy=RetryPolicy(max_attempts=0),
        limiter=limiter,
        controller=ConcurrencyController(
            max_concurrent_requests=2, per_host_max_concurrent=2
        ),
        timeouts=Timeouts(connect_seconds=1.0, total_seconds=1.0),
        max_bytes=4096,
        user_agent="test",
        permit_wait_seconds=permit_wait,
    )


async def test_a_deferred_host_ends_in_a_permit_timeout_instead_of_waiting_forever() -> None:
    limiter = HostRateLimiter()
    limiter.defer(HOST, 60.0)
    manager = manager_for(limiter=limiter)

    started = time.perf_counter()
    result = await manager.fetch(URL)
    elapsed = time.perf_counter() - started

    assert result.status is None
    assert result.error_type == "permit_timeout"
    assert "waited" in result.error
    assert elapsed < 5.0  # the ceiling, not the host's sixty seconds


async def test_the_permit_is_returned_when_the_wait_expires() -> None:
    limiter = HostRateLimiter()
    limiter.defer(HOST, 60.0)
    manager = manager_for(limiter=limiter)

    await manager.fetch(URL)

    # Nothing is left held: a later run on this manager still gets its turn.
    assert manager.controller.snapshot()["active"] == 0
    assert manager.controller.snapshot()["waiting"] == 0


def test_a_permit_timeout_is_a_failed_check_and_never_an_absence() -> None:
    result = response(
        status=None,
        error="waited 20s for a turn at example.test and was not sent",
        error_type="permit_timeout",
        attempts=1,
    )

    detection = UsernameCollector(platform_by_name("github")).interpret("alice", result)

    assert detection.state is FindingState.ERROR
    assert detection.state is not FindingState.NOT_FOUND
    assert detection.detail["error_class"] == "permit_timeout"
    assert "not sent" in detection.evidence
    assert "not a statement about whether the account exists" in detection.evidence


def test_resetting_the_limiter_drops_a_deferral_a_previous_run_met() -> None:
    limiter = HostRateLimiter()
    limiter.defer(HOST, 600.0)

    assert limiter.deferred_until(HOST) is not None
    limiter.reset()
    assert limiter.deferred_until(HOST) is None


async def test_a_reset_limiter_lets_the_next_run_through_at_once() -> None:
    limiter = HostRateLimiter()
    limiter.defer(HOST, 600.0)
    limiter.reset()

    started = time.perf_counter()
    await limiter.acquire(HOST)
    assert time.perf_counter() - started < 0.5


def test_the_engine_resets_the_limiter_before_each_run() -> None:
    """The manager outlives a run, so the reset has to be at the start of one."""
    import inspect

    from app.engine import manager as manager_module

    source = inspect.getsource(manager_module.InvestigationEngine.submit)

    assert "limiter.reset()" in source


def test_the_ceiling_comes_from_the_settings() -> None:
    from app.core.config import Settings

    assert Settings().host_permit_timeout_seconds == pytest.approx(20.0)
