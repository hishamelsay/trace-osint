# TRACE OSINT - Phase 2.1.1R Independent Pre-Commit Review

Reviewer: independent technical reviewer (no implementation role in this changeset).
Date: 2026-12-05, 15:12 EET.
Repository: `/downloads/trace-osint`, branch `main`, HEAD `9352bd70137dbb1ce3b0778c7e0d7b0f8653c990`.
Mode: review-only. No file in the repository was modified, staged, unstaged, committed, reset, checked out, rebased or cleaned. This document is the only file this review created.

Decision: **APPROVED_WITH_NON_BLOCKING_FINDINGS**.

---

## 1. Executive Summary

The uncommitted Phase 2.1.1R changeset was reviewed as a whole: the six production fixes (D1-D6) in `app/engine/manager.py` and `app/engine/events.py`, the seven regression tests added to `tests/test_engine_shutdown.py`, the two documentation amendments, the regenerated verification evidence, the fifteen staged renames, and the reports that describe all of it.

What the review found:

* All six fixes are present in the working tree and all seven regression tests are present. The two production files are the only production files touched.
* The test suite passes in this review: `215 passed` on a full run, `215` collected, and the shutdown module passed `26` tests in five consecutive runs.
* The regression tests were not merely re-run. Each was executed against the pre-fix code (HEAD) in an isolated copy of the repository outside the working tree: six of the seven failed there and all seven pass in the working tree, so the tests discriminate old behaviour from new.
* Because two of those seven fail on the old code only through a missing attribute (`run.settled`, `stats()["unrouted"]`), three additional symptom probes were written against the *behaviour* rather than the new names, and they fail on the pre-fix code and pass on the current code as well. D1-D6 are therefore independently validated, not taken on trust.
* The changeset is safe to commit. No critical or high-severity defect was found in the fixes, and no unrelated production change was introduced.

What the review did not accept on trust, and what it found:

* The previous audit's description of D5 is wrong in its root cause and in its stated reproduction result. It says `close()` evicted queued events until the sentinel fit and that the pre-fix test returned `[]`. The pre-fix `close()` never evicts, and the pre-fix symptom is a stream that never ends (a timeout), not an empty list. The defect is real and the fix is right; the report text is not. (R-03)
* The transport release added by the fixes can run twice. A run that is finishing while `shutdown()` is waiting can enter `_release_transport_if_idle` at the same moment as `shutdown()`, because the `_transport_closed` flag is set only after `await aclose()`. Reproduced: the HTTP manager was closed twice. (R-04)
* `README.md` states "Phase 1.2 complete" as the current status, and gives the suite as 208 tests while the tree collects 215. (R-01, R-02)

Findings by severity: **CRITICAL 0, HIGH 0, MEDIUM 3, LOW 4, INFORMATIONAL 3**. None blocks the commit.

---

## 2. Review Scope

### 2.1 What was reviewed

| Area | Paths | How |
|---|---|---|
| Production changes | `app/engine/manager.py`, `app/engine/events.py` | Full diff read line by line, then read in full in the working tree, then exercised |
| Regression tests | `tests/test_engine_shutdown.py` (366 added lines, 26 tests) | Read in full, run in the working tree, run against HEAD code in an isolated copy |
| Documentation | `README.md`, `docs/decisions.md`, `docs/engine.md` | Diff read, claims checked against code and against the suite |
| Evidence, resolution bundle | `phase211r-resolution-evidence/` (18 untracked files, 15 staged renames, 1 modified text file, 1 modified generator, 3 modified JSON results) | Every file's SHA-256 and size recomputed against `MANIFEST.md` |
| Evidence, adversarial bundle | `phase211r-adversarial-audit-evidence/` (20 untracked files) | Every file's SHA-256 and size recomputed against `MANIFEST.md` |
| Reports | `reports/PHASE_2_1_1R_ADVERSARIAL_AUDIT_REPORT.md` and its `.pdf`, `reports/PHASE_2_1_1R_FINAL_VERIFICATION_REPORT.md` and its `.pdf`, `reports/FULL_PROJECT_EXECUTION_HANDOVER_REPORT.md` | Claims spot-checked against the code, the evidence and the live repository state |
| Git state | index, working tree, renames, stash, remotes | `git status --porcelain=v1`, `git diff HEAD`, `git diff --cached`, `git diff --cached --summary`, `git stash list`, `git remote -v` |

### 2.2 Commands executed

Non-destructive inspection and test commands only:

```
git rev-parse HEAD, git log --oneline -3, git status --porcelain=v1,
git diff HEAD --stat, git diff HEAD -- <paths>, git diff --cached --stat,
git diff --cached --name-status, git diff --cached --summary,
git stash list, git remote -v, git ls-files --others --exclude-standard
./.venv/bin/python -m pytest -q
./.venv/bin/python -m pytest -q --collect-only
./.venv/bin/python -m pytest tests/test_engine_shutdown.py -q      (five consecutive runs)
./.venv/bin/python -m pytest tests/test_engine_shutdown.py -q -k '<the seven new tests>'
./.venv/bin/python -V
sha256sum, stat, wc, grep, sed  (evidence and manifest verification)
```

### 2.3 How the pre-fix comparison was done without touching the tree

The working tree had to stay exactly as found, and reverting the fixes inside it was forbidden. The comparison was therefore made in a copy:

1. `app/`, `tests/`, `scripts/`, `migrations/`, `pyproject.toml` and `.venv/` were copied to `/tmp/rev-copy`.
2. `git show HEAD:app/engine/manager.py` and `git show HEAD:app/engine/events.py` were written into the copy, giving the copy the pre-fix production code with the current tests.
3. The seven regression tests and three additional probes were run there (red), then the two current files were copied back in and everything was run again (green).
4. The full suite was also run in the copy with the current code: `215 passed`.

Nothing in `/downloads/trace-osint` was read from or written to by that procedure except read-only `git show` and the final `cp` of two source files out of it. The probe files live only in `/tmp/rev-copy/tests/` and are not part of the repository.

### 2.4 Out of scope

Phase 3, feature work, refactoring, performance tuning, and any change to the fixes themselves. Findings below are described, not implemented.

---

## 3. Repository State Before Review

| Item | Value |
|---|---|
| Branch | `main` |
| HEAD | `9352bd70137dbb1ce3b0778c7e0d7b0f8653c990` (`9352bd7 Phase 2.1.1R: keep the independent review package in the repository`) |
| HEAD commit date | 2026-12-05 09:56:55 +0200 |
| Previous commits | `4728d00` findings resolution: evidence bundle, manifest and report; `52f1220` findings: safe shutdown policy, one terminal event, deterministic race test |
| Working tree | 11 modified, 15 renamed (staged), 24 untracked paths |
| `git diff HEAD --stat` | `26 files changed, 756 insertions(+), 112 deletions(-)` |
| `git diff --cached` | `15 files changed, 0 insertions(+), 0 deletions(-)`, all `R100` |
| Stash | empty |
| Remotes | none (`git remote -v` prints nothing) |
| Python | 3.12.16 |
| Suite size | 215 tests in 20 test modules |

Verbatim status shape before the review:

```
$ git status --porcelain=v1 | awk '{print $1}' | sort | uniq -c
     24 ??
     11 M
     15 R

$ git diff HEAD --stat | tail -1
 26 files changed, 756 insertions(+), 112 deletions(-)

$ git diff --cached --summary | head -3
 rename phase211r-resolution-evidence/{ => prior_bundle}/01_pytest_full.txt (100%)
 rename phase211r-resolution-evidence/{ => prior_bundle}/02_lifecycle_and_shutdown_tests.txt (100%)
 rename phase211r-resolution-evidence/{ => prior_bundle}/03_security_subset.txt (100%)
```

Note on the count: the directive names 23 untracked paths; the tree holds 24. The 24th is `reports/FULL_PROJECT_EXECUTION_HANDOVER_REPORT.md`, created by the previous directive. See R-08.

---

## 4. Complete Changeset Inventory

### 4.1 Tracked files with content changes (11)

| File | Changed lines (diffstat) | What it is |
|---|---|---|
| `README.md` | 4 | Test counts 203 -> 208 |
| `app/engine/events.py` | 30 | D5 and D6 fixes |
| `app/engine/manager.py` | 109 | D1, D2, D3, D4 fixes and the partial-shutdown policy |
| `docs/decisions.md` | 49 | Three amendment entries |
| `docs/engine.md` | 30 | Shutdown and SSE sections updated |
| `phase211r-resolution-evidence/13_batch_rss.txt` | 81 | Regenerated benchmark output |
| `phase211r-resolution-evidence/build_manifest.py` | 87 | Manifest generator update |
| `phase211r-resolution-evidence/data/cancellation.json` | 62 | Regenerated raw results |
| `phase211r-resolution-evidence/data/e2e_dispatch_only.json` | 8 | Regenerated raw result |
| `phase211r-resolution-evidence/data/e2e_full_lifecycle.json` | 42 | Regenerated raw results |
| `tests/test_engine_shutdown.py` | 366 | Seven new tests, one new worker class, two existing tests strengthened |

Production code is confined to `app/engine/events.py` and `app/engine/manager.py`. Nothing else under `app/` changed.

### 4.2 Staged renames (15, all R100)

```
phase211r-resolution-evidence/{ => prior_bundle}/01_pytest_full.txt
phase211r-resolution-evidence/{ => prior_bundle}/02_lifecycle_and_shutdown_tests.txt
phase211r-resolution-evidence/{ => prior_bundle}/03_security_subset.txt
phase211r-resolution-evidence/{ => prior_bundle}/04_import_graph.txt
phase211r-resolution-evidence/{ => prior_bundle}/05_migrations.txt
phase211r-resolution-evidence/{ => prior_bundle}/06_e2e_full_lifecycle_5k.txt
phase211r-resolution-evidence/{ => prior_bundle}/07_e2e_full_lifecycle_20k.txt
phase211r-resolution-evidence/{ => prior_bundle}/08_e2e_full_lifecycle_50k.txt
phase211r-resolution-evidence/{ => prior_bundle}/09_e2e_dispatch_only_50k.txt
phase211r-resolution-evidence/{ => prior_bundle}/10_e2e_batch_sweep.txt
phase211r-resolution-evidence/{ => prior_bundle}/11_cancellation_stress.txt
phase211r-resolution-evidence/{ => prior_bundle}/12_planning_benchmark.txt
phase211r-resolution-evidence/{ => prior_bundle}/14_git_status.txt
phase211r-resolution-evidence/{ => prior_bundle}/16_secrets_scan.txt
phase211r-resolution-evidence/{ => prior_bundle}/MANIFEST.md
```

Every rename is 100 percent similarity: the bytes are preserved, the earlier delivery's evidence is moved rather than edited. `prior_bundle/` holds exactly these 15 files.

### 4.3 Untracked paths (24, 43 files)

| Group | Paths | Files |
|---|---|---|
| `phase211r-adversarial-audit-evidence/` | 1 directory | 20 |
| `phase211r-resolution-evidence/` new files | 18 | 18 |
| `reports/` new files | 5 | 5 |

The five new reports are `PHASE_2_1_1R_ADVERSARIAL_AUDIT_REPORT.md` and `.pdf`, `PHASE_2_1_1R_FINAL_VERIFICATION_REPORT.md` and `.pdf`, and `FULL_PROJECT_EXECUTION_HANDOVER_REPORT.md`.

### 4.4 Fix-to-test map

| Defect | Production location | Regression test |
|---|---|---|
| D1 | `manager.py` `_execute` finally, `_publish_done` | `test_a_run_settles_even_when_its_terminal_event_cannot_be_published` |
| D2 | `manager.py` `_publish_done` | `test_a_failed_terminal_publish_still_ends_the_stream` |
| D3 | `manager.py` `submit`, `_stop_all_runs` | `test_a_run_submitted_while_shutdown_starts_is_still_stopped` |
| D4 | `manager.py` `shutdown`, `_stop_all_runs` | `test_concurrent_shutdown_calls_close_the_transport_once` |
| D5 | `events.py` `Subscription.close`, `Subscription.stream` | `test_a_terminal_event_survives_a_full_single_slot_queue` |
| D6 | `events.py` `EventBus.publish`, `EventBus.stats` | `test_a_publish_with_no_subscriber_is_counted_as_unrouted` |

The seventh new test, `test_a_failed_transport_close_is_retried_by_a_later_shutdown`, is a guard rather than a discriminator: it passes on the pre-fix code too (section 6.3).

---

## 5. D1-D6 Independent Review

Each defect was reviewed in four steps: the failure mode as the previous audit states it, the current implementation, the regression test, and a run of that test (and where needed a behaviour probe) against the pre-fix code. The pre-fix code is `git show HEAD:...`, which is the same code the audit examined, because the fixes are uncommitted.

### 5.1 D1 - a failed terminal publish skipped the run's bookkeeping

**Original failure mode.** `_execute`'s `finally` called `tracker.finish`, `_publish_done`, the counter and `_forget` in one unguarded sequence. A fan-out that raised on the `done` event aborted the rest: the run stayed registered, `_completed_runs` did not move, the transport was never released.

**Current implementation.** `app/engine/manager.py`, `_execute` finally (around lines 545-565):

```python
            try:
                snapshot = tracker.finish(final)
                self._publish_done(run, snapshot)
            finally:
                run.settled = True
                self._completed_runs += 1
                self._forget(investigation_id, run)
                try:
                    await self._release_transport_if_idle()
                except Exception:
                    logger.exception(...)
```

The bookkeeping is in a nested `finally`, so no exception from the publish can skip it. `run.settled` is the flag shutdown later reads to decide whether a run recorded its own ending.

**Test.** `test_a_run_settles_even_when_its_terminal_event_cannot_be_published` installs a bus whose `done` publish raises and asserts `run.settled`, `active_runs == 0`, `_completed_runs == 1` and the persisted rows.

**Detection evidence.** Against HEAD code the test fails:

```
>       assert run.settled is True
E       AttributeError: '_Run' object has no attribute 'settled'
```

That failure is structural (the attribute is new), so the *behaviour* was probed separately. A probe asserting only the symptom (`engine.active_runs == 0` after the task ended) fails on the pre-fix code with the original defect visible:

```
E       AssertionError: the run stayed registered after its terminal publish raised
E       assert 1 == 0
E        +  where 1 = <app.engine.manager.InvestigationEngine object at 0x...>.active_runs
```

and passes on the current code. The defect is real, the test detects it, and the probe confirms the detection is behavioural and not merely the presence of a new attribute.

**New failure modes introduced.** If `tracker.finish` itself raised, `snapshot` would be unbound and the run task would end with a `NameError` after the bookkeeping still ran. `tracker.finish` is pure arithmetic over counters and cannot raise for a valid tracker, so this is acceptable; it is noted for completeness, not as a finding.

**Edge cases checked.** `_publish_done` now sets `done_published` before publishing, so a second call still returns early even when the first raised; the bus is closed in the `finally` either way, so the stream ends exactly once.

**Verdict: valid fix, valid test, independently confirmed.**

### 5.2 D2 - a failed terminal publish left the stream open

**Original failure mode.** The same raising fan-out also skipped `self._bus.close(...)`, so subscribers never received an ending.

**Current implementation.** `_publish_done` (around line 648):

```python
        if run.done_published:
            return
        run.done_published = True
        try:
            self._bus.publish(run.investigation_id, {"event": "done", "data": snapshot.to_dict()})
        except Exception:
            logger.exception("could not publish the terminal event; the stream is closed anyway", ...)
        finally:
            self._bus.close(run.investigation_id)
```

**Test.** `test_a_failed_terminal_publish_still_ends_the_stream` subscribes to a raising bus, calls `_publish_done`, and asserts the drained events are `["snapshot"]` and the bus holds no subscribers.

**Detection evidence.** Against HEAD code:

```
>       events = await drain(subscription, timeout=2.0)
E       asyncio.exceptions.CancelledError
E       TimeoutError
```

The stream never ends on the pre-fix code, which is exactly the defect. It passes on the current code.

**New failure modes introduced.** `close()` is now unconditional even when the publish failed, which is the intended trade: a subscriber may miss the `done` payload but is never left hanging. `_publish_done` swallows only `Exception`, so `CancelledError` still propagates, which is correct.

**Verdict: valid fix, valid test, independently confirmed.**

### 5.3 D3 - a run could be registered after shutdown

**Original failure mode.** `submit` checked `_shutting_down` before taking `_lock`. A submit already past that check could finish `_prepare_plan` after shutdown had closed the transport and marked itself complete, then register a run that no later shutdown would cancel.

**Current implementation.** `submit` re-checks the flag under `_lock`, and the run's task is created under the same lock (around lines 446-480):

```python
        async with self._lock:
            if self._shutting_down:
                raise EngineShutdown("the engine is shutting down")
            ...
            self._runs[investigation_id] = run
            run.task = asyncio.create_task(
                self._execute(run, plan), name=f"trace-run-{investigation_id}"
            )
```

and `_stop_all_runs` sets the flag and takes its snapshot under the same lock:

```python
        async with self._lock:
            self._shutting_down = True
            runs = list(self._runs.values())
```

Registration and the shutdown snapshot are therefore mutually exclusive: a submit either registers before the snapshot and is cancelled by that shutdown, or sees the flag and raises.

**Test.** `test_a_run_submitted_while_shutdown_starts_is_still_stopped` gates `_prepare_plan`, starts a shutdown, releases the plan, and asserts `active_runs == 0` with the investigation cancelled.

**Detection evidence.** Against HEAD code:

```
>       assert engine.active_runs == 0
E       assert 1 == 0
```

which is the original defect reproduced. It passes on the current code.

**New failure modes introduced.** Holding `_lock` across `create_task` is safe because `create_task` only schedules; the new task cannot run until the loop is next free, which is after the lock is released. No re-entrancy deadlock was observed in any test.

**Edge cases checked.** A task cancelled before its coroutine ever runs leaves `settled` False; shutdown then persists it as cancelled and publishes its terminal event, which is the intended path and is covered by the existing lifecycle tests.

**Verdict: valid fix, valid test, independently confirmed.**

### 5.4 D4 - concurrent shutdowns closed the transport twice

**Original failure mode.** Two callers could both pass the `_shutdown_complete` check before either set it, and both walk the registry and close the transport.

**Current implementation.** `shutdown()` runs the policy under `_shutdown_guard` and re-checks completion inside it:

```python
        if self._shutdown_complete:
            return
        async with self._shutdown_guard:
            if self._shutdown_complete:
                return
            await self._stop_all_runs()
```

**Test.** `test_concurrent_shutdown_calls_close_the_transport_once` gates `aclose`, starts a second shutdown while the first is inside it, and asserts one close.

**Detection evidence.** Against HEAD code:

```
>       assert len(closed) == 1
E       assert 2 == 1
E        +  where 2 = len([1, 1])
```

The defect is reproduced exactly as the audit described. It passes on the current code.

**New failure modes introduced.** None found for the two-shutdown case. A related path is *not* covered by the guard and is reported as R-04: a run's own release can overlap the shutdown's release.

**Verdict: valid fix, valid test for the case it names; the guard does not cover the run-versus-shutdown path.**

### 5.5 D5 - a full queue could lose the terminal event

**Original failure mode, as the audit states it.** "`close()` evicted queued events until the sentinel fit. With one slot and `done` at the tail, the terminal event was what got evicted." Reproduction, as the audit states it: "fails before: `[]` instead of `['done']`".

**That description does not match the pre-fix code.** `git show HEAD:app/engine/events.py` has:

```python
    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._bus._detach(self)
        try:
            self._queue.put_nowait(_CLOSE)
        except asyncio.QueueFull:  # pragma: no cover - defensive
            pass
```

`close()` never evicts anything; it gives up when the queue is full. Eviction happens in `_push`, on a later event, not on close.

**What the pre-fix behaviour actually is.** With `queue_size=1`, subscribe, publish `progress`, publish `done`, then `close()`: the queue holds `done`, the sentinel cannot be enqueued, and `stream()` has no other ending, so it heartbeats forever. Reproduced against HEAD code:

```
>       await asyncio.wait_for(collect(), timeout=1.0)
E       TimeoutError
```

The terminal event is not lost; it is delivered and then never followed by an ending, so a real SSE client would hold the connection open forever after the run ended. The defect is real and arguably worse than described; the report's root cause and its "fails before" line are both inaccurate. Recorded as R-03.

**Current implementation.** `close()` offers the sentinel without evicting, and `stream()` ends on closed-and-empty:

```python
    def close(self) -> None:
        ...
        try:
            self._queue.put_nowait(_CLOSE)
        except asyncio.QueueFull:
            pass

    async def stream(self) -> AsyncIterator[dict[str, Any]]:
        try:
            while True:
                if self._closed and self._queue.empty():
                    return
                ...
```

**Test.** `test_a_terminal_event_survives_a_full_single_slot_queue` and, for the wider case, `test_a_closed_stream_ends_even_when_its_queue_is_full`.

**Detection evidence.** Against HEAD code the test fails with the timeout above; against the current code it passes, and the last event a full queue yields is `done`.

**New failure modes introduced.** The closed-and-empty check runs before the queue read, so a subscriber that is closed with events still queued drains them and then ends, which is the intended order. A closed subscription is detached from the bus first, so no event can arrive after the check. No path was found where the new ending truncates a queued event.

**Verdict: fix valid and test valid; the previous audit's write-up of the defect is inaccurate.**

### 5.6 D6 - events with no subscriber were unaccounted for

**Original failure mode.** `publish` incremented `published` and iterated an empty subscriber set, so an event that reached nobody was invisible.

**Current implementation.** `EventBus.publish` counts it and `stats()` reports it:

```python
        self._published += 1
        subscribers = self._subscribers.get(investigation_id, ())
        if not subscribers:
            self._unrouted += 1
            return
```

**Test.** `test_a_publish_with_no_subscriber_is_counted_as_unrouted` publishes before subscribing and after closing, and asserts `unrouted == 2`, `published == 2`, `dropped == 0`.

**Detection evidence.** Against HEAD code:

```
>       assert stats["unrouted"] == 2
E       KeyError: 'unrouted'
```

Structural, so a behaviour probe was run as well: on the pre-fix code, an event published with no subscriber leaves `stats()` showing `published` with no way to account for it, and the probe fails with "an event with no subscriber is not accounted for"; on the current code it passes.

**New failure modes introduced.** An event published to an investigation whose subscribers have all detached is now counted as unrouted rather than silently published, which is the intended accounting. `dropped` still sums per-subscriber drops, so `published = routed + unrouted` and `dropped <= routed` hold.

**Verdict: valid fix, valid test, independently confirmed.**

### 5.7 D1-D6 summary

| Defect | Fix present | Test present | Test discriminates pre-fix code | Behaviour confirmed by probe | Verdict |
|---|---|---|---|---|---|
| D1 | Yes | Yes | Yes (attribute) plus probe (behaviour) | Yes | Valid |
| D2 | Yes | Yes | Yes (timeout on pre-fix) | n/a | Valid |
| D3 | Yes | Yes | Yes (`1 == 0`) | n/a | Valid |
| D4 | Yes | Yes | Yes (`2 == 1`) | n/a | Valid, scope limited (R-04) |
| D5 | Yes | Yes | Yes (timeout on pre-fix) | Yes | Valid, report text wrong (R-03) |
| D6 | Yes | Yes | Yes (KeyError) plus probe | Yes | Valid |

---

## 6. Regression Test Quality Assessment

### 6.1 Are the tests deterministic?

The seven new tests use event gates (`asyncio.Event`), bounded `asyncio.sleep(0)` yields and `spin_until` with an attempt cap, not wall-clock sleeps, with two exceptions that need a real interval because they exercise the shutdown grace window (`engine_shutdown_grace_seconds = 0.05`) and the heartbeat (0.05 s). Those are short but they are timing-dependent by nature, and they are bounded by explicit `wait_for` timeouts rather than unbounded waits.

Empirical check: the whole shutdown module was run five consecutive times.

```
26 passed, 1 warning in 2.61s
26 passed, 1 warning in 2.63s
26 passed, 1 warning in 2.65s
26 passed, 1 warning in 2.65s
26 passed, 1 warning in 2.64s
```

No flake, and the run time is stable to within 40 ms, which suggests the tests are not sitting on a race boundary. The previous audit's bundle records eight consecutive runs of the same file with `failed_iterations=0`; that is historical, not reproduced here, but it agrees with what this review observed.

### 6.2 Do the seven tests detect their defects?

| Test | Pre-fix result (isolated copy) | Failure on pre-fix code | Current result |
|---|---|---|---|
| `test_a_run_settles_even_when_its_terminal_event_cannot_be_published` | FAIL | `AttributeError: '_Run' object has no attribute 'settled'` | PASS |
| `test_a_failed_terminal_publish_still_ends_the_stream` | FAIL | `TimeoutError` in `drain` | PASS |
| `test_a_run_submitted_while_shutdown_starts_is_still_stopped` | FAIL | `assert 1 == 0` on `active_runs` | PASS |
| `test_concurrent_shutdown_calls_close_the_transport_once` | FAIL | `assert 2 == 1` on closes | PASS |
| `test_a_terminal_event_survives_a_full_single_slot_queue` | FAIL | `TimeoutError` in `drain` | PASS |
| `test_a_publish_with_no_subscriber_is_counted_as_unrouted` | FAIL | `KeyError: 'unrouted'` | PASS |
| `test_a_failed_transport_close_is_retried_by_a_later_shutdown` | PASS | none: the behaviour already existed | PASS |

Six of seven discriminate. The seventh is a guard, not a discriminator: at HEAD a raising `aclose()` already left `_shutdown_complete` False, so a second `shutdown()` retried. It is still worth keeping, because the fix moved the completion flag and could plausibly have broken the retry, but it should not be counted as evidence that a defect was fixed.

### 6.3 Test quality observations

* The tests reach into private state (`engine._runs`, `engine._requests.aclose`, `engine._forget`). This is normal for lifecycle tests in this repository and is documented in the module, but it means a rename of any of those attributes silently breaks the tests rather than the code they protect.
* `test_a_settled_run_is_not_relabelled_by_shutdown` deliberately monkeypatches `_forget` to keep a finished run registered. That is a fair way to pin a narrow race without racing, and the docstring says so.
* One existing assertion was relaxed (R-07): `test_the_transport_is_closed_only_after_every_run_has_stopped` moved from `seen == [[]]` to `len(seen) == 1 and all(name.startswith("trace-run-"))`. The new form is justified, since the run that closes the transport is itself a live `trace-run-*` task, but it can no longer detect a second leaked run task at close time.
* No test was deleted or skipped, and no test was weakened anywhere else in the diff.

---

## 7. Concurrency and Shutdown Review

### 7.1 Scenarios examined

| Scenario | Where it is handled | Result |
|---|---|---|
| Exception safety of a run's final bookkeeping | `_execute` nested `finally` | Correct: registry, counter, transport release all run |
| Cancellation safety of a run's final bookkeeping | `_execute` finally | Mostly correct; the release await itself is cancellable, see R-04 |
| Concurrent submit and shutdown | `_lock` around flag, snapshot, registration and task creation | Correct |
| Multiple concurrent shutdown calls | `_shutdown_guard` | Correct for shutdown versus shutdown |
| Shutdown versus a run that is finishing | `_release_transport_if_idle` from both sides | **Defect: both can close the transport (R-04)** |
| Terminal-event delivery | `_publish_done` try/finally | Correct: exactly one `done`, stream always closed |
| Full subscriber queue | `close()` does not evict; `stream()` ends on closed-and-empty | Correct |
| Run with no subscribers | `publish` counts unrouted | Correct accounting |
| Subscribing to a finished investigation | `subscribe` pushes `done` and closes | Correct: no hanging stream |
| HTTP transport cleanup | `_release_transport_if_idle` | Closed once in the ordinary paths, twice in the R-04 path |
| Settlement and persistence consistency | `settled` flag, `_stop_persisted` only when not settled | Correct: no double persistence, no relabelling of a finished run |

### 7.2 R-04 in detail

`_release_transport_if_idle` (`manager.py`, around line 344) is reached from two places: `_stop_all_runs`, under `_shutdown_guard`, and `_execute`'s `finally`, under no lock at all. It decides with:

```python
        if (not self._shutting_down or self._runs or self._transport_closed or self._requests is None):
            return
        await self._requests.aclose()
        self._transport_closed = True
```

`_transport_closed` is set only after the await, so two callers that arrive before either await returns both close.

Reproduced with a probe in the isolated copy (grace window 0.05 s, `aclose` gated):

```
closes=2 shutdown_complete_while_task_alive=False task_alive_then=False final_active_runs=0
E       AssertionError: the transport was closed 2 times
E       assert 2 == 1
E        +  where 2 = len([1, 1])
```

The sequence is: the run is cancelled, its `finally` settles it, forgets it and enters the release; shutdown's first wait times out because the task is still inside that await; shutdown cancels the task again, which aborts the run's `aclose()` mid-flight; shutdown then finds the registry empty and enters the release itself, closing a second time.

Impact: `httpx.AsyncClient.aclose()` tolerates a second call, so nothing leaks and nothing crashes today; but the run's final cleanup can be cancelled half-way, and the documented guarantee ("the transport is closed once") does not hold on this path even though `test_concurrent_shutdown_calls_close_the_transport_once` suggests it does. In the same path the error log line "a run did not stop inside the shutdown window and was left active" can be emitted while the registry is already empty, which reads as a contradiction in the logs.

### 7.3 R-05 and R-06

* `_stop_all_runs` reads the registry twice (lines 257 and 258). The second read is outside `_lock`, so the snapshot actually used is not the one the docstring says is taken under the lock. Harmless today, because `submit` cannot register after the flag is set, but it is dead code that weakens the documented invariant.
* `start()` resets `_started`, `_shutting_down` and `_shutdown_complete`, but not `_transport_closed`, and `submit` rebuilds the request manager only when it is `None`. Reproduced: after `shutdown()` then `start()`, `transport_closed=True, shutting_down=False, started=True`, so the engine accepts work and runs it on a closed HTTP client. Not reachable through the application lifespan as written (a new engine is constructed per process), and not introduced by this changeset, but it is a real trap for any code that restarts an engine in place.

---

## 8. Evidence and Rename Integrity

### 8.1 Manifest verification

Every row of both manifests was recomputed with `sha256sum` and `stat`:

| Bundle | Rows | Hash and size matches | Mismatches |
|---|---|---|---|
| `phase211r-resolution-evidence/MANIFEST.md` | 39 | 39 (including `reports/PHASE_2_1_1R_FINAL_VERIFICATION_REPORT.md`, `b640d249...`) | 0 |
| `phase211r-adversarial-audit-evidence/MANIFEST.md` | 22 | 22 (including `reports/PHASE_2_1_1R_ADVERSARIAL_AUDIT_REPORT.md`, `d3399cfc...`) | 0 |

The report files the manifests reference are unchanged since capture, and no evidence file has drifted from its recorded digest.

### 8.2 Renames

Fifteen renames, all `R100`, staged, `0 insertions(+), 0 deletions(-)`. `prior_bundle/` holds exactly the fifteen moved files. No file was left behind at the old path, and no two files were merged or duplicated.

### 8.3 Missing or unexplained evidence

* The resolution bundle has no `09_*` file. Its numbering runs 00-08, 10-16, and the `MANIFEST.md` does not say why 09 is absent. Nothing appears lost (the batch sweep lives in `data/e2e_batch_sweep.json`, the dispatch-only run in `05_dispatch_only_benchmark.txt`), but a reader comparing this bundle with the adversarial bundle, which does have a `09_report_consistency_audit.txt`, will notice the gap. R-09.
* The resolution bundle's `14_full_regression_suite.txt` records `208 passed`. That is the suite as it stood at the bundle's capture time (13:02); the tree now collects 215, because the seven regression tests were added afterwards. The `MANIFEST.md` timestamps the capture, so the file is honest, but the number disagrees with the suite a reader would run today. R-10.

### 8.4 Do the reports contradict the repository?

| Claim | Source | Status |
|---|---|---|
| 215 tests pass; the shutdown file has 26 | adversarial audit report, lines 11, 45, 622 | Accurate: reproduced |
| The suite went from 208 to 215 | adversarial audit report, line 633 | Accurate |
| `_shutdown_complete` is set only when no run is left | `docs/decisions.md` amendment | Accurate for the registry, but see R-04 for a task that outlives its registry entry |
| A second `shutdown()` retries the cleanup | `docs/engine.md` | Accurate for the stuck-run path |
| D5 root cause: `close()` evicted queued events | adversarial audit report, line 331 | **Inaccurate: R-03** |
| D5 pre-fix symptom: `[]` instead of `['done']` | adversarial audit report, line 371 | **Inaccurate: the pre-fix symptom is a timeout** |
| README: 208 tests | `README.md` lines 77 and 85 | **Stale: the tree collects 215. R-02** |
| README: current status "Phase 1.2 complete" | `README.md` line 7 | **Stale: the repository is at Phase 2.1.1R. R-01** |

### 8.5 Unrelated changes

None. The diff outside `app/` is documentation, evidence and tests. The three modified JSON result files and the modified benchmark text file are regenerated outputs of the same harnesses, and their new digests are the ones recorded in the manifest, so they were regenerated before the manifest was written, not edited afterwards.

---

## 9. Security Review

* **No secrets introduced.** The full working diff and every untracked file were scanned for API keys, bearer tokens, private keys, AWS access key IDs, GitHub tokens and `sk-` style keys. No match. The bundle's own `prior_bundle/16_secrets_scan.txt` records the same conclusion for the earlier delivery.
* **No new attack surface.** The changeset adds no route, no dependency, no network call and no configuration key. `app/engine/events.py` and `app/engine/manager.py` are internal; the SSE route is unchanged.
* **SSRF and pinning protections untouched.** `tests/test_engine_pinning.py`, `tests/test_engine_network.py`, `tests/test_engine_retry_after.py`, `tests/test_engine_requests.py` and `tests/test_migrations.py` are unmodified by this changeset and pass in the current suite.
* **No data exposure.** The terminal-event path publishes the same snapshot it published before; the new `unrouted` counter is an integer in `stats()`. Nothing new is logged that contains a target value.
* **Evidence files.** The bundles contain source dumps and benchmark output only. `13_complete_final_diff.txt` reproduces the diff, which contains no credentials.

---

## 10. Test Results

### 10.1 Reproduced during this review (working tree, current code)

| Command | Result |
|---|---|
| `./.venv/bin/python -m pytest -q` | `215 passed, 1 warning in 15.49s` |
| `./.venv/bin/python -m pytest -q --collect-only` | `215 tests collected in 0.20s` |
| `./.venv/bin/python -m pytest tests/test_engine_shutdown.py -q` (five runs) | `26 passed` each time, 2.61-2.65 s |
| the seven new tests by name | `7 passed, 19 deselected, 1 warning in 0.59s` |

### 10.2 Reproduced in the isolated copy

| Run | Code in the copy | Result |
|---|---|---|
| the seven new tests | pre-fix (HEAD) | `6 failed, 1 passed` |
| three behaviour probes | pre-fix (HEAD) | `3 failed` |
| the seven new tests | current | `7 passed` |
| three behaviour probes | current | `3 passed` |
| full suite | current | `215 passed, 1 warning in 15.94s` |

### 10.3 Historical, not reproduced here

| Figure | Source | Note |
|---|---|---|
| 208 passed | `phase211r-resolution-evidence/14_full_regression_suite.txt`, captured 13:02 | Suite before the seven tests existed |
| 215 passed, shutdown file 26, eight consecutive determinism runs | `phase211r-adversarial-audit-evidence/11_full_test_suite.txt` | Agrees with this review's own runs |
| 19 passed in the shutdown file | `phase211r-resolution-evidence/03_shutdown_regression_tests.txt` | Same file before the seven tests |
| 5k, 20k and 50k lifecycle benchmarks | `04_full_lifecycle_benchmarks.txt`, `05_dispatch_only_benchmark.txt` | Not re-run; they need minutes of wall clock and are outside a review's remit |

### 10.4 Nothing that could not be reproduced

Every test this review attempted ran. No test was skipped, and no test needed a change to run.

---

## 11. Findings by Severity

Summary: **CRITICAL 0, HIGH 0, MEDIUM 3, LOW 4, INFORMATIONAL 3**.

### R-01 - README's current status contradicts the repository (MEDIUM)

* **File and location.** `README.md`, line 7.
* **Evidence.** The line reads `**Current status: Phase 1.2 complete - backend foundation only.**`, while the same file documents the asynchronous engine from line 118 onwards and the repository ships `app/engine/`, `docs/engine.md` and the Phase 2.1.1R reports.
* **Reproduction.** Open `README.md` at line 7 and compare with `git log --oneline -3`.
* **Impact.** A reviewer or a reader arriving at the repository is told the project has no engine. The claim is pre-existing, not introduced by this changeset, but this changeset edits the same file and would carry the wrong statement forward.
* **Blocks committing.** No.
* **Recommended correction (not implemented).** Replace the status line with the true phase (2.1.1R complete, engine implemented, Phase 3 not started), or add an explicit note that the line is historical.

### R-02 - README's test counts are stale (LOW)

* **File and location.** `README.md`, lines 77 and 85 (`208 tests`).
* **Evidence.** `pytest -q --collect-only` reports `215 tests collected`; `pytest -q` reports `215 passed`.
* **Reproduction.** `./.venv/bin/python -m pytest -q --collect-only | tail -1`.
* **Impact.** The changeset updates these two lines from 203 to 208 while adding seven tests in the same changeset, so the number is wrong at the moment it is written.
* **Blocks committing.** No, but the line is being edited in this commit and should be right in it.
* **Recommended correction (not implemented).** Set both counts to 215.

### R-03 - The previous audit's D5 root cause and reproduction result are wrong (MEDIUM)

* **File and location.** `reports/PHASE_2_1_1R_ADVERSARIAL_AUDIT_REPORT.md`, D5 section, lines 331-371 ("`close()` evicted queued events until the sentinel fit", "fails before: `[]` instead of `['done']`").
* **Evidence.** The pre-fix `Subscription.close()` in `git show HEAD:app/engine/events.py` calls `put_nowait(_CLOSE)` and passes on `QueueFull`; it evicts nothing. Eviction lives in `_push`, which runs on a later event, not on close. Running the report's own test against the pre-fix code produces a `TimeoutError`, not an empty list.
* **Reproduction.** Copy the repository to a scratch directory, write `git show HEAD:app/engine/events.py` over the copy's file, and run `pytest tests/test_engine_shutdown.py::test_a_terminal_event_survives_a_full_single_slot_queue`. Observed: `E TimeoutError` from `drain`.
* **Impact.** The defect and the fix are sound, but the report overstates one mechanism and misstates what the failing test does. A reviewer who tries to reproduce the stated result cannot, which costs the report credibility it does not need to lose.
* **Blocks committing.** No.
* **Recommended correction (not implemented).** Correct the root-cause sentence to say that `close()` could not enqueue its sentinel on a full queue and that `stream()` had no other ending, and replace the "`[]`" result with the observed timeout.

### R-04 - The transport can be closed twice when a run's release overlaps shutdown (MEDIUM)

* **File and location.** `app/engine/manager.py`, `_release_transport_if_idle` (line 344) called from `_stop_all_runs` (line 253) and from `_execute`'s `finally` (around line 555).
* **Evidence.** `_transport_closed` is set after `await self._requests.aclose()`, and nothing serialises the two callers.
* **Reproduction.** In a scratch copy, with `engine_shutdown_grace_seconds = 0.05` and a gated `aclose`: submit one run, start `shutdown()`, wait 0.4 s, release the gate. Observed `closes=2` and `assert 2 == 1`.
* **Impact.** Duplicate close of the HTTP client (tolerated by httpx today), a run's final cleanup cancelled mid-await, and an error log that reports an active run when the registry is already empty. The guarantee asserted by `test_concurrent_shutdown_calls_close_the_transport_once` does not hold on this path.
* **Blocks committing.** No.
* **Recommended correction (not implemented).** Set a `_transport_closing` flag before the await (or run the release under `_shutdown_guard`), and shield the release in `_execute`'s `finally` so a second cancellation cannot abort it.

### R-05 - Duplicate registry snapshot in `_stop_all_runs` (LOW)

* **File and location.** `app/engine/manager.py`, lines 257-258.
* **Evidence.** `runs = list(self._runs.values())` appears inside the `async with self._lock` block and again immediately after it.
* **Reproduction.** Read the function; `git diff HEAD -- app/engine/manager.py` shows the duplicated line introduced with the fix.
* **Impact.** The snapshot actually used is the second, unlocked read, which is not what the docstring promises. No behavioural consequence today, because `submit` cannot register after the flag is set.
* **Blocks committing.** No.
* **Recommended correction (not implemented).** Delete line 258.

### R-06 - `start()` does not reset the transport state (LOW)

* **File and location.** `app/engine/manager.py`, `start()` (line 129) and `submit()` (line 467).
* **Evidence.** `start()` resets `_started`, `_shutting_down` and `_shutdown_complete` but not `_transport_closed`, and `submit` builds a request manager only when `_requests is None`.
* **Reproduction.** In a scratch copy: `await engine.shutdown()`, `await engine.start()`, then print the flags. Observed `transport_closed=True shutting_down=False started=True`.
* **Impact.** An engine restarted in place accepts work and runs it on a closed HTTP client. Not reachable through the current lifespan, and pre-existing.
* **Blocks committing.** No.
* **Recommended correction (not implemented).** Rebuild the request manager in `start()` when `_transport_closed` is set, or refuse to start an engine that was already shut down.

### R-07 - An existing assertion was relaxed (LOW)

* **File and location.** `tests/test_engine_shutdown.py`, `test_the_transport_is_closed_only_after_every_run_has_stopped` (line 336).
* **Evidence.** The assertion changed from `assert seen == [[]]` to `assert len(seen) == 1` plus a name-prefix check.
* **Reproduction.** `git diff HEAD -- tests/test_engine_shutdown.py`.
* **Impact.** The old form proved that no engine task was alive when the transport closed. The new form allows any number of `trace-run-*` tasks. The relaxation is justified (the closing task is itself a run task) but it can no longer catch a second leaked run task at close time.
* **Blocks committing.** No.
* **Recommended correction (not implemented).** Assert the exact set of live task names, or that the only live task is `asyncio.current_task()`.

### R-08 - The untracked-path count is 24, not 23 (INFORMATIONAL)

* **File and location.** Working tree.
* **Evidence.** `git status --porcelain=v1` lists 24 untracked paths; the directive names 23.
* **Impact.** None. The 24th is `reports/FULL_PROJECT_EXECUTION_HANDOVER_REPORT.md` from the previous directive.
* **Blocks committing.** No.
* **Recommended correction (not implemented).** None required; noted so the discrepancy is not mistaken for a missing or extra artifact.

### R-09 - The resolution bundle skips number 09 without explanation (INFORMATIONAL)

* **File and location.** `phase211r-resolution-evidence/`, `MANIFEST.md`.
* **Evidence.** The bundle runs 00-08 and 10-16; the adversarial bundle has a `09_report_consistency_audit.txt`.
* **Impact.** A reader may suspect a lost file.
* **Blocks committing.** No.
* **Recommended correction (not implemented).** Add one line to the manifest explaining the numbering.

### R-10 - The resolution bundle's suite count no longer matches the tree (INFORMATIONAL)

* **File and location.** `phase211r-resolution-evidence/14_full_regression_suite.txt` (208 passed) and `MANIFEST.md` (captured 13:02).
* **Evidence.** The current suite collects 215.
* **Impact.** The file is correctly timestamped, so it is historical rather than wrong, but the difference is not explained where a reader will look.
* **Blocks committing.** No.
* **Recommended correction (not implemented).** Note in the manifest that the suite grew from 208 to 215 after the capture.

---

## 12. Commit Readiness Decision

**APPROVED_WITH_NON_BLOCKING_FINDINGS**

Reasons, each tied to evidence in this report:

1. **The fixes are sound.** All six are present, and each was exercised against the pre-fix code and the current code. No fix was found to introduce a new failure mode in the paths the directive names (exception safety, cancellation, concurrent submit and shutdown, multiple shutdowns, terminal delivery, full queues, no subscribers, transport cleanup, settlement and persistence).
2. **The tests are real.** Six of seven discriminate pre-fix from current behaviour; the seventh is a guard, and is identified as one rather than counted as a fix's proof.
3. **The suite passes.** `215 passed` on a full run, twice (working tree and isolated copy), and the shutdown module passed five consecutive times.
4. **The changeset is contained.** Two production files, two documentation files, one test file, one README, and evidence. No unrelated production change, no new dependency, no new route, no secret.
5. **The evidence is intact.** All 61 manifest rows verified by digest; all 15 renames are byte-identical moves.
6. **The open findings are documentation, evidence accuracy, and two latent code-quality issues** that do not affect the behaviour this changeset is meant to deliver. None of them can corrupt data, lose an event, or leave a run unaccounted for on the paths the fixes touch.

What would change this decision: a fix that failed its own regression test, a test that passed on the pre-fix code while claiming to prove a fix (beyond the one guard identified), any unrelated production change, a secret in the tree, or evidence whose digest does not match its manifest. None of those is present.

---

## 13. Required Corrections

Descriptions only. Nothing below was implemented, and no file was edited.

| Order | Finding | Correction |
|---|---|---|
| 1 | R-02 | Set both README test counts to 215 before committing, since the same lines are edited in this changeset. |
| 2 | R-03 | Correct the D5 root cause and its "fails before" line in the adversarial audit report, or attach the actual pre-fix run output to the D5 section. |
| 3 | R-04 | Make `_release_transport_if_idle` single-entry (a `_transport_closing` flag before the await, or the `_shutdown_guard`) and shield the release in `_execute`'s `finally`. |
| 4 | R-05 | Delete the duplicated `runs = list(self._runs.values())` in `_stop_all_runs`. |
| 5 | R-06 | Rebuild or reopen the request manager in `start()`, or refuse to start an engine that was shut down. |
| 6 | R-07 | Tighten the relaxed transport assertion to the exact live task set. |
| 7 | R-01 | Replace the README status line with the true phase. |
| 8 | R-09, R-10 | Add the two explanatory lines to the resolution manifest. |

Suggested grouping: R-02 with the commit itself (it is a one-line correction in a file already being committed); R-03 and R-01 as a documentation follow-up; R-04, R-05, R-06 and R-07 as one small hardening commit after this one, with a regression test for the run-versus-shutdown release that R-04 describes.

---

## 14. Final Reviewer Statement

I reviewed the uncommitted Phase 2.1.1R changeset as a whole, and I did not take the previous audit's conclusions on trust. I re-derived each of the six defects from the pre-fix code, ran each regression test against that code in an isolated copy, and wrote three additional probes that assert the defects' symptoms rather than the fixes' new attribute names, because two of the seven tests could otherwise have been satisfied by an `AttributeError` or a `KeyError` alone.

The six fixes are present, correctly placed, and behave as their tests claim. The tests are honest: six of seven fail on the pre-fix code for the right reason, and the seventh is a guard that I have labelled as such. The suite passes, repeatedly. The evidence bundles verify against their manifests to the last byte, and the fifteen renames are true moves.

I found no defect in the fixes that would justify withholding the commit. I did find that the previous audit's account of D5 is inaccurate in a way a reader can check in a minute, that the transport release can run twice on a path no test covers, and that the README still describes the project as Phase 1.2 with 208 tests. Those are recorded as R-01 to R-10 with evidence and reproduction steps, and none of them blocks this commit.

Decision: **APPROVED_WITH_NON_BLOCKING_FINDINGS**.

The repository was left exactly as found. No source file, test, document, evidence file or git object was modified, staged, unstaged, renamed, deleted or committed by this review, and Phase 3 was not started. This report is the only file the review created.

---

## Appendix - Arabic summary (courtesy, no new claims)

مراجعة مستقلة للتغييرات غير المُودَّعة الخاصة بـ Phase 2.1.1R، قبل الـ commit.

النتيجة: **APPROVED_WITH_NON_BLOCKING_FINDINGS** - الإصلاحات الستة (D1-D6) موجودة وسليمة، والاختبارات السبعة حقيقية: ستة منها بتفشل فعلاً على الكود القديم، والسابع حارس مش كاشف، وده مذكور صراحةً في التقرير. الاختبارات كلها (215) ناجحة، وملف الإيقاف (26 اختبار) اشتغل خمس مرات متتالية من غير أي تعارض.

الملاحظات: مفيش أي مشكلة حرجة أو عالية. فيه 3 ملاحظات متوسطة: وصف العيب D5 في تقرير المراجعة العدائية غلط في السبب وفي نتيجة إعادة الإنتاج (الكود القديم مابيمسحش أحداث من الطابور، والعَرَض الحقيقي إن الـ stream مابينتهيش)، وإغلاق الـ HTTP client ممكن يحصل مرتين لو تشغيل خلص في نفس لحظة الـ shutdown، وسطر حالة الـ README لسه بيقول Phase 1.2. وفيه كمان 4 ملاحظات منخفضة و3 معلوماتية، كلها موصوفة بالملف والسطر والإصلاح المقترح من غير ما يتنفذ.

مفيش أي تعديل على الكود أو الاختبارات أو المستندات أو ملفات الإثبات، ولا staging ولا commit ولا push، والمشروع واقف مكانه بالظبط. الملف الوحيد الجديد هو تقرير المراجعة ده.
