# Phase 3.0 execution report - Username Collector Architecture & Platform Selection

- Project: TRACE OSINT (`/downloads/trace-osint`)
- Subphase: 3.0, architecture and platform selection
- Baseline commit: `697eddeca6a89a458c9023c226d88d763f0912b0` - "Phase 2.1.1R: single-entry transport release and deterministic shutdown tests", branch `main`
- Date: 2026-12-05
- Status: **complete and stopped at the end of 3.0.** No Phase 3.1 work has started. No dashboard, no email collector, no phone collector.

## 1. Scope, as given

Phase 3.0 was defined as: a modular collector architecture, real collectors for
selected public platforms, asynchronous execution with controlled concurrency,
reliable detection logic, normalisation into the existing result schema,
confirmed versus probable versus inconclusive matches, handling of timeouts,
rate limits, unavailable platforms and network errors, unit and integration
tests with controlled fixtures, respect for platform policies and public-only
sources, and documentation of source coverage, limitations and false-positive
risk.

The deliverables requested at completion: platform selection matrix, collector
architecture, detection reliability assessment, unified result schema, security
and privacy considerations, testing strategy, proposed Phase 3.1 plan, and this
report.

Two constraints shaped the work more than the rest:

- **Do not fabricate platform capabilities.** Every platform claim in this phase
  was checked against the live endpoint and recorded. Where a claim could not be
  checked it is labelled unverified, and in three places the check contradicted
  the working assumption and the assumption was corrected.
- **Do not claim detection reliability without evidence.** The reliability
  section reports what was observed and explicitly declines to state a precision
  or recall figure that no dataset supports.

## 2. Baseline and change set

The work sits on `697edde` and is delivered as one isolated commit on top of it.
The file-by-file classification, the exact staged set and the commit message are
recorded in `reports/PHASE_3_0_FINAL_REVIEW_REPORT.md`. Nothing in the committed
baseline was rewritten, no earlier work was deleted, and the untracked evidence
bundles from previous phases stay untracked.

**Added - the collector package** (`app/collectors/`, 876 lines over 7 modules):

| Module | Lines | Responsibility |
| --- | --- | --- |
| `__init__.py` | 26 | public surface of the layer |
| `models.py` | 74 | `Platform`, `Detection` |
| `platforms.py` | 195 | catalog of 6 approved and 9 excluded platforms |
| `detection.py` | 347 | the whole detection policy |
| `base.py` | 96 | `UsernameCollector`, handle validation, `Fetcher` protocol |
| `registry.py` | 57 | name -> collector, built from the catalog only |
| `runner.py` | 81 | bounded, cancellable batch execution |

**Added - tests** (770 lines): `tests/test_collectors.py` (569 lines, 67 tests)
and `tests/test_collectors_integration.py` (201 lines, 2 tests).

**Added - scripts** (276 lines): `scripts/register_platforms.py` (121),
`scripts/capture_platform_evidence.py` (155).

**Added - documentation** (785 lines): the seven documents under
`docs/collectors/` plus their index.

**Modified - three committed engine files**, 59 insertions and 6 deletions in
total:

| File | Change |
| --- | --- |
| `app/engine/models.py` | `TaskOutcome` gained four optional fields: `verification`, `confidence`, `evidence`, `public_url` |
| `app/engine/worker.py` | `SourceWorker` takes an optional registry, gains `_collector_for`, and `_classify` consults the collector when one exists; `_persist` stores the collector's values |
| `app/engine/manager.py` | one `CollectorRegistry.default()` per engine, passed to every worker |

These three edits are the minimum needed for "normalise into the existing result
schema". Nothing else in committed code was touched, and no committed test was
weakened or removed. The guarantee that they did not change existing behaviour
is tested, not asserted: `test_non_catalog_sources_keep_the_transport_only_path`,
`test_a_catalog_source_only_uses_the_collector_for_usernames` and
`test_worker_without_a_registry_is_unchanged` pin it, and the whole existing
suite still passes unchanged.

## 3. What was built

A username check is one function of (platform, handle, response). Everything else
is arrangement.

- **`Platform`** is the complete description of a source: endpoint template,
  profile template, response shape, which field carries the identifier, the
  handle pattern that platform accepts, the policy URL, the rate-limit note.
- **`Detection`** is the answer: `state`, `verification`, `confidence`,
  `evidence`, `public_url`, `http_status`, `detail`.
- **`interpret`** is the entire policy in one place, with no per-platform
  branching outside the catalog data. Four shapes cover every approved platform:
  `json_object`, `json_array`, `json_null_field`, and `page` (unused, and capped
  at an indicator precisely because a page cannot prove existence).
- **`UsernameCollector`** normalises a handle, validates it against the
  platform's own pattern, builds the URL, and delegates. It never opens a socket:
  `check` takes a `Fetcher` protocol, and inside the engine the worker fetches
  through the request manager, so the network policy, retries, per-host interval,
  timeouts, DNS pinning, redirect validation and size cap all still apply.
- **`CollectorRegistry`** is built from the static catalog. Nothing in a request
  can select a platform, and an unknown name is unknown.
- **`CollectorRunner`** gives non-engine paths the same discipline: a semaphore
  ceiling, one shared fetcher, per-platform exception isolation, cancellation
  propagated rather than swallowed.

## 4. Engine integration

Before this phase, every source was classified by transport status alone, and
every finding was stored as `INCONCLUSIVE` with no confidence: "a request ran"
was the strongest claim the engine could make.

Now, when the source name matches a catalog platform **and** the target is a
username, the response is interpreted and the finding carries a real state, a
verification status, a confidence and an evidence sentence. Every other source
keeps the old path exactly.

One consequence worth stating: a catalog check that comes back `RATE_LIMITED` or
`ERROR` is recorded as a failed task, so progress accounting does not count a
blocked check as progress. `TaskOutcome.succeeded` already excluded those states;
the collector path now reaches it.

## 5. Platform selection

Six platforms in, nine out, each decision recorded in `platforms.py` with the
reason and, for the exclusions, the observed response. The full matrix is
`docs/collectors/PLATFORM_MATRIX.md`.

Selected: **github**, **gitlab**, **codeberg**, **hackernews**, **keybase**, and
**reddit** (see below). Five of the six were verified end to end on 2026-12-05:
an existing handle returns a record naming it, and a handle that cannot exist
returns the platform's own absence answer.

**The one negative result is reddit, and it is reported as a negative result.**
`about.json` answered `403` with an HTML body for two existing accounts and for a
handle that cannot exist. From this network the endpoint gives no existence
signal at all. Reddit stays in the catalog because the endpoint is documented and
another egress may be served normally, but its measured reliability here is zero
and its blocked outcome is stored as `ERROR` rather than "not found".

The decision taken at review is stronger than "opt-in": reddit carries
`enabled_by_default=False` with its reason recorded, the registration script does
not register it, and its detection is not described as operational anywhere until
a capture from the deployment network verifies it.

**Excluded, with observed reasons:** instagram (login redirect), facebook
(generic 200 shell for an absent handle), x (`404` JavaScript shell for an absent
handle, indistinguishable from a bot block), twitter (same service), tiktok
(generic 200 page), linkedin (`999` bot block), telegram (200 with the handle
echoed in the title for a handle that does not exist), discord (generic 200 shell
for any user id), snapchat (308 redirect, no profile API).

## 6. Detection reliability

The full decision table, the false-positive and false-negative analysis and the
per-platform verdicts are in `docs/collectors/DETECTION_RELIABILITY.md`. The
summary:

| Response | Recorded as | Confidence |
| --- | --- | --- |
| `200` + the platform's own record naming this handle | `FOUND` / `verified` | `0.95` |
| `404`, empty array, null body, null or absent identifier | `NOT_FOUND` / `verified` | `0.9` |
| `429`, or `403` with a rate-limit header | `RATE_LIMITED` / `inconclusive` | none |
| `401`, other `403`, `5xx`, transport failure | `ERROR` / `inconclusive` | none |
| a record naming a different handle | `UNKNOWN` / `inconclusive` | none |
| non-JSON `200`, wrong shape, other status, invalid handle | `UNKNOWN` / `inconclusive` | none |

Confirmed versus probable versus inconclusive maps onto `verification`:
`verified` is the platform's own statement, `indicator` is a page-level hint
(reserved, unused by the current catalog), `inconclusive` is everything else.
A rate limit, a challenge page, a server error or a network failure can never
become a negative finding.

The honest limits: `confidence` describes the evidence for existence only, never
the probability that an account belongs to a person; a renamed handle now owned by
someone else is undetectable at this layer; and no precision or recall figure is
claimed, because the capture verifies response shapes, not a ground-truth dataset.

## 7. Unified result schema

One shape for every platform, mapped onto the existing findings table without a
schema change: `state` -> `state`, `verification` -> `verification_status`,
`confidence` -> `confidence`, `evidence` -> `evidence_summary`, `public_url` ->
`public_url`. The existing repository rules still apply and still raise: a
definitive state requires evidence text, and confidence must be within 0 to 1
(reinforced by a database constraint).

The schema deliberately cannot express an identity link between two platform
results, profile contents, or a "likely the same person" score. Details and
examples: `docs/collectors/RESULT_SCHEMA.md`.

## 8. Security and privacy

Public endpoints only, no credentials of any kind, one request per platform per
handle, a descriptive User-Agent, and no evasion: no proxy rotation, no cookie
replay, no challenge solving, no rendering. The response body is read to classify
and discarded; what is stored is the state, the confidence, one evidence sentence
and the public profile URL.

Every request goes through the engine's single HTTP path, so the host allowlist,
DNS pinning, per-hop redirect validation, size cap, timeouts, retries and per-host
interval all apply, and a collector cannot open its own connection. Full threat
model: `docs/collectors/SECURITY_PRIVACY.md`.

## 9. Testing

- **69 new tests**: 67 unit tests over the detection policy, the catalog, handle
  validation, the registry and the runner; 2 integration tests that run a real
  investigation against a local server answering like GitHub and read the stored
  findings back.
- **No test contacts a real platform.** Fixtures are the observed response
  bodies, including the two shapes that are easy to get wrong: Hacker News
  answering `null` as the whole body, and Keybase answering `status.code 205`
  with no `them` key.
- **Full suite: 286 passed in 15.57s** (217 before this phase, all still passing).
- Concurrency is measured, not assumed: the runner test asserts the peak number
  of requests in flight. Cancellation is tested against an event the fetcher sets,
  not against a sleep.

Coverage map and the reasoning behind each layer: `docs/collectors/TESTING.md`.

## 10. Evidence

`phase3-evidence/` holds the captured evidence, listed in its own README:

- `platform-probes.json` - 32 public GET requests, captured 2026-12-05T14:34:19Z,
  SHA-256 `be74611ab7f892d73aa1e20efbde3872418a7c63e184ed37fa2e7cb5d1b4a0d9`
- `01_full_regression_suite.txt` through `09_register_platforms.txt` - the suite,
  the import graph, byte-compile, the migration head, the git state, the diff stat,
  the baseline commit, and the registration script run twice plus a dry run
- `phase3_0_metrics.json` - per-file line counts and SHA-256 for every file this
  phase added or changed

## 11. Verification performed

| Check | Result |
| --- | --- |
| Full suite | 286 passed, 1 warning, 15.57s |
| Collector tests alone | 69 passed, 0.38s |
| Byte-compile `app/` and `scripts/` | clean |
| Import graph | no cycles; `app.collectors` depends on `app.core.states` and `app.engine.models` only; request-layer modules still import no routers |
| Migration head | `0003_engine_tasks`, unchanged - no schema change in this phase |
| Registration script | creates 6 sources on a fresh database, then reports 6 unchanged on a second run and 0 would create on a dry run |
| Baseline | `697edde` still HEAD; nothing committed, nothing staged; 36 untracked entries, all of them this phase's files and the earlier evidence bundles |

## 12. Corrections made during the phase

Recorded because they are the reason the capture script exists:

1. **Keybase returns `them` as an object, not a one-element list.** The catalog
   note said list; the probe showed an object, and that the absence body omits
   `them` entirely and carries `status.code 205`. The note and the shape
   documentation were corrected; the interpreter already tolerated both.
2. **Hacker News answers `null` as the entire body** for an unknown user, not an
   object with a null field. The interpreter treated that as an unexpected shape
   until it was fixed; a fixture now covers it.
3. **x answered `404`, not `200`, for an unknown handle** from a plain HTTP
   client. The exclusion stands, but the recorded reason now matches what was
   observed instead of what was remembered.
4. **Reddit is blocked from this network**, which no amount of reading its
   documentation would have revealed.

## 13. Limitations and open questions

- The catalog is six platforms. That is enough to prove every response shape and
  the whole pipeline, not enough to call a footprint complete.
- Reddit's successful path is untested because it could not be reached. Its
  blocked path is tested, because that is what happens.
- Rate limits for gitlab, codeberg and keybase were not observable in response
  headers, so those notes are documentation, not measurement, and are marked so.
- Codeberg's policy page currently serves a consent interstitial, so its policy
  text was not read during the capture.
- A registered source is still required before a run can check a platform;
  today that means running the registration script once per database.

The three decisions this report originally left open were answered at review on
2026-12-05 and are recorded in section 15.

## 14. Deliverables

| Deliverable | Path |
| --- | --- |
| Platform selection matrix | `docs/collectors/PLATFORM_MATRIX.md` |
| Collector architecture | `docs/collectors/ARCHITECTURE.md` |
| Detection reliability assessment | `docs/collectors/DETECTION_RELIABILITY.md` |
| Unified result schema | `docs/collectors/RESULT_SCHEMA.md` |
| Security and privacy considerations | `docs/collectors/SECURITY_PRIVACY.md` |
| Testing strategy | `docs/collectors/TESTING.md` |
| Proposed Phase 3.1 plan | `docs/collectors/PHASE_3_1_PLAN.md` |
| Documentation index | `docs/collectors/README.md` |
| This execution report | `reports/PHASE_3_0_EXECUTION_REPORT.md` |
| Final review before commit | `reports/PHASE_3_0_FINAL_REVIEW_REPORT.md` |
| Evidence | `phase3-evidence/` (13 files) |
| Code | `app/collectors/` (7 modules, 876 lines) |
| Tests | `tests/test_collectors.py`, `tests/test_collectors_integration.py` |
| Scripts | `scripts/register_platforms.py`, `scripts/capture_platform_evidence.py` |

## 15. Decisions received at review (2026-12-05)

| Decision | How the code and docs now reflect it |
| --- | --- |
| Initial platform set: the five verified platforms; reddit in the catalog but **disabled by default** and not described as operational | `Platform.enabled_by_default` and `Platform.disabled_reason` added; reddit is the only entry with them set; `scripts/register_platforms.py` skips it (and records the skip in `phase3-evidence/09_register_platforms.txt`) unless `--include-disabled` is passed; `PLATFORM_MATRIX.md`, `DETECTION_RELIABILITY.md`, `ARCHITECTURE.md`, `SECURITY_PRIVACY.md` and `TESTING.md` updated; `test_catalog_is_reviewable_data` and `test_registry_serves_every_catalog_platform` pin the behaviour |
| Confidence model: `0.95`/`0.9` are evidence-strength scores, not calibrated probabilities; no precision or recall claimed | the constants in `detection.py` carry that statement; `DETECTION_RELIABILITY.md` has a confidence-model section with the scale and what the numbers do not mean; `RESULT_SCHEMA.md` describes the field the same way |
| 3.1 scope: harden the five verified collectors, no catalog expansion until documented acceptance criteria are met | `PHASE_3_1_PLAN.md` rewritten around five hardening workstreams and nine acceptance criteria; the expansion step is out of scope |
| Execution interface: the existing FastAPI investigation workflow only; no independent network path, CLI ruled out | `PHASE_3_1_PLAN.md` 3.1.1 extends the existing investigation request; `ARCHITECTURE.md` states that `CollectorRunner` is not a user-facing execution surface |

Phase 3.0 stops here. Phase 3.1 has not been started, and the 3.1 plan awaits
agreement on its acceptance criteria.
