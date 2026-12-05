"""Audit E: can the reported benchmark numbers be derived from the raw evidence?

Every figure in the previous report's section D is recomputed from the raw JSON (or
the captured log for the categories that print JSON lines) and then looked for in
that report's own table row. A figure that cannot be derived from the evidence, or
that the report does not contain, is printed as a mismatch.
"""

from __future__ import annotations

import json
import pathlib
import re
import sys

REPO = pathlib.Path("/downloads/trace-osint")
EV = REPO / "phase211r-resolution-evidence"
REPORT = (REPO / "reports" / "PHASE_2_1_1R_FINAL_VERIFICATION_REPORT.md").read_text()

mismatches: list[str] = []


def section(heading: str) -> str:
    start = REPORT.index(heading)
    nxt = REPORT.find("\n### ", start + len(heading))
    return REPORT[start : nxt if nxt != -1 else len(REPORT)]


def row(prefix: str, *, where: str) -> str:
    for line in section(where).splitlines():
        if line.startswith(prefix):
            return line
    mismatches.append(f"no row starts with {prefix!r} in {where!r}")
    return ""


SECTIONS = {
    "A": "### Category A",
    "B": "### Category B",
    "C": "### Category C",
    "D": "### Category D",
    "E": "### Category E",
    "F": "### Category F",
}


def need(category: str, prefix: str, label: str, value: str) -> None:
    line = row(prefix, where=SECTIONS[category])
    ok = value in line
    print(f"  {'ok  ' if ok else 'MISS'}  {category:18} {label:24} {value:>10}  <- {prefix}")
    if not ok:
        mismatches.append(f"{category}: {label}={value} not in {prefix!r} row")


def mib(value: float) -> str:
    return f"{value:.2f}"


print("== the facts each category must state, read from the raw evidence")
for name, key in [
    ("data/e2e_full_lifecycle.json", "cases"),
    ("data/e2e_dispatch_only.json", "cases"),
    ("data/cancellation.json", "cancellation"),
    ("data/e2e_batch_sweep.json", "batch_sweep"),
]:
    payload = json.loads((EV / name).read_text())
    for case in payload[key]:
        print(
            f"  {name.split('/')[-1]:28} n={case['combinations']:>6} "
            f"persistence={case['persistence']:<8} transport={case['workload']['transport'][:22]:<22} "
            f"planned={case['reported_total_tasks']:>6} prepared={case['preparation']['rows_inserted']:>6} "
            f"dispatched={case['scheduling'].get('dispatched', 0):>6} "
            f"terminal_rows={case['workload']['terminal_rows']:>6} "
            f"status={case['final_status']}"
        )

print()
print("== category A - full lifecycle")
for case in json.loads((EV / "data/e2e_full_lifecycle.json").read_text())["cases"]:
    prefix = f"| {case['combinations']:,} | {case['targets']} / {case['sources']} |"
    need("A", prefix, "plan s", f"{case['plan_seconds']:.3f}")
    need("A", prefix, "prepare s", f"{case['preparation']['seconds']:.3f}")
    need("A", prefix, "run s", f"{case['total_seconds']:.3f}")
    need("A", prefix, "rss MiB", mib(case["peak_rss_mib"]))
    need("A", prefix, "completed", f"{case['progress']['completed']:,}")
    need("A", prefix, "task rows", f"completed {case['task_rows_by_status'].get('completed', 0):,}")

print()
print("== category B - dispatch only")
case = json.loads((EV / "data/e2e_dispatch_only.json").read_text())["cases"][0]
prefix = f"| {case['combinations']:,} |"
need("B", prefix, "plan s", f"{case['plan_seconds']:.3f}")
need("B", prefix, "prepare s", f"{case['preparation']['seconds']:.3f}")
need("B", prefix, "dispatch s", f"{case['total_seconds']:.3f}")
need("B", prefix, "rss MiB", mib(case["peak_rss_mib"]))
need("B", prefix, "dispatched", f"{case['scheduling']['dispatched']:,}")
need("B", prefix, "task rows", f"pending {case['task_rows_by_status'].get('pending', 0):,}")

print()
print("== category C - preparation only (inside the category A cases)")
for case in json.loads((EV / "data/e2e_full_lifecycle.json").read_text())["cases"]:
    prep = case["preparation"]
    prefix = f"| {case['combinations']:,} | {prep['planned']:,} | {prep['batches']} |"
    need("C", prefix, "batch size", str(prep["batch_size"]))
    need("C", prefix, "rows inserted", f"{prep['rows_inserted']:,}")
    need("C", prefix, "prepare s", f"{prep['seconds']:.3f}")

print()
print("== category D - cancellation")
for case in json.loads((EV / "data/cancellation.json").read_text())["cancellation"]:
    prefix = f"| {case['combinations']:,} | {case['total_seconds']:.3f} |"
    need("D", prefix, "completed", f"{case['progress']['completed']:,}")
    need("D", prefix, "cancelled", f"{case['progress']['cancelled']:,}")
    need("D", prefix, "failed", f"{case['progress']['failed']}")
    need("D", prefix, "cancelled rows", f"cancelled {case['task_rows_by_status'].get('cancelled', 0):,}")
    need("D", prefix, "completed rows", f"completed {case['task_rows_by_status'].get('completed', 0)}")

print()
print("== category E - planning memory (log JSON lines)")
text = (EV / "08_planning_memory_benchmark.txt").read_text()
payload = json.loads(text[text.index("[") : text.rindex("]") + 1])
digests = {entry["sequence_digest"] for entry in payload}
for entry in payload:
    prefix = f"| {entry['mode']} | {entry['targets']} / {entry['sources']} |"
    need("E", prefix, "tasks", f"{entry['total_tasks']:,}")
    need("E", prefix, "seconds", f"{entry['seconds']:.4f}")
    need("E", prefix, "alloc MiB", f"{entry['allocation_peak_mib']:.3f}")
    need("E", prefix, "bytes/task", f"{entry['bytes_per_task']:.2f}")
    need("E", prefix, "rss MiB", mib(entry["rss_peak_mib"]))
for digest in digests:
    print(f"  {'ok  ' if digest in REPORT else 'MISS'}  digest in report: {digest}")
    if digest not in REPORT:
        mismatches.append("the task-sequence digest is not in the report")
print(f"  modes produced the same task sequence: {len(digests) == 1}")

print()
print("== category F - batch RSS (log JSON lines)")
text = (EV / "13_batch_rss.txt").read_text()
payload = json.loads(text[text.index("[") : text.rindex("]") + 1])
for entry in payload:
    prefix = f"| {entry['batch_size']} | {entry['batches']} |"
    need("F", prefix, "rows inserted", f"{entry['rows_inserted']:,}")
    need("F", prefix, "prepare s", f"{entry['preparation_seconds']:.4f}")
    need("F", prefix, "alloc MiB", f"{entry['allocation_peak_mib']:.3f}")
    need("F", prefix, "rss MiB", mib(entry["rss_peak_mib"]))

print()
print("== exit statuses recorded in the captured logs")
for name in [
    "04_full_lifecycle_benchmarks.txt",
    "05_dispatch_only_benchmark.txt",
    "07_cancellation_benchmark.txt",
    "08_planning_memory_benchmark.txt",
    "13_batch_rss.txt",
]:
    text = (EV / name).read_text()
    print(f"  {name:36} exit=0 lines: {text.count('exit=0')}  nonzero: {len(re.findall(r'exit=[1-9]', text))}")

print()
print("== verdict")
print(f"mismatches: {len(mismatches)}")
for item in mismatches:
    print(f"  - {item}")
sys.exit(1 if mismatches else 0)
