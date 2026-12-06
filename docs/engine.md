# The asynchronous investigation engine

Phase 2 turns the stored investigation into real work: for every target and
every approved source, the engine performs one bounded HTTP request, records
what happened, and reports progress while it runs. It does not decide whether an
account exists: that decision belongs to the collector layer
(`app/collectors/detection.py`, Phase 3), which the worker calls with the response
it fetched.

## Modules

| Module | Responsibility |
| --- | --- |
| `app/engine/manager.py` | The run registry: submit, cancel, progress, shutdown. One `asyncio.Task` per investigation. |
| `app/engine/scheduler.py` | One producer into a **bounded** queue plus a fixed number of consumer coroutines, so live coroutines and queued work are both bounded. |
| `app/engine/worker.py` | One (target, source) task: request, classify, persist the task row and the finding. |
| `app/engine/request_manager.py` | The only place an outbound request happens: policy, limits, retries, body cap. |
| `app/engine/network.py` | URL and destination safety: scheme, credentials, approved hosts, address ranges, metadata endpoints, redirect hops, and the pinned address set for one hop. |
| `app/engine/resolver.py` | An aiohttp resolver that only answers with the addresses the policy just validated, so the connection cannot resolve the name a second time. |
| `app/engine/concurrency.py` | Global and per-host semaphores with counters, released on every exit path. |
| `app/engine/rate_limiter.py` | Minimum spacing between requests to the same host, plus `Retry-After` deferral enforced independently of that spacing. |
| `app/engine/retry.py` | Which failures are retried, exponential backoff with full jitter, `Retry-After` parsing. |
| `app/engine/timeout.py` | Connect and total timeouts as one typed deadline. |
| `app/engine/progress.py` | Counters derived from real task outcomes. |
| `app/engine/events.py` | Bounded fan-out for Server-Sent Events, with heartbeats and cleanup. |
| `app/engine/models.py` | Value objects: `SourceSpec`, `TaskSpec`, `TaskOutcome`, `ProgressSnapshot`, `FetchResult`. |
| `app/engine/exceptions.py` | Typed failures. |

## Request path

```
POST /api/investigations/{id}/run
        |
        v
InvestigationEngine.submit  -> persists sources + pending engine_tasks rows
        |                       (one short transaction, before any request)
        v
TaskScheduler (N consumers, N = max_concurrent_requests)
        |
        v
SourceWorker.execute
        |  build URL from the approved source
        v
HttpRequestManager.fetch
        |  1. NetworkPolicy.check_url        (scheme, credentials, host registry, port)
        |  2. HostRateLimiter.acquire        (spacing, and any Retry-After deadline)
        |  3. ConcurrencyController.permit   (global + per-host semaphores)
        |  4. Transport.fetch                (aiohttp; each hop resolved, validated, pinned)
        |  5. classify + retry               (transient statuses, backoff, Retry-After)
        v
persist: engine_tasks row + findings row (two short transactions)
        |
        v
ProgressTracker -> EventBus -> GET /api/investigations/{id}/events
```

No database session is open while a request is in flight. Each persistence step
opens its own transaction and closes it immediately.

## Task lifecycle

```
PENDING --submit--> RUNNING --+--> COMPLETED   (at least one task produced an answer)
                              +--> FAILED      (every task failed)
                              +--> CANCELLED   (cancel, or engine shutdown)
```

The persisted `engine_tasks` rows move `pending -> running -> completed | failed
| cancelled`, and `-> interrupted` when startup recovery closes a row a previous
process left behind. A run cancelled before its tasks start still leaves its
pending rows, which are then marked cancelled, so the record of intent survives.

Creating an investigation never starts it. `POST /run` is the only trigger.

## Lazy planning and batched preparation (Phase 2.1.1)

The plan for one investigation is a description, not a collection.
`app/engine/plan.py` holds the targets and the approved sources and produces each
`TaskSpec` when a consumer asks for it:

* iteration is targets in stored order crossed with sources in registry order,
  so the order and the `index` numbering are unchanged;
* a pair is planned only when the source can answer for the target's kind
  (Phase 3.2.2). The collector registry owns the answer, and a source with no
  collector keeps the engine's built-in capability, which is a username probe
  and nothing else. An email address or a phone number is therefore never
  URL-encoded into a request to a platform that could only answer with a
  transport status, and `plan.skipped_pairs` / `plan.unplannable_kinds` say what
  was left out;
* `len(plan)` is the number of tasks that will run, computed without building
  anything, so progress has a real denominator and the scheduler can size its
  consumer set before the first task;
* the plan can be walked more than once - once to prepare the durable rows, once
  to execute - without caching the pairs;
* `plan.batches(size)` yields one list at a time, which is what keeps database
  preparation bounded for a plan of any length.

Preparation writes the plan to the database before the first request, but a
batch at a time: one multi-row insert per short transaction, with
`ON CONFLICT DO NOTHING` against the unique constraint on
(investigation, target, source). Re-preparing an existing plan inserts nothing,
and a batch that fails rolls back alone while the batches already committed stay
valid pending rows. The batch size is `TRACE_TASK_PREPARE_BATCH_SIZE`
(default 500).

Dispatch then runs the plan straight into the scheduler, which takes any
iterable. A 50,000-task investigation therefore never holds 50,000 task objects,
50,000 queue entries or 50,000 outcome objects at once: the queue is bounded, the
consumer set is fixed, and finished tasks are counted rather than accumulated
unless a caller asks for the outcomes.

## Task states, cancellation and progress accounting (Phase 2.1.1 remediation)

One task has one terminal state, and the persisted row is the record of it:

| Database status | Meaning |
| --- | --- |
| `pending` | prepared, never started |
| `running` | a worker is executing it now |
| `completed` | the request finished and produced a finding |
| `failed` | the task ended in an error or rate-limited state |
| `cancelled` | it had not reached a terminal state when the run was stopped |
| `interrupted` | it was running when the process stopped without a clean shutdown |

`ProgressSnapshot.completed_tasks` is the **terminal total** (successful + failed
+ cancelled + interrupted), not the database's `completed` status. The two words
mean different things and the API reports both: `successful_tasks` is the count
of rows in the `completed` status.

Cancellation stops generation immediately: the producer is cancelled, queued
tasks are abandoned, and the tasks that never reached a terminal state are
persisted as `cancelled`. A task that persisted its row just before the coroutine
was cancelled is `completed` in the database, and must not also be counted as
cancelled. The window between the row being written and the outcome reaching the
in-memory counter is real, so the counters are not trusted at that moment: the
manager persists the stop, then calls `ProgressTracker.reconcile()` with the
counts read from the rows. That is why progress and the database agree after a
cancellation, and why `cancelled_remaining()` (which can only guess) is no longer
used on that path.

The same reconciliation runs on shutdown, so an interrupted process records the
same consistent picture.

A reconciliation can fail - the database read is a real query. When it does, the
failure is logged with the investigation id and the tracker is marked
unreconciled (`ProgressTracker.reconciled` is False, with the reason kept). The
progress endpoint then answers from the persisted rows instead of presenting
counters nobody verified, and the terminal event carries the in-memory numbers
with that state recorded. No code path reports that memory and the rows agree
when the read that would prove it failed.

### Investigation status semantics

`COMPLETED` means the run finished, not that every task succeeded. The rule is:
no tasks at all, or at least one successful task, means `COMPLETED`; every task
failing means `FAILED`; a stopped run is `CANCELLED`. Partial results are normal
and are visible in the counts and in the findings: a `COMPLETED` investigation
with `failed_tasks > 0` finished with partial results. Tests pin all four cases
(`test_status_is_completed_when_every_task_succeeds`,
`test_status_is_completed_with_partial_results_and_counts_show_the_failures`,
`test_status_is_failed_when_every_task_fails`,
`test_status_is_cancelled_and_partial_results_stay_readable`).

### Benchmark methodology and its limits

Three harnesses, each measuring one thing:

* `scripts/benchmark_planning.py` compares lazy and materialised planning alone.
  Both modes run in their own process, use identical targets, sources and task
  specifications, and are timed and traced over the same step: producing every
  task. No database, no scheduler, no network. The script prints the sequence
  digest of both modes so a reader can see they produce the same tasks in the
  same order.
* `scripts/benchmark_batch_rss.py` measures batched preparation at batch sizes
  100, 500 and 2,000, one case per fresh process, because `ru_maxrss` is a
  process high-water mark that an earlier case would otherwise inflate.
* `scripts/engine_e2e_stress.py` measures whole lifecycles. Peak RSS is reported
  as an absolute per-process value and never as a claim that a small delta means
  low memory use: it can only rise, and it includes the interpreter, SQLAlchemy
  and the SQLite page cache. Allocation peaks (tracemalloc) are reported
  separately and are the figures that move with the batch size and the plan.

Every workload is reported in one of four categories, and a table says which one
it is measuring:

| Category | What runs | What the numbers mean |
| --- | --- | --- |
| A. full lifecycle, real persistence | real worker, real task rows and findings, loopback transport | what the engine costs end to end with the per-task writes |
| B. dispatch only, stubbed persistence | real scheduler, real queue and consumers, `StubWorker` (no writes) | what bounded dispatch costs; every prepared row stays `pending` |
| C. preparation only | plan plus batched insert of the pending rows, before dispatch | what preparing a plan costs |
| D. cancellation consistency | real persistence, cancelled 0.15 s after submission | whether the counters and the rows agree after a stop |

A category B number is never described as execution: the real worker did not run
and no row reached a terminal state. The stress script writes that distinction
into every result (`workload.real_worker_execute`,
`workload.every_task_terminal`), and it refuses `--no-persist` for any size other
than the 50,000 dispatch-only case.

## Operator identity and the not-asked record (Phase 4)

Two things a run has to be able to answer about itself.

**Who ran it.** An investigation records the operator who asked for it, and the
engine copies that name onto every audit entry it writes for the run: the start,
each check, the cancellation. The audit table has had an actor column since Phase
3, but nothing wrote a person into it until now - every entry said `system`, which
is a claim about the software rather than about who asked. The name is
self-declared, because there is no authentication yet, and it is normalised and
restricted so it cannot imitate the rest of a sentence. When nobody was named the
entry says `unattributed` in the actor column and in its own words; a log that
said `system` would be inventing an actor, and a NULL would invite a later guess.

**What it did not ask.** A source that cannot answer for a target kind never
receives the value (see the plan's kind support). That leaves a reader with an
empty result and no way to tell "not asked" from "asked and found nothing". The
run's start entry therefore names the targets no approved source can check and
counts the pairs the plan left out, and the progress snapshot carries the same two
numbers. A target that was never sent is not a failed check: it never enters the
failed or cancelled counters, and no probe entry is written for it.

The durable record is the audit entry. Progress reads it back for a finished run,
so the numbers survive the process that produced them.

## Concurrency

`max_concurrent_requests` caps all in-flight requests in the process.
`per_host_max_concurrent` caps each host independently; two hosts can each use
their full share while the global cap holds. Permits are released in `finally`
blocks, including on cancellation, and a waiter cancelled while holding the
global permit releases it before the exception propagates.

The scheduler never creates one task per unit of work. One producer walks the
task list and pushes into a queue bounded by `task_queue_size`, and a fixed set
of `min(max_concurrent_requests, len(tasks))` consumers pulls from it. A large
investigation therefore applies back-pressure to the producer instead of
allocating one queue entry per target and source before anything runs.

Measured at 5000 synthetic tasks with a queue of 16 and 8 consumers: 8 consumer
coroutines, maximum queue depth 16 (the bound), 0.52 MiB peak traced memory. At
200 real requests through a local server with a global limit of 8, the server saw
at most 8 requests in flight and the queue never exceeded its bound. Both numbers
are reproduced by `scripts/engine_stress.py`.

## DNS pinning

A policy check that only validates a *lookup* leaves a time-of-check gap: the
HTTP client resolves the name again when it opens the socket, and a name that
answers publicly for the check and privately for the connection defeats the
policy. The transport closes that gap:

1. the policy resolves the host and checks **every** address in the answer;
2. the request path pins exactly that set on `PinnedResolver` for the duration
   of the hop, in a `ContextVar` so concurrent requests cannot see each other's
   answer;
3. the connector is built with that resolver and `use_dns_cache=False`, so a new
   connection can only be opened to a pinned address, and a host that was never
   pinned is refused outright;
4. the peer address of the established connection is read back and compared
   with the pinned set before the response is used;
5. every redirect hop repeats steps 1 to 4.

The URL keeps the original host name, so the `Host` header, TLS SNI and
certificate verification are unchanged; only the address lookup is replaced.
Loopback remains refused unless the policy was built with `allow_loopback=True`,
which only the injected test helper does.

A pooled connection is not a bypass: it was opened to a pinned address, and the
peer check runs on every response that uses it.

## Rate limiting and retries

`per_host_min_interval_seconds` spaces requests to the same host; a slot is
reserved under a lock and the wait happens outside it.

A `Retry-After` is a deadline for the **host**, not a pause for the one task that
received it. It is enforced independently of the configured spacing, including
when that spacing is zero, and on a monotonic clock so a wall-clock change cannot
shorten it. A task waiting for a deadline re-checks it after waking, so a newer
deferral that arrives mid-wait is still honoured; a task cancelled while waiting
has taken no reservation, so the deadline still applies to everyone else.

Only temporary failures are retried: the statuses in `retry_statuses` (429, 500,
502, 503, 504 by default) and network failures that produced no response. A
permanent client error is returned on the first attempt. Backoff is exponential
with full jitter, capped by `retry_max_backoff_seconds`. A valid `Retry-After`
overrides the computed delay; a value above 300 seconds ends the retries instead
of blocking a worker, and a 429 also pushes the host's next rate-limit slot
forward. Cancellation is never retried.

## Timeouts and body limits

`connect_timeout_seconds` and `request_timeout_seconds` are applied by the
aiohttp transport and by the manager's own deadline. The body is read in chunks
with a hard ceiling of `max_response_bytes`; exceeding it raises
`ResponseTooLarge` and the response is discarded.

## Cancellation and shutdown

`POST /cancel` cancels the run's single task. The scheduler's consumers are
cancelled, the in-flight request is aborted, permits are released, unfinished
task rows become `cancelled`, the investigation becomes `cancelled`, the counters
are reconciled from the rows, and subscribers receive exactly one terminal event
before their stream closes.

Engine shutdown follows an explicit policy (decision U). It refuses new work,
cancels every run once, and waits for all of them against **one shared deadline**
of `engine_shutdown_grace_seconds`, so shutdown is bounded by two windows at most
and not by the number of active investigations:

| Run state after the window | What shutdown does |
| --- | --- |
| stopped | persists the cancellation, reconciles from the rows, publishes one `done`, drops the run from the registry |
| still alive | cancels it again and waits a second window |
| alive after both | leaves it running and registered, logs an error, reconciles nothing, keeps its stream and the transport open |

The transport is closed only when no run is left alive, and only once. A run that
survives both windows is not repaired behind its own back: its investigation stays
`running` and its rows stay unfinished, so the next start's recovery closes them
as `interrupted`. That is a deliberate choice of an honest unfinished state over a
fabricated consistent one.

A shutdown that leaves a run alive is therefore **not final**. Two things follow
from that, and both are tested:

* the run that survives keeps its registry entry, so if it finishes later it
  records its own ending, publishes its own terminal event, leaves the registry,
  and closes the HTTP manager, because it is the last thing using it;
* a second `shutdown()` call retries the cleanup instead of returning early. The
  engine marks itself fully shut down only when nothing is left alive, so the
  partially shut down state cannot become permanent.

A run that had already finished before shutdown started is not touched: its own
bookkeeping is the record of how it ended, and shutdown never relabels a
completed investigation as cancelled.

Shutdown is serialised: concurrent calls run the policy one after the other under
one guard, so the transport is closed once. The flag and the registry snapshot are
taken under the same lock a submit holds while it registers a run, so a submit
that is still preparing its plan when shutdown starts either registers first and
is cancelled by that shutdown, or raises `EngineShutdown`. It cannot register a
run after shutdown has taken its snapshot.

Tests: `tests/test_engine_shutdown.py` covers a run that stops inside the window,
a run that ignores it, a task committed before the shutdown cancellation, a
cancellation inside a transaction, a worker cancelled before its write, two active
investigations, the absence of writes after shutdown returns, and the transport
closing only after every engine task has stopped.

## Startup recovery

A process that stops mid-run leaves an investigation marked `running` and task
rows marked `running` or `pending`, and nothing in the database will ever finish
them. After the schema revision has been verified, `InvestigationEngine.start`
closes them out:

* each unfinished task row becomes `interrupted` with a reason that names the
  recovery and the schema revision;
* the investigation becomes `failed`, so it is no longer reported as running;
* completed task rows and every finding are left exactly as they were;
* nothing is re-run, so completed work is never repeated and no finding is
  duplicated;
* the pass is idempotent: it selects only rows that are still `running` or
  `pending`, so a second startup changes nothing;
* each action is logged as a structured warning, and the summary is logged as
  `startup recovery finished` with the counts.

Recovery is only attempted when the caller supplies the verified schema revision.
The application passes `app.state.schema_revision`, which the lifespan sets after
`verify_schema` succeeds; a caller that passes nothing gets a warning and no
recovery, never an unguarded repair through an unexpected schema.

`interrupted` rows are reported in progress as `interrupted_tasks`, and they
count as completed (they are terminal) without being counted as successful.

## Live events

`GET /api/investigations/{id}/events` streams:

* `snapshot` - the current progress as the first event;
* `progress` - one event per task transition, with real counters;
* `heartbeat` - when the run is quiet for `sse_heartbeat_seconds`;
* `done` - the terminal state, after which the stream ends. Exactly one `done`
is published per run (decision V): the run records that it went out, so the
caller that cancels and the run's own `finally` cannot both send one, and shutdown
sends one for every run it stops.

Each subscriber has a bounded queue (`sse_queue_size`). A subscriber that cannot
keep up loses its oldest events and the drop is counted; the queue never grows
without limit and a slow client cannot slow the run. `sse_max_subscribers` caps
concurrent streams per investigation.

The ending does not depend on the `done` event reaching the queue. `close()` offers
the sentinel when there is room and never evicts an event for it; the stream also
returns when the subscription is closed and its queue is empty, so a full queue can
never swallow the events already in it, including the terminal one. Publishing the
terminal event is best effort - a fan-out that raises is logged and the stream is
closed anyway - while the run's own bookkeeping is not. `EventBus.stats()` reports
`published`, `dropped` (queue overflow, summed over subscribers) and `unrouted`
(events published with no subscriber).

## Error handling

| Situation | Task status | Finding state |
| --- | --- | --- |
| 2xx | completed | `UNKNOWN` (page loaded; existence unproven) |
| 404 | completed | `UNKNOWN` (never `NOT_FOUND` - see decision K) |
| 429 after retries | failed | `RATE_LIMITED` |
| 5xx after retries | failed | `ERROR` |
| timeout, connection failure | failed | `ERROR` |
| blocked destination, oversized body, redirect loop | failed | `ERROR` |

A transport failure is never reported as a negative finding about the target.

### Findings of a failed task

A task that fails still records what happened, and that record is an **error
finding**, not a result about the target. Four things are kept apart:

| Notion | What it means | Where it appears |
| --- | --- | --- |
| successful finding | the check reached the source and produced a state | task row `completed`, finding state `UNKNOWN` in this phase |
| error finding | the check did not reach an answer (timeout, refusal, 5xx, rate limit) | task row `failed`, finding state `ERROR` or `RATE_LIMITED` |
| finding usable for analysis | a state a later phase may interpret (`FOUND`, `NOT_FOUND`, or `UNKNOWN` with its evidence) | `is_definitive_finding`, `is_infrastructure_failure` |
| absence of a successful result | no row with a usable state for that target and source | `successful_tasks == 0`, investigation `FAILED` |

Error findings are stored, not suppressed: the row is the evidence that the check
was attempted, it carries the reason, and a reader can tell "the source failed"
from "we never looked". An investigation whose every task failed keeps its
`ERROR` findings, reports `successful_tasks == 0`, and is `FAILED` - which is a
statement about the run, not about the targets. Tests:
`test_partial_findings_survive_a_failing_task`,
`test_status_is_failed_when_every_task_fails`,
`test_all_tasks_failed_leaves_error_findings_and_no_successful_result`.

## Known limitations

* The event bus is in process. Two uvicorn workers do not share it, so a
  subscriber sees only the runs executed by the worker it is connected to. The
  engine is specified for a single worker in this phase.
* SQLite allows one writer at a time. Persistence steps are short, but a
  multi-process deployment needs PostgreSQL.
* A task is one request. Pagination, multi-step platform flows and
  authentication are later-phase work.
* The engine has no built-in list of sources: a source becomes contactable only
  when an operator registers it with a base URL. That is deliberate - it is what
  keeps this phase free of external scanning.
* Progress is per run in memory plus per task in the database. A crash mid-run is
  closed out at the next startup as described above: unfinished rows become
  `interrupted` and the investigation becomes `failed`. The run is not resumed,
  and there is no partial re-plan: a later run starts from the stored plan.
* Startup recovery repairs bookkeeping only. A crash between writing a finding
  and writing its task row cannot be reconstructed from the engine's own record;
  the finding that exists is kept as written.
