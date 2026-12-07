# API reference

Started in Phase 1.1 and extended with each phase that added a route; every
section says which phase it came from. The interactive schema at `/docs` is
authoritative for payloads.

Base path: `/api`. Interactive documentation: `/docs`, schema: `/openapi.json`.

## GET /api/health

```json
{
  "status": "ok",
  "app": "TRACE OSINT",
  "version": "1.0.0",
  "environment": "development",
  "uptime_seconds": 12.4,
  "database": {"status": "ok", "dialect": "sqlite"}
}
```

The database field is the result of a real `SELECT 1`; if it fails the endpoint
returns `503` with `code: "database_unavailable"`. `version` is
`TRACE_APP_VERSION`, defaulting to `1.0.0`.

## POST /api/investigations

```json
{
  "label": "optional short label",
  "operator": "optional name of the person asking",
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

`operator` records who asked for the investigation. It is normalised (runs of
whitespace become one space) and limited to 1-32 characters of letters, digits,
space and `. _ @ + -`, starting with a letter or digit; anything else is a 422
with `details[0].field == "operator"`. The limit is not cosmetic: the name is
written into audit sentences, and a name that could carry punctuation or a line
break could imitate the rest of a sentence. The width is the audit log's actor
width, so a name the API accepts is always a name the log can record. When `operator` is omitted or blank
the investigation is recorded as `unattributed`, which is what the audit log then
says - it does not name a person it was never told about. Every audit entry
written for the investigation carries the same value as its actor, so the log
answers who as well as what and when.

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


## Engine endpoints (Phase 2)

### POST /api/investigations/{id}/run

Starts a run. `202` with the initial progress. `404` when the investigation does
not exist, `409` when it is already running or the engine is shutting down.
Creating an investigation never starts one.

```json
{"investigation_id": "...", "status": "pending", "total_tasks": 2, "completed_tasks": 0,
 "successful_tasks": 0, "failed_tasks": 0, "cancelled_tasks": 0, "interrupted_tasks": 0,
 "skipped_pairs": 0, "not_asked_targets": 0, "current_source": null, "progress_percent": 0,
 "started_at": "2026-12-05T03:00:00+00:00", "last_update": "2026-12-05T03:00:00+00:00"}
```

`skipped_pairs` and `not_asked_targets` are the plan saying what it did not do. A
pair is skipped when the source cannot answer for that target kind, and a target
is not asked when no approved source can check its kind at all; neither was sent
anywhere, so neither is counted as failed or cancelled. They come from the run's
own start entry, so a finished investigation still reports them.

`interrupted_tasks` counts task rows that startup recovery closed because a
previous process stopped mid-run. They are terminal, so they count as completed,
but they are not counted as successful and they are not the same as cancelled.

### POST /api/investigations/{id}/cancel

Cancels the active run and returns the final progress. Tasks that never ran are
counted as cancelled, and the persisted task rows are marked cancelled.

### GET /api/investigations/{id}/progress

The same shape. While the run is active the numbers come from the live tracker;
afterwards they are rebuilt from the `engine_tasks` rows.

### GET /api/investigations/{id}/events

`text/event-stream`. Events: `snapshot` (first), `progress` (per task
transition), `heartbeat` (when quiet), `done` (terminal; the stream then ends).
A finished investigation delivers `snapshot` and `done` and closes. `429` when
the investigation already has `sse_max_subscribers` streams.

## Identifiers in responses (2026-12-07)

A response anyone can read is a directory. Every route that returns an identifier
as data - `GET /api/investigations`, `GET /api/investigations/{id}`,
`GET /api/investigations/{id}/tasks`, `GET /api/investigations/{id}/diff/{other}`,
`GET /api/scan/{id}` and `GET /api/observations` - shortens a phone number or an
email address the way the public history page does, through the same
`app.web.masking.mask_identifier`:

| Kind | Shown as | Example |
| --- | --- | --- |
| phone | a third of its digits at each end, at least four at the front and three at the back | `+201099075348` -> `+2010...5348` |
| email | the first letter of the local part and the domain | `hisham@example.com` -> `h***@example.com` |
| username | unchanged, because a username is not private in the same way | `octocat` -> `octocat` |

Three things are deliberately left in full. `POST /api/investigations` echoes the
value the caller has just sent, so shortening it would hide nothing. The run page,
the report and the HTML/PDF export name the identifier, because a report that will
not say what it is about is useless. And the stored row is untouched: this is a
display change on the way out, not a redaction, so the database still holds the
value for a reader with the database.

## Source selection (Phase 3.1)

`POST /api/investigations` accepts an optional `sources` list:

```json
{
  "targets": [{"kind": "username", "value": "alice"}],
  "label": "optional",
  "sources": ["github", "gitlab"]
}
```

| Rule | Behaviour |
| --- | --- |
| Omitted | the run covers every source the engine can contact (the pre-3.1 behaviour) |
| Names are matched case-insensitively | stored in the registry's spelling, so `GitHub` and `github` cannot become two selections |
| Unknown name | `422`, field `sources.N`, message names the registered sources |
| Registered but disabled (e.g. `reddit`) | `422`, field `sources.N`, message says it is disabled |
| Registered but with no base URL | `422`, message says the engine cannot contact it |
| Empty list, blank name or duplicate | `422`: the list is refused rather than guessed at |
| Stored as `null` | the investigation asked for no particular set, i.e. all sources |

The selection is applied when the run is planned, so a run contacts exactly the
sources it named. `selected_sources` is returned on the investigation resource.

## Observation history (Phase 3.4, extended 2026-12-05)

### GET /api/observations/{id}

The canonical answer for one (source, identifier) pair, how many times it has been
observed, why it carries the confidence it does, and every earlier answer that
differed from it.

Each change carries both sides in full: `previous_evidence_summary`,
`new_evidence_summary`, `previous_public_url`, `new_public_url`, the state,
verification status and confidence on each side, the run behind each side
(`previous_investigation_id`, `investigation_id`), and `fields_changed`, which names
whichever of `state`, `verification_status` and `confidence` moved.

Two rules a reader should know:

- **A change row is written only when state, verification or confidence moves.**
  Evidence text and URL are recorded beside a change, never used to decide one,
  because they carry durations and attempt counts. So this history is not a complete
  record of every difference: a platform whose URL changed while the answer stayed
  the same produced no row, by design.
- **A redacted earlier answer is not UNKNOWN.** When the earlier side belonged to a
  deleted investigation, its content is gone: every `previous_*` field is null,
  `previous_redacted` is true, and `previous_observed_at` is null. UNKNOWN is a real
  answer this system records, and a client must not render one as the other.

### GET /api/observations?target_kind=&target_value=

Every source's stored answer for one identifier, each with `change_count`. This is
the way into the history without already holding a finding: a reader asks what the
sources have said about a handle, not which run happened to see it first. An
identifier nobody has answered returns `count: 0` and an empty list, not a 404.

## Run comparison (2026-12-05)

### GET /api/investigations/{a}/diff/{b}

Compares two runs row by row: one row per identifier and platform, joined on that
pair. Query: `only_changes=true` drops the rows that did not move.

```console
$ curl -s 'http://127.0.0.1:8000/api/investigations/inv_a/diff/inv_b?only_changes=true'
{
  "a": {"id": "inv_a", "label": null, "operator": "hisham", "status": "completed", "started_at": "..."},
  "b": {"id": "inv_b", "label": "recheck", "operator": "hisham", "status": "completed", "started_at": "..."},
  "complete": true,
  "summary": {"changed": 1, "not_comparable": 0, "only_in_a": 0, "only_in_b": 0, "unchanged": 11},
  "rows": [
    {
      "kind": "username", "value": "octocat", "source_id": 1, "source_name": "github",
      "row_class": "changed",
      "a": {"state": "FOUND", "verification_status": "VERIFIED", "confidence": 0.95, "public_url": "https://github.com/octocat"},
      "b": {"state": "NOT_FOUND", "verification_status": "VERIFIED", "confidence": 0.9, "public_url": "https://github.com/octocat"},
      "fields_changed": ["state"], "reason": null
    }
  ]
}
```

What a row may say, and why:

| `row_class` | Meaning |
| --- | --- |
| `changed` | Both runs reached a definitive answer (`FOUND` or `NOT_FOUND`) and a compared field moved. `fields_changed` names them. |
| `not_comparable` | At least one side is `UNKNOWN`, `RATE_LIMITED` or `ERROR`. A failed check is not an answer, so nothing is claimed and `fields_changed` is empty. |
| `only_in_a` / `only_in_b` | One run has a finding for the pair and the other does not. This is never reported as `NOT_FOUND`; `reason` says what the other run's own record explains. |
| `unchanged` | Both sides reached the same definitive answer. |

`reason` is read from stored facts and never guessed: the other run's
`selected_sources`, the task rows its plan created, and the targets its plan
recorded as not asked. When none of them explains the gap it says
`unknown: the run has no finding and no record explaining why`.

`complete` is `false` when either run has not finished or was cancelled. A partial
run has missing pairs that are not evidence of absence, and the response says so
rather than leaving a reader to infer it.

The compared fields are `state`, `verification_status`, `confidence` and
`public_url`. Evidence text is deliberately not compared: it carries durations and
attempt counts, so comparing it would mark every row changed. This is the same rule
the observation history follows.

Errors: `422` with code `same_investigation` when both ids name the same run, and
`404` for an unknown or deleted id.

## Checks of one run (2026-12-05)

### GET /api/investigations/{id}/tasks

One row per target and platform: what the engine recorded for that check, including
the HTTP status and the error when there was one. A page uses it to name the platform
that failed rather than only counting failures.

```console
$ curl -s http://127.0.0.1:8000/api/investigations/inv_a/tasks
{"items": [{"target": {"kind": "username", "value": "octocat"}, "source": "github",
            "status": "completed", "http_status": 200, "error": null,
            "finding_state": "FOUND", "attempts": 1}], "total": 1}
```

`status` is the engine's own vocabulary: `pending`, `running`, `completed`, `failed`,
`cancelled`, `interrupted`. A run that never started has no rows, and `404` means the
investigation itself does not exist.

## Registered platforms (2026-12-05)

### GET /api/sources

Every registered source row, with whether the engine will contact it and which target
kinds it can answer for.

```console
$ curl -s http://127.0.0.1:8000/api/sources | jq '{registered, admitted, first: .items[0]}'
{"registered": 12, "admitted": 12,
 "first": {"id": 1, "name": "github", "category": "code_hosting", "enabled": true, "kinds": ["username"]}}
```

`registered` counts the rows; `admitted` counts the ones the engine will contact. A
page that shows "how many sites" must show `admitted` from this route: a number in a
template would be a claim the code cannot support the moment a platform is added,
disabled or held. A platform the catalog holds back is not registered at all, so it
does not appear here.

## Scan adapter (2026-12-05)

The incoming frontend was built against a different backend: one target per request,
its own field names, its own error body. `POST /api/scan` and `GET /api/scan/{id}`
map that contract onto this one. They own no rules: a scan is an investigation, and
every number is read from the same rows the rest of the API reports.

```console
$ curl -s -X POST http://127.0.0.1:8000/api/scan -H 'content-type: application/json' \
    -d '{"target": "octocat", "consent": true}'
{"id": "inv_...", "kind": "username"}          # 202
```

- `state` is `running`, `done` or `error`. A cancelled or failed run is `error` with a
  sentence in `error`, because `done` would be a lie and `running` would hang the
  screen. `found` and the per-result `level` are computed server-side.
- `results[].status` is `found`, `not_found` or `unknown`. A rate limit or a transport
  error is `unknown` with the reason in `note`, never `not_found`.
- `phone` is present only for a phone scan, and carries libphonenumber offline
  metadata with its `disclaimer` (Decision B). It is reference data, not a live check.
- `also_local` and `internetdb` are refused with a 400 sentence when true: this build
  has neither, and ignoring a switch the user turned on would be worse than refusing.
- `consent` is required and must be `true`. It is the interface's own sentence, word
  for word: "This is my own account, or the owner agreed to this check." A request
  without it, or with it `false`, is refused with `400` and that same sentence in
  `error`, and nothing is stored: an unticked box is not stored as `false`, it is a
  request that never became a run. When it is given, the investigation keeps
  `consent_declared` and `consent_declared_at` (UTC), and the audit entry says the
  operator **declared** the basis. The system cannot check the declaration, and no
  entry says it did.
- Absent on purpose, not null and not zero: `score`, `identity`, `email`,
  `phone_external`, `derived_username`. See Decision AA.

### The domain panel

For an email scan, one registry question about the address's domain:

```console
$ curl -s http://127.0.0.1:8000/api/scan/inv_.../domain
{"name": "rdap", "cat": "domain", "status": "found", "domain": "example.com",
 "url": "https://rdap.verisign.com/com/v1/domain/example.com", "http_status": 200,
 "note": "The RDAP service at rdap.verisign.com answered 200 for example.com. ...",
 "record": {"handle": "2336799_DOMAIN_COM-VRSN", "statuses": [...], "dates": {...},
            "nameservers": [...], "registrar": "..."},
 "disclaimer": "RDAP is the registration data a registry publishes. It does not say who
                owns a domain, and a record here is not a finding about the person who
                registered it.", ...}
```

- `status` is `found`, `not_found` or `unknown`, in the same vocabulary as the scan's
  own rows, and the row shape is the same, so the interface can render it as a result.
- The URL is built from `app/data/rdap_bootstrap.json`, the IANA bootstrap file
  (https://data.iana.org/rdap/dns.json, publication date carried in the payload as
  `bootstrap_publication`). Only https bases are used. A TLD the bootstrap does not
  name is refused with a sentence and **no request is made**; a TLD that publishes
  only plain http is refused the same way.
- Redirects are not followed: `rdap.org` answers `302` for a `.com` name, and following
  it would mean trusting a destination the bootstrap never named. A 3xx is `unknown`
  with the status in the sentence.
- A 404 is the registry saying it holds no record of the name. A 429 or a 5xx is
  `unknown` with its status, never `not_found`. A body that will not parse is `unknown`.
- `record` is what the registry published, field for field. It is not a score, it is
  not ownership, and the `disclaimer` says so.
- The route is a read that asks the network once when called. It writes nothing and
  changes no row.

### Streaming events, for the frontend

The live stream is Server-Sent Events at `GET /api/investigations/{id}/events`. It is
advisory: the queue is bounded and events can be dropped, so a client must re-read the
progress route after `done` and on reconnect.

| event | payload |
| --- | --- |
| `snapshot` | the full `ProgressOut` at subscribe time |
| `progress` | the same shape, updated counters, `current_source` |
| `done` | the terminal `ProgressOut`; the stream then closes |
| `heartbeat` | keep-alive comment |

There is no per-result event yet: the counters are authoritative and the named rows
come from `GET /api/investigations/{id}/tasks` or `GET /api/scan/{id}`. A WebSocket is
not provided and is not planned; the frontend should consume SSE.

<<<<<<< HEAD
## Routes added after this reference was last revised

Listed so a reader of this file knows they exist; `/docs` carries their schemas.

| Method | Path | Purpose |
| --- | --- | --- |
| DELETE | `/api/investigations/{id}` | Removes the run, its targets, its findings and its queued task rows in one transaction. An observation shared with another run is kept, and the audit log keeps a tombstone rather than a hole. |
| GET | `/api/investigations/{id}/export?format=json\|pdf` | The canonical JSON body, or a PDF built from the same body. The SHA-256 of the returned file is in the `X-Export-SHA256` header and in the audit entry; a run that has not finished is refused with `409`. |
| GET | `/api/investigations/{id}/audit` | The audit entries written for one run, newest first. |
| GET | `/api/audit?limit=&offset=` | The newest entries across every investigation, with the total count. |
| GET | `/api/audit/actions` | The closed vocabulary of audit actions, each with a plain-language description. |
| GET | `/api/sources/catalog` | Every catalog entry, including the ones that ship disabled, with the reason for the state it is in. |
=======
## Report export (2026-12-06)

`GET /api/investigations/{id}/export?format=json|pdf|html&lang=en|ar`

One canonical JSON body, three renderings, two editions. The JSON is the body itself:
sorted keys, fixed separators, UTF-8, one trailing newline, so the same run exported
twice produces the same bytes. The PDF and the HTML file are built from that body and
both print its SHA-256, so a file someone saved can be checked against the JSON it came
from.

| Format | Media type | What it is |
| --- | --- | --- |
| `json` | `application/json` | The canonical body: investigation, progress, plan, `summary`, `audit`, `not_checked`, `disclaimer` |
| `pdf` | `application/pdf` | A4, one section per outcome, the recorded evidence and what it does not cover, the action log, method, limits |
| `html` | `text/html` | One complete file: the stylesheet inlined, no request to any server, opens offline |

- `lang=ar` renders the Arabic edition of the PDF and the HTML file. The JSON body is
  the same in both, because it is the data. The Arabic PDF embeds Amiri
  (`app/web/fonts/`, SIL OFL) and is shaped and ordered right to left by ReportLab's
  HarfBuzz support; identifiers, platform names and URLs stay in Latin script.
- `X-Export-SHA256` is the hash of the returned file, and the audit entry written
  before the file is handed over records the same hash, the format and the language.
- A run that has not finished is refused with 409. A deleted investigation exports its
  audit log alone, in JSON; the PDF and the HTML file refuse with a sentence that says
  why rather than printing an empty report.
- `summary` is computed once, in `build_body`, and every rendering prints those numbers.
  No rendering counts for itself, which is what `tests/test_report_surface.py` checks.

Pages that render the same document without the download header:

| Path | What it is |
| --- | --- |
| `GET /investigations/{id}/document?lang=en|ar` | The document, served inline |
| `GET /sample`, `/sample/ar` | A complete sample report for the reserved placeholder handle `example-user-0000`, labelled as a sample on the page |
| `GET /sample/pdf`, `/sample/ar/pdf` | The same sample as a PDF |

The sample is a fixture built by `build_body` (`app/results/sample.py`): visiting it
creates no investigation and writes no row.
>>>>>>> report surface: HTML export, Arabic edition, sample report
