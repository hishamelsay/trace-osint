# Testing strategy (Phase 3.1)

Three layers, each answering a different question, and a hard rule: no test
contacts a real platform.

## The three layers

| Layer | File | Question it answers | Network |
| --- | --- | --- | --- |
| Detection unit tests | `tests/test_collectors.py` | Given this response, is the recorded verdict the honest one? | none: canned `FetchResult` objects |
| Engine integration tests | `tests/test_collectors_integration.py` | Does a verdict survive the trip through a real run into the database? | a local aiohttp server |
| Failure classification | `tests/test_collector_errors.py` | Does each failure mode get its own class and its own evidence sentence? | none |
| Per-platform edge cases | `tests/test_collector_edge_cases.py` | Does each platform's own shape land where `EDGE_CASES.md` says? | none |
| Absent-shape rule | `tests/test_absent_shape_rule.py` | Can a gateway, proxy or block page ever produce a verified absence? | none |
| Evidence quality | `tests/test_collector_evidence.py` | Is the sentence complete, bounded, and free of response body content? | none |
| Generated sweep | `tests/test_collector_properties.py` | Can any generated body produce a hit without naming the handle? | none |
| Source selection | `tests/test_source_selection.py` | Is a selection validated, stored and planned exactly? | none |
| Live evidence capture | `scripts/capture_platform_evidence.py` | Do the platforms still answer the way the catalog says? | the real platforms, run deliberately |

Everything except the capture runs in the suite: 1,037 collector tests (109
detection and catalog, 2 integration, 111 failure classification, 158 edge cases,
69 evidence, 588 generated) and 17 selection tests, plus 81 absent-shape tests in
`tests/test_absent_shape_rule.py` (Phase 3.2.3). The whole suite collects 1,699
tests, of which 143 are marked integration and are the ones `-m "not integration"`
deselects. The counts here are measured from the suite, not estimated. The capture is not part of the suite:
it is a manual, repeatable capture whose output is committed as evidence, so a
reviewer can see the state of the world the code was written against and can
re-run it to see what changed.

## Why the suite never goes live

A test that depends on a third party is not a test. Handles get taken, platforms
change shape, and networks get blocked (reddit is already blocked from the
network this was built on). Worse, a live test in a loop is exactly the traffic
pattern a platform would rightly throttle.

So the suite builds the response it wants to test. The fixtures are taken from
observed bodies, so they are realistic, not invented: the GitHub object, the
GitLab array, the Hacker News `null`, the Keybase `them` object and its
`status.code 205` absence, the Codeberg 404.

## Coverage map

Detection unit tests, grouped by the rule they pin:

| Rule | Tests |
| --- | --- |
| The catalog is data a reviewer can check | `test_catalog_is_reviewable_data`, `test_excluded_platforms_are_named_with_a_reason`, `test_platform_lookup_is_case_insensitive` |
| A request cannot select a platform | `test_registry_does_not_discover_platforms_at_runtime`, `test_registry_serves_every_catalog_platform` |
| Handle validation, per platform | `test_handle_normalisation_and_validation` (x6), `test_platform_specific_handle_rules` |
| URLs come from the catalog, handles are quoted | `test_urls_are_built_from_the_catalog` (x6), `test_handle_cannot_alter_the_request_path` |
| An invalid handle costs no request | `test_invalid_handle_never_reaches_the_network` |
| A named record is a confirmed match | `test_confirmed_match_uses_the_platforms_own_record` (x6), `test_match_is_case_insensitive_on_the_identifier` |
| A clean absence is a verified absence | `test_404_is_a_verified_absence` (x6), `test_200_absence_bodies_are_verified_absences` (x3) |
| Everything else is inconclusive | `test_renamed_account_is_not_a_match`, `test_non_json_200_is_inconclusive`, `test_empty_body_is_inconclusive`, `test_unexpected_shape_is_inconclusive`, `test_record_without_the_identifier_field_is_inconclusive`, `test_redirect_status_is_not_a_signal` |
| A blocked check is never a negative | `test_429_is_rate_limited`, `test_403_with_rate_limit_headers_is_rate_limited` (x3), `test_403_without_rate_limit_headers_is_an_error`, `test_refusals_and_server_failures_are_errors` (x4) |
| Transport failures are not answers | `test_transport_failure_is_an_error_not_an_absence`, `test_exhausted_retries_on_a_rate_limit_status_are_rate_limited` |
| The runner is bounded and isolated | `test_runner_checks_every_catalog_platform`, `test_runner_reports_an_unregistered_platform_without_requesting`, `test_runner_isolates_a_platform_that_raises`, `test_runner_respects_its_concurrency_ceiling`, `test_runner_rejects_a_useless_ceiling`, `test_runner_propagates_cancellation` |
| The engine stores the collector's verdict | `test_worker_records_the_collectors_verdict_for_a_catalog_source`, `test_worker_records_a_verified_absence_for_a_catalog_source`, `test_worker_marks_a_rate_limited_catalog_check_as_failed`, `test_worker_uses_the_normalised_handle` |
| Nothing else changed | `test_non_catalog_sources_keep_the_transport_only_path`, `test_a_catalog_source_only_uses_the_collector_for_usernames`, `test_worker_without_a_registry_is_unchanged` |

Engine integration tests:

| Test | What it proves |
| --- | --- |
| `test_a_platform_run_stores_confirmed_and_absent_findings` | A submitted investigation produces one `FOUND` row (`verified`, `0.95`, profile URL) and one `NOT_FOUND` row (`verified`, `0.9`), with the evidence text intact, against a local server that answers like GitHub |
| `test_the_investigation_status_is_recorded_as_completed` | The run still finishes the way the engine's own contract says |

## How concurrency is tested

`test_runner_respects_its_concurrency_ceiling` measures the peak number of
requests in flight rather than inferring it: the fake fetcher increments a
counter, records the maximum, and decrements in a `finally`. The assertion is on
the measured peak, so a ceiling that is documented but not enforced fails.

`test_runner_propagates_cancellation` starts a check that would hang, waits on an
event the fetcher itself sets, cancels the task and asserts `CancelledError`
escapes. No fixed sleep carries the discrimination: the test waits on a
condition the code under test produces.

## Re-verifying the platform claims

```bash
STAMP=$(date -u +%Y-%m-%dT%H-%M-%SZ)
python3 scripts/capture_platform_evidence.py > phase3-evidence/platform-probes-$STAMP.json
python3 phase3-evidence/build_capture_diff.py \
    phase3-evidence/platform-probes.json phase3-evidence/platform-probes-$STAMP.json
```

The capture is written to a new file, never over the previous one: the diff is
the evidence, and it needs both sides. `build_capture_diff.py` rewrites
`CAPTURE_DIFF.md` and `capture-diff.json` from the two files.

When this was written, in Phase 3.0 with six catalog entries, the capture was
thirty-two public GET requests: two existing handles, one handle that cannot
exist, and the policy page for each of the six platforms (24), plus eight probes
covering the nine excluded platforms (twitter is the same service as x). The
committed `phase3-evidence/platform-probes.json` still holds exactly those probes.
Every later phase has its own capture script and its own evidence file, listed in
`docs/collectors/README.md`. Read the
diff against the committed evidence file. A change in a
status or a shape means the catalog entry needs updating, and the fixtures in
`tests/test_collectors.py` need to follow.

Run it deliberately, not in a loop: GitHub's unauthenticated allowance is 60
requests per hour and the capture uses three of them.

## What is not tested, and why

| Not tested | Reason |
| --- | --- |
| Live platform responses inside the suite | Third-party dependency; the capture covers it deliberately instead |
| A real rate-limit exhaustion end to end | Would mean deliberately burning an allowance; the header logic is unit-tested instead |
| Cross-platform identity correlation | Out of scope for this phase, and no code exists that could be tested |
| Reddit's successful path | No successful response was obtainable; the blocked path is what is tested, because that is what happens |
| Browser-rendered pages | No platform in the catalog needs rendering, and adding a renderer would be a new attack surface |

The default set is pinned in the same file: `test_catalog_is_reviewable_data`
asserts that reddit is the only platform with `enabled_by_default=False` and that
it carries a reason, and `test_registry_serves_every_catalog_platform` asserts
that the disabled platform still has a collector, so disabling stays a default
rather than a removal. `phase3-evidence/09_register_platforms.txt` records the
registration script skipping it, and creating it only under
`--include-disabled`.

## Test hygiene rules applied

- A fake fetcher raises on an unexpected URL, so a test fails if the code
  requests something it should not.
- Parametrised tests run over the catalog itself, so a platform added without its
  fixture fails immediately rather than silently going untested.
- The integration test asserts the exact URLs requested by the run, so a check
  cannot quietly fan out.
- No test asserts on a log line; assertions are on returned values and stored
  rows.

## The generated sweep (Phase 3.1)

`tests/test_collector_properties.py` has no property-testing dependency. It uses a
seeded generator (`random.Random(f"{SEED}-{platform.name}")`) over the documented
shapes, the documented absences, records naming someone else, and random nested
JSON, crossed with real status codes. Every generated case asserts the same four
invariants:

1. a body that never mentions the handle cannot produce `FOUND`;
2. the documented existing-record shape always produces `FOUND`;
3. `NOT_FOUND` only comes from a documented absence signal;
4. the outcome is one of the five states, carries a sentence, and names its error
   class when it is not definitive.

The seed is fixed, so a failure is reproducible, and one test asserts the sweep is
not vacuous: all five states must occur, and every catalog platform must
contribute cases.

## Phase 3.2: the candidate harness

The capture above covers the catalog. Candidates are probed separately, because a
candidate is a question ("does this endpoint distinguish?") and the catalog
capture is a regression check ("does the answer still hold?").

```bash
.venv/bin/python scripts/capture_candidate_evidence.py \
  > phase3-evidence/platform-candidates-$(date -u +%Y-%m-%dT%H-%M-%SZ).json
.venv/bin/python scripts/build_candidate_verdicts.py
```

The first command writes a new file every time and never overwrites one; the
second regenerates `phase3-evidence/CANDIDATE_VERDICTS.md` from the newest
capture plus the catalog, and prints the admitted/excluded counts.

The edge-case suite follows the catalog: `tests/test_collector_edge_cases.py`
runs every situation in its `SITUATIONS` table against every platform in
`VERIFIED`, so admitting a platform without adding its fixtures fails the suite
(`test_every_verified_platform_is_covered`).

## Phase 3.2.1: fixtures come from the capture

Two things changed about the collector tests:

* `tests/capture_fixtures.py` loads the recorded probes under `phase3-evidence/`
  and hands a test the exact status, headers and body a platform returned. The
  absent-account fixtures in `tests/test_collector_edge_cases.py` are now those
  recorded responses, not hand-written JSON, so a platform that changes its
  answer fails a test instead of quietly changing what a finding means.
* `tests/test_capture_contract.py` holds the rules that were only claimed
  before: every enabled catalog entry has an existing and an absent probe
  recorded, the absent probe's status matches what the platform documents, a
  404 in the platform's own shape is a verified absence, every other 404
  (proxy page, bot challenge, foreign JSON, reworded body) is `UNKNOWN`, and no
  text the platform wrote reaches a finding.
