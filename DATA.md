# What the evidence files contain

This repository keeps its evidence. Every rule about what a platform answers is
derived from a capture that is committed beside it, and the tests read those files
rather than trusting a comment. This page says exactly what is in them and where it
came from.

## Where the captures live

`phase*-evidence/` holds the raw JSON and the Markdown built from it, one directory
per phase. The two that matter for the collector layer are:

- `phase3-evidence/platform-probes*.json` - the existing/absent pair for each
  platform, as the platform answered it.
- `phase3-evidence/phase34/route-404-capture.json` - for each platform, a missing
  account, a bogus route under the same API prefix, and the site root, captured in
  one run so the three can be compared. The earlier `phase324/` capture is kept
  because it is the record of what was measured then; its route probe was the site
  root and is superseded.

Every capture records its own `captured_at` timestamp, the URL requested, the HTTP
status, the content type and the response body, truncated where noted.

## Where it came from

Each capture was made by a script in `scripts/` - `capture_route_404_evidence.py`
for the route comparison, and the phase's own probe script for the rest - run
deliberately, once, against public endpoints. The requests carry a descriptive
User-Agent (`trace-osint-collector-research/0.1 (public account-existence check)`),
are sequential, and are spaced a second apart. Nothing was captured from behind a
login, and no endpoint was polled repeatedly.

## What is in it

Two kinds of identifier appear:

- **Synthetic handles** for the absent case, such as `zzq-trace-absent-9f3k2`. These
  are not real accounts; they are shaped to be plausible so the platform answers as
  it would for any unknown handle.
- **Real public accounts** for the existing case, such as `torvalds`, `defunkt`,
  `stanhu`, `spez`, `pg`, `dang`, `max`, `chris` and `bbcradio1`. For those, the
  capture holds what the platform's public API returned: the record that proves the
  account exists - display name, avatar URL, follower counts, bio, creation date,
  depending on the platform. That is public profile data, captured once, from a
  public endpoint, and it is the same data any visitor to that profile sees.

No private data, no direct messages, no email addresses that were not already
published on the profile, and no credentials of any kind are in these files. The
project's own operator data is not in them either: the identifiers used in tests and
in the kind matrix are placeholders, and the phone numbers there are synthetic.

## Why it is committed

An absence rule is only as good as the response it was derived from, and a reviewer
must be able to check the rule against the answer that produced it. A repository that
hides its evidence cannot be audited, so the captures ship with the code and the
tests read them directly.

## Removing it

If a platform's capture ever has to come out - a takedown request, a change of terms -
delete the file, update the test that reads it, and record the reason in the phase's
report. The tests fail loudly rather than silently falling back to a guess, which is
the point.

## Known items in the history

- `reports/TRACE_OSINT_phase0_snapshot.tar.gz` was a source snapshot committed in the
  Phase 1 history. It is **removed from the tip only**; it is still present in the
  history, in every commit from Phase 1 until the commit that removed it. Leaving it
  there is a deliberate decision: rewriting that far back would change every commit
  hash for a dump that contains no secret and no personal data. A clone still carries
  it.
- `docs/audit/` was internal working material. It is out of the tree and out of every
  commit, and `.gitignore` keeps it from returning.
- One operator phone number appeared in early commits and in the test suite as a worked
  example. It was replaced with a synthetic number and the history was rewritten so it
  appears in no commit.
- Migration `0006_audit_guard_and_change_provenance` was edited in place after it had
  been committed (`a02405a`), to add the insert guard and the tombstone conditions
  below. Alembic records only the revision name, so a database built by the earlier
  version of that file would claim 0006 and lack the guards. Before the edit was kept,
  every SQLite file on the machine that holds a revision table was read: none is at
  0006 from the earlier build. The only files that claim 0006 without the
  `audit_log_no_replace` trigger are adoption fixtures that a test *stamps* rather
  than migrates, inside pytest's temporary directories. No deployment database exists,
  so no 0007 was added. If a database from the earlier 0006 ever turns up, it needs
  that trigger added by hand, not a revision bump.

## The audit-log guard, and what it does not cover

The database refuses these, on any connection, with or without the
`recursive_triggers` pragma:

- an `INSERT` that reuses an existing entry id, which is how `REPLACE INTO` would
  otherwise get around the update guard;
- every `DELETE`;
- every `UPDATE` except the one redaction that turns an entry into a tombstone, and
  that redaction only when the investigation row is gone *and* the log already records
  that investigation as deleted, and only with both timestamps inside the window
  between the row's own last update and the transaction clock.

What it cannot do:

- SQLite triggers cannot assign to `NEW`, so the timestamps are range-checked rather
  than written by the database. A raw connection can still choose any moment between
  the entry's last update and now; it cannot backdate an entry or date it forward.
  PostgreSQL writes both from `now()`, and that branch has still never been run
  against a PostgreSQL server.
- A connection that appends its own `investigation.deleted` entry and then redacts is
  not distinguishable from the application doing it: the log is append-only, and an
  append is what the application does too. The guard raises the cost of a mistake or a
  single forged statement; it does not defend the file from someone who can write to
  it directly.
- A `FindingObservation` kept because another investigation still reports it is
  rewritten at deletion time: its `observation_count` and `first_observed_at` describe
  only the runs that remain, because the deleted run's contribution is no longer
  there. `last_observed_at` keeps the last time any run checked it.
