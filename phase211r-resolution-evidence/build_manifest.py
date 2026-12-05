"""Write MANIFEST.md for the Phase 2.1.1R final verification evidence bundle.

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
REPORT = REPO / "reports" / "PHASE_2_1_1R_FINAL_VERIFICATION_REPORT.md"

PRODUCED_BY = {
    "00_repository_state.txt": "`git rev-parse --show-toplevel`, `git rev-parse --abbrev-ref HEAD`, "
    "`git rev-parse HEAD`, `git log --oneline -5`, `git status --porcelain` (both untracked modes), "
    "`git diff --stat`, `git ls-files`, directory listings and `cat pyproject.toml`",
    "01_shutdown_source_review.txt": "`make_source_review.py`: anchored source dumps of "
    "`app/engine/manager.py`, `app/engine/events.py`, `app/engine/worker.py`, "
    "`app/engine/progress.py`, `app/engine/scheduler.py` and the lifecycle tests, at `52f1220` and "
    "in the working tree",
    "02_shutdown_lifecycle_test.txt": "`pytest tests/test_engine_shutdown.py -v -k '<the four "
    "lifecycle tests>'`, then the same file's tests against the pre-fix code at `52f1220`",
    "03_shutdown_regression_tests.txt": "`pytest tests/test_engine_shutdown.py -v`",
    "04_full_lifecycle_benchmarks.txt": "`scripts/engine_e2e_stress.py --case 5000` and `--case "
    "20000` (full lifecycle, real persistence); the 50,000 case did not fit the per-command limit",
    "05_dispatch_only_benchmark.txt": "`scripts/engine_e2e_stress.py --case 50000 --no-persist`",
    "06_preparation_benchmark.txt": "the preparation block extracted from the two category A "
    "results of this pass",
    "07_cancellation_benchmark.txt": "`scripts/engine_e2e_stress.py --cancel` (three cancellation "
    "cases, real worker and persistence path)",
    "08_planning_memory_benchmark.txt": "`scripts/benchmark_planning.py --all`",
    "10_progress_accounting_tests.txt": "`pytest -v <the 17 state, cancellation and accounting node "
    "ids>`",
    "11_findings_semantics_tests.txt": "`pytest -v <the 3 findings node ids>`",
    "12_sse_terminal_event_tests.txt": "`pytest tests/test_engine_lifecycle.py "
    "tests/test_engine_shutdown.py -v -k 'events_endpoint or subscriber or stream or "
    "terminal_event or queue_is_full'`",
    "13_batch_rss.txt": "`scripts/benchmark_batch_rss.py --all`",
    "14_full_regression_suite.txt": "`pytest -q` over the whole suite",
    "15_security_and_migrations.txt": "`alembic heads`, `pytest tests/test_engine_pinning.py "
    "tests/test_engine_network.py tests/test_engine_retry_after.py tests/test_engine_requests.py "
    "tests/test_migrations.py -q`, `scripts/import_graph.py`, "
    "`python -m compileall -q app scripts`",
    "16_final_diff.txt": "`git diff --stat`, `git diff` and "
    "`git status --porcelain --untracked-files=all`",
    "make_source_review.py": "the source-review generator",
    "build_manifest.py": "this manifest's generator",
    "build_final_verification_report.py": "the final verification report's generator",
    "build_resolution_report.py": "the earlier findings-resolution report's generator",
    "data/e2e_full_lifecycle.json": "raw results of the two category A runs of this pass",
    "data/e2e_dispatch_only.json": "raw result of the category B run",
    "data/e2e_batch_sweep.json": "raw results of the batch-size sweep",
    "data/cancellation.json": "raw results of the three category D runs",
}


def describe(path: Path) -> tuple[int, int | None, str]:
    data = path.read_bytes()
    try:
        lines = data.decode("utf-8").count("\n")
    except UnicodeDecodeError:
        lines = None
    return len(data), lines, hashlib.sha256(data).hexdigest()


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else EVID / "MANIFEST.md"
    files = sorted(
        path
        for path in EVID.rglob("*")
        if path.is_file() and path.name != "MANIFEST.md" and "__pycache__" not in path.parts
    )
    commit = subprocess.run(
        ["git", "log", "--oneline", "-1"], cwd=REPO, capture_output=True, text=True, check=False
    ).stdout.strip()

    out = [
        "# Evidence manifest - Phase 2.1.1R final verification",
        "",
        f"Captured {datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')} at the commit "
        f"`{commit}`, from a working tree whose verification changes are uncommitted "
        f"(`16_final_diff.txt` holds them).",
        "",
        f"Python {platform.python_version()} on {platform.platform()}.",
        "",
        "Every file below is the verbatim output of the command named beside it, or the raw JSON "
        "the report reads. Nothing in the bundle was edited by hand, and no measurement was copied "
        "from an earlier report. The SHA-256 is the full digest of the file as it sits in this "
        "directory.",
        "",
        "The files the earlier findings-resolution delivery produced are preserved unchanged in "
        "`prior_bundle/`, because this directive's numbering reuses some of their names. They were "
        "moved, not edited.",
        "",
        "| File | Bytes | Lines | SHA-256 | Produced by |",
        "|---|---|---|---|---|",
    ]
    for path in files:
        relative = path.relative_to(EVID).as_posix()
        size, lines, digest = describe(path)
        out.append(
            f"| `{relative}` | {size:,} | {'-' if lines is None else lines} | `{digest}` | "
            f"{PRODUCED_BY.get(relative, '(no description recorded)')} |"
        )
    if REPORT.exists():
        size, lines, digest = describe(REPORT)
        out.append(
            f"| `reports/{REPORT.name}` | {size:,} | {lines} | `{digest}` | "
            "`phase211r-resolution-evidence/build_final_verification_report.py` |"
        )
    out.append("")
    out.append(f"{len(files) + (1 if REPORT.exists() else 0)} files.")
    target.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
