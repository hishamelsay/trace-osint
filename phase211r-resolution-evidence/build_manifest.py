"""Write MANIFEST.md for the Phase 2.1.1R findings-resolution evidence bundle.

Every file in this directory, plus the report the bundle supports, is listed with
its size, its line count, its full SHA-256 and the command that produced it, so a
reader can verify a claim against the file it came from.

    ./.venv/bin/python phase211r-resolution-evidence/build_manifest.py
"""

from __future__ import annotations

import hashlib
import platform
import subprocess
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
EVID = REPO / "phase211r-resolution-evidence"
REPORT = REPO / "reports" / "PHASE_2_1_1R_REVIEW_FINDINGS_RESOLUTION.md"

PRODUCED_BY = {
    "01_pytest_full.txt": "`./.venv/bin/python -m pytest -q` over the whole suite",
    "02_lifecycle_and_shutdown_tests.txt": "`pytest tests/test_engine_lifecycle.py tests/test_engine_shutdown.py -v`",
    "03_security_subset.txt": "`pytest tests/test_engine_pinning.py tests/test_engine_network.py tests/test_engine_retry_after.py tests/test_engine_requests.py -q`",
    "04_import_graph.txt": "`./.venv/bin/python scripts/import_graph.py`",
    "05_migrations.txt": "`alembic heads`, `alembic upgrade head` and `pytest tests/test_migrations.py -q`",
    "06_e2e_full_lifecycle_5k.txt": "`scripts/engine_e2e_stress.py --case 5000`",
    "07_e2e_full_lifecycle_20k.txt": "`scripts/engine_e2e_stress.py --case 20000`",
    "08_e2e_full_lifecycle_50k.txt": "`scripts/engine_e2e_stress.py --case 50000`",
    "09_e2e_dispatch_only_50k.txt": "`scripts/engine_e2e_stress.py --case 50000 --no-persist`",
    "10_e2e_batch_sweep.txt": "`scripts/engine_e2e_stress.py --batch-sweep`",
    "11_cancellation_stress.txt": "`scripts/engine_e2e_stress.py --cancel`",
    "12_planning_benchmark.txt": "`scripts/benchmark_planning.py --all`",
    "13_batch_rss.txt": "`scripts/benchmark_batch_rss.py`",
    "14_git_status.txt": "`git status --porcelain`, `git diff --stat`, `git log --oneline -12`",
    "16_secrets_scan.txt": "the secret scan over this bundle and the report",
    "build_manifest.py": "this manifest's generator",
    "build_resolution_report.py": "the report's generator",
    "data/e2e_full_lifecycle.json": "raw results of the three category A runs",
    "data/e2e_dispatch_only.json": "raw result of the category B run",
    "data/e2e_batch_sweep.json": "raw results of the batch-size sweep",
    "data/cancellation.json": "raw results of the three category D runs",
}


def describe(path: Path, *, name: str) -> tuple[int, int | None, str]:
    data = path.read_bytes()
    try:
        lines = data.decode("utf-8").count("\n")
    except UnicodeDecodeError:
        lines = None
    return len(data), lines, hashlib.sha256(data).hexdigest()


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else EVID / "MANIFEST.md"
    files = sorted(path for path in EVID.rglob("*") if path.is_file() and path.name != "MANIFEST.md")
    commit = subprocess.run(
        ["git", "log", "--oneline", "-1"], cwd=REPO, capture_output=True, text=True, check=False
    ).stdout.strip()

    out = [
        "# Evidence manifest - Phase 2.1.1R review findings resolution",
        "",
        f"Captured {datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')} at the commit "
        f"`{commit}`.",
        "",
        f"Python {platform.python_version()} on {platform.platform()}.",
        "",
        "Every file below is the verbatim output of the command named beside it, or the raw JSON the "
        "report reads. Nothing in the bundle was edited by hand. The SHA-256 is the full digest of "
        "the file as it sits in this directory.",
        "",
        "| File | Bytes | Lines | SHA-256 | Produced by |",
        "|---|---|---|---|---|",
    ]
    for path in files:
        relative = path.relative_to(EVID).as_posix()
        size, lines, digest = describe(path, name=relative)
        out.append(
            f"| `{relative}` | {size:,} | {'-' if lines is None else lines} | `{digest}` | "
            f"{PRODUCED_BY.get(relative, '(no description recorded)')} |"
        )
    if REPORT.exists():
        size, lines, digest = describe(REPORT, name=REPORT.name)
        out.append(
            f"| `reports/{REPORT.name}` | {size:,} | {lines} | `{digest}` | "
            "`phase211r-resolution-evidence/build_resolution_report.py` |"
        )
    out.append("")
    out.append(f"{len(files) + (1 if REPORT.exists() else 0)} files.")
    target.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
