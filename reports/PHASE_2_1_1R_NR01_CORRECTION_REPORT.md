# Phase 2.1.1R - NR-01 and NR-02 correction report

**Date:** 5 December 2026 (EET)
**Repository:** `/downloads/trace-osint`, branch `main`, HEAD `9352bd70137dbb1ce3b0778c7e0d7b0f8653c990` (unchanged)
**Scope:** the two findings of the final independent review, NR-01 and NR-02, and nothing else.
**Decision:** **READY_FOR_FINAL_PRE_COMMIT_REVIEW**

---

## 1. What was asked

The correction was authorised on the review's two findings, with four constraints:

1. Make `test_a_run_and_a_shutdown_race_release_the_transport_once` deterministic: "wait on the actual condition with a timeout instead of a fixed budget of `asyncio.sleep(0)` yields, so real I/O in the path cannot exhaust it."
2. Make it "incapable of hanging the session: `try/finally` that always sets the gate and settles shutdown and the run task."
3. "NR-02: `_execute`'s `finally` creates a task during cancellation and awaits it, which is what turns a failure into a hang. Fix the mechanism, not just the test, as you proposed."
4. "Do not change the R-04 transport-release implementation unless NR-02 genuinely requires it, and if you do, say exactly why. Do not weaken any assertion, do not remove any test, and keep the pre-fix discrimination: the test must still fail against the reconstructed previous implementation with the transport closed twice."

Deliverable: this report. No commit, no push, no Phase 3, no other new files.

---

## 2. What changed

Two files, both already tracked and already modified by the earlier R-04 work: `app/engine/manager.py` and `tests/test_engine_shutdown.py`. No new file in the repository except this report.

### 2.1 NR-01 - the race test now waits on the close itself, and cannot hang the runner

Removed (the yield budget, which real database I/O can outrun):

```
    shutdown = asyncio.create_task(engine.shutdown())
    # The run's own finalization is inside the close, and shutdown is waiting.
    await spin_until(lambda: len(closed) == 1, label="the run's transport close")
```

`gated_close` now sets an `asyncio.Event` the moment it starts, the test waits on that event with `asyncio.wait_for(..., timeout=5)`, and the whole body after engine setup sits inside a `try/finally` that sets the gate and settles `shutdown`, `run.task` and the shared close task whatever happened above. `tests/test_engine_shutdown.py`, line 960:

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

Every assertion is the one that was there before, unchanged: `closed == ["close"]`, `_transport_closed`, `_shutdown_complete`, `active_runs == 0`, `run.settled`, and the persisted status and counts. `spin_until` is still used by the other tests that need it, so nothing was left dead.

### 2.2 NR-02 - the release has a synchronous half, and a cancelled run does not await it

`app/engine/manager.py`, line 344 - the creation half, which has no `await` in it:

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

Line 385 - the awaiting half, unchanged in behaviour for every caller that is not being cancelled:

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

Line 398 - the shared task, unchanged:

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

Line 605 - `_execute`'s `finally`:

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

The new regression test that pins the mechanism, `tests/test_engine_shutdown.py` line 825:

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

### 2.3 Why NR-02 required changing the release mechanism

The directive allowed this only if NR-02 genuinely required it, so the reasoning in full.

NR-02 is not a test defect. The review's dump shows a run task that is *already being cancelled* creating `trace-transport-close` and then awaiting it behind `asyncio.shield`. A cancelled task that awaits work nobody else is cancelling does not finish cancelling: `Task.cancel()` is requested again, `shield`'s outer future completes only when the inner task does, and the run stays in `state=<Task cancelling ...>` for as long as the close is open. That is the mechanism that converted a failed assertion into a hung session.

The only way to remove it is to stop awaiting the close from the cancelled path. That single requirement decides the shape of the release, because a lock cannot be acquired without an `await`:

- Keeping `_transport_release_lock` and awaiting it from the cancelled run keeps the hang.
- Keeping the lock and skipping the await from the cancelled run leaves creation inside the lock, which is only reachable through an `await` the cancelled run must not perform.
- So creation had to become reachable without any `await`. It is now a synchronous method, `_start_transport_release`, and awaiting moved into `_release_transport_if_idle`, which is what every non-cancelled caller uses.

**What replaces the lock.** Single-entry now rests on the fact that `_start_transport_release` contains no `await` between reading `_transport_close_task` and assigning it. On a single-threaded event loop no other coroutine can run inside that window, so two creators cannot interleave. The lock was protecting a window that no longer exists; keeping it would have been a lock around a synchronous function, which is exactly the thing that forced the `await` back into the cancelled path.

**Nothing about R-04 was weakened.** All of the properties the R-04 fix established still hold, and are re-verified by the four scratch probes in section 4.3:

1. One shared close task per engine, never two.
2. Every awaiter awaits the same task behind `asyncio.shield`, so a cancellation cannot abort the close.
3. The flags `_transport_closed` and `_shutdown_complete` are set by the task that actually closed.
4. A close that fails clears the task and leaves the flags unset, so a later `shutdown()` retries it.
5. A done callback retrieves the exception even when nobody is left to await it.
6. The task is named `trace-transport-close`, which the lifecycle tests assert on.
7. The close happens only after every run has stopped (`_runs` empty and `_shutting_down` true).
8. `shutdown()` still awaits the close, so a graceful shutdown returns only after the transport is closed.

**What changes for a cancelled run.** It starts the close and returns. The engine holds the only strong reference to the task (`_transport_close_task`), so the close still runs to completion and still sets both flags, and the exception callback still records a failure. Nothing is abandoned; the work is simply not awaited by a task that is itself being torn down. The new test asserts exactly that: the run task settles while the close is still open, the close happens once, and shutdown alone then waits for it.

---

## 3. Determinism evidence

### 3.1 The race test, isolated, 20 consecutive runs

`timeout 40` per run, `-p no:randomly`, each run a fresh process:

```
$ for i in $(seq 1 20); do timeout 40 ./.venv/bin/python -m pytest \
    "tests/test_engine_shutdown.py::test_a_run_and_a_shutdown_race_release_the_transport_once" \
    -q -p no:randomly; done
pass=20 fail=0 hang=0
```

Twenty of twenty passed. No run was killed at the 40 s limit, and no run reported a failure. The review measured 3 hangs in 5 runs of the previous version.

### 3.2 The NR-02 test, isolated, 10 consecutive runs

```
pass=10 fail=0 hang=0
```

### 3.3 The shutdown module, five consecutive runs

```
28 passed, 1 warning in 3.43s
28 passed, 1 warning in 3.36s
28 passed, 1 warning in 3.87s
28 passed, 1 warning in 3.69s
28 passed, 1 warning in 3.86s
```

---

## 4. Pre-fix discrimination

Both scratch copies are outside the repository, under `/tmp`; nothing in the repository was reverted to produce this evidence.

### 4.1 Against the previous implementation that closed the transport twice

`/tmp/old-copy` holds `manager.py` as it stood before the R-04 fix (no shared close task, `_release_transport_if_idle` awaiting `aclose()` directly) with the **current** test file. Three consecutive runs:

```
$ cd /tmp/old-copy && timeout 60 ./.venv/bin/python -m pytest \
    "tests/test_engine_shutdown.py::test_a_run_and_a_shutdown_race_release_the_transport_once" -q
E       AssertionError: the transport was closed 2 times
E       assert ['close', 'close'] == ['close']
E         Left contains one more item: 'close'
1 failed, 1 warning in 0.46s
```

Three of three failed, in 0.46 s each, with the message the directive asks for. The test still discriminates, and it now fails fast instead of hanging.

### 4.2 Against the immediately previous mechanism (lock plus `shield`, unconditional await)

`/tmp/prev-copy` reconstructs the version this pass started from: `_transport_release_lock` restored, creation inside the lock, and `_execute`'s `finally` awaiting `_release_transport_if_idle()` unconditionally. It was built by reversing this pass's three edits on the current file, so the only difference from the repository is this pass's change.

The race test against it:

```
1 passed, 1 warning in 0.44s
```

That is expected and worth stating plainly: the race test's failure was NR-01 alone. Once the wait is on the event, the lock-plus-`shield` mechanism completes the race correctly. NR-01 and NR-02 were separate defects, and the race test is not the test that catches NR-02.

The new NR-02 test against it:

```
E           AssertionError: the cancelled run is still waiting for the close
E           assert False is True
E            +  where False = <built-in method done of _asyncio.Task object ...>()
E            +    where ... = <Task cancelling name='trace-run-...' coro=<InvestigationEngine._execute() ...>>.task
1 failed, 1 warning in 2.40s
```

So the mechanism change is pinned by its own test: it fails on the old mechanism, and it fails by *reporting* after 2.40 s rather than hanging, because the test's `finally` releases the gate and settles the tasks.

### 4.3 The R-04 properties, re-probed against the new mechanism

The four scratch probes from the review, run against the current `manager.py` (pytest, `/tmp/rev-copy`):

```
4 passed, 1 warning in 0.53s
```

They cover two concurrent releases sharing one close task, a failed close being retried, a cancelled awaiter not aborting the close, and the flags being set by the closing task.

### 4.4 The hang and the flake, as recorded in the review (historical, not re-run)

From `reports/PHASE_2_1_1R_FINAL_INDEPENDENT_REVIEW.md`, section NR-01, measured against the version this pass started from:

```
run 1 rc=124  (timed out after 40 s, output was only "F")
run 2 rc=124  (timed out after 40 s, output was only "F")
run 3 rc=0    (1 passed, 0.42 s)
run 4 rc=0    (1 passed, 0.34 s)
run 5 rc=124  (timed out after 40 s, output was only "F")

=== 1 tasks did not cancel
TASK trace-run-... state=<Task cancelling ...> wait_for=<Future pending cb=[shield._outer_done_callback ...]>
  File "/downloads/trace-osint/app/engine/manager.py", line 596, in _execute
    await self._release_transport_if_idle()
```

The same test now runs 20 times in isolation with no flake and no hang (section 3.1), and the line that dump points at no longer awaits when the task is being cancelled (section 2.2).

---

## 5. Test counts and static checks

```
$ ./.venv/bin/python -m pytest -q
217 passed, 1 warning in 17.93s

$ ./.venv/bin/python -m pytest -q --collect-only
217 tests collected in 0.23s

$ ./.venv/bin/python -m compileall -q app scripts
compileall exit=0

$ ./.venv/bin/python scripts/import_graph.py
no import cycles in the application package
request-layer modules importing routers: none

$ ./.venv/bin/python -m alembic heads
0003_engine_tasks (head)
```

217 is the previous 216 plus one: the NR-02 regression test. The shutdown module goes from 27 to 28. No test was removed and no assertion was relaxed.

The D1-D6 regression subset from the previous pass, re-run:

```
$ ./.venv/bin/python -m pytest tests/test_engine_shutdown.py -q -k 'settles_even_when or
    failed_terminal_publish or submitted_while_shutdown or concurrent_shutdown_calls or
    terminal_event_survives or no_subscriber_is_counted or failed_transport_close'
7 passed, 21 deselected, 1 warning in 0.68s
```

Both evidence manifests recomputed row by row (SHA-256, byte size and line count of every row):

```
phase211r-resolution-evidence/MANIFEST.md rows 39 problems 0
phase211r-adversarial-audit-evidence/MANIFEST.md rows 22 problems 0
```

Secret scan over the full working diff and every untracked file (API keys, bearer tokens, private keys, AWS access key IDs, GitHub tokens, `sk-` style keys):

```
matches=0
```

---

## 6. Git state

```
$ git rev-parse HEAD
9352bd70137dbb1ce3b0778c7e0d7b0f8653c990        (unchanged)

$ git status --porcelain=v1 | awk '{print $1}' | sort | uniq -c
     28 ??
     11 M
     15 R

$ git diff HEAD --stat | tail -1
 26 files changed, 950 insertions(+), 117 deletions(-)

$ git diff --cached --stat | tail -1
 15 files changed, 0 insertions(+), 0 deletions(-)

$ git stash list        (empty)
$ git remote -v         (nothing: no remote, so nothing can be pushed)
```

The tracked set is the same 26 paths as before this pass; the insertions moved from 855 to 950 because of these two files. Untracked paths went from 27 to 28, and the 28th is this report. The fifteen staged renames are untouched, still `R100`. No commit, no amend, no reset, no rebase, no checkout, no clean, no stash, and no Phase 3 work.

---

## 7. Notes, limitations and remaining risk

1. **One test was added.** `test_a_cancelled_run_does_not_wait_for_the_transport_close` sits inside the existing `tests/test_engine_shutdown.py`; it is not a new file. It was added because NR-02 is a mechanism fix, and without it the mechanism has no regression test of its own: the race test passes on the old mechanism (section 4.2). If the directive is read as forbidding any new test, this one test is the only thing to remove, and the fix itself stands.
2. **A cancelled run no longer awaits the close.** That is the point of NR-02, but it is a real behaviour change and should be read as one: the flags and the retry-on-failure path are now set by the shared task and its done callback rather than by the cancelled run. Both are asserted by the new test.
3. **Abrupt process exit.** If the interpreter tears the loop down in the same instant the close starts, the close may not finish. Before this change the same situation hung instead of exiting, which is worse; a graceful `shutdown()` still awaits the close in full.
4. **The reconstruction is a reconstruction.** `/tmp/prev-copy` was rebuilt from the current file by reversing this pass's edits, not restored from a saved snapshot; the diff it produces matches the edits described in section 2 exactly. `/tmp/old-copy` is the earlier pre-R-04 copy used in the previous review.
5. **Nothing was re-measured.** No benchmark, measurement file, manifest row or evidence file was touched in this pass.

---

## 8. Decision

**READY_FOR_FINAL_PRE_COMMIT_REVIEW**

Basis: NR-01 is fixed with a wait on the condition the code sets, bounded by `asyncio.wait_for`, and a `finally` that always releases the gate and settles the tasks - 20 isolated runs, no flake, no hang. NR-02 is fixed at the mechanism, with a synchronous creation half and no await from a cancelled run, which the directive permits because the await from a cancelled task *was* the defect; the reasoning is in section 2.3 and every R-04 property is re-verified. The race test still fails against the previous implementation with "the transport was closed 2 times", no assertion was weakened and no test was removed. The suite passes at 217 tests, the static checks are clean, both manifests verify, and the repository is exactly where the review left it: HEAD unchanged, 26 tracked paths, 15 staged renames, nothing committed and nothing pushed.
