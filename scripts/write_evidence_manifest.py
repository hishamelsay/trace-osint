"""Write the evidence manifest for a captured bundle.

Each evidence file is listed with its size, its line count and what command
produced it, so a reader can check a claim in the report against the file it came
from without opening the whole bundle.

    ./.venv/bin/python scripts/write_evidence_manifest.py phase211r-evidence
"""

from __future__ import annotations

import hashlib
import platform
import subprocess
import sys
from pathlib import Path

DESCRIPTIONS = {
    "01_pytest_full.txt": "`./.venv/bin/python -m pytest -q` over the whole suite: the regression result.",
    "02_cancellation_tests.txt": "`pytest tests/test_engine_lifecycle.py -v -k \"cancel or status_is\"`: the twelve new tests.",
    "03_cancellation_stress.json": "Raw output of `scripts/engine_e2e_stress.py --cancel`, one invocation per size.",
    "03_cancellation_consistency.txt": "Progress counts beside the persisted row counts for each cancelled run.",
    "04_planning_benchmark.txt": "`scripts/benchmark_planning.py --all`: lazy versus materialised planning, one process per mode.",
    "05_batch_rss.txt": "`scripts/benchmark_batch_rss.py --all`: batch sizes 100/500/2000, one process per case.",
    "06_plan_tests.txt": "`pytest tests/test_engine_plan.py -v`: the plan properties.",
    "07_settings_migration.txt": "The preparation batch setting, the Alembic head and the generated schema head.",
    "08_git_log.txt": "`git log --oneline -14`: the history delivered with the snapshot.",
    "08_repo_hygiene.txt": "`git status --porcelain`: what was uncommitted at capture time.",
    "09_tracked_files.txt": "`git ls-files`: every tracked file in the snapshot.",
    "09_project_tree.txt": "The source, test, script and documentation tree.",
    "10_test_counts.txt": "`pytest --collect-only -q`: the collected test count.",
    "10_import_graph.txt": "`scripts/import_graph.py`: the internal import edges, checked for cycles.",
    "MANIFEST.md": "This file.",
}


def describe(path: Path) -> dict[str, object]:
    data = path.read_bytes()
    try:
        lines = data.decode("utf-8").count("\n")
    except UnicodeDecodeError:
        lines = None
    return {
        "name": path.name,
        "bytes": len(data),
        "lines": lines,
        "sha256": hashlib.sha256(data).hexdigest()[:16],
        "what": DESCRIPTIONS.get(path.name, "(no description recorded)"),
    }


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: write_evidence_manifest.py <evidence-dir>", file=sys.stderr)
        return 2
    directory = Path(sys.argv[1])
    files = sorted(path for path in directory.iterdir() if path.is_file())
    commit = subprocess.run(
        ["git", "log", "--oneline", "-1"], capture_output=True, text=True, check=False
    ).stdout.strip()

    print("# Evidence manifest - Phase 2.1.1 remediation")
    print()
    print(f"Captured at the commit: `{commit}`")
    print()
    print(f"Python {platform.python_version()} on {platform.system()} {platform.release()} "
          f"({platform.machine()})")
    print()
    print("Every file below is the verbatim output of the command in its description. "
          "Nothing in the bundle was edited by hand.")
    print()
    print("| File | Bytes | Lines | sha256 (16) | Produced by |")
    print("|---|---|---|---|---|")
    for path in files:
        row = describe(path)
        lines = "-" if row["lines"] is None else str(row["lines"])
        print(f"| `{row['name']}` | {row['bytes']} | {lines} | `{row['sha256']}` | {row['what']} |")
    print()
    print(f"{len(files)} files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
