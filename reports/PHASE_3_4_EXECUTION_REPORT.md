# Phase 3.4 execution report

Parent commit: `ad53a5e654547227692b7b445d26216a7f267c96`. Five items from the fourth audit, one commit. Evidence in
`phase3-evidence/phase34/`.

## Which of the five needed a design change

Two: **item 2** (append-only) and **item 4** (deletion scope). Both needed storage that
did not exist - a database-level guard, and provenance columns that say which run wrote
an answer - so neither could be closed by tightening a condition. Items 1, 3 and 5 were
fixes; item 3 did change a catalog verdict (mixcloud), which I call out below.

## 1. The confidence explanation is composed from the row

`app/results/explain.py` now takes `state`, `verification`, `confidence`,
`evidence_summary` and `platform`, and composes the sentence from them:

* the basis is chosen from a documented table keyed on state + verification + score, so
  0.50 means "the same host answers a route that does not exist with that same shape"
  only when the state is `NOT_FOUND` with indicator evidence, and means "a page
  mentioned the identifier" only when the state is `FOUND`;
* the stored evidence sentence is quoted in the explanation (`evidence` is also a new
  field on the API response), so a reader can see what the sentence rests on;
* a result with no evidence sentence says the evidence is missing instead of explaining
  the number, and `evidence_summary` is a required keyword: omitting it raises
  `TypeError`, which a test pins;
* a score that matches no documented class for its state is reported as a disagreement
  ("the documented score for this state is 0.95"), not explained away.

Tests reproduce both of the reviewer's cases explicitly: a GitHub absence at 0.50 is not
explained as a page mention, and a `FOUND` result at 0.90 is not explained as an absence.
`tests/test_confidence_explanation.py` is now 16 tests.

## 2. Append-only, enforced in the database

The ORM guard was not enough: a bulk `UPDATE` through the session never reached it, and
an authorised redaction could write any sentence. Migration
`0006_audit_guard_and_change_provenance` adds two SQLite triggers (and the PostgreSQL
equivalent):

* `audit_log_no_update` aborts any update that is not a complete tombstone transition:
  `redacted_at` set for the first time, `summary` equal to the fixed sentence, `subject`
  and `detail` empty, `redacted_reason = 'investigation_deleted'`, and action, actor,
  investigation id and creation time unchanged;
* `audit_log_no_delete` aborts every delete.

The fixed sentence now lives in `app.db.models.AUDIT_TOMBSTONE_SUMMARY`; the model guard
refuses any other sentence or any leftover content, and a test asserts the migration's
frozen copy equals the model's. `redact_for_investigation` refuses an investigation that
still exists - redaction is the deletion path's step, not a general edit.

## 3. The route probe measured the wrong thing for seven platforms

Corrected and re-run live: `phase3-evidence/phase34/` (the 3.2.4 capture is untouched as
the record of what was measured then). The bogus route is now the account URL's path plus
one undefined segment, with the query dropped - appending to `?acct={value}` only
repeated the absence lookup with a different value, which is why devto and mastodon
first looked "identical". The site root is still captured, for comparison only.

| platform | account 404 | bogus route, same prefix | verdict |
| --- | --- | --- | --- |
| github | 404 | 404 application/json | shared: indicator |
| codeberg | 404 | 404 text/plain | distinct: verified |
| devto | 404 | 404 text/html | distinct: verified |
| dockerhub | 404 | 404 application/json | distinct: verified |
| mastodon | 404 | 404 */* | distinct: verified |
| chesscom | 404 | 404 application/json | distinct: verified |
| lichess | 404 | 404 text/html | distinct: verified |
| mixcloud | 404 | 404 text/javascript | distinct: verified |
| gitea | 404 | 404 text/plain | distinct: verified |

Two verdicts changed. **mixcloud is verified again**: its route 404 says
`Upload does not exist.` where its account 404 says `User does not exist.`, and the
declared rule pins that message. **GitHub stays an indicator**: same JSON object,
whitespace only. The test that reads the evidence recomputes the verdict from the
recorded bodies, so the catalog cannot drift from the capture.

## 4. Deletion reaches the change history

The reviewer's finding: "it was FOUND before it was deleted" survived in another
investigation's `finding_changes` row. Storage that did not exist was needed, so
migration 0006 adds `finding_observations.last_investigation_id` and
`finding_changes.previous_investigation_id` (written on every observation), and makes
`previous_observed_at` nullable. Deleting a run now:

* clears the state (to `unknown`), verification, score, evidence, URL and timestamp of
  every change row whose earlier answer came from it, and stamps `previous_redacted_at`;
* deletes the change rows that run recorded itself;
* clears the run's id from the observations it last wrote.

The surviving run's own answer in the same row is untouched, which the tests assert.

## 5. The downgrade refuses rather than destroys the log

The 0005 downgrade counts `audit_log` first and raises with the row count if it is not
empty. Verified by running it (captured in `migration_0006_cycle.txt`): the downgrade
stops with `audit_log holds 1 row(s)`, and after a deliberate `DELETE FROM audit_log` the
same downgrade runs cleanly.

## Tests, migrations and docs

* Full suite: 1511 passed, 4 skipped, 1 warning in 50.29s
* Unit subset (`-m "not integration"`): 1402 passed, 4 skipped, 109 deselected, 1 warning in 22.67s
* Migration cycle captured in `phase3-evidence/phase34/migration_0006_cycle.txt`:
  upgrade head, triggers present, downgrade to 0005 (triggers gone, columns gone),
  upgrade head again, then the refusal.
* Docs: `DETECTION_RELIABILITY.md` (the route section is rewritten, the 3.2.4 capture
  marked superseded), `PLATFORM_MATRIX.md`, `EDGE_CASES.md`.

## Known limits

* The PostgreSQL trigger path is written and reviewed but has only been run on SQLite;
  the project's tests and deployments are SQLite. Say if it must be proven on PostgreSQL
  before the first push.
* A scrubbed change row keeps `previous_state = unknown` rather than a "deleted" token,
  because `unknown` is an existing state that means exactly "no conclusion". The
  `previous_redacted_at` stamp says why it is there.
