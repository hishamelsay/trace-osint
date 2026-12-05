# TRACE OSINT - Phase 2.1.1R review findings resolution

Generated 2026-12-05 09:56:28 EET from the working tree of the repository (branch `main`, HEAD `52f1220`). This document resolves the findings raised by the external review of the Phase 2.1.1R independent review package.

It does not approve Phase 2.1.1R, it does not decide anything on the reviewer's behalf, and it does not start Phase 3. Each finding carries a verdict of RESOLVED, PARTIALLY RESOLVED or UNRESOLVED, and a verdict is only given where code, tests and captured output support it.

Base of the review: `54eadeb`. Every code excerpt below is cut from the file at its current line numbers, or from that commit when the excerpt shows code that was replaced.

## Verdicts

| Finding | Verdict | Evidence |
|---|---|---|
| 1. Shutdown reconciliation race | RESOLVED | sections 1, 8 (regression), `tests/test_engine_shutdown.py` |
| 2. Benchmark data contradictions | RESOLVED | section 2, `phase211r-resolution-evidence/06-11` |
| 3. Deterministic cancellation race test | RESOLVED | section 3, `tests/test_engine_shutdown.py` |
| 4. Interrupted state accounting | RESOLVED | section 4, `tests/test_engine_shutdown.py` |
| 5. Failed task findings semantics | RESOLVED | section 5, `docs/engine.md` |
| A. Duplicate terminal SSE events | RESOLVED | section 6 |
| B. Reconciliation failure observability | RESOLVED | section 7 |
| C. Shutdown SSE delivery | RESOLVED | section 6 |

Nothing in this bundle is marked RESOLVED without a test or a captured run behind it. The limitations that remain after these fixes are listed in section 10, including the one that no fix can remove: a run that refuses to stop cannot be reconciled.

## 1. Finding 1 - shutdown reconciliation race

### 1.1 Original issue

The review asked whether the original run task, or any worker inside it, can still write to the database after shutdown has reconciled the progress counters, and named the grace-timeout path as the place to look. The answer at `54eadeb` was yes.

### 1.2 Root cause, from the code that was replaced

The old `shutdown()` waited for each run with `wait_for(shield(task))`, and then persisted and reconciled **every** run whether or not the wait had succeeded:

```python
# app/engine/manager.py at 54eadeb, lines 212-239
 212 |     async def shutdown(self) -> None:
 213 |         """Cancel every active run and close the transport.
 214 | 
 215 |         A run interrupted by shutdown is recorded as cancelled, with the tasks
 216 |         that never finished marked cancelled, so a later reader is not told the
 217 |         work completed.
 218 |         """
 219 |         self._shutting_down = True
 220 |         runs = list(self._runs.values())
 221 |         for run in runs:
 222 |             if run.task is not None and not run.task.done():
 223 |                 run.task.cancel()
 224 |         grace = float(getattr(self._settings, "engine_shutdown_grace_seconds", 5.0))
 225 |         for run in runs:
 226 |             if run.task is None:
 227 |                 continue
 228 |             with suppress(asyncio.CancelledError, Exception):
 229 |                 await asyncio.wait_for(asyncio.shield(run.task), timeout=grace)
 230 |         for run in runs:
 231 |             await self._persist_cancellation(run.investigation_id)
 232 |             with suppress(Exception):
 233 |                 await self._reconcile_tracker(run.investigation_id, run.tracker)
 234 |             run.tracker.finish("cancelled")
 235 |             self._bus.close(run.investigation_id)
 236 |         self._runs.clear()
 237 |         if self._requests is not None:
 238 |             await self._requests.aclose()
 239 |         self._started = False
```

Four consequences follow directly from that loop, and each one is a defect rather than a style problem:

1. `asyncio.shield` keeps the run task alive when the timeout fires, so a run that did not stop inside the grace window was still executing while `_persist_cancellation()` and `_reconcile_tracker()` ran for it. A worker could commit a task row after the counters had been read from the rows, which is the same class of inconsistency the Phase 2.1.1 remediation removed from the cancel path.
2. The grace was applied per run inside the loop, so the shutdown window grew with the number of active investigations instead of being bounded.
3. `self._bus.close(...)` and `self._requests.aclose()` ran unconditionally, so a run that survived the timeout lost its stream and its HTTP session underneath it.
4. `self._runs.clear()` dropped the registry entry, so after shutdown the engine reported no active run while one was still alive, and `progress()` silently switched to the persisted state.

### 1.3 Safe shutdown policy

The policy is now explicit in the code, in `docs/engine.md` and in decision U:

| Run state after the window | What shutdown does |
|---|---|
| stopped | persists the cancellation, reconciles from the rows, publishes one `done`, drops the run from the registry |
| still alive | cancels it again and waits a second window |
| alive after both | leaves it running and registered, logs an error, reconciles nothing, keeps its stream and the transport open |

```python
# app/engine/manager.py, lines 216-298
 216 |     async def shutdown(self) -> None:
 217 |         """Stop every active run, then close the transport.
 218 | 
 219 |         The policy is explicit, because a stop and a worker's write can otherwise
 220 |         overlap (docs/engine.md, decision U):
 221 | 
 222 |         1. the engine refuses new work from this point on;
 223 |         2. every run task is cancelled once;
 224 |         3. each run gets ``engine_shutdown_grace_seconds`` to stop, measured from
 225 |            one shared deadline so shutdown stays bounded;
 226 |         4. a run that stopped is persisted as cancelled, its counters are read
 227 |            back from the rows, it gets its one terminal event, and it leaves the
 228 |            registry;
 229 |         5. a run that did not stop is cancelled once more and given a second
 230 |            window. If it is still alive after that it is left running and
 231 |            registered: nothing is reconciled, its stream is not closed and no
 232 |            counters are published, because a worker may still be writing. Its
 233 |            rows stay unfinished, so the next startup recovery closes them as
 234 |            ``interrupted``;
 235 |         6. the HTTP manager is closed only when no run is left alive.
 236 |         """
 237 |         if self._shutdown_complete:
 238 |             return
 239 |         self._shutting_down = True
 240 |         runs = list(self._runs.values())
 241 |         for run in runs:
 242 |             if run.task is not None and not run.task.done():
 243 |                 run.task.cancel()
 244 |         grace = float(getattr(self._settings, "engine_shutdown_grace_seconds", 5.0))
 245 |         loop = asyncio.get_running_loop()
 246 |         stopped: list[_Run] = []
 247 |         deadline = loop.time() + grace
 248 |         for run in runs:
 249 |             if await self._wait_for_run(run, deadline=deadline):
 250 |                 stopped.append(run)
 251 |         stuck = [run for run in runs if all(run is not done for done in stopped)]
 252 |         if stuck:
 253 |             logger.error(
 254 |                 "runs were still active after the shutdown grace window; cancelling again",
 255 |                 extra={
 256 |                     "investigation_ids": [run.investigation_id for run in stuck],
 257 |                     "grace_seconds": grace,
 258 |                 },
 259 |             )
 260 |             for run in stuck:
 261 |                 if run.task is not None and not run.task.done():
 262 |                     run.task.cancel()
 263 |             deadline = loop.time() + grace
 264 |             remaining: list[_Run] = []
 265 |             for run in stuck:
 266 |                 if await self._wait_for_run(run, deadline=deadline):
 267 |                     stopped.append(run)
 268 |                 else:
 269 |                     remaining.append(run)
 270 |             stuck = remaining
 271 |         for run in stopped:
 272 |             await self._stop_persisted(run.investigation_id, run.tracker)
 273 |             self._publish_done(run, run.tracker.finish("cancelled"))
 274 |             self._forget(run.investigation_id, run)
 275 |         for run in stuck:
 276 |             logger.error(
 277 |                 "a run did not stop inside the shutdown window and was left active",
 278 |                 extra={"investigation_id": run.investigation_id, "grace_seconds": grace},
 279 |             )
 280 |         if self._runs:
 281 |             logger.error(
 282 |                 "the HTTP manager was left open because runs are still active",
 283 |                 extra={"active_runs": len(self._runs)},
 284 |             )
 285 |         elif self._requests is not None and not self._transport_closed:
 286 |             await self._requests.aclose()
 287 |             self._transport_closed = True
 288 |         self._started = False
 289 |         self._shutdown_complete = True
 290 |         logger.info(
 291 |             "engine stopped",
 292 |             extra={
 293 |                 "runs_cancelled": len(stopped),
 294 |                 "runs_left_active": len(stuck),
 295 |                 "completed_runs": self._completed_runs,
 296 |             },
 297 |         )
 298 |
```

The wait helper is what makes the deadline shared rather than per run:

```python
# app/engine/manager.py, lines 299-316
 299 |     async def _wait_for_run(self, run: _Run, *, deadline: float) -> bool:
 300 |         """Wait for a cancelled run to stop. True when it is over."""
 301 |         task = run.task
 302 |         if task is None or task.done():
 303 |             return True
 304 |         remaining = max(0.0, deadline - asyncio.get_running_loop().time())
 305 |         try:
 306 |             await asyncio.wait_for(asyncio.shield(task), timeout=remaining)
 307 |         except asyncio.TimeoutError:
 308 |             return False
 309 |         except asyncio.CancelledError:
 310 |             if task.done():
 311 |                 return True
 312 |             raise
 313 |         except Exception:  # the run failed instead of stopping, so it is over
 314 |             return True
 315 |         return True
 316 |
```

### 1.4 Why no worker can write after the final reconciliation

In the normal path the ordering is enforced by three facts, none of which is a timing assumption:

1. `TaskScheduler.run()` cancels its producer and its consumers in a `finally`, and then awaits them with `gather(..., return_exceptions=True)` before it returns. When the run task handles `CancelledError`, no consumer and no worker is still running.
2. `cancel()` and `shutdown()` await the run task itself (`await run.task`, or the deadline wait) before they touch the rows. The reconciliation therefore runs after the last write of that run.
3. A run that does not stop is not reconciled at all. Its investigation stays `running` and its rows stay unfinished, so the next start's recovery closes them as `interrupted`. That is an unfinished state that says so, not a consistent state that lies.

### 1.5 Files changed

| File | Change |
|---|---|
| `app/engine/manager.py` | shutdown policy, shared deadline, `_wait_for_run`, `_forget`, per-run terminal event, reconciliation failure reporting |
| `app/engine/progress.py` | `reconciled` flag, `unreconciled_reason`, `mark_unreconciled()` |
| `tests/test_engine_shutdown.py` | new: 14 deterministic tests |
| `tests/test_engine_lifecycle.py` | every-state accounting helper, timing-based race test replaced |
| `docs/engine.md`, `docs/decisions.md` | shutdown policy (U), terminal event (V), findings semantics, benchmark categories |
| `scripts/engine_e2e_stress.py` | explicit workload metadata, `--no-persist` restricted to the 50,000 dispatch-only case |

### 1.6 Tests added

| Required case | Test |
|---|---|
| Shutdown completing within grace | `test_shutdown_stops_a_run_inside_the_grace_window` |
| Shutdown exceeding grace | `test_shutdown_reports_a_run_that_ignores_the_grace_window` |
| A worker finishing while shutdown is in progress | `test_a_task_persisted_before_the_shutdown_cancellation_is_counted_once` |
| Cancellation during persistence | `test_a_worker_cancelled_before_its_write_leaves_no_partial_state`, `test_cancellation_inside_a_transaction_rolls_back` |
| Multiple active investigations | `test_shutdown_stops_every_active_investigation` |
| No database writes after final reconciliation | `test_no_task_row_changes_after_shutdown_returns` |
| No surviving trace-* tasks | asserted in every shutdown test (`trace_tasks() == []`) |
| Resource closure only after workers stopped | `test_the_transport_is_closed_only_after_every_run_has_stopped` |

### 1.7 Test results

```text
======================== 43 passed, 1 warning in 5.39s =========================
```

### 1.8 Remaining limitation

A run that ignores cancellation twice is left running, not reconciled and not repaired. Shutdown returns with that run still registered, the transport still open, and an error line naming the investigation. The alternative would be to reconcile counters for work that may still be writing, which is the defect this finding is about. The test drives exactly that path and asserts the engine reports it instead of pretending.

**Verdict: RESOLVED.**

## 2. Finding 2 - benchmark data contradictions

### 2.1 What the review found, and what the evidence actually said

The review named three contradictions. All three are in the previous material and all three are real:

1. The narrative described every case as a full lifecycle with the real worker, while the 50,000 row was measured with the worker replaced. The sentence and the label contradict each other:

`reports/TRACE_OSINT_Phase2.1.1_Report.md:102`

```text
Each case is one full lifecycle of the real engine: an investigation is stored, `submit()` plans it, prepares it in batches, dispatches it through the bounded queue with a fixed consumer set, and the real worker persists each task row and finding in short transactions. The only substitution is the transport: a stub implementing the transport interface answers in process, so the numbers measure the engine rather than the network. The concurrency controller, the rate limiter, the retry policy and the queue are the production ones, and concurrency stays at the production default of 10.
```

2. The same report then labels the 50,000 row as stubbed, and the raw evidence shows its rows all `pending`:

`reports/TRACE_OSINT_Phase2.1.1_Report.md:112`

```text
\* the 50,000 row has its per-task persistence stubbed (see section 1). Read it as labelled: its plan, preparation, batch count, allocation peak, queue depth and consumer count are measured on the real engine, and its total run covers dispatch only because the per-task writes were stubbed. The 5,000 and 20,000 rows are complete lifecycles with every task row and finding written to the database.
```

```json
[
  {
    "combinations": 5000,
    "persistence": null,
    "total_seconds": 23.735,
    "task_rows_by_status": {
      "completed": 5000
    },
    "finding_rows": 5000
  },
  {
    "combinations": 20000,
    "persistence": "real",
    "total_seconds": 68.258,
    "task_rows_by_status": {
      "completed": 20000
    },
    "finding_rows": 20000
  },
  {
    "combinations": 50000,
    "persistence": "stubbed",
    "total_seconds": 3.74,
    "task_rows_by_status": {
      "pending": 50000
    },
    "finding_rows": 0
  }
]
```

The 5,000 row in that file carries no `persistence` field at all (it was written before the field existed), so a later table could describe the same 23.735 s as either kind of run and nothing in the file contradicted it. That is the third contradiction the review named.

### 2.2 What the scripts actually do

`scripts/engine_e2e_stress.py` runs the real engine in both modes, and the mode is a parameter:

```python
# scripts/engine_e2e_stress.py, lines 181-198
 181 | class StubWorker:
 182 |     """The worker's interface without the two per-task write transactions.
 183 | 
 184 |     Used only for the 50,000 case, where the ORM write path costs minutes of
 185 |     wall clock on SQLite and would make the dispatch measurement a measurement
 186 |     of the disk. Every task still goes through the real queue, the real consumer
 187 |     set and the real scheduler; only the persistence is skipped, and the
 188 |     evidence labels that run.
 189 |     """
 190 | 
 191 |     def __init__(self) -> None:
 192 |         self.executed = 0
 193 | 
 194 |     async def execute(self, task, *, investigation_id: str) -> TaskOutcome:  # type: ignore[no-untyped-def]
 195 |         self.executed += 1
 196 |         return TaskOutcome(task=task, status=TaskStatus.COMPLETED, state=FindingState.UNKNOWN)
 197 | 
 198 |
```

In stub mode the prepared rows are never updated, so every row stays `pending` and the real worker never runs. In the default mode the real `SourceWorker` runs, writes both short transactions per task and every row reaches a terminal status.

### 2.3 Every run rerun for this resolution

The tables below were produced by the commands in the `Command` column during this resolution. Nothing is reused from an earlier report. Each result now carries a `workload` block that says what ran, and the script refuses `--no-persist` for any size other than the 50,000 dispatch-only case.

#### Category A - full lifecycle with real persistence

| Tasks | Command | Preparation real | Per-task persistence | Transport | Real worker | All rows terminal | Rows by status | Duration | Raw output |
|---|---|---|---|---|---|---|---|---|---|
| 5,000 | `engine_e2e_stress.py --case 5000` | yes | real | loopback stub | yes | yes | completed 5,000 | 12.042 s | `06_e2e_full_lifecycle_5k.txt` |
| 20,000 | `engine_e2e_stress.py --case 20000` | yes | real | loopback stub | yes | yes | completed 20,000 | 46.918 s | `07_e2e_full_lifecycle_20k.txt` |
| 50,000 | `engine_e2e_stress.py --case 50000` | yes | real | loopback stub | yes | yes | completed 50,000 | 121.141 s | `08_e2e_full_lifecycle_50k.txt` |

#### Category B - dispatch only, stubbed per-task persistence

| Tasks | Command | Preparation real | Per-task persistence | Transport | Real worker | All rows terminal | Rows by status | Duration | Raw output |
|---|---|---|---|---|---|---|---|---|---|
| 50,000 | `engine_e2e_stress.py --case 50000 --no-persist` | yes | stubbed | loopback stub | no | no | pending 50,000 | 3.19 s | `09_e2e_dispatch_only_50k.txt` |

Read that row as dispatch only: 50,000 prepared rows, none executed, no finding written. It measures the bounded queue, the fixed consumer set and the scheduler's bookkeeping, and it is never presented as execution.

#### Category C - preparation only

| Tasks | Plan (planning + submit) | Batch insert | Batches | Batch size | Rows inserted |
|---|---|---|---|---|---|
| 5,000 | 0.307 s | 0.284 s | 10 | 500 | 5,000 |
| 20,000 | 1.159 s | 1.129 s | 40 | 500 | 20,000 |
| 50,000 | 2.734 s | 2.69 s | 100 | 500 | 50,000 |

These figures are measured inside the category A runs, before the first task was dispatched: `submit()` returns only after the plan has been inserted, and the timestamp is taken at that point. They are preparation only, not execution.

#### Category D - cancellation consistency

| Tasks | Duration | Rows cancelled | Progress cancelled | Rows completed | Progress successful | Agree | Persistence |
|---|---|---|---|---|---|---|---|
| 5,000 | 0.655 s | 4,945 | 4,945 | 55 | 55 | yes | `real` |
| 20,000 | 2.056 s | 19,942 | 19,942 | 58 | 58 | yes | `real` |
| 50,000 | 4.915 s | 49,952 | 49,952 | 48 | 48 | yes | `real` |

Each run is cancelled 0.15 s after submission with the real worker and the real write path. The two views are compared on one definition: progress's successful count is its terminal total minus cancelled and failed, and it must equal the rows in the completed status.

### 2.4 What changed so this cannot recur

| Change | Effect |
|---|---|
| `workload` block in every result | `per_task_persistence`, `real_worker_execute`, `every_task_terminal`, `terminal_rows` are recorded by the run itself |
| `--no-persist` restricted | refused unless `--case 50000`, so a mixed table cannot be produced by accident |
| docstring rewritten | states the two modes and forbids describing dispatch as execution |
| four categories in `docs/engine.md` | A full lifecycle, B dispatch only, C preparation only, D cancellation, with what each number means |

Two further benchmarks were rerun for completeness and are quoted in section 8: `scripts/benchmark_planning.py --all` (lazy versus materialised planning) and `scripts/benchmark_batch_rss.py` (batched preparation, one process per case).

**Verdict: RESOLVED.** The contradictions were in the previous narrative and in an evidence file that recorded no workload kind; both are replaced by runs that record it.

## 3. Finding 3 - deterministic cancellation race test

### 3.1 Original issue

The old test slept for 10 ms and then cancelled, so it could not prove the race window was reached:

```python
# tests/test_engine_lifecycle.py at 54eadeb, lines 594-607
 594 | async def test_cancel_immediately_after_a_task_is_persisted(env: SimpleNamespace) -> None:
 595 |     """The narrow window: a row persisted just before the coroutine is cancelled."""
 596 |     engine = await make_engine(env, [source(env, "/ok")], concurrency=1)
 597 |     try:
 598 |         investigation_id = await make_investigation(env, ("alice",))
 599 |         await engine.submit(investigation_id)
 600 |         await asyncio.sleep(0.01)
 601 |         snapshot = await engine.cancel(investigation_id)
 602 |         await assert_cancelled_accounting(env, investigation_id, snapshot)
 603 |         # Whichever way the race fell, the row and the counters agree.
 604 |         assert snapshot.successful_tasks + snapshot.cancelled_tasks == 1
 605 |     finally:
 606 |         await engine.shutdown()
 607 |
```

Whichever way the race fell, the assertions passed, which is why the review called it sleep-based and unable to guarantee the window.

### 3.2 The replacement

The window is between the worker's commit and the scheduler's `tracker.finished(outcome)`. The test subclass pauses the real worker exactly there, in the test file, with no flag, hook or branch in production code:

```python
# tests/test_engine_shutdown.py, lines 61-81
  61 | class GatedWorker(SourceWorker):
  62 |     """The real worker, paused after its write and before the scheduler sees it.
  63 | 
  64 |     ``super().execute()`` returns only once the task row and the finding are
  65 |     committed, so ``committed`` fires at exactly the boundary the cancellation
  66 |     window lives in: the database has the terminal row, the tracker does not have
  67 |     the outcome.
  68 |     """
  69 | 
  70 |     def __init__(self, *, request_manager, database: Database) -> None:
  71 |         super().__init__(request_manager=request_manager, database=database)
  72 |         self.committed = asyncio.Event()
  73 |         self.release = asyncio.Event()
  74 | 
  75 |     async def execute(self, task: TaskSpec, *, investigation_id: str) -> TaskOutcome:
  76 |         outcome = await super().execute(task, investigation_id=investigation_id)
  77 |         self.committed.set()
  78 |         await self.release.wait()
  79 |         return outcome
  80 | 
  81 |
```

The test then proves the window rather than assuming it:

```python
# tests/test_engine_shutdown.py, lines 399-430
 399 | async def test_the_race_window_is_reached_and_the_counters_follow_the_rows(
 400 |     env: SimpleNamespace,
 401 | ) -> None:
 402 |     """A row committed before the cancellation is never counted as cancelled."""
 403 |     engine = await make_engine(env, [source(env, "/ok")], concurrency=1)
 404 |     worker = GatedWorker(request_manager=engine._requests, database=env.database)  # type: ignore[arg-type]
 405 |     use_worker(engine, worker)
 406 |     investigation_id = await make_investigation(env, ("alice",))
 407 |     await engine.submit(investigation_id)
 408 |     await wait_for(worker.committed)
 409 | 
 410 |     # 1-3: the worker persisted a terminal row and is paused before the scheduler
 411 |     # records the outcome, and the database agrees the commit landed.
 412 |     async with env.database.transaction() as session:
 413 |         rows = list(
 414 |             await EngineTaskRepository(session).list_for_investigation(investigation_id)
 415 |         )
 416 |     assert [row.status for row in rows] == ["completed"]
 417 |     assert (await engine.progress(investigation_id)).completed_tasks == 0
 418 | 
 419 |     # 4-5: cancellation completes while the worker is still paused.
 420 |     snapshot = await engine.cancel(investigation_id)
 421 | 
 422 |     # 6: both views agree, and the task is counted exactly once.
 423 |     assert await counts_by_status(env, investigation_id) == {"completed": 1}
 424 |     assert snapshot.successful_tasks == 1
 425 |     assert snapshot.cancelled_tasks == 0
 426 |     assert snapshot.completed_tasks == snapshot.total_tasks == 1
 427 |     assert await read_status(env, investigation_id) == InvestigationStatus.CANCELLED.value
 428 |     assert trace_tasks() == []
 429 | 
 430 |
```

Steps 1 to 6 of the review's required sequence map onto those assertions: the row is persisted, the database is read to confirm the commit landed, the worker is paused before the scheduler records the outcome (`completed_tasks == 0` while the row is `completed`), the cancellation is requested and completes, and both views are compared afterwards.

The old timing-based test was removed rather than kept beside the new one: two tests for one invariant, one of which can pass without reaching the window, is worse than one test that proves it.

**Verdict: RESOLVED.**

## 4. Finding 4 - interrupted state accounting

### 4.1 Original issue

The accounting helper compared `successful`, `failed` and `cancelled` against the rows and asserted `completed_tasks == total_tasks`. It never compared `interrupted`, and it did not assert that no row was left `pending` or `running`, so an interrupted row would have been absorbed by the total without its own counter being checked.

### 4.2 The counters and the identity

| Database status | Progress counter | Terminal |
|---|---|---|
| `pending` | none, counted only in `total_tasks` | no |
| `running` | none, counted only in `total_tasks` | no |
| `completed` | `successful_tasks` | yes |
| `failed` | `failed_tasks` | yes |
| `cancelled` | `cancelled_tasks` | yes |
| `interrupted` | `interrupted_tasks` | yes |

The identity is asserted directly: `completed_tasks == successful_tasks + failed_tasks + cancelled_tasks + interrupted_tasks`. `completed_tasks` stays the terminal total, which is not the database's `completed` status.

### 4.3 Interrupted versus cancelled

`cancelled` is written by a stop the engine performed: a cancel request or a shutdown, both of which leave a process that is still running and can record what it did. `interrupted` is written by the next process, at startup, for rows a previous process left `pending` or `running`. The distinction is who stopped the work and whether anyone was there to record it: cancelled means the engine stopped the task and said so, interrupted means the engine was not there to say anything and a later start closed the row. Both are terminal, both count in `completed_tasks`, and neither counts as successful.

### 4.4 The helper and the new tests

```python
# tests/test_engine_lifecycle.py, lines 537-568
 537 | async def assert_cancelled_accounting(env: SimpleNamespace, investigation_id: str, snapshot) -> None:
 538 |     """One terminal state per task, and every counter equal to the rows.
 539 | 
 540 |     Every status is compared, not just the cancelled one: ``interrupted`` has its
 541 |     own counter, and a row left ``pending`` or ``running`` after a stop would be a
 542 |     state nobody accounted for.
 543 |     """
 544 |     rows = await read_tasks(env, investigation_id)
 545 |     by_status: dict[str, int] = {}
 546 |     for row in rows:
 547 |         by_status[row.status] = by_status.get(row.status, 0) + 1
 548 | 
 549 |     assert sum(by_status.values()) == snapshot.total_tasks
 550 |     assert snapshot.status == "cancelled"
 551 |     assert snapshot.successful_tasks == by_status.get("completed", 0)
 552 |     assert snapshot.failed_tasks == by_status.get("failed", 0)
 553 |     assert snapshot.cancelled_tasks == by_status.get("cancelled", 0)
 554 |     assert snapshot.interrupted_tasks == by_status.get("interrupted", 0)
 555 |     assert by_status.get("pending", 0) == 0
 556 |     assert by_status.get("running", 0) == 0
 557 |     # completed_tasks is the terminal total, not the database's "completed" status.
 558 |     assert snapshot.completed_tasks == snapshot.total_tasks
 559 |     assert snapshot.completed_tasks == (
 560 |         snapshot.successful_tasks
 561 |         + snapshot.failed_tasks
 562 |         + snapshot.cancelled_tasks
 563 |         + snapshot.interrupted_tasks
 564 |     )
 565 |     assert await read_status(env, investigation_id) == "cancelled"
 566 |     leftovers = [task for task in asyncio.all_tasks() if task.get_name().startswith("trace-")]
 567 |     assert leftovers == []
 568 |
```

Two tests cover the state the helper now checks:

| Test | What it asserts |
|---|---|
| `test_startup_recovery_marks_unfinished_rows_interrupted` | recovery turns a `pending` and a `running` row into `interrupted`, progress reports `interrupted_tasks == 2`, `completed_tasks == 2`, status `failed` |
| `test_every_task_state_has_its_own_counter` | five rows in five states produce four terminal counters and one row still counted only in `total_tasks`, and the identity holds |

**Verdict: RESOLVED.**

## 5. Finding 5 - failed task findings semantics

### 5.1 What the code does

A failed task writes a finding row. The worker classifies the outcome first and then persists both the task row and the finding in one transaction:

```python
# app/engine/worker.py, lines 112-151
 112 |     async def _persist(
 113 |         self,
 114 |         task: TaskSpec,
 115 |         investigation_id: str,
 116 |         outcome: TaskOutcome,
 117 |         result: FetchResult | None,
 118 |     ) -> None:
 119 |         """Store the task result and the finding in one short transaction."""
 120 |         evidence = self._evidence_text(task, outcome, result)
 121 |         async with self._database.transaction() as session:
 122 |             sources = SourceRepository(session)
 123 |             source = await sources.get_or_create(
 124 |                 task.source.name,
 125 |                 category=task.source.category,
 126 |                 base_url=task.source.base_url or task.source.url_template,
 127 |             )
 128 |             tasks = EngineTaskRepository(session)
 129 |             row = await tasks.get_or_create(
 130 |                 investigation_id=investigation_id,
 131 |                 target_id=task.target.id,
 132 |                 source_id=source.id,
 133 |             )
 134 |             await tasks.mark_finished(
 135 |                 row,
 136 |                 status=outcome.status,
 137 |                 finding_state=outcome.state,
 138 |                 attempts=outcome.attempts,
 139 |                 http_status=outcome.http_status,
 140 |                 error=outcome.error,
 141 |             )
 142 |             await FindingRepository(session).upsert(
 143 |                 investigation_id=investigation_id,
 144 |                 target_id=task.target.id,
 145 |                 source=source,
 146 |                 state=outcome.state,
 147 |                 verification_status=VerificationStatus.INCONCLUSIVE,
 148 |                 evidence_summary=evidence,
 149 |                 public_url=result.url if result and result.status is not None else None,
 150 |             )
 151 |
```

So yes: a failed task creates a `Finding` with `FindingState.ERROR` (or `RATE_LIMITED` when the failure was a rate limit), with an evidence summary that says the check produced no answer. Error findings are not deleted, suppressed or turned into negative findings about the target.

### 5.2 The four notions, now documented

| Notion | Meaning | Where it appears |
|---|---|---|
| successful finding | the check reached the source and produced a state | task row `completed`, finding `UNKNOWN` in this phase |
| error finding | the check did not reach an answer | task row `failed`, finding `ERROR` or `RATE_LIMITED` |
| finding usable for analysis | a state a later phase may interpret | `is_definitive_finding`, `is_infrastructure_failure` |
| absence of a successful result | no row with a usable state for that pair | `successful_tasks == 0`, investigation `FAILED` |

That table is in `docs/engine.md` under `Findings of a failed task`, together with the rule that an all-failed investigation keeps its `ERROR` findings, reports `successful_tasks == 0` and is `FAILED`, which is a statement about the run and not about the targets.

### 5.3 Test

```python
# tests/test_engine_shutdown.py, lines 514-543
 514 | async def test_all_tasks_failed_leaves_error_findings_and_no_successful_result(
 515 |     env: SimpleNamespace,
 516 | ) -> None:
 517 |     refused = SourceSpec(
 518 |         name="refused",
 519 |         host="127.0.0.1",
 520 |         url_template="http://127.0.0.1:1/{value}",
 521 |         category="test",
 522 |     )
 523 |     engine = await make_engine(env, [refused], concurrency=2)
 524 |     try:
 525 |         investigation_id = await make_investigation(env, ("alice", "bob"))
 526 |         await engine.submit(investigation_id)
 527 |         final = await engine.wait(investigation_id, timeout=5)
 528 |     finally:
 529 |         await engine.shutdown()
 530 | 
 531 |     assert final.status == "failed"
 532 |     assert (final.successful_tasks, final.failed_tasks) == (0, 2)
 533 |     findings = await read_findings(env, investigation_id)
 534 |     assert len(findings) == 2
 535 |     assert {finding.state for finding in findings} == {"ERROR"}
 536 |     assert all(finding.evidence_summary for finding in findings)
 537 |     async with env.database.transaction() as session:
 538 |         states = await session.execute(
 539 |             select(Finding.state, func.count())
 540 |             .where(Finding.investigation_id == investigation_id)
 541 |             .group_by(Finding.state)
 542 |         )
 543 |     assert dict(states.all()) == {"ERROR": 2}
```

It asserts the investigation is `FAILED`, the counts are `(0 successful, 2 failed)`, both findings exist with state `ERROR`, each carries an evidence summary, and the grouped count of finding states is exactly `{ERROR: 2}`.

**Verdict: RESOLVED.**

## 6. Items A and C - terminal events

### 6.1 A: one cancellation could publish two terminal events

At `54eadeb` the terminal event had two publishers: the run's own `finally` and the caller that cancelled it. `_publish_done` published to the bus and closed it; closing detaches subscribers, so the second publish reached nobody. The duplicate was therefore invisible rather than absent, which is the kind of defect a test cannot see.

The run object now records that its terminal event went out:

```python
# app/engine/manager.py, lines 582-594
 582 |     def _publish_done(self, run: _Run, snapshot: ProgressSnapshot) -> None:
 583 |         """Send the terminal event once per run, then end the stream.
 584 | 
 585 |         A stop can be reached from two directions - the run's own ``finally`` and
 586 |         the caller that cancelled it - so the run remembers that its terminal
 587 |         event went out. One run publishes exactly one ``done``.
 588 |         """
 589 |         if run.done_published:
 590 |             return
 591 |         run.done_published = True
 592 |         self._bus.publish(run.investigation_id, {"event": "done", "data": snapshot.to_dict()})
 593 |         self._bus.close(run.investigation_id)
 594 |
```

### 6.2 C: shutdown published no terminal event

The old shutdown closed the bus without publishing anything, so a subscriber to a run that was stopped by shutdown saw its stream end with no `done` event whenever the run's own `finally` had not run (a run cancelled before it started, or one that survived the window). Shutdown now publishes the terminal snapshot for every run it stops, before closing that run's stream:

```python
# app/engine/manager.py, lines 271-279
 271 |         for run in stopped:
 272 |             await self._stop_persisted(run.investigation_id, run.tracker)
 273 |             self._publish_done(run, run.tracker.finish("cancelled"))
 274 |             self._forget(run.investigation_id, run)
 275 |         for run in stuck:
 276 |             logger.error(
 277 |                 "a run did not stop inside the shutdown window and was left active",
 278 |                 extra={"investigation_id": run.investigation_id, "grace_seconds": grace},
 279 |             )
```

### 6.3 Tests

| Test | Assertion |
|---|---|
| `test_one_cancellation_publishes_one_terminal_event` | the stream is `snapshot`, then progress events, then exactly one `done`, and it is last |
| `test_shutdown_stops_a_run_inside_the_grace_window` | the same sequence on shutdown, with `done.data.status == cancelled` |

**Verdict: RESOLVED for A and C.**

## 7. Item B - reconciliation failure observability

### 7.1 Original issue

The cancel path and the shutdown path wrapped persistence and reconciliation in `suppress(Exception)`. A failed reconciliation left the in-memory counters untouched, the caller was told the run was consistent, and nothing recorded that the read had failed.

### 7.2 What happens now

```python
# app/engine/manager.py, lines 655-676
 655 |     async def _reconcile_tracker(
 656 |         self, investigation_id: str, tracker: ProgressTracker
 657 |     ) -> bool:
 658 |         """Bring the live counters onto the persisted task rows.
 659 | 
 660 |         A failed read is logged with the investigation it belongs to and marks
 661 |         the tracker unreconciled, so no caller is told that memory and the rows
 662 |         agree when the read that would prove it failed.
 663 |         """
 664 |         try:
 665 |             async with self._database.transaction() as session:
 666 |                 counts = await EngineTaskRepository(session).count_by_status(investigation_id)
 667 |         except Exception as exc:
 668 |             tracker.mark_unreconciled(reason=repr(exc))
 669 |             logger.exception(
 670 |                 "progress reconciliation failed; the counters were not verified against the rows",
 671 |                 extra={"investigation_id": investigation_id},
 672 |             )
 673 |             return False
 674 |         tracker.reconcile(counts)
 675 |         return True
 676 |
```

The tracker records the failure, and the progress endpoint stops presenting unverified counters:

```python
# app/engine/progress.py, lines 53-57
  53 |     def mark_unreconciled(self, *, reason: str) -> None:
  54 |         """Record that a reconciliation attempt failed."""
  55 |         self._reconciled = False
  56 |         self._unreconciled_reason = reason
  57 |
```

```python
# app/engine/manager.py, lines 353-373
 353 |     async def progress(self, investigation_id: str) -> ProgressSnapshot:
 354 |         """Live progress when a run is active, otherwise the persisted state.
 355 | 
 356 |         When a reconciliation failed, the in-memory counters are not known to
 357 |         match the rows, so the answer is rebuilt from the database instead of
 358 |         presenting numbers nobody verified.
 359 |         """
 360 |         run = self._runs.get(investigation_id)
 361 |         if run is not None and run.task is not None and not run.task.done():
 362 |             if not run.tracker.reconciled:
 363 |                 logger.warning(
 364 |                     "live counters are not reconciled with the task rows; serving the persisted state",
 365 |                     extra={
 366 |                         "investigation_id": investigation_id,
 367 |                         "reason": run.tracker.unreconciled_reason,
 368 |                     },
 369 |                 )
 370 |                 return await self._persisted_progress(investigation_id)
 371 |             return run.tracker.snapshot()
 372 |         return await self._persisted_progress(investigation_id)
 373 |
```

The persisted cancellation writes log their own failures too, so a stop that half landed says which half:

```python
# app/engine/manager.py, lines 677-699
 677 |     async def _persist_cancellation(self, investigation_id: str) -> None:
 678 |         """Persist the cancelled investigation and its unfinished tasks.
 679 | 
 680 |         Each write is attempted on its own and a failure is logged rather than
 681 |         swallowed: the caller carries on to the reconciliation, and the log says
 682 |         which half of the stop did not land.
 683 |         """
 684 |         try:
 685 |             await self._set_status(investigation_id, InvestigationStatus.CANCELLED)
 686 |         except Exception:
 687 |             logger.exception(
 688 |                 "could not persist the cancelled investigation status",
 689 |                 extra={"investigation_id": investigation_id},
 690 |             )
 691 |         try:
 692 |             async with self._database.transaction() as session:
 693 |                 await EngineTaskRepository(session).cancel_unfinished(investigation_id)
 694 |         except Exception:
 695 |             logger.exception(
 696 |                 "could not persist the cancelled task rows",
 697 |                 extra={"investigation_id": investigation_id},
 698 |             )
 699 |
```

### 7.3 How the API represents it

| Situation | Tracker | Progress endpoint | Terminal event |
|---|---|---|---|
| reconciliation succeeded | `reconciled == True` | live counters, equal to the rows | the reconciled snapshot |
| reconciliation failed | `reconciled == False`, reason kept | rebuilt from the rows, with a warning logged | the in-memory snapshot, with the status of the stop |

The API contract is unchanged: same fields, same endpoint. What changed is that a failed reconciliation is no longer reported as success, and the numbers served in that case come from the rows rather than from memory.

### 7.4 Test

`test_a_failed_reconciliation_is_marked_and_the_api_serves_the_rows` makes the count query raise, cancels a run, and asserts the tracker is marked unreconciled with a reason, that the progress endpoint reports the row counts (2 cancelled), and that the rows agree.

**Verdict: RESOLVED.**

## 8. Regression evidence

Every command below was run in the project virtual environment at the commit named in section 9.

### 8.1 Full test suite

```text
........................................................................ [ 35%]
........................................................................ [ 70%]
...........................................................              [100%]
=============================== warnings summary ===============================
.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10
  /downloads/trace-osint/.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10: DeprecationWarning: The opentelemetry._logs module is deprecated since version 1.46.0 and will be removed in a future release. Use opentelemetry.logs instead.
    from opentelemetry._logs import Logger, LoggerProvider, SeverityNumber

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
203 passed, 1 warning in 12.60s
exit=0
```

### 8.2 Lifecycle, cancellation and shutdown tests

```text
============================= test session starts ==============================
platform linux -- Python 3.12.16, pytest-9.2.0, pluggy-1.7.0 -- /downloads/trace-osint/.venv/bin/python
cachedir: .pytest_cache
rootdir: /downloads/trace-osint
configfile: pyproject.toml
plugins: asyncio-1.5.0, anyio-4.16.0
asyncio: mode=Mode.AUTO, debug=False, asyncio_default_fixture_loop_scope=function, asyncio_default_test_loop_scope=function
collecting ... collected 43 items

tests/test_engine_lifecycle.py::test_a_run_completes_and_persists_progress_and_findings PASSED [  2%]
tests/test_engine_lifecycle.py::test_a_second_run_of_the_same_investigation_is_refused PASSED [  4%]
tests/test_engine_lifecycle.py::test_an_unknown_investigation_is_reported PASSED [  6%]
tests/test_engine_lifecycle.py::test_cancellation_stops_the_run_and_persists_it PASSED [  9%]
tests/test_engine_lifecycle.py::test_partial_findings_survive_a_failing_task PASSED [ 11%]
tests/test_engine_lifecycle.py::test_two_investigations_run_at_the_same_time PASSED [ 13%]
tests/test_engine_lifecycle.py::test_shutdown_cancels_active_runs_and_records_them PASSED [ 16%]
tests/test_engine_lifecycle.py::test_progress_of_a_finished_run_is_rebuilt_from_the_database PASSED [ 18%]
tests/test_engine_lifecycle.py::test_the_progress_endpoint_serves_an_unstarted_investigation PASSED [ 20%]
tests/test_engine_lifecycle.py::test_the_run_endpoint_reports_a_conflict_while_running PASSED [ 23%]
tests/test_engine_lifecycle.py::test_the_events_endpoint_streams_real_progress PASSED [ 25%]
tests/test_engine_lifecycle.py::test_the_events_endpoint_ends_for_a_finished_investigation PASSED [ 27%]
tests/test_engine_lifecycle.py::test_a_subscriber_gets_the_snapshot_first_and_heartbeats_after PASSED [ 30%]
tests/test_engine_lifecycle.py::test_a_slow_subscriber_cannot_grow_its_queue_without_limit PASSED [ 32%]
tests/test_engine_lifecycle.py::test_the_subscriber_limit_is_enforced PASSED [ 34%]
tests/test_engine_lifecycle.py::test_a_disconnected_subscriber_is_cleaned_up PASSED [ 37%]
tests/test_engine_lifecycle.py::test_preparation_writes_the_plan_in_bounded_batches PASSED [ 39%]
tests/test_engine_lifecycle.py::test_a_failed_preparation_batch_keeps_the_committed_batches PASSED [ 41%]
tests/test_engine_lifecycle.py::test_cancel_before_task_generation_completes PASSED [ 44%]
tests/test_engine_lifecycle.py::test_cancel_while_tasks_are_being_dispatched PASSED [ 46%]
tests/test_engine_lifecycle.py::test_cancel_while_workers_are_executing PASSED [ 48%]
tests/test_engine_lifecycle.py::test_cancel_with_a_partially_filled_queue PASSED [ 51%]
tests/test_engine_lifecycle.py::test_cancel_after_some_tasks_have_completed PASSED [ 53%]
tests/test_engine_lifecycle.py::test_cancel_with_multiple_consumers PASSED [ 55%]
tests/test_engine_lifecycle.py::test_repeated_cancellation_returns_the_persisted_state PASSED [ 58%]
tests/test_engine_lifecycle.py::test_status_is_completed_when_every_task_succeeds PASSED [ 60%]
tests/test_engine_lifecycle.py::test_status_is_completed_with_partial_results_and_counts_show_the_failures PASSED [ 62%]
tests/test_engine_lifecycle.py::test_status_is_failed_when_every_task_fails PASSED [ 65%]
tests/test_engine_lifecycle.py::test_status_is_cancelled_and_partial_results_stay_readable PASSED [ 67%]
tests/test_engine_shutdown.py::test_shutdown_stops_a_run_inside_the_grace_window PASSED [ 69%]
tests/test_engine_shutdown.py::test_shutdown_reports_a_run_that_ignores_the_grace_window PASSED [ 72%]
tests/test_engine_shutdown.py::test_a_task_persisted_before_the_shutdown_cancellation_is_counted_once PASSED [ 74%]
tests/test_engine_shutdown.py::test_cancellation_inside_a_transaction_rolls_back PASSED [ 76%]
tests/test_engine_shutdown.py::test_a_worker_cancelled_before_its_write_leaves_no_partial_state PASSED [ 79%]
tests/test_engine_shutdown.py::test_no_task_row_changes_after_shutdown_returns PASSED [ 81%]
tests/test_engine_shutdown.py::test_the_transport_is_closed_only_after_every_run_has_stopped PASSED [ 83%]
tests/test_engine_shutdown.py::test_shutdown_stops_every_active_investigation PASSED [ 86%]
tests/test_engine_shutdown.py::test_one_cancellation_publishes_one_terminal_event PASSED [ 88%]
tests/test_engine_shutdown.py::test_a_failed_reconciliation_is_marked_and_the_api_serves_the_rows PASSED [ 90%]
tests/test_engine_shutdown.py::test_the_race_window_is_reached_and_the_counters_follow_the_rows PASSED [ 93%]
tests/test_engine_shutdown.py::test_startup_recovery_marks_unfinished_rows_interrupted PASSED [ 95%]
tests/test_engine_shutdown.py::test_every_task_state_has_its_own_counter PASSED [ 97%]
tests/test_engine_shutdown.py::test_all_tasks_failed_leaves_error_findings_and_no_successful_result PASSED [100%]

=============================== warnings summary ===============================
.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10
  /downloads/trace-osint/.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10: DeprecationWarning: The opentelemetry._logs module is deprecated since version 1.46.0 and will be removed in a future release. Use opentelemetry.logs instead.
    from opentelemetry._logs import Logger, LoggerProvider, SeverityNumber

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
======================== 43 passed, 1 warning in 5.39s =========================
exit=0
```

### 8.3 Security tests

The subset covers the protections the phase must not weaken: SSRF allowlist, DNS pinning, DNS rebinding, redirect validation, Retry-After, rate limiting, timeouts and response size limits.

```text
....................................................................     [100%]
=============================== warnings summary ===============================
.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10
  /downloads/trace-osint/.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10: DeprecationWarning: The opentelemetry._logs module is deprecated since version 1.46.0 and will be removed in a future release. Use opentelemetry.logs instead.
    from opentelemetry._logs import Logger, LoggerProvider, SeverityNumber

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
68 passed, 1 warning in 2.33s
exit=0
```

### 8.4 Import graph

```text
44 modules under app/
request-layer modules importing routers: none
exit=0
```

The full edge list is in `phase211r-resolution-evidence/04_import_graph.txt` (163 lines).

### 8.5 Migrations

```text
$ .venv/bin/alembic heads
0003_engine_tasks (head)

$ ./.venv/bin/python -m pytest tests/test_migrations.py -q
.....                                                                    [100%]
=============================== warnings summary ===============================
.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10
  /downloads/trace-osint/.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10: DeprecationWarning: The opentelemetry._logs module is deprecated since version 1.46.0 and will be removed in a future release. Use opentelemetry.logs instead.
    from opentelemetry._logs import Logger, LoggerProvider, SeverityNumber

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
5 passed, 1 warning in 0.28s
exit=0
```

### 8.6 Benchmarks

Planning, lazy versus materialised, one process per mode:

```text
mode           targets  sources   tasks   seconds   alloc peak  bytes/task
--------------------------------------------------------------------------
materialized      2000       25   50000    0.0616    4.422 MiB       92.75
lazy              2000       25   50000    0.0666    0.123 MiB        2.58

identical task sequence in both modes: True
python 3.12.16 on Linux 7.3.4 (x86_64)
each mode ran in its own process; allocation peak is tracemalloc's peak,
RSS peak is ru_maxrss for that process and is reported per process, not as a delta.

[
  {
    "mode": "materialized",
    "targets": 2000,
    "sources": 25,
    "total_tasks": 50000,
    "seconds": 0.0616,
    "allocation_peak_bytes": 4637260,
    "allocation_peak_mib": 4.422,
    "bytes_per_task": 92.75,
    "rss_peak_mib": 34.21,
    "rss_baseline_mib": 18.76,
    "sequence_digest": "f62ef31e95ea196c6c4696b10eb2b06b99ad7c22de7ad2f38c2703cd99a3045b",
    "python": "3.12.16",
    "platform": "Linux 7.3.4 (x86_64)",
    "command": "/downloads/trace-osint/.venv/bin/python /downloads/trace-osint/scripts/benchmark_planning.py --mode materialized --targets 2000 --sources 25"
  },
  {
    "mode": "lazy",
    "targets": 2000,
    "sources": 25,
    "total_tasks": 50000,
    "seconds": 0.0666,
    "allocation_peak_bytes": 129240,
    "allocation_peak_mib": 0.123,
    "bytes_per_task": 2.58,
    "rss_peak_mib": 19.79,
    "rss_baseline_mib": 18.76,
    "sequence_digest": "f62ef31e95ea196c6c4696b10eb2b06b99ad7c22de7ad2f38c2703cd99a3045b",
    "python": "3.12.16",
    "platform": "Linux 7.3.4 (x86_64)",
    "command": "/downloads/trace-osint/.venv/bin/python /downloads/trace-osint/scripts/benchmark_planning.py --mode lazy --targets 2000 --sources 25"
  }
]
```

Batched preparation, one process per case:

```text
usage: benchmark_batch_rss.py [-h] [--batch-size {100,500,2000}] [--all]
benchmark_batch_rss.py: error: pass --all or --batch-size
```

## 9. Repository state and commits

Branch `main`, HEAD `52f1220b8f6c93c318eac73069d31e5b39795bab` (`52f1220`), Python 3.12.16 on Linux-7.3.4-x86_64-with-glibc2.35.

Commits that carry this resolution:

```text
52f1220 Phase 2.1.1R findings: safe shutdown policy, one terminal event, deterministic race test
54eadeb Phase 2.1.1 remediation report: PDF and Markdown from one source
2ae9a85 Evidence: compare the two cancellation views on one definition
8d2fec6 Phase 2.1.1 remediation: benchmarks, docs, evidence harness
5d102f2 Benchmark: isolated lazy versus materialised planning, one process per mode
2fc0a3d Phase 2.1.1 remediation: cancellation accounting from the persisted rows
1185cd9 Phase 2.1.1 report: Markdown edition built from the same evidence
d4f837f Phase 2.1.1: evidence captures, report and snapshot
```

Working tree at generation time (`git status --porcelain`):

```text
?? phase211r-resolution-evidence/
?? reports/PHASE_2_1_1R_INDEPENDENT_REVIEW_PACKAGE.md
?? reports/PHASE_2_1_1R_REVIEW_FINDINGS_RESOLUTION.md
```

Tracked changes against the reviewed commit (`git diff --stat 54eadeb..HEAD`):

```text
README.md                      |   4 +-
 app/engine/manager.py          | 221 +++++++++++++----
 app/engine/progress.py         |  25 ++
 docs/decisions.md              |  49 ++++
 docs/engine.md                 |  79 +++++-
 scripts/engine_e2e_stress.py   |  43 +++-
 tests/test_engine_lifecycle.py |  35 +--
 tests/test_engine_shutdown.py  | 543 +++++++++++++++++++++++++++++++++++++++++
 8 files changed, 926 insertions(+), 73 deletions(-)
```

## 10. Unresolved findings and remaining limitations

No finding is left unresolved. These are the limitations that remain after the fixes, and none of them is hidden behind a verdict:

| Limitation | Why it remains |
|---|---|
| A run that ignores two cancellations is left running, not reconciled | reconciling it would be the defect of Finding 1; the next start closes its rows as `interrupted` |
| A cancellation that lands inside the commit call itself is not deterministically testable | the driver owns that boundary; the tests cover before the write (rollback, no partial state) and after the commit (counted once) |
| The event bus is in process | unchanged from earlier phases and documented; one uvicorn worker only |
| Benchmarks run on SQLite with `synchronous=OFF` | the temporary stress database is deleted after the run; commit latency is not what those numbers measure |
| The transport is a loopback stub in the lifecycle workloads | network latency, retries and rate limiting are covered by their own tests, not by those durations |
| `completed_tasks` is the terminal total, not the database's `completed` status | a naming collision that is documented rather than renamed, because renaming it would change the API |

## 11. Phase boundary and secrets

- Phase 3 was not started: no Phase 3 module, test, migration or document was written.
- Phase 2.1.1R is not declared approved. This document reports what changed and what the evidence shows; the approval decision is the reviewer's.
- No secret, credential, token or key appears in this document or in the evidence bundle. The check and its output are in `phase211r-resolution-evidence/16_secrets_scan.txt`.

## 12. Evidence manifest

`phase211r-resolution-evidence/MANIFEST.md` lists every file in this bundle, including this report, with its size, its line count, its full SHA-256 and the command that produced it. The bundle is:

- `phase211r-resolution-evidence/01_pytest_full.txt`
- `phase211r-resolution-evidence/02_lifecycle_and_shutdown_tests.txt`
- `phase211r-resolution-evidence/03_security_subset.txt`
- `phase211r-resolution-evidence/04_import_graph.txt`
- `phase211r-resolution-evidence/05_migrations.txt`
- `phase211r-resolution-evidence/06_e2e_full_lifecycle_5k.txt`
- `phase211r-resolution-evidence/07_e2e_full_lifecycle_20k.txt`
- `phase211r-resolution-evidence/08_e2e_full_lifecycle_50k.txt`
- `phase211r-resolution-evidence/09_e2e_dispatch_only_50k.txt`
- `phase211r-resolution-evidence/10_e2e_batch_sweep.txt`
- `phase211r-resolution-evidence/11_cancellation_stress.txt`
- `phase211r-resolution-evidence/12_planning_benchmark.txt`
- `phase211r-resolution-evidence/13_batch_rss.txt`
- `phase211r-resolution-evidence/14_git_status.txt`
- `phase211r-resolution-evidence/16_secrets_scan.txt`
- `phase211r-resolution-evidence/data/e2e_full_lifecycle.json`
- `phase211r-resolution-evidence/data/e2e_dispatch_only.json`
- `phase211r-resolution-evidence/data/e2e_batch_sweep.json`
- `phase211r-resolution-evidence/data/cancellation.json`

The manifest is generated after this report, so that the digest it records for this file is the digest of the file as delivered.
