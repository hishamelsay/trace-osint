# Roadmap

What is left, what is already inside each phase, and what each one waits on. The
estimates are estimates in hours of focused work, not commitments, and they assume
the evidence a phase needs can be captured (a platform that answers, a documented
response shape) rather than assumed.

Status as of the commit that added this file.

> **Where this stands now, 2026-12-06.** The entries below are kept as they were
> written. Since then the demo gaps landed (history, diff, export, live progress),
> the server-rendered pages landed, and the export grew a PDF built from the same
> body. Phase 9 is partly there: the repository deploys on Render from `main` and
> now ships a Dockerfile and a compose file, while the runbook it asks for is still
> missing. The schema head quoted below has moved twice and is now
> `0010_audit_guard_jsonb`.

## Phase 4 - target-kind routing and operator identity: DONE

A source that cannot answer for a target kind never receives the value, and the run
records that it did not ask rather than leaving an empty result to be read as a
finding of absence. Every audit entry names the operator who asked.

## Demo gaps - history, diff, export, live progress: DONE (2026-12-05)

Four gaps between what the engine stores and what a person can see. The
specification is `TRACE_demo_gaps_spec-85c90143.md`, held outside the repository.
All four build from data that already exists and none needs a schema change. The
head was `0008_investigation_operator` when this was written and is
`0010_audit_guard_jsonb` now.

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
three kinds. Three identifier sources now exist and answer for those kinds:
`gravatar` and `haveibeenpwned` for an email address, `twilio_lookup` for a phone
number. All three ship with `enabled_by_default=False`, and none of them can report
an absence as `NOT_FOUND`.

Missing: the three are off by default, so a default build still has no source that
answers for an email or a phone. Gravatar waits for a reviewed run; the other two
need a key this build does not have, and breach data is deferred by Decision AA.
The rest of the phase is evidence first: find platforms that answer a lookup by
email or phone with a documented absence shape, capture the pair the way wave 2 was
captured, and only then write the collectors. It also needs the same terms decision
the username platforms are waiting on.

Estimate: 12-18h, and it is blocked on evidence rather than on code.

## Phase 6 - confidence scoring service: PARTIAL

Done: the column, its range constraint, the validation and the API exposure.

Missing: nothing computes a score. Today a finding carries a confidence only when a
collector sets one. The work is a scoring service with a documented rule per signal
strength, tests that pin each rule, and a decision about whether a score can change
for a stored finding or is frozen at collection.

Estimate: 6-10h.

## Phase 7 - server-rendered UI: DONE (2026-12-05)

Scope, decided and built: FastAPI plus Jinja2 templates, no React, no build step, no
second source of truth. The pages render what the API already returns: the home page
and its search card, the investigation list, one investigation as a report, its live
progress, its audit trail, the difference between two runs, and the standalone
document.

## Phase 8 - reporting inside the application: DONE for the export and the PDF

Done: a PDF for a person and a JSON record, tied by a SHA-256, and the HTML document
built from the same canonical body. All three carry the sections the phase asked for
- the targets, what was asked and not asked, the findings with their evidence, and
the audit trail - because all three are rendered from one body rather than from
their own queries.

Still open: an Arabic edition, below.

## Phase 9 - packaging, deployment and runbook: PARTIAL

Done: the repository deploys on Render from `main`, the start command applies the
migration chain before serving, the configuration is documented in `.env.example`
and the README, and a Dockerfile with a compose file runs the whole thing with one
command.

Missing: the runbook - what an operator does when a source is disabled, a run is
stuck, or the schema head is mismatched. The hosting question is answered (Render);
whether authentication is in scope before it is exposed anywhere is not.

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
