# Roadmap

What is left, what is already inside each phase, and what each one waits on. The
estimates are estimates in hours of focused work, not commitments, and they assume
the evidence a phase needs can be captured (a platform that answers, a documented
response shape) rather than assumed.

Status as of the commit that added this file.

## Phase 4 - target-kind routing and operator identity: DONE

A source that cannot answer for a target kind never receives the value, and the run
records that it did not ask rather than leaving an empty result to be read as a
finding of absence. Every audit entry names the operator who asked.

## Demo gaps - history, diff, export, live progress: NOT STARTED

Four gaps between what the engine stores and what a person can see. The
specification is `TRACE_demo_gaps_spec-85c90143.md`, held outside the repository.
All four build from data that already exists and none needs a schema change; the
schema head is 0008_investigation_operator, so a later one would be 0009.

- **History** (route fix, ~2h): `finding_changes` already stores the evidence text
  and the URL on both sides; `ObservationChangeOut` leaves them out.
- **Diff between two runs** (~6-8h): a join on target kind, target value and source
  id, with the evidence text excluded from the comparison because it carries
  timings. Must show a FOUND that became ERROR, RATE_LIMITED or UNKNOWN as not
  comparable rather than as a disappearance, and a platform one run did not ask as
  only-in-one-run rather than as NOT_FOUND.
- **Export** (~8-10h): JSON as the full record plus a PDF for a person, tied by a
  SHA-256, with the audit trail paged past its 200-row default, and the export
  itself audited as `investigation.exported` (no migration needed).
- **Live progress** (~4-6h): `/progress` and the SSE route exist and `engine_tasks`
  already stores which target, which platform and what answer; no route reads it.

Two things the specification itself did not verify, and that are checked before
anything is built on them: it did not run the code or the tests, and it did not
trace the SSE task-event hook end to end.

## Phase 5 - email and phone modules: PARTIAL

Done: both kinds are validated, normalised (email lowercase, phone to E.164) and
routed; the plan refuses to send a kind a source cannot answer; the API accepts all
three kinds.

Missing: no platform in the catalog declares an email or phone detection shape, so
no source can currently answer for either kind. The work is evidence first: find
platforms that answer a lookup by email or phone with a documented absence shape,
capture the pair the way wave 2 was captured, and only then write the collectors.
It also needs the same terms decision the username platforms are waiting on.

Estimate: 12-18h, and it is blocked on evidence rather than on code.

## Phase 6 - confidence scoring service: PARTIAL

Done: the column, its range constraint, the validation and the API exposure.

Missing: nothing computes a score. Today a finding carries a confidence only when a
collector sets one. The work is a scoring service with a documented rule per signal
strength, tests that pin each rule, and a decision about whether a score can change
for a stored finding or is frozen at collection.

Estimate: 6-10h.

## Phase 7 - server-rendered UI: NOT STARTED

Scope, decided: FastAPI plus Jinja2 templates, four screens and no more - the
investigation list, live progress while a run is going, the difference between two
runs, and an export button. No React, no build step, no second source of truth: the
templates render what the API already returns.

Sequenced after the diff and the export exist as endpoints, because the UI only
renders them, and the progress screen is the UI for the live-progress gap.

Estimate: 8-10h.

## Phase 8 - reporting inside the application: PARTIAL after the export

Done once the export exists: a PDF for a person and a JSON record, tied by a
SHA-256.

Missing: a templated report with sections (targets, what was asked and not asked,
findings with their evidence, the audit trail), rather than a dump of one run.
`reportlab` and `jinja2` are already pinned.

Estimate: 6-8h on top of the export.

## Phase 9 - packaging, deployment and runbook: NOT STARTED

Missing: packaging, a deployment story (one process, one database, the migrations
run at start), configuration documented as an operator would need it, and a runbook
for the things that go wrong (a source disabled, a run stuck, the schema head
mismatched).

Estimate: 6-10h, and it needs decisions that are not mine: where it is hosted, and
whether authentication is in scope before it is exposed anywhere.

## What nothing depends on, and what blocks

- Phases 6, 8 and 9 are independent of each other.
- Phase 7 needs the diff and export endpoints from the demo gaps.
- Phase 5 needs captured evidence and the terms decision; it cannot be estimated
  honestly until a platform is found that answers for an email or a phone.
- The 17 terms-restricted platforms stay held until that decision arrives; nothing
  above unblocks them.

## Arabic report edition (not scheduled, not promised)

An Arabic edition of the HTML and PDF report (`?lang=ar`) is real work rather than a
string swap: the layout is left-to-right throughout, and an Arabic page needs the
direction reversed, the numerals and dates reconsidered, and the result checked for
overflow and truncation one page at a time. The strings can be moved to one place per
template without touching the markup logic, and the pages are built so that stays
possible; the layout work is what has to be estimated, and it has not been. It is not
promised for any date.
