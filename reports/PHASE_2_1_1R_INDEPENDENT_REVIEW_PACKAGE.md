# TRACE OSINT - Phase 2.1.1R Independent Review Package

Generated 2026-12-05 09:08:06 EET from the working tree of the repository by read-only inspection. This document is an evidence package for an external reviewer; it is not an approval report and makes no approval decision.

**What this document is.** Every fact below was read from the repository, from a command run against it, or from an evidence file inside it. Where a claim could not be checked it is marked as not verified. No application source file was modified to produce this package, and Phase 3 was not started.

## SECTION 1 - Repository identity

| Fact | Value | How it was verified |
|---|---|---|
| Project | TRACE OSINT - Digital Footprint Intelligence Platform | README.md |
| Phase | Phase 2.1.1 + Phase 2.1.1R remediation (not approved) | git log, docs |
| Git branch | `main` | `git rev-parse --abbrev-ref HEAD` |
| HEAD commit | `54eadebfd369f363228ffdd43e6df927ec6efb7d` (`54eadeb`) | `git rev-parse HEAD` |
| Python | Python 3.12.16 | `/downloads/trace-osint/.venv/bin/python --version` |
| Operating system | Linux-7.3.4-x86_64-with-glibc2.35 | `platform.platform()` |
| Database engine | SQLite 3.53.1 via aiosqlite, PostgreSQL supported by configuration but not used here | `sqlite3.sqlite_version`, settings |
| Alembic head | 0003_engine_tasks (head) | `alembic heads` |

**Relevant dependency versions** (installed versions read with `importlib.metadata` from the project virtual environment; this environment has no `pip` module, so `pip freeze` is not available):

```text
aiohttp==3.14.5
aiosqlite==0.22.1
alembic==1.16.5
fastapi==0.165.1
httpx==0.29.0
pydantic==2.14.4
pydantic-settings==2.16.4
pytest==9.2.0
pytest-asyncio==1.5.0
reportlab==5.1.3
sqlalchemy==2.1.10
uvicorn==0.55.0
```

**Recent commit history** (`git log --oneline -20`):

```text
54eadeb Phase 2.1.1 remediation report: PDF and Markdown from one source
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
ef01a63 Phase 1.2: evidence captures, report and snapshot
5a83b3c Phase 1.2: Alembic owns the schema, startup verifies the revision
cf32cf3 Phase 1.1: refresh repo-state evidence and report
14e23e5 Phase 1.1: evidence captures, report and snapshot
74ce2ac Phase 1.1: settings isolation, Alembic migrations, transaction scope
```

**Commits that make up Phase 2.1.1R** (verified by reading each commit's diff):

| Commit | What it contains | Touches application code? |
|---|---|---|
| `2fc0a3d` | Cancellation accounting from the persisted rows; 12 new tests | Yes: app/engine/progress.py, app/engine/manager.py |
| `5d102f2` | Isolated lazy-versus-materialised planning benchmark | No: scripts/ |
| `8d2fec6` | Batch RSS benchmark, evidence harness, documentation | No: scripts/, docs/, README |
| `54eadeb` | Remediation report, PDF and Markdown from one source | No: reports/ |

The Phase 2.1.1 commits that precede the remediation are `2fa0e96` (lazy plan, batched preparation, counted outcomes), `0b84f29` (stress harness concurrency), `6bc2fd9` (docs) and `d4f837f` (first evidence bundle).

**Working tree status** (`git status --porcelain`, excluding this document):

```text
(clean)
```

Verified repository facts are everything in this section, each with the command that produced it. Nothing in this section is inferred from an earlier report.

## SECTION 2 - Phase scope and architecture

The flow below is the flow in the code, in the order it runs for one investigation.

```text
TaskPlan (app/engine/plan.py)
   -> Task preparation, batched (app/engine/manager.py::_prepare_plan)
   -> Scheduler (app/engine/scheduler.py::TaskScheduler.run)
   -> Bounded asyncio.Queue (maxsize = min(task_queue_size, total))
   -> Fixed consumer coroutines (min(concurrency, total))
   -> Workers (app/engine/worker.py::SourceWorker.execute)
   -> Persistence (EngineTaskRepository, FindingRepository)
   -> Progress tracking (app/engine/progress.py::ProgressTracker)
   -> Investigation lifecycle (InvestigationEngine, EventBus, API)
```

| Component | File | Classes and functions | Responsibility | Inputs | Outputs |
|---|---|---|---|---|---|
| TaskPlan | app/engine/plan.py | class TaskPlan; __len__, __iter__, batches; plan_for() | Describes every (target, source) pair without building it; exact length; deterministic order | targets, sources | TaskSpec stream |
| Manager | app/engine/manager.py | InvestigationEngine.submit, _plan, _prepare_plan, _execute, cancel, _reconcile_tracker | Owns the lifecycle: plan, prepare, dispatch, stop, reconcile, publish | investigation id | ProgressSnapshot, persisted rows |
| Scheduler | app/engine/scheduler.py | TaskScheduler.run, SchedulerStats | One producer, fixed consumers, bounded queue, counted outcomes | Iterable of TaskSpec | SchedulerStats, optional outcomes |
| Worker | app/engine/worker.py | SourceWorker.execute, _mark_running, _persist | One task: request, classify, persist the task row and the finding | TaskSpec | TaskOutcome |
| Repositories | app/db/repositories/engine_tasks.py, findings.py | insert_pending, get_or_create, mark_running, mark_finished, cancel_unfinished, count_by_status | Durable task and finding state | session, rows | ORM rows, counts |
| Progress | app/engine/progress.py | ProgressTracker.started, finished, reconcile, finish | Counters behind ProgressSnapshot | TaskOutcome, counts | ProgressSnapshot |
| Events | app/engine/events.py | EventBus | In-process SSE fan-out | ProgressSnapshot | SSE frames |

### 2.1 TaskPlan - `app/engine/plan.py`

```python
# app/engine/plan.py, lines 32-79
32 | class TaskPlan:
33 |     """A re-iterable, length-known plan of (target, source) pairs."""
34 | 
35 |     targets: tuple[TargetView, ...]
36 |     sources: tuple[SourceSpec, ...]
37 | 
38 |     def __len__(self) -> int:
39 |         """How many tasks the plan contains, without building them."""
40 |         return len(self.targets) * len(self.sources)
41 | 
42 |     def __iter__(self) -> Iterator[TaskSpec]:
43 |         """Yield each pair in a deterministic order."""
44 |         index = 0
45 |         for target in self.targets:
46 |             for source in self.sources:
47 |                 yield TaskSpec(index=index, target=target, source=source)
48 |                 index += 1
49 | 
50 |     def __bool__(self) -> bool:
51 |         """Whether the plan contains any work."""
52 |         return len(self) > 0
53 | 
54 |     @property
55 |     def total_tasks(self) -> int:
56 |         """The number of tasks, as progress reports it."""
57 |         return len(self)
58 | 
59 |     @property
60 |     def first_source(self) -> str | None:
61 |         """The source of the first task, for the initial progress event."""
62 |         return self.sources[0].name if self.targets and self.sources else None
63 | 
64 |     def batches(self, size: int) -> Iterator[list[TaskSpec]]:
65 |         """Yield the plan in lists of at most ``size`` tasks.
66 | 
67 |         Only one batch is alive at a time, which is what keeps database
68 |         preparation bounded for a plan of any length.
69 |         """
70 |         if size < 1:
71 |             raise ValueError("batch size must be at least 1")
72 |         batch: list[TaskSpec] = []
73 |         for task in self:
74 |             batch.append(task)
75 |             if len(batch) >= size:
76 |                 yield batch
77 |                 batch = []
78 |         if batch:
79 |             yield batch
```

```python
# app/engine/plan.py, lines 64-79
64 |     def batches(self, size: int) -> Iterator[list[TaskSpec]]:
65 |         """Yield the plan in lists of at most ``size`` tasks.
66 | 
67 |         Only one batch is alive at a time, which is what keeps database
68 |         preparation bounded for a plan of any length.
69 |         """
70 |         if size < 1:
71 |             raise ValueError("batch size must be at least 1")
72 |         batch: list[TaskSpec] = []
73 |         for task in self:
74 |             batch.append(task)
75 |             if len(batch) >= size:
76 |                 yield batch
77 |                 batch = []
78 |         if batch:
79 |             yield batch
```

### 2.2 Manager - `app/engine/manager.py`

```python
# app/engine/manager.py, lines 309-344
309 |     async def submit(self, investigation_id: str) -> ProgressSnapshot:
310 |         """Start a run for one investigation and return its initial progress."""
311 |         if self._shutting_down:
312 |             raise EngineShutdown("the engine is shutting down")
313 |         async with self._lock:
314 |             if self.is_running(investigation_id):
315 |                 raise InvestigationAlreadyRunning(
316 |                     f"investigation {investigation_id} is already running"
317 |                 )
318 |             investigation = await self._load(investigation_id)
319 |             if investigation.status == InvestigationStatus.RUNNING.value:
320 |                 raise InvestigationAlreadyRunning(
321 |                     f"investigation {investigation_id} is already running"
322 |                 )
323 |             registry = self._registry or await self._load_registry()
324 |             if self._requests is None:
325 |                 self._requests = build_request_manager(
326 |                     settings=self._settings, registry_hosts=registry.hosts
327 |                 )
328 |             plan = self._plan(investigation, registry)
329 |             self._last_prepare_stats = await self._prepare_plan(investigation_id, plan)
330 |             tracker = ProgressTracker(investigation_id=investigation_id, total_tasks=len(plan))
331 |             run = _Run(investigation_id=investigation_id, tracker=tracker)
332 |             self._runs[investigation_id] = run
333 |         run.task = asyncio.create_task(
334 |             self._execute(investigation_id, plan, tracker), name=f"trace-run-{investigation_id}"
335 |         )
336 |         logger.info(
337 |             "investigation run submitted",
338 |             extra={
339 |                 "investigation_id": investigation_id,
340 |                 "tasks": len(plan),
341 |                 "sources": len(registry),
342 |             },
343 |         )
344 |         return tracker.snapshot()
```

```python
# app/engine/manager.py, lines 425-465
425 |     async def _prepare_plan(self, investigation_id: str, plan: TaskPlan) -> dict[str, object]:
426 |         """Persist the source rows and the pending task rows in bounded batches.
427 | 
428 |         The plan is durable from the first moment - a run cancelled before its
429 |         tasks start still leaves a record of what it intended to do - but it is
430 |         written a batch at a time: one multi-row insert per short transaction,
431 |         with no ORM object per task and no single transaction covering the whole
432 |         plan. A batch that fails rolls back on its own; the batches already
433 |         committed are valid pending rows, and re-preparing the plan inserts
434 |         nothing because the unique constraint is honoured with ON CONFLICT DO
435 |         NOTHING.
436 |         """
437 |         started = time.perf_counter()
438 |         source_ids = await self._ensure_sources(plan.sources)
439 |         batch_size = int(getattr(self._settings, "task_prepare_batch_size", 500))
440 |         batches = 0
441 |         inserted = 0
442 |         if source_ids:
443 |             for batch in plan.batches(batch_size):
444 |                 rows = [
445 |                     {
446 |                         "investigation_id": investigation_id,
447 |                         "target_id": task.target.id,
448 |                         "source_id": source_ids[task.source.name],
449 |                         "status": TaskStatus.PENDING.value,
450 |                         "attempts": 0,
451 |                     }
452 |                     for task in batch
453 |                 ]
454 |                 async with self._database.transaction() as session:
455 |                     inserted += await EngineTaskRepository(session).insert_pending(
456 |                         investigation_id, rows
457 |                     )
458 |                 batches += 1
459 |         return {
460 |             "planned": len(plan),
461 |             "batches": batches,
462 |             "batch_size": batch_size,
463 |             "rows_inserted": inserted,
464 |             "seconds": round(time.perf_counter() - started, 3),
465 |         }
```

### 2.3 Scheduler - `app/engine/scheduler.py`

```python
# app/engine/scheduler.py, lines 41-68
41 | class SchedulerStats:
42 |     """What the scheduler actually did with one run."""
43 | 
44 |     tasks_total: int
45 |     dispatched: int
46 |     outcomes: int
47 |     abandoned: int
48 |     max_queue_depth: int
49 |     queue_size: int
50 |     consumers: int
51 |     cancelled: bool
52 |     successful: int = 0
53 |     failed: int = 0
54 | 
55 |     def to_dict(self) -> dict[str, object]:
56 |         """JSON-ready view, used by the stress evidence and the report."""
57 |         return {
58 |             "tasks_total": self.tasks_total,
59 |             "dispatched": self.dispatched,
60 |             "outcomes": self.outcomes,
61 |             "abandoned": self.abandoned,
62 |             "max_queue_depth": self.max_queue_depth,
63 |             "queue_size": self.queue_size,
64 |             "consumers": self.consumers,
65 |             "cancelled": self.cancelled,
66 |             "successful": self.successful,
67 |             "failed": self.failed,
68 |         }
```

```python
# app/engine/scheduler.py, lines 142-148
142 |         async def produce() -> None:
143 |             for task in tasks:
144 |                 await queue.put(task)
145 |                 state["dispatched"] += 1
146 |                 sample_depth()
147 |             for _ in range(consumer_count):
148 |                 await queue.put(None)
```

### 2.4 Worker - `app/engine/worker.py`

```python
# app/engine/worker.py, lines 42-68
42 |     async def execute(self, task: TaskSpec, *, investigation_id: str) -> TaskOutcome:
43 |         """Run one task and persist its task row and finding."""
44 |         url = task.source.url_for(task.target.value)
45 |         started = self._clock()
46 |         await self._mark_running(task, investigation_id)
47 |         try:
48 |             result = await self._requests.fetch(url, label=task.key)
49 |         except asyncio.CancelledError:
50 |             raise
51 |         except EngineError as exc:
52 |             logger.warning(
53 |                 "task failed before a response",
54 |                 extra={"investigation_id": investigation_id, "task": task.key, "reason": str(exc)},
55 |             )
56 |             outcome = TaskOutcome(
57 |                 task=task,
58 |                 status=TaskStatus.FAILED,
59 |                 state=FindingState.ERROR,
60 |                 error=str(exc),
61 |                 duration_seconds=self._clock() - started,
62 |             )
63 |             await self._persist(task, investigation_id, outcome, None)
64 |             return outcome
65 |         duration = self._clock() - started
66 |         outcome = self._classify(task, result, duration)
67 |         await self._persist(task, investigation_id, outcome, result)
68 |         return outcome
```

### 2.5 Investigation lifecycle in `_execute`

```python
# app/engine/manager.py, lines 372-423
372 |     async def _execute(
373 |         self, investigation_id: str, plan: TaskPlan, tracker: ProgressTracker
374 |     ) -> None:
375 |         """Run every task of one investigation and persist the final status."""
376 |         final = "failed"
377 |         try:
378 |             await self._set_status(investigation_id, InvestigationStatus.RUNNING)
379 |             self._publish(investigation_id, tracker.started(plan.first_source or "engine"))
380 |             worker = self._worker()
381 |             scheduler = TaskScheduler(
382 |                 worker=worker,
383 |                 concurrency=int(getattr(self._settings, "max_concurrent_requests", 1)),
384 |                 queue_size=int(getattr(self._settings, "task_queue_size", 64)),
385 |                 on_progress=lambda snapshot: self._publish(investigation_id, snapshot),
386 |             )
387 |             await scheduler.run(investigation_id=investigation_id, tasks=plan, tracker=tracker)
388 |             stats = scheduler.stats
389 |             if stats is not None:
390 |                 self._last_scheduler_stats = stats.to_dict()
391 |             if stats is None or stats.tasks_total == 0 or stats.successful > 0:
392 |                 final = "completed"
393 |             await self._set_status(investigation_id, InvestigationStatus(final))
394 |         except asyncio.CancelledError:
395 |             final = "cancelled"
396 |             # Persist the stop, then take the counters from the rows rather than
397 |             # from memory: a task can be persisted just before the coroutine is
398 |             # cancelled, and it must not then be counted as cancelled as well.
399 |             with suppress(Exception):
400 |                 await self._persist_cancellation(investigation_id)
401 |                 await self._reconcile_tracker(investigation_id, tracker)
402 |             raise
403 |         except Exception:
404 |             final = "failed"
405 |             logger.exception("investigation run failed", extra={"investigation_id": investigation_id})
406 |             with suppress(Exception):
407 |                 await self._set_status(investigation_id, InvestigationStatus.FAILED)
408 |         finally:
409 |             snapshot = tracker.finish(final)
410 |             self._publish_done(investigation_id, snapshot)
411 |             self._completed_runs += 1
412 |             async with self._lock:
413 |                 self._runs.pop(investigation_id, None)
414 |             logger.info(
415 |                 "investigation run finished",
416 |                 extra={
417 |                     "investigation_id": investigation_id,
418 |                     "status": final,
419 |                     "tasks": tracker.snapshot().total_tasks,
420 |                     "successful": tracker.snapshot().successful_tasks,
421 |                     "failed": tracker.snapshot().failed_tasks,
422 |                 },
423 |             )
```

## SECTION 3 - Cancellation and progress consistency (highest priority)

### 3.1 The defect as it existed

A worker persists the task row and then returns its outcome; the scheduler records that outcome in the progress tracker after the worker returns. Cancellation delivered inside that interval cancelled the coroutine after the row was committed but before the tracker saw the outcome. The old cancellation path then called `ProgressTracker.cancelled_remaining()`, which assumed that a task the tracker had not seen finish had never run, and counted it as cancelled while the database held it completed. That is exactly one task, which is the difference the reviewer measured (38 completed rows against 4,963 progress cancellations).

The second half of the confusion is vocabulary: `ProgressSnapshot.completed_tasks` is the terminal total, while the database's `completed` status means the task succeeded.

### 3.2 The remediation, as it exists in the code

#### 3.2.1 `ProgressTracker.reconcile()` - `app/engine/progress.py`

```python
# app/engine/progress.py, lines 48-69
48 |     def reconcile(self, counts: Mapping[str, int]) -> ProgressSnapshot:
49 |         """Set every counter from the persisted task rows.
50 | 
51 |         A run that is stopped can be interrupted between persisting a task row
52 |         and recording its outcome here, so at that moment the in-memory counters
53 |         are not authoritative. The persisted rows are: this copies them in, so
54 |         each task contributes to exactly one terminal state and the progress
55 |         numbers equal the database. ``completed_tasks`` stays the terminal total
56 |         (successful + failed + cancelled + interrupted), which is not the same
57 |         thing as the database's ``completed`` status.
58 |         """
59 |         successful = int(counts.get("completed", 0))
60 |         failed = int(counts.get("failed", 0))
61 |         cancelled = int(counts.get("cancelled", 0))
62 |         interrupted = int(counts.get("interrupted", 0))
63 |         self._snapshot.successful_tasks = successful
64 |         self._snapshot.failed_tasks = failed
65 |         self._snapshot.cancelled_tasks = cancelled
66 |         self._snapshot.interrupted_tasks = interrupted
67 |         self._snapshot.completed_tasks = successful + failed + cancelled + interrupted
68 |         self._snapshot.last_update = utcnow()
69 |         return self.snapshot()
```

#### 3.2.2 `ProgressTracker.cancelled_remaining()` - retained, documented as a guess

```python
# app/engine/progress.py, lines 71-84
71 |     def cancelled_remaining(self) -> ProgressSnapshot:
72 |         """Count every task this tracker has not seen finish, as cancelled.
73 | 
74 |         Superseded by :meth:`reconcile` for the cancellation path: this can only
75 |         guess which tasks never ran, and a task that persisted its row just
76 |         before a stop would be counted here as cancelled while the database holds
77 |         it as completed. It is kept for callers that hold no database counts.
78 |         """
79 |         remaining = self._snapshot.total_tasks - self._snapshot.completed_tasks
80 |         if remaining > 0:
81 |             self._snapshot.cancelled_tasks += remaining
82 |             self._snapshot.completed_tasks += remaining
83 |         self._snapshot.last_update = utcnow()
84 |         return self.snapshot()
```

#### 3.2.3 Worker persistence - `app/engine/worker.py`

```python
# app/engine/worker.py, lines 96-110
 96 |     async def _mark_running(self, task: TaskSpec, investigation_id: str) -> None:
 97 |         """Record that this task started, in its own short transaction."""
 98 |         async with self._database.transaction() as session:
 99 |             source = await SourceRepository(session).get_or_create(
100 |                 task.source.name,
101 |                 category=task.source.category,
102 |                 base_url=task.source.base_url or task.source.url_template,
103 |             )
104 |             repository = EngineTaskRepository(session)
105 |             row = await repository.get_or_create(
106 |                 investigation_id=investigation_id,
107 |                 target_id=task.target.id,
108 |                 source_id=source.id,
109 |             )
110 |             await repository.mark_running(row)
```

```python
# app/engine/worker.py, lines 112-150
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
```

#### 3.2.4 Scheduler outcome handling - `app/engine/scheduler.py`

```python
# app/engine/scheduler.py, lines 150-220
150 |         async def consume() -> None:
151 |             while True:
152 |                 task = await queue.get()
153 |                 try:
154 |                     if task is None:
155 |                         return
156 |                     self._emit(tracker.started(task.source.name))
157 |                     try:
158 |                         outcome = await self._worker.execute(task, investigation_id=investigation_id)
159 |                     except asyncio.CancelledError:
160 |                         raise
161 |                     except EngineError as exc:  # pragma: no cover - the worker classifies these
162 |                         outcome = TaskOutcome(
163 |                             task=task,
164 |                             status=TaskStatus.FAILED,
165 |                             state=FindingState.ERROR,
166 |                             error=str(exc),
167 |                         )
168 |                     except Exception as exc:  # noqa: BLE001 - one task must not kill the run
169 |                         logger.exception(
170 |                             "task raised an unexpected error",
171 |                             extra={"investigation_id": investigation_id, "task": task.key},
172 |                         )
173 |                         outcome = TaskOutcome(
174 |                             task=task,
175 |                             status=TaskStatus.FAILED,
176 |                             state=FindingState.ERROR,
177 |                             error=repr(exc),
178 |                         )
179 |                     if self._collect_outcomes:
180 |                         outcomes.append(outcome)
181 |                     if outcome.succeeded:
182 |                         state["successful"] += 1
183 |                     else:
184 |                         state["failed"] += 1
185 |                     self._emit(tracker.finished(outcome))
186 |                 finally:
187 |                     queue.task_done()
188 |                     sample_depth()
189 | 
190 |         producer = asyncio.create_task(produce(), name="trace-producer")
191 |         consumers = [
192 |             asyncio.create_task(consume(), name=f"trace-task-{index}")
193 |             for index in range(consumer_count)
194 |         ]
195 |         jobs = [producer, *consumers]
196 |         try:
197 |             await asyncio.gather(*jobs)
198 |         except asyncio.CancelledError:
199 |             state["cancelled"] = True
200 |             raise
201 |         finally:
202 |             for job in jobs:
203 |                 if not job.done():
204 |                     job.cancel()
205 |             with suppress(asyncio.CancelledError, Exception):
206 |                 await asyncio.gather(*jobs, return_exceptions=True)
207 |             self._stats = SchedulerStats(
208 |                 tasks_total=total,
209 |                 dispatched=state["dispatched"],
210 |                 outcomes=state["successful"] + state["failed"],
211 |                 abandoned=total - (state["successful"] + state["failed"]),
212 |                 max_queue_depth=state["depth"],
213 |                 queue_size=bound,
214 |                 consumers=consumer_count,
215 |                 cancelled=state["cancelled"],
216 |                 successful=state["successful"],
217 |                 failed=state["failed"],
218 |             )
219 |             logger.info("scheduler run finished", extra={"investigation_id": investigation_id, **self._stats.to_dict()})
220 |         return outcomes
```

#### 3.2.5 Manager cancellation - `app/engine/manager.py`

```python
# app/engine/manager.py, lines 346-371
346 |     async def cancel(self, investigation_id: str) -> ProgressSnapshot:
347 |         """Cancel an active run and persist the cancelled state."""
348 |         async with self._lock:
349 |             run = self._runs.get(investigation_id)
350 |         if run is None or run.task is None or run.task.done():
351 |             return await self._persisted_progress(investigation_id)
352 |         run.task.cancel()
353 |         with suppress(asyncio.CancelledError):
354 |             await run.task
355 |         async with self._lock:
356 |             self._runs.pop(investigation_id, None)
357 |         tracker = run.tracker
358 |         snapshot = tracker.snapshot()
359 |         if snapshot.completed_tasks != snapshot.total_tasks:
360 |             # The run stopped without reconciling (it had already finished, or it
361 |             # was cancelled before it started). The persisted rows are the
362 |             # record, so take the numbers from them.
363 |             with suppress(Exception):
364 |                 await self._persist_cancellation(investigation_id)
365 |                 await self._reconcile_tracker(investigation_id, tracker)
366 |         snapshot = tracker.finish("cancelled")
367 |         self._publish_done(investigation_id, snapshot)
368 |         logger.info("investigation run cancelled", extra={"investigation_id": investigation_id})
369 |         return snapshot
370 | 
371 |     # ------------------------------------------------------------------ internals
```

#### 3.2.6 Manager shutdown - `app/engine/manager.py`

```python
# app/engine/manager.py, lines 212-245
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
240 |         logger.info(
241 |             "engine stopped",
242 |             extra={"runs_cancelled": len(runs), "completed_runs": self._completed_runs},
243 |         )
244 | 
245 |     # ------------------------------------------------------------------ queries
```

#### 3.2.7 Reconciliation itself - `app/engine/manager.py`

```python
# app/engine/manager.py, lines 557-563
557 |     async def _reconcile_tracker(
558 |         self, investigation_id: str, tracker: ProgressTracker
559 |     ) -> None:
560 |         """Bring the live counters onto the persisted task rows."""
561 |         async with self._database.transaction() as session:
562 |             counts = await EngineTaskRepository(session).count_by_status(investigation_id)
563 |         tracker.reconcile(counts)
```

#### 3.2.8 Database count aggregation - `app/db/repositories/engine_tasks.py`

```python
# app/db/repositories/engine_tasks.py, lines 101-108
101 |     async def count_by_status(self, investigation_id: str) -> dict[str, int]:
102 |         """Count the investigation's task rows per status."""
103 |         rows = await self._session.execute(
104 |             select(EngineTask.status, func.count())
105 |             .where(EngineTask.investigation_id == investigation_id)
106 |             .group_by(EngineTask.status)
107 |         )
108 |         return {status: int(count) for status, count in rows.all()}
```

#### 3.2.9 SSE publishing after reconciliation - `app/engine/manager.py`

```python
# app/engine/manager.py, lines 497-500
497 |     def _publish_done(self, investigation_id: str, snapshot: ProgressSnapshot) -> None:
498 |         """Send the terminal event, then end the stream."""
499 |         self._bus.publish(investigation_id, {"event": "done", "data": snapshot.to_dict()})
500 |         self._bus.close(investigation_id)
```

### 3.3 Critical questions, traced through the code

| Question | Answer, traced in the code | Where |
|---|---|---|
| A. Can a worker still persist after reconcile() reads the counts? | No on the cancel path. `cancel()` cancels `run.task` and awaits it before any reconcile: the `with suppress(asyncio.CancelledError): await run.task` completes only when `_execute` has finished, and `_execute`'s `finally` gathers the producer and every consumer with `return_exceptions=True`. A consumer cannot still be running when reconcile is called. On the shutdown path the same is true only up to the grace timeout: see question F. | manager.py cancel(), _execute finally, shutdown() |
| B. Can a worker finish between reconciliation and finalisation? | No. After `await run.task` returns, every consumer coroutine has ended; nothing in the run can persist again. `cancel()` then reconciles (if the run did not) and publishes. | manager.py cancel() |
| C. Are pending, running, completed, failed, cancelled and interrupted handled consistently? | Yes for counting: `reconcile()` maps completed/failed/cancelled/interrupted into the four counters and treats the sum as the terminal total; pending and running are not terminal, and the cancellation path first calls `cancel_unfinished()`, which moves pending and running rows to cancelled, so after a stop no row is left non-terminal. | progress.py reconcile(), engine_tasks.py cancel_unfinished() |
| D. Does the tracker always match the database after cancellation? | After the reconcile call it does, by construction: the numbers are read from the rows. Measured at 5,000 / 20,000 / 50,000 combinations, both views agree (section 8). The tracker can be stale only in the window between the last write and the reconcile call, and nothing publishes a terminal snapshot in that window. | section 8 tables, manager.py |
| E. Can reconciliation race with database writes? | It reads inside its own short transaction, and no run coroutine exists at that point, so no engine write can race it. A second process writing the same investigation would not be covered; that is listed as a suspected risk in section 13. | manager.py _reconcile_tracker(), Database.transaction() |
| F. Is reconciliation performed after all relevant worker writes have stopped? | On the cancel path yes (the run task is awaited). On the shutdown path it is guaranteed only if the run finished inside `engine_shutdown_grace_seconds`; `asyncio.wait_for(asyncio.shield(...))` can time out, and then the reconcile reads rows while the run may still be finishing. This is a confirmed limitation, listed in section 13. | manager.py shutdown() |
| G. Are SSE clients notified of the reconciled state? | Yes for the cancel path: `cancel()` calls `_publish_done` with the reconciled snapshot, and `_execute`'s finally also publishes the snapshot it finished with. A subscriber therefore receives the reconciled terminal numbers. A client that disconnects before the publish sees only its last frame, which is normal SSE behaviour, not a defect. | manager.py cancel(), _publish_done(), events.py |
| H. What happens if reconciliation fails? | Both call sites wrap it in `with suppress(Exception)`. A failure leaves the tracker at its last in-memory numbers and the run still finishes; the persisted rows remain correct and `_persisted_progress()` would rebuild the same picture on the next read. The failure is silent in the snapshot but the database is unaffected - a limitation, listed in section 13. | manager.py cancel(), _execute CancelledError branch, shutdown() |

### 3.4 State accounting

| Database task state | Meaning | Terminal? | Progress counter mapping |
|---|---|---|---|
| pending | prepared, never started | No | not counted; moved to cancelled by cancel_unfinished() on a stop |
| running | a worker is executing it | No | not counted; moved to cancelled on a stop |
| completed | request finished, finding written | Yes | successful_tasks |
| failed | error or rate-limited outcome | Yes | failed_tasks |
| cancelled | had not reached a terminal state at the stop | Yes | cancelled_tasks |
| interrupted | was running when the process stopped uncleanly | Yes | interrupted_tasks |

The snapshot's counters relate as: `completed_tasks = successful_tasks + failed_tasks + cancelled_tasks + interrupted_tasks`, and `completed_tasks <= total_tasks`; the difference, when a run is live, is the tasks that are pending or running. `total_tasks` is `len(plan)` for a live run and the row count for a persisted snapshot. No counter is incremented for a task that has no row, and no row is counted twice: `reconcile()` overwrites all four counters from one grouped query, so double counting is impossible by construction after a stop. During a run, `finished()` increments exactly one of the four per outcome.

## SECTION 4 - Cancellation test audit

All Phase 2.1.1R cancellation and status tests live in `tests/test_engine_lifecycle.py`. They drive a real `InvestigationEngine` against a real temporary SQLite database and a real local aiohttp server; nothing is mocked except the server's behaviour. Each test calls `assert_cancelled_accounting()`, which asserts: the planned total, the persisted counts by state, the progress counts by state, terminal sum equal to the plan, the investigation status in the database, and that no `trace-*` asyncio task survives.

```python
# tests/test_engine_lifecycle.py, lines 537-554
537 | async def assert_cancelled_accounting(env: SimpleNamespace, investigation_id: str, snapshot) -> None:
538 |     """One terminal state per task, and the same numbers in progress and rows."""
539 |     rows = await read_tasks(env, investigation_id)
540 |     by_status: dict[str, int] = {}
541 |     for row in rows:
542 |         by_status[row.status] = by_status.get(row.status, 0) + 1
543 | 
544 |     assert sum(by_status.values()) == snapshot.total_tasks
545 |     assert snapshot.status == "cancelled"
546 |     assert snapshot.successful_tasks == by_status.get("completed", 0)
547 |     assert snapshot.failed_tasks == by_status.get("failed", 0)
548 |     assert snapshot.cancelled_tasks == by_status.get("cancelled", 0)
549 |     # completed_tasks is the terminal total, not the database's "completed" status.
550 |     assert snapshot.completed_tasks == snapshot.total_tasks
551 |     assert snapshot.completed_tasks == sum(by_status.values())
552 |     assert await read_status(env, investigation_id) == "cancelled"
553 |     leftovers = [task for task in asyncio.all_tasks() if task.get_name().startswith("trace-")]
554 |     assert leftovers == []
```

| Scenario | Test function | Verifies | Limitation |
|---|---|---|---|
| 1. Before task generation completes | test_cancel_before_task_generation_completes | cancel immediately after submit, with 20 tasks against a 0.4s handler | the exact instant of the cancel is scheduler-dependent; the invariants are what is asserted |
| 2. During dispatch | test_cancel_while_tasks_are_being_dispatched | 40 tasks, queue size 1, cancel after 0.02s | timing-based, so the split varies run to run |
| 3. During worker execution | test_cancel_while_workers_are_executing | 12 tasks, 0.05s handler, cancel after 0.12s, asserts at least one success landed | timing-based |
| 4. Immediately after persistence | test_cancel_immediately_after_a_task_is_persisted | one task, cancel 0.01s after submit: the narrow window itself | which side of the race is taken is not forced; the assertion covers both |
| 5. Partially filled queue | test_cancel_with_a_partially_filled_queue | 16 tasks, queue size 2, cancel after 0.05s | timing-based |
| 6. Multiple consumers | test_cancel_with_multiple_consumers | 24 tasks, concurrency 4 | timing-based |
| 7. Repeated cancellation | test_repeated_cancellation_returns_the_persisted_state | two cancels; the second returns the same persisted state | the second call short-circuits on the inactive run |
| 8. Shutdown during active work | test_shutdown_cancels_active_runs_and_records_them | engine.shutdown() with work in flight; rows end cancelled | does not assert the grace-timeout path |

The four status tests are `test_status_is_completed_when_every_task_succeeds`, `test_status_is_completed_with_partial_results_and_counts_show_the_failures`, `test_status_is_failed_when_every_task_fails` and `test_status_is_cancelled_and_partial_results_stay_readable`.

**Edge cases not covered by the suite** (verified by reading the tests): the shutdown grace timeout expiring while a task is still running; two processes cancelling the same investigation; a reconcile failure injected deliberately; cancellation of an investigation whose plan is empty. These are listed again in sections 13 and 14.

## SECTION 5 - Investigation status semantics

The rule is in `_execute`, and it reads: no tasks, or at least one successful task, means completed; otherwise failed; a stop is cancelled.

```python
# app/engine/manager.py, lines 388-401
388 |             stats = scheduler.stats
389 |             if stats is not None:
390 |                 self._last_scheduler_stats = stats.to_dict()
391 |             if stats is None or stats.tasks_total == 0 or stats.successful > 0:
392 |                 final = "completed"
393 |             await self._set_status(investigation_id, InvestigationStatus(final))
394 |         except asyncio.CancelledError:
395 |             final = "cancelled"
396 |             # Persist the stop, then take the counters from the rows rather than
397 |             # from memory: a task can be persisted just before the coroutine is
398 |             # cancelled, and it must not then be counted as cancelled as well.
399 |             with suppress(Exception):
400 |                 await self._persist_cancellation(investigation_id)
401 |                 await self._reconcile_tracker(investigation_id, tracker)
```

| Situation | Investigation status | Task rows | Partial findings retained? |
|---|---|---|---|
| Every task succeeds | completed | all completed | yes, one finding per task |
| Some succeed, some fail | completed | completed and failed | yes, the successful ones |
| Every task fails | failed | all failed | no findings to retain |
| Zero tasks | completed | none | none |
| Cancelled | cancelled | completed rows plus cancelled rows | yes, the completed ones |
| Some tasks still running | running (live); after a stop, cancelled | running rows moved to cancelled by cancel_unfinished() | yes for what finished |

The API reports the same numbers: `ProgressSnapshot` is returned by submit, cancel, wait and the progress endpoint, and `_persisted_progress()` rebuilds it from the rows for an investigation that is not running. No status value was added in Phase 2.1.1R, no API field changed and no migration was introduced (verified: the Alembic head is unchanged and `git status app/db/schema_head.py` is clean).

## SECTION 6 - Lazy versus materialised benchmark

Script: `scripts/benchmark_planning.py`. Both modes build from the same `build_inputs()` result, produce `TaskSpec(index, target, source)` with the same ordering rule, are timed and traced over the same step (producing every task), and are fingerprinted with the same `digest()`. Each mode runs in its own process, launched by `--all`, because `ru_maxrss` is a process high-water mark.

```python
# scripts/benchmark_planning.py, lines 83-122
 83 | def measure(mode: str, target_count: int, source_count: int) -> dict[str, object]:
 84 |     targets, sources = build_inputs(target_count, source_count)
 85 |     produced: list[TaskSpec] = []
 86 |     baseline_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
 87 | 
 88 |     # Timed and traced region: producing every task and nothing else. The
 89 |     # equivalence digest runs afterwards in both modes, so neither pays for it.
 90 |     tracemalloc.start()
 91 |     started = time.perf_counter()
 92 |     if mode == "materialized":
 93 |         produced = materialize(targets, sources)
 94 |         count = len(produced)
 95 |         peak_bytes = tracemalloc.get_traced_memory()[1]
 96 |     elif mode == "lazy":
 97 |         plan = plan_for(targets, sources)
 98 |         count = sum(1 for _ in plan)
 99 |         peak_bytes = tracemalloc.get_traced_memory()[1]
100 |     else:  # pragma: no cover - argparse restricts the values
101 |         raise SystemExit(f"unknown mode {mode}")
102 |     elapsed = time.perf_counter() - started
103 |     tracemalloc.stop()
104 | 
105 |     fingerprint = digest(produced) if mode == "materialized" else digest(plan)
106 | 
107 |     return {
108 |         "mode": mode,
109 |         "targets": target_count,
110 |         "sources": source_count,
111 |         "total_tasks": count,
112 |         "seconds": round(elapsed, 4),
113 |         "allocation_peak_bytes": peak_bytes,
114 |         "allocation_peak_mib": round(peak_bytes / (1024 * 1024), 3),
115 |         "bytes_per_task": round(peak_bytes / max(count, 1), 2),
116 |         "rss_peak_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2),
117 |         "rss_baseline_mib": round(baseline_rss, 2),
118 |         "sequence_digest": fingerprint,
119 |         "python": platform.python_version(),
120 |         "platform": f"{platform.system()} {platform.release()} ({platform.machine()})",
121 |         "command": " ".join([sys.executable, *sys.argv]),
122 |     }
```

Command: `./.venv/bin/python scripts/benchmark_planning.py --all` (exit code 0). Raw output, including the JSON tail:

```text
mode           targets  sources   tasks   seconds   alloc peak  bytes/task
--------------------------------------------------------------------------
materialized      2000       25   50000    0.0655    4.422 MiB       92.75
lazy              2000       25   50000    0.0679    0.123 MiB        2.58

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
    "seconds": 0.0655,
    "allocation_peak_bytes": 4637260,
    "allocation_peak_mib": 4.422,
    "bytes_per_task": 92.75,
    "rss_peak_mib": 34.19,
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
    "seconds": 0.0679,
    "allocation_peak_bytes": 129240,
    "allocation_peak_mib": 0.123,
    "bytes_per_task": 2.58,
    "rss_peak_mib": 19.8,
    "rss_baseline_mib": 18.76,
    "sequence_digest": "f62ef31e95ea196c6c4696b10eb2b06b99ad7c22de7ad2f38c2703cd99a3045b",
    "python": "3.12.16",
    "platform": "Linux 7.3.4 (x86_64)",
    "command": "/downloads/trace-osint/.venv/bin/python /downloads/trace-osint/scripts/benchmark_planning.py --mode lazy --targets 2000 --sources 25"
  }
]
```

| Property | Value |
|---|---|
| Targets | 2,000 |
| Sources | 25 |
| Total tasks | 50,000 |
| Materialised time / allocation peak | see the table above |
| Lazy time / allocation peak | see the table above |
| Digest comparison | identical task sequence in both modes: True |
| Database work in either mode | none: neither mode opens a session |

**What this benchmark does not prove.** It measures producing 50,000 tasks, not dispatching them, and not persisting them. It says nothing about throughput under concurrency. The materialised figure is the memory of the list while it is alive; the lazy figure is the peak while walking the plan once and discarding each task, which is the engine's access pattern.

## SECTION 7 - Batch RSS benchmark

Script: `scripts/benchmark_batch_rss.py`. One batch size per process, launched by `--all`; each process migrates its own temporary SQLite database (WAL, `synchronous=OFF`), prepares the same 5,000-task plan through the real `InvestigationEngine._prepare_plan`, prints one JSON line and exits. Nothing is dispatched.

```python
# scripts/benchmark_batch_rss.py, lines 70-119
 70 | async def run_case(batch_size: int, workdir: Path) -> dict[str, object]:
 71 |     """Prepare one 5,000-task plan with one batch size, in this process."""
 72 |     database_path = workdir / f"batch-{batch_size}.db"
 73 |     database_url = f"sqlite+aiosqlite:///{database_path}"
 74 |     await upgrade_to_head(database_url)
 75 |     settings = make_settings(database_url, batch_size=batch_size)
 76 |     database = Database(database_url)
 77 |     relax_sqlite(database)
 78 |     manager = build_manager(_transport())
 79 |     engine = InvestigationEngine(
 80 |         settings=settings,
 81 |         database=database,
 82 |         registry=SourceRegistry(sources=make_sources(SOURCES)),
 83 |         request_manager=manager,
 84 |     )
 85 |     baseline_rss = peak_rss_mib()
 86 |     try:
 87 |         await engine.start()
 88 |         async with database.transaction() as session:
 89 |             investigation = await InvestigationRepository(session).create(
 90 |                 [TargetSpec(kind=TargetKind.USERNAME, value=f"user{index}") for index in range(TARGETS)]
 91 |             )
 92 |             investigation_id = investigation.id
 93 | 
 94 |         plan = engine._plan(investigation, engine._registry)
 95 |         tracemalloc.start()
 96 |         started = time.perf_counter()
 97 |         stats = await engine._prepare_plan(investigation_id, plan)
 98 |         elapsed = time.perf_counter() - started
 99 |         allocation_peak = tracemalloc.get_traced_memory()[1]
100 |         tracemalloc.stop()
101 |         peak = peak_rss_mib()
102 | 
103 |         async with database.transaction() as session:
104 |             from app.db.repositories.engine_tasks import EngineTaskRepository
105 | 
106 |             counts = await EngineTaskRepository(session).count_by_status(investigation_id)
107 |         await engine.shutdown()
108 |     finally:
109 |         await manager.aclose()
110 |         await database.dispose()
111 | 
112 |     return {
113 |         "batch_size": batch_size,
114 |         "targets": TARGETS,
115 |         "sources": SOURCES,
116 |         "planned_tasks": stats["planned"],
117 |         "batches": stats["batches"],
118 |         "rows_inserted": stats["rows_inserted"],
119 |         "preparation_seconds": round(elapsed, 4),
```

Command: `./.venv/bin/python scripts/benchmark_batch_rss.py --all` (exit code 0). Raw output for every batch size, including the JSON tail:

```text
 batch  batches    rows  prepare s   alloc peak   rss peak
----------------------------------------------------------
   100       50    5000     0.3896    0.343 MiB  82.61 MiB
   500       10    5000     0.2936     0.96 MiB  83.41 MiB
  2000        3    5000     0.2867    3.322 MiB  88.52 MiB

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
    "preparation_seconds": 0.3896,
    "allocation_peak_bytes": 359475,
    "allocation_peak_mib": 0.343,
    "rss_baseline_mib": 78.18,
    "rss_peak_mib": 82.61,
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
    "preparation_seconds": 0.2936,
    "allocation_peak_bytes": 1006707,
    "allocation_peak_mib": 0.96,
    "rss_baseline_mib": 78.11,
    "rss_peak_mib": 83.41,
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
    "preparation_seconds": 0.2867,
    "allocation_peak_bytes": 3483266,
    "allocation_peak_mib": 3.322,
    "rss_baseline_mib": 78.18,
    "rss_peak_mib": 88.52,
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
```

**RSS versus allocation.** An allocation peak is tracemalloc's high-water mark of Python object allocations during the measured step; it is the number that follows the batch size, because a batch holds its rows in memory before the insert. Peak RSS is `ru_maxrss`, the operating system's high-water mark for the whole process: it includes the interpreter, SQLAlchemy, the SQLite page cache and the ORM identity map, and it can only rise. A small RSS difference between two cases is therefore not evidence that either used no memory, and no such claim is made here.

## SECTION 8 - Real persistence workloads

### 8.A Full lifecycle, real persistence (5,000 and 20,000)

| Tasks | Persistence | Plan | Preparation | Batches | Total run | Plan+prep allocation peak | Rows |
|---|---|---|---|---|---|---|---|
| 5,000 | real | 0.485 s | 0.453 s | 10 | 23.735 s | 1.81 MiB | {'completed': 5000} |
| 20,000 | real | 1.353 s | 1.321 s | 40 | 68.258 s | 2.56 MiB | {'completed': 20000} |
| 50,000 | stubbed | 3.241 s | 3.188 s | 100 | 3.74 s | 4.14 MiB | {'pending': 50000} |

Transport is stubbed (an in-process transport implementing the transport interface); database writes are real; every task is executed by the real worker; database is a temporary SQLite file with WAL and synchronous=OFF.

### 8.B Dispatch-only, stubbed persistence (50,000)

This workload runs the real plan, the real batched preparation, the real queue and the real consumer set, with the per-task write path stubbed. It is **not** a 50,000-task execution benchmark and is never described as one.

| Tasks | Persistence | Plan | Preparation | Total run | Max queue depth | Consumers | Rows |
|---|---|---|---|---|---|---|---|
| 5,000 | stubbed | 0.485 s | 0.453 s | 23.735 s | 64 | 10 | {'completed': 5000} |
| 50,000 | stubbed | 3.241 s | 3.188 s | 3.74 s | 64 | 10 | {'pending': 50000} |

### 8.C Cancellation consistency (5,000 / 20,000 / 50,000)

| Tasks | Run | Rows cancelled | Progress cancelled | Rows completed | Progress successful | Agree |
|---|---|---|---|---|---|---|
| 5,000 | 0.782 s | 4,948 | 4,948 | 52 | 52 | yes |
| 20,000 | 2.234 s | 19,949 | 19,949 | 51 | 51 | yes |
| 50,000 | 5.208 s | 49,949 | 49,949 | 51 | 51 | yes |

Real persistence, real transport stub, cancelled 0.15s after submission, database as above.

## SECTION 9 - Test suite evidence

Command: `./.venv/bin/python -m pytest -q` (exit code 0). Raw output:

```text
........................................................................ [ 37%]
........................................................................ [ 75%]
..............................................                           [100%]
=============================== warnings summary ===============================
.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10
  /downloads/trace-osint/.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10: DeprecationWarning: The opentelemetry._logs module is deprecated since version 1.46.0 and will be removed in a future release. Use opentelemetry.logs instead.
    from opentelemetry._logs import Logger, LoggerProvider, SeverityNumber

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
190 passed, 1 warning in 12.54s
```

Command: `./.venv/bin/python -m pytest tests/test_engine_lifecycle.py -v -k "cancel or status_is"` (exit code 0). Raw output:

```text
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
================= 14 passed, 16 deselected, 1 warning in 1.99s =================
```

Command: `./.venv/bin/python -m pytest tests/test_engine_pinning.py tests/test_engine_network.py tests/test_engine_retry_after.py tests/test_engine_requests.py -q` (exit code 0). Raw output:

```text
....................................................................     [100%]
=============================== warnings summary ===============================
.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10
  /downloads/trace-osint/.venv/lib/python3.12/site-packages/fastapi/telemetry/_api.py:10: DeprecationWarning: The opentelemetry._logs module is deprecated since version 1.46.0 and will be removed in a future release. Use opentelemetry.logs instead.
    from opentelemetry._logs import Logger, LoggerProvider, SeverityNumber

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
68 passed, 1 warning in 2.33s
```

Command: `./.venv/bin/python scripts/import_graph.py` (exit code 0). The script lists every internal import edge, then reports a cycle verdict. Its first line and its verdict lines are quoted here; a cycle was not reported.

```text
44 modules under app/
no import cycles in the application package
request-layer modules importing routers: none
```

Command: `./.venv/bin/python -m pytest --collect-only -q` (exit code 0). Its last line, the collection count:

```text
190 tests collected in 0.14s
```

Every result in this section was produced by the commands above during the generation of this document. No result was copied from an earlier report.

## SECTION 10 - Security regression audit

Phase 2.1.1R changed two files that run inside the engine: `app/engine/progress.py` (a new `reconcile()` method and a docstring change) and `app/engine/manager.py` (reconcile calls on the cancel and shutdown paths). Neither touches the request path, the policy, the resolver, the limiter, the retry policy or the transport.

| Protection | Implementation | Tests |
|---|---|---|
| SSRF allowlist | app/engine/network.py (NetworkPolicy) | tests/test_engine_network.py |
| DNS pinning | app/engine/resolver.py (PinnedResolver) | tests/test_engine_pinning.py |
| DNS rebinding | app/engine/resolver.py + policy | tests/test_engine_pinning.py (RebindingResolver cases) |
| Redirect validation | app/engine/request_manager.py | tests/test_engine_network.py, tests/test_engine_requests.py |
| Retry-After | app/engine/retry.py | tests/test_engine_retry_after.py |
| Rate limiting | app/engine/rate_limiter.py | tests/test_engine_requests.py |
| Timeouts | app/engine/timeout.py | tests/test_engine_requests.py |
| Body size limit | app/engine/request_manager.py (max_bytes) | tests/test_engine_requests.py |
| URL validation | app/engine/network.py | tests/test_engine_network.py |
| HTTP client lifecycle | app/engine/request_manager.py (aclose) | tests/test_engine_lifecycle.py (shutdown tests) |
| Graceful shutdown | app/engine/manager.py shutdown() | tests/test_engine_lifecycle.py |

The security subset was run as its own command in section 9 and passed. This document does not claim more than those tests assert.

## SECTION 11 - Database and transaction behaviour

```python
# app/db/models.py, lines 188-217
188 | class EngineTask(Base, TimestampMixin):
189 |     """Durable state of one (target, source) unit of engine work.
190 | 
191 |     The engine keeps its live counters in memory, but every task it starts and
192 |     every task it finishes is written here, so progress survives a restart and a
193 |     later reader can tell what was actually attempted. The unique constraint is
194 |     what prevents duplicate execution of the same pair inside one investigation.
195 |     """
196 | 
197 |     __tablename__ = "engine_tasks"
198 |     __table_args__ = (
199 |         UniqueConstraint(
200 |             "investigation_id",
201 |             "target_id",
202 |             "source_id",
203 |             name="uq_engine_tasks_investigation_target_source",
204 |         ),
205 |         Index("ix_engine_tasks_investigation_status", "investigation_id", "status"),
206 |     )
207 | 
208 |     id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
209 |     investigation_id: Mapped[str] = mapped_column(
210 |         ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
211 |     )
212 |     target_id: Mapped[int] = mapped_column(
213 |         ForeignKey("targets.id", ondelete="CASCADE"), nullable=False, index=True
214 |     )
215 |     source_id: Mapped[int] = mapped_column(
216 |         ForeignKey("sources.id", ondelete="CASCADE"), nullable=False, index=True
217 |     )
```

```python
# app/db/repositories/engine_tasks.py, lines 119-156
119 |     async def insert_pending(
120 |         self, investigation_id: str, rows: Sequence[dict[str, object]]
121 |     ) -> int:
122 |         """Insert pending task rows in one statement, ignoring duplicates.
123 | 
124 |         This is the batched preparation path: one multi-row insert per batch, no
125 |         ORM object per row, and ``ON CONFLICT DO NOTHING`` against the unique
126 |         constraint on (investigation, target, source), so preparing a plan that
127 |         is already stored adds nothing and re-running is safe.
128 | 
129 |         Returns the number of rows actually created, counted around the insert
130 |         rather than read from the driver's row count, which differs between
131 |         dialects for an ``executemany``.
132 |         """
133 |         if not rows:
134 |             return 0
135 |         bind = self._session.get_bind()
136 |         dialect = bind.dialect.name if bind is not None else "sqlite"
137 |         if dialect == "sqlite":
138 |             statement = sqlite_insert(EngineTask).on_conflict_do_nothing(
139 |                 index_elements=list(UNIQUE_COLUMNS)
140 |             )
141 |         elif dialect == "postgresql":
142 |             statement = pg_insert(EngineTask).on_conflict_do_nothing(
143 |                 index_elements=list(UNIQUE_COLUMNS)
144 |             )
145 |         else:  # pragma: no cover - Settings only allows sqlite and postgresql
146 |             for row in rows:
147 |                 await self.get_or_create(
148 |                     investigation_id=investigation_id,
149 |                     target_id=int(row["target_id"]),  # type: ignore[arg-type]
150 |                     source_id=int(row["source_id"]),  # type: ignore[arg-type]
151 |                 )
152 |             return len(rows)
153 |         before = await self._count(investigation_id)
154 |         await self._session.execute(statement, [dict(row) for row in rows])
155 |         after = await self._count(investigation_id)
156 |         return after - before
```

```python
# app/db/repositories/engine_tasks.py, lines 84-99
84 |     async def cancel_unfinished(self, investigation_id: str) -> int:
85 |         """Mark every task that never reached a terminal state as cancelled."""
86 |         result = await self._session.scalars(
87 |             select(EngineTask).where(
88 |                 EngineTask.investigation_id == investigation_id,
89 |                 EngineTask.status.in_(
90 |                     [TaskStatus.PENDING.value, TaskStatus.RUNNING.value]
91 |                 ),
92 |             )
93 |         )
94 |         rows = result.all()
95 |         for row in rows:
96 |             row.status = TaskStatus.CANCELLED.value
97 |             row.finished_at = utcnow()
98 |         await self._session.flush()
99 |         return len(rows)
```

**Atomicity.** Preparation is not atomic across batches. Each batch is one multi-row insert in its own short transaction; a failure rolls that batch back and leaves the earlier batches committed as pending rows. Nothing dispatches until preparation returns, and re-preparing inserts only the missing rows because the insert is `ON CONFLICT DO NOTHING` against `uq_engine_tasks_investigation_target_source`. Tests: `tests/test_engine_lifecycle.py::test_preparation_writes_the_plan_in_bounded_batches` and `::test_a_failed_preparation_batch_keeps_the_committed_batches`.

## SECTION 12 - Documentation and git changes

Diff summary of Phase 2.1.1R against the last Phase 2.1.1 code commit (`git diff --stat 2fa0e96..HEAD`):

```text
 README.md                                          |   7 +-
 app/engine/manager.py                              |  29 +-
 app/engine/progress.py                             |  33 +-
 docs/architecture.md                               |  20 +
 docs/decisions.md                                  |  59 +++
 docs/engine.md                                     |  93 ++++
 phase211-evidence/01_pytest_full.txt               |  10 +
 phase211-evidence/02_plan_tests.txt                |  25 ++
 phase211-evidence/03_e2e_stress.json               | 448 ++++++++++++++++++
 phase211-evidence/03_e2e_stress_table.txt          |  17 +
 phase211-evidence/04_queue_tests.txt               |  24 +
 phase211-evidence/05_settings.txt                  |   6 +
 phase211-evidence/06_migration.txt                 |   5 +
 phase211-evidence/07_import_graph.txt              | 164 +++++++
 phase211-evidence/08_repo_hygiene.txt              |   2 +
 phase211-evidence/09_git_log.txt                   |  12 +
 phase211-evidence/10_tracked_files.txt             | 239 ++++++++++
 phase211-evidence/11_project_tree.txt              |  88 ++++
 phase211-evidence/12_test_counts.txt               |   4 +
 phase211-evidence/build_p211_markdown.py           | 457 +++++++++++++++++++
 phase211-evidence/build_p211_report.py             | 427 ++++++++++++++++++
 phase211-evidence/rpt211_common.py                 | 226 ++++++++++
 phase211r-evidence/01_pytest_full.txt              |  10 +
 phase211r-evidence/02_cancellation_tests.txt       |  31 ++
 phase211r-evidence/03_cancellation_consistency.txt |   9 +
 phase211r-evidence/03_cancellation_stress.json     | 121 +++++
 phase211r-evidence/04_planning_benchmark.txt       |  44 ++
 phase211r-evidence/05_batch_rss.txt                |  77 ++++
 phase211r-evidence/06_plan_tests.txt               |  25 ++
 phase211r-evidence/07_settings_migration.txt       |   9 +
 phase211r-evidence/08_git_log.txt                  |  14 +
 phase211r-evidence/08_repo_hygiene.txt             |   7 +
 phase211r-evidence/09_project_tree.txt             |  93 ++++
 phase211r-evidence/09_tracked_files.txt            | 278 ++++++++++++
 phase211r-evidence/10_import_graph.txt             | 164 +++++++
 phase211r-evidence/10_test_counts.txt              |   4 +
 phase211r-evidence/MANIFEST.md                     |  27 ++
 phase211r-evidence/build_remediation_report.py     | 498 +++++++++++++++++++++
 .../TRACE_OSINT_Phase2.1.1_Remediation_Report.md   | 234 ++++++++++
 .../TRACE_OSINT_Phase2.1.1_Remediation_Report.pdf  | 200 +++++++++
 reports/TRACE_OSINT_Phase2.1.1_Report.md           | 268 +++++++++++
 reports/TRACE_OSINT_Phase2.1.1_Report.pdf          | 194 ++++++++
 scripts/benchmark_batch_rss.py                     | 192 ++++++++
 scripts/benchmark_planning.py                      | 184 ++++++++
 scripts/cancellation_consistency_table.py          |  48 ++
 scripts/capture_evidence_221.sh                    | 111 +++++
 scripts/capture_evidence_221r.sh                   |  86 ++++
 scripts/engine_e2e_stress.py                       |  46 +-
 scripts/write_evidence_manifest.py                 |  84 ++++
 tests/test_engine_lifecycle.py                     | 200 +++++++++
 50 files changed, 5642 insertions(+), 11 deletions(-)
```

| File | What changed | Commit | Kind |
|---|---|---|---|
| app/engine/progress.py | reconcile() added; cancelled_remaining() documented | 2fc0a3d | runtime |
| app/engine/manager.py | reconcile after a stop on cancel and shutdown | 2fc0a3d | runtime |
| tests/test_engine_lifecycle.py | 8 cancellation + 4 status tests | 2fc0a3d | tests |
| scripts/benchmark_planning.py | new isolated benchmark | 5d102f2 | benchmark |
| scripts/benchmark_batch_rss.py | new per-process benchmark | 8d2fec6 | benchmark |
| scripts/cancellation_consistency_table.py | new comparison of the two views | 8d2fec6 | benchmark |
| scripts/capture_evidence_221r.sh | new evidence harness | 8d2fec6 | evidence |
| scripts/write_evidence_manifest.py | new manifest generator | 8d2fec6 | evidence |
| README.md, docs/engine.md, docs/architecture.md, docs/decisions.md | task states, cancellation accounting, status semantics, benchmark methodology, decisions S and T | 8d2fec6 | documentation |
| reports/*.md, reports/*.pdf | remediation report in two editions | 54eadeb | delivery |

## SECTION 13 - Known limitations

### Confirmed limitations (verified in code or measurement)

- A cancelled run's in-flight task is cancelled rather than drained, so its row may be completed while the run is cancelled. This is the case the remediation made consistent: the counters are read from the rows, so both views agree.
- Preparation is not atomic across batches; a failure leaves a prefix of the plan as pending rows.
- The benchmark and stress databases are temporary SQLite files with WAL and synchronous=OFF, so commit latency does not dominate the measurements.
- The network transport is stubbed in every lifecycle workload; network latency, retries and rate limiting are not part of those durations.
- The 50,000 lifecycle workload is dispatch only, with the per-task persistence stubbed.
- Peak RSS is a process high-water mark and includes the interpreter, SQLAlchemy and the SQLite page cache; it is never used to claim that a case used no memory.
- The public API caps one investigation at 20 targets; the stress sizes are built through the repository.
- A reconcile failure is suppressed, leaving the tracker at its last in-memory numbers while the rows stay correct.

### Suspected risks (not demonstrated either way)

- On shutdown, if `engine_shutdown_grace_seconds` expires, reconciliation can read the rows while a task is still finishing. No test forces this path.
- Two processes cancelling the same investigation at once are not covered by any test; the engine assumes one process owns a run.
- `count_by_status` reads in its own transaction, so a concurrent external writer could change a row between the read and the publish. Nothing in the engine writes at that point.
- The cancellation tests are timing-based; they assert invariants that hold for any split, but they cannot prove the split itself is evenly distributed.

## SECTION 14 - Independent review checklist

| Review item | Evidence location | Verified by repository inspection? | Test coverage | Remaining concern |
|---|---|---|---|---|
| One terminal state per task | section 3.2, 3.4 | Yes: reconcile() overwrites all counters from one query | 8 cancellation tests | none demonstrated |
| No worker write after reconcile | section 3.3 question A | Yes: the run task is awaited first | indirect, through the invariants | shutdown grace timeout |
| Counters equal rows after cancel | section 8.C | Yes, by construction | 12 tests plus the 3-size stress | none demonstrated |
| SSE gets the reconciled snapshot | section 3.2.9 | Yes: _publish_done with the reconciled snapshot | not asserted directly | a disconnected client sees its last frame |
| Investigation status rules | section 5 | Yes: _execute | 4 tests | COMPLETED means the run finished, by design |
| Lazy plan properties | section 2.1 | Yes | tests/test_engine_plan.py | none |
| Batched preparation and idempotency | section 11 | Yes | 2 tests | prefix, not atomic |
| Lazy vs materialised fairness | section 6 | Yes: same inputs, same boundaries, digest match | none (benchmark, not test) | measures production of tasks only |
| RSS isolation per case | section 7 | Yes: one process per case | none (benchmark) | high-water mark semantics |
| Security unchanged | section 10 | Yes: no request-path file touched | security subset run | none |
| No migration introduced | section 5 | Yes: alembic head unchanged | test_migrations.py | none |
| No circular imports | section 9 | Yes: import graph run | import_graph.py | none |

## SECTION 15 - Final factual summary

**1. What was originally defective.** A task persisted as completed could be counted as cancelled when a cancellation landed between the row write and the progress counter update, because the cancellation path inferred the cancelled set instead of reading it.

**2. What code was changed.** `ProgressTracker.reconcile()` was added; the manager persists the stop and then reconciles on the cancel and shutdown paths; `cancelled_remaining()` is retained and documented as a guess. Two files, no schema change, no API change.

**3. What tests were added.** Twelve: eight cancellation scenarios and four investigation-status cases, in `tests/test_engine_lifecycle.py`.

**4. What evidence exists.** `phase211r-evidence/` (15 files with a hashed manifest), the two benchmarks in this document with raw output, the cancellation consistency table at three sizes, and the full-suite run reproduced in section 9.

**5. What remains uncertain.** The shutdown grace-timeout path, concurrent cancellation from two processes, and the distribution of the race in the timing-based tests. Each is named in section 13.

**6. What an external reviewer must inspect manually.** The two changed engine files in full, the twelve tests, the diff in section 12, and the claim that the counters are read from the rows rather than adjusted afterwards. This document does not decide approval.
