"""Assemble the TRACE OSINT Phase 2 report PDF."""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, NextPageTemplate, PageBreak,
                                PageTemplate, Spacer)

from rpt2_common import (ACCENT, CONTENT_W, MARGIN, NAVY, PAGE_H, PAGE_W, BULLETS,
                         CODE, H1, H2, H3, NumberedCanvas, P, SP, TBL, _running_header)

OUT = "/downloads/trace-osint/reports/TRACE_OSINT_Phase2_Report.pdf"


def read(name: str) -> str:
    with open(os.path.join(HERE, name), encoding="utf-8") as handle:
        return handle.read()


def wrap(text: str, width: int = 110) -> str:
    """Hard-wrap for Preformatted, which never wraps by itself."""
    lines = []
    for line in text.splitlines():
        if len(line) <= width:
            lines.append(line)
            continue
        rest = line
        while len(rest) > width:
            cut = rest.rfind(" ", 0, width)
            if cut <= 0:
                cut = width
            lines.append(rest[:cut])
            rest = "    " + rest[cut:].lstrip()
        lines.append(rest)
    return "\n".join(lines)


def module_counts():
    rows = []
    for line in read("15_test_counts.txt").splitlines():
        match = re.match(r"\s+(\d+)\s+(tests/.*\.py)$", line)
        if match:
            rows.append((match.group(2), int(match.group(1))))
    return sorted(rows, key=lambda item: -item[1])


def benchmark_rows():
    rows = [["Global", "Per-host", "Wall (s)", "Req/s", "Peak in flight"]]
    for line in read("03_benchmark.txt").splitlines():
        parts = line.split()
        if len(parts) == 5 and parts[0].isdigit() and parts[1].isdigit():
            rows.append(parts)
    return rows


def per_host_rows():
    rows = [["Host", "Requests", "Peak in flight"]]
    for line in read("03_benchmark.txt").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] == "12" and parts[2].isdigit():
            rows.append(parts)
    return rows


def total_tests() -> int:
    match = re.search(r"(\d+) passed", read("01_pytest_full.txt"))
    return int(match.group(1)) if match else 0


def cover_page(canv, doc):
    canv.saveState()
    canv.setFillColor(NAVY)
    canv.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    canv.setFillColor(ACCENT)
    canv.rect(0, PAGE_H - 6 * mm, PAGE_W, 6 * mm, stroke=0, fill=1)
    canv.setFillColor(colors.white)
    canv.setFont("Helvetica-Bold", 30)
    canv.drawString(MARGIN, PAGE_H - 62 * mm, "TRACE OSINT")
    canv.setFont("Helvetica", 15)
    canv.setFillColor(colors.HexColor("#CFE3F7"))
    canv.drawString(MARGIN, PAGE_H - 74 * mm, "Phase 2 Report")
    canv.setFont("Helvetica-Bold", 12.5)
    canv.setFillColor(colors.white)
    canv.drawString(MARGIN, PAGE_H - 90 * mm, "Asynchronous Investigation Engine")
    canv.drawString(MARGIN, PAGE_H - 97 * mm, "and Task Orchestration")
    canv.setStrokeColor(colors.HexColor("#2B4C77"))
    canv.setLineWidth(0.8)
    canv.line(MARGIN, PAGE_H - 106 * mm, PAGE_W - MARGIN, PAGE_H - 106 * mm)
    canv.setFont("Helvetica", 9.5)
    canv.setFillColor(colors.HexColor("#E2ECF7"))
    lines = [
        "Implementation report for the external technical reviewer",
        "5 December 2026   |   version 2.0",
        "",
        "%d tests, all passing   |   15 engine modules   |   1 new table" % total_tests(),
        "No external platform scanning in this phase",
    ]
    y = PAGE_H - 118 * mm
    for line in lines:
        canv.drawString(MARGIN, y, line)
        y -= 6 * mm
    canv.setFillColor(colors.HexColor("#122A4B"))
    canv.rect(MARGIN, 30 * mm, PAGE_W - 2 * MARGIN, 46 * mm, stroke=0, fill=1)
    canv.setFillColor(colors.HexColor("#CFE3F7"))
    canv.setFont("Helvetica", 8.6)
    box = [
        "Scope: Phase 2 only. External social platform scraping is not implemented;",
        "it belongs to the platform integration phase.",
        "",
        "Every number in this report was produced by the command shown next to it,",
        "on this machine, from the snapshot delivered with it.",
    ]
    y = 68 * mm
    for line in box:
        canv.drawString(MARGIN + 8 * mm, y, line)
        y -= 5.4 * mm
    canv.restoreState()


def section1():
    out = [H1(1, "What was delivered")]
    out.append(P(
        "Phase 2 adds the asynchronous engine the directive asked for: real HTTP jobs executed with bounded "
        "global and per-host concurrency, an SSRF-safe request manager, retries with backoff and "
        "<font name='Courier'>Retry-After</font>, a task lifecycle with cancellation, durable progress and "
        "Server-Sent Events. Existing Phase 1 behaviour is unchanged and its tests still pass."))
    out.append(TBL([
        ["Directive section", "Delivered", "Where"],
        ["1. Pre-implementation", "Codebase inspected, baseline recorded (67 tests), README count corrected, Phase 1 untouched", "Section 2"],
        ["2. Engine architecture", "15 modules under <font name='Courier'>app/engine/</font>, no single-file engine", "Section 3"],
        ["3. Global concurrency", "Global and independent per-host limits, queue-bounded dispatch, permits released on every path", "Sections 3, 4"],
        ["4. HTTP request manager", "Pooled aiohttp session, timeouts, body cap, User-Agent, redirect limits, typed failures, SSRF defence", "Section 5"],
        ["5. Retry and rate limiting", "Transient-only retries, exponential backoff with jitter, Retry-After honoured, per-host spacing", "Section 6"],
        ["6. Task lifecycle", "PENDING/RUNNING/COMPLETED/FAILED/CANCELLED, run/cancel/progress endpoints, duplicate execution refused", "Section 7"],
        ["7. Progress and events", "Real counters, SSE with snapshot, progress, heartbeat and done events, bounded queues", "Section 8"],
        ["8. Database integration", "Existing models and repositories reused; one additive migration for <font name='Courier'>engine_tasks</font>", "Section 7"],
        ["9. Testing", "Controlled local servers; the directive's cases A to S are covered by named tests", "Section 9"],
        ["10. Engineering quality", "Type hints, structured logging, injected transport, no global mutable state", "Section 3"],
        ["11. Documentation", "README, architecture, API, decisions and a new engine document", "Section 10"],
        ["12. Acceptance criteria", "All 15 criteria checked one by one", "Section 9"],
        ["13. Reporting", "This report, the snapshot, and the commands that reproduce every number", "Sections 9, 12"],
    ], [34 * mm, 92 * mm, CONTENT_W - 126 * mm]))
    out.append(SP(4))
    out.append(P(
        "Nothing in this phase contacts a real platform. A source becomes contactable only when an operator "
        "registers it in the <font name='Courier'>sources</font> table with a base URL; the engine ships with "
        "no platform list, which is what keeps the phase free of unauthorised scanning.", "small"))
    return out


def section2():
    out = [H1(2, "Before coding: the baseline")]
    out.append(P(
        "The Phase 1.2 snapshot was inspected first. The engine reuses what exists rather than replacing it: "
        "<font name='Courier'>Settings</font> for every limit, the <font name='Courier'>investigations</font>, "
        "<font name='Courier'>targets</font>, <font name='Courier'>sources</font> and "
        "<font name='Courier'>findings</font> models, their repositories, the transaction helper, and the "
        "startup schema verification."))
    out.append(TBL([
        ["Item", "State before Phase 2"],
        ["Settings already present", "max_concurrent_requests, per_host_max_concurrent, request_timeout_seconds, "
                                     "connect_timeout_seconds, max_response_bytes, user_agent, retry_max_attempts, "
                                     "retry_base_backoff_seconds, retry_max_backoff_seconds, retry_statuses"],
        ["Models", "Investigation, Target, Source, Finding (FOUND, NOT_FOUND, UNKNOWN, RATE_LIMITED, ERROR)"],
        ["Migration ownership", "Alembic owns the schema; startup verifies the revision and refuses to serve otherwise"],
        ["Baseline test run", "67 passed, 1 warning (FastAPI's own OpenTelemetry deprecation)"],
        ["README discrepancy", "The README said 66 tests; the recorded total was 67. Corrected before any Phase 2 code."],
        ["Phase 1 behaviour", "Preserved: every Phase 1 and 1.1 test still passes inside the 129-test suite"],
    ], [38 * mm, CONTENT_W - 38 * mm]))
    out.append(SP(3))
    out.append(P("Baseline, verbatim, before the engine was written:", "small"))
    out.append(CODE("$ ./.venv/bin/python -m pytest -q\n67 passed, 1 warning in 10.04s"))
    out.append(P(
        "The README now reports the number this suite actually produces. After Phase 2 that is "
        "%d tests, and the same command is quoted in Section 9." % total_tests(), "small"))
    return out


def section3():
    out = [H1(3, "Engine architecture")]
    out.append(P(
        "The engine is a package of single-purpose modules behind one facade. Nothing is imported from the "
        "engine by the routers except the facade, and the facade imports no router, so there is no cycle "
        "(verified by <font name='Courier'>scripts/import_graph.py</font> in evidence 10)."))
    out.append(TBL([
        ["Module", "Responsibility"],
        ["manager.py", "Run registry: submit, cancel, progress, subscribe, shutdown. One asyncio.Task per investigation."],
        ["scheduler.py", "A fixed number of consumers reading an asyncio.Queue, so live coroutines are bounded."],
        ["worker.py", "One (target, source) task: request, classify, persist the task row and the finding."],
        ["request_manager.py", "The only code that opens a socket: policy, limits, retries, body cap, redirects."],
        ["network.py", "URL and destination safety: scheme, credentials, host registry, ports, addresses, redirect hops."],
        ["concurrency.py", "Global and per-host semaphores with counters; permits released in finally."],
        ["rate_limiter.py", "Minimum spacing between requests to one host, with Retry-After deferral."],
        ["retry.py", "Retry eligibility, exponential backoff with full jitter, Retry-After parsing."],
        ["timeout.py", "Connect and total timeouts as one typed deadline."],
        ["progress.py", "Counters derived from real task outcomes."],
        ["events.py", "Bounded subscriber queues, heartbeats, cleanup, subscriber limit."],
        ["models.py", "SourceSpec, TaskSpec, TaskOutcome, ProgressSnapshot, FetchResult, SourceRegistry."],
        ["exceptions.py", "Typed failures; none of them means 'the account does not exist'."],
    ], [40 * mm, CONTENT_W - 40 * mm]))
    out.append(SP(4))
    out.append(P("The path one run takes, from the HTTP request to the event stream:", "small"))
    out.append(CODE('''POST /api/investigations/{id}/run
        |
        v
InvestigationEngine.submit      persists sources + one pending engine_tasks row per task
        |                       (single short transaction, before any request is made)
        v
TaskScheduler                   N consumers, N = max_concurrent_requests
        |
        v
SourceWorker.execute            builds the URL from the approved source
        |
        v
HttpRequestManager.fetch
        1. NetworkPolicy.check_url       scheme, credentials, host registry, port
        2. HostRateLimiter.acquire       minimum spacing per host
        3. ConcurrencyController.permit  one global + one per-host permit
        4. Transport.fetch               aiohttp; every redirect hop re-checked
        5. classify + retry              transient statuses, backoff, Retry-After
        |
        v
persist                          engine_tasks row, then findings row (two short transactions)
        |
        v
ProgressTracker -> EventBus -> GET /api/investigations/{id}/events'''))
    out.append(P(
        "No database session is held while a request is in flight: the worker opens a transaction to record "
        "the task start, closes it, performs the request, then opens another to record the outcome. That is "
        "the directive's requirement about transaction boundaries, implemented rather than asserted.", "small"))
    return out


def section4():
    out = [H1(4, "Concurrency, measured")]
    out.append(P(
        "Two limits apply to every request: <font name='Courier'>max_concurrent_requests</font> for the "
        "process and <font name='Courier'>per_host_max_concurrent</font> for each host independently. The "
        "scheduler never creates one task per unit of work; it creates "
        "<font name='Courier'>min(max_concurrent_requests, len(tasks))</font> consumers and feeds them from a "
        "queue, which bounds live coroutines as well as requests."))
    out.append(P(
        "The numbers below come from a controlled local server that counts how many requests are in flight "
        "at the same moment. The workload is 24 requests with a 50 ms response delay, run four times with "
        "different limits.", "small"))
    out.append(TBL(benchmark_rows(), [22 * mm, 24 * mm, 26 * mm, 24 * mm, CONTENT_W - 96 * mm]))
    out.append(SP(3))
    out.append(P(
        "The last row is the important one for independence: with a global limit of 8 and a per-host limit "
        "of 2, the server never sees more than 2 at once, and throughput falls back to the per-host ceiling "
        "rather than the global one. The next table shows two hosts sharing the global limit while each stays "
        "inside its own.", "small"))
    out.append(TBL(per_host_rows(), [40 * mm, 30 * mm, CONTENT_W - 70 * mm]))
    out.append(SP(3))
    out.append(P(
        "Permits are released on success, failure, timeout and cancellation. A dedicated test cancels a "
        "request while it is in flight and asserts that the controller returns to zero and that the next "
        "request is granted immediately; another cancels a waiter and asserts the global permit is not held.", "small"))
    return out


def section5():
    out = [H1(5, "The HTTP request manager and SSRF defence")]
    out.append(P(
        "Every outbound request goes through one object. It owns the session lifecycle, the connection pool, "
        "the connect and total timeouts, the body ceiling, the User-Agent, the redirect loop, the retry loop "
        "and the classification of failures. Workers never touch a socket."))
    out.append(TBL([
        ["Requirement", "Implementation"],
        ["Session lifecycle and pooling", "One aiohttp.ClientSession created on first use, closed by engine shutdown; "
                                          "TCPConnector limit and limit_per_host set from the concurrency settings"],
        ["Connect and total timeouts", "aiohttp.ClientTimeout per request, plus the engine's own typed deadline"],
        ["Bounded response body", "Chunks are read with a hard ceiling; exceeding it raises ResponseTooLarge and discards the body"],
        ["User-Agent and headers", "Configurable User-Agent from Settings, sent on every request"],
        ["Redirect limits", "Manual redirect loop, max_redirects, each hop validated before it is followed"],
        ["Structured logging", "Every block, refusal and retry logs the URL, label, attempt and reason"],
        ["Exception classification", "BlockedDestination, SourceNotApproved, ConnectTimeout, TotalTimeout, DNSFailure, "
                                     "TransportFailure, ResponseTooLarge, TooManyRedirects"],
        ["Only approved hosts", "A URL is requestable only when its host belongs to a registered source"],
        ["No arbitrary URLs", "An unapproved host raises before a socket is opened"],
        ["No localhost, private ranges or metadata", "Every resolved address is checked against loopback, private, "
                                                     "link-local, reserved and multicast ranges, plus the metadata endpoints"],
        ["Redirect-based SSRF", "Each hop is re-resolved and re-checked; a redirect into the metadata address is refused "
                                "before the second request is made"],
        ["Localhost only in tests", "NetworkPolicy(allow_loopback=True) is built only by the injected test helper; the "
                                    "production factory never sets it"],
    ], [46 * mm, CONTENT_W - 46 * mm]))
    out.append(SP(4))
    out.append(P("The security tests, verbatim from evidence 07:", "small"))
    ids = [line.strip() for line in read("07_ssrf_tests.txt").splitlines()
           if line.startswith("tests/test_engine_network.py::")]
    out.append(CODE("\n".join(ids[:26])))
    return out


def section6():
    out = [H1(6, "Retries and rate limiting")]
    out.append(P(
        "Retries are limited to conditions that can plausibly clear: the configured transient statuses and "
        "network failures that produced no response. A permanent client error is returned on the first "
        "attempt, and a cancellation propagates immediately without a retry."))
    out.append(TBL([
        ["Setting", "Behaviour"],
        ["retry_max_attempts", "Retries after the first attempt; total attempts = this value + 1"],
        ["retry_base_backoff_seconds", "Base of the exponential backoff"],
        ["retry_max_backoff_seconds", "Ceiling for the computed delay"],
        ["retry_statuses", "429, 500, 502, 503, 504 by default; only these are retried"],
        ["Retry-After", "Parsed as delay-seconds or HTTP-date; overrides the computed delay; above 300 s the retries end "
                        "instead of blocking a worker; a 429 also defers the host's next rate-limit slot"],
        ["per_host_min_interval_seconds", "Minimum spacing between requests to one host; a slot is reserved under a lock "
                                          "and the wait happens outside it"],
    ], [52 * mm, CONTENT_W - 52 * mm]))
    out.append(SP(4))
    out.append(P("The tests that prove each behaviour, with their names, are in evidence 06:", "small"))
    lines = [line.strip() for line in read("06_retry_timeout_cancel.txt").splitlines()
             if " PASSED" in line or " FAILED" in line]
    out.append(CODE("\n".join(lines[:24])))
    return out


def section7():
    out = [H1(7, "Task lifecycle and persistence")]
    out.append(P(
        "A run moves an investigation through PENDING, RUNNING and one terminal state. Every unit of work has "
        "its own row, written before the request and updated after it, so the record survives a crash and a "
        "cancelled run still shows what it intended to do."))
    out.append(CODE('''PENDING --submit--> RUNNING --+--> COMPLETED   at least one task produced an answer
                              +--> FAILED      every task failed
                              +--> CANCELLED   cancel, or engine shutdown'''))
    out.append(P(
        "The new table is additive: <font name='Courier'>engine_tasks</font>, one row per (target, source) "
        "pair, created by migration <font name='Courier'>0003_engine_tasks</font>. The downgrade drops only "
        "that table; no existing investigation, target, source or finding row is touched. Existing "
        "repositories are reused: the worker calls <font name='Courier'>SourceRepository</font> and "
        "<font name='Courier'>FindingRepository</font>, the engine calls "
        "<font name='Courier'>InvestigationRepository.set_status</font>."))
    out.append(P("Evidence 05: what one completed run wrote.", "small"))
    out.append(CODE(wrap(read("05_persistence.txt"))))
    out.append(P(
        "The findings are stored through the existing repository, with the existing rules: a definitive state "
        "requires evidence text, and a transport failure is stored as <font name='Courier'>ERROR</font>, never "
        "as <font name='Courier'>NOT_FOUND</font>.", "small"))
    return out


def section8():
    out = [H1(8, "Progress and live events")]
    out.append(P(
        "Progress is derived from task outcomes, never estimated. The payload carries the investigation id, "
        "the status, the total, completed, successful, failed and cancelled counts, the current source, the "
        "percentage and the timestamp of the last update."))
    out.append(TBL([
        ["Event", "When", "Payload"],
        ["snapshot", "On subscribe", "The current progress, so a late subscriber is not blind"],
        ["progress", "Every task transition", "The same fields, with real counters"],
        ["heartbeat", "When the run is quiet for sse_heartbeat_seconds", "The investigation id"],
        ["done", "Terminal state", "The final progress; the stream then closes"],
    ], [26 * mm, 62 * mm, CONTENT_W - 88 * mm]))
    out.append(SP(4))
    out.append(P("Evidence 04: the raw stream from the endpoint.", "small"))
    out.append(CODE(wrap(read("04_sse_stream.txt"))[:3200]))
    out.append(P(
        "Each subscriber has a bounded queue of <font name='Courier'>sse_queue_size</font> events. A slow "
        "client loses its oldest events, the drop is counted, and the run is unaffected; "
        "<font name='Courier'>sse_max_subscribers</font> caps concurrent streams. A disconnected client is "
        "removed immediately, which the tests assert by counting subscribers before and after.", "small"))
    return out


def section9():
    out = [H1(9, "Tests")]
    out.append(P("The full suite, verbatim:"))
    out.append(CODE(wrap(read("01_pytest_full.txt"))))
    out.append(P("Per module, as collected:", "small"))
    rows = [["Module", "Tests"]]
    for module, count in module_counts():
        rows.append([module, str(count)])
    rows.append(["Total", str(total_tests())])
    out.append(TBL(rows, [70 * mm, CONTENT_W - 70 * mm]))
    out.append(SP(4))
    out.append(H2("The directive's cases A to S"))
    cases = [
        ("A", "Successful HTTP response", "test_a_successful_response"),
        ("B", "HTTP 404 classification", "test_a_404_is_returned_once_and_classified_without_claiming_absence"),
        ("C", "HTTP 429 rate limiting", "test_a_429_is_retried_and_retry_after_is_honoured"),
        ("D", "HTTP 500 and temporary failures", "test_a_temporary_server_failure_is_retried_until_it_recovers"),
        ("E", "Connection timeout", "test_a_connect_timeout_is_classified"),
        ("F", "Total request timeout", "test_a_total_timeout_is_bounded_and_classified"),
        ("G", "Oversized response", "test_an_oversized_response_is_refused"),
        ("H", "Retry behaviour", "test_a_temporary_server_failure_is_retried_until_it_recovers"),
        ("I", "Retry-After handling", "test_a_429_is_retried_and_retry_after_is_honoured"),
        ("J", "Global concurrency", "test_the_global_limit_is_measured"),
        ("K", "Per-host concurrency", "test_per_host_limits_are_independent"),
        ("L", "Cancellation and permit cleanup", "test_cancelling_a_request_releases_its_permits"),
        ("M", "Investigation lifecycle", "test_a_run_completes_and_persists_progress_and_findings"),
        ("N", "Partial findings", "test_partial_findings_survive_a_failing_task"),
        ("O", "Progress event delivery", "test_the_events_endpoint_streams_real_progress"),
        ("P", "Multiple concurrent investigations", "test_two_investigations_run_at_the_same_time"),
        ("Q", "Graceful shutdown", "test_shutdown_cancels_active_runs_and_records_them"),
        ("R", "SSRF and redirect rejection", "test_a_redirect_into_the_local_network_is_refused"),
        ("S", "Subscriber disconnect and cleanup", "test_a_disconnected_subscriber_is_cleaned_up"),
    ]
    out.append(TBL(
        [["Case", "Requirement", "Test"]] +
        [[a, b, "<font name='Courier' size='7.2'>%s</font>" % c] for a, b, c in cases],
        [14 * mm, 62 * mm, CONTENT_W - 76 * mm]))
    out.append(SP(4))
    out.append(P(
        "Concurrency is measured, not inferred: the local server counts simultaneous requests and the tests "
        "assert the observed maximum. Sleeps appear only as the server's own response delay, never as the "
        "proof of a limit.", "small"))
    return out


def section10():
    out = [H1(10, "Documentation")]
    out.append(TBL([
        ["File", "What it now says"],
        ["README.md", "The engine section: the four endpoints, where limits come from, the new settings, and the "
                      "corrected test count (%d)" % total_tests()],
        ["docs/engine.md", "New: modules, request path, lifecycle, concurrency, rate limiting, retries, timeouts, "
                           "cancellation, events, error table and known limitations"],
        ["docs/architecture.md", "The engine package and its three boundaries: safety before I/O, limits around the "
                                 "request, persistence outside it"],
        ["docs/api.md", "The four endpoints with status codes and payload shapes"],
        ["docs/decisions.md", "Decisions J to M: allowlisted destinations with test-only loopback, no NOT_FOUND from a "
                              "transport status, the plan persisted before the first request, and the in-process bus"],
    ], [34 * mm, CONTENT_W - 34 * mm]))
    return out


def section11():
    out = [H1(11, "Known limitations")]
    out.append(TBL([
        ["Limitation", "Detail", "Path forward"],
        ["In-process event bus", "A second uvicorn worker would not share the bus; a subscriber sees only its worker's runs",
         "A shared broker when more than one worker is needed"],
        ["SQLite single writer", "Persistence steps are short, but writes serialise across processes",
         "PostgreSQL is already supported by the settings and the models"],
        ["One request per task", "Pagination, multi-step platform flows and authenticated sessions are not modelled",
         "Platform integration phase"],
        ["No platform rules yet", "A 200 and a 404 both remain UNKNOWN; the engine records the check, not a verdict",
         "Phase 3 scanners add per-platform interpretation"],
        ["Crash recovery", "A crash mid-run leaves running task rows; the next run reuses and overwrites them",
         "A startup reconciliation pass, deliberately out of scope here"],
        ["Connect timeout test", "A connect timeout cannot be produced reliably against a loopback socket, so that one "
                                 "case uses an injected transport raising the same typed error",
         "Covered end to end once a controllable proxy is available"],
        ["No CI pipeline", "The suite runs from the README command", "Add a pipeline when there is more than one contributor"],
    ], [34 * mm, 86 * mm, CONTENT_W - 120 * mm]))
    return out


def section12():
    out = [H1(12, "Reproducing every number")]
    out.append(P("From the root of the snapshot, with the pinned virtual environment:"))
    out.append(CODE('''# the whole suite
./.venv/bin/python -m pytest -q

# the engine tests, one line each
./.venv/bin/python -m pytest tests/test_engine_network.py tests/test_engine_requests.py \\
    tests/test_engine_concurrency.py tests/test_engine_lifecycle.py -v

# the concurrency and per-host benchmarks
./.venv/bin/python scripts/engine_benchmark.py bench

# the raw SSE stream
./.venv/bin/python scripts/engine_benchmark.py sse

# the rows one run writes
./.venv/bin/python scripts/engine_benchmark.py persist

# everything above, into phase2-evidence/
./scripts/capture_evidence_13.sh'''))
    out.append(P("Git history of this phase:", "small"))
    log = [line for line in read("12_git_log.txt").splitlines() if re.match(r"^[0-9a-f]{7} ", line)]
    out.append(CODE("\n".join(log[:6])))
    out.append(P(
        "The evidence files were captured after the code commit and before the bookkeeping commit that adds "
        "them, so that last commit cannot appear in its own git log. The snapshot's HEAD is one commit later "
        "than the newest entry above.", "small"))
    return out


def appendices():
    out = [PageBreak(), H1("A", "Benchmark output, verbatim")]
    out.append(CODE(wrap(read("03_benchmark.txt"))))
    out.append(SP(4))
    out.append(H1("B", "Settings the engine consumes"))
    out.append(CODE(wrap(read("08_settings.txt"))))
    out.append(SP(4))
    out.append(H1("C", "Migration evidence"))
    out.append(CODE(wrap(read("09_migration.txt"))))
    out.append(SP(4))
    out.append(H1("D", "Repository hygiene"))
    out.append(CODE(wrap(read("11_repo_hygiene.txt"))))
    return out


def main() -> None:
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    doc = BaseDocTemplate(
        OUT, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=19 * mm, bottomMargin=18 * mm,
        title="TRACE OSINT - Phase 2 Report: Asynchronous Investigation Engine",
        author="TRACE OSINT implementation team",
        subject="Phase 2: engine architecture, concurrency, SSRF defence, retries, lifecycle, progress and tests",
        creator="ReportLab",
    )
    frame = Frame(MARGIN, 18 * mm, PAGE_W - 2 * MARGIN, PAGE_H - 37 * mm, id="body",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([
        PageTemplate(id="cover", frames=[frame], onPage=cover_page),
        PageTemplate(id="main", frames=[frame], onPage=_running_header),
    ])
    story = [NextPageTemplate("main"), PageBreak()]
    for builder in (section1, section2, section3, section4, section5, section6, section7,
                    section8, section9, section10, section11, section12):
        story += builder()
    story += appendices()
    doc.build(story, canvasmaker=NumberedCanvas)
    print("wrote", OUT, os.path.getsize(OUT), "bytes")


if __name__ == "__main__":
    main()
