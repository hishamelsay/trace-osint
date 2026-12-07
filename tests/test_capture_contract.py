"""The capture is the contract: catalog rows, 404 discipline, and no body text.

Phase 3.2 claimed that no catalog entry exists without a capture row, and nothing
tested it. Phase 3.2.1 also changed what a 404 means, so the same file now holds
both rules together:

* every enabled catalog entry has an existing and an absent probe recorded in
  ``phase3-evidence/``, with the statuses the platform documents;
* a 404 becomes a negative finding only when the response is the platform's own
  absent shape - the body the capture recorded - and every other 404 is UNKNOWN;
* nothing the platform wrote reaches the evidence or the structured detail.

The bodies used here come from the capture, not from a fixture written to match
the detector, so a platform that changes its answer fails a test instead of
quietly changing what a finding means.
"""

from __future__ import annotations

import json

import pytest

from app.collectors import PLATFORMS
from app.core.states import FindingState
from tests.capture_fixtures import OBSERVED, has, observed, observed_body
from tests.collectors_shared import collector, response

#: A WAF/CDN style 404: HTML, not the platform's JSON absence.
FOREIGN_404 = response(
    status=404,
    body=b"<html><body><h1>404 Not Found</h1><p>nginx upstream gone</p></body></html>",
    headers={"content-type": "text/html; charset=utf-8"},
)

#: A bot challenge served with a 404 status.
CHALLENGE_404 = response(
    status=404,
    body=(
        b"<html><head><title>Just a moment...</title></head>"
        b"<body>Checking your browser before accessing the site.</body></html>"
    ),
    headers={"content-type": "text/html; charset=utf-8"},
)

#: JSON, but not the platform's own absent body.
FOREIGN_JSON_404 = response(
    status=404,
    body=json.dumps({"detail": "no route matched"}).encode(),
    headers={"content-type": "application/json"},
)

#: The right keys, the wrong wording: a shape change rather than an absence.
REWORDED_404 = response(
    status=404,
    body=json.dumps({"message": "resource unavailable"}).encode(),
    headers={"content-type": "application/json"},
)

ENABLED = tuple(platform for platform in PLATFORMS if platform.enabled_by_default)
DOCUMENTED_404 = tuple(
    platform
    for platform in PLATFORMS
    if platform.absent_content_types and platform.enabled_by_default
)


def test_every_enabled_catalog_entry_has_a_capture_row() -> None:
    """No catalog entry without a recorded probe behind it, in both directions."""
    missing = [
        (platform.name, kind)
        for platform in ENABLED
        for kind in ("existing", "absent")
        if not has(platform.name, kind)
    ]
    assert missing == [], f"catalog entries without a capture row: {missing}"


@pytest.mark.parametrize("platform", ENABLED, ids=lambda platform: platform.name)
def test_the_existing_probe_recorded_a_record(platform) -> None:  # type: ignore[no-untyped-def]
    """The admission evidence: a handle that exists answered with a record."""
    assert OBSERVED[(platform.name, "existing")]["status"] == 200


@pytest.mark.parametrize("platform", ENABLED, ids=lambda platform: platform.name)
def test_the_absent_probe_matches_the_documented_signal(platform) -> None:  # type: ignore[no-untyped-def]
    """A 404 platform answered 404; an in-body platform answered 200 with its marker."""
    status = OBSERVED[(platform.name, "absent")]["status"]
    # A platform that reads a body either answers 404 (its absent shape is a 404 body) or
    # 200 (its absent shape is a body that says so). A status-only platform's absent
    # answer is the not-found status itself, which is what its capture recorded.
    if platform.detection == "html_status":
        # A status-only platform's absence is a status, and which one is a property of
        # the platform: YouTube's capture recorded 404, TikTok's recorded 400.
        assert status in (platform.absent_http_statuses or (404,)), platform.name
        return
    else:
        expected = 404 if platform.absent_content_types else 200
    assert status == expected


@pytest.mark.parametrize("platform", DOCUMENTED_404, ids=lambda platform: platform.name)
def test_the_recorded_absent_body_is_a_verified_absence(platform) -> None:  # type: ignore[no-untyped-def]
    """The platform's own absent response, exactly as captured, is a negative finding."""
    detection = collector(platform.name).interpret("alice", observed(platform.name, "absent"))

    assert detection.state is FindingState.NOT_FOUND
    if platform.absent_shape_shared_with_route:
        # Phase 3.2.4: the same host answers the same body for a route that does not
        # exist, so the shape cannot prove an absence. The weaker claim is recorded.
        assert detection.verification.value == "indicator"
        assert detection.confidence == 0.5
        assert detection.detail["absence"] == "documented_404_body_shared_with_route"
    else:
        assert detection.verification.value == "verified"
        assert detection.detail["absence"] == "documented_404_body"


@pytest.mark.parametrize(
    ("label", "result"),
    [
        ("html-proxy-page", FOREIGN_404),
        ("bot-challenge", CHALLENGE_404),
        ("foreign-json", FOREIGN_JSON_404),
        ("reworded-absence", REWORDED_404),
    ],
)
@pytest.mark.parametrize("platform", DOCUMENTED_404, ids=lambda platform: platform.name)
def test_a_404_that_is_not_the_platforms_shape_is_unknown(  # type: ignore[no-untyped-def]
    platform, label, result
) -> None:
    """A 404 proves nothing on its own: bitbucket, hackerone and lemmy all did it."""
    detection = collector(platform.name).interpret("alice", result)

    assert detection.state is FindingState.UNKNOWN, label
    assert detection.confidence is None
    assert detection.detail["error_class"] == "absent_shape_unverified"


@pytest.mark.parametrize("platform", DOCUMENTED_404, ids=lambda platform: platform.name)
def test_nothing_the_platform_wrote_reaches_the_finding(platform) -> None:  # type: ignore[no-untyped-def]
    """The absent body is matched, never stored."""
    detection = collector(platform.name).interpret("alice", observed(platform.name, "absent"))
    body = observed_body(platform.name, "absent")

    strings: list[str] = []
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        payload = None
    if isinstance(payload, dict):
        for value in payload.values():
            if isinstance(value, str) and len(value) >= 8:
                strings.append(value)
            elif isinstance(value, dict):
                strings.extend(
                    item for item in value.values() if isinstance(item, str) and len(item) >= 8
                )
    detail = str(detection.detail)
    for text in strings:
        assert text not in detection.evidence
        assert text not in detail


def test_the_capture_files_are_kept_apart() -> None:
    """Each capture is a new file; the diff is the evidence and needs both sides."""
    from tests.capture_fixtures import EVIDENCE_DIR

    candidates = sorted(EVIDENCE_DIR.glob("platform-candidates-*.json"))
    probes = sorted(EVIDENCE_DIR.glob("platform-probes-*.json"))
    assert candidates and probes
    assert len({path.name for path in candidates + probes}) == len(candidates + probes)
