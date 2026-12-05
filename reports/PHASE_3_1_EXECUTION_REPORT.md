# Phase 3.1 execution report - hardening the five verified collectors

Phase: 3.1 (the first subphase of Phase 3; this report uses the plan's own
numbering, `docs/collectors/PHASE_3_1_PLAN.md`).
Commit the work started from: `70f46312aa385c160191bdf36f06b332c4b2f203`.
State: implemented in the working tree. **Nothing is committed.**

## 1. What was asked, and what this change does

The scope was set by the project owner: harden the five collectors whose
detection was verified against live endpoints - detection accuracy,
false-positive resistance, error classification, evidence quality - without
expanding the catalog, without enabling Reddit, and without touching the
investigation workflow or the request-management controls. The nine acceptance
criteria in `reports/PHASE_3_0_FINAL_REVIEW_REPORT.md` section 11 were adopted as
the definition of done, plus the two deferred documentation corrections F-02 and
F-04.

Five things changed:

1. **A run can be limited to chosen sources.** `POST /api/investigations` accepts
   an optional `sources` list; unknown, disabled or unreachable names are a `422`
   that says which. The engine plans exactly the selected sources, and `NULL`
   keeps the old meaning of "every registered source".
2. **The enabled catalog registers itself at startup**, idempotently, skipping
   every platform marked disabled and never overwriting an operator's row.
3. **The interpreter was rebuilt around one closed failure vocabulary.** Every
   non-definitive finding now carries `detail.error_class` from `ERROR_CLASSES`
   (24 classes), each with its own evidence sentence.
4. **Shape changes are guarded per platform.** A record that loses the identifier
   field is `UNKNOWN` plus a WARNING, never an absence; the Keybase
   `status.code`, the GitLab record scan and the Keybase object-or-list record
   are all read from the documented shape.
5. **Evidence is asserted, not just written, and no response text is stored at
   all.** No response body content reaches an evidence string or a detail value.
   A record naming a different account leaves `identifier_matched: false`,
   `identifier_shape` and `returned_count`; the identifier itself is dropped. A
   value copied out of a record survives only as a token from a fixed vocabulary.

Reddit is untouched in behaviour: still in the catalog, still
`enabled_by_default=False`, still not registered by the application, still
rejected by the API as a selection.

## 2. The nine acceptance criteria, one by one

| # | Criterion | Verdict |
| --- | --- | --- |
| 1 | Ten fixtures per verified platform | **met** |
| 2 | A property test over (shape, status) | **met** |
| 3 | A written edge-case list per platform, each item tested | **met** |
| 4 | A shape change in the identifier field is `UNKNOWN` plus a warning | **met** |
| 5 | Error classes distinguished, tested, each with its own sentence | **met** |
| 6 | Evidence asserted for every state, never body content | **met** |
| 7 | Unknown or disabled source is a `422`; the plan holds exactly the selection | **met** |
| 8 | Reddit still disabled and not described as operational | **met** |
| 9 | Suite green, capture refreshed and diffed, documentation matches the code | **met** |

Evidence for each, with the file and test that settles it, is in
`phase3-evidence/PHASE_3_1_VERIFICATION.md` (generated from the captured run, not
retyped). In short:

**1.** `tests/test_collector_edge_cases.py` holds `SITUATIONS`: the nine canned
situations (existing record, clean absence, renamed record, non-JSON `200`, wrong
shape, `429`, `403`, `5xx`, transport failure) for each of the five verified
platforms, parametrised over both, plus
`test_invalid_handle_never_reaches_the_network` for the tenth.

**2.** `tests/test_collector_properties.py` generates 273 cases from a fixed seed
across all six catalog platforms and asserts four invariants: a body that never
mentions the handle cannot produce `FOUND`; the documented existing-record shape
always produces `FOUND`; `NOT_FOUND` only comes from a documented absence signal;
every outcome is well formed and deterministic. A separate 1,200-case sweep
asserts the strongest single claim - no handle in the body, no hit - and
`test_the_generator_produces_every_outcome` keeps the run from being vacuous.

**3.** `docs/collectors/EDGE_CASES.md` lists each platform's own cases, what the
collector does with each, and the test that covers it.

**4.** `test_identifier_shape_change_is_unknown_and_warns`, parametrised over the
five platforms, asserts `UNKNOWN` `missing_identifier` and a captured WARNING
record. `test_a_known_absence_does_not_warn` keeps the guard from crying wolf.

**5.** `tests/test_collector_errors.py` drives all 24 classes from real
`FetchResult` objects, asserts the vocabulary is closed and fully reachable, that
no call site invents a class, and that no two classes share an evidence sentence.
The pairs criterion 5 names are separately parametrised: connect versus total
timeout, transient versus persistent `5xx`, DNS versus connect failure,
network-block versus redirect-block, size versus redirect limit, policy block
versus plain refusal. Rate limits with and without `retry-after` share a class by
design and are separated by the sentence and by `detail.retry_after`.

**6.** `tests/test_collector_evidence.py` plants a marker in every string of every
fixture body and asserts it never appears in evidence or in `detail`; asserts
evidence is a complete sentence, under 600 characters, naming the platform and
the handle; asserts the `detail` key set is closed and every string in it is at
most 120 characters; asserts definitive findings are `VERIFIED` with a score and
the rest are `INCONCLUSIVE` with none. One real defect was found by these tests
and fixed: the renamed-record sentence quoted the platform's returned identifier
verbatim, which is body content. The first fix only quoted it when it looked
like a handle; the final rule is stricter and has no exception clause - the text
is dropped entirely and `detail` records only whether the identifier matched,
whether it was handle-shaped and how many identifiers came back.
`test_no_platform_string_is_stored_in_a_finding` asserts it for every catalog
platform, and the generated sweep asserts it for every renamed case.

**7.** `tests/test_source_selection.py` covers a stored selection in the
registry's spelling, `null` meaning all sources, `422` for an unknown name (with
the registered names listed), a disabled source, a source with no base URL, a
blank name, a duplicate name and an empty list, plus the planner: exactly the
selected sources; case-insensitive matching; and zero tasks - not "everything" -
when a selected source has since been removed.

**8.** Registration skips it, the API rejects it as a selection,
`test_reddit_is_still_disabled` asserts the flag and the reason, and the refreshed
live capture shows `403` for both the existing and the absent probe again.

**9.** 806 tests pass (751 without the integration marker). The live capture was
refreshed on 2026-12-05T16:15:09Z into a new file, never over the Phase 3.0
capture, and diffed: 32 probes, **0 drifted**, all five verified platforms still
behave as the catalog says. Documentation was updated in the same change
(section 5).

## 3. What changed, by file

New:

| Path | What it is |
| --- | --- |
| `app/collectors/bootstrap.py` | Registers the enabled catalog at startup, idempotently, without touching existing rows |
| `migrations/versions/0004_investigation_selected_sources.py` | Nullable JSON column `investigations.selected_sources` |
| `docs/collectors/EDGE_CASES.md` | The written per-platform edge-case lists (criterion 3) |
| `tests/test_collector_errors.py` (102) | Failure classification |
| `tests/test_collector_edge_cases.py` (81) | Per-platform fixtures and guards |
| `tests/test_collector_evidence.py` (47) | Evidence quality |
| `tests/test_collector_properties.py` (273) | The generated sweep |
| `tests/test_source_selection.py` (17) | Selection, registration and the planner |
| `tests/collectors_shared.py` | Builders shared by the new collector test modules (the existing `tests` package makes the import ordinary) |
| `scripts/capture_evidence_31.sh` | Captures the offline verification evidence |
| `phase3-evidence/build_capture_diff.py` | Builds the capture diff |
| `phase3-evidence/build_phase31_verification.py` | Builds the verification page from the artifacts |
| `phase3-evidence/platform-probes-2026-12-05T16-15-09Z.json` | The refreshed live capture (the Phase 3.0 file is untouched) |
| `phase3-evidence/CAPTURE_DIFF.md`, `capture-diff.json` | The diff |
| `phase3-evidence/PHASE_3_1_VERIFICATION.md`, `phase3-evidence/phase31/` | The verification page and the raw artifacts |

Rewritten:

| Path | What changed |
| --- | --- |
| `app/collectors/detection.py` | Rebuilt: closed `ERROR_CLASSES`, per-class sentences, Keybase status-code reading, GitLab record scan, shape guards with warnings, no response text in evidence or detail |
| `app/collectors/models.py` | `Platform` gains `status_path`, `absent_status_values`, `present_status_values`, `record_wrapper`, `detail_fields`, `scan_all_records` |
| `app/collectors/platforms.py` | Keybase reads `status.code` and accepts `them` as an object or a list; GitHub records `account_type` |
| `app/db/models.py`, `app/db/repositories/investigations.py` | `selected_sources` column and create path |
| `app/api/schemas.py`, `app/api/validation.py`, `app/api/routers/investigations.py` | Optional `sources`, validated against the registry, `422` naming the reason |
| `app/engine/manager.py` | `_plan` applies the selection |
| `app/main.py`, `app/core/config.py` | Startup registration, `register_catalog_sources` setting |
| `app/db/schema_head.py` | Regenerated: head `0004_investigation_selected_sources` |

Existing tests: two changed, neither weakened.

- `tests/test_collectors.py::test_renamed_account_is_not_a_match` asserted
  `detail == {"returned_identifier": ...}` exactly. `detail` now also carries the
  platform, shape, status and error class, so the assertion checks the key and
  the class instead. The property under test - a rename is not a hit - is
  unchanged and now also asserted in three other places.
- Nothing else in the existing suite was edited except the F-04 docstring.

## 4. F-02 and F-04

**F-02 (README).** Fixed: the test count is now the measured 806 (from 216), the
module count 27, the status line describes Phase 3.1 instead of "Phase 3 has not
started", the schema head is `0004_investigation_selected_sources`, and the run
sequence now includes the catalog registration step with an honest note that the
application also does it at startup.

**F-04 (race-test docstring).** Fixed, docstring only: it now says the second
cancellation is what the *previous* implementation did, that on the corrected
code the run settles inside the first grace window so shutdown never issues one,
and that the delay is inert here and exists to reproduce the old race. F-01 was
left exactly as it is, per instruction: the `sleep(0.12)` is untouched.

**F-01 and F-03** are untouched, as instructed.

## 5. Documentation updated in the same change

`README.md`, `docs/api.md` (the `sources` field and its rules),
`docs/architecture.md` (the new column and startup registration),
`docs/collectors/README.md`, `TESTING.md` (the new test layers, the per-file
counts, the refresh-and-diff procedure, the generated sweep), `PLATFORM_MATRIX.md`
(the Phase 3.1 refresh), `DETECTION_RELIABILITY.md` (failure classification and
the no-body-content rule), and the new `EDGE_CASES.md`.

## 6. What was run

```bash
./scripts/capture_evidence_31.sh
# 806 passed, 1 warning in 17.09s
# 751 passed, 55 deselected (without the integration marker)
python3 scripts/capture_platform_evidence.py > phase3-evidence/platform-probes-2026-12-05T16-15-09Z.json
python3 phase3-evidence/build_capture_diff.py \
    phase3-evidence/platform-probes.json \
    phase3-evidence/platform-probes-2026-12-05T16-15-09Z.json
# 0 drifted probes
```

The raw outputs are in `phase3-evidence/phase31/`: `pytest_full.txt`,
`pytest_unit.txt`, `test_counts.txt`, `schema_head.txt`, `alembic_heads.txt`,
`head_commit.txt`, `git_status.txt`, `diff_stat.txt`.

## 7. Limitations, stated rather than hidden

- **The property sweep is seeded and bounded, not exhaustive.** It runs 273
  generated cases plus a 1,200-case no-handle sweep. The project has no
  `hypothesis` dependency and none was added; the invariants, not the library,
  are what make it a property test.
- **Challenge detection is marker-based** (five markers). A platform that words
  its challenge differently is classified `client_refused` rather than
  `policy_block`. Both are `ERROR`, so no finding can be wrong because of it, but
  the class can be less precise than the situation.
- **No string a platform wrote is stored anywhere in a finding.** The returned
  identifier is dropped and replaced by three facts about the comparison
  (`identifier_matched`, `identifier_shape`, `returned_count`); `account_type`
  survives only as a token from a fixed vocabulary. This is the strict rule the
  owner chose on 2026-12-05, after the first version of this change quoted a
  handle-shaped identifier back.
- **GitLab's `records_searched` counts records in one response.** No pagination
  is followed, because the endpoint answers a filtered search.
- **Rate limits for GitLab, Codeberg and Keybase remain unmeasured**, as recorded
  in `PLATFORM_MATRIX.md`. Reddit's detection remains unverified; it stays
  disabled.
- **No commit was made**, and no history was rewritten. The working tree carries
  the change for review.
