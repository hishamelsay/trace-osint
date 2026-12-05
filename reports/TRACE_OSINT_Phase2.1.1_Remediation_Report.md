## 1. Executive Summary

This report answers the four findings of the independent review of Phase 2.1.1, records the corrections made, and gives the evidence for each claim. The repository was inspected before anything was changed; one finding was a real defect, one was a measurement flaw in our own evidence, one was a measurement flaw in our own benchmark harness, and one asked us to justify semantics that turned out to be intended. No Phase 3 work was started and Phase 2.1.1 is not declared approved here.

| Directive task | Verdict | Status |
|---|---|---|
| 1. Cancellation and progress consistency | Confirmed: a real defect, a window between the row write and the counter | Implemented, tested |
| 2. Fair lazy versus materialised benchmark | Confirmed: the earlier comparison was not equivalent | Implemented, measured |
| 3. Isolated peak RSS benchmarks | Confirmed: several cases shared one process, so ru_maxrss was inherited | Implemented, measured |
| 4. Investigation status semantics | Not a defect: COMPLETED means the run finished. The meaning was undocumented, not wrong | Documented, tested |

State of the work, in the vocabulary the directive asks for: the four corrections are **implemented** and **tested successfully**; the two benchmarks are **tested with limitations** (each limitation is named in section 14); nothing in this phase is **not tested** or **not implemented**. The full suite is 190 tests, all passing.

## 2. Review Findings

Each finding was checked against the source before any change, and the check is recorded here because two of the four were about our evidence rather than about the engine.

- **Task 1, cancellation and progress consistency.** The reviewer saw 38 completed and 4,962 cancelled rows against a progress snapshot of 5,000 completed and 4,963 cancelled. The discrepancy is real and reproducible. It is not a counter that drifts: it is a window between two writes (section 3).
- **Task 2, lazy versus materialised memory.** Our earlier comparison put the plan and its database preparation in one figure and the materialised list alone in the other. The reviewer is right that the two were not equivalent, and the earlier report did not make that clear enough.
- **Task 3, peak RSS.** Our batch-size sweep ran three cases in one process while reading ru_maxrss, which is a process high-water mark: the second and third cases could only measure at least what the first reached. The numbers in the earlier report were real but not comparable across rows.
- **Task 4, investigation status.** The rule was: no tasks, or at least one successful task, means COMPLETED; every task failing means FAILED. The reviewer asked whether that is intended. It is, and the defect was that it was nowhere written down.

## 3. Root Cause Analysis

### 3.1 The cancellation window

The worker persists the task row and then returns the outcome; the scheduler records that outcome in the progress tracker after the worker returns. A cancellation delivered inside that window cancels the coroutine after the row is committed but before the tracker sees the outcome. The manager then called `ProgressTracker.cancelled_remaining()`, which assumed that a task the tracker had not seen finish had never run, and counted that task as cancelled while the database held it completed. That is exactly one task, which is what the reviewer measured.

### 3.2 The naming collision

The second half of the confusion is vocabulary. The progress snapshot's `completed_tasks` is the terminal total (successful + failed + cancelled + interrupted). The database's `completed` status means the task succeeded. Two different quantities shared one word, and the reviewer's example is the pair read side by side.

### 3.3 The two benchmark flaws

The planning comparison measured different work on each side, and the RSS sweep measured several cases in one process. Both were flaws in how we measured, not in what the engine does, and both are fixed by isolating the measurement: one strategy per process, one batch size per process, identical inputs and identical boundaries.

## 4. Implemented Corrections

- **ProgressTracker.reconcile(counts)** sets every counter from the persisted task rows.
- **Manager reconciliation.** On the cancellation path and on shutdown the manager persists the stop and then reconciles the tracker from the rows, so each task contributes to exactly one terminal state.
- **cancelled_remaining()** is kept for callers that hold no database counts and documented as a guess that is no longer used on the cancellation path.
- **Documentation of the two vocabularies**: terminal total versus the completed status.
- **Twelve deterministic tests**: eight cancellation scenarios and four investigation-status cases.
- **scripts/benchmark_planning.py**: lazy versus materialised planning, one process per mode, identical targets, sources, task specifications and boundaries, no database.
- **scripts/benchmark_batch_rss.py**: batch sizes 100, 500 and 2,000, one case per fresh process, allocation peak and peak RSS reported separately.
- **scripts/cancellation_consistency_table.py**: compares the two views of a cancelled run on one definition, from the same evidence file.
- **docs and decisions**: task states, cancellation accounting, investigation status semantics, benchmark methodology and its limits (decisions S and T).

## 5. Files Changed

| File | Change |
|---|---|
| app/engine/progress.py | reconcile() added; cancelled_remaining() documented as a guess |
| app/engine/manager.py | reconcile after persisting a stop, on cancel and on shutdown |
| tests/test_engine_lifecycle.py | 8 cancellation tests, 4 status tests |
| scripts/benchmark_planning.py | new: isolated lazy versus materialised benchmark |
| scripts/benchmark_batch_rss.py | new: one process per batch-size case |
| scripts/cancellation_consistency_table.py | new: the two views compared on one definition |
| scripts/capture_evidence_221r.sh | new: the evidence bundle |
| scripts/write_evidence_manifest.py | new: the manifest with hashes |
| README.md, docs/engine.md, docs/architecture.md, docs/decisions.md | semantics, methodology, limits |

## 6. Cancellation Consistency Results

Each run below was cancelled 0.15 s after submission, at 5,000, 20,000 and 50,000 combinations, with real persistence. The two views are read from the same evidence file and compared on one definition: progress's terminal total equals the row count, and progress's successful count (terminal minus cancelled minus failed) equals the rows in the completed status.

| Combinations | Run | Rows total | Rows cancelled | Progress cancelled | Rows completed | Progress successful | Agree |
|---|---|---|---|---|---|---|---|
| 5,000 | 0.782 s | 5,000 | 4,948 | 4,948 | 52 | 52 | yes |
| 20,000 | 2.234 s | 20,000 | 19,949 | 19,949 | 51 | 51 | yes |
| 50,000 | 5.208 s | 50,000 | 49,949 | 49,949 | 51 | 51 | yes |

Every row agrees, and the twelve tests below pin the same invariants at a size the suite can run: the planned total, the persisted counts by state, the progress counts by state, the terminal sum equal to the plan, the investigation status, and no surviving trace-* task.

```
============================= test session starts ==============================
platform linux -- Python 3.12.16, pytest-9.2.0, pluggy-1.7.0 -- /downloads/trace-osint/.venv/bin/python
cachedir: .pytest_cache
rootdir: /downloads/trace-osint
configfile: pyproject.toml
plugins: asyncio-1.5.0, anyio-4.16.0
asyncio: mode=Mode.AUTO, debug=False, asyncio_default_fixture_loop_scope=function, asyncio_default_test_loop_scope=function
collecting ... collected 30 items / 16 deselected / 14 selected

tests/test_engine_lifecycle.py::test_cancellation_stops_the_run_and_persists_it PASSED [  7%]
tests/test_engine_lifecycle.py::test_shutdown_cancels_active_runs_and_records_them PASSED [ 14%]
tests/test_engine_lifecycle.py::test_cancel_before_task_generation_completes PASSED [ 21%]
tests/test_engine_lifecycle.py::test_cancel_while_tasks_are_being_dispatched PASSED [ 28%]
tests/test_engine_lifecycle.py::test_cancel_while_workers_are_executing PASSED [ 35%]
tests/test_engine_lifecycle.py::test_cancel_immediately_after_a_task_is_persisted PASSED [ 42%]
tests/test_engine_lifecycle.py::test_cancel_with_a_partially_filled_queue PASSED [ 50%]
tests/test_engine_lifecycle.py::test_cancel_after_some_tasks_have_completed PASSED [ 57%]
tests/test_engine_lifecycle.py::test_cancel_with_multiple_consumers PASSED [ 64%]
tests/test_engine_lifecycle.py::test_repeated_cancellation_returns_the_persisted_state PASSED [ 71%]
tests/test_engine_lifecycle.py::test_status_is_completed_when_every_task_succeeds PASSED [ 78%]
tests/test_engine_lifecycle.py::test_status_is_completed_with_partial_results_and_counts_show_the_failures PASSED [ 85%]
tests/test_engine_lifecycle.py::test_status_is_failed_when_every_task_fails PASSED [ 92%]
tests/test_engine_lifecycle.py::test_status_is_cancelled_and_partial_results_stay_readable PASSED [100%]

=============================== warnings summary ===============================
.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10
  /downloads/trace-osint/.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10: DeprecationWarning: The opentelemetry._logs module is deprecated since version 1.46.0 and will be removed in a future release. Use opentelemetry.logs instead.
    from opentelemetry._logs import Logger, LoggerProvider, SeverityNumber

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
================= 14 passed, 16 deselected, 1 warning in 2.32s =================
```

## 7. Benchmark Methodology

Three harnesses, each measuring one thing, each isolating the thing it measures.

- **scripts/benchmark_planning.py** (workload B): materialised planning builds the complete list of TaskSpec objects; lazy planning builds the TaskPlan and walks it once, discarding each task. Both run in their own process, use identical targets, sources and task specifications, and are timed and traced over the same step: producing every task. The equivalence digest of the two produced sequences is printed, so a reader can see they are the same tasks in the same order. No database, no scheduler, no network.
- **scripts/benchmark_batch_rss.py** (workload C): one batch size per fresh process, preparing the same 5,000-task plan through the real preparation path, with nothing dispatched.
- **scripts/engine_e2e_stress.py** (workloads D, E, F): whole lifecycles. Its cancellation mode produced the numbers in section 6.

**What each memory number means.** An _allocation peak_ is tracemalloc's peak of Python object allocations during the measured step; it is the figure that moves with the plan and with the batch size. A _peak RSS_ is the operating system's high-water mark for the whole process, including the interpreter, SQLAlchemy, the SQLite page cache and the ORM identity map. It can only rise, so a small difference between two cases is not evidence that one of them used no memory; no such claim is made anywhere in this report.

## 8. Lazy versus Materialized Results

| Mode | Targets | Sources | Tasks | Planning time | Allocation peak | Bytes per task |
|---|---|---|---|---|---|---|
| materialized | 2,000 | 25 | 50,000 | 0.0623 s | 4.422 MiB | 92.75 |
| lazy | 2,000 | 25 | 50,000 | 0.0645 s | 0.123 MiB | 2.58 |

Identical inputs (2,000 targets, 25 sources, 50,000 tasks), identical measurement boundaries, one process per mode. Python 3.12.16 on Linux 7.3.4 (x86_64). Command: `.venv/bin/python scripts/benchmark_planning.py --all`.

The two modes produced the same task sequence (digest match: **yes**), so the memory difference is a difference of strategy, not of workload. Producing every task costs about the same wall-clock time either way; what changes is what is held: the materialised list keeps every task, the lazy plan keeps the two small inputs and one task at a time.

## 9. Batch RSS Results

| Batch size | Batches | Rows | Preparation | Allocation peak | Peak RSS |
|---|---|---|---|---|---|
| 100 | 50 | 5,000 | 0.3798 s | 0.342 MiB | 82.61 MiB |
| 500 | 10 | 5,000 | 0.3194 s | 0.96 MiB | 83.48 MiB |
| 2000 | 3 | 5,000 | 0.2973 s | 3.321 MiB | 88.52 MiB |

Each row is a separate process that ran exactly one case: it started fresh, created its own temporary SQLite database (WAL, synchronous=OFF), prepared the same 5,000-task plan, printed its measurement and exited. Peak RSS is reported as an absolute value per process, never as a delta, and it includes the interpreter and the SQLite page cache, which is why the RSS column moves far less than the allocation column. The allocation peak is the number that follows the batch size: a batch holds its rows in memory before the insert. Command: `.venv/bin/python scripts/benchmark_batch_rss.py --all`.

## 10. Investigation Status Semantics

| Concept | Meaning | Where it is visible |
|---|---|---|
| Investigation execution status | COMPLETED: the run finished (no tasks, or at least one successful). FAILED: every task failed. CANCELLED: the run was stopped | Investigation row and API |
| Task status | pending, running, completed, failed, cancelled, interrupted | engine_tasks rows |
| Successful task count | rows in the completed status | progress successful_tasks |
| Failed task count | rows in the failed status | progress failed_tasks |
| Cancelled task count | rows that had not reached a terminal state at the stop | progress cancelled_tasks |
| Partial results | findings from the tasks that did succeed, readable for a COMPLETED or CANCELLED investigation | findings API |

COMPLETED therefore describes the execution of the investigation, not the outcome of every task. A COMPLETED investigation with failed_tasks greater than zero is a run that finished with partial results, and that is now written down in docs/engine.md and recorded as decision T. No status value was added, no API contract changed and no migration was needed. Four tests pin the four cases: all successful, some failed, all failed, cancelled with partial results.

## 11. Regression Test Results

Command: `./.venv/bin/python -m pytest -q`. Collected 190, passed 190, failed 0, skipped 0, one warning (a deprecation notice from the FastAPI telemetry module, not from this project), exit code 0. Phase 2.1.1 ended at 178 tests; the remediation adds twelve.

```
........................................................................ [ 37%]
........................................................................ [ 75%]
..............................................                           [100%]
=============================== warnings summary ===============================
.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10
  /downloads/trace-osint/.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10: DeprecationWarning: The opentelemetry._logs module is deprecated since version 1.46.0 and will be removed in a future release. Use opentelemetry.logs instead.
    from opentelemetry._logs import Logger, LoggerProvider, SeverityNumber

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
190 passed, 1 warning in 11.87s
```

The twelve new tests are the eight cancellation scenarios the directive lists (before generation completes, while dispatching with a one-slot queue, while workers execute, immediately after a task is persisted, with a partially filled queue, after some tasks completed, with four consumers, and a repeated cancel) plus the four status cases.

## 12. Performance Results

The workloads stay distinct, as the directive requires, and each is labelled with its mode. No figure here is an estimate.

| Workload | Mode | Size | Result | Evidence |
|---|---|---|---|---|
| A. Planning only | lazy and materialised, isolated | 50,000 tasks | 0.0623 s / 4.422 MiB materialised, 0.0645 s / 0.123 MiB lazy | 04_planning_benchmark.txt |
| B. Materialised versus lazy | one process per mode | 50,000 tasks | digest identical | 04_planning_benchmark.txt |
| C. Batch preparation | one process per case | 5,000 tasks | 0.34 to 3.32 MiB allocation, 82.6 to 88.5 MiB peak RSS | 05_batch_rss.txt |
| D. End-to-end, real persistence | real worker, stubbed transport | 5,000 / 20,000 | 23.7 s / 68.3 s, all rows written | phase211-evidence/03_e2e_stress.json |
| E. Dispatch only, stubbed persistence | real scheduler, stubbed worker | 50,000 | 3.74 s, 50,000 rows prepared, none executed | phase211-evidence/03_e2e_stress.json |
| F. Cancellation stress | real persistence | 5,000 / 20,000 / 50,000 | 0.78 s / 2.23 s / 5.21 s, progress and rows agree | 03_cancellation_stress.json |

Workload E is dispatch only and is not described as end-to-end execution anywhere in this report. Workload D is the full lifecycle with the per-task writes, and it is the one that says what persistence costs.

## 13. Security Regression Results

No security behaviour was touched, and the suite that covers it still passes: DNS pinning and destination validation, the loopback exception being test-only, redirect destination checks (including the metadata-service and rebinding cases), the allowlist, retries with Retry-After, rate limiting, body and timeout limits. Those tests ran as part of the 190 above, not in a separate run: `tests/test_engine_pinning.py`, `test_engine_network.py`, `test_engine_pinning.py`'s rebinding cases, `test_engine_retry_after.py`, `test_engine_requests.py`. The import graph was regenerated and reports no cycle.

## 14. Remaining Limitations

- Peak RSS is a process high-water mark. It includes the interpreter, SQLAlchemy and the SQLite page cache, it can only rise, and it is never used here to claim that something used no memory.
- The end-to-end workload at 50,000 combinations is dispatch only, with the per-task persistence stubbed, because the write path alone costs about four minutes on SQLite in this environment. The persistence path is measured end to end at 5,000 and 20,000.
- The stress and benchmark databases are temporary SQLite files with WAL and synchronous=OFF, so commit latency does not dominate. The engine commits the same transactions either way; the wall-clock numbers are comparable across sizes, not absolute production latencies.
- The transport is stubbed in the lifecycle workloads, so network latency, retries and rate limiting are not part of those durations. They are covered by their own tests and were measured in Phase 2.1.
- Preparation is not atomic across batches: a failure leaves a prefix of the plan as pending rows. Nothing dispatches until preparation finishes and re-preparing inserts only the missing rows.
- The public API caps one investigation at 20 targets; the stress sizes are built through the repository and driven straight into the engine. The cap is unchanged.
- A cancelled run's in-flight task is cancelled rather than drained, so its row may be completed while the run is cancelled. That is the case this remediation made consistent: the counters are read from the rows, so the two views agree.

## 15. Git Commits

```
2ae9a85 Evidence: compare the two cancellation views on one definition
8d2fec6 Phase 2.1.1 remediation: benchmarks, docs, evidence harness
5d102f2 Benchmark: isolated lazy versus materialised planning, one process per mode
2fc0a3d Phase 2.1.1 remediation: cancellation accounting from the persisted rows
1185cd9 Phase 2.1.1 report: Markdown edition built from the same evidence
d4f837f Phase 2.1.1: evidence captures, report and snapshot
6bc2fd9 Docs: lazy planning, batched preparation, decision R, test count
0b84f29 Stress harness: keep the production concurrency so SQLite lock contention does not appear as task failures
2fa0e96 Phase 2.1.1: lazy task plan, batched preparation, counted outcomes
d122620 Phase 2.1: evidence captures, report and snapshot
e2ccc73 Phase 2.1: pinned destinations, Retry-After deferral, bounded dispatch and startup recovery
bb10a03 Phase 2: evidence captures, report and snapshot
e187ec9 Phase 2: asynchronous investigation engine with bounded concurrency, SSRF-safe requests, retries and SSE progress
054cf97 Phase 1.2: repository evidence refreshed at delivery
```

## 16. Delivery Manifest

| Artifact | Where |
|---|---|
| Updated source snapshot | reports/TRACE_OSINT_phase211r_snapshot.zip |
| This report, PDF and Markdown | reports/TRACE_OSINT_Phase2.1.1_Remediation_Report.pdf and .md |
| Evidence bundle | phase211r-evidence/ (15 files) |
| Evidence manifest with hashes | phase211r-evidence/MANIFEST.md |
| Cancellation consistency evidence | phase211r-evidence/03_cancellation_consistency.txt |
| Lazy versus materialised results | phase211r-evidence/04_planning_benchmark.txt |
| Isolated RSS results | phase211r-evidence/05_batch_rss.txt |
| Project tree and tracked files | phase211r-evidence/09_project_tree.txt, 09_tracked_files.txt |
| Limitations | section 14 of this report, and docs/engine.md |

Phase 3 has not been started. This package stops at the Phase 2.1.1 boundary and waits for the independent reviewer.
