# Evidence manifest - Phase 2.1.1R final verification

Captured 2026-12-05 13:02:05 EET at the commit `9352bd7 Phase 2.1.1R: keep the independent review package in the repository`, from a working tree whose verification changes are uncommitted (`16_final_diff.txt` holds them).

Python 3.12.16 on Linux-7.3.4-x86_64-with-glibc2.35.

Every file below is the verbatim output of the command named beside it, or the raw JSON the report reads. Nothing in the bundle was edited by hand, and no measurement was copied from an earlier report. The SHA-256 is the full digest of the file as it sits in this directory.

The files the earlier findings-resolution delivery produced are preserved unchanged in `prior_bundle/`, because this directive's numbering reuses some of their names. They were moved, not edited.

| File | Bytes | Lines | SHA-256 | Produced by |
|---|---|---|---|---|
| `00_repository_state.txt` | 11,372 | 283 | `24f65f6e1e80c31e06caec708e0a2b3745d951044ae51b33943200530e5e4a4c` | `git rev-parse --show-toplevel`, `git rev-parse --abbrev-ref HEAD`, `git rev-parse HEAD`, `git log --oneline -5`, `git status --porcelain` (both untracked modes), `git diff --stat`, `git ls-files`, directory listings and `cat pyproject.toml` |
| `01_shutdown_source_review.txt` | 41,914 | 847 | `21cbe2f95e05b08fcfa6f69a4472ff43893b943a13380eead8c0d27fd6a2109f` | `make_source_review.py`: anchored source dumps of `app/engine/manager.py`, `app/engine/events.py`, `app/engine/worker.py`, `app/engine/progress.py`, `app/engine/scheduler.py` and the lifecycle tests, at `52f1220` and in the working tree |
| `02_shutdown_lifecycle_test.txt` | 3,092 | 41 | `60530b7bae9507b1ac5342e0c2b60d10e322974e438120f1e34ebfd6d38478ba` | `pytest tests/test_engine_shutdown.py -v -k '<the four lifecycle tests>'`, then the same file's tests against the pre-fix code at `52f1220` |
| `03_shutdown_regression_tests.txt` | 3,093 | 38 | `a4a1fd0509b7c0fabbaa20f669f1c57761d84dba4871b2c017f74eb6ff068c57` | `pytest tests/test_engine_shutdown.py -v` |
| `04_full_lifecycle_benchmarks.txt` | 8,652 | 277 | `d302db0e00beaa227f0e4e12120db4da1c8f22cde0c81cf79428afb6164b310b` | `scripts/engine_e2e_stress.py --case 5000` and `--case 20000` (full lifecycle, real persistence); the 50,000 case did not fit the per-command limit |
| `05_dispatch_only_benchmark.txt` | 2,899 | 92 | `2e34c01e68a49ce2ad0690cde8d065d90c781de83efa94b54b9a5de7c37d220e` | `scripts/engine_e2e_stress.py --case 50000 --no-persist` |
| `06_preparation_benchmark.txt` | 1,033 | 51 | `58b3db742e779b5051f46e68a685bf7954cdde663a7437a5434129a80f25821a` | the preparation block extracted from the two category A results of this pass |
| `07_cancellation_benchmark.txt` | 7,222 | 181 | `63447de86a724db4267b1ab7d80d6e8f782d89d7a0a48f5636e7ec25d2726404` | `scripts/engine_e2e_stress.py --cancel` (three cancellation cases, real worker and persistence path) |
| `08_planning_memory_benchmark.txt` | 1,788 | 46 | `eef2117aa823d58ea32685f3803d1c1012ea9cec109ca174cae0c66e97104f5d` | `scripts/benchmark_planning.py --all` |
| `10_progress_accounting_tests.txt` | 5,579 | 36 | `5004bceeadd0926f8588e175776e13423ebb44ee6fcb0f08781dbf713d88483a` | `pytest -v <the 17 state, cancellation and accounting node ids>` |
| `11_findings_semantics_tests.txt` | 1,965 | 22 | `3281f65e81d538f1e491b8a47a22a95dad28d5faec33b883e2af161bbc0e72ad` | `pytest -v <the 3 findings node ids>` |
| `12_sse_terminal_event_tests.txt` | 2,081 | 27 | `ccda6465d4cd50768064ebbb21d868b34a04a1111d89007e2942ecac0b0c0354` | `pytest tests/test_engine_lifecycle.py tests/test_engine_shutdown.py -v -k 'events_endpoint or subscriber or stream or terminal_event or queue_is_full'` |
| `13_batch_rss.txt` | 2,781 | 79 | `05d7ff57fe68ae75bf4ab43b1554b714e754be434adca8ae46293d1e4771c6ca` | `scripts/benchmark_batch_rss.py --all` |
| `14_full_regression_suite.txt` | 855 | 12 | `209cd7146d8e994ad5ba61612d2567bb5fdbe13aee3fbdad5c51c703e60c868d` | `pytest -q` over the whole suite |
| `15_security_and_migrations.txt` | 1,190 | 24 | `c7f0737b558a2aff47daaca94476b4307bb92432b8b4b2a018b227652b26804d` | `alembic heads`, `pytest tests/test_engine_pinning.py tests/test_engine_network.py tests/test_engine_retry_after.py tests/test_engine_requests.py tests/test_migrations.py -q`, `scripts/import_graph.py`, `python -m compileall -q app scripts` |
| `16_final_diff.txt` | 43,291 | 1025 | `904519a8c6cf415ee26724d6441cef8d6f68a2019d5a1513524a361bd10878e9` | `git diff --stat`, `git diff` and `git status --porcelain --untracked-files=all` |
| `build_final_verification_report.py` | 55,537 | 1117 | `3a6e9f95dc1d4e0b9319a316bf31b543f3d36ec7f87551d4fe4ac4da5c344722` | the final verification report's generator |
| `build_manifest.py` | 6,372 | 129 | `d7b902c579ae745962f88f620f43797186d65ec3cdbf72512f7d772280f1718e` | this manifest's generator |
| `build_resolution_report.py` | 41,610 | 923 | `a3367d08d99d6180b6f28cc425f3338f560c39fff93058c16851e1a2ec532989` | the earlier findings-resolution report's generator |
| `data/cancellation.json` | 3,885 | 148 | `f6da979d5f386dfcea581cbede31d05387955af7c6ac4154f84aa4b7c248ad85` | raw results of the three category D runs |
| `data/e2e_batch_sweep.json` | 4,606 | 178 | `50bab46cd9b482514d4bfebd7ed7d026d88c82ffba08521decc192b7f7db5d94` | raw results of the batch-size sweep |
| `data/e2e_dispatch_only.json` | 1,888 | 78 | `5c264cdea176e14ccb39a9d18d9ede4ba704cc2b055182db1d4f843ebe67e303` | raw result of the category B run |
| `data/e2e_full_lifecycle.json` | 5,582 | 222 | `0a37a11100bbe4d06a97ab16fedfb9ae7cd7905b53846c7cd27331496aeae376` | raw results of the two category A runs of this pass |
| `make_source_review.py` | 6,884 | 145 | `02ae8c972a30cf2daf903af3851c46c01e6173ac61855f2d944e2509be0b8ac0` | the source-review generator |
| `prior_bundle/01_pytest_full.txt` | 821 | 11 | `1b8123732abb1c10075ed17c1239703f4792a5e762be7e4f4575c7b056a135d8` | (no description recorded) |
| `prior_bundle/02_lifecycle_and_shutdown_tests.txt` | 5,337 | 61 | `cec37f08db0a6ff632f34ba26c02afb4f90efd0266e28ca24657d317e62e924e` | (no description recorded) |
| `prior_bundle/03_security_subset.txt` | 659 | 9 | `3700007d5ec7e31c0da95e9a85dd9ca01a52bde3986a364f799e70572da7fa90` | (no description recorded) |
| `prior_bundle/04_import_graph.txt` | 3,898 | 165 | `b2792f3231205aab0fdcf16d69caa90997eb20fcce02b8b6b0dc2a70283c7d1b` | (no description recorded) |
| `prior_bundle/05_migrations.txt` | 769 | 13 | `d45db9a5d91e1537a39b09677108c04a77aa012fdb5d0b194c9fb73b646dd539` | (no description recorded) |
| `prior_bundle/06_e2e_full_lifecycle_5k.txt` | 2,815 | 90 | `72ac819c4483f128dc7963d7e8f8313ba654f64e67dfb5d40946dfb39647402c` | (no description recorded) |
| `prior_bundle/07_e2e_full_lifecycle_20k.txt` | 2,838 | 90 | `3e216445fa679980a6dbf85a102e619ce68696b4f4e50ee80b8b78b6a72a4ffa` | (no description recorded) |
| `prior_bundle/08_e2e_full_lifecycle_50k.txt` | 2,841 | 90 | `edb66dccc96260eaa01ee0a56b9dc27dd1ba5e9cbae61d4e88f90d9d8ae3f5c3` | (no description recorded) |
| `prior_bundle/09_e2e_dispatch_only_50k.txt` | 2,824 | 90 | `d159545e0f7b2f1611b3e78b9832ed0deecde48c2c8f1b36f500cc7dc213c682` | (no description recorded) |
| `prior_bundle/10_e2e_batch_sweep.txt` | 7,189 | 205 | `34599257c19253fffcbf2b1ee2661c6c14bc8cdca13ed4ab947215e3d17057b5` | (no description recorded) |
| `prior_bundle/11_cancellation_stress.txt` | 8,800 | 203 | `8176af5a09bc6835928dd7ba7f61b8d3c4a23e7317b388a46fd59bd8a3a44b35` | (no description recorded) |
| `prior_bundle/12_planning_benchmark.txt` | 1,725 | 44 | `1559c90bd177463b1a57b6a86eec6335d9a0edb4bfadf9ccb8025f9309eaeda8` | (no description recorded) |
| `prior_bundle/14_git_status.txt` | 1,704 | 35 | `0ac1c614168ab3d446bfc3574f387d70f1fe452f0be5dac7f57606222dd08de1` | (no description recorded) |
| `prior_bundle/16_secrets_scan.txt` | 809 | 13 | `8b86a5d72ce8ab3d926be83f010d652d11bd9c8b0834b0f1ffccb8fc095aa600` | (no description recorded) |
| `reports/PHASE_2_1_1R_FINAL_VERIFICATION_REPORT.md` | 75,936 | 1246 | `b640d249d210cc31e4c70bb365fd99492b21b564e502e0e2df73b9447965bb31` | `phase211r-resolution-evidence/build_final_verification_report.py` |

39 files.

## Notes added after the independent pre-commit review (2026-12-05)

* **Why there is no `09_*` file.** The numbering in this bundle has a gap at 09. It is a
  numbering gap, not a lost artifact: the sixteen files listed above are every output
  this pass produced, and the batch-size sweep that a 09 entry would have carried is
  recorded in `data/e2e_batch_sweep.json` and `13_batch_rss.txt`.
* **Why `14_full_regression_suite.txt` records 208 tests.** It is the verbatim output of
  `pytest -q` at this bundle's capture time (13:02), before the seven Phase 2.1.1R
  regression tests were added. The working tree now collects and passes 215 tests. The
  file is left exactly as captured; this note explains the difference.
