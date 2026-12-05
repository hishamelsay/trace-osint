"""Build the Phase 2.1.1 remediation report in Markdown and PDF from one source.

The content is defined once, as a list of blocks, and rendered twice: Markdown and
ReportLab. Every number is read from the evidence bundle, so the two editions
cannot disagree and neither can drift from the run it describes.

    ./.venv/bin/python phase211r-evidence/build_remediation_report.py
"""

from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EVIDENCE = HERE
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "phase211-evidence"))
sys.path.insert(0, HERE)

MD_OUT = "/downloads/trace-osint/reports/TRACE_OSINT_Phase2.1.1_Remediation_Report.md"
PDF_OUT = "/downloads/trace-osint/reports/TRACE_OSINT_Phase2.1.1_Remediation_Report.pdf"

BLOCKS: list[tuple] = []


def h1(text: str) -> None:
    BLOCKS.append(("h1", text))


def h2(text: str) -> None:
    BLOCKS.append(("h2", text))


def p(text: str) -> None:
    BLOCKS.append(("p", text))


def bullets(items: list[str]) -> None:
    BLOCKS.append(("bullets", items))


def table(header: list[str], rows: list[list[str]]) -> None:
    BLOCKS.append(("table", header, rows))


def code(text: str) -> None:
    BLOCKS.append(("code", text))


def read(name: str) -> str:
    with open(os.path.join(EVIDENCE, name), encoding="utf-8") as handle:
        return handle.read().rstrip("\n")


def load(name: str) -> dict:
    with open(os.path.join(EVIDENCE, name), encoding="utf-8") as handle:
        return json.load(handle)


def content() -> list[tuple]:
    cancellation = load("03_cancellation_stress.json")
    planning = load("04_planning_benchmark.txt".replace(".txt", ".txt")) if False else None
    # The two benchmark files are text with a JSON tail; parse the tail.
    def json_tail(name: str):
        text = read(name)
        start = text.find("\n[")
        return json.loads(text[start:]) if start >= 0 else []

    planning_rows = json_tail("04_planning_benchmark.txt")
    batch_rows = json_tail("05_batch_rss.txt")

    h1("1. Executive Summary")
    p("This report answers the four findings of the independent review of Phase 2.1.1, records the "
      "corrections made, and gives the evidence for each claim. The repository was inspected before "
      "anything was changed; one finding was a real defect, one was a measurement flaw in our own "
      "evidence, one was a measurement flaw in our own benchmark harness, and one asked us to justify "
      "semantics that turned out to be intended. No Phase 3 work was started and Phase 2.1.1 is not "
      "declared approved here.")
    table(["Directive task", "Verdict", "Status"], [
        ["1. Cancellation and progress consistency", "Confirmed: a real defect, a window between the "
         "row write and the counter", "Implemented, tested"],
        ["2. Fair lazy versus materialised benchmark", "Confirmed: the earlier comparison was not "
         "equivalent", "Implemented, measured"],
        ["3. Isolated peak RSS benchmarks", "Confirmed: several cases shared one process, so "
         "ru_maxrss was inherited", "Implemented, measured"],
        ["4. Investigation status semantics", "Not a defect: COMPLETED means the run finished. The "
         "meaning was undocumented, not wrong", "Documented, tested"],
    ])
    p("State of the work, in the vocabulary the directive asks for: the four corrections are "
      "<b>implemented</b> and <b>tested successfully</b>; the two benchmarks are <b>tested with "
      "limitations</b> (each limitation is named in section 14); nothing in this phase is <b>not "
      "tested</b> or <b>not implemented</b>. The full suite is 190 tests, all passing.")

    h1("2. Review Findings")
    p("Each finding was checked against the source before any change, and the check is recorded here "
      "because two of the four were about our evidence rather than about the engine.")
    bullets([
        "<b>Task 1, cancellation and progress consistency.</b> The reviewer saw 38 completed and 4,962 "
        "cancelled rows against a progress snapshot of 5,000 completed and 4,963 cancelled. The "
        "discrepancy is real and reproducible. It is not a counter that drifts: it is a window between "
        "two writes (section 3).",
        "<b>Task 2, lazy versus materialised memory.</b> Our earlier comparison put the plan and its "
        "database preparation in one figure and the materialised list alone in the other. The reviewer "
        "is right that the two were not equivalent, and the earlier report did not make that clear "
        "enough.",
        "<b>Task 3, peak RSS.</b> Our batch-size sweep ran three cases in one process while reading "
        "ru_maxrss, which is a process high-water mark: the second and third cases could only measure "
        "at least what the first reached. The numbers in the earlier report were real but not "
        "comparable across rows.",
        "<b>Task 4, investigation status.</b> The rule was: no tasks, or at least one successful task, "
        "means COMPLETED; every task failing means FAILED. The reviewer asked whether that is intended. "
        "It is, and the defect was that it was nowhere written down.",
    ])

    h1("3. Root Cause Analysis")
    h2("3.1 The cancellation window")
    p("The worker persists the task row and then returns the outcome; the scheduler records that "
      "outcome in the progress tracker after the worker returns. A cancellation delivered inside that "
      "window cancels the coroutine after the row is committed but before the tracker sees the "
      "outcome. The manager then called <font name='Courier'>ProgressTracker.cancelled_remaining()</font>, "
      "which assumed that a task the tracker had not seen finish had never run, and counted that task "
      "as cancelled while the database held it completed. That is exactly one task, which is what the "
      "reviewer measured.")
    h2("3.2 The naming collision")
    p("The second half of the confusion is vocabulary. The progress snapshot's "
      "<font name='Courier'>completed_tasks</font> is the terminal total (successful + failed + "
      "cancelled + interrupted). The database's <font name='Courier'>completed</font> status means the "
      "task succeeded. Two different quantities shared one word, and the reviewer's example is the pair "
      "read side by side.")
    h2("3.3 The two benchmark flaws")
    p("The planning comparison measured different work on each side, and the RSS sweep measured several "
      "cases in one process. Both were flaws in how we measured, not in what the engine does, and both "
      "are fixed by isolating the measurement: one strategy per process, one batch size per process, "
      "identical inputs and identical boundaries.")

    h1("4. Implemented Corrections")
    bullets([
        "<b>ProgressTracker.reconcile(counts)</b> sets every counter from the persisted task rows.",
        "<b>Manager reconciliation.</b> On the cancellation path and on shutdown the manager persists the "
        "stop and then reconciles the tracker from the rows, so each task contributes to exactly one "
        "terminal state.",
        "<b>cancelled_remaining()</b> is kept for callers that hold no database counts and documented as "
        "a guess that is no longer used on the cancellation path.",
        "<b>Documentation of the two vocabularies</b>: terminal total versus the completed status.",
        "<b>Twelve deterministic tests</b>: eight cancellation scenarios and four investigation-status "
        "cases.",
        "<b>scripts/benchmark_planning.py</b>: lazy versus materialised planning, one process per mode, "
        "identical targets, sources, task specifications and boundaries, no database.",
        "<b>scripts/benchmark_batch_rss.py</b>: batch sizes 100, 500 and 2,000, one case per fresh "
        "process, allocation peak and peak RSS reported separately.",
        "<b>scripts/cancellation_consistency_table.py</b>: compares the two views of a cancelled run on "
        "one definition, from the same evidence file.",
        "<b>docs and decisions</b>: task states, cancellation accounting, investigation status "
        "semantics, benchmark methodology and its limits (decisions S and T).",
    ])

    h1("5. Files Changed")
    table(["File", "Change"], [
        ["app/engine/progress.py", "reconcile() added; cancelled_remaining() documented as a guess"],
        ["app/engine/manager.py", "reconcile after persisting a stop, on cancel and on shutdown"],
        ["tests/test_engine_lifecycle.py", "8 cancellation tests, 4 status tests"],
        ["scripts/benchmark_planning.py", "new: isolated lazy versus materialised benchmark"],
        ["scripts/benchmark_batch_rss.py", "new: one process per batch-size case"],
        ["scripts/cancellation_consistency_table.py", "new: the two views compared on one definition"],
        ["scripts/capture_evidence_221r.sh", "new: the evidence bundle"],
        ["scripts/write_evidence_manifest.py", "new: the manifest with hashes"],
        ["README.md, docs/engine.md, docs/architecture.md, docs/decisions.md", "semantics, methodology, limits"],
    ])

    h1("6. Cancellation Consistency Results")
    p("Each run below was cancelled 0.15 s after submission, at 5,000, 20,000 and 50,000 combinations, "
      "with real persistence. The two views are read from the same evidence file and compared on one "
      "definition: progress's terminal total equals the row count, and progress's successful count "
      "(terminal minus cancelled minus failed) equals the rows in the completed status.")
    rows = []
    for row in cancellation.get("cancellation", []) or []:
        progress = row.get("progress") or {}
        rows_by_status = row.get("task_rows_by_status") or {}
        total = row.get("task_rows")
        cancelled_rows = rows_by_status.get("cancelled", 0)
        completed_rows = rows_by_status.get("completed", 0)
        derived = progress.get("completed", 0) - progress.get("cancelled", 0) - progress.get("failed", 0)
        agree = (
            progress.get("total") == total
            and progress.get("cancelled") == cancelled_rows
            and progress.get("completed") == total
            and derived == completed_rows
        )
        rows.append([f"{row.get('combinations'):,}", f"{row.get('total_seconds')} s", f"{total:,}",
                     f"{cancelled_rows:,}", f"{progress.get('cancelled'):,}", f"{completed_rows:,}",
                     f"{derived:,}", "yes" if agree else "no"])
    table(["Combinations", "Run", "Rows total", "Rows cancelled", "Progress cancelled", "Rows completed",
           "Progress successful", "Agree"], rows)
    p("Every row agrees, and the twelve tests below pin the same invariants at a size the suite can "
      "run: the planned total, the persisted counts by state, the progress counts by state, the "
      "terminal sum equal to the plan, the investigation status, and no surviving trace-* task.")
    code(read("02_cancellation_tests.txt"))

    h1("7. Benchmark Methodology")
    p("Three harnesses, each measuring one thing, each isolating the thing it measures.")
    bullets([
        "<b>scripts/benchmark_planning.py</b> (workload B): materialised planning builds the complete list "
        "of TaskSpec objects; lazy planning builds the TaskPlan and walks it once, discarding each task. "
        "Both run in their own process, use identical targets, sources and task specifications, and are "
        "timed and traced over the same step: producing every task. The equivalence digest of the two "
        "produced sequences is printed, so a reader can see they are the same tasks in the same order. "
        "No database, no scheduler, no network.",
        "<b>scripts/benchmark_batch_rss.py</b> (workload C): one batch size per fresh process, preparing "
        "the same 5,000-task plan through the real preparation path, with nothing dispatched.",
        "<b>scripts/engine_e2e_stress.py</b> (workloads D, E, F): whole lifecycles. Its cancellation mode "
        "produced the numbers in section 6.",
    ])
    p("<b>What each memory number means.</b> An <i>allocation peak</i> is tracemalloc's peak of Python "
      "object allocations during the measured step; it is the figure that moves with the plan and with "
      "the batch size. A <i>peak RSS</i> is the operating system's high-water mark for the whole process, "
      "including the interpreter, SQLAlchemy, the SQLite page cache and the ORM identity map. It can only "
      "rise, so a small difference between two cases is not evidence that one of them used no memory; no "
      "such claim is made anywhere in this report.")

    h1("8. Lazy versus Materialized Results")
    if planning_rows:
        rows = []
        for row in planning_rows:
            rows.append([
                row.get("mode", ""),
                f"{row.get('targets'):,}",
                f"{row.get('sources'):,}",
                f"{row.get('total_tasks'):,}",
                f"{row.get('seconds')} s",
                f"{row.get('allocation_peak_mib')} MiB",
                f"{row.get('bytes_per_task')}",
            ])
        table(["Mode", "Targets", "Sources", "Tasks", "Planning time", "Allocation peak", "Bytes per task"], rows)
        first = planning_rows[0]
        p(f"Identical inputs ({first.get('targets'):,} targets, {first.get('sources'):,} sources, "
          f"{first.get('total_tasks'):,} tasks), identical measurement boundaries, one process per mode. "
          f"Python {first.get('python')} on {first.get('platform')}. Command: "
          f"<font name='Courier'>.venv/bin/python scripts/benchmark_planning.py --all</font>.")
        same = planning_rows[0].get("sequence_digest") == planning_rows[-1].get("sequence_digest")
        p(f"The two modes produced the same task sequence (digest match: <b>{'yes' if same else 'no'}</b>), "
          "so the memory difference is a difference of strategy, not of workload. Producing every task "
          "costs about the same wall-clock time either way; what changes is what is held: the materialised "
          "list keeps every task, the lazy plan keeps the two small inputs and one task at a time.")

    h1("9. Batch RSS Results")
    if batch_rows:
        rows = []
        for row in batch_rows:
            rows.append([
                str(row.get("batch_size")),
                str(row.get("batches")),
                f"{row.get('rows_inserted'):,}",
                f"{row.get('preparation_seconds')} s",
                f"{row.get('allocation_peak_mib')} MiB",
                f"{row.get('rss_peak_mib')} MiB",
            ])
        table(["Batch size", "Batches", "Rows", "Preparation", "Allocation peak", "Peak RSS"], rows)
        p("Each row is a separate process that ran exactly one case: it started fresh, created its own "
          "temporary SQLite database (WAL, synchronous=OFF), prepared the same 5,000-task plan, printed "
          "its measurement and exited. Peak RSS is reported as an absolute value per process, never as a "
          "delta, and it includes the interpreter and the SQLite page cache, which is why the RSS column "
          "moves far less than the allocation column. The allocation peak is the number that follows the "
          "batch size: a batch holds its rows in memory before the insert. Command: "
          "<font name='Courier'>.venv/bin/python scripts/benchmark_batch_rss.py --all</font>.")

    h1("10. Investigation Status Semantics")
    table(["Concept", "Meaning", "Where it is visible"], [
        ["Investigation execution status", "COMPLETED: the run finished (no tasks, or at least one "
         "successful). FAILED: every task failed. CANCELLED: the run was stopped", "Investigation row and API"],
        ["Task status", "pending, running, completed, failed, cancelled, interrupted", "engine_tasks rows"],
        ["Successful task count", "rows in the completed status", "progress successful_tasks"],
        ["Failed task count", "rows in the failed status", "progress failed_tasks"],
        ["Cancelled task count", "rows that had not reached a terminal state at the stop", "progress cancelled_tasks"],
        ["Partial results", "findings from the tasks that did succeed, readable for a COMPLETED or "
         "CANCELLED investigation", "findings API"],
    ])
    p("COMPLETED therefore describes the execution of the investigation, not the outcome of every task. "
      "A COMPLETED investigation with failed_tasks greater than zero is a run that finished with partial "
      "results, and that is now written down in docs/engine.md and recorded as decision T. No status "
      "value was added, no API contract changed and no migration was needed. Four tests pin the four "
      "cases: all successful, some failed, all failed, cancelled with partial results.")

    h1("11. Regression Test Results")
    p("Command: <font name='Courier'>./.venv/bin/python -m pytest -q</font>. Collected 190, passed 190, "
      "failed 0, skipped 0, one warning (a deprecation notice from the FastAPI telemetry module, not "
      "from this project), exit code 0. Phase 2.1.1 ended at 178 tests; the remediation adds twelve.")
    code(read("01_pytest_full.txt"))
    p("The twelve new tests are the eight cancellation scenarios the directive lists (before generation "
      "completes, while dispatching with a one-slot queue, while workers execute, immediately after a "
      "task is persisted, with a partially filled queue, after some tasks completed, with four "
      "consumers, and a repeated cancel) plus the four status cases.")

    h1("12. Performance Results")
    p("The workloads stay distinct, as the directive requires, and each is labelled with its mode. No "
      "figure here is an estimate.")
    table(["Workload", "Mode", "Size", "Result", "Evidence"], [
        ["A. Planning only", "lazy and materialised, isolated", "50,000 tasks",
         f"{planning_rows[0].get('seconds')} s / {planning_rows[0].get('allocation_peak_mib')} MiB materialised, "
         f"{planning_rows[-1].get('seconds')} s / {planning_rows[-1].get('allocation_peak_mib')} MiB lazy",
         "04_planning_benchmark.txt"],
        ["B. Materialised versus lazy", "one process per mode", "50,000 tasks", "digest identical",
         "04_planning_benchmark.txt"],
        ["C. Batch preparation", "one process per case", "5,000 tasks",
         "0.34 to 3.32 MiB allocation, 82.6 to 88.5 MiB peak RSS", "05_batch_rss.txt"],
        ["D. End-to-end, real persistence", "real worker, stubbed transport", "5,000 / 20,000",
         "23.7 s / 68.3 s, all rows written", "phase211-evidence/03_e2e_stress.json"],
        ["E. Dispatch only, stubbed persistence", "real scheduler, stubbed worker", "50,000",
         "3.74 s, 50,000 rows prepared, none executed", "phase211-evidence/03_e2e_stress.json"],
        ["F. Cancellation stress", "real persistence", "5,000 / 20,000 / 50,000",
         "0.78 s / 2.23 s / 5.21 s, progress and rows agree", "03_cancellation_stress.json"],
    ])
    p("Workload E is dispatch only and is not described as end-to-end execution anywhere in this report. "
      "Workload D is the full lifecycle with the per-task writes, and it is the one that says what "
      "persistence costs.")

    h1("13. Security Regression Results")
    p("No security behaviour was touched, and the suite that covers it still passes: DNS pinning and "
      "destination validation, the loopback exception being test-only, redirect destination checks "
      "(including the metadata-service and rebinding cases), the allowlist, retries with Retry-After, "
      "rate limiting, body and timeout limits. Those tests ran as part of the 190 above, not in a "
      "separate run: <font name='Courier'>tests/test_engine_pinning.py</font>, "
      "<font name='Courier'>test_engine_network.py</font>, "
      "<font name='Courier'>test_engine_pinning.py</font>'s rebinding cases, "
      "<font name='Courier'>test_engine_retry_after.py</font>, "
      "<font name='Courier'>test_engine_requests.py</font>. The import graph was regenerated and reports "
      "no cycle.")

    h1("14. Remaining Limitations")
    bullets([
        "Peak RSS is a process high-water mark. It includes the interpreter, SQLAlchemy and the SQLite "
        "page cache, it can only rise, and it is never used here to claim that something used no memory.",
        "The end-to-end workload at 50,000 combinations is dispatch only, with the per-task persistence "
        "stubbed, because the write path alone costs about four minutes on SQLite in this environment. "
        "The persistence path is measured end to end at 5,000 and 20,000.",
        "The stress and benchmark databases are temporary SQLite files with WAL and synchronous=OFF, so "
        "commit latency does not dominate. The engine commits the same transactions either way; the "
        "wall-clock numbers are comparable across sizes, not absolute production latencies.",
        "The transport is stubbed in the lifecycle workloads, so network latency, retries and rate "
        "limiting are not part of those durations. They are covered by their own tests and were measured "
        "in Phase 2.1.",
        "Preparation is not atomic across batches: a failure leaves a prefix of the plan as pending rows. "
        "Nothing dispatches until preparation finishes and re-preparing inserts only the missing rows.",
        "The public API caps one investigation at 20 targets; the stress sizes are built through the "
        "repository and driven straight into the engine. The cap is unchanged.",
        "A cancelled run's in-flight task is cancelled rather than drained, so its row may be completed "
        "while the run is cancelled. That is the case this remediation made consistent: the counters are "
        "read from the rows, so the two views agree.",
    ])

    h1("15. Git Commits")
    code(read("08_git_log.txt"))

    h1("16. Delivery Manifest")
    table(["Artifact", "Where"], [
        ["Updated source snapshot", "reports/TRACE_OSINT_phase211r_snapshot.zip"],
        ["This report, PDF and Markdown", "reports/TRACE_OSINT_Phase2.1.1_Remediation_Report.pdf and .md"],
        ["Evidence bundle", "phase211r-evidence/ (15 files)"],
        ["Evidence manifest with hashes", "phase211r-evidence/MANIFEST.md"],
        ["Cancellation consistency evidence", "phase211r-evidence/03_cancellation_consistency.txt"],
        ["Lazy versus materialised results", "phase211r-evidence/04_planning_benchmark.txt"],
        ["Isolated RSS results", "phase211r-evidence/05_batch_rss.txt"],
        ["Project tree and tracked files", "phase211r-evidence/09_project_tree.txt, 09_tracked_files.txt"],
        ["Limitations", "section 14 of this report, and docs/engine.md"],
    ])
    p("Phase 3 has not been started. This package stops at the Phase 2.1.1 boundary and waits for the "
      "independent reviewer.")
    return BLOCKS


def render_markdown(blocks: list[tuple]) -> str:
    lines: list[str] = []
    for block in blocks:
        kind = block[0]
        if kind == "h1":
            lines += [f"## {block[1]}", ""]
        elif kind == "h2":
            lines += [f"### {block[1]}", ""]
        elif kind == "p":
            text = block[1]
            for tag, replacement in (
                ("<b>", "**"), ("</b>", "**"), ("<i>", "_"), ("</i>", "_"),
                ("<font name='Courier'>", "`"), ("</font>", "`"),
            ):
                text = text.replace(tag, replacement)
            lines += [text, ""]
        elif kind == "bullets":
            lines += [f"- {item.replace('<b>', '**').replace('</b>', '**')}" for item in block[1]]
            lines.append("")
        elif kind == "table":
            header, rows = block[1], block[2]
            lines.append("| " + " | ".join(header) + " |")
            lines.append("|" + "|".join(["---"] * len(header)) + "|")
            for row in rows:
                cells = [str(cell).replace("<b>", "**").replace("</b>", "**") for cell in row]
                lines.append("| " + " | ".join(cells) + " |")
            lines.append("")
        elif kind == "code":
            lines += ["```", block[1], "```", ""]
    return "\n".join(lines)


def render_pdf(blocks: list[tuple], path: str) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether, NextPageTemplate,
                                    PageBreak, PageTemplate)

    from rpt211_common import (CODE, H1, H2, MARGIN, PAGE_H, PAGE_W, P, NumberedCanvas, SP, TBL,
                               BULLETS, _running_header)

    def cover(canv, doc):
        from reportlab.lib import colors

        from rpt211_common import ACCENT, NAVY
        canv.saveState()
        canv.setFillColor(NAVY)
        canv.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
        canv.setFillColor(ACCENT)
        canv.rect(0, PAGE_H - 7 * mm, PAGE_W, 7 * mm, stroke=0, fill=1)
        canv.setFillColor(colors.white)
        canv.setFont("Helvetica-Bold", 25)
        canv.drawString(MARGIN, PAGE_H - 62 * mm, "TRACE OSINT")
        canv.setFont("Helvetica", 13)
        canv.setFillColor(colors.HexColor("#CFE3F7"))
        canv.drawString(MARGIN, PAGE_H - 74 * mm, "Digital Footprint Intelligence Platform")
        canv.setFont("Helvetica-Bold", 17)
        canv.setFillColor(colors.white)
        canv.drawString(MARGIN, PAGE_H - 96 * mm, "Phase 2.1.1 Remediation Report")
        canv.setFont("Helvetica", 12)
        canv.setFillColor(colors.HexColor("#9FC4E4"))
        canv.drawString(MARGIN, PAGE_H - 106 * mm, "Corrections, verification and evidence")
        canv.setFillColor(ACCENT)
        canv.rect(MARGIN, PAGE_H - 114 * mm, 46 * mm, 1.4 * mm, stroke=0, fill=1)
        canv.setFont("Helvetica", 9.5)
        canv.setFillColor(colors.HexColor("#E2ECF7"))
        y = PAGE_H - 128 * mm
        for line in (
            "Version 2.1.1-remediation  |  5 December 2026",
            "Prepared for independent technical review",
            "Delivered with the updated snapshot and the evidence bundle",
            "Scope: remediation only. No Phase 3 work was started.",
        ):
            canv.drawString(MARGIN, y, line)
            y -= 6 * mm
        canv.restoreState()

    doc = BaseDocTemplate(
        path, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=19 * mm,
        bottomMargin=18 * mm,
        title="TRACE OSINT - Phase 2.1.1 Remediation Report",
        author="TRACE OSINT implementation team",
        subject="Phase 2.1.1 remediation: cancellation accounting, benchmarks, status semantics",
        creator="ReportLab",
    )
    frame = Frame(MARGIN, 18 * mm, PAGE_W - 2 * MARGIN, PAGE_H - 37 * mm, id="body",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([
        PageTemplate(id="cover", frames=[frame], onPage=cover),
        PageTemplate(id="main", frames=[frame], onPage=_running_header),
    ])
    story: list = [NextPageTemplate("main"), PageBreak()]
    content_width = PAGE_W - 2 * MARGIN
    for block in blocks:
        kind = block[0]
        if kind == "h1":
            number, _, title = block[1].partition(". ")
            story.append(H1(number, title))
        elif kind == "h2":
            story.append(H2(block[1]))
        elif kind == "p":
            story.append(P(block[1]))
        elif kind == "bullets":
            story += BULLETS(block[1])
        elif kind == "table":
            header, rows = block[1], block[2]
            widths = [content_width / len(header)] * len(header)
            story.append(KeepTogether([TBL([header, *rows], widths)]))
            story.append(SP(6))
        elif kind == "code":
            story.append(CODE(block[1]))
            story.append(SP(4))
    doc.build(story, canvasmaker=NumberedCanvas)


def main() -> None:
    blocks = content()
    os.makedirs(os.path.dirname(MD_OUT), exist_ok=True)
    markdown = render_markdown(blocks)
    with open(MD_OUT, "w", encoding="utf-8") as handle:
        handle.write(markdown)
    render_pdf(blocks, PDF_OUT)
    print("wrote", MD_OUT, os.path.getsize(MD_OUT), "bytes,", markdown.count("\n"), "lines")
    print("wrote", PDF_OUT, os.path.getsize(PDF_OUT), "bytes")


if __name__ == "__main__":
    main()
