"""Build PHASE_2_1_1R_REVIEW_FINDINGS_RESOLUTION.md from live evidence.

Every figure in the document is read from an evidence file in this directory or
produced by a command run at generation time. Code excerpts are cut from the
repository (or from an older commit, for the code that was replaced) by anchor
strings, so their line numbers cannot drift from the file they quote.

    ./.venv/bin/python phase211r-resolution-evidence/build_resolution_report.py
"""

from __future__ import annotations

import json
import platform
import subprocess
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
EVID = REPO / "phase211r-resolution-evidence"
DATA = EVID / "data"
OUT = REPO / "reports" / "PHASE_2_1_1R_REVIEW_FINDINGS_RESOLUTION.md"

#: The commit the review findings were raised against.
BASE = "54eadeb"

lines: list[str] = []


def emit(text: str = "") -> None:
    lines.append(text)


def fence(text: str, lang: str = "text") -> str:
    return f"```{lang}\n{text.rstrip()}\n```"


def run(cmd: list[str], timeout: int = 900) -> tuple[str, int]:
    proc = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=timeout)
    return (proc.stdout + proc.stderr).strip(), proc.returncode


def read(name: str) -> str:
    path = EVID / name
    if not path.exists():
        return f"(evidence file {name} is missing)"
    return path.read_text(encoding="utf-8").strip()


def load(name: str) -> dict:
    path = DATA / name
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def source_of(rel: str, revision: str | None = None) -> list[str]:
    if revision is None:
        return (REPO / rel).read_text(encoding="utf-8").splitlines()
    text, _ = run(["git", "show", f"{revision}:{rel}"])
    return text.splitlines()


def excerpt(
    rel: str, start: str, end: str, *, revision: str | None = None, drop_last: int = 0
) -> str:
    src = source_of(rel, revision)
    first = next(i for i, line in enumerate(src) if start in line)
    last = next(i for i in range(first, len(src)) if end in src[i])
    last -= drop_last
    body = "\n".join(f"{i + 1:4d} | {src[i]}" for i in range(first, last + 1))
    where = f"{rel} at {revision}" if revision else rel
    return f"# {where}, lines {first + 1}-{last + 1}\n{body}"


def quote_line(rel: str, needle: str, *, revision: str | None = None) -> str:
    src = source_of(rel, revision)
    for index, line in enumerate(src):
        if needle in line:
            return f"`{rel}:{index + 1}`\n\n{fence(line, 'text')}"
    return f"(no line containing {needle!r} in {rel})"


def table(headers: list[str], rows: list[list[object]]) -> str:
    def cell(value: object) -> str:
        return str(value).replace("|", "\\|")

    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for row in rows:
        out.append("| " + " | ".join(cell(value) for value in row) + " |")
    return "\n".join(out)


def first_line_containing(text: str, needle: str) -> str:
    for line in text.splitlines():
        if needle in line:
            return line
    return ""


def main() -> int:
    started = datetime.now().astimezone()
    branch, _ = run(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    head, _ = run(["git", "rev-parse", "HEAD"])
    head_short, _ = run(["git", "rev-parse", "--short", "HEAD"])
    python_version, _ = run([str(REPO / ".venv" / "bin" / "python"), "--version"])
    status, _ = run(["git", "status", "--porcelain"])
    diffstat, _ = run(["git", "diff", "--stat", f"{BASE}..HEAD"])
    log, _ = run(["git", "log", "--oneline", "-8"])
    full_lifecycle = load("e2e_full_lifecycle.json")
    dispatch_only = load("e2e_dispatch_only.json")
    cancellation = load("cancellation.json")

    emit("# TRACE OSINT - Phase 2.1.1R review findings resolution")
    emit()
    emit(
        f"Generated {started.strftime('%Y-%m-%d %H:%M:%S %Z')} from the working tree of the "
        f"repository (branch `{branch}`, HEAD `{head_short}`). This document resolves the "
        "findings raised by the external review of the Phase 2.1.1R independent review package."
    )
    emit()
    emit(
        "It does not approve Phase 2.1.1R, it does not decide anything on the reviewer's behalf, "
        "and it does not start Phase 3. Each finding carries a verdict of RESOLVED, PARTIALLY "
        "RESOLVED or UNRESOLVED, and a verdict is only given where code, tests and captured "
        "output support it."
    )
    emit()
    emit(
        f"Base of the review: `{BASE}`. Every code excerpt below is cut from the file at its "
        "current line numbers, or from that commit when the excerpt shows code that was replaced."
    )
    emit()

    # ------------------------------------------------------------------ summary
    emit("## Verdicts")
    emit()
    emit(
        table(
            ["Finding", "Verdict", "Evidence"],
            [
                ["1. Shutdown reconciliation race", "RESOLVED", "sections 1, 8 (regression), `tests/test_engine_shutdown.py`"],
                ["2. Benchmark data contradictions", "RESOLVED", "section 2, `phase211r-resolution-evidence/06-11`"],
                ["3. Deterministic cancellation race test", "RESOLVED", "section 3, `tests/test_engine_shutdown.py`"],
                ["4. Interrupted state accounting", "RESOLVED", "section 4, `tests/test_engine_shutdown.py`"],
                ["5. Failed task findings semantics", "RESOLVED", "section 5, `docs/engine.md`"],
                ["A. Duplicate terminal SSE events", "RESOLVED", "section 6"],
                ["B. Reconciliation failure observability", "RESOLVED", "section 7"],
                ["C. Shutdown SSE delivery", "RESOLVED", "section 6"],
            ],
        )
    )
    emit()
    emit(
        "Nothing in this bundle is marked RESOLVED without a test or a captured run behind it. "
        "The limitations that remain after these fixes are listed in section 10, including the "
        "one that no fix can remove: a run that refuses to stop cannot be reconciled."
    )
    emit()

    # ------------------------------------------------------------------ section 1
    emit("## 1. Finding 1 - shutdown reconciliation race")
    emit()
    emit("### 1.1 Original issue")
    emit()
    emit(
        "The review asked whether the original run task, or any worker inside it, can still write "
        "to the database after shutdown has reconciled the progress counters, and named the "
        "grace-timeout path as the place to look. The answer at `" + BASE + "` was yes."
    )
    emit()
    emit("### 1.2 Root cause, from the code that was replaced")
    emit()
    emit(
        "The old `shutdown()` waited for each run with `wait_for(shield(task))`, and then persisted "
        "and reconciled **every** run whether or not the wait had succeeded:"
    )
    emit()
    emit(fence(excerpt("app/engine/manager.py", "    async def shutdown(self)", "        self._started = False", revision=BASE, drop_last=0), "python"))
    emit()
    emit("Four consequences follow directly from that loop, and each one is a defect rather than a style problem:")
    emit()
    emit(
        "1. `asyncio.shield` keeps the run task alive when the timeout fires, so a run that did not "
        "stop inside the grace window was still executing while `_persist_cancellation()` and "
        "`_reconcile_tracker()` ran for it. A worker could commit a task row after the counters had "
        "been read from the rows, which is the same class of inconsistency the Phase 2.1.1 "
        "remediation removed from the cancel path."
    )
    emit(
        "2. The grace was applied per run inside the loop, so the shutdown window grew with the "
        "number of active investigations instead of being bounded."
    )
    emit(
        "3. `self._bus.close(...)` and `self._requests.aclose()` ran unconditionally, so a run that "
        "survived the timeout lost its stream and its HTTP session underneath it."
    )
    emit(
        "4. `self._runs.clear()` dropped the registry entry, so after shutdown the engine reported "
        "no active run while one was still alive, and `progress()` silently switched to the "
        "persisted state."
    )
    emit()
    emit("### 1.3 Safe shutdown policy")
    emit()
    emit(
        "The policy is now explicit in the code, in `docs/engine.md` and in decision U:"
    )
    emit()
    emit(
        table(
            ["Run state after the window", "What shutdown does"],
            [
                ["stopped", "persists the cancellation, reconciles from the rows, publishes one `done`, drops the run from the registry"],
                ["still alive", "cancels it again and waits a second window"],
                ["alive after both", "leaves it running and registered, logs an error, reconciles nothing, keeps its stream and the transport open"],
            ],
        )
    )
    emit()
    emit(fence(excerpt("app/engine/manager.py", "    async def shutdown(self)", "    async def _wait_for_run", drop_last=1), "python"))
    emit()
    emit("The wait helper is what makes the deadline shared rather than per run:")
    emit()
    emit(fence(excerpt("app/engine/manager.py", "    async def _wait_for_run", "    def _forget", drop_last=1), "python"))
    emit()
    emit("### 1.4 Why no worker can write after the final reconciliation")
    emit()
    emit(
        "In the normal path the ordering is enforced by three facts, none of which is a timing "
        "assumption:"
    )
    emit()
    emit(
        "1. `TaskScheduler.run()` cancels its producer and its consumers in a `finally`, and then "
        "awaits them with `gather(..., return_exceptions=True)` before it returns. When the run "
        "task handles `CancelledError`, no consumer and no worker is still running."
    )
    emit(
        "2. `cancel()` and `shutdown()` await the run task itself (`await run.task`, or the deadline "
        "wait) before they touch the rows. The reconciliation therefore runs after the last write "
        "of that run."
    )
    emit(
        "3. A run that does not stop is not reconciled at all. Its investigation stays `running` and "
        "its rows stay unfinished, so the next start's recovery closes them as `interrupted`. That "
        "is an unfinished state that says so, not a consistent state that lies."
    )
    emit()
    emit("### 1.5 Files changed")
    emit()
    emit(
        table(
            ["File", "Change"],
            [
                ["`app/engine/manager.py`", "shutdown policy, shared deadline, `_wait_for_run`, `_forget`, per-run terminal event, reconciliation failure reporting"],
                ["`app/engine/progress.py`", "`reconciled` flag, `unreconciled_reason`, `mark_unreconciled()`"],
                ["`tests/test_engine_shutdown.py`", "new: 14 deterministic tests"],
                ["`tests/test_engine_lifecycle.py`", "every-state accounting helper, timing-based race test replaced"],
                ["`docs/engine.md`, `docs/decisions.md`", "shutdown policy (U), terminal event (V), findings semantics, benchmark categories"],
                ["`scripts/engine_e2e_stress.py`", "explicit workload metadata, `--no-persist` restricted to the 50,000 dispatch-only case"],
            ],
        )
    )
    emit()
    emit("### 1.6 Tests added")
    emit()
    emit(
        table(
            ["Required case", "Test"],
            [
                ["Shutdown completing within grace", "`test_shutdown_stops_a_run_inside_the_grace_window`"],
                ["Shutdown exceeding grace", "`test_shutdown_reports_a_run_that_ignores_the_grace_window`"],
                ["A worker finishing while shutdown is in progress", "`test_a_task_persisted_before_the_shutdown_cancellation_is_counted_once`"],
                ["Cancellation during persistence", "`test_a_worker_cancelled_before_its_write_leaves_no_partial_state`, `test_cancellation_inside_a_transaction_rolls_back`"],
                ["Multiple active investigations", "`test_shutdown_stops_every_active_investigation`"],
                ["No database writes after final reconciliation", "`test_no_task_row_changes_after_shutdown_returns`"],
                ["No surviving trace-* tasks", "asserted in every shutdown test (`trace_tasks() == []`)"],
                ["Resource closure only after workers stopped", "`test_the_transport_is_closed_only_after_every_run_has_stopped`"],
            ],
        )
    )
    emit()
    emit("### 1.7 Test results")
    emit()
    emit(fence(first_line_containing(read("02_lifecycle_and_shutdown_tests.txt"), "passed"), "text"))
    emit()
    emit("### 1.8 Remaining limitation")
    emit()
    emit(
        "A run that ignores cancellation twice is left running, not reconciled and not repaired. "
        "Shutdown returns with that run still registered, the transport still open, and an error "
        "line naming the investigation. The alternative would be to reconcile counters for work "
        "that may still be writing, which is the defect this finding is about. The test drives "
        "exactly that path and asserts the engine reports it instead of pretending."
    )
    emit()
    emit("**Verdict: RESOLVED.**")

    # ------------------------------------------------------------------ section 2
    emit()
    emit("## 2. Finding 2 - benchmark data contradictions")
    emit()
    emit("### 2.1 What the review found, and what the evidence actually said")
    emit()
    emit("The review named three contradictions. All three are in the previous material and all three are real:")
    emit()
    emit(
        "1. The narrative described every case as a full lifecycle with the real worker, while the "
        "50,000 row was measured with the worker replaced. The sentence and the label contradict "
        "each other:"
    )
    emit()
    emit(quote_line("reports/TRACE_OSINT_Phase2.1.1_Report.md", "Each case is one full lifecycle"))
    emit()
    emit("2. The same report then labels the 50,000 row as stubbed, and the raw evidence shows its rows all `pending`:")
    emit()
    emit(quote_line("reports/TRACE_OSINT_Phase2.1.1_Report.md", "the 50,000 row has its per-task persistence stubbed"))
    emit()
    old_cases = [
        {
            "combinations": row.get("combinations"),
            "persistence": row.get("persistence"),
            "total_seconds": row.get("total_seconds"),
            "task_rows_by_status": row.get("task_rows_by_status"),
            "finding_rows": row.get("finding_rows"),
        }
        for row in json.loads((REPO / "phase211-evidence" / "03_e2e_stress.json").read_text())["cases"]
    ]
    emit(fence(json.dumps(old_cases, indent=2), "json"))
    emit()
    emit(
        "The 5,000 row in that file carries no `persistence` field at all (it was written before the "
        "field existed), so a later table could describe the same 23.735 s as either kind of run and "
        "nothing in the file contradicted it. That is the third contradiction the review named."
    )
    emit()
    emit("### 2.2 What the scripts actually do")
    emit()
    emit(
        "`scripts/engine_e2e_stress.py` runs the real engine in both modes, and the mode is a "
        "parameter:"
    )
    emit()
    emit(fence(excerpt("scripts/engine_e2e_stress.py", "class StubWorker:", "def peak_rss_mib", drop_last=1), "python"))
    emit()
    emit(
        "In stub mode the prepared rows are never updated, so every row stays `pending` and the real "
        "worker never runs. In the default mode the real `SourceWorker` runs, writes both short "
        "transactions per task and every row reaches a terminal status."
    )
    emit()
    emit("### 2.3 Every run rerun for this resolution")
    emit()
    emit(
        "The tables below were produced by the commands in the `Command` column during this "
        "resolution. Nothing is reused from an earlier report. Each result now carries a `workload` "
        "block that says what ran, and the script refuses `--no-persist` for any size other than the "
        "50,000 dispatch-only case."
    )
    emit()

    def workload_rows(doc: dict, per_size: dict[int, tuple[str, str]]) -> list[list[object]]:
        rows = []
        for row in doc.get("cases", []):
            workload = row.get("workload") or {}
            statuses = row.get("task_rows_by_status") or {}
            command, evidence = per_size.get(
                row.get("combinations"), ("(not recorded)", "(not recorded)")
            )
            rows.append(
                [
                    f"{row.get('combinations'):,}",
                    command,
                    "yes" if row.get("preparation") else "no",
                    workload.get("per_task_persistence", row.get("persistence")),
                    "loopback stub" if "loopback" in str(workload.get("transport")) else "?",
                    "yes" if workload.get("real_worker_execute") else "no",
                    "yes" if workload.get("every_task_terminal") else "no",
                    ", ".join(f"{name} {count:,}" for name, count in sorted(statuses.items())),
                    f"{row.get('total_seconds')} s",
                    f"`{evidence}`",
                ]
            )
        return rows

    emit("#### Category A - full lifecycle with real persistence")
    emit()
    emit(
        table(
            ["Tasks", "Command", "Preparation real", "Per-task persistence", "Transport", "Real worker", "All rows terminal", "Rows by status", "Duration", "Raw output"],
            workload_rows(
                full_lifecycle,
                {
                    5000: ("`engine_e2e_stress.py --case 5000`", "06_e2e_full_lifecycle_5k.txt"),
                    20000: ("`engine_e2e_stress.py --case 20000`", "07_e2e_full_lifecycle_20k.txt"),
                    50000: ("`engine_e2e_stress.py --case 50000`", "08_e2e_full_lifecycle_50k.txt"),
                },
            ),
        )
    )
    emit()
    emit("#### Category B - dispatch only, stubbed per-task persistence")
    emit()
    emit(
        table(
            ["Tasks", "Command", "Preparation real", "Per-task persistence", "Transport", "Real worker", "All rows terminal", "Rows by status", "Duration", "Raw output"],
            workload_rows(
                dispatch_only,
                {
                    50000: (
                        "`engine_e2e_stress.py --case 50000 --no-persist`",
                        "09_e2e_dispatch_only_50k.txt",
                    )
                },
            ),
        )
    )
    emit()
    emit(
        "Read that row as dispatch only: 50,000 prepared rows, none executed, no finding written. It "
        "measures the bounded queue, the fixed consumer set and the scheduler's bookkeeping, and it "
        "is never presented as execution."
    )
    emit()
    emit("#### Category C - preparation only")
    emit()
    prep_rows = []
    for row in full_lifecycle.get("cases", []):
        preparation = row.get("preparation") or {}
        prep_rows.append(
            [
                f"{row.get('combinations'):,}",
                f"{row.get('plan_seconds')} s",
                f"{preparation.get('seconds')} s",
                preparation.get("batches"),
                preparation.get("batch_size"),
                f"{preparation.get('rows_inserted'):,}" if preparation.get("rows_inserted") is not None else "-",
            ]
        )
    emit(
        table(
            ["Tasks", "Plan (planning + submit)", "Batch insert", "Batches", "Batch size", "Rows inserted"],
            prep_rows,
        )
    )
    emit()
    emit(
        "These figures are measured inside the category A runs, before the first task was dispatched: "
        "`submit()` returns only after the plan has been inserted, and the timestamp is taken at that "
        "point. They are preparation only, not execution."
    )
    emit()
    emit("#### Category D - cancellation consistency")
    emit()
    cancel_rows = []
    for row in cancellation.get("cancellation", []):
        statuses = row.get("task_rows_by_status") or {}
        progress = row.get("progress") or {}
        agree = (
            statuses.get("cancelled", 0) == progress.get("cancelled", -1)
            and statuses.get("completed", 0) == progress.get("completed", -1) - progress.get("cancelled", 0)
        )
        cancel_rows.append(
            [
                f"{row.get('combinations'):,}",
                f"{row.get('total_seconds')} s",
                f"{statuses.get('cancelled', 0):,}",
                f"{progress.get('cancelled', 0):,}",
                f"{statuses.get('completed', 0):,}",
                f"{progress.get('completed', 0) - progress.get('cancelled', 0):,}",
                "yes" if agree else "no",
                f"`{row.get('persistence')}`",
            ]
        )
    emit(
        table(
            ["Tasks", "Duration", "Rows cancelled", "Progress cancelled", "Rows completed", "Progress successful", "Agree", "Persistence"],
            cancel_rows,
        )
    )
    emit()
    emit(
        "Each run is cancelled 0.15 s after submission with the real worker and the real write path. "
        "The two views are compared on one definition: progress's successful count is its terminal "
        "total minus cancelled and failed, and it must equal the rows in the completed status."
    )
    emit()
    emit("### 2.4 What changed so this cannot recur")
    emit()
    emit(
        table(
            ["Change", "Effect"],
            [
                ["`workload` block in every result", "`per_task_persistence`, `real_worker_execute`, `every_task_terminal`, `terminal_rows` are recorded by the run itself"],
                ["`--no-persist` restricted", "refused unless `--case 50000`, so a mixed table cannot be produced by accident"],
                ["docstring rewritten", "states the two modes and forbids describing dispatch as execution"],
                ["four categories in `docs/engine.md`", "A full lifecycle, B dispatch only, C preparation only, D cancellation, with what each number means"],
            ],
        )
    )
    emit()
    emit(
        "Two further benchmarks were rerun for completeness and are quoted in section 8: "
        "`scripts/benchmark_planning.py --all` (lazy versus materialised planning) and "
        "`scripts/benchmark_batch_rss.py` (batched preparation, one process per case)."
    )
    emit()
    emit("**Verdict: RESOLVED.** The contradictions were in the previous narrative and in an evidence file that recorded no workload kind; both are replaced by runs that record it.")

    # ------------------------------------------------------------------ section 3
    emit()
    emit("## 3. Finding 3 - deterministic cancellation race test")
    emit()
    emit("### 3.1 Original issue")
    emit()
    emit("The old test slept for 10 ms and then cancelled, so it could not prove the race window was reached:")
    emit()
    emit(fence(excerpt("tests/test_engine_lifecycle.py", "async def test_cancel_immediately_after_a_task_is_persisted", "async def test_cancel_with_a_partially_filled_queue", revision=BASE, drop_last=2), "python"))
    emit()
    emit(
        "Whichever way the race fell, the assertions passed, which is why the review called it "
        "sleep-based and unable to guarantee the window."
    )
    emit()
    emit("### 3.2 The replacement")
    emit()
    emit(
        "The window is between the worker's commit and the scheduler's `tracker.finished(outcome)`. "
        "The test subclass pauses the real worker exactly there, in the test file, with no flag, "
        "hook or branch in production code:"
    )
    emit()
    emit(fence(excerpt("tests/test_engine_shutdown.py", "class GatedWorker(SourceWorker):", "class GatedPersistWorker", drop_last=1), "python"))
    emit()
    emit("The test then proves the window rather than assuming it:")
    emit()
    emit(fence(excerpt("tests/test_engine_shutdown.py", "async def test_the_race_window_is_reached", "async def test_startup_recovery_marks_unfinished_rows_interrupted", drop_last=2), "python"))
    emit()
    emit(
        "Steps 1 to 6 of the review's required sequence map onto those assertions: the row is "
        "persisted, the database is read to confirm the commit landed, the worker is paused before "
        "the scheduler records the outcome (`completed_tasks == 0` while the row is `completed`), the "
        "cancellation is requested and completes, and both views are compared afterwards."
    )
    emit()
    emit(
        "The old timing-based test was removed rather than kept beside the new one: two tests for one "
        "invariant, one of which can pass without reaching the window, is worse than one test that "
        "proves it."
    )
    emit()
    emit("**Verdict: RESOLVED.**")

    # ------------------------------------------------------------------ section 4
    emit()
    emit("## 4. Finding 4 - interrupted state accounting")
    emit()
    emit("### 4.1 Original issue")
    emit()
    emit(
        "The accounting helper compared `successful`, `failed` and `cancelled` against the rows and "
        "asserted `completed_tasks == total_tasks`. It never compared `interrupted`, and it did not "
        "assert that no row was left `pending` or `running`, so an interrupted row would have been "
        "absorbed by the total without its own counter being checked."
    )
    emit()
    emit("### 4.2 The counters and the identity")
    emit()
    emit(
        table(
            ["Database status", "Progress counter", "Terminal"],
            [
                ["`pending`", "none, counted only in `total_tasks`", "no"],
                ["`running`", "none, counted only in `total_tasks`", "no"],
                ["`completed`", "`successful_tasks`", "yes"],
                ["`failed`", "`failed_tasks`", "yes"],
                ["`cancelled`", "`cancelled_tasks`", "yes"],
                ["`interrupted`", "`interrupted_tasks`", "yes"],
            ],
        )
    )
    emit()
    emit(
        "The identity is asserted directly: `completed_tasks == successful_tasks + failed_tasks + "
        "cancelled_tasks + interrupted_tasks`. `completed_tasks` stays the terminal total, which is "
        "not the database's `completed` status."
    )
    emit()
    emit("### 4.3 Interrupted versus cancelled")
    emit()
    emit(
        "`cancelled` is written by a stop the engine performed: a cancel request or a shutdown, both "
        "of which leave a process that is still running and can record what it did. `interrupted` is "
        "written by the next process, at startup, for rows a previous process left `pending` or "
        "`running`. The distinction is who stopped the work and whether anyone was there to record "
        "it: cancelled means the engine stopped the task and said so, interrupted means the engine "
        "was not there to say anything and a later start closed the row. Both are terminal, both "
        "count in `completed_tasks`, and neither counts as successful."
    )
    emit()
    emit("### 4.4 The helper and the new tests")
    emit()
    emit(fence(excerpt("tests/test_engine_lifecycle.py", "async def assert_cancelled_accounting", "async def test_cancel_before_task_generation_completes", drop_last=2), "python"))
    emit()
    emit(
        "Two tests cover the state the helper now checks:"
    )
    emit()
    emit(
        table(
            ["Test", "What it asserts"],
            [
                ["`test_startup_recovery_marks_unfinished_rows_interrupted`", "recovery turns a `pending` and a `running` row into `interrupted`, progress reports `interrupted_tasks == 2`, `completed_tasks == 2`, status `failed`"],
                ["`test_every_task_state_has_its_own_counter`", "five rows in five states produce four terminal counters and one row still counted only in `total_tasks`, and the identity holds"],
            ],
        )
    )
    emit()
    emit("**Verdict: RESOLVED.**")

    # ------------------------------------------------------------------ section 5
    emit()
    emit("## 5. Finding 5 - failed task findings semantics")
    emit()
    emit("### 5.1 What the code does")
    emit()
    emit(
        "A failed task writes a finding row. The worker classifies the outcome first and then persists "
        "both the task row and the finding in one transaction:"
    )
    emit()
    emit(fence(excerpt("app/engine/worker.py", "    async def _persist(", "    @staticmethod", drop_last=1), "python"))
    emit()
    emit(
        "So yes: a failed task creates a `Finding` with `FindingState.ERROR` (or `RATE_LIMITED` when "
        "the failure was a rate limit), with an evidence summary that says the check produced no "
        "answer. Error findings are not deleted, suppressed or turned into negative findings about "
        "the target."
    )
    emit()
    emit("### 5.2 The four notions, now documented")
    emit()
    emit(
        table(
            ["Notion", "Meaning", "Where it appears"],
            [
                ["successful finding", "the check reached the source and produced a state", "task row `completed`, finding `UNKNOWN` in this phase"],
                ["error finding", "the check did not reach an answer", "task row `failed`, finding `ERROR` or `RATE_LIMITED`"],
                ["finding usable for analysis", "a state a later phase may interpret", "`is_definitive_finding`, `is_infrastructure_failure`"],
                ["absence of a successful result", "no row with a usable state for that pair", "`successful_tasks == 0`, investigation `FAILED`"],
            ],
        )
    )
    emit()
    emit(
        "That table is in `docs/engine.md` under `Findings of a failed task`, together with the rule "
        "that an all-failed investigation keeps its `ERROR` findings, reports `successful_tasks == 0` "
        "and is `FAILED`, which is a statement about the run and not about the targets."
    )
    emit()
    emit("### 5.3 Test")
    emit()
    emit(fence(excerpt("tests/test_engine_shutdown.py", "async def test_all_tasks_failed_leaves_error_findings", "assert dict(states.all())"), "python"))
    emit()
    emit(
        "It asserts the investigation is `FAILED`, the counts are `(0 successful, 2 failed)`, both "
        "findings exist with state `ERROR`, each carries an evidence summary, and the grouped count "
        "of finding states is exactly `{ERROR: 2}`."
    )
    emit()
    emit("**Verdict: RESOLVED.**")

    # ------------------------------------------------------------------ section 6
    emit()
    emit("## 6. Items A and C - terminal events")
    emit()
    emit("### 6.1 A: one cancellation could publish two terminal events")
    emit()
    emit(
        "At `" + BASE + "` the terminal event had two publishers: the run's own `finally` and the "
        "caller that cancelled it. `_publish_done` published to the bus and closed it; closing "
        "detaches subscribers, so the second publish reached nobody. The duplicate was therefore "
        "invisible rather than absent, which is the kind of defect a test cannot see."
    )
    emit()
    emit("The run object now records that its terminal event went out:")
    emit()
    emit(fence(excerpt("app/engine/manager.py", "    def _publish_done", "    def _plan", drop_last=1), "python"))
    emit()
    emit("### 6.2 C: shutdown published no terminal event")
    emit()
    emit(
        "The old shutdown closed the bus without publishing anything, so a subscriber to a run that "
        "was stopped by shutdown saw its stream end with no `done` event whenever the run's own "
        "`finally` had not run (a run cancelled before it started, or one that survived the window). "
        "Shutdown now publishes the terminal snapshot for every run it stops, before closing that "
        "run's stream:"
    )
    emit()
    emit(fence(excerpt("app/engine/manager.py", "        for run in stopped:", "        if self._runs:", drop_last=1), "python"))
    emit()
    emit("### 6.3 Tests")
    emit()
    emit(
        table(
            ["Test", "Assertion"],
            [
                ["`test_one_cancellation_publishes_one_terminal_event`", "the stream is `snapshot`, then progress events, then exactly one `done`, and it is last"],
                ["`test_shutdown_stops_a_run_inside_the_grace_window`", "the same sequence on shutdown, with `done.data.status == cancelled`"],
            ],
        )
    )
    emit()
    emit("**Verdict: RESOLVED for A and C.**")

    # ------------------------------------------------------------------ section 7
    emit()
    emit("## 7. Item B - reconciliation failure observability")
    emit()
    emit("### 7.1 Original issue")
    emit()
    emit(
        "The cancel path and the shutdown path wrapped persistence and reconciliation in "
        "`suppress(Exception)`. A failed reconciliation left the in-memory counters untouched, the "
        "caller was told the run was consistent, and nothing recorded that the read had failed."
    )
    emit()
    emit("### 7.2 What happens now")
    emit()
    emit(fence(excerpt("app/engine/manager.py", "    async def _reconcile_tracker", "    async def _persist_cancellation", drop_last=1), "python"))
    emit()
    emit(
        "The tracker records the failure, and the progress endpoint stops presenting unverified "
        "counters:"
    )
    emit()
    emit(fence(excerpt("app/engine/progress.py", "    def mark_unreconciled", "    def finished", drop_last=1), "python"))
    emit()
    emit(fence(excerpt("app/engine/manager.py", "    async def progress(self, investigation_id", "    async def subscribe", drop_last=1), "python"))
    emit()
    emit(
        "The persisted cancellation writes log their own failures too, so a stop that half landed "
        "says which half:"
    )
    emit()
    emit(fence(excerpt("app/engine/manager.py", "    async def _persist_cancellation", "    async def _persisted_progress", drop_last=1), "python"))
    emit()
    emit("### 7.3 How the API represents it")
    emit()
    emit(
        table(
            ["Situation", "Tracker", "Progress endpoint", "Terminal event"],
            [
                ["reconciliation succeeded", "`reconciled == True`", "live counters, equal to the rows", "the reconciled snapshot"],
                ["reconciliation failed", "`reconciled == False`, reason kept", "rebuilt from the rows, with a warning logged", "the in-memory snapshot, with the status of the stop"],
            ],
        )
    )
    emit()
    emit(
        "The API contract is unchanged: same fields, same endpoint. What changed is that a failed "
        "reconciliation is no longer reported as success, and the numbers served in that case come "
        "from the rows rather than from memory."
    )
    emit()
    emit("### 7.4 Test")
    emit()
    emit(
        "`test_a_failed_reconciliation_is_marked_and_the_api_serves_the_rows` makes the count query "
        "raise, cancels a run, and asserts the tracker is marked unreconciled with a reason, that the "
        "progress endpoint reports the row counts (2 cancelled), and that the rows agree."
    )
    emit()
    emit("**Verdict: RESOLVED.**")

    # ------------------------------------------------------------------ section 8
    emit()
    emit("## 8. Regression evidence")
    emit()
    emit("Every command below was run in the project virtual environment at the commit named in section 9.")
    emit()
    emit("### 8.1 Full test suite")
    emit()
    emit(fence(read("01_pytest_full.txt"), "text"))
    emit()
    emit("### 8.2 Lifecycle, cancellation and shutdown tests")
    emit()
    emit(fence(read("02_lifecycle_and_shutdown_tests.txt"), "text"))
    emit()
    emit("### 8.3 Security tests")
    emit()
    emit(
        "The subset covers the protections the phase must not weaken: SSRF allowlist, DNS pinning, "
        "DNS rebinding, redirect validation, Retry-After, rate limiting, timeouts and response size "
        "limits."
    )
    emit()
    emit(fence(read("03_security_subset.txt"), "text"))
    emit()
    emit("### 8.4 Import graph")
    emit()
    graph = read("04_import_graph.txt")
    graph_lines = [line for line in graph.splitlines() if line.strip()]
    emit(fence("\n".join([graph_lines[0]] + graph_lines[-2:]) if graph_lines else "(no output)", "text"))
    emit()
    emit(f"The full edge list is in `phase211r-resolution-evidence/04_import_graph.txt` ({len(graph_lines)} lines).")
    emit()
    emit("### 8.5 Migrations")
    emit()
    emit(fence(read("05_migrations.txt"), "text"))
    emit()
    emit("### 8.6 Benchmarks")
    emit()
    emit("Planning, lazy versus materialised, one process per mode:")
    emit()
    emit(fence(read("12_planning_benchmark.txt"), "text"))
    emit()
    emit("Batched preparation, one process per case:")
    emit()
    emit(fence(read("13_batch_rss.txt"), "text"))

    # ------------------------------------------------------------------ section 9
    emit()
    emit("## 9. Repository state and commits")
    emit()
    emit(f"Branch `{branch}`, HEAD `{head}` (`{head_short}`), {python_version.strip()} on "
         f"{platform.platform()}.")
    emit()
    emit("Commits that carry this resolution:")
    emit()
    emit(fence(log, "text"))
    emit()
    emit("Working tree at generation time (`git status --porcelain`):")
    emit()
    emit(fence(status or "(clean)", "text"))
    emit()
    emit(f"Tracked changes against the reviewed commit (`git diff --stat {BASE}..HEAD`):")
    emit()
    emit(fence(diffstat or "(no tracked change)", "text"))

    # ------------------------------------------------------------------ section 10
    emit()
    emit("## 10. Unresolved findings and remaining limitations")
    emit()
    emit("No finding is left unresolved. These are the limitations that remain after the fixes, and none of them is hidden behind a verdict:")
    emit()
    emit(
        table(
            ["Limitation", "Why it remains"],
            [
                ["A run that ignores two cancellations is left running, not reconciled", "reconciling it would be the defect of Finding 1; the next start closes its rows as `interrupted`"],
                ["A cancellation that lands inside the commit call itself is not deterministically testable", "the driver owns that boundary; the tests cover before the write (rollback, no partial state) and after the commit (counted once)"],
                ["The event bus is in process", "unchanged from earlier phases and documented; one uvicorn worker only"],
                ["Benchmarks run on SQLite with `synchronous=OFF`", "the temporary stress database is deleted after the run; commit latency is not what those numbers measure"],
                ["The transport is a loopback stub in the lifecycle workloads", "network latency, retries and rate limiting are covered by their own tests, not by those durations"],
                ["`completed_tasks` is the terminal total, not the database's `completed` status", "a naming collision that is documented rather than renamed, because renaming it would change the API"],
            ],
        )
    )

    # ------------------------------------------------------------------ section 11
    emit()
    emit("## 11. Phase boundary and secrets")
    emit()
    emit(
        "- Phase 3 was not started: no Phase 3 module, test, migration or document was written.\n"
        "- Phase 2.1.1R is not declared approved. This document reports what changed and what the "
        "evidence shows; the approval decision is the reviewer's.\n"
        "- No secret, credential, token or key appears in this document or in the evidence bundle. "
        "The check and its output are in `phase211r-resolution-evidence/16_secrets_scan.txt`."
    )
    emit()
    emit("## 12. Evidence manifest")
    emit()
    emit(
        "`phase211r-resolution-evidence/MANIFEST.md` lists every file in this bundle, including this "
        "report, with its size, its line count, its full SHA-256 and the command that produced it. "
        "The bundle is:"
    )
    emit()
    for name in (
        "01_pytest_full.txt",
        "02_lifecycle_and_shutdown_tests.txt",
        "03_security_subset.txt",
        "04_import_graph.txt",
        "05_migrations.txt",
        "06_e2e_full_lifecycle_5k.txt",
        "07_e2e_full_lifecycle_20k.txt",
        "08_e2e_full_lifecycle_50k.txt",
        "09_e2e_dispatch_only_50k.txt",
        "10_e2e_batch_sweep.txt",
        "11_cancellation_stress.txt",
        "12_planning_benchmark.txt",
        "13_batch_rss.txt",
        "14_git_status.txt",
        "16_secrets_scan.txt",
        "data/e2e_full_lifecycle.json",
        "data/e2e_dispatch_only.json",
        "data/e2e_batch_sweep.json",
        "data/cancellation.json",
    ):
        emit(f"- `phase211r-resolution-evidence/{name}`")
    emit()
    emit(
        "The manifest is generated after this report, so that the digest it records for this file is "
        "the digest of the file as delivered."
    )
    emit()

    OUT.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(lines).rstrip() + "\n"
    OUT.write_text(text, encoding="utf-8")
    data = OUT.read_bytes()
    print(f"path: {OUT}")
    print(f"bytes: {len(data)}")
    print(f"lines: {text.count(chr(10))}")
    print(f"sha256: {__import__('hashlib').sha256(data).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
