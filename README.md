# TRACE OSINT - Digital Footprint Intelligence Platform

An asynchronous, passive-OSINT investigation service for academic use. It
accepts a username, email address or phone number, and (from Phase 3) checks
public sources concurrently and reports what was observed.

**Current status: Phase 1.1 complete - backend foundation only.** There is no
platform scanner yet and the application never fabricates a finding.

## What exists today

| Area | State |
| --- | --- |
| Configuration (pydantic-settings, `.env`) | Implemented |
| Per-application settings isolation | Implemented in Phase 1.1 |
| Structured JSON logging with request ids | Implemented |
| Typed errors with one response shape | Implemented |
| Five result states (FOUND, NOT_FOUND, UNKNOWN, RATE_LIMITED, ERROR) | Implemented as a typed model |
| FastAPI app factory with lifespan | Implemented |
| `GET /api/health` | Implemented, with a real database probe |
| `POST /api/investigations` | Implemented, persists to SQLite |
| `GET /api/investigations` | Implemented, paginated |
| `GET /api/investigations/{id}` | Implemented |
| SQLAlchemy 2 async models, repositories, eager loading | Implemented |
| Alembic migrations (async engine, SQLite batch mode) | Implemented in Phase 1.1 |
| Platform scanner, email/phone analysis, dashboard, reports | Phases 2-8 |

## Requirements

- Python 3.11 or newer (developed and tested on CPython 3.12.16)
- No root access required; everything runs from a virtual environment

## Setup

```bash
uv venv --python 3.12 .venv            # or: python3.12 -m venv .venv
uv pip install --python ./.venv/bin/python -r requirements-dev.txt
cp .env.example .env                   # adjust if needed
```

## Run

```bash
./.venv/bin/alembic upgrade head       # bring the database to the current schema
./.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
curl -s http://127.0.0.1:8000/api/health | python -m json.tool
```

Interactive API documentation: <http://127.0.0.1:8000/docs>

Run with **one worker**. The in-process event bus used for live progress from
Phase 2 onwards does not span processes.

## Test

```bash
./.venv/bin/python -m pytest -q            # 59 tests
./.venv/bin/python -m pytest -q -m "not integration"   # unit-level subset
```

## Project layout

```
app/            application package (api, core, db)
tests/          59 tests across 9 modules
migrations/     Alembic environment and versions
docs/           architecture, API reference, decisions
scripts/        dev server, evidence capture, database checks
alembic.ini     migration configuration
```

## Configuration and settings isolation

Settings are read once, when an application instance is built, and travel with
that instance:

```python
application = create_app(Settings(max_targets_per_investigation=2))
application.state.settings          # the only settings this app will use
```

- `create_app(settings)` stores the object on `app.state.settings`.
- `app.api.deps.get_app_settings` reads it from `app.state` for each request.
- Request-time validation (`app.api.validation`) receives that object as an
  argument: the target cap and the default phone region always come from the
  running application, never from a process-wide cache.
- `app.core.config.get_settings()` exists only for the composition root, the
  module-level `app = create_app()` that uvicorn imports. Nothing on a request
  path calls it, and `tests/test_settings_isolation.py` proves that by replacing
  it with a function that raises.

Two applications built with different settings can therefore run in one
process without leaking configuration into each other.

## Database and migrations

SQLite through `aiosqlite`, driven by SQLAlchemy 2 async. The schema is
versioned with Alembic, which runs on the same async engine:

```bash
./.venv/bin/alembic upgrade head            # apply every pending migration
./.venv/bin/alembic downgrade -1            # roll back one migration
./.venv/bin/alembic downgrade base          # drop everything the migrations created
./.venv/bin/alembic current                 # revision the database is on
./.venv/bin/alembic history --verbose       # the migration chain
./.venv/bin/alembic revision --autogenerate -m "add column"
```

Point a command at a different database without editing a file:

```bash
./.venv/bin/alembic -x url=sqlite+aiosqlite:////tmp/scratch.db upgrade head
```

Otherwise the URL comes from `TRACE_DATABASE_URL` (or `.env`), and failing that
from the application default. Nothing in the repository contains a credential.

**An existing database from Phase 1** already has the tables but no revision
history. Adopt it without touching its rows:

```bash
./.venv/bin/alembic stamp 72b110d04877     # mark the baseline as applied
./.venv/bin/alembic upgrade head           # apply what came after it
```

`tests/test_migrations.py` checks that `upgrade head` produces exactly the schema
the ORM models declare, that `downgrade base` removes it, that a stamped
database keeps every row, and that the confidence constraint rejects a score
outside 0..1.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Liveness, version and a real database probe |
| POST | `/api/investigations` | Validate targets, persist an investigation |
| GET | `/api/investigations` | Paginated list, newest first |
| GET | `/api/investigations/{id}` | One investigation with targets and findings |

Errors always return the same envelope:

```json
{"error": {"code": "not_found", "message": "...", "request_id": "...", "details": null}}
```

## Scope and ethics

Passive, public, unauthenticated sources only. No authentication bypass, no
CAPTCHA circumvention, no leaked or purchased databases, no aggressive
scraping. A matching username never establishes that two accounts belong to the
same person, and the API says so where confidence is exposed. See
`docs/decisions.md` for the reviewer decisions this project must keep.

## Documentation

- `docs/architecture.md` - layers, packages, configuration and data flow
- `docs/api.md` - endpoints, payloads and error codes
- `docs/decisions.md` - decisions carried forward to later phases
