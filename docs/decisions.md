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
