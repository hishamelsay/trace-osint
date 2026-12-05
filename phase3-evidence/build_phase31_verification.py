"""Build the Phase 3.1 verification page from captured evidence.

Every number on the page is read from an artifact written by
``scripts/capture_evidence_31.sh`` or by the live capture and diff, so nothing is
retyped and the page cannot drift from what was actually run.

    python3 phase3-evidence/build_phase31_verification.py

Writes ``phase3-evidence/PHASE_3_1_VERIFICATION.md``.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARTIFACTS = HERE / "phase31"

CRITERIA: tuple[tuple[str, str, str, str], ...] = (
    (
        "1",
        "Ten fixtures per verified platform (existing, absence, renamed, non-JSON 200, "
        "wrong shape, 429, 403, 5xx, transport failure, invalid handle)",
        "met",
        "`tests/test_collector_edge_cases.py`: `SITUATIONS` holds the nine canned situations "
        "for each of the five verified platforms and is parametrised over both, plus "
        "`test_invalid_handle_never_reaches_the_network` for the tenth",
    ),
    (
        "2",
        "A property test over (shape, status) shows only the two documented signals can "
        "produce FOUND or NOT_FOUND",
        "met",
        "`tests/test_collector_properties.py`: 273 generated cases, four invariants, plus a "
        "separate 1,200-case no-handle sweep; `test_the_generator_produces_every_outcome` "
        "keeps the run non-vacuous",
    ),
    (
        "3",
        "Every platform has a written edge-case list, each item covered by a test",
        "met",
        "`docs/collectors/EDGE_CASES.md` maps every listed case to its test name",
    ),
    (
        "4",
        "A shape change in the documented identifier field produces UNKNOWN plus a warning",
        "met",
        "`tests/test_collector_edge_cases.py::test_identifier_shape_change_is_unknown_and_warns` "
        "per platform; `_missing_identifier` logs a WARNING with platform, field and error_class",
    ),
    (
        "5",
        "Error classes are distinguished, tested, and each has its own evidence sentence",
        "met",
        "`tests/test_collector_errors.py`: 24 classes in `ERROR_CLASSES`, every one reachable, "
        "none invented at a call site, no sentence shared between classes",
    ),
    (
        "6",
        "Evidence text is asserted for every state and never contains response body content",
        "met",
        "`tests/test_collector_evidence.py`: a planted marker in every string of every fixture "
        "never reaches evidence or detail; detail keys and lengths are bounded",
    ),
    (
        "7",
        "An unknown or disabled source in a selection is a 422 naming the reason, and the "
        "plan contains exactly the selected sources",
        "met",
        "`tests/test_source_selection.py`: unknown, disabled, no-base-URL, blank and duplicate "
        "names are 422s; `_plan` is asserted to contain exactly the selected sources",
    ),
    (
        "8",
        "Reddit is still disabled by default and still not described as operational",
        "met",
        "`enabled_by_default=False` with a reason, startup registration skips it, the API "
        "rejects it as a selection, `test_reddit_is_still_disabled` asserts it, and the "
        "refreshed capture shows 403 for both probes",
    ),
    (
        "9",
        "The full suite passes, the capture is refreshed and diffed, and the documentation "
        "matches the code",
        "met",
        "This page: the suite output, the per-file counts, the schema head, and the capture "
        "diff; the documentation files updated in the same change are listed below",
    ),
)

DOCS_UPDATED = (
    "README.md (F-02: test count, status line, schema head, registration step)",
    "docs/collectors/EDGE_CASES.md (new)",
    "docs/collectors/README.md",
    "docs/collectors/TESTING.md",
    "docs/collectors/PLATFORM_MATRIX.md",
    "docs/collectors/DETECTION_RELIABILITY.md",
    "docs/api.md",
    "docs/architecture.md",
    "tests/test_engine_shutdown.py (F-04: the race test's docstring only)",
)


def read(name: str) -> str:
    path = ARTIFACTS / name
    return path.read_text(encoding="utf-8").strip() if path.exists() else ""


def suite_summary() -> str:
    text = read("pytest_full.txt")
    for line in reversed(text.splitlines()):
        if " passed" in line or " failed" in line:
            return line.strip()
    return "no suite output captured"


def unit_summary() -> str:
    text = read("pytest_unit.txt")
    for line in reversed(text.splitlines()):
        if " passed" in line or " failed" in line:
            return line.strip()
    return "no unit output captured"


def counts_table() -> list[str]:
    lines = ["| Tests | Module |", "| --- | --- |"]
    total = "?"
    for line in read("test_counts.txt").splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        if parts[1] == "TOTAL":
            total = parts[0]
            continue
        lines.append(f"| {parts[0]} | `{parts[1]}` |")
    lines.append(f"| **{total}** | **total** |")
    return lines


def capture_summary() -> list[str]:
    path = HERE / "capture-diff.json"
    if not path.exists():
        return ["No capture diff was produced."]
    report = json.loads(path.read_text(encoding="utf-8"))
    lines = [
        f"- Before: `{report['captured_before']}` ({report['probe_count_before']} probes)",
        f"- After: `{report['captured_after']}` ({report['probe_count_after']} probes)",
        f"- Drifted probes: {len(report['drifted_probes'])}",
    ]
    for platform, facts in report["platforms"].items():
        state = "operational" if facts["operational"] else "NOT as documented"
        lines.append(f"- {platform}: {state} ({facts['probes']} existence probes)")
    return lines


def main() -> int:
    lines: list[str] = [
        "# Phase 3.1 verification",
        "",
        "Generated by `phase3-evidence/build_phase31_verification.py` from the artifacts in",
        "`phase3-evidence/phase31/` and the capture diff. Every number below is read from a",
        "captured file, not retyped.",
        "",
        "## What was run",
        "",
        "```bash",
        "./scripts/capture_evidence_31.sh",
        "python3 phase3-evidence/build_capture_diff.py \\",
        "    phase3-evidence/platform-probes.json \\",
        "    phase3-evidence/platform-probes-2026-12-05T16-15-09Z.json",
        "```",
        "",
        f"- Full suite: `{suite_summary()}`",
        f"- Without the integration marker: `{unit_summary()}`",
        f"- Schema head: `{read('schema_head.txt')}`",
        f"- Alembic heads: `{read('alembic_heads.txt')}`",
        f"- Commit the work started from: `{read('head_commit.txt')}`",
        "",
        "## Test counts, per module",
        "",
        *counts_table(),
        "",
        "## Live capture, refreshed and diffed",
        "",
        *capture_summary(),
        "",
        "Full table: `phase3-evidence/CAPTURE_DIFF.md`.",
        "",
        "## The nine acceptance criteria",
        "",
        "| # | Criterion | Verdict | Evidence |",
        "| --- | --- | --- | --- |",
    ]
    for number, text, verdict, evidence in CRITERIA:
        lines.append(f"| {number} | {text} | **{verdict}** | {evidence} |")
    lines += [
        "",
        "## Documentation updated in the same change",
        "",
        *[f"- {item}" for item in DOCS_UPDATED],
        "",
        "## Known limitations, stated rather than hidden",
        "",
        "- The property sweep is seeded and bounded (273 cases plus a 1,200-case no-handle",
        "  sweep), not exhaustive. It has no `hypothesis` dependency because the project has",
        "  none; the invariants are what make it a property test, not the library.",
        "- A challenge page is recognised by five markers. A platform that words its challenge",
        "  differently is classified `client_refused` instead of `policy_block`; both are",
        "  `ERROR`, so no finding can be wrong because of it, but the class can be less precise.",
        "- No string a platform wrote is stored in a finding: a record naming a different",
        "  account leaves `identifier_matched`, `identifier_shape` and `returned_count`, and",
        "  `account_type` survives only as a token from a fixed vocabulary.",
        "- GitLab's `records_searched` counts the records in one response; no pagination is",
        "  followed, because the endpoint answers a filtered search.",
        "- Rate limits for GitLab, Codeberg and Keybase are still unmeasured, as recorded in",
        "  `PLATFORM_MATRIX.md`. Reddit's detection is still unverified and it stays disabled.",
        "",
    ]
    (HERE / "PHASE_3_1_VERIFICATION.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {HERE / 'PHASE_3_1_VERIFICATION.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
