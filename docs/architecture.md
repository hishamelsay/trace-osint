# Architecture

## Layers

```
browser / API client
        |  HTTP + JSON
app/api            routers, schemas, validation, dependencies, request middleware
app/core           configuration, logging, errors, result states, identifier rules
app/db             models, session management, repositories
migrations/        Alembic environment and versioned schema changes
```

Dependencies point downward only. A router may call a repository; a repository
never imports a router, and nothing outside `app/core/config.py` reads the
environment.

## Packages

| Package | Responsibility |
| --- | --- |
| `app/main.py` | `create_app()` factory, lifespan, router mounting, `app.state.settings` |
| `app/api/routers` | One module per resource; HTTP concerns only |
| `app/api/schemas.py` | Request/response models: shape, types, lengths, allowed kinds |
| `app/api/validation.py` | Validation that needs the running application's settings |
| `app/api/deps.py` | Session, repository and settings dependencies |
| `app/api/middleware.py` | Request id, access log, response header |
| `app/core/config.py` | Typed settings from environment and `.env` |
| `app/core/logging.py` | JSON or text logging, request correlation, redaction |
| `app/core/errors.py` | Typed exceptions and the single error envelope |
| `app/core/states.py` | The five result states and their semantics |
| `app/core/identifiers.py` | Username, email and phone normalisation |
| `app/db/models.py` | `Investigation`, `Target`, `Source`, `Finding` |
| `app/db/session.py` | Async engine, session factory, transactions, ping |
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
  `completed` / `failed` / `cancelled`), optional label.
* `targets` - a validated identifier, unique per investigation and kind.
* `sources` - a public site or API, unique by name, switchable.
* `findings` - one target against one source, unique per pair, carrying the
  state, verification status, confidence, evidence text and collection time.
  `confidence` is bounded to 0..1 by the repository and by a database check
  constraint (`ck_findings_confidence_range`).

## Schema and migrations

`app.db.models` is the source of truth for the schema; Alembic versions it.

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
* The lifespan still calls `create_all` for tests and throwaway databases; a
  deployed database is brought up with `alembic upgrade head`, and a database
  created before Alembic existed is adopted with `alembic stamp <baseline>`.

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
