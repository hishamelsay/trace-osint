# Evidence manifest - Phase 2.1.1R review findings resolution

Captured 2026-12-05 09:56:34 EET at the commit `52f1220 Phase 2.1.1R findings: safe shutdown policy, one terminal event, deterministic race test`.

Python 3.12.16 on Linux-7.3.4-x86_64-with-glibc2.35.

Every file below is the verbatim output of the command named beside it, or the raw JSON the report reads. Nothing in the bundle was edited by hand. The SHA-256 is the full digest of the file as it sits in this directory.

| File | Bytes | Lines | SHA-256 | Produced by |
|---|---|---|---|---|
| `01_pytest_full.txt` | 821 | 11 | `1b8123732abb1c10075ed17c1239703f4792a5e762be7e4f4575c7b056a135d8` | `./.venv/bin/python -m pytest -q` over the whole suite |
| `02_lifecycle_and_shutdown_tests.txt` | 5,337 | 61 | `cec37f08db0a6ff632f34ba26c02afb4f90efd0266e28ca24657d317e62e924e` | `pytest tests/test_engine_lifecycle.py tests/test_engine_shutdown.py -v` |
| `03_security_subset.txt` | 659 | 9 | `3700007d5ec7e31c0da95e9a85dd9ca01a52bde3986a364f799e70572da7fa90` | `pytest tests/test_engine_pinning.py tests/test_engine_network.py tests/test_engine_retry_after.py tests/test_engine_requests.py -q` |
| `04_import_graph.txt` | 3,898 | 165 | `b2792f3231205aab0fdcf16d69caa90997eb20fcce02b8b6b0dc2a70283c7d1b` | `./.venv/bin/python scripts/import_graph.py` |
| `05_migrations.txt` | 769 | 13 | `d45db9a5d91e1537a39b09677108c04a77aa012fdb5d0b194c9fb73b646dd539` | `alembic heads`, `alembic upgrade head` and `pytest tests/test_migrations.py -q` |
| `06_e2e_full_lifecycle_5k.txt` | 2,815 | 90 | `72ac819c4483f128dc7963d7e8f8313ba654f64e67dfb5d40946dfb39647402c` | `scripts/engine_e2e_stress.py --case 5000` |
| `07_e2e_full_lifecycle_20k.txt` | 2,838 | 90 | `3e216445fa679980a6dbf85a102e619ce68696b4f4e50ee80b8b78b6a72a4ffa` | `scripts/engine_e2e_stress.py --case 20000` |
| `08_e2e_full_lifecycle_50k.txt` | 2,841 | 90 | `edb66dccc96260eaa01ee0a56b9dc27dd1ba5e9cbae61d4e88f90d9d8ae3f5c3` | `scripts/engine_e2e_stress.py --case 50000` |
| `09_e2e_dispatch_only_50k.txt` | 2,824 | 90 | `d159545e0f7b2f1611b3e78b9832ed0deecde48c2c8f1b36f500cc7dc213c682` | `scripts/engine_e2e_stress.py --case 50000 --no-persist` |
| `10_e2e_batch_sweep.txt` | 7,189 | 205 | `34599257c19253fffcbf2b1ee2661c6c14bc8cdca13ed4ab947215e3d17057b5` | `scripts/engine_e2e_stress.py --batch-sweep` |
| `11_cancellation_stress.txt` | 8,800 | 203 | `8176af5a09bc6835928dd7ba7f61b8d3c4a23e7317b388a46fd59bd8a3a44b35` | `scripts/engine_e2e_stress.py --cancel` |
| `12_planning_benchmark.txt` | 1,725 | 44 | `1559c90bd177463b1a57b6a86eec6335d9a0edb4bfadf9ccb8025f9309eaeda8` | `scripts/benchmark_planning.py --all` |
| `13_batch_rss.txt` | 131 | 2 | `1bbb105cea23ab90f99cdc71f3fe0b891c1b32753bbd0175e081defe21d32127` | `scripts/benchmark_batch_rss.py` |
| `14_git_status.txt` | 1,704 | 35 | `0ac1c614168ab3d446bfc3574f387d70f1fe452f0be5dac7f57606222dd08de1` | `git status --porcelain`, `git diff --stat`, `git log --oneline -12` |
| `16_secrets_scan.txt` | 809 | 13 | `8b86a5d72ce8ab3d926be83f010d652d11bd9c8b0834b0f1ffccb8fc095aa600` | the secret scan over this bundle and the report |
| `build_manifest.py` | 4,647 | 100 | `e2e8f4332519b80e5f491aa8e689d70d2f1de9a11b55de8a532f8bdc40a427c5` | this manifest's generator |
| `build_resolution_report.py` | 41,610 | 923 | `a3367d08d99d6180b6f28cc425f3338f560c39fff93058c16851e1a2ec532989` | the report's generator |
| `data/cancellation.json` | 3,884 | 148 | `22131689e3559d7f7498e7fb978c232321ea186b07eced25fc09880d063345c9` | raw results of the three category D runs |
| `data/e2e_batch_sweep.json` | 4,606 | 178 | `50bab46cd9b482514d4bfebd7ed7d026d88c82ffba08521decc192b7f7db5d94` | raw results of the batch-size sweep |
| `data/e2e_dispatch_only.json` | 1,887 | 78 | `6805f28c778e2548e1e5ca52b6f07a534a85ea9aa2315519ff9b4ac8167beba5` | raw result of the category B run |
| `data/e2e_full_lifecycle.json` | 5,312 | 208 | `61f40fc6819c2de506a6c03e588c94cb706215c3b73ed46670c6c8f681ba5df8` | raw results of the three category A runs |
| `reports/PHASE_2_1_1R_REVIEW_FINDINGS_RESOLUTION.md` | 58,246 | 1082 | `e54eba93214a756d5e5d99c7a3b8529f798abbc2e99e4e75783d049fa3a1f41b` | `phase211r-resolution-evidence/build_resolution_report.py` |

22 files.
