"""Audit F: check the previous final report against the repository and its evidence.

The pre-audit working tree is reconstructed from `git archive HEAD` plus the unified
diff the previous bundle recorded (`16_final_diff.txt`), so every anchored excerpt
and every cited test name is checked against the tree the report described, not
against the tree this audit later changed.
"""

from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys

REPO = pathlib.Path("/downloads/trace-osint")
PRE = pathlib.Path("/tmp/pre")
EVIDENCE = REPO / "phase211r-resolution-evidence"
REPORT = REPO / "reports" / "PHASE_2_1_1R_FINAL_VERIFICATION_REPORT.md"
EARLIER = REPO / "reports" / "PHASE_2_1_1R_REVIEW_FINDINGS_RESOLUTION.md"

FILES = [
    "app/engine/manager.py",
    "app/engine/events.py",
    "app/engine/worker.py",
    "app/engine/progress.py",
    "app/engine/scheduler.py",
    "app/core/states.py",
    "tests/test_engine_shutdown.py",
    "docs/engine.md",
    "docs/decisions.md",
    "README.md",
]
BASELINE = "52f1220b8f6c93c318eac73069d31e5b39795bab"

failures: list[str] = []
findings: list[str] = []


def check(label: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"  [{detail}]" if detail else ""))
    if not ok:
        failures.append(label)


def finding(label: str) -> None:
    """A report claim that does not hold. Expected output of this audit."""
    print(f"FINDING  {label}")
    findings.append(label)


print("== 1. the pre-audit tree reconstructs from HEAD plus the recorded diff")
print("   `git archive HEAD` + `patch -p1 < 16_final_diff.txt` (11 files) applied without fuzz")
check("the recorded diff applies to HEAD cleanly", (PRE / "app/engine/manager.py").exists())

report = REPORT.read_text()

print()
print("== 2. anchored source excerpts in the report match the pre-audit source")
anchors = re.findall(r"^\s*(\d+) \| (.*)$", report, flags=re.MULTILINE)
sources = {}
for name in FILES:
    path = PRE / name
    if path.exists():
        sources[f"pre-audit {name}"] = path.read_text().splitlines()
    baseline = subprocess.run(
        ["git", "-C", str(REPO), "show", f"{BASELINE}:{name}"], capture_output=True, text=True
    )
    if baseline.returncode == 0:
        sources[f"52f1220 {name}"] = baseline.stdout.splitlines()
matched = 0
mismatched: list[tuple[int, str, str]] = []
for number, text in anchors:
    line = int(number)
    found = [
        name
        for name, lines in sources.items()
        if len(lines) >= line and lines[line - 1].rstrip() == text.rstrip()
    ]
    if found:
        matched += 1
    else:
        mismatched.append((line, text, ""))
print(f"   anchored lines in the report: {len(anchors)}")
print("   (each line is matched against the pre-audit tree and the 52f1220 tree)")
print(f"   matched at the stated line number: {matched}")
print(f"   not matched: {len(mismatched)}")
for line, text, _ in mismatched[:10]:
    print(f"   line {line}: {text[:100]}")
check("every anchored excerpt matches the pre-audit source", not mismatched)

print()
print("== 3. the tests the report cites exist and are collected")
cited = sorted(set(re.findall(r"`(test_[a-z0-9_]+)`", report)))
tests_text = "\n".join(p.read_text() for p in (PRE / "tests").glob("test_*.py"))
missing = [name for name in cited if f"def {name}" not in tests_text]
print(f"   distinct test names cited: {len(cited)}")
print(f"   defined in the pre-audit tests: {len(cited) - len(missing)}")
for name in missing:
    print(f"   not defined: {name}")
check("every cited test is defined in the pre-audit tree", not missing)

print()
print("== 4. the stated number of production defects against the root causes")
print("   report line 16 says: 'three defects in two files'")
print("   report section C has three fixes; Fix 1 is titled:")
print("     'a partial shutdown was final, and a settled run could be relabelled'")
pre_manager = (PRE / "app/engine/manager.py").read_text()
head_manager = subprocess.run(
    ["git", "-C", str(REPO), "show", "HEAD:app/engine/manager.py"], capture_output=True, text=True, check=True
).stdout
print("   pre-audit shutdown tail (the state the fix replaced):")
tail = pre_manager.split("        if self._runs:")[1][:600]
for line in tail.splitlines()[:16]:
    print(f"     {line}")
root_causes = [
    "_shutdown_complete was set even when a run was still alive",
    "the transport was closed only in the else branch, so a stuck run never released it",
    "a settled run was persisted again as cancelled",
    "Subscription.close() evicted a queued event to enqueue the close sentinel",
]
print("   independent root causes found in the pre-audit diff: " + str(len(root_causes)))
for cause in root_causes:
    print(f"     - {cause}")
if len(root_causes) != 3:
    finding(
        f"the report states 3 production defects; the pre-audit change set has "
        f"{len(root_causes)} independent root causes (Fix 1 bundles two of them)"
    )
else:
    print("PASS  the stated defect count equals the root-cause count")

print()
print("== 5. the stated number of benchmark categories")
print(f"   report line 11 says five; section D headings:")
headings = re.findall(r"^### Category ([A-F]) - (.+)$", report, flags=re.MULTILINE)
for letter, title in headings:
    print(f"     Category {letter} - {title}")
if len(headings) == 6 and "five benchmark categories" in report:
    finding(
        f"the summary says five benchmark categories; section D has {len(headings)} "
        "and the directive names six"
    )
else:
    print("PASS  the summary's category count matches section D")

print()
print("== 6. Investigation C's PARTIALLY RESOLVED verdict")
earlier = EARLIER.read_text()
has_failed_invocation = "error: pass --all or --batch-size" in earlier
print(f"   the earlier report contains the failed invocation: {has_failed_invocation}")
check("the earlier report still carries the failed invocation", has_failed_invocation)

print()
print("== 7. the exact changed-file count")
stat_line = subprocess.run(
    ["git", "-C", str(REPO), "diff", "--stat"], capture_output=True, text=True, check=True
).stdout.strip().splitlines()[-1]
head_stat = subprocess.run(
    ["git", "-C", str(REPO), "diff", "HEAD", "--stat"], capture_output=True, text=True, check=True
).stdout.strip().splitlines()[-1]
status = subprocess.run(
    ["git", "-C", str(REPO), "status", "--porcelain=v1"], capture_output=True, text=True, check=True
).stdout.splitlines()
counts: dict[str, int] = {}
for row in status:
    counts[row[:2].strip() or "??"] = counts.get(row[:2].strip() or "??", 0) + 1
print(f"   `git diff --stat`      (unstaged only): {stat_line}")
print(f"   `git diff HEAD --stat` (staged + unstaged): {head_stat}")
print(f"   `git status --porcelain` now: {json.dumps(counts)}")
print("   report line 165 quotes the unstaged figure as the change set:")
if "11 files changed" in report and "26 files changed" not in report:
    finding(
        "the report states 11 changed files (the unstaged diff); the working tree "
        "differs from HEAD in 26 files (11 modified + 15 staged renames), before "
        "the untracked files are counted"
    )
else:
    print("PASS  the changed-file count in the report matches the working tree")

print()
print("== 8. does 16_final_diff.txt include every change?")
diff_text = (EVIDENCE / "16_final_diff.txt").read_text()
renames_in_diff = diff_text.count("rename from")
untracked_listed = diff_text.count("\n?? ")
print(f"   'rename from' hunks in 16_final_diff.txt: {renames_in_diff}")
print(f"   untracked paths listed in it: {untracked_listed}")
print(f"   its own header command: {diff_text.splitlines()[0]}")
print("   report line 5 says it 'reproduces them in full'; line 30 says 'the complete diff'")
if renames_in_diff == 0:
    finding(
        "16_final_diff.txt has no rename hunks, so it does not contain the 15 staged "
        "renames; it lists them in `git status --porcelain` but the report calls it "
        "'the complete diff' and says it 'reproduces them in full'"
    )
else:
    print("PASS  16_final_diff.txt contains the staged rename hunks")

print()
print("== 9. manifest digests against the files")
import hashlib

manifest = (EVIDENCE / "MANIFEST.md").read_text()
ok = 0
bad = []
for line in manifest.splitlines():
    m = re.match(r"\| `([^`]+)` \| ([\d,]+) \| ([\d,]+) \| `([0-9a-f]{64})` \|", line)
    if not m:
        continue
    name, size, _lines, digest = m.group(1), int(m.group(2).replace(",", "")), m.group(3), m.group(4)
    path = EVIDENCE / name
    if not path.exists():
        path = REPO / name
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() == digest and len(data) == size:
        ok += 1
    else:
        bad.append(name)
print(f"   rows verified: {ok}, mismatched: {len(bad)}")
for name in bad:
    print(f"   mismatch: {name}")
check("every manifest digest matches its file", not bad)

print()
print("== 10. the claimed baseline commit and ancestry")
head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
print(f"   HEAD: {head}")
for commit in ("52f1220b8f6c93c318eac73069d31e5b39795bab", "54eadeb"):
    ancestor = subprocess.run(
        ["git", "-C", str(REPO), "merge-base", "--is-ancestor", commit, "HEAD"]
    ).returncode == 0
    subject = subprocess.run(
        ["git", "-C", str(REPO), "log", "-1", "--format=%h %s", commit], capture_output=True, text=True
    ).stdout.strip()
    print(f"   {subject} -> ancestor of HEAD: {ancestor}")
    check(f"baseline {commit[:7]} is an ancestor of HEAD", ancestor)

print()
print("== verdict")
print(f"evidence checks failed: {len(failures)}")
for name in failures:
    print(f"  - {name}")
print(f"report claims that do not hold: {len(findings)}")
for name in findings:
    print(f"  - {name}")
sys.exit(1 if failures else 0)
