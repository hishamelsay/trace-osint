# Phase 3.2 execution report - platform catalog expansion

Repo: `/downloads/trace-osint`. Base commit: `b82f26655010760d9cb0ddeb154c4768372582ea` (Phase 3.1).
Working tree at the time of this report:  8 files changed, 604 insertions(+), 18 deletions(-) plus untracked evidence
directories. **Nothing in this phase is committed.** No destructive git command
was run, no previous evidence file was overwritten, and no existing test was
removed or weakened.

## 1. What the phase asked for

A platform is admitted only after a live capture shows it distinguishes an
existing handle from an absent one, exactly as the first five were admitted.
Anything ambiguous - a generic 200 shell, a login redirect, a 403 for both
probes, a body that does not change with existence - goes into a documented
excluded list with the observed response and the reason, and is never
registered. No platform is registered on a guessed absence signal. Everything
else stays as it was: the closed error vocabulary, the rule that no
platform-written string is stored in a finding, per-platform fixtures and edge
cases, the FastAPI and request-manager path, reddit disabled, and no catalog
entry without a capture row. The capture is refreshed into a new file rather
than overwriting an earlier one.

## 2. Result

- Candidates probed: **20** (40 probes: one existing handle and one absent handle each).
- Admitted: **7**.
- Excluded and documented: **13**.
- Unadjudicated: **0**.
- Catalog size: **13** entries (was 6), **12** enabled by default, reddit still disabled.
- Documented exclusions: **22** (was 9).

Capture: `phase3-evidence/platform-candidates-2026-12-05T16-32-48Z.json`, captured 2026-12-05T16:32:54+00:00, produced
by `scripts/capture_candidate_evidence.py`. Verdicts:
`phase3-evidence/CANDIDATE_VERDICTS.md` and `candidate-verdicts.json`, generated
from that capture plus `app/collectors/platforms.py` by
`scripts/build_candidate_verdicts.py`, so the table cannot describe a platform
differently from the code that admits or rejects it.

### Admitted (7)

| Platform | Existing probe | Absent probe | Signal |
| --- | --- | --- | --- |
| chesscom | `200` | `404` | distinguishes |
| devto | `200` | `404` | distinguishes |
| dockerhub | `200` | `404` | distinguishes |
| gitea | `200` | `404` | distinguishes |
| lichess | `200` | `404` | distinguishes |
| mastodon | `200` | `404` | distinguishes |
| mixcloud | `200` | `404` | distinguishes |

Each of the seven answered `200` with a record whose identifier field echoed the
requested handle for the existing account, and `404` for a handle that cannot
exist. Two are instance-scoped and say so in the catalog entry: `mastodon` is
mastodon.social, `gitea` is gitea.com. `NOT_FOUND` from either means "not on
that instance", not "does not exist anywhere".

### Excluded (13)

| Platform | Existing probe | Absent probe | Signal |
| --- | --- | --- | --- |
| bitbucket | `404` | `404` | no-distinction |
| bluesky | `200` | `400` | distinguishes-other |
| codeforces | `200` | `400` | distinguishes-other |
| duolingo | `200` | `200` | no-distinction |
| hackerone | `404` | `404` | no-distinction |
| lemmy | `404` | `404` | no-distinction |
| npm | `403` | `403` | blocked |
| pypi | `200` | `200` | no-distinction |
| soundcloud | `200` | `404` | distinguishes |
| stackoverflow | `200` | `200` | no-distinction |
| twitch | `401` | `401` | blocked |
| vimeo | `200` | `404` | distinguishes |
| wikipedia | `200` | `200` | no-distinction |

| Platform | Recorded reason |
| --- | --- |
| bitbucket | The users endpoint answered 404 for both probes (observed 2026-12-05): the known account probe did not resolve either, so the endpoint is unverified rather than negative. Re-probe with a confirmed account before admitting. |
| bluesky | The handle resolution endpoint answers HTTP 400 InvalidRequest for an absent handle (observed 2026-12-05) and returns a DID rather than the requested handle, so neither the absence nor the match is clean. |
| codeforces | Ambiguous absence: an absent handle is answered with HTTP 400 and status FAILED, not a 404 or an empty record (observed 2026-12-05), so absence cannot be separated from a malformed request. |
| duolingo | The account list is nested under 'users' and absence is an empty list inside a 200 response (observed 2026-12-05). The interpreter reads a top-level record list, so this needs a shape change that was not made in this batch. |
| hackerone | The profile endpoint answered 404 for both an existing and an absent handle (observed 2026-12-05); it could not be shown to distinguish the two, so it is not registered. |
| lemmy | The person endpoint answered 404 'couldnt_find_person' for both probes (observed 2026-12-05); no distinction between existing and absent was shown. |
| npm | Blocked: the registry answered 403 with a Cloudflare 'Just a moment...' challenge page for both the existing and the absent handle (observed 2026-12-05), so no existence signal is available without defeating a bot challenge. |
| pypi | The project page answered 200 with the same HTML shell for both probes (observed 2026-12-05), so the response is not an existence signal. |
| soundcloud | The profile page does distinguish (200 for an existing handle, 404 for an absent one, observed 2026-12-05), but only as an HTML application shell. A page-level hit is an unverified indicator, not an account record, and the catalog admits no indicator-only source yet. |
| stackoverflow | The users endpoint answers 200 with an empty items list for an absent handle (a clean absence), but the record carries a display name and the endpoint is a fuzzy search, so a returned name cannot be compared to the requested handle. |
| twitch | Authentication required: the public users endpoint answered 401 'OAuth token is missing' for both probes (observed 2026-12-05). The catalog admits no source that needs a key. |
| vimeo | The user endpoint answers 404 for an absent handle, but the record it returns for an existing one carries a numeric id and a display name and no field equal to the requested handle (observed 2026-12-05), so a returned record cannot be compared to the handle. |
| wikipedia | The users API normalises the handle (underscores become spaces) and marks absence with a 'missing' key inside a 200 response (observed 2026-12-05), so neither an exact match nor a documented 404 exists. |

## 3. What changed in code

- `app/collectors/platforms.py`: seven `Platform` entries added (data only, no new
  code path), thirteen new `EXCLUDED_PLATFORMS` entries each carrying the observed
  response, and the module docstring updated to say which capture admits what.
- `tests/test_collectors.py`: `CONFIRMED_RECORDS` gained the seven records; the
  catalog-size, exclusion-count, registry-names and registry-size assertions were
  updated to the new catalog.
- `tests/test_collector_edge_cases.py`: `VERIFIED` now lists twelve platforms;
  `SITUATIONS` and `SHAPE_CHANGES` gained an entry per new platform, so the
  nine-situation matrix and the shape-change guard run against all seven;
  `INVALID_HANDLES` gained one per platform (Docker Hub's upper-case rule is
  covered there).
- `docs/collectors/PLATFORM_MATRIX.md`: a Phase 3.2 section with the admitted
  table, the excluded table with reasons, and an explicit note on what is
  unverified.
- `docs/collectors/EDGE_CASES.md`: one section per new platform, each row mapped
  to the test that covers it.
- `docs/collectors/README.md`, `docs/collectors/TESTING.md`, `README.md`: the
  candidate harness, the verdict builder, and the new test counts.
- New, uncommitted: `scripts/capture_candidate_evidence.py`,
  `scripts/build_candidate_verdicts.py`.

No schema change and no migration: platforms are rows registered from data.

## 4. Tests

```
1247 passed, 1 warning in 20.68s
1192 passed, 55 deselected, 1 warning in 14.95s
```

Per module, collected:

```
588 tests/test_collector_properties.py
158 tests/test_collector_edge_cases.py
102 tests/test_collector_errors.py
 95 tests/test_collectors.py
 68 tests/test_collector_evidence.py
```

Phase 3.1 recorded 81 edge-case tests, 67 collector tests, 273 property tests,
47 evidence tests. The growth is the twelve-platform matrix: the generated
property sweep and the situation fixtures now run for every verified platform.
No test was deleted or relaxed; the assertions that changed are the counts and
the registry name tuple that describe the catalog.

Raw runs: `phase3-evidence/phase32/pytest_full.txt`,
`phase3-evidence/phase32/pytest_unit.txt`,
`phase3-evidence/phase32/test_counts.txt`.

## 5. What this phase did not verify

- **Rate limits and policy pages for the seven new platforms.** The capture
  recorded each platform's published policy URL beside the probe, and the catalog
  carries that URL plus a rate-limit note, but neither was re-fetched in this
  batch. They are marked unverified in the matrix. This is the one column of the
  four selection criteria that rests on the platform's published terms rather
  than on an observation from this pass.
- **The existing catalog was not re-probed.** The Phase 3.1 capture
  (`platform-probes-2026-12-05T16-15-09Z.json`, 32 probes, 0 drift against Phase
  3.0) still stands and was not overwritten. A single combined refresh covering
  all thirteen entries is the next capture's job.
- **Page-level sources.** `soundcloud` distinguishes cleanly (`200`/`404`) but
  only as an HTML shell. Admitting it would introduce an indicator-class finding,
  which the catalog does not carry today. That is an owner decision, not a
  technical one, so it is excluded with the observation recorded.
- **`bitbucket`** was probed with an account name that did not resolve, so its
  `404/404` says nothing about the endpoint. One re-probe with a confirmed
  account settles it.

## 6. What the next batch needs

1. **A decision on indicator-class sources.** `soundcloud` is the strongest
   candidate and is out only because a page hit is an unverified indicator. If
   the owner wants that class, it needs its own confidence value and its own
   wording, not a quiet reuse of the record standard.
2. **A nested-record shape.** `duolingo` (`users: []`) and `stackoverflow`
   (`items: []`) both answer with a clean documented absence on `200`, in a list
   the interpreter does not read. One data-driven field (a records path) unlocks
   both; `stackoverflow` additionally needs a decision about a fuzzy-search
   endpoint whose record carries a display name rather than the handle.
3. **A confirmed `bitbucket` account** for the re-probe.
4. **A network where Cloudflare does not challenge** (`npm`), or a decision to
   drop it: a bot challenge is not something this tool should defeat.
5. **A policy position on authenticated sources** (`twitch`, and anything like
   it). The catalog's first criterion forbids keys today; if that ever changes,
   it is a decision about holding credentials, not a catalog row.

## 7. Verdict against the phase's own rule

Seven platforms distinguish, are admitted, and have fixtures. Thirteen do not
meet the bar, are documented with the response that failed them, and none of them
is registered. No entry rests on a guessed absence signal, and no capture file
from an earlier phase was overwritten.
