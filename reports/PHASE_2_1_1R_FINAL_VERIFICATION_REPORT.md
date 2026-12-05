# TRACE OSINT - Phase 2.1.1R final verification and remediation

Generated 2026-12-05 13:02:05 EET from the working tree of the repository at `/downloads/trace-osint` on branch `main` at HEAD `9352bd7`. Every number in this document was produced by a command run while this pass executed, on this working tree, and captured in the evidence file named beside it. Nothing is copied forward from an earlier report; where a result matches the previous pass it is because the check was run again and produced the same answer.

The verification changes (two production files, the tests, the documentation and the evidence bundle) are uncommitted, because the directive does not authorize a commit. `16_final_diff.txt` reproduces them in full. Python 3.12.16, Linux-7.3.4-x86_64-with-glibc2.35.

**This is an engineering readiness assessment. It is not independent approval, it does not claim Phase 2.1.1R is approved, and Phase 3 was not started.**

## Summary of the final response

1. **What was verified.** Investigations A to F were executed against the working tree: the shutdown lifecycle across twelve questions and thirteen required scenarios, the batch RSS benchmark through its supported interface, the five benchmark categories kept separate, the six terminal task states and their progress counters, findings semantics for failed checks, and every terminal SSE event path.
2. **The shutdown lifecycle issue is confirmed, not disproved.** A run left alive by `shutdown()` could never be cleaned up: `_shutdown_complete` was set unconditionally, so a second `shutdown()` returned immediately and the HTTP transport stayed open for the life of the process. A second defect sat beside it: a run that had already recorded its own ending could be re-persisted as `cancelled`.
3. **What happens to a stuck run after the grace period.** It is cancelled a second time, and if it is still alive it is left registered and untouched: nothing is reconciled while it may still write, its stream is not closed, and no terminal event is published. When it finally ends, its own `_execute` persists the ending, publishes the one `done`, removes itself from the registry and closes the HTTP manager if it is the last one. Its rows stay unfinished if it never ends, and the next startup recovery closes them as `interrupted`.
4. **The batch RSS benchmark was reproduced** with `--all`, one process per batch size, 5,000 task rows in each case, every case exiting 0: 3 batch sizes.
5. **Benchmark results** are in section D, one table per category. Full lifecycle was measured at 5,000, 20,000 and 50,000 combinations in this pass; the 50,000 case needs 173.327 s of run time, so it was started detached from the command that launched it and polled to completion rather than run inside one command window.
6. **Production code was changed**: `app/engine/manager.py` and `app/engine/events.py`, three defects in two files, each pinned by a test that fails against the code at `52f1220`.
7. **Full regression**: 208 passed, 1 warning in 13.98s. Nothing skipped, no test weakened.
8. **Final readiness status: `READY_FOR_INDEPENDENT_REVIEW`** (section G).
9. **Paths**: this report is `reports/PHASE_2_1_1R_FINAL_VERIFICATION_REPORT.md`; the evidence package is `phase211r-resolution-evidence/`, listed with sizes and digests in the appendix and in `MANIFEST.md`.
10. **For human review**: the working tree is uncommitted, the earlier resolution report still contains its failed benchmark invocation, and one benchmark log carries a connection-pool teardown message. All are in section F.

## A. Repository identity

- Repository root: `/downloads/trace-osint`
- Branch: `main`
- HEAD commit: `9352bd70137dbb1ce3b0778c7e0d7b0f8653c990` (`9352bd7`)
- Base review commit: `54eadeb`
- The directive's expected HEAD: `52f1220b8f6c93c318eac73069d31e5b39795bab` (`52f1220`), an ancestor of the current HEAD. The commits between the two are listed below.
- Working-tree state: 26 changed paths and 20 untracked paths, all of them this phase's work (the two production files, the tests, the documentation and the evidence bundle). Nothing was reset, discarded or reverted, and no user change was overwritten. `00_repository_state.txt` is the recorded snapshot.
- Final working-tree state at the moment this report was generated: the same set. The complete diff and the untracked list are in `16_final_diff.txt`.

The commits between the expected HEAD and the actual HEAD:

```text
9352bd7 Phase 2.1.1R: keep the independent review package in the repository
4728d00 Phase 2.1.1R findings resolution: evidence bundle, manifest and report
```

Nothing was rebased, reset or reverted to make the two agree. `52f1220` is the commit the review was raised against; the two commits above it added the findings resolution and the independent review package to the repository.

Recorded repository state, verbatim from `00_repository_state.txt`:

```text
$ git rev-parse --show-toplevel; git rev-parse --abbrev-ref HEAD; git rev-parse HEAD
/downloads/trace-osint
main
9352bd70137dbb1ce3b0778c7e0d7b0f8653c990

$ git log --oneline -5
9352bd7 Phase 2.1.1R: keep the independent review package in the repository
4728d00 Phase 2.1.1R findings resolution: evidence bundle, manifest and report
52f1220 Phase 2.1.1R findings: safe shutdown policy, one terminal event, deterministic race test
54eadeb Phase 2.1.1 remediation report: PDF and Markdown from one source
2ae9a85 Evidence: compare the two cancellation views on one definition

$ git merge-base --is-ancestor 52f1220 HEAD && echo "52f1220 is an ancestor of HEAD"
52f1220 is an ancestor of HEAD

$ git status --porcelain
 M README.md
 M app/engine/events.py
 M app/engine/manager.py
 M docs/decisions.md
 M docs/engine.md
 M phase211r-resolution-evidence/13_batch_rss.txt
 M phase211r-resolution-evidence/build_manifest.py
 M phase211r-resolution-evidence/data/cancellation.json
 M phase211r-resolution-evidence/data/e2e_dispatch_only.json
 M phase211r-resolution-evidence/data/e2e_full_lifecycle.json
R  phase211r-resolution-evidence/01_pytest_full.txt -> phase211r-resolution-evidence/prior_bundle/01_pytest_full.txt
R  phase211r-resolution-evidence/02_lifecycle_and_shutdown_tests.txt -> phase211r-resolution-evidence/prior_bundle/02_lifecycle_and_shutdown_tests.txt
R  phase211r-resolution-evidence/03_security_subset.txt -> phase211r-resolution-evidence/prior_bundle/03_security_subset.txt
R  phase211r-resolution-evidence/04_import_graph.txt -> phase211r-resolution-evidence/prior_bundle/04_import_graph.txt
R  phase211r-resolution-evidence/05_migrations.txt -> phase211r-resolution-evidence/prior_bundle/05_migrations.txt
R  phase211r-resolution-evidence/06_e2e_full_lifecycle_5k.txt -> phase211r-resolution-evidence/prior_bundle/06_e2e_full_lifecycle_5k.txt
R  phase211r-resolution-evidence/07_e2e_full_lifecycle_20k.txt -> phase211r-resolution-evidence/prior_bundle/07_e2e_full_lifecycle_20k.txt
R  phase211r-resolution-evidence/08_e2e_full_lifecycle_50k.txt -> phase211r-resolution-evidence/prior_bundle/08_e2e_full_lifecycle_50k.txt
R  phase211r-resolution-evidence/09_e2e_dispatch_only_50k.txt -> phase211r-resolution-evidence/prior_bundle/09_e2e_dispatch_only_50k.txt
R  phase211r-resolution-evidence/10_e2e_batch_sweep.txt -> phase211r-resolution-evidence/prior_bundle/10_e2e_batch_sweep.txt
R  phase211r-resolution-evidence/11_cancellation_stress.txt -> phase211r-resolution-evidence/prior_bundle/11_cancellation_stress.txt
R  phase211r-resolution-evidence/12_planning_benchmark.txt -> phase211r-resolution-evidence/prior_bundle/12_planning_benchmark.txt
R  phase211r-resolution-evidence/14_git_status.txt -> phase211r-resolution-evidence/prior_bundle/14_git_status.txt
R  phase211r-resolution-evidence/16_secrets_scan.txt -> phase211r-resolution-evidence/prior_bundle/16_secrets_scan.txt
R  phase211r-resolution-evidence/MANIFEST.md -> phase211r-resolution-evidence/prior_bundle/MANIFEST.md
 M tests/test_engine_shutdown.py
?? phase211r-resolution-evidence/00_repository_state.txt
?? phase211r-resolution-evidence/01_shutdown_source_review.txt
?? phase211r-resolution-evidence/02_shutdown_lifecycle_test.txt
?? phase211r-resolution-evidence/03_shutdown_regression_tests.txt
?? phase211r-resolution-evidence/04_full_lifecycle_benchmarks.txt
?? phase211r-resolution-evidence/05_dispatch_only_benchmark.txt
?? phase211r-resolution-evidence/06_preparation_benchmark.txt
?? phase211r-resolution-evidence/07_cancellation_benchmark.txt
?? phase211r-resolution-evidence/08_planning_memory_benchmark.txt
?? phase211r-resolution-evidence/10_progress_accounting_tests.txt
?? phase211r-resolution-evidence/11_findings_semantics_tests.txt
?? phase211r-resolution-evidence/12_sse_terminal_event_tests.txt
?? phase211r-resolution-evidence/14_full_regression_suite.txt
?? phase211r-resolution-evidence/15_security_and_migrations.txt
?? phase211r-resolution-evidence/16_final_diff.txt
?? phase211r-resolution-evidence/MANIFEST.md
?? phase211r-resolution-evidence/build_final_verification_report.py
?? reports/PHASE_2_1_1R_FINAL_VERIFICATION_REPORT.md
?? reports/PHASE_2_1_1R_FINAL_VERIFICATION_REPORT.pdf

$ git status --porcelain --untracked-files=all
 M README.md
 M app/engine/events.py
 M app/engine/manager.py
 M docs/decisions.md
 M docs/engine.md
 M phase211r-resolution-evidence/13_batch_rss.txt
 M phase211r-resolution-evidence/build_manifest.py
 M phase211r-resolution-evidence/data/cancellation.json
 M phase211r-resolution-evidence/data/e2e_dispatch_only.json
 M phase211r-resolution-evidence/data/e2e_full_lifecycle.json
R  phase211r-resolution-evidence/01_pytest_full.txt -> phase211r-resolution-evidence/prior_bundle/01_pytest_full.txt
R  phase211r-resolution-evidence/02_lifecycle_and_shutdown_tests.txt -> phase211r-resolution-evidence/prior_bundle/02_lifecycle_and_shutdown_tests.txt
R  phase211r-resolution-evidence/03_security_subset.txt -> phase211r-resolution-evidence/prior_bundle/03_security_subset.txt
R  phase211r-resolution-evidence/04_import_graph.txt -> phase211r-resolution-evidence/prior_bundle/04_import_graph.txt
R  phase211r-resolution-evidence/05_migrations.txt -> phase211r-resolution-evidence/prior_bundle/05_migrations.txt
R  phase211r-resolution-evidence/06_e2e_full_lifecycle_5k.txt -> phase211r-resolution-evidence/prior_bundle/06_e2e_full_lifecycle_5k.txt
R  phase211r-resolution-evidence/07_e2e_full_lifecycle_20k.txt -> phase211r-resolution-evidence/prior_bundle/07_e2e_full_lifecycle_20k.txt
R  phase211r-resolution-evidence/08_e2e_full_lifecycle_50k.txt -> phase211r-resolution-evidence/prior_bundle/08_e2e_full_lifecycle_50k.txt
R  phase211r-resolution-evidence/09_e2e_dispatch_only_50k.txt -> phase211r-resolution-evidence/prior_bundle/09_e2e_dispatch_only_50k.txt
R  phase211r-resolution-evidence/10_e2e_batch_sweep.txt -> phase211r-resolution-evidence/prior_bundle/10_e2e_batch_sweep.txt
R  phase211r-resolution-evidence/11_cancellation_stress.txt -> phase211r-resolution-evidence/prior_bundle/11_cancellation_stress.txt
R  phase211r-resolution-evidence/12_planning_benchmark.txt -> phase211r-resolution-evidence/prior_bundle/12_planning_benchmark.txt
R  phase211r-resolution-evidence/14_git_status.txt -> phase211r-resolution-evidence/prior_bundle/14_git_status.txt
R  phase211r-resolution-evidence/16_secrets_scan.txt -> phase211r-resolution-evidence/prior_bundle/16_secrets_scan.txt
R  phase211r-resolution-evidence/MANIFEST.md -> phase211r-resolution-evidence/prior_bundle/MANIFEST.md
 M tests/test_engine_shutdown.py
?? phase211r-resolution-evidence/00_repository_state.txt
?? phase211r-resolution-evidence/01_shutdown_source_review.txt
?? phase211r-resolution-evidence/02_shutdown_lifecycle_test.txt
?? phase211r-resolution-evidence/03_shutdown_regression_tests.txt
?? phase211r-resolution-evidence/04_full_lifecycle_benchmarks.txt
?? phase211r-resolution-evidence/05_dispatch_only_benchmark.txt
?? phase211r-resolution-evidence/06_preparation_benchmark.txt
?? phase211r-resolution-evidence/07_cancellation_benchmark.txt
?? phase211r-resolution-evidence/08_planning_memory_benchmark.txt
?? phase211r-resolution-evidence/10_progress_accounting_tests.txt
?? phase211r-resolution-evidence/11_findings_semantics_tests.txt
?? phase211r-resolution-evidence/12_sse_terminal_event_tests.txt
?? phase211r-resolution-evidence/14_full_regression_suite.txt
?? phase211r-resolution-evidence/15_security_and_migrations.txt
?? phase211r-resolution-evidence/16_final_diff.txt
?? phase211r-resolution-evidence/MANIFEST.md
?? phase211r-resolution-evidence/build_final_verification_report.py
?? reports/PHASE_2_1_1R_FINAL_VERIFICATION_REPORT.md
?? reports/PHASE_2_1_1R_FINAL_VERIFICATION_REPORT.pdf

$ git diff --stat
 README.md                                          |   4 +-
 app/engine/events.py                               |  22 ++-
 app/engine/manager.py                              |  43 ++++-
 docs/decisions.md                                  |  13 ++
 docs/engine.md                                     |  14 ++
 phase211r-resolution-evidence/13_batch_rss.txt     |  81 +++++++++-
 phase211r-resolution-evidence/build_manifest.py    |  86 ++++++----
 .../data/cancellation.json                         |  62 +++----
 .../data/e2e_dispatch_only.json                    |   8 +-
 .../data/e2e_full_lifecycle.json                   | 100 +++---------
 tests/test_engine_shutdown.py                      | 178 ++++++++++++++++++++-
 11 files changed, 448 insertions(+), 163 deletions(-)

$ git ls-files | wc -l
303

$ ls -1 app app/engine app/api app/core app/db scripts tests docs
app:
__init__.py
__pycache__
api
core
db
engine
main.py

app/api:
__init__.py
__pycache__
deps.py
middleware.py
routers
schemas.py
validation.py

app/core:
__init__.py
__pycache__
config.py
errors.py
identifiers.py
logging.py
states.py

app/db:
__init__.py
__pycache__
base.py
migrations.py
models.py
repositories
schema_guard.py
schema_head.py
session.py

app/engine:
__init__.py
__pycache__
concurrency.py
events.py
exceptions.py
init.py
manager.py
models.py
network.py
plan.py
progress.py
rate_limiter.py
request_manager.py
resolver.py
retry.py
scheduler.py
timeout.py
worker.py

docs:
api.md
architecture.md
decisions.md
engine.md

scripts:
__pycache__
benchmark_batch_rss.py
benchmark_planning.py
cancellation_consistency_table.py
capture_evidence.sh
capture_evidence_11.sh
capture_evidence_12.sh
capture_evidence_13.sh
capture_evidence_21.sh
capture_evidence_221.sh
capture_evidence_221r.sh
check_foreign_keys.py
demo_settings_isolation.py
dev.sh
dev_create_schema.py
dns_pinning_demo.py
dump_schema.py
engine_benchmark.py
engine_e2e_stress.py
engine_stress.py
import_graph.py
write_evidence_manifest.py
write_schema_head.py

tests:
__init__.py
__pycache__
conftest.py
engine_support.py
test_engine_concurrency.py
test_engine_lifecycle.py
test_engine_network.py
test_engine_pinning.py
test_engine_plan.py
test_engine_queue.py
test_engine_recovery.py
test_engine_requests.py
test_engine_retry_after.py
test_engine_shutdown.py
test_errors.py
test_health.py
test_investigations.py
test_migrations.py
test_repositories.py
test_schema_lifecycle.py
test_settings_isolation.py
test_states.py
test_target_validation.py
test_transactions.py

$ ls -1 phase211r-resolution-evidence
00_repository_state.txt
01_shutdown_source_review.txt
02_shutdown_lifecycle_test.txt
03_shutdown_regression_tests.txt
04_full_lifecycle_benchmarks.txt
05_dispatch_only_benchmark.txt
06_preparation_benchmark.txt
07_cancellation_benchmark.txt
08_planning_memory_benchmark.txt
10_progress_accounting_tests.txt
11_findings_semantics_tests.txt
12_sse_terminal_event_tests.txt
13_batch_rss.txt
14_full_regression_suite.txt
15_security_and_migrations.txt
16_final_diff.txt
MANIFEST.md
build_final_verification_report.py
build_manifest.py
build_resolution_report.py
data
prior_bundle

$ cat pyproject.toml
[project]
name = "trace-osint"
version = "0.1.0"
description = "TRACE OSINT - Digital Footprint Intelligence Platform (academic project)"
requires-python = ">=3.11"
license = { text = "Academic project" }

[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
testpaths = ["tests"]
addopts = "-ra --strict-markers"
markers = ["integration: exercises the HTTP layer end to end"]

[tool.setuptools.packages.find]
include = ["app*"]
```

## B. Investigation results

### B.1 Investigation A - shutdown lifecycle after a stuck run

**Question.** What actually happens when `shutdown()` reaches its grace timeout with a run still alive: who finishes that run, who reconciles it, who publishes its terminal event, who closes the transport, and can the engine stay half shut down for ever?

**Actual implementation behavior.** `shutdown()` cancels every run once, waits for them against one shared deadline, cancels the survivors a second time, and then leaves any run that is still alive registered and unreconciled. The wait is `asyncio.shield`ed, so a timeout stops the waiting, not the run. Everything that has to happen afterwards happens inside that run's own `_execute` coroutine when it ends.

The twelve questions, traced through the implementation:

| # | Question | Answer |
|---|---|---|
| 1 | What happens when `shutdown()` reaches its grace timeout? | Each cancelled run is awaited against one shared deadline. A run that has not stopped is cancelled a second time and given a second window. A run still alive after that is logged, left registered and left alone. |
| 2 | Can the original run task continue after `shutdown()` returns? | Yes. `_wait_for_run` waits on `asyncio.shield(task)`, so the timeout only stops the waiting. The task keeps running until it ends on its own. |
| 3 | Can a worker still write to the database after shutdown returns? | Yes, and that is why nothing reconciles it: the run may still be persisting. The engine deliberately publishes no counters for it. |
| 4 | Who observes eventual completion of a stuck run? | The run's own `_execute` coroutine. Its `finally` block is the single place the lifecycle closes. |
| 5 | Who performs final database reconciliation? | The run itself: `_stop_persisted` on cancellation, `_set_status` on normal completion, then `ProgressTracker.reconcile` copies the counters back from the persisted rows. |
| 6 | Who publishes the terminal SSE `done`? | `_execute`'s `finally` calls `_publish_done`, guarded by `run.done_published`, so exactly one `done` goes out however many paths reach it. |
| 7 | Who removes the run from `_runs`? | `_execute`'s `finally` calls `_forget`, which only evicts that exact `_Run` object, never a newer one registered for the same id. |
| 8 | Who closes the HTTP manager? | `_release_transport_if_idle()`, called by `shutdown()` after its wait and by the last run to end. It closes only when shutdown has run, no run is registered, the transport is still open and a manager exists. |
| 9 | Can the engine remain permanently partially shut down? | Before the fix, yes: `_shutdown_complete` was set even with runs left, so no later call retried and the transport was never closed. After the fix, only while a run is genuinely alive; the last run to end closes the lifecycle, and a second `shutdown()` closes it too. |
| 10 | Does a second `shutdown()` retry cleanup? | Now yes: `_shutdown_complete = not self._runs`. Before the fix, no: the flag short-circuited every retry. |
| 11 | Can a new investigation start during or after shutdown? | No. `_shutting_down` is set at the top of `shutdown()`, never cleared, and `start()` refuses work while it is set. |
| 12 | Can active workers lose shared resources prematurely? | No. The transport closes only when no run is registered, so a live worker always keeps its HTTP manager. `test_the_transport_is_closed_only_after_every_run_has_stopped` pins that ordering. |

The lifecycle as it now stands, from `app/engine/manager.py`:

```text
# app/engine/manager.py, lines 217-302
 217 |     async def shutdown(self) -> None:
 218 |         """Stop every active run, then close the transport.
 219 | 
 220 |         The policy is explicit, because a stop and a worker's write can otherwise
 221 |         overlap (docs/engine.md, decision U):
 222 | 
 223 |         1. the engine refuses new work from this point on;
 224 |         2. every run task is cancelled once;
 225 |         3. each run gets ``engine_shutdown_grace_seconds`` to stop, measured from
 226 |            one shared deadline so shutdown stays bounded;
 227 |         4. a run that stopped is persisted as cancelled, its counters are read
 228 |            back from the rows, it gets its one terminal event, and it leaves the
 229 |            registry;
 230 |         5. a run that did not stop is cancelled once more and given a second
 231 |            window. If it is still alive after that it is left running and
 232 |            registered: nothing is reconciled, its stream is not closed and no
 233 |            counters are published, because a worker may still be writing. Its
 234 |            rows stay unfinished, so the next startup recovery closes them as
 235 |            ``interrupted``;
 236 |         6. the HTTP manager is closed only when no run is left alive.
 237 |         """
 238 |         if self._shutdown_complete:
 239 |             return
 240 |         self._shutting_down = True
 241 |         runs = list(self._runs.values())
 242 |         for run in runs:
 243 |             if run.task is not None and not run.task.done():
 244 |                 run.task.cancel()
 245 |         grace = float(getattr(self._settings, "engine_shutdown_grace_seconds", 5.0))
 246 |         loop = asyncio.get_running_loop()
 247 |         stopped: list[_Run] = []
 248 |         deadline = loop.time() + grace
 249 |         for run in runs:
 250 |             if await self._wait_for_run(run, deadline=deadline):
 251 |                 stopped.append(run)
 252 |         stuck = [run for run in runs if all(run is not done for done in stopped)]
 253 |         if stuck:
 254 |             logger.error(
 255 |                 "runs were still active after the shutdown grace window; cancelling again",
 256 |                 extra={
 257 |                     "investigation_ids": [run.investigation_id for run in stuck],
 258 |                     "grace_seconds": grace,
 259 |                 },
 260 |             )
 261 |             for run in stuck:
 262 |                 if run.task is not None and not run.task.done():
 263 |                     run.task.cancel()
 264 |             deadline = loop.time() + grace
 265 |             remaining: list[_Run] = []
 266 |             for run in stuck:
 267 |                 if await self._wait_for_run(run, deadline=deadline):
 268 |                     stopped.append(run)
 269 |                 else:
 270 |                     remaining.append(run)
 271 |             stuck = remaining
 272 |         for run in stopped:
 273 |             if not run.settled:
 274 |                 # The run never recorded its own ending (it was cancelled before
 275 |                 # it started), so shutdown records it.
 276 |                 await self._stop_persisted(run.investigation_id, run.tracker)
 277 |                 self._publish_done(run, run.tracker.finish("cancelled"))
 278 |             self._forget(run.investigation_id, run)
 279 |         for run in stuck:
 280 |             logger.error(
 281 |                 "a run did not stop inside the shutdown window and was left active",
 282 |                 extra={"investigation_id": run.investigation_id, "grace_seconds": grace},
 283 |             )
 284 |         if self._runs:
 285 |             logger.error(
 286 |                 "the HTTP manager was left open because runs are still active",
 287 |                 extra={"active_runs": len(self._runs)},
 288 |             )
 289 |         else:
 290 |             await self._release_transport_if_idle()
 291 |         self._started = False
 292 |         # A shutdown that left a run alive is not final: another call retries the
 293 |         # cleanup, and the run itself closes the lifecycle if it finishes first.
 294 |         self._shutdown_complete = not self._runs
 295 |         logger.info(
 296 |             "engine stopped",
 297 |             extra={
 298 |                 "runs_cancelled": len(stopped),
 299 |                 "runs_left_active": len(stuck),
 300 |                 "completed_runs": self._completed_runs,
 301 |             },
 302 |         )
```

```text
# app/engine/manager.py, lines 327-351
 327 |     async def _release_transport_if_idle(self) -> None:
 328 |         """Close the HTTP manager once shutdown has run and nothing uses it.
 329 | 
 330 |         Two callers reach this: ``shutdown()`` after its wait, and the run that
 331 |         was left alive and finishes later. The second one is why a partially shut
 332 |         down engine is not a permanent leak: the last run to end closes the
 333 |         transport, and a second ``shutdown()`` would do the same if nobody else
 334 |         did.
 335 |         """
 336 |         if (
 337 |             not self._shutting_down
 338 |             or self._runs
 339 |             or self._transport_closed
 340 |             or self._requests is None
 341 |         ):
 342 |             return
 343 |         await self._requests.aclose()
 344 |         self._transport_closed = True
 345 |         self._shutdown_complete = True
 346 |         logger.info(
 347 |             "engine transport closed",
 348 |             extra={"reason": "no run is left alive after shutdown"},
 349 |         )
 350 | 
 351 |     # ------------------------------------------------------------------ queries
```

The run's own ending, which is what makes the partial case converge:

```text
# app/engine/manager.py, lines 489-539
 489 |     async def _execute(self, run: _Run, plan: TaskPlan) -> None:
 490 |         """Run every task of one investigation and persist the final status."""
 491 |         investigation_id = run.investigation_id
 492 |         tracker = run.tracker
 493 |         final = "failed"
 494 |         try:
 495 |             await self._set_status(investigation_id, InvestigationStatus.RUNNING)
 496 |             self._publish(investigation_id, tracker.started(plan.first_source or "engine"))
 497 |             worker = self._worker()
 498 |             scheduler = TaskScheduler(
 499 |                 worker=worker,
 500 |                 concurrency=int(getattr(self._settings, "max_concurrent_requests", 1)),
 501 |                 queue_size=int(getattr(self._settings, "task_queue_size", 64)),
 502 |                 on_progress=lambda snapshot: self._publish(investigation_id, snapshot),
 503 |             )
 504 |             await scheduler.run(investigation_id=investigation_id, tasks=plan, tracker=tracker)
 505 |             stats = scheduler.stats
 506 |             if stats is not None:
 507 |                 self._last_scheduler_stats = stats.to_dict()
 508 |             if stats is None or stats.tasks_total == 0 or stats.successful > 0:
 509 |                 final = "completed"
 510 |             await self._set_status(investigation_id, InvestigationStatus(final))
 511 |         except asyncio.CancelledError:
 512 |             final = "cancelled"
 513 |             # Persist the stop, then take the counters from the rows rather than
 514 |             # from memory: a task can be persisted just before the coroutine is
 515 |             # cancelled, and it must not then be counted as cancelled as well.
 516 |             await self._stop_persisted(investigation_id, tracker)
 517 |             raise
 518 |         except Exception:
 519 |             final = "failed"
 520 |             logger.exception("investigation run failed", extra={"investigation_id": investigation_id})
 521 |             with suppress(Exception):
 522 |                 await self._set_status(investigation_id, InvestigationStatus.FAILED)
 523 |         finally:
 524 |             snapshot = tracker.finish(final)
 525 |             self._publish_done(run, snapshot)
 526 |             run.settled = True
 527 |             self._completed_runs += 1
 528 |             self._forget(investigation_id, run)
 529 |             await self._release_transport_if_idle()
 530 |             logger.info(
 531 |                 "investigation run finished",
 532 |                 extra={
 533 |                     "investigation_id": investigation_id,
 534 |                     "status": final,
 535 |                     "tasks": tracker.snapshot().total_tasks,
 536 |                     "successful": tracker.snapshot().successful_tasks,
 537 |                     "failed": tracker.snapshot().failed_tasks,
 538 |                 },
 539 |             )
```

**Evidence.** `01_shutdown_source_review.txt` (anchored source dumps of `manager.py`, `events.py`, `worker.py`, `progress.py`, `scheduler.py` and the lifecycle tests, before and after the fix), `02_shutdown_lifecycle_test.txt` (the lifecycle tests passing now and failing against the pre-fix code), `03_shutdown_regression_tests.txt` (the whole shutdown file), `16_final_diff.txt`.

**Test coverage.** Each scenario the directive requires, and the test that pins it:

| Required scenario | Test |
|---|---|
| Shutdown completing within the grace window | `test_shutdown_stops_a_run_inside_the_grace_window` |
| Shutdown exceeding the grace window | `test_shutdown_reports_a_run_that_ignores_the_grace_window` |
| A worker finishing while shutdown is in progress | `test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle` |
| A worker finishing after shutdown returns | `test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle` |
| Cancellation during database persistence | `test_cancellation_inside_a_transaction_rolls_back`, `test_a_worker_cancelled_before_its_write_leaves_no_partial_state` |
| Multiple active investigations | `test_shutdown_stops_every_active_investigation` |
| Repeated shutdown calls | `test_shutdown_reports_a_run_that_ignores_the_grace_window` (a second call retries and closes the transport once) |
| No database writes after final reconciliation | `test_no_task_row_changes_after_shutdown_returns` |
| No surviving `trace-*` tasks | `test_the_transport_is_closed_only_after_every_run_has_stopped` |
| No premature resource closure | `test_the_transport_is_closed_only_after_every_run_has_stopped` |
| No premature terminal events | `test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle`, `test_one_cancellation_publishes_one_terminal_event` |
| No new runs accepted after shutdown begins | `test_no_new_run_is_accepted_after_shutdown` |
| The most important scenario: block a worker, let the grace period expire, release it, verify the final state | `test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle` |

The decisive test, verbatim:

```text
# tests/test_engine_shutdown.py, lines 580-640
 580 | async def test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle(
 581 |     env: SimpleNamespace,
 582 | ) -> None:
 583 |     """A run left alive by shutdown finishes later and closes everything it owns."""
 584 |     env.settings = env.settings.model_copy(update={"engine_shutdown_grace_seconds": 0.05})
 585 |     engine = await make_engine(env, [source(env, "/ok")], concurrency=1)
 586 |     worker = StubbornWorker(request_manager=engine._requests, database=env.database)  # type: ignore[arg-type]
 587 |     use_worker(engine, worker)
 588 |     closed: list[list[str]] = []
 589 |     original = engine._requests.aclose  # type: ignore[union-attr]
 590 | 
 591 |     async def record_close() -> None:
 592 |         closed.append([task.get_name() for task in trace_tasks()])
 593 |         await original()
 594 | 
 595 |     engine._requests.aclose = record_close  # type: ignore[union-attr,method-assign]
 596 |     investigation_id = await make_investigation(env, ("alice",))
 597 |     await engine.submit(investigation_id)
 598 |     await wait_for(worker.entered)
 599 |     await wait_until_running(engine, investigation_id)
 600 |     subscription = await engine.subscribe(investigation_id)
 601 | 
 602 |     await engine.shutdown()
 603 | 
 604 |     # 3-4: shutdown returned, the run is still registered, nothing was reconciled
 605 |     # for it and the transport is still open.
 606 |     assert engine.active_runs == 1
 607 |     assert closed == []
 608 |     assert await read_status(env, investigation_id) == InvestigationStatus.RUNNING.value
 609 |     assert worker.cancellations >= 2
 610 | 
 611 |     # 5: the run is allowed to finish.
 612 |     worker.release.set()
 613 |     for _ in range(500):
 614 |         if engine.active_runs == 0:
 615 |             break
 616 |         await asyncio.sleep(0.01)
 617 | 
 618 |     # 6-10: a well-defined final state, with exactly one terminal event, the
 619 |     # counters equal to the rows, the registry empty and the transport closed by
 620 |     # the run that was its last user.
 621 |     assert engine.active_runs == 0
 622 |     # The task finished and persisted itself after shutdown returned; the run that
 623 |     # carried it was still stopped, so the investigation is cancelled and the one
 624 |     # row is completed. Both views agree, and neither is invented.
 625 |     assert await counts_by_status(env, investigation_id) == {"completed": 1}
 626 |     snapshot = await engine.progress(investigation_id)
 627 |     assert snapshot.status == InvestigationStatus.CANCELLED.value
 628 |     assert (snapshot.successful_tasks, snapshot.cancelled_tasks) == (1, 0)
 629 |     assert snapshot.completed_tasks == snapshot.total_tasks == 1
 630 |     events = await drain(subscription)
 631 |     terminal = [event for event in events if event["event"] == "done"]
 632 |     assert len(terminal) == 1
 633 |     assert events[-1]["data"]["status"] == "cancelled"
 634 |     assert len(closed) == 1
 635 |     assert all(name.startswith("trace-run-") for name in closed[0])
 636 | 
 637 |     # A second shutdown finds nothing to do and does not close the transport again.
 638 |     await engine.shutdown()
 639 |     assert len(closed) == 1
 640 |     assert trace_tasks() == []
```

**Identified defects.** Two, both in `app/engine/manager.py`.

**Implemented fix.** See section C, fix 1.

**Remaining risk.** A run that never ends keeps the transport open by design; its rows stay unfinished until the next startup recovery closes them as `interrupted`.

**Verdict: RESOLVED.**

### B.2 Investigation B - batch RSS benchmark

**Question.** Can the batch RSS benchmark be run through its supported interface, and do the measurements exist rather than an argument-parser error?

**Actual implementation behavior.** `scripts/benchmark_batch_rss.py` takes `--batch-size {100,500,2000}` or `--all`; a bare invocation exits 2 with `error: pass --all or --batch-size`, which is exactly what the earlier resolution report recorded in its section 8.6. The benchmark re-runs itself once per batch size as a separate process, which is what keeps `ru_maxrss` high-water values from leaking between cases.

**Evidence.** `13_batch_rss.txt`, the verbatim run of this pass, exit 0:

```text
$ ./.venv/bin/python scripts/benchmark_batch_rss.py --all
 batch  batches    rows  prepare s   alloc peak   rss peak
----------------------------------------------------------
   100       50    5000     0.4929    0.342 MiB  82.54 MiB
   500       10    5000      0.358    0.961 MiB  83.47 MiB
  2000        3    5000     0.3456    3.323 MiB  88.56 MiB

each row is a separate process; peak RSS is that process's high-water mark,
reported as an absolute value, never as a claim that a small delta means no memory use.

[
  {
    "batch_size": 100,
    "targets": 500,
    "sources": 10,
    "planned_tasks": 5000,
    "batches": 50,
    "rows_inserted": 5000,
    "preparation_seconds": 0.4929,
    "allocation_peak_bytes": 359105,
    "allocation_peak_mib": 0.342,
    "rss_baseline_mib": 78.13,
    "rss_peak_mib": 82.54,
    "rows_by_status": {
      "pending": 5000
    },
    "database": "temporary SQLite file, WAL, synchronous=OFF",
    "workload": "preparation only; nothing dispatched",
    "process_isolation": "one process per case (this process ran one case)",
    "python": "3.12.16",
    "platform": "Linux 7.3.4 (x86_64)",
    "command": "/downloads/trace-osint/.venv/bin/python /downloads/trace-osint/scripts/benchmark_batch_rss.py --batch-size 100"
  },
  {
    "batch_size": 500,
    "targets": 500,
    "sources": 10,
    "planned_tasks": 5000,
    "batches": 10,
    "rows_inserted": 5000,
    "preparation_seconds": 0.358,
    "allocation_peak_bytes": 1007290,
    "allocation_peak_mib": 0.961,
    "rss_baseline_mib": 78.19,
    "rss_peak_mib": 83.47,
    "rows_by_status": {
      "pending": 5000
    },
    "database": "temporary SQLite file, WAL, synchronous=OFF",
    "workload": "preparation only; nothing dispatched",
    "process_isolation": "one process per case (this process ran one case)",
    "python": "3.12.16",
    "platform": "Linux 7.3.4 (x86_64)",
    "command": "/downloads/trace-osint/.venv/bin/python /downloads/trace-osint/scripts/benchmark_batch_rss.py --batch-size 500"
  },
  {
    "batch_size": 2000,
    "targets": 500,
    "sources": 10,
    "planned_tasks": 5000,
    "batches": 3,
    "rows_inserted": 5000,
    "preparation_seconds": 0.3456,
    "allocation_peak_bytes": 3483993,
    "allocation_peak_mib": 3.323,
    "rss_baseline_mib": 78.17,
    "rss_peak_mib": 88.56,
    "rows_by_status": {
      "pending": 5000
    },
    "database": "temporary SQLite file, WAL, synchronous=OFF",
    "workload": "preparation only; nothing dispatched",
    "process_isolation": "one process per case (this process ran one case)",
    "python": "3.12.16",
    "platform": "Linux 7.3.4 (x86_64)",
    "command": "/downloads/trace-osint/.venv/bin/python /downloads/trace-osint/scripts/benchmark_batch_rss.py --batch-size 2000"
  }
]
exit=0
```

**Test coverage.** Not a test target: a measurement, evidenced by the run, its command, its environment and its exit status.

**Identified defect.** None in the code; the earlier report's section 8.6 carried a failed invocation instead of a measurement.

**Implemented fix.** None required. The measurement was re-run and captured.

**Remaining risk.** One machine, SQLite, preparation only: the numbers establish reproducibility and relative cost, not production throughput.

**Verdict: RESOLVED.**

### B.3 Investigation C - benchmark category consistency

**Question.** Are the five benchmark categories kept apart, or mixed into one performance claim?

**Actual behavior.** The earlier resolution report separates planning memory from batch preparation in section 8.6, but it carries no category-labelled table for full lifecycle, dispatch only or cancellation, and its batch RSS block is the failed invocation. Read strictly, that report does not satisfy this requirement. This report does: section D has one table per category, each stating what is real and what is stubbed.

**Evidence.** Section D of this report against section 8.6 of `reports/PHASE_2_1_1R_REVIEW_FINDINGS_RESOLUTION.md`; the raw results are in `data/e2e_full_lifecycle.json`, `data/e2e_dispatch_only.json`, `data/cancellation.json`, `08_planning_memory_benchmark.txt` and `13_batch_rss.txt`.

**Test coverage.** Not applicable: a documentation property, verified by reading both documents and by re-running each category.

**Identified defect.** In the earlier report only, and it is a reporting defect, not a code defect.

**Implemented fix.** None to the delivered document; the gap is closed here.

**Remaining risk.** The earlier report remains in circulation with that section as it was delivered.

**Verdict: PARTIALLY RESOLVED.**

### B.4 Investigation D - terminal states and progress accounting

**Question.** Do the six task states map one-to-one onto progress counters, with `terminal_total = successful + failed + cancelled + interrupted`, no double counting, and no unverified live counters after a failed reconciliation?

**Actual implementation behavior.** `ProgressTracker.reconcile` is the single place the mapping exists: it reads the persisted row counts, sets each counter from them, and sets `completed_tasks` to their sum. `pending` and `running` rows appear in no terminal counter. A failed reconciliation marks the snapshot and the API serves the persisted rows instead of the live counters.

```text
# app/engine/progress.py, lines 71-94
  71 |     def reconcile(self, counts: Mapping[str, int]) -> ProgressSnapshot:
  72 |         """Set every counter from the persisted task rows.
  73 | 
  74 |         A run that is stopped can be interrupted between persisting a task row
  75 |         and recording its outcome here, so at that moment the in-memory counters
  76 |         are not authoritative. The persisted rows are: this copies them in, so
  77 |         each task contributes to exactly one terminal state and the progress
  78 |         numbers equal the database. ``completed_tasks`` stays the terminal total
  79 |         (successful + failed + cancelled + interrupted), which is not the same
  80 |         thing as the database's ``completed`` status.
  81 |         """
  82 |         successful = int(counts.get("completed", 0))
  83 |         failed = int(counts.get("failed", 0))
  84 |         cancelled = int(counts.get("cancelled", 0))
  85 |         interrupted = int(counts.get("interrupted", 0))
  86 |         self._snapshot.successful_tasks = successful
  87 |         self._snapshot.failed_tasks = failed
  88 |         self._snapshot.cancelled_tasks = cancelled
  89 |         self._snapshot.interrupted_tasks = interrupted
  90 |         self._snapshot.completed_tasks = successful + failed + cancelled + interrupted
  91 |         self._snapshot.last_update = utcnow()
  92 |         self._reconciled = True
  93 |         self._unreconciled_reason = None
  94 |         return self.snapshot()
```

**Evidence.** `10_progress_accounting_tests.txt` (`17 passed, 1 warning in 1.91s`), plus the cancellation benchmark, where rows and counters agree in all three cases (section D, category D).

**Test coverage.**

| Invariant | Test |
|---|---|
| Pending is not terminal | `test_every_task_state_has_its_own_counter` |
| Running is not terminal | `test_every_task_state_has_its_own_counter` |
| Completed maps to successful | `test_a_run_completes_and_persists_progress_and_findings` |
| Failed maps to failed | `test_all_tasks_failed_leaves_error_findings_and_no_successful_result` |
| Cancelled maps to cancelled | `test_status_is_cancelled_and_partial_results_stay_readable` |
| Interrupted maps to interrupted | `test_startup_recovery_marks_unfinished_rows_interrupted` |
| No terminal task counted twice | `test_a_task_persisted_before_the_shutdown_cancellation_is_counted_once` |
| Reconciliation cannot race active persistence | `test_the_race_window_is_reached_and_the_counters_follow_the_rows` |
| Totals match the persisted rows | `test_every_task_state_has_its_own_counter` |
| A failed reconciliation is not served as live counters | `test_a_failed_reconciliation_is_marked_and_the_api_serves_the_rows` |

**Identified defect.** None this pass.

**Implemented fix.** None required.

**Remaining risk.** The invariant holds for every path the tests reach; a future state added to the enum without a counter would break it silently, which is why the mapping lives in one function.

**Verdict: RESOLVED.**

### B.5 Investigation E - findings semantics

**Question.** Is a failed source check ever represented as a negative result about the target?

**Actual implementation behavior.** `app/core/states.py` defines `ERROR` and `RATE_LIMITED` as descriptions of the check, not of the target, and a helper answers whether a state means the source could not be checked. `app/engine/worker.py` assigns `RATE_LIMITED` for a rate-limit outcome and `ERROR` for any other failed request; neither is treated as evidence that the identifier does not exist. A negative finding is only produced from a check that completed and answered.

```text
# app/core/states.py, lines 20-27
  20 | class FindingState(str, Enum):
  21 |     """Outcome of checking one target against one source."""
  22 | 
  23 |     FOUND = "FOUND"
  24 |     NOT_FOUND = "NOT_FOUND"
  25 |     UNKNOWN = "UNKNOWN"
  26 |     RATE_LIMITED = "RATE_LIMITED"
  27 |     ERROR = "ERROR"
```

**Evidence.** `11_findings_semantics_tests.txt` (`3 passed, 1 warning in 0.45s`), and the worker classification in `01_shutdown_source_review.txt`.

**Test coverage.** `test_all_tasks_failed_leaves_error_findings_and_no_successful_result` (a run where every check failed produces error findings, never negative ones), `test_partial_findings_survive_a_failing_task`, `test_a_run_completes_and_persists_progress_and_findings`.

**Identified defect.** None this pass.

**Implemented fix.** None required; no status name and no API contract was changed.

**Remaining risk.** The distinction lives in the worker's classification; a new source adapter that returns a bare failure would still be classified by the same code path.

**Verdict: RESOLVED.**

### B.6 Investigation F - SSE terminal event guarantees

**Question.** Does every terminal path publish exactly one `done`, never a premature one, and does a subscriber's stream always end?

**Actual implementation behavior.** `_publish_done` is the only publisher of `done` and is guarded by `run.done_published`, so the run's own `finally` and any canceller that reaches it still produce one event. A run left alive after shutdown publishes nothing, because nothing reconciles it. `EventBus.close` ends every subscriber's stream through a sentinel.

A second defect surfaced here, in `app/engine/events.py` at the commit the directive names:

```text
# app/engine/events.py at 52f1220b8f6c93c318eac73069d31e5b39795bab, lines 67-76
  67 |     def close(self) -> None:
  68 |         """Stop the stream and detach from the bus."""
  69 |         if self._closed:
  70 |             return
  71 |         self._closed = True
  72 |         self._bus._detach(self)
  73 |         try:
  74 |             self._queue.put_nowait(_CLOSE)
  75 |         except asyncio.QueueFull:  # pragma: no cover - defensive
  76 |             pass
```

When a subscriber's queue was full, `put_nowait(_CLOSE)` raised `QueueFull` and the exception was swallowed: the sentinel was dropped, so the stream never ended. The fix drains one item to make room and counts the drop:

```text
# app/engine/events.py, lines 67-88
  67 |     def close(self) -> None:
  68 |         """Stop the stream and detach from the bus.
  69 | 
  70 |         The close sentinel is what ends the stream, so it is enqueued even when the
  71 |         queue is full: the oldest queued event is dropped to make room, and the drop
  72 |         is counted. Without that, a subscriber that had fallen behind would never
  73 |         see its stream end, because the sentinel would be the item thrown away.
  74 |         """
  75 |         if self._closed:
  76 |             return
  77 |         self._closed = True
  78 |         self._bus._detach(self)
  79 |         while True:
  80 |             try:
  81 |                 self._queue.put_nowait(_CLOSE)
  82 |                 return
  83 |             except asyncio.QueueFull:
  84 |                 try:
  85 |                     self._queue.get_nowait()
  86 |                 except asyncio.QueueEmpty:  # pragma: no cover - defensive
  87 |                     return
  88 |                 self.dropped += 1
```

```text
# app/engine/manager.py, lines 613-624
 613 |     def _publish_done(self, run: _Run, snapshot: ProgressSnapshot) -> None:
 614 |         """Send the terminal event once per run, then end the stream.
 615 | 
 616 |         A stop can be reached from two directions - the run's own ``finally`` and
 617 |         the caller that cancelled it - so the run remembers that its terminal
 618 |         event went out. One run publishes exactly one ``done``.
 619 |         """
 620 |         if run.done_published:
 621 |             return
 622 |         run.done_published = True
 623 |         self._bus.publish(run.investigation_id, {"event": "done", "data": snapshot.to_dict()})
 624 |         self._bus.close(run.investigation_id)
```

**Evidence.** `12_sse_terminal_event_tests.txt` (`8 passed, 40 deselected, 1 warning in 1.19s`).

**Test coverage.**

| Guarantee | Test |
|---|---|
| Normal completion publishes one `done` | `test_the_events_endpoint_streams_real_progress` |
| Cancellation publishes one `done` | `test_one_cancellation_publishes_one_terminal_event` |
| Shutdown of a stopped run publishes one `done` | `test_one_cancellation_publishes_one_terminal_event` |
| A stuck run gets no premature terminal event | `test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle` |
| A failed reconciliation is not served as terminal progress | `test_a_failed_reconciliation_is_marked_and_the_api_serves_the_rows` |
| Repeated cancellation does not duplicate it | `test_repeated_cancellation_returns_the_persisted_state` |
| Repeated shutdown does not duplicate it | `test_shutdown_reports_a_run_that_ignores_the_grace_window` |
| A full queue cannot swallow the close sentinel | `test_a_closed_stream_ends_even_when_its_queue_is_full` |
| A finished investigation's stream ends | `test_the_events_endpoint_ends_for_a_finished_investigation` |
| A disconnected subscriber is cleaned up | `test_a_disconnected_subscriber_is_cleaned_up` |

**Identified defect.** One: a full queue could swallow the close sentinel, leaving the stream open.

**Implemented fix.** Section C, fix 3.

**Remaining risk.** A subscriber whose queue is full loses one queued event to the sentinel, the same policy the bus already applies to progress events.

**Verdict: RESOLVED.**

## C. Production changes

Production code changed in two files. Each change follows a demonstrated defect: the tests that pin them fail against the code at `52f1220` and pass against this tree, and `02_shutdown_lifecycle_test.txt` records both runs. No other module was modified, and no test was weakened, skipped or deleted.

### Fix 1 - a partial shutdown was final, and a settled run could be relabelled

**Root cause.** `shutdown()` treated its own return as the end of the lifecycle. It set `_shutdown_complete = True` whether or not runs were left in `_runs`, and closed the transport only when `_runs` was empty at that moment; nothing else closed it, and the flag made every later call a no-op. Separately, the loop over `stopped` re-persisted every run it had seen stop, including one whose own `_execute` had already persisted its ending.

**Why the previous behavior was incorrect.** A run that survived both cancellation windows was left registered by design, but the engine recorded the shutdown as complete, so its later completion had no path to close the HTTP manager: a connection pool leaked for the lifetime of the process and no retry was possible. A completed investigation could also be overwritten as `cancelled`, which is a wrong answer about what the run did.

**Files changed.** `app/engine/manager.py`; documentation in `docs/engine.md` and `docs/decisions.md`; the test count in `README.md`.

**Implementation summary.**

- `_Run` gained `settled`, set in `_execute`'s `finally` right after the terminal event.
- `shutdown()` skips persistence and the terminal event for a settled run.
- `_release_transport_if_idle()` became the one place the transport closes; `shutdown()` and `_execute`'s `finally` both call it, and it closes only when shutdown has run and no run is registered.
- `_shutdown_complete = not self._runs`, so a partial shutdown is retried by the next call.
- The stuck-run comparison uses identity (`all(run is not done for done in stopped)`) instead of equality.

**Regression tests.** `test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle`, `test_a_settled_run_is_not_relabelled_by_shutdown`, `test_no_new_run_is_accepted_after_shutdown`, `test_a_finished_investigation_keeps_its_status_across_shutdown`, plus the extended stuck-run and transport tests.

The settled-run test, which is the one that proves the second defect:

```text
# tests/test_engine_shutdown.py, lines 667-694
 667 | async def test_a_settled_run_is_not_relabelled_by_shutdown(env: SimpleNamespace) -> None:
 668 |     """A run that recorded its own ending is never re-persisted as cancelled.
 669 | 
 670 |     The state pinned here is the one a narrow race produces: ``shutdown()`` takes
 671 |     its snapshot of the registry, the run finishes on its own before the wait
 672 |     returns, and shutdown then walks a list that still holds it. Rather than race
 673 |     into it, the finished run is kept registered by replacing one attribute on one
 674 |     engine instance (the seam this file documents), which is exactly the shape the
 675 |     snapshot sees.
 676 |     """
 677 |     engine = await make_engine(env, [source(env, "/ok")])
 678 |     investigation_id = await make_investigation(env, ("alice",))
 679 |     forget = engine._forget
 680 |     engine._forget = lambda *args, **kwargs: None  # keep the finished run registered
 681 |     try:
 682 |         await engine.submit(investigation_id)
 683 |         final = await engine.wait(investigation_id, timeout=5)
 684 |     finally:
 685 |         engine._forget = forget
 686 | 
 687 |     assert final.status == "completed"
 688 |     assert investigation_id in engine._runs, "the settled run must still be registered"
 689 | 
 690 |     await engine.shutdown()
 691 | 
 692 |     assert await read_status(env, investigation_id) == InvestigationStatus.COMPLETED.value
 693 |     assert await counts_by_status(env, investigation_id) == {"completed": 1}
 694 |     assert investigation_id not in engine._runs
```

**Risks and trade-offs.** A run that never ends still keeps the transport open, because closing it under a live worker would fail that worker's requests; the engine logs that and a later `shutdown()` retries. `settled` is a second flag beside `done_published` and they are set together in one place, so a future refactor should keep them adjacent.

### Fix 2 - the transport close moved to one guarded boundary

**Root cause.** The close lived inline in `shutdown()`'s `elif`, so only that one caller could close it, and only at that one moment.

**Why the previous behavior was incorrect.** The run that finishes after shutdown is the one that knows the engine is now idle; with the close reachable only from `shutdown()`'s own body, that information could never be acted on.

**Files changed.** `app/engine/manager.py` (the same edit as fix 1).

**Implementation summary.** `_release_transport_if_idle()` is idempotent, guarded by `_transport_closed`, and safe to call from both places.

**Regression tests.** `test_the_transport_is_closed_only_after_every_run_has_stopped`, `test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle`.

**Risks and trade-offs.** The close can now happen inside a run's `finally`, so it is guarded against a second call and against a missing manager.

### Fix 3 - a full queue could swallow the stream's close sentinel

**Root cause.** `Subscription.close()` enqueued the sentinel with `put_nowait` and swallowed `QueueFull`.

**Why the previous behavior was incorrect.** The sentinel is the only thing that ends a subscriber's stream; dropping it turned a slow subscriber's bounded queue into a stream that never terminates, holding the connection open.

**Files changed.** `app/engine/events.py`.

**Implementation summary.** `close()` drains one item to make room for the sentinel and counts the drop, so the stream ends and the drop stays visible in the bus statistics.

**Regression test.** `test_a_closed_stream_ends_even_when_its_queue_is_full`, verbatim:

```text
# tests/test_engine_shutdown.py, lines 697-709
 697 | async def test_a_closed_stream_ends_even_when_its_queue_is_full(env: SimpleNamespace) -> None:
 698 |     """The close sentinel is not the item a full queue throws away."""
 699 |     bus = EventBus(queue_size=2, heartbeat_seconds=0.05, max_subscribers=4)
 700 |     subscription = bus.subscribe("investigation-1", initial={"status": "running"})
 701 |     bus.publish("investigation-1", {"event": "progress", "data": {"status": "running"}})
 702 |     bus.publish("investigation-1", {"event": "done", "data": {"status": "cancelled"}})
 703 | 
 704 |     bus.close("investigation-1")
 705 | 
 706 |     events = await drain(subscription, timeout=2.0)
 707 |     assert [event["event"] for event in events][-1] == "done"
 708 |     assert subscription.dropped >= 1
 709 |     assert bus.stats()["subscribers"] == 0
```

**Risks and trade-offs.** A subscriber whose queue is full loses one queued event to the sentinel. That is the policy the bus already applies to progress events, and a delivered terminal event is worth more than a stale progress frame.

## D. Benchmark results

Six categories, six tables, all measured in this pass. They are not comparable with each other: each measures a different amount of work, and combining them into one claim would be wrong. Absolute RSS values are `ru_maxrss` high-water marks for one process; a small delta is not evidence that a workload uses little memory. Allocation peaks come from `tracemalloc` and are a different metric. Timings also move with machine load: the 5,000 case took 12.042 s in the previous pass and 17.529 s in this one, so only comparisons inside a single pass are like for like.

### Category A - full lifecycle

Real task preparation, real SQLite persistence, real worker execution, real result persistence. Network calls are stubbed at the transport boundary (an in-process transport counts requests); no external HTTP request leaves the process. Every task row reaches `completed`.

| Combinations | Targets / sources | Plan s | Prepare s | Run s | RSS peak MiB | Progress completed | Task rows |
|---|---|---|---|---|---|---|---|
| 5,000 | 500 / 10 | 0.353 | 0.331 | 17.529 | 103.12 | 5,000 | completed 5,000 |
| 20,000 | 1000 / 20 | 1.311 | 1.280 | 69.603 | 148.71 | 20,000 | completed 20,000 |
| 50,000 | 2000 / 25 | 3.226 | 3.174 | 173.327 | 242.84 | 50,000 | completed 50,000 |

Evidence: `04_full_lifecycle_benchmarks.txt`, `data/e2e_full_lifecycle.json`.

The 50,000 case runs longer than one command window on this machine (173.327 s against a 120 s limit), so it was launched detached in its own session, writing to its own log, and polled until it exited; the log in `04_full_lifecycle_benchmarks.txt` is that run, including its own command line and exit status. Nothing else ran on the machine while it was in flight.

### Category B - dispatch only

Persistence is **stubbed**: task rows are not written per task, the workload stops after dispatch, and no worker executes a source check. Task rows stay `pending` and the terminal-row count is zero. This measures dispatch throughput and must never be read as full-execution performance.

| Combinations | Plan s | Prepare s | Dispatch s | RSS peak MiB | Dispatched | Task rows |
|---|---|---|---|---|---|---|
| 50,000 | 3.210 | 3.158 | 3.744 | 94.60 | 50,000 | pending 50,000 |

Evidence: `05_dispatch_only_benchmark.txt`, `data/e2e_dispatch_only.json`.

### Category C - preparation only

Measured inside the category A runs before any dispatch: batch insertion of the pending task rows, real persistence, batch size 500, nothing dispatched yet.

| Planned tasks | Planned | Batches | Batch size | Rows inserted | Prepare s | Persistence |
|---|---|---|---|---|---|---|
| 5,000 | 5,000 | 10 | 500 | 5,000 | 0.331 | real |
| 20,000 | 20,000 | 40 | 500 | 20,000 | 1.280 | real |
| 50,000 | 50,000 | 100 | 500 | 50,000 | 3.174 | real |

Evidence: `06_preparation_benchmark.txt`.

### Category D - cancellation

A run is cancelled while workers are executing. The worker path and the persistence path are real; the counters below are read back from the rows after the stop, so a row that committed just before the cancellation is counted as completed, not as cancelled. `Progress completed` is the terminal total (cancelled plus completed rows), which is why it equals the submitted count.

| Submitted | Run s | Progress completed | Progress cancelled | Progress failed | Task rows | Counters match rows |
|---|---|---|---|---|---|---|
| 5,000 | 0.704 | 5,000 | 4,963 | 0 | cancelled 4,963, completed 37 | yes |
| 20,000 | 2.145 | 20,000 | 19,962 | 0 | cancelled 19,962, completed 38 | yes |
| 50,000 | 4.837 | 50,000 | 49,965 | 0 | cancelled 49,965, completed 35 | yes |

Evidence: `07_cancellation_benchmark.txt`, `data/cancellation.json`.

### Category E - planning memory

Materialised planning against lazy planning, same targets and sources, one process per mode. The two modes produce an identical task sequence (the digest below), so the comparison is like for like. Allocation peak is `tracemalloc`; RSS peak is `ru_maxrss` for that process. They are not interchangeable.

| Mode | Targets / sources | Tasks | Seconds | Alloc peak MiB | Bytes/task | RSS peak MiB |
|---|---|---|---|---|---|---|
| materialized | 2000 / 25 | 50,000 | 0.0769 | 4.422 | 92.75 | 34.12 |
| lazy | 2000 / 25 | 50,000 | 0.0756 | 0.123 | 2.58 | 19.85 |

Task-sequence digest, identical in both modes: `f62ef31e95ea196c6c4696b10eb2b06b99ad7c22de7ad2f38c2703cd99a3045b`.

Evidence: `08_planning_memory_benchmark.txt`.

### Category F - batch RSS

Preparation only, 5,000 planned task rows in every case, one process per batch size, real persistence into a temporary SQLite file. Every case inserted 5,000 rows and left them `pending`.

| Batch size | Batches | Rows inserted | Prepare s | Alloc peak MiB | RSS peak MiB |
|---|---|---|---|---|---|
| 100 | 50 | 5,000 | 0.4929 | 0.342 | 82.54 |
| 500 | 10 | 5,000 | 0.3580 | 0.961 | 83.47 |
| 2000 | 3 | 5,000 | 0.3456 | 3.323 | 88.56 |

Evidence: `13_batch_rss.txt`.

## E. Regression results

Every command below completed with exit status 0. Warnings are reproduced, not hidden.

| Check | Command | Result |
|---|---|---|
| Full suite | `./.venv/bin/python -m pytest -q` | 208 passed, 1 warning in 13.98s |
| Shutdown and lifecycle | `pytest tests/test_engine_shutdown.py -v` | 19 passed, 1 warning in 1.91s |
| Terminal event paths | `pytest tests/test_engine_lifecycle.py tests/test_engine_shutdown.py -k 'events_endpoint or subscriber or stream or terminal_event or queue_is_full' -v` | 8 passed, 40 deselected, 1 warning in 1.19s |
| Progress accounting | `pytest -v <the 17 state, cancellation and accounting node ids>`; the exact ids are the first line of `10_progress_accounting_tests.txt` | 17 passed, 1 warning in 1.91s |
| Findings semantics | `pytest -v <the 3 findings node ids>`; the exact ids are the first line of `11_findings_semantics_tests.txt` | 3 passed, 1 warning in 0.45s |
| Security and migrations | `pytest tests/test_engine_pinning.py tests/test_engine_network.py tests/test_engine_retry_after.py tests/test_engine_requests.py tests/test_migrations.py -q` | 73 passed, 1 warning in 2.70s |
| Migration head | `alembic heads` | `0003_engine_tasks (head)` |
| Import boundaries | `./.venv/bin/python scripts/import_graph.py` | no import cycles; no request-layer module imports a router |
| Byte-compilation | `python -m compileall -q app scripts` | exit 0 |

Verbatim, the full suite:

```text
$ ./.venv/bin/python -m pytest -q
........................................................................ [ 34%]
........................................................................ [ 69%]
................................................................         [100%]
=============================== warnings summary ===============================
.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10
  /downloads/trace-osint/.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10: DeprecationWarning: The opentelemetry._logs module is deprecated since version 1.46.0 and will be removed in a future release. Use opentelemetry.logs instead.
    from opentelemetry._logs import Logger, LoggerProvider, SeverityNumber

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
208 passed, 1 warning in 13.98s
exit=0
```

Verbatim, security, migrations, the import graph and byte-compilation:

```text
$ .venv/bin/alembic heads
0003_engine_tasks (head)
exit=0

$ ./.venv/bin/python -m pytest tests/test_engine_pinning.py tests/test_engine_network.py tests/test_engine_retry_after.py tests/test_engine_requests.py tests/test_migrations.py -q
........................................................................ [ 98%]
.                                                                        [100%]
=============================== warnings summary ===============================
.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10
  /downloads/trace-osint/.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10: DeprecationWarning: The opentelemetry._logs module is deprecated since version 1.46.0 and will be removed in a future release. Use opentelemetry.logs instead.
    from opentelemetry._logs import Logger, LoggerProvider, SeverityNumber

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
73 passed, 1 warning in 2.70s
exit=0

$ ./.venv/bin/python scripts/import_graph.py | tail -3

no import cycles in the application package
request-layer modules importing routers: none
exit=0

$ ./.venv/bin/python -m compileall -q app scripts
exit=0
```

The one warning in every run is a `DeprecationWarning` from `fastapi.telemetry` about the `opentelemetry._logs` module. It comes from the installed dependency, not from this repository, and it is in the evidence files rather than suppressed.

## F. Remaining limitations

Documented, not resolved:

1. **The 50,000-combination case cannot be run inside one command window here.** It takes 173.327 s of run time on this machine against a 120 s per-command limit, so it has to be started detached and polled. The measurement itself is real and complete (section D, `04_full_lifecycle_benchmarks.txt`); the limitation is only that reproducing it needs the same two-step launch.
2. **The verification changes are uncommitted.** The directive does not authorize a commit, so the working tree carries them and `16_final_diff.txt` reproduces them. Nothing was pushed.
3. **The earlier resolution report is unedited.** Its section 8.6 still shows the failed `benchmark_batch_rss.py` invocation instead of measurements. Correcting it would mean re-delivering a circulated document; the measurements are in section D and in `13_batch_rss.txt`. Investigation C is recorded as partially resolved for that reason.
4. **A run that never ends keeps the transport open.** If a worker ignores cancellation indefinitely, the HTTP manager stays open and its rows stay unfinished until the process exits; the next startup recovery closes those rows as `interrupted`. This is deliberate (closing the transport under a live worker would break it) and is logged, and a later `shutdown()` retries.
5. **Benchmarks are single-machine and SQLite.** All timings come from one machine with a temporary SQLite database; they establish relative cost and reproducibility, not production throughput on PostgreSQL, and they move with machine load.
6. **`ru_maxrss` is a process high-water mark.** Absolute values are reported per process and never as a delta claim; a case that shows a small increase has not been shown to use little memory.
7. **One benchmark log carries a connection-pool teardown message.** `07_cancellation_benchmark.txt` contains `ERROR [sqlalchemy.pool...] Exception during reset or similar` from the async SQLite pool, emitted between cases while a case's engine is torn down. It does not change any measured figure (every case's rows and counters agree and the command exited 0) and no defect in engine behaviour was demonstrated, so nothing was changed for it. It is recorded here rather than removed from the log.
8. **No linter or type checker is installed**, so the static checks are the import-graph boundary check and byte-compilation. Nothing was skipped silently: a check that does not exist cannot have passed.
9. **The network is stubbed in every benchmark.** No external HTTP request leaves the process in any category; transport behaviour is measured against an in-process stub, and real-source latency is out of scope for this phase.

## G. Final status

**`READY_FOR_INDEPENDENT_REVIEW`**

All six investigations have a verdict backed by source, tests and command output from this pass. Three production defects were found, explained and fixed in two files, each with a deterministic regression test that fails against the code at `52f1220`. The full suite passes, the evidence package is complete, and the limitations are stated rather than hidden. Whether to commit, and whether the phase is approved, belong to the user and to the reviewer.

This status is an engineering readiness assessment only. It is not independent approval, and Phase 3 was not started.

## H. Change control confirmations

- No commit was created. `git log -1` is still the commit shown in section A.
- Nothing was pushed.
- Phase 3 was not started.
- No unrelated module was modified: the diff touches `app/engine/manager.py`, `app/engine/events.py`, `tests/test_engine_shutdown.py`, `docs/engine.md`, `docs/decisions.md`, `README.md` and the evidence bundle.
- No user change was reset, discarded or overwritten.
- The complete diff and the untracked list are in `16_final_diff.txt`.

## Appendix - evidence files

Every file in `phase211r-resolution-evidence/`, with the digest of the bytes used to produce this report. The command that produced each one is in `MANIFEST.md`.

| File | Bytes | Lines | SHA-256 |
|---|---|---|---|
| `phase211r-resolution-evidence/00_repository_state.txt` | 11,372 | 283 | `24f65f6e1e80c31e06caec708e0a2b3745d951044ae51b33943200530e5e4a4c` |
| `phase211r-resolution-evidence/01_shutdown_source_review.txt` | 41,914 | 847 | `21cbe2f95e05b08fcfa6f69a4472ff43893b943a13380eead8c0d27fd6a2109f` |
| `phase211r-resolution-evidence/02_shutdown_lifecycle_test.txt` | 3,092 | 41 | `60530b7bae9507b1ac5342e0c2b60d10e322974e438120f1e34ebfd6d38478ba` |
| `phase211r-resolution-evidence/03_shutdown_regression_tests.txt` | 3,093 | 38 | `a4a1fd0509b7c0fabbaa20f669f1c57761d84dba4871b2c017f74eb6ff068c57` |
| `phase211r-resolution-evidence/04_full_lifecycle_benchmarks.txt` | 8,652 | 277 | `d302db0e00beaa227f0e4e12120db4da1c8f22cde0c81cf79428afb6164b310b` |
| `phase211r-resolution-evidence/05_dispatch_only_benchmark.txt` | 2,899 | 92 | `2e34c01e68a49ce2ad0690cde8d065d90c781de83efa94b54b9a5de7c37d220e` |
| `phase211r-resolution-evidence/06_preparation_benchmark.txt` | 1,033 | 51 | `58b3db742e779b5051f46e68a685bf7954cdde663a7437a5434129a80f25821a` |
| `phase211r-resolution-evidence/07_cancellation_benchmark.txt` | 7,222 | 181 | `63447de86a724db4267b1ab7d80d6e8f782d89d7a0a48f5636e7ec25d2726404` |
| `phase211r-resolution-evidence/08_planning_memory_benchmark.txt` | 1,788 | 46 | `eef2117aa823d58ea32685f3803d1c1012ea9cec109ca174cae0c66e97104f5d` |
| `phase211r-resolution-evidence/10_progress_accounting_tests.txt` | 5,579 | 36 | `5004bceeadd0926f8588e175776e13423ebb44ee6fcb0f08781dbf713d88483a` |
| `phase211r-resolution-evidence/11_findings_semantics_tests.txt` | 1,965 | 22 | `3281f65e81d538f1e491b8a47a22a95dad28d5faec33b883e2af161bbc0e72ad` |
| `phase211r-resolution-evidence/12_sse_terminal_event_tests.txt` | 2,081 | 27 | `ccda6465d4cd50768064ebbb21d868b34a04a1111d89007e2942ecac0b0c0354` |
| `phase211r-resolution-evidence/13_batch_rss.txt` | 2,781 | 79 | `05d7ff57fe68ae75bf4ab43b1554b714e754be434adca8ae46293d1e4771c6ca` |
| `phase211r-resolution-evidence/14_full_regression_suite.txt` | 855 | 12 | `209cd7146d8e994ad5ba61612d2567bb5fdbe13aee3fbdad5c51c703e60c868d` |
| `phase211r-resolution-evidence/15_security_and_migrations.txt` | 1,190 | 24 | `c7f0737b558a2aff47daaca94476b4307bb92432b8b4b2a018b227652b26804d` |
| `phase211r-resolution-evidence/16_final_diff.txt` | 43,291 | 1025 | `904519a8c6cf415ee26724d6441cef8d6f68a2019d5a1513524a361bd10878e9` |
| `phase211r-resolution-evidence/build_final_verification_report.py` | 55,537 | 1117 | `3a6e9f95dc1d4e0b9319a316bf31b543f3d36ec7f87551d4fe4ac4da5c344722` |
| `phase211r-resolution-evidence/build_manifest.py` | 6,372 | 129 | `d7b902c579ae745962f88f620f43797186d65ec3cdbf72512f7d772280f1718e` |
| `phase211r-resolution-evidence/build_resolution_report.py` | 41,610 | 923 | `a3367d08d99d6180b6f28cc425f3338f560c39fff93058c16851e1a2ec532989` |
| `phase211r-resolution-evidence/data/cancellation.json` | 3,885 | 148 | `f6da979d5f386dfcea581cbede31d05387955af7c6ac4154f84aa4b7c248ad85` |
| `phase211r-resolution-evidence/data/e2e_batch_sweep.json` | 4,606 | 178 | `50bab46cd9b482514d4bfebd7ed7d026d88c82ffba08521decc192b7f7db5d94` |
| `phase211r-resolution-evidence/data/e2e_dispatch_only.json` | 1,888 | 78 | `5c264cdea176e14ccb39a9d18d9ede4ba704cc2b055182db1d4f843ebe67e303` |
| `phase211r-resolution-evidence/data/e2e_full_lifecycle.json` | 5,582 | 222 | `0a37a11100bbe4d06a97ab16fedfb9ae7cd7905b53846c7cd27331496aeae376` |
| `phase211r-resolution-evidence/make_source_review.py` | 6,884 | 145 | `02ae8c972a30cf2daf903af3851c46c01e6173ac61855f2d944e2509be0b8ac0` |
| `phase211r-resolution-evidence/prior_bundle/01_pytest_full.txt` | 821 | 11 | `1b8123732abb1c10075ed17c1239703f4792a5e762be7e4f4575c7b056a135d8` |
| `phase211r-resolution-evidence/prior_bundle/02_lifecycle_and_shutdown_tests.txt` | 5,337 | 61 | `cec37f08db0a6ff632f34ba26c02afb4f90efd0266e28ca24657d317e62e924e` |
| `phase211r-resolution-evidence/prior_bundle/03_security_subset.txt` | 659 | 9 | `3700007d5ec7e31c0da95e9a85dd9ca01a52bde3986a364f799e70572da7fa90` |
| `phase211r-resolution-evidence/prior_bundle/04_import_graph.txt` | 3,898 | 165 | `b2792f3231205aab0fdcf16d69caa90997eb20fcce02b8b6b0dc2a70283c7d1b` |
| `phase211r-resolution-evidence/prior_bundle/05_migrations.txt` | 769 | 13 | `d45db9a5d91e1537a39b09677108c04a77aa012fdb5d0b194c9fb73b646dd539` |
| `phase211r-resolution-evidence/prior_bundle/06_e2e_full_lifecycle_5k.txt` | 2,815 | 90 | `72ac819c4483f128dc7963d7e8f8313ba654f64e67dfb5d40946dfb39647402c` |
| `phase211r-resolution-evidence/prior_bundle/07_e2e_full_lifecycle_20k.txt` | 2,838 | 90 | `3e216445fa679980a6dbf85a102e619ce68696b4f4e50ee80b8b78b6a72a4ffa` |
| `phase211r-resolution-evidence/prior_bundle/08_e2e_full_lifecycle_50k.txt` | 2,841 | 90 | `edb66dccc96260eaa01ee0a56b9dc27dd1ba5e9cbae61d4e88f90d9d8ae3f5c3` |
| `phase211r-resolution-evidence/prior_bundle/09_e2e_dispatch_only_50k.txt` | 2,824 | 90 | `d159545e0f7b2f1611b3e78b9832ed0deecde48c2c8f1b36f500cc7dc213c682` |
| `phase211r-resolution-evidence/prior_bundle/10_e2e_batch_sweep.txt` | 7,189 | 205 | `34599257c19253fffcbf2b1ee2661c6c14bc8cdca13ed4ab947215e3d17057b5` |
| `phase211r-resolution-evidence/prior_bundle/11_cancellation_stress.txt` | 8,800 | 203 | `8176af5a09bc6835928dd7ba7f61b8d3c4a23e7317b388a46fd59bd8a3a44b35` |
| `phase211r-resolution-evidence/prior_bundle/12_planning_benchmark.txt` | 1,725 | 44 | `1559c90bd177463b1a57b6a86eec6335d9a0edb4bfadf9ccb8025f9309eaeda8` |
| `phase211r-resolution-evidence/prior_bundle/14_git_status.txt` | 1,704 | 35 | `0ac1c614168ab3d446bfc3574f387d70f1fe452f0be5dac7f57606222dd08de1` |
| `phase211r-resolution-evidence/prior_bundle/16_secrets_scan.txt` | 809 | 13 | `8b86a5d72ce8ab3d926be83f010d652d11bd9c8b0834b0f1ffccb8fc095aa600` |

The files the earlier findings-resolution delivery produced are preserved unchanged in `phase211r-resolution-evidence/prior_bundle/`, because this directive's numbering reuses some of their names. They were moved, not edited.

