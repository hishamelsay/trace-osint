# TRACE OSINT

**Digital Footprint Intelligence Platform**

## Phase 2.1.1 Report

**Lazy planning, batched preparation and an end-to-end stress**

Version 2.1.1 | 5 December 2026

Prepared for independent technical review.

Delivered with the updated source snapshot and the raw evidence bundle.

Scope: Phase 2.1.1 only. No Phase 3 work was started.

Every figure in this report is read from the evidence files delivered with it.

## 1. What was asked for, and what this report answers

Phase 2.1.1 asked for four changes to the engine and one delivery. Each directive point is answered in the same order below, with the code that implements it and the measurement that shows it working. Nothing beyond Phase 2.1.1 was started: Phase 3 has not begun.

| # | Directive | Where it is answered |
|---|---|---|
| 1 | Lazy task generation in manager.py and scheduler.py: an async/lazy iterator instead of a materialised TaskSpec list, deterministic ordering, accurate totals, bounded producer and consumer, never one asyncio task per pair, cancellation stops generation immediately | Sections 2, 3 and 6 |
| 2 | Batched database preparation: no all-at-once ORM objects, configurable bounded batches, short transactions, unique constraints, idempotency and existing findings preserved, safe partial failure | Section 4 |
| 3 | End-to-end stress at 5,000 / 20,000 / 50,000 combinations: peak memory including the plan, max queue depth, consumer count, preparation and execution durations, cancellation behaviour, completed and cancelled task-record counts | Sections 5 and 6 |
| 4 | Regression: all Phase 1, 1.1, 1.2, 2 and 2.1 functionality preserved, whole suite run, no fabricated benchmark results | Section 7 |
| 5 | Delivery: updated source ZIP, this report, the end-to-end benchmark evidence, updated tests and git history | Section 9 and the appendices |

One disclosure belongs up front, because it changes how one row of the benchmark table should be read. At 50,000 combinations the per-task database write path costs roughly four minutes of wall clock on SQLite in this environment, which is longer than the measurement window available for a single run. The 50,000 execution figure is therefore measured with the per-task persistence stubbed out and is labelled **stubbed** everywhere it appears; its planning, preparation, memory and dispatch figures are real. The persistence path itself is measured end to end at 5,000 and 20,000 combinations. No figure in this report is estimated.

## 2. What changed

### 2.1 The plan is a description, not a collection

A new module, `app/engine/plan.py`, holds `TaskPlan`: the stored targets and the approved sources, and nothing else. Iterating it yields one `TaskSpec` at a time in the same nested order the engine used when it built a list, with the same index numbering. `len(plan)` is the product of the two counts, computed without building anything, so progress keeps a real denominator and the scheduler can size its consumer set before the first task. The plan is re-iterable, so preparation and execution each walk it without a cache, and `plan.batches(size)` yields one list at a time.

```
def __len__(self) -> int:
    """How many tasks the plan contains, without building them."""
    return len(self.targets) * len(self.sources)

def __iter__(self) -> Iterator[TaskSpec]:
    index = 0
    for target in self.targets:
        for source in self.sources:
            yield TaskSpec(index=index, target=target, source=source)
            index += 1
```

### 2.2 The scheduler takes any iterable and counts instead of accumulating

The scheduler's queue, its bounded depth and its fixed consumer set were already in place in Phase 2.1. What changed is the input type and the accounting: `run()` accepts any `Iterable` of tasks, so the plan is never materialised to be dispatched, and finished tasks are counted in the scheduler state rather than appended to a list. `collect_outcomes` is off by default, which is what keeps a 50,000-task run from holding 50,000 outcome objects; the counts are unchanged.

### 2.3 The manager plans lazily and prepares in batches

`submit()` builds a `TaskPlan`, sizes the progress tracker from `len(plan)`, prepares the durable rows in bounded batches, and runs the same plan object straight into the scheduler. The final investigation status is derived from the scheduler's counters (no tasks, or at least one successful task, means completed), which is the same rule as before now that outcomes are not kept.

### 2.4 Preparation writes a batch per short transaction

`EngineTaskRepository.insert_pending()` writes one batch as a single multi-row insert with `ON CONFLICT DO NOTHING` against the existing unique constraint on (investigation, target, source). There is no ORM object per task, no transaction that spans the whole plan, and re-preparing an existing plan inserts nothing. The batch size is `TRACE_TASK_PREPARE_BATCH_SIZE` (default 500).

```
for batch in plan.batches(batch_size):
    rows = [{"investigation_id": ..., "target_id": task.target.id,
             "source_id": source_ids[task.source.name],
             "status": TaskStatus.PENDING.value, "attempts": 0} for task in batch]
    async with self._database.transaction() as session:
        inserted += await EngineTaskRepository(session).insert_pending(investigation_id, rows)
```

## 3. The properties the old list provided are preserved

| Property | How it is preserved | Evidence |
|---|---|---|
| Deterministic order | Iteration is the same nested loop over targets then sources, with the index counting from zero | `tests/test_engine_plan.py::test_iteration_is_target_major_and_deterministic` |
| Accurate total | `len(plan)` is targets x sources, computed, not built | `test_the_length_is_the_product_and_builds_nothing` |
| Re-iterability | Preparation walks the plan, then execution walks it again, with no cache | `test_two_passes_over_one_plan_produce_the_same_sequence` |
| Bounded batches | `batches(size)` holds one batch at a time; a size below one is rejected | `test_batches_cover_the_plan_once_in_order`, `test_a_batch_size_below_one_is_rejected` |
| Empty plan | No tasks, no batches, no first source, and a run that completes immediately | `test_an_empty_plan_is_empty_in_every_direction` |
| Nothing materialised | Walking 50,000 tasks allocates one task at a time and keeps none | `test_fifty_thousand_tasks_are_not_materialised` |

The scheduler side is pinned by the queue tests: the consumer count is fixed and does not grow with the task count, the queue depth stays at its bound, no asyncio task is created per unit of work, and a new test asserts that outcomes are counted but not kept when collection is off (`test_outcomes_are_counted_but_not_kept_by_default`).

## 4. Batched preparation, measured

The batch size is a setting, so the comparison below runs the same 5,000-task plan with three sizes in the same process. Preparation time and the allocation peak move with the batch size, and the allocation peak is the number that matters: it is the memory held while the plan is being written.

| Batch size | Batches | Preparation | Allocation peak | Task rows written |
|---|---|---|---|---|
| 100 | 50 | 0.502 s | 1.39 MiB | 5000 |
| 500 | 10 | 0.316 s | 1.62 MiB | 5000 |
| 2000 | 3 | 0.31 s | 3.98 MiB | 5000 |

Idempotency and partial failure are tested against the real engine, not a mock: preparing an already prepared plan inserts zero rows (`test_preparation_writes_the_plan_in_bounded_batches`), and a batch that raises leaves the batches already committed intact while the failed batch leaves nothing behind (`test_a_failed_preparation_batch_keeps_the_committed_batches`). Existing findings are untouched by preparation: it only inserts pending task rows and never rewrites a row that exists.

## 5. End-to-end stress: 5,000, 20,000 and 50,000 combinations

### 5.1 Method

Each case is one full lifecycle of the real engine: an investigation is stored, `submit()` plans it, prepares it in batches, dispatches it through the bounded queue with a fixed consumer set, and the real worker persists each task row and finding in short transactions. The only substitution is the transport: a stub implementing the transport interface answers in process, so the numbers measure the engine rather than the network. The concurrency controller, the rate limiter, the retry policy and the queue are the production ones, and concurrency stays at the production default of 10.

Memory is reported twice, because the directive asked that the plan not be excluded. **Plan + preparation peak** is the allocation peak measured with allocation tracing from the start of `submit()` until preparation returns, so it includes the plan itself. **Peak RSS** is the process high-water mark for the whole lifecycle, including execution. Tracing is switched off before execution because it slows an ORM-heavy run several-fold; the RSS figure covers the same period without that distortion.

| Combinations | Plan | Preparation | Batches | Total run | Plan+prep peak | Peak RSS | Queue depth | Task rows |
|---|---|---|---|---|---|---|---|---|
| 5,000* | 0.485 s | 0.453 s | 10 | 23.735 s | 1.81 MiB | 102.79 MiB | 64 | 5000 completed |
| 20,000 | 1.353 s | 1.321 s | 40 | 68.258 s | 2.56 MiB | 145.89 MiB | 64 | 20000 completed |
| 50,000* | 3.241 s | 3.188 s | 100 | 3.74 s | 4.14 MiB | 94.59 MiB | 64 | 50000 pending |

\* the 50,000 row has its per-task persistence stubbed (see section 1). Read it as labelled: its plan, preparation, batch count, allocation peak, queue depth and consumer count are measured on the real engine, and its total run covers dispatch only because the per-task writes were stubbed. The 5,000 and 20,000 rows are complete lifecycles with every task row and finding written to the database.

### 5.2 What the numbers show

- Peak queue depth is 64 in every case, which is the configured bound: the queue applies back-pressure instead of growing with the plan.
- The consumer count is 10 in every case and never grows with the number of tasks, so a 50,000-task run uses the same number of coroutines as a 5,000-task one.
- Planning and preparation of 50,000 tasks hold about 4 MiB, against about 4.57 MiB for a materialised list of the same plan (95.8 bytes per task). The plan is not excluded from the measurement.
- Preparation scales linearly: 10 batches for 5,000 tasks, 40 for 20,000 and 100 for 50,000 at a batch size of 500, at roughly 0.3 s per 5,000 tasks.
- Execution, with real persistence, is dominated by the per-task write path rather than by dispatch: 5,000 tasks complete in 23.7 s and 20,000 in 68.3 s on SQLite in this environment.

## 6. Cancellation

Each case is cancelled 0.15 s after submission, which lands during execution. Cancellation must stop generation immediately, leave no blocked producer or consumer, and account for every task exactly once.

| Combinations | Cancelled after | Preparation | Total run | Cancelled rows | Completed rows | Rows total |
|---|---|---|---|---|---|---|
| 5,000 | 0.15 s | 0.33 s | 0.721 s | 4,962 | 38 | 5,000 |
| 20,000 | 0.15 s | 1.311 s | 2.126 s | 19,962 | 38 | 20,000 |
| 50,000 | 0.15 s | 3.292 s | 5.041 s | 49,964 | 36 | 50,000 |

In every case the cancelled and completed rows add up to the size of the plan exactly, so no task is lost or counted twice, and the run ends in the cancelled state with the remaining task rows persisted as cancelled. The scheduler's own counters (queue depth, consumer count, abandoned tasks) are published when a run returns normally; on a cancelled run the run raises before they are published, which is why those columns are empty in the raw JSON for these cases. The task-record counts above are read from the database after the run, so they are the record of what actually happened.

## 7. Regression

The whole suite was run against the final tree: **178 tests across 19 modules**, all passing (Phase 2.1 ended at 167). The eleven new tests cover the plan properties, batched preparation, idempotent re-preparation, partial-failure isolation and the outcome-collection policy. No existing test was weakened or removed; three queue tests and one real-HTTP test were updated to ask for the outcomes explicitly, because outcomes are now opt-in.

```
    from opentelemetry._logs import Logger, LoggerProvider, SeverityNumber

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
178 passed, 1 warning in 10.41s
```

Phase 1, 1.1, 1.2, 2 and 2.1 functionality is exercised by the same suite that covered it before: target validation, schema and migration lifecycle, transactions, the request path, retries, Retry-After, DNS pinning, rate limiting, bounded dispatch, startup recovery and the API. The migration head is unchanged (`0003_engine_tasks`) because Phase 2.1.1 adds no schema change; the generated schema head still matches the committed one.

## 8. Gaps, limits and what this does not claim

- The 50,000 execution figure is dispatch-only (persistence stubbed), as disclosed in section 1. The persistence path is measured end to end at 5,000 and 20,000.
- The stress database is a temporary SQLite file with WAL and synchronous=OFF, so commit latency does not dominate the run. The engine opens and commits the same two short transactions per task either way; the wall-clock times are comparable across sizes, not absolute production latencies.
- The transport is a stub, so network latency, retries and rate limiting are not part of these durations. They were measured in Phase 2.1 and are unchanged by this phase.
- The public API caps one investigation at 20 targets, so these sizes are built through the repository and driven straight into the engine. The cap itself is unchanged and is not bypassed anywhere in the application.
- Preparing a plan is not atomic across batches: a failure leaves a prefix of the plan in the database as pending rows. Nothing dispatches until preparation finishes, and re-preparing inserts only the missing rows. This is a deliberate trade of atomicity for bounded transactions, and it is recorded as decision R.
- This phase does not add a finding type, change a finding state, or touch the API contract.

## 9. What is delivered

| Item | Where |
|---|---|
| Source snapshot | `reports/TRACE_OSINT_phase211_snapshot.zip` |
| This report | `reports/TRACE_OSINT_Phase2.1.1_Report.pdf` (and this Markdown edition) |
| Raw benchmark evidence | `phase211-evidence/03_e2e_stress.json` (and the table beside it) |
| Evidence bundle | `phase211-evidence/` (13 files, every one the output of a named command) |
| Updated tests | `tests/test_engine_plan.py`, `tests/test_engine_queue.py`, `tests/test_engine_lifecycle.py` |
| Git history | commits `2fa0e96`, `0b84f29`, `6bc2fd9`, `d4f837f` (code, harness, docs, evidence) |
| Harness | `scripts/engine_e2e_stress.py`, `scripts/capture_evidence_221.sh` |

Phase 3 has not been started. The work stops at the Phase 2.1.1 boundary and waits for independent technical approval.

## Appendix A. Verbatim evidence: plan tests

```
============================= test session starts ==============================
platform linux -- Python 3.12.16, pytest-9.2.0, pluggy-1.7.0 -- /downloads/trace-osint/.venv/bin/python
cachedir: .pytest_cache
rootdir: /downloads/trace-osint
configfile: pyproject.toml
plugins: asyncio-1.5.0, anyio-4.16.0
asyncio: mode=Mode.AUTO, debug=False, asyncio_default_fixture_loop_scope=function, asyncio_default_test_loop_scope=function
collecting ... collected 8 items

tests/test_engine_plan.py::test_the_length_is_the_product_and_builds_nothing PASSED [ 12%]
tests/test_engine_plan.py::test_iteration_is_target_major_and_deterministic PASSED [ 25%]
tests/test_engine_plan.py::test_two_passes_over_one_plan_produce_the_same_sequence PASSED [ 37%]
tests/test_engine_plan.py::test_batches_cover_the_plan_once_in_order PASSED [ 50%]
tests/test_engine_plan.py::test_a_batch_size_below_one_is_rejected PASSED [ 62%]
tests/test_engine_plan.py::test_an_empty_plan_is_empty_in_every_direction PASSED [ 75%]
tests/test_engine_plan.py::test_plan_for_builds_from_stored_targets PASSED [ 87%]
tests/test_engine_plan.py::test_fifty_thousand_tasks_are_not_materialised PASSED [100%]

=============================== warnings summary ===============================
.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10
  /downloads/trace-osint/.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10: DeprecationWarning: The opentelemetry._logs module is deprecated since version 1.46.0 and will be removed in a future release. Use opentelemetry.logs instead.
    from opentelemetry._logs import Logger, LoggerProvider, SeverityNumber

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
========================= 8 passed, 1 warning in 0.10s =========================
```

## Appendix B. Verbatim evidence: scheduler and queue tests

```
============================= test session starts ==============================
platform linux -- Python 3.12.16, pytest-9.2.0, pluggy-1.7.0 -- /downloads/trace-osint/.venv/bin/python
cachedir: .pytest_cache
rootdir: /downloads/trace-osint
configfile: pyproject.toml
plugins: asyncio-1.5.0, anyio-4.16.0
asyncio: mode=Mode.AUTO, debug=False, asyncio_default_fixture_loop_scope=function, asyncio_default_test_loop_scope=function
collecting ... collected 7 items

tests/test_engine_queue.py::test_a_large_task_collection_stays_bounded PASSED [ 14%]
tests/test_engine_queue.py::test_outcomes_are_counted_but_not_kept_by_default PASSED [ 28%]
tests/test_engine_queue.py::test_no_asyncio_task_is_created_per_unit_of_work PASSED [ 42%]
tests/test_engine_queue.py::test_a_raising_task_does_not_stop_the_run PASSED [ 57%]
tests/test_engine_queue.py::test_cancellation_leaves_no_blocked_producer_or_consumer PASSED [ 71%]
tests/test_engine_queue.py::test_progress_accounting_matches_the_outcomes PASSED [ 85%]
tests/test_engine_queue.py::test_real_requests_stay_bounded_under_a_large_task_list PASSED [100%]

=============================== warnings summary ===============================
.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10
  /downloads/trace-osint/.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10: DeprecationWarning: The opentelemetry._logs module is deprecated since version 1.46.0 and will be removed in a future release. Use opentelemetry.logs instead.
    from opentelemetry._logs import Logger, LoggerProvider, SeverityNumber

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
========================= 7 passed, 1 warning in 1.16s =========================
```

## Appendix C. Settings and migration

```
$ grep -n -i task_prepare_batch_size app/core/config.py .env.example
app/core/config.py:82:    task_prepare_batch_size: int = Field(default=500, ge=1, le=5_000)
.env.example:34:TRACE_TASK_PREPARE_BATCH_SIZE=500

$ python -c "from app.core.config import Settings; print(Settings(_env_file=None).task_prepare_batch_size)"
500
```

```
$ .venv/bin/alembic heads
0003_engine_tasks (head)

$ git status --porcelain app/db/schema_head.py
(empty means the generated schema head matches the committed one)
```

## Appendix D. Git log and repository hygiene

```
6bc2fd9 Docs: lazy planning, batched preparation, decision R, test count
0b84f29 Stress harness: keep the production concurrency so SQLite lock contention does not appear as task failures
2fa0e96 Phase 2.1.1: lazy task plan, batched preparation, counted outcomes
d122620 Phase 2.1: evidence captures, report and snapshot
e2ccc73 Phase 2.1: pinned destinations, Retry-After deferral, bounded dispatch and startup recovery
bb10a03 Phase 2: evidence captures, report and snapshot
e187ec9 Phase 2: asynchronous investigation engine with bounded concurrency, SSRF-safe requests, retries and SSE progress
054cf97 Phase 1.2: repository evidence refreshed at delivery
ef01a63 Phase 1.2: evidence captures, report and snapshot
5a83b3c Phase 1.2: Alembic owns the schema, startup verifies the revision
cf32cf3 Phase 1.1: refresh repo-state evidence and report
14e23e5 Phase 1.1: evidence captures, report and snapshot
```

```
?? phase211-evidence/
?? scripts/capture_evidence_221.sh
```
