# Decisions carried into later phases

These were set by the reviewer after the Phase 0 report and are binding for
the rest of the project. Each is written as a rule with the place it will be
enforced.

## A. Platform verification uses known-existing and known-nonexistent cases

Every platform definition added in Phase 3 must record, with a probe date, the
response for a username known to exist and for one that cannot exist. A
platform may only report `FOUND` or `NOT_FOUND` from an HTTP status code when
that pair of observations supports it. Phase 0 measured the failure mode: on
several platforms a non-existent username returns `200`, and on others an
existing one returns `403`.

## B. Offline phone metadata is never presented as live verification

`phonenumbers` data is allocation reference data. The API and every report must
label it as offline metadata and must never call it a real-time carrier or
location check. Enforced in code by
`app.core.identifiers.describe_number`, which returns a `disclaimer` field that
callers are required to display.

## C. Confidence describes evidence quality, not identity

A confidence value describes how complete and reliable the evidence for one
finding is. It is never the probability that two accounts belong to the same
individual. The constant `app.core.states.CONFIDENCE_SEMANTICS` carries this
text and is used as the field description in the API schema.

## D. Public-source access policies and rate limits are respected

Phase 2 implements the limits as configuration: `TRACE_MAX_CONCURRENT_REQUESTS`
(default 10), `TRACE_PER_HOST_MAX_CONCURRENT` (default 2), request timeouts and
a bounded retry policy with backoff. `robots.txt` handling is part of the
per-platform access policy in Phase 3.

## E. No unauthorised discovery or bypass techniques

No authentication bypass, CAPTCHA circumvention, private-account discovery or
leaked-database search is implemented anywhere in the project. Requests that
would require any of those produce `UNKNOWN`, not a guessed result.

## F. Configuration belongs to the application instance (Phase 1.1)

Request handling must never read the process-wide settings cache. An
application built with `create_app(settings)` stores that object on
`app.state.settings`, dependencies hand it to the handler, and settings-dependent
validation receives it as an argument. The rule exists because the Phase 1 code
read the global cache inside a Pydantic validator and in the settings
dependency: an application created with `max_targets_per_investigation=2` still
enforced 5, and a phone number was always parsed with the process default
region. Enforced by `app/api/deps.get_app_settings`, `app/api/validation.py` and
`tests/test_settings_isolation.py`, which replaces the global loader with a
function that raises and still exercises every endpoint.

## G. A response is only sent after the transaction commits (Phase 1.1)

The session dependency is declared `scope="function"`, so its teardown - and the
commit inside it - runs before the response is written. With the default request
scope a failing commit happened after the client already had its 201, which is a
false claim about what was stored. Enforced by `app/api/deps.get_session` and
`tests/test_transactions.py`, which simulates a failing commit and asserts a 500
with nothing stored.

## H. Schema changes go through Alembic, never through a dropped database
(Phase 1.1)

The schema is versioned with Alembic on the async engine, with batch mode for
SQLite. No migration and no script deletes a database file or a row; an existing
database is adopted with `alembic stamp` and upgraded in place. The migrated
schema is compared against the ORM metadata on every test run so the two cannot
drift. Enforced by `migrations/`, `alembic.ini` and `tests/test_migrations.py`.

## I. Alembic owns the schema; startup only verifies it

The application never creates, migrates or stamps the schema. The lifespan reads
the recorded revision and refuses to start unless it is the head this code ships,
naming the state, the current and expected revisions, and the command that fixes
it. A refused startup writes nothing.

Why: two entry points to the schema is how a database ends up with tables but no
`alembic_version` row, after which `alembic upgrade head` fails on tables that
already exist. Verification is a read; repair is a deliberate command run by a
person. Enforced in `app/db/schema_guard.py`, pinned by
`tests/test_schema_lifecycle.py`, and the head it compares against is generated
into `app/db/schema_head.py` so the runtime needs no Alembic import.


## Decision J - outbound requests are allowlisted, and loopback is test-only

The engine never fetches a URL a caller supplies. A URL is requestable only when
its host belongs to a registered source, and its destination is then checked
address by address: loopback, private, link-local, reserved and multicast ranges
are refused, cloud metadata endpoints are refused, and every redirect hop is
re-checked before it is followed. Non-standard ports are refused as well.

Loopback can be permitted only by a `NetworkPolicy` built with
`allow_loopback=True`, and the production factory never builds one. Tests inject
their own policy, which is the single place the exception exists. The alternative
- a global switch or an environment variable - would make the exception
reachable from configuration, which is exactly what an SSRF defence must not do.

## Decision K - a bare HTTP status never becomes NOT_FOUND

`classify_transport_status` maps 404 to `UNKNOWN`, as it has since Phase 1. Phase
0 evidence showed that platforms answer 200 for accounts that cannot exist and
404 for pages behind a login. A transport observation therefore records that the
check happened, and only a platform rule (later phase) may say "absent". Phase 2
keeps that rule in the engine: a failure is a failure, and an ambiguity stays an
ambiguity.

## Decision L - the plan is persisted before the first request

`POST /run` writes the source rows and one `pending` row per (target, source)
before the run task is created. Two reasons: a run cancelled immediately still
records what it intended to do, and the per-task path becomes a plain lookup, so
the tasks never race each other on a shared insert. The `sources` lookup keeps a
savepoint-based retry for the same reason.

## Decision M - the event bus is in process, and that is documented

Server-Sent Events are served from an in-memory bus. Subscribers get bounded
queues, heartbeats and cleanup, but a second uvicorn worker would not share the
bus. The engine is therefore specified for a single worker, the limitation is
stated in `docs/engine.md`, in the API documentation and in the Phase 2 report,
and a shared broker is the documented upgrade path rather than an implied
capability.

## Decision N - the connection is pinned to the validated address

Decision J checks the addresses a name resolves to. That check alone leaves a
time-of-check gap, because the HTTP client resolves the name again when it opens
the socket. Phase 2.1 closes the gap rather than describing it: the request path
pins the validated addresses on a `PinnedResolver` for the duration of the hop,
the connector uses that resolver with `use_dns_cache=False`, an unpinned host is
refused outright, and the peer address of the established connection is compared
with the pinned set before the response is used.

The alternative considered was connecting to the IP literal and setting the
`Host` header by hand. It was rejected because it also breaks TLS SNI and
certificate verification, which have to keep naming the original host. Pinning
inside the resolver keeps the URL, the `Host` header and SNI exactly as they were
and changes only the address lookup.

The claim this supports is deliberately narrow, and the code and the report use
the same words: the socket is opened to an address the policy checked. It is not
a claim that a name is safe to resolve.

## Decision O - Retry-After is a host deadline, not a task pause

A 429 with `Retry-After` used to defer the host's next rate-limit slot, which did
nothing when `per_host_min_interval_seconds` was zero: `acquire` returned
immediately and a concurrent task could send the next request while the host was
asking for quiet. The deferral is now a separate per-host deadline, enforced
whatever the configured spacing, on a monotonic clock, with the later of two
deferrals winning.

Waiting happens outside the lock and the deadline is re-read after every wake, so
a task that is already waiting still honours a newer deferral. A slot is reserved
only on the way out of `acquire`, so a cancelled waiter leaves no reservation and
cannot shorten or extend the deadline for anyone else.

## Decision P - dispatch is bounded at both ends

The scheduler previously created an unbounded queue and filled it before starting
any consumer, which is one queue entry per (target, source) pair before the first
request. It now has one producer and a fixed consumer set feeding from a queue
bounded by `task_queue_size` (default 64). The producer waits when the queue is
full, so memory and queue depth do not grow with the size of the investigation,
and the number of coroutines is fixed before the first request.

The queue bounds what is *waiting*; the concurrency controller still bounds what
is *running*. Keeping those two separate is why the queue depth and the request
limits cannot contradict each other. Every task ends with exactly one outcome or
is counted once as abandoned, and the two counts always sum to the task count;
`SchedulerStats` records the numbers, which is what the stress evidence prints.

## Decision Q - interrupted is its own terminal state

A crash leaves rows marked `running` or `pending`. Startup recovery closes them as
`interrupted` rather than `failed` or `cancelled`, because the three mean different
things: `failed` says the source or the network failed, `cancelled` says someone
asked to stop, and `interrupted` says the engine never got an answer because the
process stopped. Collapsing them would misreport why a task has no result.

Recovery runs only after the schema revision is verified, because repairing rows
through a schema this code does not expect could write a state nobody can read
back. It touches bookkeeping only: completed rows and findings are left alone, no
task is re-run, and the pass is idempotent, so a second startup finds nothing to
do. The run is not resumed; a later run starts from the stored plan.

## Decision R - the task plan is a description, not a collection (Phase 2.1.1)

**Context.** Phase 2.1 bounded the queue and the consumer set, but the engine
still built a list of every (target, source) pair before dispatching, and wrote
those pairs to the database inside one transaction. At 50,000 combinations the
list alone is several megabytes of Python objects, and the write is a single
long transaction that either succeeds entirely or fails entirely.

**Decision.** The plan is a `TaskPlan`: it holds the two small inputs and yields
each `TaskSpec` on demand, with the order, the index numbering and the total
count the list had. Preparation writes the plan in bounded batches, each in its
own short transaction, using a multi-row insert that ignores duplicates against
the unique constraint. The scheduler takes any iterable and counts outcomes
instead of keeping them.

**Consequences.** Memory no longer grows with the size of the plan: the measured
peak during planning and preparation of 50,000 tasks is about 4 MiB, and the
dispatch adds about 2.5 MiB of resident memory. A failed preparation batch leaves
the earlier batches committed, so the durable plan is a prefix rather than
nothing, and re-running preparation is safe. The trade-off is that a partially
prepared plan exists in the database while preparation is still running; nothing
dispatches until preparation has finished.

## Decision S - after a stop, the counters come from the rows (Phase 2.1.1 remediation)

**Context.** The reviewer saw a one-task discrepancy between the database and the
progress snapshot after a cancellation. The cause was a window, not a drifting
counter: the worker persists the task row, then returns the outcome, and the
scheduler records it in the progress tracker afterwards. A cancellation delivered
inside that window cancelled the coroutine after the row was committed but before
the tracker saw the outcome, and `cancelled_remaining()` then counted that task as
cancelled because the tracker had not seen it finish.

**Decision.** On the cancellation path and on shutdown, the manager persists the
stop and then calls `ProgressTracker.reconcile()` with the counts read from the
task rows. `cancelled_remaining()` stays for callers that hold no database
counts, documented as a guess and no longer used here.

**Consequences.** Progress and the database agree exactly after a stop, and each
task contributes to exactly one terminal state. The cost is one grouped count
query per stop, and the progress snapshot for a cancelled run is a projection of
the rows rather than an independent tally. No counter is reset to hide a
difference: the difference is resolved where it is created.

## Decision T - COMPLETED means the run finished (Phase 2.1.1 remediation)

**Context.** The reviewer asked whether `COMPLETED` should require every task to
succeed. The existing rule was: no tasks, or at least one successful task, means
`COMPLETED`; every task failing means `FAILED`.

**Decision.** Keep the rule and document it. `COMPLETED` describes the execution
of the investigation, not the outcome of every task. The task-level counts and the
findings carry the detail, so a `COMPLETED` investigation with failures is a run
that finished with partial results.

**Consequences.** No API change, no new status value, no migration. The meaning is
pinned by four tests, and the report states it explicitly.


## Decision U - shutdown is bounded, and a run that will not stop is left alone (Phase 2.1.1R)

**Context.** The review found the shutdown path reconciling runs it had not
actually stopped. `shutdown()` cancelled every run, waited `wait_for(shield(task))`
per run, then persisted the stop and reconciled the counters for every run
regardless of whether the wait had succeeded. Three things followed from that:
a worker whose run survived the timeout could still commit a task row *after* the
counters had been read from the rows, the bus was closed under a run that was
still publishing, and the HTTP manager was closed under a worker that was still
using it. The grace was also applied per run, so N active investigations could
each add the full window to shutdown.

**Decision.**

* one shared deadline for the whole shutdown, so it is bounded by two windows at
  most rather than by the number of runs;
* a run that stopped is persisted as cancelled, its counters are read from the
  rows, it gets its terminal event, and it leaves the registry;
* a run that is still alive after a second cancellation and a second window is
  **left running and registered**. Nothing is reconciled for it, its stream is
  not closed, and no counters are published, because a worker may still be
  writing. The case is logged as an error with the investigation id;
* the HTTP manager is closed only when no run is left alive, and only once;
* repeated shutdown is a no-op once a shutdown has completed.

**Consequences.** In the normal path no write can land after a final
reconciliation. In the abnormal path the engine reports a run it could not stop
instead of inventing a consistent picture: the investigation stays `running` and
its rows stay unfinished, so the next start's recovery closes them as
`interrupted`. Shutdown takes at most twice the grace window, whatever the number
of active runs.

## Decision V - one terminal event per run (Phase 2.1.1R)

**Context.** A terminal `done` event could be published twice for the same run:
once from the run's own `finally` and once from the caller that cancelled it.
Subscribers only ever saw one because closing the bus detaches them, so the
second publish was invisible rather than absent - and a test could not tell the
difference. In the other direction, a run stopped by shutdown that had never
started, or that was still alive, published no terminal event at all.

**Decision.** The run object records that its terminal event has gone out, and
`_publish_done` does nothing afterwards. Shutdown publishes the terminal event
for every run it stops, before closing that run's stream.

**Consequences.** Exactly one `done` reaches subscribers per run, whether the run
completed, failed, was cancelled or was stopped by shutdown. A test can assert
the sequence `snapshot, progress..., done` and mean it.

### Amendment - the stream always ends, and the terminal event is best effort (Phase 2.1.1R adversarial audit)

Two gaps remained behind that guarantee. A fan-out that raised while publishing
`done` skipped the rest of the run's `finally`: the run stayed registered, the
counter did not move, and the transport was never released. And the close sentinel
was enqueued by evicting whatever the queue held, so a subscriber with a one-slot
queue whose last event was `done` lost the terminal event to make room for the
sentinel - the stream ended, without saying how.

The ending is now independent of the event: `_publish_done` publishes in a
`try/except` and closes the bus in a `finally`, and the run's bookkeeping
(settled, counter, registry, transport release) is in a nested `finally` that no
publish can skip. `Subscription.close()` no longer evicts anything: the sentinel
is offered when there is room, and `stream()` also returns when the subscription
is closed and its queue is empty. A full queue can therefore never cost a
subscriber the events already in it. An event published with no subscriber is
counted as `unrouted` in `EventBus.stats()`, so the counters account for every
event the bus accepted.

### Amendment - a partial shutdown is not final (Phase 2.1.1R verification)

The first version of this policy marked the engine fully shut down even when a run
was still alive, and it skipped the transport close in that case. Two gaps
followed: a run that finished later left the HTTP manager open for the life of the
process, and a second `shutdown()` returned immediately, so the cleanup could
never be retried.

The rule now is that `_shutdown_complete` is set only when no run is left. The run
that was left alive closes the transport itself when it ends (it is the last user
of it), a second `shutdown()` retries the wait and the close, and a run that had
already finished is never relabelled as cancelled by a shutdown that captured it.

### Amendment - shutdown is serialised, and registration is atomic with it (Phase 2.1.1R adversarial audit)

Two concurrent callers - the application lifespan and an operator, or two tests -
could both pass the `_shutdown_complete` check before either set it, and both walk
the registry and close the transport. The transport close is the visible symptom:
the HTTP manager was closed twice. A submit could also pass its
`_shutting_down` check just before shutdown set the flag, finish preparing its
plan afterwards, and register a run on an engine that had already closed the
transport and marked itself shut down; no later shutdown would ever cancel it.

The policy now runs under `_shutdown_guard`, so a second call waits for the first
and then finds the work done, and `_stop_all_runs` takes `_shutting_down` and its
registry snapshot under `_lock` - the same lock a submit holds from its own
re-check through registration and task creation. A submit therefore either
registers before the snapshot (and is cancelled by that shutdown) or sees the flag
under the lock and raises `EngineShutdown`. Nothing is registered afterwards.

## Decision W - who a run belongs to, and what it must admit it did not do (Phase 4)

An audit row that cannot name an actor answers half a question. The log had an
actor column and no way to fill it, so every entry said `system`. The
investigation now carries an operator, self-declared, and every entry written for
it carries the same name.

Two rules follow from taking that seriously. The name is normalised and limited
to letters, digits, space and `. _ @ + -`, because it appears inside audit
sentences and a name that could carry a line break or a semicolon could write the
rest of the sentence itself. And when nobody was named, the record says
`unattributed` rather than `system` or NULL: the first is a false claim about who
acted, the second is missing data that invites a later guess. "Unattributed" is
the true statement.

The same standard applies to the plan. A target kind no approved source can check
is never sent anywhere, which is right, but it left a finished investigation
looking like a run that found nothing. The run entry now lists those targets and
the count of pairs the plan left out, and says in words that they were not asked.
They are not failures and are never counted as such.

## Decision X - a pinned shape is worth nothing until it names an account (wave 2)

Criterion 2 asked for a shape that can be pinned, and the wave-2 script checked
three things: that the pair distinguishes, that the absent body is a JSON shape
with leaf paths, and that a bogus route answers something else. It never checked
the sentence the criterion rests on, that the existing record names the handle
that was asked about. A pinned error shape with no account behind it proves only
that a platform has a JSON error body.

The check is now part of the tier: `identifier_check` reads the full existing
body, resolves the identifier the probe asked about (from the query parameter or
the path segment the URL carries it in), and requires a leaf of the recorded body
to equal it. The comparison covers numbers, because a platform keyed by an id
answers with the id as a number. An unanswered question is not a pass: a platform
with no captured body is excluded rather than admitted on the snippet.

The evidence had to be re-captured to ask the question honestly. The bodies in
`candidates.json` stop at 2000 bytes, and for huggingface the field that names the
account sits past that point, so the snippet made a correct platform look like it
named nobody. `existing-bodies.json` records one fresh capture per tier-A platform,
the same URL the original probe used. Re-derived on that evidence, no platform
moved: all nineteen tier-A candidates name the identifier they were probed with.
Two paths in the earlier draft artifact were wrong and are corrected by the
recorded bodies: gitee names the handle at `$.login` (its `$.remark` is empty),
and huggingface names it at `$.user`.

## Decision Y - the row says where a platform lives, the catalog says how to ask

`_load_registry` built the request URL from the stored source's base URL, so every
check went to the API root with `?q=<handle>`. No platform answers that with an
account record, and the collectors correctly refused to read it, which is why the
product returned nothing but UNKNOWN while every test passed: the tests built
sources from catalog objects and never went through the row production uses.

The registry now takes the URL template from the catalog by source name and derives
the host from that template, so the request and the host agree. A source whose name
the catalog does not know keeps its configured base URL. The row still supplies the
base URL a finding points at. The rule behind it: a stored row records where a
platform lives, and only the catalog knows how to ask it a question.

Nothing else in the application substitutes one for the other. `_load_registry` is
the only place a stored source row becomes a request-capable object, the API layer
reads rows through the repositories, and the scripts either write rows or read the
catalog directly. The application factory passes no registry, which is why the row
path is the one production takes; a test now pins that, because the original defect
survived precisely because every test injected its own registry and never read a
row.

## Decision Z - a platform does not change class without an answer on the record

Two platforms were held in Phase 3.2 and came back tier A in wave 2 with the same
endpoint and no entry saying what had changed. That is how a catalog drifts: an
objection disappears because the document that recorded it stopped being read.

`build_wave_verdicts.py` now carries the earlier objection for each of them beside
the answer, and a platform whose objection is unanswered is held whatever its probes
say. codeforces is answered: its absent answer is a 400 whose comment names the
handle that was asked about, which is not the comment a malformed request gets, so
the detection rests on that string and any other 400 is UNKNOWN. bitbucket is not
answered: wave 2 verified the workspaces endpoint, which answers about workspace
slugs rather than user accounts, and the users endpoint answers 404 with only the
identifier echoed for both a real slug and an absent one, so no positive control
for a username existed. It is held, and the reason says so.

## Decision AA - the product reports what it can show, not what it can estimate (2026-12-05)

The incoming frontend has panels for an exposure score and for an identity block: a
number with a band and its factors, and lines asserting how many accounts are
"confirmed" or "derived" for one person. Both are declined, and the panels come out
of the interface rather than being fed with an empty answer or a zero.

**Ground.** This product states that a handle exists on a platform. It does not
state that a person owns it, and it cannot: a public page naming a handle is
evidence about the page, not about who is behind it. An exposure number is a
judgement about a person built out of those facts, and the evidence cannot carry the
weight of the judgement. An identity block is the same fault one step further: it
asserts that several accounts belong to one individual, which is exactly what
Decision C says a confidence value is not, and what the footer of every page says
the product does not claim.

The absence is deliberate and should be read that way. A reader who looks for an
exposure score and does not find one should conclude that this system refused to
estimate it, not that a feature is missing.

**What we show instead, and why it is the stronger claim.** Every finding carries its
own state, its own evidence sentence, its own confidence with the explanation of
what that evidence does not cover, and the run carries the list of what was not
checked at all: the targets no approved source could ask about, the pairs the plan
left out, and the platforms the run did not request. Those are countable, checkable,
and each one can be pointed at. A score collapses all of it into a number nobody can
audit, and an identity line collapses several platforms into a claim no single check
supports. Counted states with their evidence are the stronger claim because they
survive being questioned one at a time.

**Deferred, with reasons, not by oversight.**

- *Breach data.* It needs a paid feed, and it raises a legal question that has not
  been answered: whether this product may hold and display breach records about
  people who did not ask to be in them.
- *Subdomain enumeration.* It is an active technique: it queries for hosts that were
  not published to be found. Every check this product makes is a passive read of a
  public page (Decision E), and this one is not.
- *internetdb and similar lookups.* A third-party dependency plus a vendor decision:
  whose data it is, what it may be used for, and what happens when the vendor changes
  its terms. None of that is settled.

**Owner-scoping of reports.** The incoming contract says a report requested from
another session gets a 404, not a 403. That cannot be honoured: there is no
authentication and no session, so the system cannot tell one caller from another. The
requirement is dropped from the interface rather than faked, and it stays open with
the hosting question in the roadmap: whoever exposes this has to answer both at once.

**Enforced by.** No exposure score and no identity field exists in any schema, and the
pages render the counted states, the per-finding evidence and the not-checked lists
instead. A future contributor who wants to add either has to change this record,
which is the point of writing it down.

## Decision AB - an absence needs a live control beside it (2026-12-06)

An absence finding rests on a signature captured once: the status, the media type,
the key set and the wording a platform was observed to send for an account that does
not exist. That signature is a photograph, and pages change. When one does, the
collector stops producing negative findings and every check against that platform
degrades to `UNKNOWN` - safe, but silent, because "this account does not exist" and
"this platform reworded its 404" look identical from the outside.

**Ground.** The most-used tool in this field decides existence from a status code and
an error string, and stores only a known-existing handle per site. It therefore has
no record of what an absence looks like and cannot check itself. The failure that
matters is not a wrong answer on the day of the capture; it is a correct rule that
quietly stops applying.

**The rule.** In the same run as a real check, and only when that check produced an
absence, the collector asks the same platform the same question about a handle this
process generated and that cannot belong to anyone (a `zzq` prefix and nine random
characters, validated against the platform's own pattern). The control's answer is
read by the same interpreter as the real one:

- the control answers with the absence the capture describes: the absence stands, and
  the finding records both signals (`platform_absence_signal`, `live_control_probe`);
- the control answers differently, or is read as an account: the signature is stale,
  and the absence is withdrawn to `UNKNOWN` with `error_class =
  control_probe_disagrees`;
- the control is blocked, rate limited, unreachable or never issued: the absence is
  withdrawn the same way, with `control_probe_unavailable`. A probe that failed
  proves nothing, and a failed probe is never evidence for an absence.

`NOT_FOUND` is therefore reported only when the real response and the control both
agree the shape is absence. The captured signature stays the primary signal: the
probe can confirm an absence or withdraw it, and it never creates one. A `FOUND` and
an `UNKNOWN` are untouched, because neither depends on what absence looks like.

**Cost.** One control per platform per run, not per check: five targets against one
platform ask the control question once, and every finding in the run records that
same live confirmation. That is one extra request per platform per run, which the
rate-limit policy in Decision D can carry, and it keeps a run's findings consistent
with each other.

**Enforced by.** `app/collectors/control.py`; `tests/test_control_probe.py` covers
the four cases the backlog named (both agree, the signature is stale, the control
fails, and a blocked response never becoming `NOT_FOUND`); the engine applies the
same probe from `app/engine/worker.py`, and `tests/test_collectors_integration.py`
asserts the stored finding carries both signals.

## Decision AC - the catalog checks itself, and says how old its answers are (2026-12-06)

A catalog is a set of claims about other people's services, and a claim nobody
re-checks is a guess with a citation. Two things follow: every platform carries a
pair of reference handles that were really probed, and the whole catalog can be
re-asked on purpose.

**Fixtures.** `app/collectors/fixtures.py` holds, for every catalog platform, one
handle known to exist and one known not to, with the date the pair was last
confirmed and the capture file it came from. The table is generated by
`scripts/build_fixtures_table.py` from `phase3-evidence/`, not typed by hand, so it
cannot drift from the captures. Reddit is the one entry whose captured absent handle
(21 characters) is longer than its own pattern allows (20); it is held and never
checked by a run, and the self-check reports the mismatch instead of sending a
request the platform would reject.

**The self-check.** `scripts/selfcheck.py` asks both fixtures live, through the
engine's own request manager, with the control probe wired in. It is opt-in: a
normal test run must not depend on thirteen third parties staying online. Three
outcomes are kept apart, because an operator needs to know which one happened:
`verified` (both fixtures classified as the capture said), `failed` (the platform
answered and the catalog read it differently: rule drift, and the finding that
matters), and `blocked` (no usable answer at all: a rate limit, a challenge, a
transport failure, or a fixture handle the platform would never accept). A blocked
platform's rule is untested, not disproved.

The report records, per check, the state, the HTTP status, the media type, the body
size and a digest of the body - and never the body itself, which keeps third-party
text out of a stored artifact for the same reason a finding does not quote a
response.

**Tiers, and the rule for them.** A tier is computed, never declared, because a tier
that cannot go stale is a tier nobody can trust. In order, first match wins: a
platform that is not enabled by default is held (3); no complete fixture pair is
unverified (2); no self-check on record, or a failed one, is unverified (2); a
fixture older than 30 days is unverified (2); otherwise it is verified (1). A run
should check tier 1, and `/api/sources` now says each row's tier and how many rows
are in tier 1, so a client can build that selection.

**Health, and what it refuses to claim.** `GET /api/catalog/health` reports the last
self-check: platforms checked, verified, failed, blocked, the tier-1 count, and the
age of every fixture, with one sentence a page or a report can state verbatim
("checked N of M platforms, tier 1, verified within X days"). With no report it
says `checked 0 of M` and reports the fixtures' age: a page must not imply a
verification that never happened. The create page shows the same sentence.

**Protection, and dated rules.** A platform can declare the challenge system it sits
behind (`Platform.protection`, a closed vocabulary). A declared-protected platform
answering with its challenge is `UNKNOWN` with `error_class = protected_platform` -
checked before the absence branch, so a challenge that happens to carry a 404 and a
matching body can never become a negative finding. No current entry declares a
protection: none of the captures shows a challenge. Every entry carries a computed
`rule_fingerprint` over the fields that decide a verdict, so editing a rule changes
the fingerprint and a reviewer can see the rule was re-cut; the fixture's
confirmation date beside it is how old the rule is.

**One warning per run.** A run whose failures are all the same error is reporting a
property of the run, not of the targets. When one error class covers at least 30% of
the checks that produced no answer, and there are at least three of them, the run's
completion entry carries a warning naming the class and the share
(`app/engine/session_health.py`). The per-finding states are unchanged: the warning
sits beside them, in the log entry a reader actually reads.

**Enforced by.** `tests/test_selfcheck.py` (fixtures, the tier rule, the verdicts,
the health figure and the endpoint), `tests/test_control_probe.py`, and the report
`reports/selfcheck-latest.json` written by the last live run.

## Decision AD - each platform declares what counts, and the declaration is the spec (2026-12-06)

**Ground.** A platform's rules were spread across a dozen fields on `Platform`: the
shape it returns, the field that names the account, the statuses and body shapes its
absence is captured in, the handle pattern. Each field was read by the interpreter and
tested on its own, and nothing anywhere stated the whole rule for one platform in one
place. A reviewer could not answer "what would make this platform say the account
exists, and what would make it say it does not" without reading the interpreter.

**Rule.** `app/collectors/verification.py` derives a `VerificationSpec` per platform
from those fields: the positive signals, the negative signals, the JSON endpoint that
is asked (`probe_template` when declared, otherwise `api_template`), and the redirect
rule. The spec is derived, never written beside the model, so a catalog entry cannot
claim a signal the interpreter does not read. Two rules are enforced when a spec is
built:

* a negative side may not rest on an HTTP status alone. A bare status is what a proxy,
  a CDN or a wrong URL returns. A platform with no documented absence shape keeps an
  empty negative list and the spec reports `can_deny = false`;
* every platform enabled by default declares both sides. A source that can only
  confirm, or only deny, is not a source.

Reddit is the one entry that cannot deny: its 2026-12-05 capture showed a 403 with an
HTML body for a handle that cannot exist, so no absence shape was ever captured. It
stays in the catalog disabled, and its spec says why instead of approximating one.

**Redirects.** `Platform.redirect_policy` is a closed vocabulary. Under both values a
redirect that reaches the interpreter is `UNKNOWN`: a redirect is not the platform
speaking about the account. `refuse` records `redirect_unexpected`; `same_host_followed`
declares that the platform's canonical redirects stay on its own host, so a hop that
leaves the host is recorded as `redirect_off_host` - a wall or a parking page - and one
that stays is recorded as the canonical redirect it is. The transport already follows
validated redirects up to its policy limit, so a redirect here is one it refused to
follow.

**Enforced by.** `tests/test_verification_spec.py`: every admitted platform declares
both sides, the only incomplete spec is the one that cannot deny, a bare-status
negative is refused, a declared probe endpoint is the one asked, and both redirect
policies leave the answer `UNKNOWN` while differing in the reason recorded.

## Decision AE - confidence is a band with its basis printed beside it (2026-12-06)

**Ground.** Every finding carried a number from 0 to 1 and a verification status, and
the number was read as if it were a probability. It is not: it encodes the class of
evidence behind the record, and a reader had no way to see which class produced a
0.9. Worse, two readers of the same finding could take away different impressions of
how much the answer could carry.

**Rule.** `app/collectors/result.py` maps each answer to one of three bands - `verified`,
`likely`, `indeterminate` - read from the state and the verification status the
interpreter recorded, and prints the band together with the signals it rests on
(`band_basis`). A weaker verification can never be printed as a verified band; a check
that produced no statement about the account is `indeterminate` whatever its status.
Where two sources disagree about one identifier, both results are kept as they are: a
band describes one source's evidence, not a vote between sources.

The same module defines `CheckResult`, the one normalised shape every consumer reads -
the engine's outcome, the audit entry, the appendix, the self-check - so a field cannot
be remembered in one place and forgotten in another. Rate limiting is a field of that
contract (`RateLimit`), with what stated it: `status` when the platform answered 429,
`header` when a non-429 carried its allowance header at zero, `none` otherwise.

**Enforced by.** `tests/test_result_contract.py`: the band mapping for all eight
state-and-verification pairs, the basis naming its signals (and saying so when there
are none), a 429 stated by status, a 403 stated by header, an uninvented rate-limit
source refused, and the engine's outcome normalising to the same contract.

## Decision AF - the appendix lists every source, including the ones never asked (2026-12-06)

**Ground.** A limitations section that lists only what failed is decoration: a reader
cannot tell whether a platform was never asked, was asked and refused, or was not in
the catalog at all. The run's own task rows knew, but nothing turned them into a
document.

**Rule.** `app/results/appendix.py` builds one row per catalog source with a state from
a closed vocabulary - `answered`, `no_answer`, `failed`, `not_asked`, `disabled` - a
one-sentence reason, how many checks the run sent it, and the finding states it
recorded. A source the run never touched is `not_asked`; one that is in the catalog but
not admitted is `disabled` and says so; a source with rows that has left the catalog
still appears, because dropping it would hide a platform the run really did ask.
`GET /api/investigations/{id}/appendix` serves the rows with one sentence counting them
by state. Every value is a closed state or a catalog name, so no platform text can
reach a report through it.

**Enforced by.** `tests/test_appendix.py`: every catalog source appears whether or not
it was asked, a not-admitted platform says so, a check that gave no answer is not
reported as an answer, a check that did not complete is a failure, a source with rows
that left the catalog still appears, and the endpoint serves the rows and 404s for a
run that does not exist.

## Decision AG - the run-level warning is published while the run is going (2026-12-06)

**Ground.** The session warning was written into the run's completion entry, which a
reader sees after the run ends. An operator watching a run could see every check fail
and still learn the shape of it only at the end, when nothing could be done.

**Rule.** The scheduler exposes the outcomes that have landed, and the manager judges
the warning on those rather than on the finished list: `ProgressSnapshot.warning` is
set on every progress snapshot, and the warning is published once as its own `warning`
event on the same stream. The thresholds are unchanged and named
(`MINIMUM_CHECKS`, `SAME_ERROR_SHARE`), so a report can state them.

**Enforced by.** `tests/test_live_warning.py`: the field is on the snapshot and in its
JSON, the warning appears on a snapshot before the last one, a run shorter than the
minimum does not warn, and the thresholds are named constants.

## Decision AH - the self-check result is a row, because a file is not a place a host can keep it (2026-12-06)

**Ground.** The self-check wrote `reports/selfcheck-latest.json` to the local
filesystem and the health endpoint read that file. The deployed host has no shell, no
pre-deploy command and no persistent disk, so the file is never written there: the page
then said "checked 0 of 13 platforms", which a reader takes as a broken tool rather
than as a catalog nobody had verified yet. The one sentence the product uses to state
its own reliability was the one thing the deployment could not produce.

**Rule.** A self-check result is a row in `selfcheck_results` (migration 0011): the run
time, the tier, the counts, and the whole report as JSON, so a reader can see each
platform's verdict and reason. One row is the current result and older rows are kept,
because after a failed attempt the previous answer is still true - the page then states
its age instead of dropping to zero. A stale-but-real number is honest; a zero is a lie
about a tool that is working.

`GET /api/catalog/health` reads the newest row first, then a written report, then the
fixtures: nothing that worked from a checkout stops working, and with neither the
answer is still "no self-check is on record". The home page reads the same three
sources in the same order.

The service refreshes the result itself, off the request path: startup starts a
background task that runs the check only when the stored result is older than
`selfcheck_max_age_hours` (24 by default), so startup never waits on thirteen outbound
requests. A refresh that fails or exceeds `selfcheck_timeout_seconds` logs and keeps
the previous row. Tests never run it (`environment == "test"` is refused explicitly,
not by accident), because a test that starts the app must not depend on the internet.

A manual run is `POST /api/catalog/selfcheck` with the `x-selfcheck-token` header. The
token comes from the environment and an unset token means the trigger does not exist:
an unset secret must never mean "anyone may run it". Anyone without the token, or with
the wrong one, gets 404 rather than 401, and the route is left out of the OpenAPI
document, so an unauthenticated caller learns nothing about it.

**Enforced by.** `tests/test_selfcheck_store.py`: a stored result is what the endpoint
reads and it wins over a file; the newest row is the one reported; a written report is
still read when there is no row; with neither the page says nothing was checked; a
stale row is replaced while a fresh one is left alone; a failed refresh keeps the
previous result; the trigger is a 404 without a token and with the wrong one, runs and
stores with the right one, and is absent from the OpenAPI document.

## Decision AI - a platform endpoint is measured before it is believed (2026-12-06)

Eighteen email endpoints were measured one site at a time, and exactly one of them
distinguishes a registered address from an unregistered one. The obvious next move is
the opposite axis: some platform types publish one endpoint that answers for an address
across every site running that platform, so a single request would cover thousands of
sites instead of one. That is worth a round only if the endpoints actually answer, and
a route recalled from memory is not a route. Four families were named for this round,
WordPress.com, Discourse, Ghost and Substack, and Gravatar was measured beside them as
the control.

**The rule.** A platform endpoint enters the catalog with the request it makes, the
answer that means an account exists, the answer that means it does not, the robots.txt
line that decides whether the path may be asked, and the answers two addresses actually
got. It is enabled only when all four hold: a published mailbox and an address that
cannot exist got different answers; the publisher's robots.txt leaves the path open to a
general user agent; the request carries the address's hash rather than the address; and
the family's terms are one document that can be read, not a per-site document the entry
cannot assert. Everything else is recorded disabled with the answer it gave and the
reason, because a switched-off entry with a reason is the difference between "we decided
not to" and "we forgot".

**What came back.** Seven endpoints measured: three distinguish, two have no route at
all, and two could not be told apart and are recorded as unproven. The vocabulary keeps
those last two apart on purpose: "the path does not exist" is a fact about the endpoint,
while "every address got the same answer and no address known to have an account there
was available" is a fact about the measurement. All three that distinguish are Gravatar: the avatar path, the v3 profile path
and the legacy `.json` path. Only the avatar path is enabled, because gravatar.com's
robots.txt disallows `/*.json` and `/v3/` for every user agent, and that rule is
honoured rather than read past. WordPress.com's public API has no route for an address
(404 `rest_no_route` for both addresses, and the documented REST reference lists no
lookup by address) and its API host's robots.txt disallows every path, so the family is
excluded twice over. Discourse's `u/check_email` answered 200 with `{"success": "OK"}`
on four forums, including meta.discourse.org, for a published mailbox and for an address
that cannot exist. Two readings fit that and the answer cannot say which: the forum sets
`hide_email_address_taken`, and the handler then returns success unconditionally, or the
address is not registered there. No address known to be registered on a specific forum
was available, so the positive branch was never observed, and the entry is unproven
rather than enabled on a guess; the terms of thousands of independent forums cannot be
asserted by one entry either. Ghost's member lookup answered 204 on both sites asked, for
every address, which is also what a site with no such member returns, so that entry is
unproven for the same reason. Substack's route and WordPress.com's do not exist.

**The number.** One enabled endpoint, measured coverage 371,226 live sites using
Gravatar (webatla, dataset updated 2026-11-21), with WordPress at 38.2% of all websites
(W3Techs, 2026-12-06) as the reason that footprint is that size. The four families the
round asked for would have added roughly 5,400 public Discourse sites, 57,500 Ghost
sites and 38,746 Substack publications, and they add nothing while they are disabled.
A disabled endpoint's coverage is not claimed in the summary, which is why
`summary()["sites_covered"]` counts the enabled endpoints only.

**Enforced by.** `app/collectors/email_endpoints.py` holds the catalog;
`docs/email-platform-endpoints.json` is the measurement record, written by
`scripts/email_platform_probe.py`; `tests/test_email_endpoints.py` fails if an entry
disagrees with the record, if a path the publisher disallows is enabled, if an enabled
request carries the address in clear, or if the enabled set stops being the avatar path
alone.
