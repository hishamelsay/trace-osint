# Evidence manifest - Phase 2.1.1R adversarial audit

Captured 2026-12-05 13:43:18 EET at the commit `9352bd7 Phase 2.1.1R: keep the independent review package in the repository`, from a working tree whose changes are uncommitted (`13_complete_final_diff.txt` holds them, staged renames included).

Python 3.12.16 on Linux-7.3.4-x86_64-with-glibc2.35.

Every file below is verbatim command output, a raw result, or a generator. Nothing was edited by hand, and no
measurement was copied from an earlier report. The SHA-256 is the full digest of the file as it sits in this
directory. The bundles of the earlier passes are untouched and live in `phase211r-resolution-evidence/`.

| File | Bytes | Lines | SHA-256 | Produced by |
|---|---|---|---|---|
| `00_repository_state.txt` | 5,029 | 86 | `75a98726308493201a2a55b9642c10a28fecdea1fb13a411203cfa1e5a4fded8` | `git rev-parse`, `git log`, `git status --porcelain`, `git diff --stat`, `git diff HEAD --stat`, ancestry checks, interpreter and platform |
| `01_shutdown_determinism_audit.txt` | 10,552 | 190 | `cc435395d6389d04a545e2a3860bf8f1336ee1e9860f4c55b56d0d1fe7da12e3` | every wait in `tests/test_engine_shutdown.py`, the two documented seams, the gated workers, and the whole file passing |
| `02_shutdown_failure_and_concurrency_audit.txt` | 15,272 | 266 | `19397a701d786f5ed230bff1d8158abae40641c07fc523880ba289dec9769d44` | anchored dumps of the run's `finally`, `shutdown`, `submit`, `_publish_done` and `_release_transport_if_idle`, then the seven edge-case tests before and after the fixes |
| `03_progress_and_persistence_audit.txt` | 15,099 | 293 | `47e2f9a7a83243b2cdc3432675957966a3cbcb7759a60e74c6ba55cce925b15d` | the worker's one-transaction write, the lifecycle transitions, the cancelled write, startup recovery and `ProgressTracker.reconcile`, with the recovery and lifecycle suites |
| `04_sse_audit.txt` | 11,496 | 237 | `8be59ccd4f8c558dd00539481ea6bc0685c7b707b9077127735d19066aecf9a9` | `app/engine/events.py` in full, the SSE endpoint, and the thirteen event and stream tests |
| `05_findings_semantics_audit.txt` | 8,680 | 178 | `f94356aaf276e97025d0e6b90319d7ec8b4eff6f8098d00509f888947277a446` | `app/core/states.py`, `SourceWorker._classify`, every `NOT_FOUND` use in `app/`, and `tests/test_states.py` |
| `06_benchmark_integrity_audit.txt` | 8,783 | 105 | `5865213c6e9d439af82b3b057912efb97916d5bfe81a1ac2015f5f55330d3eee` | `verify_benchmark_claims.py`: every section D figure recomputed from the raw JSON and matched against the report's own table row |
| `07_batch_rss_rerun.txt` | 2,781 | 79 | `32781cd772746c61070c0a3e5afe832dd5cb54f3c694712a3ac5641b9f5524d9` | `scripts/benchmark_batch_rss.py --all`, one process per batch size, in this pass |
| `07b_full_lifecycle_20000_rerun.txt` | 96 | 1 | `278fb4e1346b3cbc8cc9fc8ebb0db6c331b26b6a02e7454482d16b28d480f6e9` | the attempted 20,000 rerun that was killed by the command window while the 50,000 case was in flight |
| `07c_full_lifecycle_50000_rerun.txt` | 5,002 | 173 | `af52e8a2caaf10a2f937626bba11c86c91d08cdfcf701b579e6cf108af464723` | `scripts/engine_e2e_stress.py --case 50000` launched detached, polled to exit, with its log and raw JSON |
| `08_pool_teardown_investigation.txt` | 3,750 | 54 | `8646329275a28a6e1b8c007cb135f3a61d996437bb71c0100e6a734a386c67d2` | the teardown traceback from the earlier bundle, a fresh cancellation run with the occurrence count, and `pool_teardown_probe.py` |
| `09_report_consistency_audit.txt` | 4,990 | 89 | `bd3eda6319af3ae5685cfe4d959f2b486f5ec4fb3f19df0928303817a2dc3a46` | `audit_report_consistency.py`: the pre-audit tree rebuilt from HEAD plus the recorded diff, 340 anchored excerpts, 26 cited tests, the manifest, the ancestry and the four report claims that do not hold |
| `10_regression_tests.txt` | 21,016 | 329 | `f71af7b821dda04e869b1a82d3b69b0e2af62b5cdaa44eb510709e04c240d636` | the six failing tests against the pre-fix tree and the same selection passing after the fixes |
| `11_full_test_suite.txt` | 518 | 13 | `c47e7373c4e57e0bf22391a7c3526ae618d05bee86b1f85cd67211fdd7b5f4e7` | the whole suite, the shutdown file alone, and eight consecutive runs of it |
| `12_security_and_migrations.txt` | 583 | 17 | `32064fe03e395c79e27dc448464e9af4de37d34179b2612fd53f66bf395113df` | `alembic heads`, the security and migration subset, the import graph and `compileall` |
| `13_complete_final_diff.txt` | 72,840 | 1,525 | `ccdc15c0a17f783b88cb385d7f189c5914339783526a724f274dba3f3f7baccd` | `git diff HEAD` (staged and unstaged, renames included), `git status --untracked-files=all`, and a digest of every file in this bundle |
| `audit_report_consistency.py` | 9,930 | 247 | `2b88bad02b11d8e99eb7893231f41aed5b96199dfb6f910b8da49ae757b976c9` | the report-consistency auditor |
| `build_adversarial_audit_report.py` | 38,960 | 699 | `8df0de10d87d97a1b89548312d3c1696aec170ac220eedb6dc3bdf8e1fa7bf42` | the report's generator |
| `build_manifest.py` | 5,650 | 97 | `2016aaee5bd6bd04be6334e8736fa38322a22bd03797c10b9924cdfbcbfde23b` | this manifest's generator |
| `pool_teardown_probe.py` | 3,164 | 84 | `411c39201d5fb5cd4dcd0da2281a42c54abb54531a919c87d31228ac98f69efd` | the probe that cancels a task inside an open transaction and reads the database afterwards |
| `verify_benchmark_claims.py` | 6,938 | 164 | `008a3575546fdbde78dcb7863bd14b4519f9bba69d1fe02e5861ad8269ef6cf5` | the benchmark-claim verifier |
| `reports/PHASE_2_1_1R_ADVERSARIAL_AUDIT_REPORT.md` | 45,056 | 768 | `38c893908ce4f2ff3e5c7421b605cc27bf31033d585d522bc7667141fdec708c` | `build_adversarial_audit_report.py` |

## Correction after the independent pre-commit review (2026-12-05)

`reports/PHASE_2_1_1R_ADVERSARIAL_AUDIT_REPORT.md` was corrected after this bundle was
captured. Its D5 section described the pre-fix mechanism and the failing result wrongly
(the review's finding R-03): the pre-fix `close()` never evicted queued events, and the
reproduced pre-fix symptom is a stream that never ends (`TimeoutError`), not an empty
list. The defect, its fix and its regression test are unchanged.

The row above records the corrected file. At capture time the file was 43,969 bytes, 755
lines, SHA-256 `d3399cfcf9a19d5ada234731df614814222c02a9bd76b123190d63e686332149`.
Nothing else in this bundle was edited, and no measurement was changed.
