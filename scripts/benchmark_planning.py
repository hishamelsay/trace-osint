"""Lazy versus materialised planning: one workload, two strategies, no database.

The review finding was that the earlier comparison was not equivalent: the lazy
figure included database preparation while the materialised figure measured only
building a list. This script compares the two planning strategies alone, with
identical inputs, identical task specifications and the same measurement
boundaries:

* **materialized** - build the complete list of ``TaskSpec`` objects from the
  targets and the sources, the way the engine used to.
* **lazy** - build the ``TaskPlan`` and walk it once, discarding each task, the
  way the engine does now.

Both stop at the same place: the moment every task has been produced. Neither
touches the database, the scheduler or the network.

Each mode runs in its own process (``--mode``), because ``ru_maxrss`` is a
process high-water mark and allocation tracing distorts whatever it measures
alongside. The driver (``--all``) spawns one process per mode and prints a single
table.

    ./.venv/bin/python scripts/benchmark_planning.py --all
    ./.venv/bin/python scripts/benchmark_planning.py --mode lazy --targets 2000 --sources 25
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import resource
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.engine.models import SourceSpec, TargetView, TaskSpec
from app.engine.plan import plan_for

DEFAULT_TARGETS = 2_000
DEFAULT_SOURCES = 25


def build_inputs(target_count: int, source_count: int) -> tuple[list[TargetView], list[SourceSpec]]:
    """The same inputs for both modes: stored targets and approved sources."""
    targets = [
        TargetView(id=index + 1, kind="username", value=f"user{index}") for index in range(target_count)
    ]
    sources = [
        SourceSpec(
            name=f"src{index}",
            host=f"src{index}.example",
            url_template=f"https://src{index}.example/{{value}}",
            category="benchmark",
        )
        for index in range(source_count)
    ]
    return targets, sources


def materialize(targets: list[TargetView], sources: list[SourceSpec]) -> list[TaskSpec]:
    """The old strategy: every task as an object, in the engine's order."""
    tasks: list[TaskSpec] = []
    for target in targets:
        for source in sources:
            tasks.append(TaskSpec(index=len(tasks), target=target, source=source))
    return tasks


def digest(tasks) -> str:
    """A stable fingerprint of the produced sequence, for the equivalence check."""
    hasher = hashlib.sha256()
    for task in tasks:
        hasher.update(f"{task.index}|{task.target.id}|{task.source.name}\n".encode())
    return hasher.hexdigest()


def measure(mode: str, target_count: int, source_count: int) -> dict[str, object]:
    targets, sources = build_inputs(target_count, source_count)
    produced: list[TaskSpec] = []
    baseline_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0

    # Timed and traced region: producing every task and nothing else. The
    # equivalence digest runs afterwards in both modes, so neither pays for it.
    tracemalloc.start()
    started = time.perf_counter()
    if mode == "materialized":
        produced = materialize(targets, sources)
        count = len(produced)
        peak_bytes = tracemalloc.get_traced_memory()[1]
    elif mode == "lazy":
        plan = plan_for(targets, sources)
        count = sum(1 for _ in plan)
        peak_bytes = tracemalloc.get_traced_memory()[1]
    else:  # pragma: no cover - argparse restricts the values
        raise SystemExit(f"unknown mode {mode}")
    elapsed = time.perf_counter() - started
    tracemalloc.stop()

    fingerprint = digest(produced) if mode == "materialized" else digest(plan)

    return {
        "mode": mode,
        "targets": target_count,
        "sources": source_count,
        "total_tasks": count,
        "seconds": round(elapsed, 4),
        "allocation_peak_bytes": peak_bytes,
        "allocation_peak_mib": round(peak_bytes / (1024 * 1024), 3),
        "bytes_per_task": round(peak_bytes / max(count, 1), 2),
        "rss_peak_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2),
        "rss_baseline_mib": round(baseline_rss, 2),
        "sequence_digest": fingerprint,
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "command": " ".join([sys.executable, *sys.argv]),
    }


def run_all(target_count: int, source_count: int) -> int:
    results = []
    for mode in ("materialized", "lazy"):
        command = [
            sys.executable,
            os.path.abspath(__file__),
            "--mode",
            mode,
            "--targets",
            str(target_count),
            "--sources",
            str(source_count),
        ]
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        if completed.returncode != 0:
            print(completed.stderr, file=sys.stderr)
            return completed.returncode
        results.append(json.loads(completed.stdout.strip().splitlines()[-1]))

    header = (
        f"{'mode':<13}{'targets':>9}{'sources':>9}{'tasks':>8}{'seconds':>10}"
        f"{'alloc peak':>13}{'bytes/task':>12}"
    )
    print(header)
    print("-" * len(header))
    for row in results:
        print(
            f"{row['mode']:<13}{row['targets']:>9}{row['sources']:>9}{row['total_tasks']:>8}"
            f"{row['seconds']:>10}{str(row['allocation_peak_mib']) + ' MiB':>13}"
            f"{row['bytes_per_task']:>12}"
        )
    print()
    same = results[0]["sequence_digest"] == results[1]["sequence_digest"]
    print(f"identical task sequence in both modes: {same}")
    print(f"python {results[0]['python']} on {results[0]['platform']}")
    print("each mode ran in its own process; allocation peak is tracemalloc's peak,")
    print("RSS peak is ru_maxrss for that process and is reported per process, not as a delta.")
    print()
    print(json.dumps(results, indent=2))
    return 0 if same else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Lazy versus materialised planning benchmark.")
    parser.add_argument("--mode", choices=("lazy", "materialized"), default=None)
    parser.add_argument("--all", action="store_true", help="run both modes in separate processes")
    parser.add_argument("--targets", type=int, default=DEFAULT_TARGETS)
    parser.add_argument("--sources", type=int, default=DEFAULT_SOURCES)
    arguments = parser.parse_args()

    if arguments.all:
        return run_all(arguments.targets, arguments.sources)
    if arguments.mode is None:
        parser.error("pass --all or --mode")
    print(json.dumps(measure(arguments.mode, arguments.targets, arguments.sources)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
