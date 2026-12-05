# Phase 3.0 final review before commit

Project: TRACE OSINT (`/downloads/trace-osint`)
Baseline: `697eddeca6a89a458c9023c226d88d763f0912b0` - "Phase 2.1.1R: single-entry transport release and deterministic shutdown tests", branch `main`
Review date: 2026-12-05
State: the Phase 3.0 change set is staged and verified as one isolated commit. **The commit object has not been created yet**; it is created on approval, with the message in section 9.

## 1. Working tree, file by file

`git status --porcelain -uall` before staging reported 3 modified tracked files
and 84 untracked files. Every one of the 84 is classified below; nothing is
unaccounted for.

### 1.1 Staged for this commit (39 files)

| Area | Files | What they are |
| --- | --- | --- |
| Collector package | 7 | `app/collectors/`: `__init__`, `models`, `platforms`, `detection`, `base`, `registry`, `runner` |
| Engine hook | 3 (modified) | `app/engine/models.py`, `app/engine/worker.py`, `app/engine/manager.py` |
| Tests | 2 | `tests/test_collectors.py`, `tests/test_collectors_integration.py` |
| Scripts | 2 | `scripts/register_platforms.py`, `scripts/capture_platform_evidence.py` |
| Documentation | 8 | `docs/collectors/`: index plus the seven requested documents |
| Evidence | 13 | `phase3-evidence/`: capture, suite output, import graph, byte-compile, migration head, git state, diff, registration runs, metrics, README |
| Report | 2 | `reports/PHASE_3_0_EXECUTION_REPORT.md` and `.pdf` |
| Review report | 2 | `reports/PHASE_3_0_FINAL_REVIEW_REPORT.md` and `.pdf` (this document) |

Staged statistics: **39 files and 6 deletions.** The six deletions are the six
replaced lines inside the three engine files; no line of committed work is
removed anywhere else. The insertion count moves by a few lines every time this
report is regenerated, so `git diff --cached --stat` at commit time is the
authoritative figure; the 37 Phase 3.0 files before this report accounted for
4,272 insertions.

### 1.2 Deliberately left untracked (50 files)

| Group | Files | Why it stays out |
| --- | --- | --- |
| `phase211r-adversarial-audit-evidence/` | 22 | Earlier phase's audit bundle. Never tracked; not part of Phase 3.0 |
| `phase211r-resolution-evidence/` | 18 | Later files of an earlier phase's bundle whose first 22 files are already tracked. Not part of Phase 3.0 |
| `reports/` earlier reports | 10 | `FULL_PROJECT_EXECUTION_HANDOVER_REPORT.md`, eight `PHASE_2_1_1R_*` reports and one `.pdf` pair member. Earlier deliverables, left exactly as they were |

None of these is touched, moved or deleted by this work. They are not evidence
for Phase 3.0 and including them would mix two phases into one commit.

## 2. Diff review of the three modified engine files

Full diff: `git diff --cached -- app/engine/`. Three hunks in `manager.py`, two
in `models.py`, three in `worker.py`.

| File | Hunk | Assessment |
| --- | --- | --- |
| `models.py` | import of `VerificationStatus`; four optional fields on `TaskOutcome` | additive only; every existing field and default is unchanged, so every existing constructor call still works |
| `manager.py` | import; one `CollectorRegistry.default()` in `__init__`; `_worker()` passes it | one attribute, one keyword argument; lifecycle, shutdown, transport ownership untouched |
| `worker.py` | import; optional `collectors` parameter; new `_collector_for`; the collector branch in `_classify`; `_persist` passes the detection through | the collector branch returns before the old code runs, so the old path is byte-identical for every non-catalog source; `_persist` falls back to the previous values whenever the collector set nothing |

No change to the request manager, the network policy, the scheduler, the
concurrency controller, the rate limiter, the retry policy, the event bus or any
API route. The one network execution path is unchanged, which is what the
interface decision requires.

## 3. Test results on the staged tree

| Run | Result |
| --- | --- |
| Full suite (`pytest -q`) | **286 passed**, 1 warning, 19.41s |
| Collector tests alone | **69 passed**, 1 warning, 0.62s |
| Byte-compile `app/` and `scripts/` | clean |
| Import graph | no cycles; request-layer modules still import no routers |
| Migration head | `0003_engine_tasks`, unchanged: no schema change |

Before this phase the suite was 217. The 69 added tests are 67 unit tests over
the collector layer and 2 integration tests that run a real investigation
against a local server and read the stored findings back. No existing test was
modified, skipped or weakened: the only test file touched by this commit is a
new one.

## 4. Confidence-model clarification

`0.95` and `0.9` are **evidence-strength scores on a fixed, documented scale, not
calibrated probabilities.**

| Score | What it encodes |
| --- | --- |
| `0.95` | the platform's own API record named this handle |
| `0.9` | the platform's own clean absence answer: 404, empty array, null record |
| `0.6` | a page-level not-found marker (reserved; no catalog platform uses it) |
| `0.5` | a page that mentions the handle (reserved; no catalog platform uses it) |
| `null` | no evidence either way |

What they do not mean: not "95% likely this account is real", not "95% likely
this is the person", not comparable across platforms in a statistical sense, and
not calibrated against anything, because no labelled ground-truth dataset exists
for these platforms.

**No measured precision or recall is claimed anywhere in this project.** The
live capture verifies response shapes and the two end states per platform; it is
not an evaluation against ground truth.

Where this is now stated: the constant block in `app/collectors/detection.py`,
the confidence-model section of `docs/collectors/DETECTION_RELIABILITY.md`, the
field description in `docs/collectors/RESULT_SCHEMA.md`, and section 6 of the
execution report.

## 5. Platform readiness matrix

| Platform | Live check 2026-12-05 | Absence signal | Enabled by default | Detection operational | 3.1 hardening focus |
| --- | --- | --- | --- | --- | --- |
| github | `200` + `login` | `404` | yes | yes | rate-limit handling, renamed logins, organisation records |
| gitlab | `200` + `username` in an array | `200` + `[]` | yes | yes | partial-match risk: the users endpoint can return a different user |
| codeberg | `200` + `login` | `404` | yes | yes | Gitea error bodies must never be read as records |
| hackernews | `200` + `id` | `200` + `null` | yes | yes | large record bodies, no rate-limit headers to observe |
| keybase | `200` + `them.basics.username` | `200` + `status.code 205`, no `them` | yes | yes | a `status.code` that is neither 0 nor 205 is currently an unknown state |
| reddit | `403` + HTML for both | none observed | **no** | **no** | blocked from this network; verification must come from the deployment network |

"Detection operational" means the endpoint produced both ends of the signal in
the recorded capture. It is a statement about the endpoint, not a precision
claim.

## 6. F-01 to F-04

All four remain documented in
`reports/PHASE_2_1_1R_FINAL_INDEPENDENT_REVIEW_2.md`. None is fixed or closed by
this commit, and none is made worse in substance.

| Finding | Status after this change |
| --- | --- |
| F-01 - the race test's discrimination rests on a wall-clock delay | Unaffected. `tests/test_engine_shutdown.py` is not touched by this commit |
| F-02 - README test counts stale (`README.md:78`, `:86` say 216) | Still open, and **the gap widened**: the suite is now 286, not 217. The README is deliberately not edited here to keep this commit isolated, as agreed when F-02 was deferred. The follow-up commit should change both occurrences to 286, or drop the number |
| F-03 - a close failure is silent when nobody awaits it | Unaffected in substance. Its two cited line numbers move by +3 (`app/engine/manager.py:380` -> `:383`, `:403` -> `:406`) because this commit adds three lines above them. The finding's text and severity are unchanged |
| F-04 - the race test's docstring describes the pre-fix dynamics | Unaffected. Same file as F-01, untouched |

## 7. Confirmation: nothing unrelated can enter this commit

- The staged set is exactly the 39 paths in section 1.1, listed by name in
  `git diff --cached --name-status` (`phase3-evidence/07_modified_files_diff.txt`).
- No file under `phase211r-adversarial-audit-evidence/`, `phase211r-resolution-evidence/`
  or the earlier `reports/` set is staged.
- No user file, database, `.env`, virtual environment or cache is staged; all are
  ignored by the existing `.gitignore`.
- No destructive operation has been run: no reset, no checkout, no stash, no
  rebase, no history rewrite, no deletion. The only git write commands used were
  `git add` on the paths above.

## 8. Platform-set decision, as implemented

Reddit is in the catalog and **disabled by default**:
`Platform.enabled_by_default=False` with a `disabled_reason` that records the
observed `403`s. `scripts/register_platforms.py` skips it and says why;
`--include-disabled` registers it deliberately.
`phase3-evidence/09_register_platforms.txt` shows both behaviours and the
resulting source rows. Two existing tests now pin it: the catalog test asserts
reddit is the only disabled platform and carries a reason, and the registry test
asserts it still has a collector, so disabling is a default rather than a
removal. Nothing in the documentation calls reddit detection operational.

## 9. The prepared commit

Subject:

```
Phase 3.0: username collector architecture, platform catalog and detection policy
```

Body:

```
Adds app/collectors: a catalog of six public platforms, one detection policy
shared by all of them, a registry that only serves the catalog, and a bounded
runner for work outside an investigation.

The engine now stores what a collector concluded - state, verification,
confidence, evidence and the public profile URL - instead of recording every
check as inconclusive. Sources that are not catalog platforms keep the
transport-only classification unchanged, which the existing suite proves.

Five platforms were verified against their live endpoints on 2026-12-05
(phase3-evidence/platform-probes.json). Reddit answered 403 for both an existing
and an unknown handle from that network, so it stays in the catalog with
enabled_by_default=False and its detection is not described as operational.

Confidence 0.95/0.9 are evidence-strength scores on a fixed scale, not
calibrated probabilities; no precision or recall is claimed.

69 new tests; full suite 286 passed.
```

Creating it is one command: `git commit` with the message above on the staged
set. Nothing else is staged, so the commit contains exactly section 1.1.

## 10. Outstanding risks

| Risk | Severity | Where it is tracked |
| --- | --- | --- |
| F-02: README still says 216 tests; the suite is 286 | Low, documentation | this report, section 6; deferred follow-up commit |
| F-01, F-03, F-04 remain open | Low to medium, test-only and one log line | the earlier review report, unchanged |
| Reddit detection unverified | Medium for coverage, zero for correctness: it cannot produce a false finding while disabled | matrix, catalog `disabled_reason` |
| Rate limits for gitlab, codeberg and keybase unmeasured | Low | matrix and `DETECTION_RELIABILITY.md` |
| Codeberg's policy page serves a consent interstitial | Low | matrix |
| A platform changes shape silently | Medium, inherent | the 3.1 guard in `PHASE_3_1_PLAN.md` 3.1.2 |
| A handle that exists is not a person | Inherent | `DETECTION_RELIABILITY.md`, `RESULT_SCHEMA.md` |
| No API-level source selection yet, so a run uses every registered source | Medium for usability | `PHASE_3_1_PLAN.md` 3.1.1 |

## 11. Proposed Phase 3.1 acceptance criteria

Restated here for sign-off; the full plan is `docs/collectors/PHASE_3_1_PLAN.md`.

1. Each of the five verified platforms has fixtures for: existing record, clean
   absence, renamed record, non-JSON `200`, wrong shape, `429`, `403`, `5xx`,
   transport failure, invalid handle.
2. A property test over (shape, status) shows only the two documented signals can
   produce `FOUND` or `NOT_FOUND`.
3. Every platform has a written edge-case list, each item covered by a test.
4. A shape change in the documented identifier field produces `UNKNOWN` plus a
   warning, never a silent misreading.
5. Error classes (policy block, rate limit with and without `retry-after`, DNS
   failure, connect versus total timeout, transient versus persistent `5xx`,
   redirect to an unapproved host) are distinguished, tested, and each has its
   own evidence sentence.
6. Evidence text is asserted for every state and never contains response body
   content.
7. An unknown or disabled source in a selection is a `422` naming the reason, and
   the plan contains exactly the selected sources.
8. Reddit is still disabled by default and still not described as operational.
9. The full suite passes, the capture is refreshed and diffed, and the
   documentation matches the code.
