# TRACE OSINT - Phase 2.1.1R Final Corrections and Verification

Date: 2026-12-05, 15:26 EET.
Repository: `/downloads/trace-osint`, branch `main`, HEAD `9352bd70137dbb1ce3b0778c7e0d7b0f8653c990` (unchanged).
Baseline: the independent pre-commit review of 2026-12-05 (`reports/PHASE_2_1_1R_INDEPENDENT_PRE_COMMIT_REVIEW.md`), decision `APPROVED_WITH_NON_BLOCKING_FINDINGS`, findings R-01 to R-10.

Decision: **READY_FOR_FINAL_PRE_COMMIT_REVIEW**.

---

## 1. Executive Summary

The agreed corrections were implemented, with R-04 as the substantive one. The transport release is now single-entry: one shared close task, created under a dedicated lock, awaited behind `asyncio.shield`, with the flags set by the task that actually closed. A new regression test reproduces the run-versus-shutdown race, fails against the previous implementation with "the transport was closed 2 times", and passes against the corrected one. R-05 removed the duplicated registry snapshot, R-07 replaced two weakened task-name assertions with a precise subset check, R-01 and R-02 corrected the README, R-03 corrected the D5 write-up in the adversarial audit report without touching its findings, and R-09 and R-10 added the two manifest explanations. R-06 was inspected and documented only, as instructed, and is recommended for a separate hardening task.

Verification: the full suite passes at **216 tests** (the 215 existing plus the new R-04 regression test), the shutdown module passes 27 tests in five consecutive runs, `compileall` exits 0, the import graph reports no cycles and no router imports, `alembic heads` reports `0003_engine_tasks (head)`, both evidence manifests verify row by row (39/39 and 22/22), and the secret scan over the whole diff and every untracked file finds nothing.

No commit, no push, no Phase 3, no reset, checkout, rebase or clean. The fifteen staged renames are untouched, no evidence output was overwritten, and no existing test was removed.

---

## 2. Safety Rules Observed

| Rule | How it was kept |
|---|---|
| Do not start Phase 3 | No file outside the correction list was touched; no scanner, source or aggregation code exists in the tree and none was added |
| Do not commit or push | `git rev-parse HEAD` before and after: `9352bd7`; `git remote -v` prints nothing; `git log --oneline -1` unchanged |
| Do not reset, checkout, rebase, clean or discard work | Only file edits were made; the only `git` commands run were read-only (`status`, `diff`, `diff --cached`, `log`, `rev-parse`, `stash list`, `remote -v`) plus `git show` into a scratch copy outside the repository |
| Preserve staged renames and untracked evidence | `git diff --cached` before and after: `15 files changed, 0 insertions(+), 0 deletions(-)`, all `R100`; every untracked path still present |
| Do not overwrite historical evidence | No measurement file, benchmark output or test log was rewritten. Two manifest files gained explanatory notes (section 10.2) and one report was corrected under R-03 as instructed |
| Do not remove existing tests | Only additions and two assertion strengthenings in `tests/test_engine_shutdown.py` |
| No unrelated architectural change | Two production methods touched in one file, plus a lock and a task reference in `__init__` |
| Inspect Git state before modifying | Done first, and repeated at the end (section 8) |
| Preserve D1-D6 | All six fixes untouched; their seven regression tests still pass (section 7.6) |

---

## 3. Findings Addressed or Deferred

| Finding | Severity at review | Status | Where |
|---|---|---|---|
| R-04 transport double-close race | MEDIUM | **Fixed** with a single-entry release and a new regression test | `app/engine/manager.py`, `tests/test_engine_shutdown.py` |
| R-05 duplicate registry snapshot | LOW | **Fixed** | `app/engine/manager.py` |
| R-07 weakened transport assertion | LOW | **Fixed** (two assertions strengthened) | `tests/test_engine_shutdown.py` |
| R-01 README status | MEDIUM | **Fixed** | `README.md` |
| R-02 README test counts | LOW | **Fixed**, at 216 rather than 215 (section 11.1) | `README.md` |
| R-03 D5 write-up | MEDIUM | **Corrected**, findings preserved | `reports/PHASE_2_1_1R_ADVERSARIAL_AUDIT_REPORT.md` |
| R-09 evidence 09 gap | INFORMATIONAL | **Documented** | `phase211r-resolution-evidence/MANIFEST.md` |
| R-10 208 versus 215 in evidence | INFORMATIONAL | **Documented** | `phase211r-resolution-evidence/MANIFEST.md` |
| R-06 restart lifecycle | LOW | **Deferred** by instruction, inspected and documented | section 3.6 |
| R-08 untracked count 24 not 23 | INFORMATIONAL | No action needed, still true (now 25 before this report) | section 8 |

### 3.1 R-04 - the transport release is single-entry

The race: `_release_transport_if_idle` tested `_transport_closed`, then awaited `aclose()`, then set the flag. A run finishing while `shutdown()` waited could pass the same test, and shutdown's second cancellation aborted the run's `aclose()` before the flag was set, so shutdown closed the transport again.

The correction, in full:

```python
    async def _release_transport_if_idle(self) -> None:
        """Close the HTTP manager once shutdown has run and nothing uses it.
        ...
        """
        if (
            not self._shutting_down
            or self._runs
            or self._transport_closed
            or self._requests is None
        ):
            return
        async with self._transport_release_lock:
            if self._transport_closed:
                return
            task = self._transport_close_task
            if task is None:
                task = asyncio.create_task(
                    self._close_transport(), name="trace-transport-close"
                )
                self._transport_close_task = task
                task.add_done_callback(
                    lambda finished: finished.cancelled() or finished.exception()
                )
        await asyncio.shield(task)

    async def _close_transport(self) -> None:
        """Close the HTTP manager, or leave the engine able to retry the close."""
        assert self._requests is not None  # checked by the caller
        try:
            await self._requests.aclose()
        except BaseException:
            self._transport_close_task = None
            raise
        self._transport_closed = True
        self._shutdown_complete = True
        logger.info(
            "engine transport closed",
            extra={"reason": "no run is left alive after shutdown"},
        )
```

How each requirement is met:

| Requirement | Mechanism |
|---|---|
| Concurrent callers cannot close the same transport | One shared task. The first caller creates it under `_transport_release_lock`; every other caller finds it and awaits it |
| Cancellation safety | The close runs in its own task, awaited behind `asyncio.shield`, so cancelling the caller (shutdown cancelling the run) cannot abort the close or skip the flags |
| Retry after a failed close | `_close_transport` catches `BaseException`, clears `_transport_close_task` and re-raises without setting `_transport_closed` or `_shutdown_complete`, so the next `shutdown()` starts a fresh close |
| No deadlock with `_shutdown_guard` | A separate lock, held only while the task is created, never across the close itself; the close task takes no lock; nothing takes `_transport_release_lock` while holding `_shutdown_guard` and waiting on anything else |
| Shutdown completion semantics | `_shutdown_complete` is set by the task that actually closed, and `_stop_all_runs` still ends with `_shutdown_complete = not self._runs` |
| No permanent "closed" before a failed close is handled | The flags are set only after `aclose()` returns |

An unawaited failed close cannot leave an unretrieved exception in the log: the done callback retrieves it, and the next caller starts a new task.

### 3.2 R-05 - duplicate registry snapshot removed

`_stop_all_runs` now takes the registry snapshot once, under `_lock`:

```python
        async with self._lock:
            self._shutting_down = True
            runs = list(self._runs.values())
```

The second, unlocked `runs = list(self._runs.values())` is gone, so the code matches its docstring.

### 3.3 R-07 - precise task assertion

Two assertions that only checked a name prefix were replaced. In `test_the_transport_is_closed_only_after_every_run_has_stopped`:

```python
    assert len(seen) == 1
    alive = set(seen[0])
    assert "trace-transport-close" in alive, alive
    assert alive <= {"trace-transport-close", f"trace-run-{investigation_id}"}, alive
```

and the same shape in `test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle`. Both now fail if any other engine task (a second run, a producer, a consumer, a worker) is alive when the transport closes. The close task's name is part of the assertion because the close now runs in its own task, which is what makes the release single-entry.

### 3.4 R-01 and R-02 - README

Status line, before:

```
**Current status: Phase 1.2 complete - backend foundation only.**
```

after:

```
**Current status: Phase 2.1.1R complete, after final verification - the backend
engine is implemented and Phase 3 has not started.**
```

Test counts, both occurrences: `208` -> `216`. The directive said 215; the suite is 216 because this task added the R-04 regression test. See section 11.1 for the reasoning.

### 3.5 R-03 - D5 write-up corrected

Three places changed in `reports/PHASE_2_1_1R_ADVERSARIAL_AUDIT_REPORT.md`, and one added:

* the D5 table row: "A full single-slot queue could not take the close sentinel, so the stream never ended after the terminal event", reproduced as "`drain()` timed out, because `stream()` had no other ending";
* the section heading: "D5 - a full queue could leave the stream open after the terminal event";
* the root cause: `close()` tries `put_nowait(_CLOSE)` and gives up silently on a full queue; nothing is evicted; the terminal event is still delivered; what is lost is the ending;
* the test line: fails before with a `TimeoutError`, not with `[]`;
* a "Correction (2026-12-05, after the independent pre-commit review)" paragraph that records what the earlier text said, why it was wrong, and that the defect, its fix and its regression test are unchanged.

The D5 finding, its fix and its test are preserved; only the description of the mechanism and of the failing result changed. The report's other sections, including the Arabic summary and the evidence index, are untouched.

### 3.6 R-06 - inspected and documented, not implemented

`start()` resets `_started`, `_shutting_down` and `_shutdown_complete`, but not `_transport_closed`, and `submit()` builds a request manager only when `_requests is None`. Reproduced during the review: after `shutdown()` then `start()`, `transport_closed=True, shutting_down=False, started=True`, so the engine accepts work and runs it on a closed client.

Why it was not fixed here: the correct behaviour depends on a product decision the directive deliberately kept out of scope. Either the engine is restartable, in which case `start()` must build a fresh request manager and reset every transport flag, or it is single-use, in which case `start()` after `shutdown()` should raise instead of silently succeeding. The first option changes resource ownership across a lifecycle the application does not currently exercise; the second changes a public method's contract. Neither belongs in a corrections pass whose job is to stabilise the existing behaviour.

Recommendation: a separate hardening task that (a) decides single-use versus restartable, (b) implements it, and (c) adds one test for the chosen contract. The current application lifespan constructs a new engine per process, so nothing in production depends on the answer today.

### 3.7 R-09 and R-10 - manifest explanations

Added at the end of `phase211r-resolution-evidence/MANIFEST.md`:

* **Why there is no `09_*` file.** The numbering has a gap at 09. It is a numbering gap, not a lost artifact: the sixteen files listed are every output that pass produced, and the batch-size sweep a 09 entry would have carried is recorded in `data/e2e_batch_sweep.json` and `13_batch_rss.txt`.
* **Why `14_full_regression_suite.txt` records 208 tests.** It is the verbatim output at the bundle's capture time (13:02), before the seven Phase 2.1.1R regression tests existed; the working tree now collects and passes 216.

---

## 4. Files Changed

| File | Change |
|---|---|
| `app/engine/manager.py` | Single-entry transport release (`_release_transport_if_idle` rewritten, `_close_transport` added, `_transport_release_lock` and `_transport_close_task` in `__init__`); duplicated registry snapshot removed |
| `tests/test_engine_shutdown.py` | New `test_a_run_and_a_shutdown_race_release_the_transport_once`; two task-name assertions strengthened; no test removed |
| `README.md` | Status line, two test counts |
| `reports/PHASE_2_1_1R_ADVERSARIAL_AUDIT_REPORT.md` | D5 correction and its note |
| `phase211r-resolution-evidence/MANIFEST.md` | Two explanatory notes (R-09, R-10) |
| `phase211r-adversarial-audit-evidence/MANIFEST.md` | Digest row for the corrected report plus a note recording the capture-time digest |
| `reports/PHASE_2_1_1R_FINAL_CORRECTIONS_REPORT.md` | This report (new) |

Nothing else was touched. `app/engine/events.py` and the six D1-D6 fixes are exactly as the review found them.

---

## 5. Regression Test for R-04

```python
async def test_a_run_and_a_shutdown_race_release_the_transport_once(env):
    env.settings = env.settings.model_copy(update={"engine_shutdown_grace_seconds": 0.05})
    engine = await make_engine(env, [source(env, "/never")])
    gate = asyncio.Event()
    closed: list[str] = []
    original = engine._requests.aclose

    async def gated_close() -> None:
        closed.append("close")
        await gate.wait()
        await original()

    engine._requests.aclose = gated_close
    investigation_id = await make_investigation(env, ("alice",))
    await engine.submit(investigation_id)
    await wait_until_running(engine, investigation_id)
    run = engine._runs[investigation_id]

    shutdown = asyncio.create_task(engine.shutdown())
    await spin_until(lambda: len(closed) == 1, label="the run's transport close")
    await asyncio.sleep(0.12)  # both grace windows of 0.05 s elapse

    gate.set()
    await asyncio.wait_for(shutdown, timeout=5)
    await asyncio.wait({run.task}, timeout=5)

    assert closed == ["close"], f"the transport was closed {len(closed)} times"
    assert engine._transport_closed is True
    assert engine._shutdown_complete is True
    assert engine.active_runs == 0
    assert run.settled is True
    assert await read_status(env, investigation_id) == InvestigationStatus.CANCELLED.value
    assert await counts_by_status(env, investigation_id) == {"cancelled": 1}
```

How it reproduces the exact race: the run is stopped by shutdown, so its own `finally` reaches the release while shutdown is still inside its grace windows; the gated `aclose` holds the close open until shutdown has cancelled the run a second time, which is the moment the previous implementation lost the flag and closed again. The 0.12 s wait covers two 0.05 s windows and is the only wall-clock wait; everything else is event-driven.

Assertions cover the four required properties: one close, settlement (`run.settled`, `active_runs == 0`, the persisted row and status), shutdown completion (`_shutdown_complete`, `_transport_closed`), and no residual run.

### 5.1 Against the previous implementation (isolated scratch copy)

The scratch copy holds the pre-correction `manager.py` and the current tests. It is `/tmp/rev-copy`, outside the repository; nothing in the working tree was reverted.

```
$ ./.venv/bin/python -m pytest tests/test_engine_shutdown.py -q \
    -k 'a_run_and_a_shutdown_race_release_the_transport_once'
>       assert closed == ["close"], f"the transport was closed {len(closed)} times"
E       AssertionError: the transport was closed 2 times
E       assert ['close', 'close'] == ['close']
1 failed, 26 deselected, 1 warning in 0.48s
```

### 5.2 Against the corrected implementation (working tree)

```
$ ./.venv/bin/python -m pytest tests/test_engine_shutdown.py -q \
    -k 'a_run_and_a_shutdown_race_release_the_transport_once'
1 passed, 26 deselected, 1 warning in 0.41s
```

Five consecutive runs of the same test: `1 passed` each time, 0.39-0.44 s.

### 5.3 Retry after a failed close

`test_a_failed_transport_close_is_retried_by_a_later_shutdown` was kept and passes unchanged:

```
$ ./.venv/bin/python -m pytest tests/test_engine_shutdown.py -q -k 'failed_transport_close_is_retried'
1 passed, 26 deselected, 1 warning in 0.25s
```

It still proves the three things it proved before: the first `shutdown()` raises, nothing claims the transport is closed, and the second `shutdown()` closes it. With the new mechanism it also proves that a failed shared close task is cleared rather than cached.

---

## 6. Verification Results

### 6.1 Full test suite

```
$ ./.venv/bin/python -m pytest -q
216 passed, 1 warning in 16.02s

$ ./.venv/bin/python -m pytest -q --collect-only
216 tests collected in 0.18s
```

Baseline was 215; the new R-04 test brings it to 216. Nothing else changed count.

### 6.2 Shutdown module, five consecutive runs

```
27 passed, 1 warning in 2.74s
27 passed, 1 warning in 2.82s
27 passed, 1 warning in 2.92s
27 passed, 1 warning in 3.19s
27 passed, 1 warning in 2.95s
```

26 tests before, 27 now, no flake.

### 6.3 Static and schema checks

```
$ ./.venv/bin/python -m compileall -q app scripts
compileall exit=0

$ ./.venv/bin/python scripts/import_graph.py
no import cycles in the application package
request-layer modules importing routers: none

$ ./.venv/bin/python -m alembic heads
0003_engine_tasks (head)
```

### 6.4 Evidence manifests

Every row of both manifests recomputed with SHA-256 and size:

```
phase211r-resolution-evidence/MANIFEST.md rows 39 problems 0
phase211r-adversarial-audit-evidence/MANIFEST.md rows 22 problems 0
```

### 6.5 Secret scan

The full working diff and every untracked file were scanned for API keys, bearer tokens, private keys, AWS access key IDs, GitHub tokens and `sk-` style keys:

```
(no matches)
```

### 6.6 D1-D6 regression check

```
$ ./.venv/bin/python -m pytest tests/test_engine_shutdown.py -q \
    -k 'settles_even_when or failed_terminal_publish or submitted_while_shutdown or
        concurrent_shutdown_calls or terminal_event_survives or no_subscriber_is_counted or
        failed_transport_close'
7 passed, 20 deselected, 1 warning in 0.65s
```

---

## 7. Final Git State

```
$ git rev-parse HEAD
9352bd70137dbb1ce3b0778c7e0d7b0f8653c990        (unchanged)

$ git status --porcelain=v1 | awk '{print $1}' | sort | uniq -c
     26 ??
     11 M
     15 R

$ git diff HEAD --stat | tail -1
 26 files changed, 855 insertions(+), 117 deletions(-)

$ git diff --cached --stat | tail -1
 15 files changed, 0 insertions(+), 0 deletions(-)

$ git stash list        (empty)
$ git remote -v         (nothing: no remote, so nothing can be pushed)
```

The tracked set is the same 26 paths the review found; the counts moved from 756/112 to 855/117 because of this pass. Untracked paths went from 25 to 26: the 26th is this report. The fifteen staged renames are unchanged, still `R100`.

---

## 8. Remaining Risks

1. **R-06 is still open by design.** An engine restarted in place runs on a closed client. Nothing in the application does that today; the recommendation is a separate hardening task (section 3.6).
2. **The close is shared but not bounded in time.** If `aclose()` hangs, `shutdown()` waits for it, exactly as it did before. A timeout would be a behaviour change and was out of scope.
3. **Two tests use a real 0.05 s grace window and one uses a 0.12 s wait.** They are stable across the runs recorded here, but they are the only timing-dependent tests in the file, and a heavily loaded machine could stretch them. The windows are wide relative to the operations they bound.
4. **The corrected audit report and its PDF now differ.** The `.pdf` still carries the original D5 wording; it is retained as the historical artifact of the capture, and the `.md` records the correction. A future reader comparing them will see the correction note in the Markdown.
5. **`_transport_close_task` is not reset by `start()`.** It does not matter while R-06 is deferred, because `_transport_closed` also is not reset and the release cannot be entered again; it becomes relevant the moment R-06 is implemented.

---

## 9. Explicit Confirmations

* **No commit was made.** HEAD is `9352bd70137dbb1ce3b0778c7e0d7b0f8653c990` before and after; the index holds only the fifteen renames it held before.
* **Nothing was pushed.** The repository has no remote configured.
* **Phase 3 was not started.** No scanner, source adapter, aggregation or scoring code was added, and no file outside the list in section 4 was touched.
* **No work was discarded.** No reset, checkout, rebase, clean or stash operation was run; the only `git` commands used were read-only inspection, plus `git show` into a scratch copy outside the repository.
* **Evidence preserved.** No measurement, benchmark output or test log was overwritten. The two manifest files gained notes; the corrected report's capture-time digest is recorded beside its new one.
* **Tests preserved.** No test was removed; one was added and two assertions were strengthened.

---

## 10. Deviations and Judgement Calls

### 10.1 Test counts are 216, not 215

The directive says to update both README counts from 208 to 215 "provided the verified suite still contains 215 tests". That condition no longer holds: R-04 required a new regression test, so the suite contains 216. Writing 215 would recreate exactly the defect R-02 describes, one line after fixing it. The README therefore says 216, and the directive's own baseline ("215 existing tests, plus any newly added regression test") supports that reading. If the intent was literally 215, the correction is to remove the R-04 test, which would defeat R-04.

### 10.2 Two manifest files were edited

`phase211r-resolution-evidence/MANIFEST.md` gained the two notes R-09 and R-10 ask for. `phase211r-adversarial-audit-evidence/MANIFEST.md` had its row for the corrected report updated to the new digest, with the capture-time digest recorded in a note. Neither edit changes a measurement; both keep the manifests verifiable, which they would not be if the report had been corrected and the digest left stale.

### 10.3 The corrected report's PDF

The PDF edition of the adversarial audit report was not regenerated: it is the historical artifact of the capture, the directive forbids overwriting historical evidence, and regenerating it would produce a second PDF with the same name and a different content. The Markdown carries the correction.

---

## 11. Final Decision

**READY_FOR_FINAL_PRE_COMMIT_REVIEW**

Basis: R-04 is fixed with a mechanism that meets every requirement the directive lists and a test that fails on the previous implementation and passes on the corrected one; R-05, R-07, R-01, R-02, R-03, R-09 and R-10 are addressed; R-06 is inspected, documented and explicitly deferred. The suite passes at 216 tests with no flake across five runs of the shutdown module, the static checks are clean, both manifests verify, and no secret was introduced. The repository is in a state where an independent reviewer can re-run the ten commands above and reach the same numbers.

Nothing was committed, nothing was pushed, and Phase 3 was not started. This report is the only file this pass created.
