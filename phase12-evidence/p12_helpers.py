"""Helpers shared by the Phase 1.2 report sections."""

from __future__ import annotations

import json
from pathlib import Path

EVID = Path(__file__).resolve().parent


def read(name: str, limit: int | None = None) -> str:
    """Read one evidence file, optionally truncated."""
    try:
        text = (EVID / name).read_text(encoding="utf-8")
    except OSError:
        return f"(evidence file {name} missing)"
    if limit is not None and len(text) > limit:
        return text[:limit].rstrip() + "\n... (truncated, full file in phase12-evidence/)"
    return text


def wrap(text: str, width: int = 110) -> str:
    """Wrap long lines for Preformatted, which never wraps by itself.

    A break is taken at the last space that leaves the line mostly full, so
    identifiers are not split mid-token; a line with no usable space is broken
    hard and its continuation is indented.
    """
    lines: list[str] = []
    for line in text.splitlines():
        while len(line) > width:
            cut = line.rfind(" ", 0, width + 1)
            if cut >= width * 3 // 5:
                lines.append(line[:cut].rstrip())
                line = "    " + line[cut:].lstrip()
            else:
                lines.append(line[:width])
                line = "    " + line[width:]
        lines.append(line)
    return "\n".join(lines)


def http(name: str) -> str:
    """Read a captured HTTP exchange and pretty-print a JSON body."""
    text = read(name)
    if text.startswith("(evidence file"):
        return text
    head, separator, body = text.partition("\n\n")
    if not separator:
        return wrap(text)
    try:
        parsed = json.loads(body.strip())
    except ValueError:
        return wrap(text)
    return head + "\n\n" + json.dumps(parsed, indent=2, ensure_ascii=False)


def pytest_summary(name: str = "01_pytest_full.txt") -> str:
    """The last result line of a pytest capture, e.g. '59 passed, 1 warning in 6.14s'."""
    for line in reversed([ln.strip() for ln in read(name).splitlines() if ln.strip()]):
        if " passed" in line or " failed" in line:
            return line.lstrip("= ")
    return "(no pytest summary found)"


def pytest_warning() -> str:
    """The warning text pytest reported, as one line."""
    for line in read("01_pytest_full.txt").splitlines():
        if "DeprecationWarning" in line:
            return line.strip()
    return "(no warning recorded)"


def git_head() -> tuple[str, str]:
    """Newest commit hash and subject from the captured git log."""
    lines = [ln for ln in read("17_git_log.txt").splitlines() if ln.strip()]
    if not lines:
        return ("(unknown)", "")
    parts = lines[0].split(maxsplit=1)
    return (parts[0], parts[1] if len(parts) > 1 else "")


def tracked_count() -> int:
    """Number of tracked files in the captured listing."""
    return len([ln for ln in read("18_tracked_files.txt").splitlines() if ln.strip()])


def shorten_alembic(text: str) -> str:
    """Drop the repeated Alembic logger prefix so log lines fit the page.

    Only the logger name is removed; the message text, order and every other
    character are unchanged. The verbatim capture is in phase12-evidence/.
    """
    return text.replace("INFO  [alembic.runtime.migration] ", "INFO ")


def graph_only(text: str) -> str:
    """Keep the import graph but drop the modules with no internal imports."""
    lines = text.splitlines()
    kept: list[str] = []
    skip_next = False
    for line in lines:
        if skip_next and line.strip() == "-> (no internal imports)":
            skip_next = False
            continue
        skip_next = False
        if line and not line.startswith(" ") and not line.startswith("$"):
            skip_next = True
        kept.append(line)
    return "\n".join(kept)
