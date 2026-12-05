"""Fixtures built from the recorded captures, not from imagination.

Phase 3.2 shipped hand-written JSON for the new platforms: plausible, but tied to
nothing that was actually observed. This module closes that gap. It reads the
capture files under ``phase3-evidence/`` and hands a test the exact status,
headers and body a platform really returned, so a detector change is measured
against the platform's own answer rather than against a fixture someone wrote to
match the detector.

The bodies are the capture's own snippets. A snippet is truncated at the capture
size limit, so a long existing-record body may not parse as JSON; tests that need
a whole record build one from ``CONFIRMED_RECORDS`` instead. Absent-account
bodies are short and complete, which is exactly the case that matters here.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.engine.models import FetchResult

EVIDENCE_DIR = Path(__file__).resolve().parents[1] / "phase3-evidence"


def _load_rows() -> dict[tuple[str, str], dict[str, Any]]:
    """Every (platform, kind) probe recorded under phase3-evidence, newest wins."""
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    paths = sorted(EVIDENCE_DIR.glob("platform-probes*.json")) + sorted(
        EVIDENCE_DIR.glob("platform-candidates*.json")
    )
    for path in paths:
        data = json.loads(path.read_text())
        for row in data.get("results", []):
            platform = row.get("platform")
            kind = row.get("kind")
            if platform and kind:
                rows[(platform, kind)] = row
    return rows


#: ``(platform, kind) -> the recorded probe``, where kind is "existing" or "absent".
OBSERVED: dict[tuple[str, str], dict[str, Any]] = _load_rows()


def has(platform: str, kind: str) -> bool:
    """Whether the captures hold this probe."""
    return (platform, kind) in OBSERVED


def observed(platform: str, kind: str) -> FetchResult:
    """The recorded response for one probe, as the collector would have seen it."""
    try:
        row = OBSERVED[(platform, kind)]
    except KeyError:  # pragma: no cover - a missing row is a test bug, not a runtime path
        raise KeyError(
            f"no recorded {kind} probe for '{platform}'; capture it before relying on it"
        ) from None
    body = (row.get("body_snippet") or "").encode("utf-8")
    return FetchResult(
        url=row.get("url") or row.get("final_url") or "",
        status=row.get("status"),
        body=body,
        headers=dict(row.get("headers") or {}),
        attempts=1,
        elapsed_seconds=0.01,
        error=None,
        error_type=None,
    )


def observed_body(platform: str, kind: str) -> str:
    """The recorded body text of one probe, undecoded."""
    return (OBSERVED[(platform, kind)].get("body_snippet") or "")


def platforms_with(kind: str) -> tuple[str, ...]:
    """Every platform that has this probe recorded."""
    return tuple(sorted(platform for platform, probe_kind in OBSERVED if probe_kind == kind))
