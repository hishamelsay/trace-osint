# Evidence manifest - Phase 2.1.1 remediation

Captured at the commit: `8d2fec6 Phase 2.1.1 remediation: benchmarks, docs, evidence harness`

Python 3.12.16 on Linux 7.3.4 (x86_64)

Every file below is the verbatim output of the command in its description. Nothing in the bundle was edited by hand.

| File | Bytes | Lines | sha256 (16) | Produced by |
|---|---|---|---|---|
| `01_pytest_full.txt` | 814 | 10 | `56ff158f2026bfe7` | `./.venv/bin/python -m pytest -q` over the whole suite: the regression result. |
| `02_cancellation_tests.txt` | 2446 | 31 | `e6a61f07413acf18` | `pytest tests/test_engine_lifecycle.py -v -k "cancel or status_is"`: the twelve new tests. |
| `03_cancellation_consistency.txt` | 601 | 7 | `957a68e65d73cad3` | Progress counts beside the persisted row counts for each cancelled run. |
| `03_cancellation_stress.json` | 2849 | 121 | `6ec57d104ed7e730` | Raw output of `scripts/engine_e2e_stress.py --cancel`, one invocation per size. |
| `04_planning_benchmark.txt` | 1724 | 44 | `f1f17def0035193d` | `scripts/benchmark_planning.py --all`: lazy versus materialised planning, one process per mode. |
| `05_batch_rss.txt` | 2715 | 77 | `2b7457aa398d87d8` | `scripts/benchmark_batch_rss.py --all`: batch sizes 100/500/2000, one process per case. |
| `06_plan_tests.txt` | 1787 | 25 | `4f7ad7c4e40f8ef4` | `pytest tests/test_engine_plan.py -v`: the plan properties. |
| `07_settings_migration.txt` | 379 | 9 | `6fc09203e832567a` | The preparation batch setting, the Alembic head and the generated schema head. |
| `08_git_log.txt` | 1085 | 14 | `5b40e41ca0c93ac3` | `git log --oneline -14`: the history delivered with the snapshot. |
| `08_repo_hygiene.txt` | 23 | 1 | `f9a6a07bc054bae2` | `git status --porcelain`: what was uncommitted at capture time. |
| `09_project_tree.txt` | 2363 | 92 | `1350feebe1711b74` | The source, test, script and documentation tree. |
| `09_tracked_files.txt` | 8237 | 262 | `99e46109ad64e5a4` | `git ls-files`: every tracked file in the snapshot. |
| `10_import_graph.txt` | 3891 | 164 | `aa8cdcaff0e2168f` | `scripts/import_graph.py`: the internal import edges, checked for cycles. |
| `10_test_counts.txt` | 159 | 4 | `4c5a7cd0504adb1c` | `pytest --collect-only -q`: the collected test count. |
| `MANIFEST.md` | 0 | 0 | `e3b0c44298fc1c14` | This file. |

15 files.
