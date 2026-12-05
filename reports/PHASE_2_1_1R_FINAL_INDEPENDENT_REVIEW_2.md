# Phase 2.1.1R - second final independent review

**Date:** 5 December 2026 (EET)
**Repository:** `/downloads/trace-osint`, branch `main`, HEAD `9352bd70137dbb1ce3b0778c7e0d7b0f8653c990`
**Subject:** the NR-01 / NR-02 correction pass, reviewed read-only.
**Decision:** **APPROVED_WITH_NON_BLOCKING_FINDINGS**

Nothing was modified, staged, committed, pushed, reset, rebased, checked out, cleaned, stashed, renamed or removed. The only file this review creates is this report.

---

## 1. Verdict in one paragraph

NR-01 is genuinely deterministic for the corrected code, but not for the reason twenty passing runs suggest: the test no longer depends on a race, because every wait is on a condition the code under test sets and every wait is bounded, and its `finally` settles every task it starts. The fixed `asyncio.sleep(0.12)` does not threaten that determinism - the test passes with the delay removed entirely, 10 runs of 10 - but it is load-bearing for something else, and the correction report does not say so: it is the only thing that makes the test detect the original double-close defect. Remove it and the pre-R-04 implementation passes (3 of 3). That is a wall-clock budget standing in for a condition, and under a stall of about 70 ms it can silently stop detecting the defect it exists to detect. It is a test-quality finding, not a product defect, and it is non-blocking. NR-02 is fixed at the mechanism level: the cancelled run starts the shared close and returns, the close stays strongly referenced, a failed close clears the task and leaves the flags unset, and the supported lifecycle retries it. One small observability regression comes with it: when the close is started by a cancelled run and no shutdown is left to await it, its failure is retrieved but never logged. R-04 still holds in every property the earlier work established.

---

## 2. Repository state as found

Verified directly, not taken from the correction report:

```
$ git rev-parse HEAD
9352bd70137dbb1ce3b0778c7e0d7b0f8653c990

$ git status --porcelain=v1 | awk '{print $1}' | sort | uniq -c
     28 ??
     11 M
     15 R

$ git diff HEAD --stat | tail -1
 26 files changed, 950 insertions(+), 117 deletions(-)

$ git diff --cached --stat | tail -1
 15 files changed, 0 insertions(+), 0 deletions(-)

$ git stash list
(empty)

$ git remote -v
(nothing)
```

The fifteen staged entries are `R100` renames from `phase211r-resolution-evidence/` into `phase211r-resolution-evidence/prior_bundle/`, unchanged. The eleven modified tracked files are `README.md`, `app/engine/events.py`, `app/engine/manager.py`, `docs/decisions.md`, `docs/engine.md`, `tests/test_engine_shutdown.py` and five evidence files from the earlier passes (`13_batch_rss.txt`, `build_manifest.py`, `data/cancellation.json`, `data/e2e_dispatch_only.json`, `data/e2e_full_lifecycle.json`). The 28 porcelain entries are the adversarial bundle (collapsed by git into one directory entry), the resolution bundle's individual files, the earlier reports and the correction report; this review is the 29th. No evidence artifact was regenerated in this pass; both manifests verify row for row (section 8).

The change under review is confined to two files: `app/engine/manager.py` and `tests/test_engine_shutdown.py`. I read both in full, plus `shutdown()`, `_stop_all_runs()`, `_wait_for_run()`, `submit()`, `cancel()`, `main.py`'s lifespan, and the previous review.

---

## 3. NR-01 - determinism

### 3.1 What the test does now

`tests/test_engine_shutdown.py`, line 960:

```python
async def test_a_run_and_a_shutdown_race_release_the_transport_once(
    env: SimpleNamespace,
) -> None:
    """One close when the run's finalization and shutdown both reach the release.

    The run is stopped by shutdown, so its own ``finally`` reaches the transport
    release while shutdown is still inside its grace windows. The close is held
    open until shutdown has cancelled the run a second time, which is the window
    in which the two callers used to close the transport twice: the second
    cancellation aborted the run's ``aclose()``, the flag was never set, and
    shutdown then closed the transport again.
    """
    env.settings = env.settings.model_copy(update={"engine_shutdown_grace_seconds": 0.05})
    engine = await make_engine(env, [source(env, "/never")])
    gate = asyncio.Event()
    entered = asyncio.Event()
    closed: list[str] = []
    original = engine._requests.aclose  # type: ignore[union-attr]

    async def gated_close() -> None:
        closed.append("close")
        entered.set()
        await gate.wait()
        await original()

    engine._requests.aclose = gated_close  # type: ignore[union-attr,method-assign]
    investigation_id = await make_investigation(env, ("alice",))
    await engine.submit(investigation_id)
    await wait_until_running(engine, investigation_id)
    run = engine._runs[investigation_id]

    shutdown = asyncio.create_task(engine.shutdown())
    try:
        # The run's own finalization is inside the close, and shutdown is waiting.
        # The wait is on the close itself, not on a budget of loop iterations: the
        # path runs a real database write first, so only the event bounds it.
        await asyncio.wait_for(entered.wait(), timeout=5)
        await asyncio.sleep(0.12)  # both grace windows of 0.05 s elapse

        gate.set()
        await asyncio.wait_for(shutdown, timeout=5)
        await asyncio.wait({run.task}, timeout=5)
    finally:
        # A failing assertion has to report, not park the runner: release the gate
        # and settle every task this test started, whatever happened above.
        gate.set()
        close_task = getattr(engine, "_transport_close_task", None)
        for pending in (shutdown, run.task, close_task):
            if pending is not None and not pending.done():
                pending.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await pending

    assert closed == ["close"], f"the transport was closed {len(closed)} times"
    assert engine._transport_closed is True
    assert engine._shutdown_complete is True
    assert engine.active_runs == 0
    assert run.settled is True
    assert await read_status(env, investigation_id) == InvestigationStatus.CANCELLED.value
    assert await counts_by_status(env, investigation_id) == {"cancelled": 1}
```

### 3.2 The synchronization guarantees, stated properly

Twenty passing runs are not the argument. The argument is that no step in the test depends on how the loop happens to be scheduled:

1. **The first wait is on the code under test.** `gated_close` sets `entered` before it blocks on the gate, so the test proceeds exactly when the transport close has actually started. It cannot be outrun by real I/O, which is what the previous `spin_until` budget of `asyncio.sleep(0)` yields was.
2. **That wait is bounded.** `asyncio.wait_for(entered.wait(), timeout=5)` converts "the close never started" into a loud failure after five seconds instead of an unbounded park.
3. **The gate is always released.** The `try/finally` sets the gate before anything else, so no assertion failure can leave the close blocked.
4. **Every task the test starts is settled in that `finally`.** `shutdown`, `run.task` and `engine._transport_close_task` are cancelled if pending and awaited under `suppress`, which is the exact hole the previous version had: a failing assertion used to leave `shutdown` and the run task pending and the gate unset, and the runner then cancelled the run into a `finally` that awaited a task nobody could release.
5. **Every remaining wait is bounded.** `wait_for(shutdown, timeout=5)` and `wait({run.task}, timeout=5)`. A stall long enough to trip either one produces a failure, not a hang.
6. **The final assertions read settled state.** The transport flags, `active_runs`, `run.settled`, the persisted status and the persisted counts are all written before the gate is released, so reading them after `shutdown` returns is not a race.

So the test cannot flake or hang because of scheduling. It can only fail for a real reason, and it fails loudly. The 20 isolated runs (section 8) corroborate that; they do not establish it.

### 3.3 The `asyncio.sleep(0.12)` - what it is actually for

The directive asks whether this delay is justified by the shutdown implementation's two grace windows or leaves a scheduling-dependent race. The measured answer is sharper than either reading, and it is not what the correction report claims.

**The delay is inert on the corrected code.** I instrumented the exact scenario at six delays, against the current working tree, printing the run task's state and the number of closes when the test would release the gate:

```
PROBE delay=0.0   run_done=True cancelling=1 closed=1 shutdown_done=False
PROBE delay=0.02  run_done=True cancelling=1 closed=1 shutdown_done=False
PROBE delay=0.06  run_done=True cancelling=1 closed=1 shutdown_done=False
PROBE delay=0.1   run_done=True cancelling=1 closed=1 shutdown_done=False
PROBE delay=0.12  run_done=True cancelling=1 closed=1 shutdown_done=False
PROBE delay=0.2   run_done=True cancelling=1 closed=1 shutdown_done=False
PROBE delay=0.12  FINAL closed=1 transport_closed=True   (the same at every delay)
```

The run task has already settled (`cancelling=1`, `done=True`) and shutdown is parked on the shared close at every delay, including zero. The corrected run starts the close and returns, so it never survives the first grace window, so **shutdown never issues its second cancellation at all**. The docstring's "the close is held open until shutdown has cancelled the run a second time" describes the pre-fix dynamics, not the code under test (finding F-04).

**The delay is decisive on the pre-fix code.** The same probe against the reconstructed pre-R-04 implementation:

```
PROBE delay=0.0   run_done=False cancelling=1 closed=1 shutdown_done=False
PROBE delay=0.02  run_done=False cancelling=1 closed=1 shutdown_done=False
PROBE delay=0.06  run_done=True  cancelling=2 closed=2 shutdown_done=False
PROBE delay=0.1   run_done=True  cancelling=2 closed=2 shutdown_done=False
PROBE delay=0.12  run_done=True  cancelling=2 closed=2 shutdown_done=False
PROBE delay=0.2   run_done=True  cancelling=2 closed=2 shutdown_done=False
```

There the run parks inside `aclose()`, the first grace window expires at 0.05 s, shutdown cancels the run a second time (`cancelling=2`), the close is aborted, and shutdown closes again: `closed=2`. That only happens once the delay exceeds one grace window. The measured threshold is between 0.02 s and 0.06 s; the test uses 0.12 s, a margin of about 2.4x.

**And it is the only thing carrying the discrimination.** I removed the delay entirely from a copy of the test and ran it both ways:

```
corrected code, delay removed:            pass=10 fail=0
pre-R-04 code,  delay removed:            1 passed, 1 passed, 1 passed
```

The test passes against the defective implementation when the delay is gone. So the delay is not a leftover: it is the mechanism by which this test detects the R-04 double close, and the correction report presents it as a comment about grace windows without saying that.

**Why that is a real, if limited, risk.** The delay is a wall-clock budget standing in for a condition ("shutdown has issued its second cancellation"). On the corrected code that condition is never needed, so nothing can flake. On the pre-fix code the test needs the second cancellation to land before the gate is released, and it has about 70 ms of loop time to spare. A stall in that window - a long GC pause, CPU starvation on a loaded CI host - lets the close finish first, and the test then passes against the defect. That is a silent loss of discrimination, not a false failure.

The ordering argument is worth stating because it explains why the margin is not arbitrary: both the test's sleep and shutdown's grace deadlines are timers on the same loop, timers fire in deadline order, and the resumption of `_wait_for_run` after its timeout is queued before the test's sleep is resumed, so the second `cancel()` is delivered in the step that follows. That is why 0.12 s works in practice. It is still a budget, and the margin is a wall-clock margin rather than a condition.

**Required correction (non-blocking).** Wait on the condition instead of the clock, in a form that is correct for both implementations:

```python
# the run has either settled (corrected code) or been cancelled a second time (pre-fix code)
loop = asyncio.get_running_loop()
deadline = loop.time() + 5
while not (run.task.done() or run.task.cancelling() >= 2):
    if loop.time() > deadline:
        raise AssertionError("shutdown never reached its second cancellation")
    await asyncio.sleep(0.005)
```

or, minimally, keep the sleep and assert the precondition after it, so under-exercise fails loudly rather than passing:

```python
await asyncio.sleep(0.12)
assert run.task.done() or run.task.cancelling() >= 2, "shutdown never reached its second cancellation"
```

Either turns the wall-clock margin into a verified precondition.

### 3.4 The other timing assumptions in the two tests

- `asyncio.wait_for(entered.wait(), timeout=5)` - bounded wait on an event the code sets. Not a race; a 5 s stall would fail loudly.
- `wait_for(shutdown, timeout=5)` and `wait({run.task}, timeout=5)` - bounded; the only failure mode is a stall longer than five seconds.
- In the NR-02 test, `wait({run.task}, timeout=2)` then `assert run.task.done()` - a bounded wait for the run to settle, which is immediate on the corrected code (the run's cancellation handler persists one row and returns). Two seconds is generous for that; a slower machine would produce a loud failure, not a hang.

None of these can make the corrected code fail spuriously on a healthy machine, and none of them can hang the runner.

---

## 4. NR-02 - mechanism review

### 4.1 The code under review

`app/engine/manager.py`, line 344:

```python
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

```

Line 385:

```python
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

```

Line 398:

```python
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

```

`_execute`'s `finally`, line 605:

```python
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
```

The tail of `_stop_all_runs()`, line 301:

```python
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

```

The new test, `tests/test_engine_shutdown.py` line 825:

```python
async def test_a_cancelled_run_does_not_wait_for_the_transport_close(
    env: SimpleNamespace,
) -> None:
    """A run stopped by shutdown starts the close and settles; it does not park on it.

    The run is cancelled while the close is held open. A cancelled run that awaits
    the close cannot finish cancelling until the close is released, so a close that
    never completes turns a failed assertion into a hung session (NR-02). The run's
    own task has to settle while the close is still pending, and shutdown alone then
    waits for the single close.
    """
    engine = await make_engine(env, [source(env, "/never")])
    gate = asyncio.Event()
    entered = asyncio.Event()
    closed: list[str] = []
    original = engine._requests.aclose  # type: ignore[union-attr]

    async def gated_close() -> None:
        closed.append("close")
        entered.set()
        await gate.wait()
        await original()

    engine._requests.aclose = gated_close  # type: ignore[union-attr,method-assign]
    investigation_id = await make_investigation(env, ("alice",))
    await engine.submit(investigation_id)
    await wait_until_running(engine, investigation_id)
    run = engine._runs[investigation_id]

    shutdown = asyncio.create_task(engine.shutdown())
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        # The close is open and the run is cancelled: it must not wait for the close.
        await asyncio.wait({run.task}, timeout=2)
        assert run.task.done() is True, "the cancelled run is still waiting for the close"
        assert run.settled is True
        assert closed == ["close"], f"the transport was closed {len(closed)} times"

        gate.set()
        await asyncio.wait_for(shutdown, timeout=5)
    finally:
        gate.set()
        close_task = getattr(engine, "_transport_close_task", None)
        for pending in (shutdown, run.task, close_task):
            if pending is not None and not pending.done():
                pending.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await pending

    assert closed == ["close"], f"the transport was closed {len(closed)} times"
    assert engine._transport_closed is True
    assert engine._shutdown_complete is True
    assert engine.active_runs == 0


```

### 4.2 The eleven checks, one by one

| # | Check | Verdict | Evidence |
|---|---|---|---|
| 1 | A cancelled run starts the shared close without awaiting it | **Holds** | `_execute` reads `asyncio.current_task()` and, when `cancelling()` is non-zero, calls the synchronous `_start_transport_release()` and returns. The run's `finally` has no `await` on the close in that branch. |
| 2 | The cancelled run settles while the close is blocked | **Holds, measured** | NR-02 test: `entered` is set inside the gated close, the run task is `done()` while the gate is still closed, `run.settled` is True. Probe: `run_done=True cancelling=1` at every delay. |
| 3 | The shared task stays strongly referenced | **Holds** | `self._transport_close_task = task` before the function returns; the reference is only cleared on failure (`_close_transport`) or replaced by a new task. The loop keeps a weak reference, the engine keeps the strong one. |
| 4 | Non-cancelled callers await the same task behind `shield` | **Holds** | `_release_transport_if_idle` returns the existing task from `_start_transport_release()` and awaits `asyncio.shield(task)`; `shutdown()` still returns only after the close. |
| 5 | Two callers cannot create two close tasks | **Holds** | `_start_transport_release` has no `await` between reading `_transport_close_task` and assigning it, so on one event loop no other coroutine can run in that window. Probe `test_two_concurrent_releases_share_one_close` passes. |
| 6 | The synchronous creation is safe in the actual threading model | **Holds** | The package is single-threaded asyncio. A search over `app/` and `tests/` finds no `threading`, no `run_coroutine_threadsafe`, no `new_event_loop`, no `TestClient`; one engine instance is bound to the loop that created it, and `asyncio.create_task` requires a running loop, which only a coroutine provides. |
| 7 | A failed close clears the task and leaves the flags unset | **Holds, measured** | `_close_transport` catches `BaseException`, sets `_transport_close_task = None` and re-raises; `_transport_closed` and `_shutdown_complete` are set only after `aclose()` returns. Probes A and C: `closed=False complete=False task_ref=None`. |
| 8 | A later `shutdown()` retries the close | **Holds, with a caveat** | Probe A: the failure surfaces from `shutdown()` as `RuntimeError`, then `await engine.shutdown()` gives `attempts=2 closed=True complete=True`. Probe C: the same, from a cancelled-task start. The caveat is finding F-03. |
| 9 | Cancelling an awaiting caller does not cancel the close | **Holds** | `asyncio.shield`; probe `test_cancelling_a_waiter_does_not_cancel_the_close` passes. |
| 10 | The done callback retrieves exceptions without masking failures or warnings | **Partially** | It retrieves (`finished.cancelled() or finished.exception()`), and probe C records zero "Task exception was never retrieved" warnings. But it also discards the exception without logging, which is finding F-03. |
| 11 | No deadlock, leaked task, premature flag or close race | **Holds, one residual** | No deadlock: the cancelled path has no await. No leaked task: the reference is held until done. No premature flag: `_shutdown_complete = not self._runs` runs only after the release has been awaited. Residual: a cancelled `shutdown()` still waits for a shielded close (section 4.4). |

### 4.3 Can a close started by a cancelled run always be retried?

The directive asks me not to assume a later caller. Working from the code:

- `_start_transport_release` only creates a task when `_shutting_down` is true and `_runs` is empty. `_shutting_down` is set only by `_stop_all_runs`, which is called only by `shutdown()` under `_shutdown_guard`. So a cancelled run can only start a close while a shutdown has already begun, or after one has returned without completing.
- **Case A, shutdown still in flight** (the ordinary one): shutdown is in `_wait_for_run` or has moved on to `_release_transport_if_idle`. Either way it ends up awaiting the same task, so a failure propagates out of `shutdown()` to its caller. The failure is not silent, and the next `shutdown()` call retries. Measured:

```
PROBE-A after failure attempts=1 closed=False complete=False task_ref=None
PROBE-A after retry  attempts=2 closed=True  complete=True
```

- **Case B, shutdown already returned with a run left active** (the documented stuck-run path): `_shutdown_complete` is False and the engine is documented as retryable ("A shutdown that left a run alive is not final: another call retries the cleanup"). The run that later finishes starts the close. Nobody awaits it. Measured at the call site the `finally` uses:

```
PROBE-C after the silent failure attempts=1 closed=False complete=False task_ref=None
PROBE-C error records: []
PROBE-C unhandled task warnings: []
PROBE-C after a later shutdown attempts=2 closed=True complete=True
```

So the retry path exists and works, but it needs a later `shutdown()` call, and in Case B nothing announces that one is needed. That is the limitation, stated rather than assumed: **retry is guaranteed by the supported lifecycle only if someone calls `shutdown()` again; in Case B the failure leaves no log line to say so.** Severity LOW (finding F-03), because the process is exiting in that path and the transport is an `httpx` client that is collected at exit; the fix is one line.

I could not construct Case B end to end: my attempt to hold a run "stuck" by blocking inside `_stop_persisted` failed, because that block is itself cancellable and the run unwound normally (`PROBE-B after shutdown returned stuck_runs=0 complete=True`). The Case B evidence is therefore a unit-level reproduction of the exact call the `finally` makes, not a full lifecycle run, and I am labelling it as such rather than presenting it as end to end.

### 4.4 Residual risks that remain by design

1. **A cancelled `shutdown()` still waits for a shielded close.** `asyncio.shield` protects the close by making the canceller wait for it. If `shutdown()` is cancelled - loop teardown, a timeout wrapper - it will not finish cancelling until `aclose()` returns. `aclose()` on an idle client returns promptly; on a client with a stuck connection it may not. This is inherent to the R-04 design, not introduced by NR-02, and it is bounded in practice, but it is the same class of hazard NR-02 removed from the run path.
2. **`_transport_close_task` keeps a finished task object.** One small object per engine; not a leak in any practical sense.
3. **`_shutdown_complete = not self._runs`** is set after the release is awaited, so it cannot claim completion before the transport is closed. I checked the three ways the release can return early: runs still active (the `if` branch logs and skips), transport already closed, and no transport ever built. All three leave a truthful flag.

---

## 5. Regression discrimination, per test

Each test against each implementation, from copies outside the repository. The current test file was copied into both scratch trees, so the only difference is the implementation.

| Test | Corrected code (working tree) | Immediately previous (lock + shield) | Pre-R-04 (no shared close task) |
|---|---|---|---|
| `test_a_run_and_a_shutdown_race_release_the_transport_once` | **pass** (20/20 isolated) | **pass** 3/3 (0.37-0.41 s) | **fail** 3/3: `AssertionError: the transport was closed 2 times` (0.38-0.41 s) |
| `test_a_cancelled_run_does_not_wait_for_the_transport_close` | **pass** (10/10 isolated) | **fail** 2.28 s: `the cancelled run is still waiting for the close` | **fail** 2.26 s: the same assertion |

What each test detects, stated precisely:

- The **race test detects the R-04 double close**, and only that. It does not detect NR-02: it passes on the lock-plus-shield implementation, which had NR-02.
- The **NR-02 test detects the cancelled run parking on the close**, and only that. It fails on both earlier implementations, as it should, because both awaited the close from a cancelled task.

Neither test is claimed to catch the other's defect. Both fail by reporting, not by hanging: the failures above took 0.38 s, 2.26 s and 2.28 s, all well inside the harness timeouts.

---

## 6. R-04 and the earlier findings

| Item | State in the working tree | Verified by |
|---|---|---|
| R-04: one shared close task | **Holds** | code read, probes 1 and 3, race test |
| R-04: cancellation-safe shielding for awaiters | **Holds** | probe `test_cancelling_a_waiter_does_not_cancel_the_close` |
| R-04: completion flags set only after a successful close | **Holds** | `_close_transport`; probes A and C show the flags unset after a failure |
| R-04: retry after a failed close | **Holds** | probe A, probe C, `test_a_failed_transport_close_is_retried_by_a_later_shutdown` |
| R-04: no close while runs remain active | **Holds** | `_start_transport_release`'s `self._runs` guard; `submit()` refuses after `_shutting_down` |
| R-04: graceful shutdown waits for the close | **Holds** | `_release_transport_if_idle` awaits the shield; `_shutdown_complete` is set afterwards |
| R-05: duplicate registry snapshot | **Holds** | one `runs = list(self._runs.values())`, line 258 |
| R-07: precise task-name assertions | **Holds** | lines 361-362 and 645-646 assert membership plus a subset bound |
| R-01: README status line | **Holds** | line 7 |
| R-02: README test counts | **Regressed by one** | README says 216 in two places, the suite is 217 (finding F-02) |
| R-03: D5 write-up | **Holds** | the audit report is unchanged in this pass |
| R-06: restart lifecycle | **Still deferred and documented** | not touched; `docs/engine.md` still describes startup recovery |
| R-08: untracked count | Informational | 28 porcelain entries now, as recorded |
| R-09 / R-10: manifest notes | **Hold** | both manifests verify row for row |

---

## 7. Findings

### F-01 - The race test's discrimination rests on a wall-clock delay (MEDIUM, non-blocking)

**File:** `tests/test_engine_shutdown.py:997` - `await asyncio.sleep(0.12)`.

**Reasoning and reproduction.** Section 3.3. With the delay removed the test passes against the pre-R-04 implementation (3 of 3); with 0.12 s it fails there (3 of 3); the threshold measured between 0.02 s and 0.06 s. The delay is the only thing that reproduces the second cancellation the defect needs, and it is a budget rather than a condition.

**Impact.** No product impact and no flake on the corrected code (the delay is inert there). The risk is a silent false pass against the defect on a heavily stalled machine.

**Required correction.** Wait for `run.task.done() or run.task.cancelling() >= 2` with a bound, or assert that precondition after the sleep (both forms in section 3.3).

### F-02 - README test counts are stale after this pass (LOW)

**File:** `README.md:78` and `README.md:86` - both say `216 tests`; the suite is 217 after the NR-02 regression test. "20 modules" is otherwise right: there are 20 test modules.

**Required correction.** Update both occurrences to 217, or state the count without a number.

### F-03 - A close failure is silent when no one is left to await it (LOW, production)

**File:** `app/engine/manager.py:403` (the `except BaseException` in `_close_transport`) and `app/engine/manager.py:380` (the done callback).

**Reasoning.** Before NR-02 the run awaited the close inside `_execute`'s `try/except Exception`, which logged a failure. Now, when the close is started by a cancelled run and shutdown is not awaiting it (the documented stuck-run path), the exception is retrieved by the done callback and discarded: no log record, no unhandled-task warning (probe C). The engine is left correctly retryable, but nothing announces that it needs a retry.

**Impact.** Low: rare path, process exiting, transport collected at exit. It is still the loss of an error line that used to exist.

**Required correction.** Log in `_close_transport`'s except branch (`logger.exception("the transport could not be closed")`) or in the done callback before discarding.

### F-04 - The race test's docstring describes the pre-fix dynamics (LOW)

**File:** `tests/test_engine_shutdown.py:963-971`. It says the close is "held open until shutdown has cancelled the run a second time". On the corrected code the run settles inside the first grace window and shutdown never issues a second cancellation (probe: `cancelling=1` at every delay). The docstring describes what the test does to the *old* implementation, which is worth keeping, but it should say so.

**Required correction.** Reword to say that the second cancellation is what the previous implementation did, and that the delay exists to reproduce it.

---

## 8. Verification, executed in this pass

All commands below were run now, against the working tree as found. Nothing here is quoted from an earlier report.

```
$ ./.venv/bin/python -m pytest -q
217 passed, 1 warning in 16.51s

$ for i in 1 2 3 4 5; do ./.venv/bin/python -m pytest tests/test_engine_shutdown.py -q -p no:randomly; done
28 passed, 1 warning in 3.10s
28 passed, 1 warning in 3.56s
28 passed, 1 warning in 3.10s
28 passed, 1 warning in 2.92s
28 passed, 1 warning in 2.90s

$ for i in $(seq 1 20); do timeout 40 ./.venv/bin/python -m pytest \
    "tests/test_engine_shutdown.py::test_a_run_and_a_shutdown_race_release_the_transport_once" -q -p no:randomly; done
race: pass=20 fail=0 hang=0

$ for i in $(seq 1 10); do timeout 40 ./.venv/bin/python -m pytest \
    "tests/test_engine_shutdown.py::test_a_cancelled_run_does_not_wait_for_the_transport_close" -q -p no:randomly; done
nr02: pass=10 fail=0 hang=0

$ ./.venv/bin/python -m pytest tests/test_engine_shutdown.py -q -k failed_transport_close
1 passed, 27 deselected, 1 warning in 0.21s

$ PYTHONPATH=. ./.venv/bin/python -m pytest tests/probe_r04.py -q     # scratch copy, four R-04 probes
4 passed, 1 warning in 0.57s

$ ./.venv/bin/python -m compileall -q app scripts
exit=0

$ ./.venv/bin/python scripts/import_graph.py
no import cycles in the application package
request-layer modules importing routers: none

$ ./.venv/bin/python -m alembic heads
0003_engine_tasks (head)
```

Evidence manifests, every row recomputed (SHA-256, bytes, lines):

```
phase211r-resolution-evidence/MANIFEST.md rows 39 problems 0
phase211r-adversarial-audit-evidence/MANIFEST.md rows 22 problems 0
```

Secret scan over the whole working diff and every untracked file:

```
matches=0
```

Historical evidence, distinguished from the above: the previous review's measurements (the `rc=124` runs and the task dump) are not re-run here and are cited only as history. Everything in this section was executed in this pass.

---

## 9. Git state preserved

```
$ git rev-parse HEAD
9352bd70137dbb1ce3b0778c7e0d7b0f8653c990        (unchanged)

$ git status --porcelain=v1 | awk '{print $1}' | sort | uniq -c
     29 ??          (28 before this report, plus this report)
     11 M
     15 R

$ git diff HEAD --stat | tail -1
 26 files changed, 950 insertions(+), 117 deletions(-)

$ git diff --cached --stat | tail -1
 15 files changed, 0 insertions(+), 0 deletions(-)

$ git stash list        (empty)
$ git remote -v         (nothing)
```

No code or test file was touched. No file was staged, unstaged, committed, amended, pushed, reset, rebased, checked out, cleaned, stashed, renamed or removed. The scratch copies used for the discrimination matrix and the probes live outside the repository, under `/tmp`, and the repository's test file was copied into them, never the other way.

---

## 10. Decision

**APPROVED_WITH_NON_BLOCKING_FINDINGS**

- **NR-01: genuinely deterministic?** Yes, for the corrected code: every wait is on a condition the code under test sets and every wait is bounded, and the `finally` releases the gate and settles every task it starts, so no scheduling outcome can flake or hang it. The `sleep(0.12)` is inert there. What is not sound is the claim that the test's *discrimination* is deterministic: it depends entirely on that delay (F-01).
- **NR-02: fixed at the mechanism level?** Yes. The cancelled run starts the close and returns, the task stays strongly referenced, a failure clears it and leaves the flags unset, and the supported lifecycle retries it. The one gap is observability when nobody is left to await the close (F-03).
- **R-04: still correct?** Yes, in all six properties, re-verified by code read and by the four probes.
- **Blocking findings:** none. F-01 is test-only and does not affect the corrected code's pass; F-02 is documentation; F-03 is one log line in a rare path; F-04 is a docstring.

If the standard is that a regression test must fail for the right reason by construction rather than by margin, F-01 is the one to fix before commit; it is a small change confined to the test.
