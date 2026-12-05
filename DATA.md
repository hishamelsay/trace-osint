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
