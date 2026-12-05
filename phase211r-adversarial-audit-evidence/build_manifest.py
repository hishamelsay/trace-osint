"""Generate MANIFEST.md for the adversarial audit bundle, with real digests."""

from __future__ import annotations

import hashlib
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent

DESCRIPTIONS = {
    "00_repository_state.txt": "`git rev-parse`, `git log`, `git status --porcelain`, `git diff --stat`, `git diff HEAD --stat`, ancestry checks, interpreter and platform",
    "01_shutdown_determinism_audit.txt": "every wait in `tests/test_engine_shutdown.py`, the two documented seams, the gated workers, and the whole file passing",
    "02_shutdown_failure_and_concurrency_audit.txt": "anchored dumps of the run's `finally`, `shutdown`, `submit`, `_publish_done` and `_release_transport_if_idle`, then the seven edge-case tests before and after the fixes",
    "03_progress_and_persistence_audit.txt": "the worker's one-transaction write, the lifecycle transitions, the cancelled write, startup recovery and `ProgressTracker.reconcile`, with the recovery and lifecycle suites",
    "04_sse_audit.txt": "`app/engine/events.py` in full, the SSE endpoint, and the thirteen event and stream tests",
    "05_findings_semantics_audit.txt": "`app/core/states.py`, `SourceWorker._classify`, every `NOT_FOUND` use in `app/`, and `tests/test_states.py`",
    "06_benchmark_integrity_audit.txt": "`verify_benchmark_claims.py`: every section D figure recomputed from the raw JSON and matched against the report's own table row",
    "07_batch_rss_rerun.txt": "`scripts/benchmark_batch_rss.py --all`, one process per batch size, in this pass",
    "07b_full_lifecycle_20000_rerun.txt": "the attempted 20,000 rerun that was killed by the command window while the 50,000 case was in flight",
    "07c_full_lifecycle_50000_rerun.txt": "`scripts/engine_e2e_stress.py --case 50000` launched detached, polled to exit, with its log and raw JSON",
    "08_pool_teardown_investigation.txt": "the teardown traceback from the earlier bundle, a fresh cancellation run with the occurrence count, and `pool_teardown_probe.py`",
    "09_report_consistency_audit.txt": "`audit_report_consistency.py`: the pre-audit tree rebuilt from HEAD plus the recorded diff, 340 anchored excerpts, 26 cited tests, the manifest, the ancestry and the four report claims that do not hold",
    "10_regression_tests.txt": "the six failing tests against the pre-fix tree and the same selection passing after the fixes",
    "11_full_test_suite.txt": "the whole suite, the shutdown file alone, and eight consecutive runs of it",
    "12_security_and_migrations.txt": "`alembic heads`, the security and migration subset, the import graph and `compileall`",
    "13_complete_final_diff.txt": "`git diff HEAD` (staged and unstaged, renames included), `git status --untracked-files=all`, and a digest of every file in this bundle",
    "pool_teardown_probe.py": "the probe that cancels a task inside an open transaction and reads the database afterwards",
    "verify_benchmark_claims.py": "the benchmark-claim verifier",
    "audit_report_consistency.py": "the report-consistency auditor",
    "build_manifest.py": "this manifest's generator",
    "build_adversarial_audit_report.py": "the report's generator",
}


def rows() -> list[tuple[str, int, int, str, str]]:
    out = []
    for path in sorted(HERE.rglob("*")):
        if not path.is_file() or path.name == "MANIFEST.md":
            continue
        data = path.read_bytes()
        rel = path.relative_to(HERE).as_posix()
        out.append(
            (
                rel,
                len(data),
                data.count(b"\n"),
                hashlib.sha256(data).hexdigest(),
                DESCRIPTIONS.get(rel, "(no description recorded)"),
            )
        )
    report = REPO / "reports" / "PHASE_2_1_1R_ADVERSARIAL_AUDIT_REPORT.md"
    if report.exists():
        data = report.read_bytes()
        out.append(
            (
                "reports/PHASE_2_1_1R_ADVERSARIAL_AUDIT_REPORT.md",
                len(data),
                data.count(b"\n"),
                hashlib.sha256(data).hexdigest(),
                "`build_adversarial_audit_report.py`",
            )
        )
    return out


def main() -> int:
    head = subprocess.run(["git", "-C", str(REPO), "log", "-1", "--format=%h %s"], capture_output=True, text=True).stdout.strip()
    lines = [
        "# Evidence manifest - Phase 2.1.1R adversarial audit",
        "",
        f"Captured {subprocess.run(['date', '+%Y-%m-%d %H:%M:%S %Z'], capture_output=True, text=True).stdout.strip()} "
        f"at the commit `{head}`, from a working tree whose changes are uncommitted "
        "(`13_complete_final_diff.txt` holds them, staged renames included).",
        "",
        f"Python {platform.python_version()} on {platform.platform()}.",
        "",
        "Every file below is verbatim command output, a raw result, or a generator. Nothing was edited by hand, and no",
        "measurement was copied from an earlier report. The SHA-256 is the full digest of the file as it sits in this",
        "directory. The bundles of the earlier passes are untouched and live in `phase211r-resolution-evidence/`.",
        "",
        "| File | Bytes | Lines | SHA-256 | Produced by |",
        "|---|---|---|---|---|",
    ]
    for name, size, count, digest, description in rows():
        lines.append(f"| `{name}` | {size:,} | {count:,} | `{digest}` | {description} |")
    lines.append("")
    (HERE / "MANIFEST.md").write_text("\n".join(lines))
    print(f"wrote MANIFEST.md with {len(rows())} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
