# Architecture

## Layers

```
browser / API client
        |  HTTP + JSON, and the SSE stream
app/web            server-rendered pages, templates, one strings dict
app/api            routers, schemas, validation, dependencies, request middleware
app/engine         the run: plan, bounded dispatch, the one outbound request path, SSE bus
app/collectors     the platform catalog, the verdict policy, the identifier sources
app/results        the canonical export body, the PDF, the diff, the confidence explanation
app/core           configuration, logging, errors, result states, identifier rules
app/db             models, session management, repositories
migrations/        Alembic environment and versioned schema changes
```

Dependencies point downward only. A router may call a repository; a repository
never imports a router, and nothing outside `app/core/config.py` reads the
environment. `docs/architecture.png` draws the same stack with the data flow
between the layers; its source is `docs/architecture.dot`.

This file was written in Phase 1 and extended through Phase 3.1. The later layers
have their own documents: `docs/engine.md` for the run, `docs/collectors/` for the
catalog and the verdict policy, and the README for the pages, the audit log and the
export.

## Packages

| Package | Responsibility |
| --- | --- |
| `app/main.py` | `create_app()` factory, lifespan, router mounting, `app.state.settings` |
| `app/api/routers` | One module per resource; HTTP concerns only |
| `app/api/schemas.py` | Request/response models: shape, types, lengths, allowed kinds |
| `app/api/validation.py` | Validation that needs the running application's settings |
| `app/api/deps.py` | Session, repository and settings dependencies |
| `app/api/middleware.py` | Request id, access log, response header |
| `app/engine` | The run: `manager`, `plan`, `scheduler`, `worker`, `request_manager`, `events` |
| `app/collectors` | The catalog, `detection.interpret`, the registry, the runner, the identifier sources |
| `app/results` | `build_body`/`build_pdf`, the run diff, the RDAP domain panel, the confidence explanation |
| `app/web` | The pages, their templates, and the one strings dict they render from |
| `app/core/config.py` | Typed settings from environment and `.env` |
| `app/core/logging.py` | JSON or text logging, request correlation, redaction |
| `app/core/errors.py` | Typed exceptions and the single error envelope |
| `app/core/states.py` | The five result states and their semantics |
| `app/core/identifiers.py` | Username, email and phone normalisation |
| `app/db/models.py` | `Investigation`, `Target`, `Source`, `Finding`, `EngineTask`, `FindingObservation`, `FindingChange`, `InvestigationDeletion`, `AuditEntry` |
| `app/db/session.py` | Async engine, session factory, transactions, ping, `create_schema` for tests only |
| `app/db/schema_guard.py` | Startup revision check: reads the database, classifies it, refuses or allows |
| `app/db/schema_head.py` | Generated: the head revision and the known revisions this code ships |
| `app/db/migrations.py` | Programmatic `upgrade` / `downgrade` / `stamp` for tests and the dev utility |
| `app/db/repositories` | All queries, with explicit eager loading |
| `migrations/env.py` | Alembic environment on the async engine, batch mode for SQLite |
| `migrations/versions` | The versioned schema chain |

## Configuration and settings isolation

Configuration is read once, at the composition root, and then belongs to the
application instance that was built with it.

```
create_app(settings)
    app.state.settings = settings      # per instance, not per process
        |
        +-- app.api.deps.get_app_settings(request) -> request.app.state.settings
        +-- app.api.validation.normalise_targets(targets, settings)
```

Rules that follow from this:

1. `app.core.config.get_settings()` is called only by `create_app()` when no
   settings object is supplied (the module-level `app` that uvicorn imports).
2. No request-time code path calls it. `tests/test_settings_isolation.py`
   replaces it with a function that raises and then exercises every endpoint.
3. Settings-dependent decisions - the target cap and the default phone region -
   are taken from the instance's own object, so two applications in one process
   cannot leak configuration into each other.
4. `Settings` is frozen: a value cannot be changed under a running application.

Validation is split in two on purpose:

| Stage | Where | Depends on settings | Example failure |
| --- | --- | --- | --- |
| Shape | `app/api/schemas.py` (Pydantic) | No | unknown target kind, empty list, extra field |
| Meaning | `app/api/validation.py` | Yes | invalid username, phone number for the wrong region, duplicate after normalisation |

Both stages answer with the same 422 envelope and the same `details[].field`
paths, so a caller cannot tell which stage rejected the request.

## Data model

```
investigations 1---n targets 1---n findings n---1 sources
```

* `investigations` - one run, status machine (`pending` -> `running` ->
  `completed` / `failed` / `cancelled`), optional label, the operator who asked,
  and the basis the operator declared.
* `targets` - a validated identifier, unique per investigation and kind.
* `sources` - a public site or API, unique by name, switchable.
* `findings` - one target against one source, unique per pair, carrying the
  state, verification status, confidence, evidence text and collection time.
  `confidence` is bounded to 0..1 by the repository and by a database check
  constraint (`ck_findings_confidence_range`).

The tables added after Phase 1, each in its own migration:

* `engine_tasks` - one row per (target, source) of a run, written before the first
  request, with its own terminal state.
* `finding_observations` - the canonical result of one check, so the same handle
  checked by two investigations is stored once with a change history.
* `finding_changes` - the earlier values of a finding and the run that wrote them.
* `investigation_deletions` - the tombstone a deletion leaves behind.
* `audit_log` - append-only: database triggers refuse every update and delete
  except the one redaction that writes the fixed tombstone.

## Schema and migrations

Alembic is the only authority over the schema. `app.db.models` describes the
tables; `migrations/versions` is the history; the application reads the result
and never writes it.

**Ownership.** The lifespan does not create, migrate or stamp anything. It builds
the engine, calls `verify_schema()` from `app/db/schema_guard.py`, and either
records the revision on `app.state.schema_revision` and starts, or raises
`SchemaNotMigrated` and stops. A refused startup writes nothing to the database.
When the check passes, the revision is handed to `engine.start(...)`, which is the
only thing that lets startup recovery run: a repair is never attempted through a
schema this code does not expect.

**What the check reads.** `schema_guard` asks the database two questions: which
tables exist, and what `alembic_version` holds. It compares that with
`app/db/schema_head.py`, a module generated from `migrations/` by
`scripts/write_schema_head.py`. Because the expected head is a constant rather
than a live Alembic call, the request path never imports Alembic. The local run and
the container's start command do import it, because both apply the chain before the
application starts. `tests/test_migrations.py` fails if the generated module is
stale.

| State | Meaning | Result |
| --- | --- | --- |
| `missing_version_table` | no `alembic_version` table | refuse: run `alembic upgrade head`, or `alembic stamp` for a legacy database |
| `no_revision` | the table exists, holds no row | refuse: stamp the head once the schema is known to match |
| `outdated` | a known revision that is not the head | refuse: `alembic upgrade head`, printing current and expected |
| `unknown_revision` | a revision this code does not know | refuse: the database was written by a newer checkout |
| `current` | the head this code ships | start |

**Three workflows, kept apart.**

* *Production*: `alembic upgrade head`, then `alembic current`, then start. The
  documented sequence in `README.md` is the only supported path.
* *Tests*: a temporary database is brought to head by the fixture through
  `app/db/migrations.py`, so every test starts an application against a database
  the migration chain built. `Database.create_schema()` is used only where the
  test deliberately needs a pre-Alembic database.
* *Legacy adoption*: a database that already has the tables is stamped once by
  hand, after a human checks the schema. The application never stamps.

**Migration mechanics.**

* `migrations/env.py` builds an async engine and runs Alembic through
  `connection.run_sync`, so migrations use the same driver as the application.
* `render_as_batch=True`: SQLite cannot alter most objects in place, so a change
  rebuilds the table by copy, which is why a migration never deletes a database
  file.
* The URL comes from `-x url=...`, then `TRACE_DATABASE_URL`, then the
  application default. No credential is stored in `alembic.ini`.
* `tests/test_migrations.py` compares the migrated schema against
  `Base.metadata` (columns, indexes, unique constraints, check constraints,
  foreign keys) on every run, so the two paths cannot drift.

## Async database rules

1. Relationships are declared `lazy="raise"`. A forgotten loader option raises
   an explicit `InvalidRequestError` at the point of use instead of a
   `MissingGreenlet` somewhere later.
2. Repositories eager-load (`selectinload`) everything the caller will touch.
3. Sessions come from one dependency (`get_session`) and are committed once per
   request. The dependency is declared `scope="function"`, so the commit
   completes *before* the response is sent: a failed commit becomes a 500, not a
   201 that silently stored nothing.
4. SQLite runs with `PRAGMA foreign_keys=ON`, so cascade deletes are real.

## Request lifecycle

1. `RequestContextMiddleware` assigns or accepts a request id and binds it to
   the logging context.
2. FastAPI validates the payload shape against `app/api/schemas.py`.
3. The router normalises targets through `app/api/validation.py` with the
   application's own settings; a failure is a 422 with field-level details.
4. The router calls a repository inside a transaction.
5. The transaction commits when the dependency tears down, before the response
   is sent.
6. The response is serialised from the fully loaded aggregate.
7. One access log line is emitted with method, path, status and duration.


## The engine (Phase 2)

`app/engine/` is a package of single-purpose modules behind one facade,
`InvestigationEngine`, which the application factory puts on `app.state.engine`.
The HTTP layer never touches the transport: routers call the engine, the engine
calls the request manager, and the request manager is the only code that opens a
socket.

Three boundaries are worth remembering:

* **Safety before I/O.** `NetworkPolicy` decides whether a URL may be requested
  at all: scheme, credentials, approved host, port, every resolved address, and
  every redirect hop. Loopback is refused unless a test injects a policy that
  allows it; the production factory never does.
* **The connection is pinned to the checked address.** The transport pins the
  validated addresses on `PinnedResolver` for the duration of each hop and the
  connector is built with it, so the name is never resolved a second time at
  connection setup. The URL keeps the host name, so `Host` and TLS SNI are
  unchanged, and the peer address of the established connection is read back and
  compared with the pinned set.
* **Limits around the request.** The rate limiter spaces requests per host and
  enforces any `Retry-After` deadline, the concurrency controller holds one
  global and one host permit for the duration, and both release on success,
  failure, timeout and cancellation. Dispatch into that path is bounded: one
  producer, a queue bounded by `task_queue_size`, and a fixed consumer set.
* **Persistence outside the request.** Task rows and findings are written in
  short transactions before and after the request, never during it.

Startup recovery lives in the same facade: after the schema revision is verified,
`InvestigationEngine.start` closes investigations a previous process left running,
marking their unfinished task rows `interrupted` and leaving completed rows and
findings untouched.

The engine adds one table, `engine_tasks` (migration `0003_engine_tasks`), one
row per (target, source) pair. It is additive: no existing row is touched, and
the downgrade drops only that table.

## Planning is lazy, preparation is batched (Phase 2.1.1)

An investigation of T targets and S sources is T x S units of work, and the
engine used to build that list before it started. The plan is now a description:
it keeps the targets and the approved sources, and yields one task at a time in a
deterministic order with an exact length. Database preparation walks the same
plan in bounded batches, one short transaction per batch, so the durable rows
exist before the first request without an all-at-once write or an ORM object per
task. The scheduler accepts any iterable, so the same plan object is walked twice
without being cached.

## One terminal state per task (Phase 2.1.1 remediation)

Progress and the database are two views of the same facts, and the rows win. A
task that persisted its row just before a cancellation is completed, so the
counters cannot be incremented only in memory: after a stop, the manager persists
the cancellation and then reconciles the progress counters from the persisted
counts. The database is the record; progress is a projection of it.

## Phase 3.1: source selection and catalog registration

* **`investigations.selected_sources`** (migration
  `0004_investigation_selected_sources`, nullable JSON). `NULL` means "every
  source the engine can contact", which is what a run did before the column
  existed, so old rows keep their meaning. A non-null list is applied in
  `InvestigationEngine._plan`: a run is planned over exactly the sources the
  investigation named, and a selection that names a source which has since been
  removed plans zero tasks rather than silently widening to everything.
* **Startup registration.** After the schema revision is verified, the
  application copies the enabled platform catalog into the `sources` table
  (`app/collectors/bootstrap.py`). It skips every platform marked
  `enabled_by_default=False` (Reddit) and never modifies an existing row, so an
  operator's decision to disable a source survives restarts. The behaviour is
  controlled by `register_catalog_sources` (`TRACE_REGISTER_CATALOG_SOURCES`,
  default true); `scripts/register_platforms.py` remains for a deployment that
  prefers to register before the application starts.
