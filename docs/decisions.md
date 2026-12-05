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
