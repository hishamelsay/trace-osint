# TRACE OSINT - Phase 2.1.1R Final Independent Pre-Commit Review

Date: 2026-12-05, 16:05 EET.
Repository: `/downloads/trace-osint`, branch `main`, HEAD `9352bd70137dbb1ce3b0778c7e0d7b0f8653c990`.
Mode: review-only. No repository file was modified, staged, unstaged, committed, pushed, reset, checked out, rebased, cleaned or stashed. Every experiment ran in a scratch copy under `/tmp`. This document is the only file this review created.

Decision: **CHANGES_REQUIRED**.

The corrections themselves are sound, including the R-04 implementation, which survives an independent concurrency analysis. What blocks the commit is the regression test added for R-04: it is not deterministic, it fails in a large fraction of isolated runs, and when it fails it hangs the test session. The changeset therefore cannot be committed as it stands, because its own headline test does not reliably pass.

---

## 1. Exact Repository State

```
$ git rev-parse HEAD
9352bd70137dbb1ce3b0778c7e0d7b0f8653c990

$ git log --oneline -2
9352bd7 Phase 2.1.1R: keep the independent review package in the repository
4728d00 Phase 2.1.1R findings resolution: evidence bundle, manifest and report

$ git status --porcelain=v1 | awk '{print $1}' | sort | uniq -c
     26 ??
     11 M
     15 R

$ git diff HEAD --stat | tail -1
 26 files changed, 855 insertions(+), 117 deletions(-)

$ git diff --cached --stat | tail -1
 15 files changed, 0 insertions(+), 0 deletions(-)
$ git diff --cached --name-status | awk '{print $1}' | sort | uniq -c
     15 R100

$ git stash list        (empty)
$ git remote -v         (nothing)
```

Untracked paths at the start of this review: 26. They are the 24 the first review saw, plus `reports/PHASE_2_1_1R_INDEPENDENT_PRE_COMMIT_REVIEW.md` and `reports/PHASE_2_1_1R_FINAL_CORRECTIONS_REPORT.md`; this review's own report makes 27, which is the only difference between the state reviewed and the state left behind. The directive's R-08 concern (23 named versus 24 present) is accounted for the same way: every extra path is a review artifact this workflow produced, and none is a lost or duplicated evidence file.

---

## 2. Review Scope

| Area | What was done |
|---|---|
| `git diff HEAD` | Read in full: 26 paths, two production files, one test file, README, two docs, evidence data, renames |
| `git diff --cached` | 15 renames, all `R100`, 0 insertions, 0 deletions |
| R-04 implementation | Read line by line, then exercised with four purpose-written probes in a scratch copy, then compared against a reconstructed pre-correction implementation |
| Regression tests | The R-04 race test, the retry test, the seven D1-D6 tests, and the whole shutdown module, run in the working tree and in scratch copies |
| Documentation | README status and counts, `docs/decisions.md`, `docs/engine.md`, both manifests, all five reports |
| Evidence | Both manifests verified row by row by SHA-256 and size |
| PDF | Text extracted and compared with the corrected Markdown |

Scratch work: `/tmp/rev-copy` (current code plus probes), `/tmp/old-copy` (the pre-correction `manager.py` reconstructed by reverting the three edits), `/tmp/plug` (a pytest plugin that records the failure text and the tasks that refuse to cancel). Nothing in the repository was touched by any of it.

---

## 3. R-04 Concurrency Analysis

The implementation under review:

```python
    async def _release_transport_if_idle(self) -> None:
        if (not self._shutting_down or self._runs
                or self._transport_closed or self._requests is None):
            return
        async with self._transport_release_lock:
            if self._transport_closed:
                return
            task = self._transport_close_task
            if task is None:
                task = asyncio.create_task(self._close_transport(), name="trace-transport-close")
                self._transport_close_task = task
                task.add_done_callback(lambda finished: finished.cancelled() or finished.exception())
        await asyncio.shield(task)

    async def _close_transport(self) -> None:
        assert self._requests is not None
        try:
            await self._requests.aclose()
        except BaseException:
            self._transport_close_task = None
            raise
        self._transport_closed = True
        self._shutdown_complete = True
        logger.info("engine transport closed", ...)
```

### 3.1 The eight required checks

| # | Check | Verdict | Basis |
|---|---|---|---|
| 1 | Concurrent callers always share one close task | **Holds** | Creation happens inside `_transport_release_lock` with no await between the `None` test and the assignment, so the second caller always sees the same task object. Probe: two concurrent releases, task identity compared before and after the second caller, `closed == ["close"]` |
| 2 | Cancelling a waiting caller does not cancel the shared close task | **Holds** | `asyncio.shield` leaves the inner task running; the outer raises `CancelledError` only to the caller. Probe: cancel one of two waiters mid-close, the other completes, `closed == ["close"]`, both flags set |
| 3 | A failed close clears the task reference and allows retry | **Holds** | `_close_transport` catches `BaseException`, sets `_transport_close_task = None`, re-raises without setting either flag. Probe: first close raises, `_transport_close_task is None`, both flags False, second call closes and sets both. The repository's own retry test also passes |
| 4 | A successful close sets the flags correctly | **Holds** | Set after `aclose()` returns, in the task that closed; `_stop_all_runs` then sets `_shutdown_complete = not self._runs`, which agrees |
| 5 | No deadlock between `_transport_release_lock` and `_shutdown_guard` | **Holds** | The release lock is held only across task creation, never across an await on the close; `_shutdown_guard` is never acquired while the release lock is held; the close task takes neither lock. Lock order is therefore acyclic by construction, not by luck |
| 6 | No race allows a second close task while one is running | **Holds** | `_transport_close_task` is set to `None` only after the previous close has ended (success keeps the flag and blocks re-entry; failure clears it after the task is over). Probe: a caller arriving mid-close sees the same task |
| 7 | The race test reproduces the old defect | **Holds, but see 4.1** | Against a reconstructed pre-correction implementation the test fails with `AssertionError: the transport was closed 2 times` / `assert ['close','close'] == ['close']` |
| 8 | The retry test still verifies its behaviour | **Holds** | `1 passed`; it asserts the raise, the unset flags and the successful second close |

### 3.2 Residual observations on the implementation

* A close that is cancelled (the task itself cancelled, e.g. by a loop-wide cancel) clears the reference and leaves the engine retryable; probe 4 confirms it. This is the desired behaviour and is not covered by a repository test.
* `assert self._requests is not None` in `_close_transport` is a redundant guard (the caller checks it); under `python -O` it disappears and the attribute error would surface instead. Cosmetic.
* The done callback retrieves a failure that no caller awaits, so a failed close cannot produce an "exception was never retrieved" warning. Good.
* `_started` is not reset when the close raises, because the exception leaves `_stop_all_runs` before `self._started = False`. The next `shutdown()` sets it. Cosmetic, and only visible after a failed close.

**The implementation itself is correct.** The defect is in its test, and in one interaction between the test's failure and the engine's finalization (section 4).

---

## 4. Newly Discovered Defects

### NR-01 - The R-04 regression test is non-deterministic and hangs the session when it fails (HIGH, blocks commit)

**File and function.** `tests/test_engine_shutdown.py`, `test_a_run_and_a_shutdown_race_release_the_transport_once` (line 890 onwards), specifically the `spin_until(lambda: len(closed) == 1, ...)` wait at line 931.

**Evidence.** Running the single test in isolation, repeatedly:

```
run 1 rc=124  (timed out after 40 s, output was only "F")
run 2 rc=124  (timed out after 40 s, output was only "F")
run 3 rc=0    (1 passed, 0.42 s)
run 4 rc=0    (1 passed, 0.34 s)
run 5 rc=124  (timed out after 40 s, output was only "F")
```

and a second batch of three isolated runs where all three produced only `F` and were killed at 20 s. A diagnostic copy of the same sequence, printing the state when the wait is exhausted, shows what happens:

```
RESULT closed=['close'] shutting_down=True runs=0 close_task_done=False   (4 of 6 runs)
RESULT closed=[]        shutting_down=True runs=1 close_task_done=None    (2 of 6 runs)
```

In the failing shape the run has not yet been cancelled and finished, so no close exists, the predicate never becomes true, and the test fails with `AssertionError: the the run's transport close never held`.

**Why it fails.** `spin_until` is a fixed budget of 5000 `asyncio.sleep(0)` yields. The path it waits for is not pure scheduling: shutdown must set the flag, cancel the run, and the run must run its cancellation handler, which persists a cancelled outcome through the database layer, and only then reach the transport release. That involves real I/O, which a zero-delay yield loop does not wait for; 5000 iterations can expire first, depending on machine load. The test therefore passes when the machine is busy elsewhere and fails when it is not, which is the opposite of what a race test should do.

**Why it hangs.** When the test fails, `shutdown` and the run task are still pending and the gate is never set. The session then tears down: `asyncio.runners._cancel_all_tasks` collects the tasks it can see, cancels them, and waits. Cancelling the run task makes it enter its `finally`, where `_execute` calls `_release_transport_if_idle`, which creates `trace-transport-close` and awaits it behind `asyncio.shield`. That new task is not in the set the runner is waiting on, and the run waits for it forever. Recorded with a scratch plugin that dumps tasks which refuse to cancel:

```
=== 1 tasks did not cancel
TASK trace-run-... state=<Task cancelling ...> wait_for=<Future pending cb=[shield._outer_done_callback ...]>
  File "/downloads/trace-osint/app/engine/manager.py", line 596, in _execute
    await self._release_transport_if_idle()
```

**Impact.** A test that fails roughly half the time in isolation and hangs the runner on failure will break any CI job and any reviewer's run. In a full-suite run it usually passes because neighbouring tests give the loop the wall-clock time the test itself refuses to wait for, which is exactly the kind of hidden dependency the directive asked to check.

**Blocks committing.** Yes.

**Recommended correction (described, not implemented).** Two changes, both small:

1. Replace the yield budget with a bounded wall-clock wait on a signal the close itself sets: have `gated_close` set an `asyncio.Event` before it waits on the gate, and use `await asyncio.wait_for(entered.wait(), timeout=5)`. That makes the test wait for the event it actually needs instead of guessing how many loop iterations it takes.
2. Wrap the body in `try/finally` that always sets the gate and then awaits or cancels `shutdown` and `run.task`, so a failure cannot leave pending tasks for the runner to trip over. A test that can hang the session on failure is worse than a test that fails.

### NR-02 - A task created during cancellation is awaited from a `finally` (MEDIUM, does not block by itself)

**File and function.** `app/engine/manager.py`, `_execute` finally (line 596) calling `_release_transport_if_idle`.

**Evidence.** The same dump as above: the run task, already being cancelled, creates `trace-transport-close` and blocks on it. Anything that cancels the whole loop (the test runner, or a process exit path that cancels tasks) sees the run never finish cancelling.

**Impact.** In production the close completes in milliseconds and the window is theoretical; in tests and in any abrupt loop shutdown it is real, and it is what turns a test failure into a hang. The engine's finalization should not be able to block on work it starts while being cancelled.

**Blocks committing.** No, but it should be fixed with NR-01 or immediately after: either create the close task outside the cancelled path (the release already runs at the end of a normal shutdown), or do not await it from the `finally` (fire it and let the done callback record the result), or await it behind a short `wait_for` so cancellation cannot be held hostage.

---

## 5. Findings Addressed and Remaining

| Finding | Status in this review | Evidence |
|---|---|---|
| R-01 README status | **Correct** | Line 7 now reads "Phase 2.1.1R complete, after final verification - the backend engine is implemented and Phase 3 has not started" |
| R-02 README counts | **Correct at 216** | `pytest --collect-only` reports 216; README says 216 in both places. The directive said 215; 216 is the true count after the new test, and the corrections report explains the deviation |
| R-03 D5 description | **Correct** | The section now says `close()` gives up silently on a full queue, the terminal event is still delivered, and the stream never ends; the reproduction line says `TimeoutError`, not `[]`; a correction note records the earlier wording. Verified against a reconstructed pre-fix run |
| R-04 transport release | **Implementation correct, test defective** | Section 3 and NR-01 |
| R-05 duplicate snapshot | **Resolved** | `grep -c 'runs = list(self._runs.values())'` returns 1 |
| R-06 restart lifecycle | **Documented as deferred, does not affect the lifespan** | `app/engine/init.py:26` builds a new engine per application; nothing restarts one in place |
| R-07 task assertion | **Resolved and precise** | Lines 361-362 and 640-641 assert the live set is a subset of {`trace-transport-close`, `trace-run-<id>`} and that the close task is present |
| R-08 path-count discrepancy | **Accounted for** | 26 untracked paths: the original 24 plus two review reports, all named |
| R-09 evidence 09 gap | **Documented** | Note at the end of `phase211r-resolution-evidence/MANIFEST.md` |
| R-10 208 versus 215 | **Documented** | Same manifest note, with the capture time and the reason |

---

## 6. Verification Results

| Command | Result |
|---|---|
| `./.venv/bin/python -m pytest -q` | `216 passed, 1 warning in 14.59s` |
| `./.venv/bin/python -m pytest -q --collect-only` | `216 tests collected in 0.20s` |
| `./.venv/bin/python -m pytest tests/test_engine_shutdown.py -q` | `27 passed, 1 warning in 2.64s` |
| R-04 race test, isolated, repeated | **Non-deterministic: passes and hangs, see NR-01** |
| Failed-close retry test | `1 passed` |
| `compileall -q app scripts` | exit 0 |
| `scripts/import_graph.py` | no import cycles; no router imports |
| `alembic heads` | `0003_engine_tasks (head)` |
| Resolution manifest | 39 rows, 0 problems (SHA-256 and size) |
| Adversarial manifest | 22 rows, 0 problems (SHA-256 and size) |
| Secret scan over the diff and all untracked files | no matches |
| Git state | HEAD unchanged, 11 M / 15 R / 26 ??, index 15 R100, no remote, no stash |

Note on the full-suite figure: it passed in this review, and it passed in the corrections pass. That does not contradict NR-01; the test's timing depends on what else is running, and in the suite the neighbouring tests supply the delay it needs.

---

## 7. PDF and Markdown Consistency

The corrected Markdown now says, correctly, that the pre-fix `close()` could not enqueue its sentinel and that the stream never ended. The PDF still carries the old text; extracted from the file:

```
D5 - a full queue could lose the terminal event
Root cause. close() evicted queued events until the sentinel fit. With one slot and done at the tail,
the terminal event was what got evicted.
```

and in its defect table: "A full single-slot queue lost the terminal event to make room for the close sentinel".

**Decision: keep the PDF as a historical artifact, and do not treat it as the authoritative copy.** Reasons:

* The Markdown is the document that was corrected, and it carries a dated correction note; the PDF is a rendering of the report as captured when the bundle was built, and the manifest records that capture-time digest next to the corrected one, so the divergence is documented rather than silent.
* Overwriting the PDF would destroy the evidence of what was captured and delivered, which the directives explicitly forbid.
* The risk of keeping it is that someone circulates the PDF and repeats the wrong mechanism. That risk is acceptable only while the Markdown is the copy that gets forwarded and the divergence is stated, which the corrections report and this review both do.

**Recommendation (not implemented, not blocking):** when the report is next circulated as a PDF, generate a separately versioned file from the corrected Markdown, for example `PHASE_2_1_1R_ADVERSARIAL_AUDIT_REPORT_v2.pdf`, and leave the original in place. That gives readers a correct PDF without erasing the history.

---

## 8. Is the Changeset Safe to Commit?

No, not yet.

* The production change is sound. The R-04 implementation meets all eight requirements, the two production files are the only production files touched, no secret was introduced, both evidence manifests verify, and all fifteen renames are byte-identical moves.
* The documentation corrections are accurate, with one caveat that the PDF still carries the old D5 text and is retained deliberately.
* The blocking problem is the test that proves R-04: it fails in a large fraction of isolated runs and hangs the session when it does. Committing a changeset whose newest regression test cannot be run reliably would hand the next reviewer a red or hung build for a fix that is actually correct.

One correction, confined to the test file (plus the optional NR-02 hardening), is enough to make this committable. Nothing about the fix itself needs to change.

---

## 9. Final Decision

**CHANGES_REQUIRED**

The single blocking item is NR-01: make the R-04 regression test deterministic and incapable of hanging the session (bounded wall-clock wait on the close, and a `finally` that always releases the gate and settles the tasks). NR-02 should be considered at the same time, since it is the mechanism that converts a test failure into a hang.

Everything else in the changeset was verified in this review: the R-04 implementation is correct under independent concurrency analysis, R-01, R-02, R-03, R-05, R-07, R-08, R-09 and R-10 are addressed and accurate, R-06 is properly deferred with no effect on the current lifespan, the suite passes at 216 tests, the static checks are clean, the evidence verifies, and no secret is present.

No repository file was modified, nothing was staged, committed or pushed, no reset, checkout, rebase, clean or stash was run, Phase 3 was not started, and this report is the only file this review created.
