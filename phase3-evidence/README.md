# Phase 3.0 evidence

Everything a reviewer needs to check the claims in `docs/collectors/` and in
`reports/PHASE_3_0_EXECUTION_REPORT.md`, captured on 2026-12-05.

| File | What it is | How to reproduce |
| --- | --- | --- |
| `platform-probes.json` | 32 public GET requests to the six catalog platforms and the nine excluded ones: status, headers, body snippet, timestamp | `python3 scripts/capture_platform_evidence.py > phase3-evidence/platform-probes.json` |
| `platform-probes.log` | One line per probe with its status, as the capture ran | same command, stderr |
| `01_full_regression_suite.txt` | The whole suite on this tree | `./.venv/bin/python -m pytest -q` |
| `02_collector_tests.txt` | The two collector test modules | `./.venv/bin/python -m pytest tests/test_collectors.py tests/test_collectors_integration.py -q` |
| `03_import_graph.txt` | Module import graph and cycle check | `./.venv/bin/python scripts/import_graph.py` |
| `04_compileall.txt` | Byte-compile of `app/` and `scripts/` | `./.venv/bin/python -m compileall -q app scripts` |
| `05_alembic_heads.txt` | The migration head this tree expects | `./.venv/bin/python -m alembic heads` |
| `06_git_status.txt` | Working tree state: nothing committed, nothing staged | `git status --porcelain` |
| `07_modified_files_diff.txt` | Which committed files changed and by how much | `git diff --stat` |
| `08_baseline_commit.txt` | The commit this work sits on | `git log --oneline -1` |
| `09_register_platforms.txt` | Registration run twice against a fresh database, plus a dry run | `python -m scripts.register_platforms` on a migrated database |
| `phase3_0_metrics.json` | The numbers used in the report: per-file line counts and SHA-256, probe counts, suite results | `python3 /tmp/p30/metrics.py` (one-off script, not committed) |

`platform-probes.json` SHA-256:
`be74611ab7f892d73aa1e20efbde3872418a7c63e184ed37fa2e7cb5d1b4a0d9`.

The capture is a snapshot, not a contract. Re-run it before trusting any
platform claim in these documents; a changed status or body shape means the
catalog entry and its test fixture need to follow.
