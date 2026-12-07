# TRACE OSINT - Digital Footprint Intelligence Platform

An asynchronous, passive-OSINT investigation service for academic use. It
accepts a username, email address or phone number, and (from Phase 3) checks
public sources concurrently and reports what was observed.

**Current status: Phase 4 - the collector layer, the audit log, the results surface
and the operator record are implemented and hardened.** Twelve of the thirteen
catalogued platforms are checked through the investigation workflow (Reddit stays
disabled: its endpoint answers the same 403 for an existing and an unknown handle), a
run can be limited to chosen sources, and every finding carries the sentence it was
derived from plus an explanation of its confidence that is composed from that
sentence. Every investigative action is written to an append-only audit log that the
database itself refuses to rewrite or delete, deleting an investigation removes what
it recorded and leaves a tombstone, and the same handle checked by two investigations
is stored once with a change history. A platform enters the catalog only with a
captured existing/absent pair and a comparison against a bogus route under the same
API prefix; where the two are the same shape, the absence is recorded as an indicator
rather than a verified fact. Every audit entry names who asked, or says
`unattributed` when nobody was named; a scan declares its basis before it runs; and a
run that could not ask about a target says so instead of reporting an absence. The
application never fabricates a finding. Alembic is the only authority over the
database schema, and the application refuses to start a database that is not migrated.

## Run it in a minute

One command from a fresh clone. No database server, no environment file, no API key,
no Docker, and no virtual environment to make first.

```bash
python3.12 scripts/run_local.py
```

What that one command does, in order:

1. It checks the interpreter. Python 3.11 or newer is required; on an older one it
   stops with the sentence at the end of this section instead of letting pip fail on
   a pinned wheel that has no build for it.
2. If the dependencies are not importable, it creates `.venv` beside the project with
   the interpreter it is running under, installs `requirements.txt` into it, and
   re-runs itself there. The first start does this; every start after it goes straight
   to serving. `TRACE_NO_BOOTSTRAP=1` skips the step for a machine whose packages are
   managed some other way.
3. It applies the whole migration chain to a new `trace_local.db` in the project
   directory, exactly as the deployed instance does, and then serves the app. It
   prints one line per revision, then the database it chose and the address:

   ```
   TRACE OSINT - database: sqlite+aiosqlite:///./trace_local.db
   TRACE OSINT - open http://127.0.0.1:8000/
   ```

The one thing that trips people is the interpreter. On a machine whose `python3` is
older than 3.11, the install stops at `No matching distribution found for
dnspython==2.9.2`, which says nothing about the real cause: the pinned dependency has
no wheel for that interpreter. Name the version, as above; the script refuses an
older interpreter with that same explanation rather than passing the pip error
through. The same hazard has a second half: install a hand-picked subset of the
requirements and leave Alembic out, and the run dies at `ModuleNotFoundError: No
module named 'alembic'`, because the local run applies the chain itself.

### Windows and macOS: one icon

`run.bat` (Windows) and `run.command` (macOS) run the same command and open the
browser once the server answers. Double-click the one your system uses. The first
run installs everything, so the page appears after a minute or two rather than
immediately. On macOS, if Gatekeeper refuses the file the first time, right-click
it and choose Open.

Neither file takes an argument or a setting: each finds Python itself, and the run
prints the sentence to follow when Python is missing or older than 3.11.

What you should see, in order:

1. The home page: a search card, the platform counts, and the runs already in that
   database (none on a fresh file).
2. Type `octocat`, tick the permission box, press **Check**. The run page streams each
   check as it happens. On the day this was written the run finished in about two
   seconds with 12 of 12 checks answered: 8 found, 4 not found. Your numbers depend on
   what the platforms answer, and a check that cannot reach its platform says so
   instead of counting as absent.
3. The report: **Found**, **Not found** or **Could not check** per platform, the
   evidence sentence behind each answer, and the list of pairs nobody asked - the
   platforms that cannot answer for that kind of identifier, and the ones the plan
   left out.

Point it at PostgreSQL instead, with nothing else changed:

```bash
TRACE_DATABASE_URL='postgresql+asyncpg://user:pass@host/db' python3.12 scripts/run_local.py
```

The migration chain is the same in both modes. Run the tests with
`./.venv/bin/python -m pytest` (the bootstrap leaves that environment in place); the PostgreSQL half of the audit guard has its own
file and runs when `TRACE_TEST_POSTGRES_URL` points at a server.

## What this does not do yet

- **Email and phone analysis on a default install.** Three identifier sources exist -
  `gravatar` (email), `haveibeenpwned` (email) and `twilio_lookup` (phone) - and all
  three ship with `enabled_by_default=False`: gravatar waits for a reviewed run, and the
  other two need a key this build does not have. A run whose targets are only an email
  or a phone number therefore finishes with no findings, and the kind is named in the
  response rather than silently dropped. None of the three can report an absence as
  `NOT_FOUND`: a miss is `UNKNOWN`.
- **No authentication.** The API has no user accounts, tokens or access control. It is
  a single-operator tool and must not be exposed to a network until that changes.
- **No cross-investigation aggregation.** Duplicate results are collapsed and their
  history kept, and two runs can be compared, but there is no view that aggregates
  several investigations.
- **No scheduled monitoring.** A check runs when a run is started; nothing re-checks a
  handle on a timer yet, and the shape-drift canary that would catch a platform
  changing its absence response is specified but not built.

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
| Alembic owns the schema; startup verifies the revision and refuses to run otherwise | Implemented in Phase 1.2 |
| Username collectors for twelve verified platforms, with per-platform detection rules | Implemented in Phase 3.1, expanded in Phase 3.2 |
| Source selection per investigation; the enabled catalog registers itself at startup | Implemented in Phase 3.1 |
| Server-rendered pages: home, history, one investigation, live progress, audit trail, diff, document | Implemented 2026-12-05 |
| Report export: one canonical JSON body, a PDF that prints its hash, the HTML document | Implemented 2026-12-05 |
| Append-only audit log, enforced by database triggers | Implemented in Phase 3.4 |
| Email/phone identifier sources (gravatar, haveibeenpwned, twilio) | Implemented, disabled until a key is set |
| Container image and compose file | Implemented 2026-12-06 |

## Architecture

![The layers of the application](docs/architecture.png)

The diagram is the code's own layout rather than a plan for one: the web layer and
the API in front, the engine with its single outbound request path and its SSE
progress, the collector layer with the verdict policy that decides what a response
is allowed to mean, the identifier analysers, the storage layer with the migrations
that own the schema, and the report layer that renders one canonical body three
ways. Its source is `docs/architecture.dot`; `dot -Tpng docs/architecture.dot -o
docs/architecture.png` regenerates it.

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

The startup sequence is mandatory and ordered. The application does not create,
migrate or stamp the schema; it verifies the revision and refuses to start when
the database is not at the head this code ships.

```bash
# 1. install dependencies
uv pip install --python ./.venv/bin/python -r requirements.txt
# 2. configure the environment
cp .env.example .env                   # TRACE_DATABASE_URL, TRACE_ENVIRONMENT, ...
# 3. apply the migration chain
./.venv/bin/alembic upgrade head
# 4. verify the revision the database records
./.venv/bin/alembic current            # must print 0012_catalog_refresh_attempts (head)
# 5. (optional) register the platform catalog before the application starts
./.venv/bin/python -m scripts.register_platforms   # idempotent; skips disabled platforms
# 6. start the application
./.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
curl -s http://127.0.0.1:8000/api/health | python -m json.tool
```

Step 5 is optional because the application registers the enabled catalog itself
when it starts: it reads the same catalog, skips every platform marked disabled
(Reddit), and never modifies a source row that already exists, so an operator's
decision to disable a source survives restarts. `TRACE_REGISTER_CATALOG_SOURCES=false`
turns that off for a deployment that registers sources by hand.

If step 4 is skipped, step 5 fails instead of serving: startup logs
`startup refused: database is not at the expected schema revision` with the
state, the current and expected revisions, and the command that fixes it, then
exits with a non-zero status. Nothing is written to the database.

Interactive API documentation: <http://127.0.0.1:8000/docs>

Run with **one worker**. The in-process event bus used for live progress from
Phase 2 onwards does not span processes.

## Test

```bash
./.venv/bin/python -m pytest -q            # the whole suite
./.venv/bin/python -m pytest -q -m "not integration"   # unit-level subset
```

## Project layout

```
app/            application package: api, core, db, engine, collectors, results, web
tests/          the suite: unit, property, evidence and end-to-end tests
scripts/        dev server, evidence capture, schema head generator, dev schema utility,
                and the harnesses: engine_e2e_stress.py (lifecycle), benchmark_planning.py
                (lazy vs materialised planning), benchmark_batch_rss.py (batch size, one
                process per case), capture_evidence_221.sh
migrations/     Alembic environment and 12 versions
docs/           architecture, API reference, decisions, collector documentation
alembic.ini     migration configuration
Dockerfile      one container, one command; docker-compose.yml runs it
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

## The asynchronous engine

Phase 2 adds the engine that actually performs checks. It is documented in
[docs/engine.md](docs/engine.md); the short version:

```
POST /api/investigations/{id}/run       start a run (202, one task per target and source)
POST /api/investigations/{id}/cancel    cancel it (tasks that never ran become cancelled)
GET  /api/investigations/{id}/progress  live counters while running, persisted counts after
GET  /api/investigations/{id}/events    Server-Sent Events: snapshot, progress, heartbeat, done
```

A source is contactable only after it exists in the `sources` table. Since Phase
3.1 the application copies the enabled platform catalog into that table when it
starts (`app/collectors/bootstrap.py`), so a fresh database can run without the
optional registration step; a source whose name the catalog does not know stays
a transport check with no collector, exactly as it behaved in Phase 2.

### Hardening (Phase 2.1)

Four properties were tightened after review, each documented in
[docs/engine.md](docs/engine.md):

- **The connection is pinned to the checked address.** The network policy
  resolves and validates a host, and the request path pins exactly those
  addresses on a custom aiohttp resolver for the duration of that hop. The
  connector cannot resolve the name a second time, so a DNS answer that changes
  between the check and the connection cannot redirect the socket. The URL keeps
  the host name, so `Host` and TLS SNI are unchanged, and the peer address of the
  established connection is read back and compared with the pinned set.
- **`Retry-After` is a deadline for the host.** It is enforced independently of
  `per_host_min_interval_seconds` (including when that interval is zero), on a
  monotonic clock, and a task cancelled while waiting leaves no reservation.
- **Dispatch is bounded.** One producer feeds a bounded queue (`task_queue_size`)
  and a fixed set of consumers; the number of live coroutines does not grow with
  the size of the investigation.
- **Interrupted runs are closed at startup.** After the schema revision is
  verified, investigations left `running` by a previous process become `failed`,
  their unfinished task rows become `interrupted` with a stated reason, and
  completed rows and findings are left untouched. Recovery never re-runs a task
  and a second pass changes nothing.

Limits come from the existing settings, not from new duplicates:
`max_concurrent_requests`, `per_host_max_concurrent`, `request_timeout_seconds`,
`connect_timeout_seconds`, `max_response_bytes`, `retry_max_attempts`,
`retry_base_backoff_seconds`, `retry_max_backoff_seconds`, `retry_statuses`.
Phase 2 adds `max_redirects`, `per_host_min_interval_seconds`,
`sse_heartbeat_seconds`, `sse_queue_size`, `sse_max_subscribers` and
`engine_shutdown_grace_seconds`. Phase 2.1 adds `task_queue_size`, the bound on
how much work may wait in the dispatch queue.

## Database and migrations

SQLite through `aiosqlite`, driven by SQLAlchemy 2 async. **Alembic is the only
authority over the schema.** The application never calls `create_all`, never
stamps and never migrates; it reads the revision the database records and
refuses to start unless that revision is the head it ships.

### Production migration workflow

```bash
./.venv/bin/alembic upgrade head            # apply every pending migration
./.venv/bin/alembic current                 # the revision the database is on
./.venv/bin/alembic downgrade -1            # roll back one migration
./.venv/bin/alembic downgrade base          # drop everything the migrations created
./.venv/bin/alembic history --verbose       # the migration chain
./.venv/bin/alembic revision --autogenerate -m "add column"
```

Point a command at a different database without editing a file:

```bash
./.venv/bin/alembic -x url=sqlite+aiosqlite:////tmp/scratch.db upgrade head
```

Otherwise the URL comes from `TRACE_DATABASE_URL` (or `.env`), and failing that
from the application default. Nothing in the repository contains a credential.
Downgrading removes schema objects only; the database file and its rows are not
deleted.

### Test database initialization

Tests never touch a real database file and never rely on the application to
build one. Each test gets a temporary SQLite file, the fixture runs the real
migration chain (`upgrade head`) through `app/db/migrations.py`, and only then
does the application start, because startup verifies the revision. That is why
the suite exercises the production path instead of a shortcut.

`Database.create_schema()` still exists, but only for tests that deliberately
need the pre-Alembic shape of a database (the adoption test) and for the
development utility below.

### Legacy database adoption

A database written before Alembic existed has the tables but no revision
history, so the application refuses to start it. Check the schema against the
chain, then record the revision once, by hand:

```bash
./.venv/bin/alembic stamp 72b110d04877     # mark the baseline as applied
./.venv/bin/alembic upgrade head           # apply what came after it
./.venv/bin/alembic current                # confirm the head
```

Rows are untouched: `stamp` writes one row into `alembic_version` and nothing
else. The application never performs this step for you.

### Startup verification

`app/db/schema_guard.py` classifies the database before anything is served:

| State | What it means | What startup does |
| --- | --- | --- |
| `missing_version_table` | no `alembic_version` table | refuses, names `alembic upgrade head` / `alembic stamp` |
| `no_revision` | the table exists, holds no row | refuses, names the head to stamp |
| `outdated` | a known revision that is not the head | refuses, prints current and expected revision |
| `unknown_revision` | a revision this code does not know | refuses, prints the known revisions |
| `current` | the head this code ships | starts, logs `schema_revision` |

The head comes from `app/db/schema_head.py`, which
`scripts/write_schema_head.py` generates from `migrations/`. Run that script
after adding a migration; `tests/test_migrations.py` fails if it is stale. This
is what lets startup check the revision without importing Alembic. Alembic itself
is in `requirements.txt`, because the local run and the container's start command
both apply the chain.

### Development utility

```bash
./.venv/bin/python scripts/dev_create_schema.py --url sqlite+aiosqlite:///./scratch.db
```

Creates the tables from the ORM metadata and stamps the head, for a throwaway
scratch database only. Never point it at a database whose contents matter.

### What the tests prove

`tests/test_schema_lifecycle.py` covers the reviewer's six cases: a fresh
database is usable after `upgrade head`; startup against an unmigrated database
fails and creates no tables; an outdated revision produces a clear error;
startup at head succeeds; an existing database is adopted with `stamp` and keeps
its rows; and the application package contains no schema mutation at all.
`tests/test_migrations.py` proves `upgrade head` matches the ORM metadata,
`downgrade base` removes it, and the confidence constraint holds at the storage
layer.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Liveness, version and a real database probe |
| POST | `/api/investigations` | Validate targets, persist an investigation |
| GET | `/api/investigations` | Paginated list, newest first |
| GET | `/api/investigations/{id}` | One investigation with targets and findings |
| GET | `/api/investigations/{id}/export?format=json\|pdf\|html&lang=en\|ar` | The report as a file, in either edition |
| GET | `/sample` | A sample report for a placeholder handle, so a reviewer can see the product |

Errors always return the same envelope:

```json
{"error": {"code": "not_found", "message": "...", "request_id": "...", "details": null}}
```

## The report surface (2026-12-06)

One canonical JSON body, three renderings, two editions.

- `GET /api/investigations/{id}/export?format=json` is the body: canonical bytes a
  reader can hash. `format=pdf` and `format=html` are built from it and print its
  SHA-256, so any file can be checked against the data it came from.
- The counts are computed once, in `build_body`, and read by every rendering through
  `app/results/report_view.py`. No rendering counts for itself.
- `lang=ar` is the Arabic edition of the PDF and the HTML file: right-to-left, Amiri
  embedded in the PDF (`app/web/fonts/`, SIL OFL), Western digits throughout, and
  identifiers, platform names and URLs left in Latin script. The Arabic strings are in
  `app/web/i18n/ar.py`; `tests/test_report_surface.py` fails if a key the report reads
  is missing there.
- `GET /sample` shows a complete report for the placeholder handle `example-user-0000`,
  labelled as a sample on the page, so a reviewer can see the product without running a
  scan. It stores nothing.
- The PDF is verified by eye: `pdftoppm -r 110 -png report.pdf page` and read the pages.
  Arabic that renders as disconnected letters or reversed order does not show up in a
  text extraction, so a text assertion is not a substitute for looking.

## Scope and ethics

Passive, public, unauthenticated sources only. No authentication bypass, no
CAPTCHA circumvention, no leaked or purchased databases, no aggressive
scraping. A matching username never establishes that two accounts belong to the
same person, and the API says so where confidence is exposed. See
`docs/decisions.md` for the reviewer decisions this project must keep.

## What this project refuses to do

Every row below is a decision with a reason behind it, not a feature that is
missing. The code has no path to any of them, and the last column says where the
reason is recorded.

| Refused | Why, in one line | Where it is recorded |
| --- | --- | --- |
| Breach data | It needs a paid feed, and the question of whether this project may hold and display breach records about people who did not ask to be in them has not been answered. | `docs/decisions.md`, Decision AA. The `haveibeenpwned` entry in `app/collectors/identifier_platforms.py` ships disabled with that reason. |
| Identity correlation | A public page naming a handle is evidence about the page, not about who is behind it, and no field in the schema could hold the claim. | `docs/decisions.md`, Decision C and Decision AA; `app/core/states.py` (`CONFIDENCE_SEMANTICS`) |
| Exposure scoring | A score is a judgement about a person built from facts that cannot carry it; the counted states, each with its own evidence, are the stronger claim. | `docs/decisions.md`, Decision AA |
| Password-reset probing | It is an active check against someone else's account system that can send mail to a person who never asked for it, and this build only reads published pages. | `docs/decisions.md`, Decision E (no unauthorised discovery or bypass). No such code path exists, so there is no separate record to point at. |
| Subdomain enumeration | It asks for hosts that were never published to be found, which is active discovery rather than the passive read every check here makes. | `docs/decisions.md`, Decision AA and Decision E |
| CAPTCHA and bot-protection bypass | A challenge is recorded as a blocked check and the check stops; a platform that cannot be read without defeating one is out of the catalog. | `docs/decisions.md`, Decision E; `docs/collectors/SECURITY_PRIVACY.md`; the `npm` and `twitch` entries in `EXCLUDED_PLATFORMS` |
| Platforms whose terms did not settle | Seventeen documented platforms are held until the operator answers the terms question, and no collector is written for them in the meantime. | `docs/collectors/PLATFORM_MATRIX.md`, Phase 3.6, "Held out until the user answers"; `docs/roadmap.md`, Phase 5 |

## Documentation

- `docs/architecture.md` - layers, packages, configuration and data flow
- `docs/architecture.dot`, `docs/architecture.png` - the diagram above and the source it is rendered from
- `docs/api.md` - endpoints, payloads and error codes
- `docs/decisions.md` - decisions carried forward to later phases
- `docs/collectors/` - the platform matrix, the detection policy, the security notes and the evidence rules

## Deployment

This repository is deployed on Render's free tier, from the `main` branch: a
push to `main` rebuilds and redeploys the service automatically, and nothing
has to be triggered by hand.

Two things about the free tier are worth knowing before you open the link:

- A free service sleeps after fifteen minutes without traffic. The first click
  after that waits up to about a minute while it starts, and Render shows its
  own loading page in the meantime. It is not broken; it is waking up.
- The service's local filesystem is discarded on every deploy, restart and
  sleep. The database therefore lives outside the service, in a managed
  PostgreSQL instance; `TRACE_DATABASE_URL` is set in the host's environment and
  never in this repository.

The start command applies the migration chain (`alembic upgrade head`) before
starting uvicorn, because the application refuses to serve a database that is
not at the schema head it ships.

### Run it in a container

```bash
docker compose up --build          # then http://127.0.0.1:8000/
```

The image is `python:3.12-slim` plus the pinned runtime dependencies: no test
suite, no evidence captures and no virtual environment inside it. Its start
command runs `alembic upgrade head` and then uvicorn, in that order, for the same
reason the deployed start command does. The database is a SQLite file on the
`trace-data` volume, so `docker compose down` keeps the investigations and
`docker compose down -v` does not. One worker, as above: the event bus behind the
live progress stream does not span processes.

## Python version

The project is pinned to Python 3.11. `pyproject.toml` requires 3.11 or newer, and
`.python-version` names 3.11 so a tool that reads it picks the right interpreter.

The tests do not pass on Python 3.10: two of the pinned wheels have no build for it, so
the install fails before a single test runs, and that failure reads like a test failure
rather than a version problem. Pin the interpreter instead of discovering this at the
end.

The deployed container image is `python:3.12-slim` and the Render service sets
`PYTHON_VERSION` explicitly, so the live site runs 3.12 while the project floor stays
3.11.

## What the numbers mean

The 88 platforms the statistics page reports are a written census, not the output of a
live scan: every row of `docs/collectors/EXCLUSIONS.md` was examined by hand and
recorded, and `phase3-evidence/exclusions.json` is generated from that table.

What a run can contact today, counted from the catalog objects rather than typed here:
14 username platforms with 13 enabled; 1 of 2 email lookups enabled (Gravatar on, Have I
Been Pwned off pending a paid API key); 0 of 1 phone lookups enabled (Twilio Lookup off).
The home page prints the same four numbers from the same code.
