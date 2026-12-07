"""False-positive resistance as a property test (Phase 3.1.3).

Phase 3.0 acceptance criterion 2: a property test over (shape, status) shows
that only the two documented signals can produce ``FOUND`` or ``NOT_FOUND``.

The project has no property-testing dependency, so the generator here is a
seeded one built on the standard library. It is still a property test: the same
invariants are asserted for every generated case instead of for a handful of
hand-picked ones, the seed is fixed so a failure is reproducible, and the
generator deliberately produces malformed bodies - wrong types, missing fields,
nested junk, records naming someone else - because those are the inputs that
would turn a plausible-looking body into a false positive.

The four invariants:

1. A body that never mentions the handle cannot produce ``FOUND``.
2. The documented existing-record shape always produces ``FOUND``. A tightened
   interpreter must not start missing real accounts.
3. ``NOT_FOUND`` is only reachable from a documented absence signal: a ``404``,
   an empty list, a null record, or a platform status code that says "no such
   account".
4. Every outcome is one of the five states, carries a sentence, and names its
   error class when it is not definitive.
"""

from __future__ import annotations

import json
import random
from typing import Any

import pytest

from app.collectors import PLATFORMS
from app.collectors.detection import ERROR_CLASSES
from app.collectors.models import Platform
from app.core.states import FindingState
from tests.collectors_shared import (
    BODY_MARKER,
    BODY_PLATFORMS,
    CONFIRM_ONLY_PLATFORMS,
    MARKER_PLATFORMS,
    STATUS_PLATFORMS,
    WORD_PLATFORMS,
    collector,
    json_response,
    response,
)

SEED = 20261205
HANDLE = "alice"
OTHER = "bob"
STATUSES = [200, 200, 200, 200, 404, 403, 429, 500, 503, 302, 418]
JUNK_KEYS = [
    "login",
    "username",
    "name",
    "id",
    "data",
    "them",
    "basics",
    "status",
    "code",
    "message",
    "error",
    "items",
    "user",
]


# --------------------------------------------------------------- generators


def _is_position(key: Any) -> bool:
    """Whether a documented path segment names a list position."""
    return isinstance(key, str) and key.isdigit()


def nested_record(platform: Platform, handle: str) -> Any:
    """A record naming ``handle`` at the platform's documented identifier path.

    A segment that is a number is a position in a list, as the platform's own
    documentation writes it, so the fixture has to carry the same list.
    """
    node: Any = {platform.identifier_field or "": handle}
    for key in reversed(platform.identifier_path):
        if _is_position(key):
            node = [None for _ in range(int(key))] + [node]
        else:
            node = {key: node}
    return node


def at(payload: Any, path: tuple[str, ...]) -> Any:
    """The value at a documented path, or ``MISSING`` when the path is not there."""
    node = payload
    for key in path:
        if isinstance(node, dict):
            if key not in node:
                return MISSING
            node = node[key]
            continue
        if isinstance(node, list) and _is_position(key):
            if int(key) >= len(node):
                return MISSING
            node = node[int(key)]
            continue
        return MISSING
    return node


def put(payload: Any, path: tuple[str, ...], value: Any) -> Any:
    """Set a documented path, creating the containers the path names."""
    node = payload
    for index, key in enumerate(path):
        last = index == len(path) - 1
        if last:
            if isinstance(node, list) and _is_position(key):
                node[int(key)] = value
            elif isinstance(node, dict):
                node[key] = value
            return payload
        following = path[index + 1]
        if isinstance(node, list) and _is_position(key):
            node = node[int(key)]
        elif isinstance(node, dict):
            node = node.setdefault(key, [] if _is_position(following) else {})
    return payload


MISSING = object()


def existing_payload(platform: Platform, handle: str = HANDLE) -> Any:
    """The documented shape for an account that exists."""
    record = nested_record(platform, handle)
    if platform.detection == "json_array":
        records: Any = [record]
        for key in reversed(platform.record_wrapper):
            records = {key: records}
        return records
    if platform.record_wrapper:
        wrapped: Any = [record]
        for key in reversed(platform.record_wrapper):
            wrapped = {key: wrapped}
        if platform.status_path:
            wrapped["status"] = {"code": 0}
        return wrapped
    return record


def absence_payload(platform: Platform) -> Any:
    """The documented shape for a 200 answer that means "no such account"."""
    if platform.detection == "json_array":
        empty: Any = []
        for key in reversed(platform.record_wrapper):
            empty = {key: empty}
        return empty
    if platform.detection == "json_absent_marker":
        return put(nested_record(platform, HANDLE), platform.absent_marker_path, "")
    if platform.detection == "json_null_field":
        if platform.absent_status_values:
            return {"status": {"code": platform.absent_status_values[0]}}
        return None
    return None


def is_documented_absence(platform: Platform, status: int, payload: Any) -> bool:
    """Whether ``(status, payload)`` is a signal the platform documents."""
    if status == 404:
        return True
    if status != 200:
        return False
    if platform.detection == "json_array":
        records = at(payload, platform.record_wrapper) if platform.record_wrapper else payload
        return records == []
    if platform.detection == "json_absent_marker":
        return at(payload, platform.absent_marker_path) is not MISSING
    if platform.detection == "json_null_field":
        if payload is None:
            return True
        if not isinstance(payload, dict):
            return False
        if platform.status_path:
            node: Any = payload
            for key in platform.status_path:
                if not isinstance(node, dict) or key not in node:
                    node = None
                    break
                node = node[key]
            if isinstance(node, int) and node in platform.absent_status_values:
                return True
        if platform.record_wrapper:
            node = payload
            for key in platform.record_wrapper:
                if not isinstance(node, dict) or key not in node:
                    return False
                node = node[key]
            return node is None or node == []
        return False
    return False


def junk(rng: random.Random, depth: int = 0) -> Any:
    """A random JSON value, biased towards the field names platforms use."""
    roll = rng.random()
    if depth >= 3 or roll < 0.35:
        return rng.choice(
            [None, True, False, 0, 1, -1, 3.5, "", "x", HANDLE, HANDLE.upper(), OTHER, [], {}]
        )
    if roll < 0.65:
        return [junk(rng, depth + 1) for _ in range(rng.randint(0, 3))]
    return {rng.choice(JUNK_KEYS): junk(rng, depth + 1) for _ in range(rng.randint(0, 4))}


def generate(platform: Platform, rng: random.Random, rounds: int = 40) -> list[tuple[str, int, Any]]:
    """A tagged list of ``(tag, status, payload)`` cases for one platform."""
    cases: list[tuple[str, int, Any]] = [
        ("existing", 200, existing_payload(platform)),
        ("existing", 200, existing_payload(platform, HANDLE.upper())),
        ("renamed", 200, existing_payload(platform, OTHER)),
        ("absence", 404, None),
        ("absence", 200, absence_payload(platform)),
    ]
    for _ in range(rounds):
        status = rng.choice(STATUSES)
        tag = rng.choice(["junk", "junk", "junk", "renamed", "absence"])
        if tag == "renamed":
            payload: Any = existing_payload(platform, OTHER)
        elif tag == "absence":
            payload = absence_payload(platform)
            status = 200
        else:
            payload = junk(rng)
        cases.append((tag, status, payload))
    return cases


#: The body-shape generator covers every platform that reads a response body. A
#: status-only platform is generated over statuses instead (``STATUS_CASES`` below),
#: because feeding it a body would test nothing: the body is not read.
CASES = [
    (platform, tag, status, payload)
    for platform in BODY_PLATFORMS
    for tag, status, payload in generate(platform, random.Random(f"{SEED}-{platform.name}"))
]


# --------------------------------------------------------------- properties


@pytest.mark.parametrize(
    ("platform", "tag", "status", "payload"),
    CASES,
    ids=[f"{platform.name}-{tag}-{index}" for index, (platform, tag, _, _) in enumerate(CASES)],
)
def test_detection_properties(platform: Platform, tag: str, status: int, payload: Any) -> None:
    """Every generated case satisfies the four invariants."""
    canned = response(status=status) if payload is None else json_response(payload, status=status)
    detection = collector(platform.name).interpret(HANDLE, canned)
    serialised = json.dumps(payload, default=str).casefold() if payload is not None else ""

    # 1. a body that never mentions the handle cannot be a hit
    if HANDLE.casefold() not in serialised:
        assert detection.state is not FindingState.FOUND, detection.evidence

    # 2. the documented existing shape is always found
    if tag == "existing" and status == 200:
        assert detection.state is FindingState.FOUND, detection.evidence

    # 3. an absence only comes from a documented absence signal
    if detection.state is FindingState.NOT_FOUND:
        assert is_documented_absence(platform, status, payload), (
            f"{platform.name} reported an absence for a shape that is not a documented "
            f"absence signal: {detection.evidence}"
        )

    # 3b. a record naming someone else leaves no text behind
    if tag == "renamed":
        assert OTHER not in detection.evidence
        assert OTHER not in json.dumps(detection.detail, default=str)
        if status == 200:
            # A 200 that names a different account is the comparison case; any
            # other status is a failure to check, which never compares anything.
            assert detection.detail.get("identifier_matched") is False

    # 4. the outcome is well formed
    assert isinstance(detection.state, FindingState)
    assert detection.evidence.strip()
    assert "\n" not in detection.evidence
    assert BODY_MARKER not in detection.evidence
    if not detection.is_definitive:
        assert detection.detail["error_class"] in ERROR_CLASSES
        assert detection.confidence is None
    else:
        assert detection.confidence is not None

    # determinism: the same response always produces the same finding
    again = collector(platform.name).interpret(HANDLE, canned)
    assert again.state is detection.state
    assert again.evidence == detection.evidence
    assert dict(again.detail) == dict(detection.detail)


def test_the_generator_produces_every_outcome() -> None:
    """The property run is not vacuous: all five states are exercised."""
    seen: dict[FindingState, int] = {}
    for platform, _tag, status, payload in CASES:
        canned = response(status=status) if payload is None else json_response(payload, status=status)
        detection = collector(platform.name).interpret(HANDLE, canned)
        seen[detection.state] = seen.get(detection.state, 0) + 1
    assert set(seen) == set(FindingState), seen
    assert seen[FindingState.FOUND] >= len(BODY_PLATFORMS)
    assert seen[FindingState.NOT_FOUND] >= len(BODY_PLATFORMS)


def test_the_generator_covers_every_platform_and_the_ten_situations() -> None:
    """Every catalog platform contributes cases, and the run is a real sample.

    The two generators are complementary by construction: the body shapes cover every
    platform that reads a body, the status shape covers every platform that does not,
    and together they cover the catalog. A platform added in either shape lands in one
    of them without anyone editing this test.
    """
    body_names = {platform.name for platform, _, _, _ in CASES}
    status_names = {platform.name for platform, _, _ in STATUS_CASES}
    assert body_names == {platform.name for platform in BODY_PLATFORMS}
    assert status_names == {platform.name for platform in STATUS_PLATFORMS}
    # The three shapes added in this release read neither a record nor the status: a
    # status word, a page marker, and a status that can only confirm. Each has its own
    # generated and hand-pinned cases (test_new_detection_shapes.py), so what this test
    # keeps is the census: every catalog platform is covered by exactly one family.
    families = [
        body_names,
        status_names,
        {platform.name for platform in WORD_PLATFORMS},
        {platform.name for platform in MARKER_PLATFORMS},
        {platform.name for platform in CONFIRM_ONLY_PLATFORMS},
    ]
    assert set().union(*families) == {platform.name for platform in PLATFORMS}
    assert sum(len(family) for family in families) == len(set().union(*families))
    assert len(CASES) >= 200


def test_no_generated_case_ever_hits_without_the_handle() -> None:
    """The strongest single claim, stated on its own: no handle, no hit."""
    for platform in BODY_PLATFORMS:
        rng = random.Random(f"no-hit-{platform.name}")
        for _ in range(200):
            payload = junk(rng)
            if HANDLE.casefold() in json.dumps(payload, default=str).casefold():
                continue
            detection = collector(platform.name).interpret(HANDLE, json_response(payload))
            assert detection.state is not FindingState.FOUND, (
                f"{platform.name} reported a hit for a body that never mentions {HANDLE}: "
                f"{detection.evidence}"
            )


# ------------------------------------------------- the status-only shape


#: Bodies a status-only platform may be served with. None of them is read for
#: content, so the same status has to produce the same answer whatever they hold.
STATUS_BODIES = [
    b"",
    b"<html>a profile page for alice</html>",
    b'{"login": "alice", "id": 1}',
    b"<html><title>Just a moment...</title>checking your browser</html>",
    b"<html>404 - not found</html>",
    b"zzmarker9f3a",
]


def _status_cases() -> list[tuple[Platform, int, bytes]]:
    """Every status a status-only platform can be served, with every body shape."""
    cases = []
    for platform in STATUS_PLATFORMS:
        for status in STATUSES:
            for body in STATUS_BODIES:
                cases.append((platform, status, body))
    return cases


STATUS_CASES = _status_cases()


@pytest.mark.parametrize(
    ("platform", "status", "body"),
    STATUS_CASES,
    ids=[
        f"{platform.name}-{status}-{index}"
        for index, (platform, status, _) in enumerate(STATUS_CASES)
    ],
)
def test_status_only_properties(platform: Platform, status: int, body: bytes) -> None:
    """A status-only platform answers from the status and from nothing else.

    The four invariants of the body shapes, restated for this shape:

    1. a success status on the profile address is a hit - the body, which may name
       the handle or say "not found", cannot change that;
    2. a status the platform's capture declares absent is a verified negative, and
       no other status can produce one;
    3. a challenge page or a redirect away is neither: the status is not the
       platform's answer about the account;
    4. every non-definitive outcome names a class from the closed vocabulary.
    """
    url = platform.api_template.replace("{value}", HANDLE)
    # The address the request was made with, recorded the way the transport records it:
    # the status shape refuses a 200 that landed somewhere other than the address asked,
    # and for TikTok the address asked is the oembed endpoint, not the profile page.
    canned = response(status=status, body=body, url=url, requested_url=url)
    detection = collector(platform.name).interpret(HANDLE, canned)

    lowered = body.lower()
    challenge = b"just a moment" in lowered or b"checking your browser" in lowered

    if status == 200 and not challenge:
        assert detection.state is FindingState.FOUND, detection.evidence
        assert detection.verification.value == "verified"
    elif status == 200 and challenge:
        assert detection.state is FindingState.UNKNOWN
        assert detection.detail["error_class"] == "status_challenge"
    elif status in platform.absent_http_statuses:
        assert detection.state is FindingState.NOT_FOUND, detection.evidence
        assert platform.status_discriminator_capture in detection.evidence
    else:
        assert detection.state is not FindingState.FOUND
        assert detection.state is not FindingState.NOT_FOUND

    # the body is never read for content: no fixture string reaches the finding
    assert BODY_MARKER not in detection.evidence
    assert BODY_MARKER not in json.dumps(detection.detail, default=str)

    # and the same answer twice
    again = collector(platform.name).interpret(HANDLE, canned)
    assert again.state is detection.state
    assert again.evidence == detection.evidence

    if not detection.is_definitive:
        assert detection.detail["error_class"] in ERROR_CLASSES
        assert detection.confidence is None
    else:
        assert detection.confidence is not None


def test_the_status_shape_is_generated_for_every_platform_that_uses_it() -> None:
    """A status-only platform with no generated case would be an untested shape."""
    assert {platform.name for platform, _, _ in STATUS_CASES} == {
        platform.name for platform in STATUS_PLATFORMS
    }
    assert STATUS_PLATFORMS, "no platform declares the status-only shape"
