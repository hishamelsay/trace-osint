# Phase 3.3 execution report - audit log, deletion, deduplication, confidence explanation

Working tree: branched from `cd8b870`, stashed while 3.2.1 - 3.2.3 were fixed, restored
on top of `26c8f6b` (Phase 3.2.3). **Not committed**: the assignment is review-first.

## The assignment, verbatim

> Scope is the four gaps that came out of his project plan, and nothing else:
> 1. An audit log: append-only, one entry per investigative action, with what was
>    asked, which platform was probed, what came back, and what was stored. It has
>    to be readable without the code.
> 2. Deletion: a way to delete one investigation and everything derived from it,
>    with the audit log keeping a tombstone rather than the content.
> 3. Cross-investigation deduplication: the same handle probed twice does not
>    create two conflicting stored records, and a re-probe that returns something
>    different is recorded as a change with both observations, not as an overwrite.
> 4. Per-result confidence explanation: every stored result can say, in plain
>    language, which evidence produced its confidence and what was missing.
>
> Constraints that carry over: the Phase 3.1 rule on platform-written strings, no
> new platform admitted without a captured observation, no schema change without a
> migration, reddit stays disabled, soundcloud stays excluded.

## What is implemented and verified

**1. The audit log.** New table `audit_log` (migration `0005_audit_and_observations`),
one row per investigative action, with a closed action vocabulary in `app/audit.py`:
`investigation.created`, `investigation.run_started`, `investigation.cancelled`,
`investigation.deleted`, `probe.recorded`, `probe.changed`. Every entry carries a
sentence written from the system's own words, a `subject` (`username 'alice' on
github`), and a `detail` object with the structured fields, so a reader needs
neither the code nor the log's own format. Readable over HTTP: `GET /api/audit`
(newest first, paged), `GET /api/audit/actions` (the vocabulary with a plain
description of each), `GET /api/investigations/{id}/audit`.

Where entries are written, and in which transaction:

| Action | Written from | Transaction |
| --- | --- | --- |
| investigation.created | `POST /api/investigations` | same transaction as the investigation |
| investigation.run_started | engine `_set_status(RUNNING)` | same transaction as the status change |
| probe.recorded / probe.changed | `SourceWorker._persist` | same transaction as the finding and the observation |
| investigation.cancelled | engine, after the stop is persisted and the counters reconciled | immediately after, own transaction; failure logged |
| investigation.deleted | `DELETE /api/investigations/{id}` | same transaction as the tombstone |

Append-only is enforced on the model, not by convention: a `before_update` listener
raises unless the change is the redaction, and a `before_delete` listener raises
always. Tests: `test_an_entry_cannot_be_rewritten`, `test_an_entry_cannot_be_deleted`,
`test_a_redaction_clears_content_and_keeps_the_record`,
`test_a_redaction_cannot_change_what_happened`.

**2. Deletion.** `DELETE /api/investigations/{id}` removes the investigation, its
targets, findings, task rows and the observations only it owned; an observation
another investigation still points at is kept and counted
(`observations_kept` / `observations_removed` in the response). The audit log's
entries for that investigation are redacted in place - the sentences, counts and
actions stay, the content goes - and a new `investigation.deleted` tombstone entry
records what was removed and how many entries were redacted. Tests:
`test_a_shared_observation_survives_a_deletion`, `test_deleting_redacts_the_audit_entries_and_appends_a_tombstone`,
`test_the_api_deletes_and_reports_what_it_removed`.

**3. Cross-investigation deduplication.** A new canonical table
`finding_observations`, unique on `(source_id, target_kind, target_value)`, holds the
one record of what a platform answered for a handle, with `first_observed_at`,
`last_observed_at` and `observation_count`. Probing the same handle in a second
investigation updates that row's count and timestamp instead of creating a second
conflicting record. A re-probe whose state, verification or confidence differs
writes a `finding_changes` row carrying both sides (`previous_*` and `new_*`), and
the audit entry says "was NOT_FOUND and is now FOUND ... nothing was overwritten".
Tests: `tests/test_dedup.py`.

**4. Confidence explanation.** `app/results/explain.py` turns a stored result into
plain language: the score, the evidence that produced it (`basis`), what was
missing when no score exists (`missing`), and a summary that always carries the
project's confidence rule. Exposed on every finding as `confidence_explanation` in
`GET /api/investigations/{id}/findings`. Tests:
`tests/test_confidence_explanation.py` (scored, indicator, inconclusive, and the
never-claims-identity rule).

**Constraints kept.** No platform added; the catalog is untouched by 3.3. The Phase
3.1 rule holds in the log: the only caller-supplied text in a sentence is the
identifier the user asked about, and a platform's own words never appear - the
`probe` entry describes the state with a fixed phrase per state. Reddit stays
disabled and soundcloud stays excluded. The schema change is migration `0005`, and
`app/db/schema_head.py` is regenerated to match, so startup verification passes.

## Test count before and after

| Run | Before (`cd8b870`, when 3.3 started) | After (working tree on `26c8f6b`) |
| --- | --- | --- |
| full suite | 1345 passed, 4 skipped | **1477 passed, 4 skipped** |
| `-m "not integration"` | 1290 passed, 4 skipped, 55 deselected | 1384 passed, 4 skipped, 93 deselected |

The 3.3 work adds 38 tests in four modules: `test_audit_log.py` (14),
`test_dedup.py` (7), `test_deletion.py` (6), `test_confidence_explanation.py` (11).
The rest of the increase comes from Phases 3.2.2 and 3.2.3, which are committed.
Nothing was removed or weakened.

## The two decisions a reviewer could reasonably have made the other way

1. **The canonical observation is keyed on `(source, kind, value)` for the whole
   database, not per investigation.** That is what makes two investigations of the
   same handle agree instead of disagree, and it is why deletion has to ask whether
   another investigation still points at a row. The alternative - one observation
   per investigation plus a merge step - would keep deletion simple and make the
   two records able to disagree again, which is the thing gap 3 exists to prevent.
2. **Append-only is enforced in the ORM layer, with redaction as the single
   permitted update, rather than by database triggers or a separate append-only
   store.** The ORM event runs on SQLite in the tests and Postgres in production
   with one code path and no dialect-specific DDL; the price is that a writer
   holding a raw connection could still rewrite an entry, so the guarantee is
   application-level. A trigger would close that, at the cost of a migration per
   dialect.

A third choice worth naming: the cancellation entry is written immediately after
the stop rather than inside the status transaction, because the sentence needs the
final counts, which only exist once the stop is persisted.

## What is stubbed, and what is not covered

- **No UI.** The log, the deletion and the explanations are HTTP + data; nothing in
  this phase renders them.
- **The audit log records what the application does.** A repository call made
  directly by an operator (a script, a psql session) writes no entry, and - as
  above - raw SQL can rewrite one.
- **A failed check with no finding has no explanation.** The explanation is a
  property of a stored result; a transport failure that never wrote a finding row
  is visible in the task row and the log, not in an explanation.
- **Deletion does not remove the source rows or the audit log itself.** Sources are
  shared by every investigation; the log keeps redacted tombstones by design.
- **Deduplication covers findings, not investigations.** Two investigations of the
  same handle still exist as two investigations; they share one observation and
  each keeps its own finding pointing at it.

## Evidence

- `tests/test_audit_log.py`, `tests/test_dedup.py`, `tests/test_deletion.py`,
  `tests/test_confidence_explanation.py`
- Migration: `migrations/versions/0005_audit_and_observations.py`
- API: `GET /api/audit`, `GET /api/audit/actions`, `GET /api/investigations/{id}/audit`,
  `GET /api/observations/...`, `DELETE /api/investigations/{id}`, and
  `confidence_explanation` on every finding response.
- Full suite output to be captured into `phase3-evidence/phase33/` before the commit
  the reviewer asks for; the working tree is uncommitted on purpose.

## Migration 0005 reversibility (verified)

Run on a throwaway SQLite database with the real Alembic env, output captured in
`phase3-evidence/phase33/migration_0005_cycle.txt`:

1. `alembic upgrade head` - all five revisions apply; the schema then holds
   `audit_log`, `finding_changes`, `finding_observations` (plus the earlier tables).
2. `alembic downgrade 0004_investigation_selected_sources` - the downgrade runs
   cleanly and those three tables are gone; the remaining tables are the pre-3.3 set.
3. `alembic upgrade head` again - applies cleanly, and `alembic current` reports
   `0005_audit_and_observations (head)`.

So the reviewer can roll 0005 back and forward on the same database.
