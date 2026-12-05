# TRACE OSINT - Digital Footprint Intelligence Platform

An asynchronous, passive-OSINT investigation service for academic use. It
accepts a username, email address or phone number, and (from Phase 3) checks
public sources concurrently and reports what was observed.

**Current status: Phase 1 complete - backend foundation only.** There is no
platform scanner yet and the application never fabricates a finding.

## What exists today

| Area | State |
| --- | --- |
| Configuration (pydantic-settings, `.env`) | Implemented |
| Structured JSON logging with request ids | Implemented |
| Typed errors with one response shape | Implemented |
| Five result states (FOUND, NOT_FOUND, UNKNOWN, RATE_LIMITED, ERROR) | Implemented as a typed model |
| FastAPI app factory with lifespan | Implemented |
| `GET /api/health` | Implemented, with a real database probe |
| `POST /api/investigations` | Implemented, persists to SQLite |
| `GET /api/investigations` | Implemented, paginated |
| `GET /api/investigations/{id}` | Implemented |
| SQLAlchemy 2 async models, repositories, eager loading | Implemented |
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
./.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
curl -s http://127.0.0.1:8000/api/health | python -m json.tool
```

Interactive API documentation: <http://127.0.0.1:8000/docs>

Run with **one worker**. The in-process event bus used for live progress from
Phase 2 onwards does not span processes.

## Test

```bash
./.venv/bin/python -m pytest -q
```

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
scraping. A matching username never establishes that two accounts belong to
the same person, and the API says so where confidence is exposed. See
`docs/decisions.md` for the reviewer decisions this project must keep.

## Documentation

- `docs/architecture.md` - layers, packages and data flow
- `docs/api.md` - endpoints, payloads and error codes
- `docs/decisions.md` - decisions carried forward to later phases
