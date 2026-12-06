"""Builders shared by the collector test modules added in Phase 3.1.

Nothing here reaches the network: every response is built by hand from the
shape the platform documents, so a test can assert the exact detection a real
response would produce without depending on a third party staying online.
"""

from __future__ import annotations

import json
from typing import Any, Mapping

from app.collectors import PLATFORMS, CollectorRegistry, UsernameCollector
from app.engine.models import FetchResult

#: A token planted in every string value of a fixture body. No evidence text may
#: ever contain it: the rule under test is that response body content is never
#: copied into a finding.
BODY_MARKER = "zzmarker9f3a"


def response(
    status: int | None = 200,
    body: bytes = b"",
    headers: Mapping[str, str] | None = None,
    *,
    error: str | None = None,
    error_type: str | None = None,
    attempts: int = 1,
    url: str = "https://example.test/check",
) -> FetchResult:
    """One canned HTTP outcome."""
    return FetchResult(
        url=url,
        status=status,
        body=body,
        headers=dict(headers or {}),
        attempts=attempts,
        elapsed_seconds=0.01,
        error=error,
        error_type=error_type,
    )


def json_response(
    payload: Any, status: int = 200, headers: Mapping[str, str] | None = None
) -> FetchResult:
    """A canned JSON response."""
    return response(status=status, body=json.dumps(payload).encode("utf-8"), headers=headers)


def collector(name: str) -> UsernameCollector:
    """The collector for a catalog platform."""
    return CollectorRegistry.default().require(name)


def marked(value: str) -> str:
    """A fixture string carrying the body marker."""
    return f"{value} {BODY_MARKER}"


def mark_every_string(payload: Any) -> Any:
    """Return ``payload`` with the body marker appended to every string value.

    Used to prove that no part of a response body - however it is shaped - can
    reach an evidence string.
    """
    if isinstance(payload, str):
        return marked(payload)
    if isinstance(payload, list):
        return [mark_every_string(item) for item in payload]
    if isinstance(payload, dict):
        return {key: mark_every_string(value) for key, value in payload.items()}
    return payload


#: Platforms whose definition records a capture showing the platform's own status code
#: telling an existing account from a missing one (``html_status``). A bare status is a
#: negative signal on these and on no others, so every rule about a status-only shape is
#: asserted here and every rule about a response body is asserted on the rest. Both
#: tuples come from the catalog, so a platform changing shape moves itself between them
#: instead of leaving a test behind that silently stops covering it.
STATUS_PLATFORMS = tuple(
    platform for platform in PLATFORMS if platform.detection == "html_status"
)
BODY_PLATFORMS = tuple(
    platform for platform in PLATFORMS if platform.detection != "html_status"
)
