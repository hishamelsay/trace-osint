# The asynchronous investigation engine

Phase 2 turns the stored investigation into real work: for every target and
every approved source, the engine performs one bounded HTTP request, records
what happened, and reports progress while it runs. It does not decide whether an
account exists; platform-specific rules arrive with the scanners in a later
phase.

## Modules

| Module | Responsibility |
| --- | --- |
| `app/engine/manager.py` | The run registry: submit, cancel, progress, shutdown. One `asyncio.Task` per investigation. |
| `app/engine/scheduler.py` | A fixed number of consumer coroutines pulling from an `asyncio.Queue`, so task count is bounded. |
| `app/engine/worker.py` | One (target, source) task: request, classify, persist the task row and the finding. |
| `app/engine/request_manager.py` | The only place an outbound request happens: policy, limits, retries, body cap. |
| `app/engine/network.py` | URL and destination safety: scheme, credentials, approved hosts, address ranges, metadata endpoints, redirect hops. |
| `app/engine/concurrency.py` | Global and per-host semaphores with counters, released on every exit path. |
| `app/engine/rate_limiter.py` | Minimum spacing between requests to the same host. |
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
        |  2. HostRateLimiter.acquire        (minimum spacing per host)
        |  3. ConcurrencyController.permit   (global + per-host semaphores)
        |  4. Transport.fetch                (aiohttp; each redirect hop re-checked)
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
| cancelled`. A run cancelled before its tasks start still leaves its pending
rows, which are then marked cancelled, so the record of intent survives.

Creating an investigation never starts it. `POST /run` is the only trigger.

## Concurrency

`max_concurrent_requests` caps all in-flight requests in the process.
`per_host_max_concurrent` caps each host independently; two hosts can each use
their full share while the global cap holds. Permits are released in `finally`
blocks, including on cancellation, and a waiter cancelled while holding the
global permit releases it before the exception propagates.

The scheduler never creates one task per unit of work: it creates
`min(max_concurrent_requests, len(tasks))` consumers and feeds them from a
queue. That bounds live coroutines and makes cancellation a small, known set of
things to stop.

## Rate limiting and retries

`per_host_min_interval_seconds` spaces requests to the same host; a slot is
reserved under a lock and the wait happens outside it.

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
task rows become `cancelled`, the investigation becomes `cancelled`, and
subscribers receive a final event and their stream closes.

Engine shutdown does the same for every active run with
`engine_shutdown_grace_seconds` to drain, then closes the HTTP session.

## Live events

`GET /api/investigations/{id}/events` streams:

* `snapshot` - the current progress as the first event;
* `progress` - one event per task transition, with real counters;
* `heartbeat` - when the run is quiet for `sse_heartbeat_seconds`;
* `done` - the terminal state, after which the stream ends.

Each subscriber has a bounded queue (`sse_queue_size`). A subscriber that cannot
keep up loses its oldest events and the drop is counted; the queue never grows
without limit and a slow client cannot slow the run. `sse_max_subscribers` caps
concurrent streams per investigation.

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
* Progress is per run in memory plus per task in the database. A crash mid-run
  leaves `running` task rows; the next run reuses them, and the investigation
  status must be reset by a later run.
