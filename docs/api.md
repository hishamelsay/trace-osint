# API reference (Phase 1.1)

Base path: `/api`. Interactive documentation: `/docs`, schema: `/openapi.json`.

## GET /api/health

```json
{
  "status": "ok",
  "app": "TRACE OSINT",
  "version": "0.1.0",
  "environment": "development",
  "uptime_seconds": 12.4,
  "database": {"status": "ok", "dialect": "sqlite"}
}
```

The database field is the result of a real `SELECT 1`. If it fails the endpoint
returns `503` with `code: "database_unavailable"`.

## POST /api/investigations

```json
{
  "label": "optional short label",
  "targets": [
    {"kind": "username", "value": "torvalds"},
    {"kind": "email", "value": "person@example.com"},
    {"kind": "phone", "value": "01001234567"}
  ]
}
```

Rules: 1-5 targets per request (the cap comes from the running application's
`max_targets_per_investigation`, so it is 400 `bad_request` rather than 422 when
exceeded), no duplicates after normalisation, unknown fields rejected. The
default phone region also comes from the running application. Values are
normalised before storage:

| Kind | Normalisation | Example |
| --- | --- | --- |
| username | strips a leading `@`, keeps case, 3-32 chars | `@Hisham.Elsayed` -> `Hisham.Elsayed` |
| email | validated, lower-cased | `A@Example.COM` -> `a@example.com` |
| phone | parsed with the configured default region, stored as E.164 | `01001234567` -> `+201001234567` |

Validation happens in two stages that answer with the same envelope: the shape
of the request is checked by Pydantic, and meaning - whether the identifier is
valid, whether two of them are the same after normalisation, which region a
national phone number belongs to - is checked against the application's own
settings.

`201 Created` returns the stored investigation, its targets and an empty
findings list. A new investigation is `pending`; nothing is scanned in Phase 1.

## GET /api/investigations?limit=50&offset=0

```json
{"items": [...], "total": 3, "limit": 50, "offset": 0}
```

## GET /api/investigations/{id}

Returns the investigation with targets and findings, or `404`.

## Errors

```json
{"error": {"code": "validation_error", "message": "...", "request_id": "...",
           "details": [{"field": "targets.0.value", "message": "...", "type": "value_error"}]}}
```

| Code | Status | Meaning |
| --- | --- | --- |
| `validation_error` | 422 | A field is malformed; `details` lists each one |
| `bad_request` | 400 | Valid but not allowed, e.g. too many targets |
| `not_found` | 404 | No such investigation |
| `rate_limited` | 429 | Reserved for source throttling in later phases |
| `upstream_error` | 502 | A dependency failed (infrastructure, not a finding) |
| `internal_error` | 500 | Unexpected failure; no internals are returned |

Every response carries `X-Request-ID`, and the same id appears in error bodies
and in the structured log line for that request.
