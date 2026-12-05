# Architecture

## Layers

```
browser / API client
        |  HTTP + JSON
app/api            routers, schemas, dependencies, request middleware
app/core           configuration, logging, errors, result states, identifier rules
app/db             models, session management, repositories
```

Dependencies point downward only. A router may call a repository; a repository
never imports a router, and nothing outside `app/core/config.py` reads the
environment.

## Packages

| Package | Responsibility |
| --- | --- |
| `app/main.py` | `create_app()` factory, lifespan, router mounting |
| `app/api/routers` | One module per resource; HTTP concerns only |
| `app/api/schemas.py` | Request/response models, identifier validation |
| `app/api/deps.py` | Session, repository and settings dependencies |
| `app/api/middleware.py` | Request id, access log, response header |
| `app/core/config.py` | Typed settings from environment and `.env` |
| `app/core/logging.py` | JSON or text logging, request correlation, redaction |
| `app/core/errors.py` | Typed exceptions and the single error envelope |
| `app/core/states.py` | The five result states and their semantics |
| `app/core/identifiers.py` | Username, email and phone normalisation |
| `app/db/models.py` | `Investigation`, `Target`, `Source`, `Finding` |
| `app/db/session.py` | Async engine, session factory, schema creation, ping |
| `app/db/repositories` | All queries, with explicit eager loading |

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

## Async database rules

1. Relationships are declared `lazy="raise"`. A forgotten loader option raises
   an explicit `InvalidRequestError` at the point of use instead of a
   `MissingGreenlet` somewhere later.
2. Repositories eager-load (`selectinload`) everything the caller will touch.
3. Sessions come from one dependency (`get_session`) and are committed once per
   request.
4. SQLite runs with `PRAGMA foreign_keys=ON`, so cascade deletes are real.

## Request lifecycle

1. `RequestContextMiddleware` assigns or accepts a request id and binds it to
   the logging context.
2. FastAPI validates the payload against `app/api/schemas.py`; a failure
   becomes a 422 with field-level details.
3. The router calls a repository inside a transaction.
4. The response is serialised from the fully loaded aggregate.
5. One access log line is emitted with method, path, status and duration.
