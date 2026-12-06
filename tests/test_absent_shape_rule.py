"""The absent-shape rule is structural (Phase 3.2.3).

Phase 3.2.1 required a content type, a key and a wording before a 404 could
become a verified absence. The review found that the rule was textual rather
than structural, and reproduced five bypasses:

* the wording pattern was ``re.search``ed over the whole body, so a gateway body
  that said "not found" anywhere satisfied it;
* only the presence of the declared keys was tested, not the key set, so a
  backend error body with one overlapping key passed;
* the non-JSON branch accepted the pattern with no key requirement at all, so an
  HTML block page served with a lying ``application/json`` header passed;
* the content type was a substring test, so ``text/html; application/json``
  passed;
* ``Retry-After`` was read with ``str.isdigit``, which is true for ``"²"`` and
  for Arabic-Indic digits, and ``int`` then raised out of the interpreter.

Every one of those is a test here, written with the platform's own vocabulary -
the words a real gateway, proxy or backend error uses - rather than with a
convenient string that happens to avoid them.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.collectors import PLATFORMS
from app.collectors.detection import _json_leaves
from app.core.states import FindingState, VerificationStatus
from tests.capture_fixtures import observed, observed_body
from tests.collectors_shared import collector, response

#: Platforms whose 404 absence shape was captured and is declared in the catalog.
DOCUMENTED = tuple(
    platform
    for platform in PLATFORMS
    if platform.absent_content_types and platform.absent_body_fields
)
DOCUMENTED_NAMES = tuple(platform.name for platform in DOCUMENTED)
DOCUMENTED_BY_NAME = {platform.name: platform for platform in PLATFORMS}


def recorded_payload(name: str) -> dict[str, Any]:
    return json.loads(observed_body(name, "absent"))


def recorded_media_type(name: str) -> str:
    headers = observed(name, "absent").headers
    content_type = ""
    for key, value in headers.items():
        if str(key).casefold() == "content-type":
            content_type = str(value)
    return content_type.split(";", 1)[0].strip().casefold()


def as_404(name: str, payload: Any, *, content_type: str | None = None) -> Any:
    """The recorded body of a platform, altered, served as that platform's 404."""
    return response(
        status=404,
        body=json.dumps(payload).encode("utf-8"),
        headers={"content-type": content_type or recorded_media_type(name)},
    )


def set_path(payload: dict[str, Any], path: str, value: Any) -> dict[str, Any]:
    """Return a copy of the payload with one dotted path replaced."""
    parts = path.split(".")
    target: Any = payload
    for part in parts[:-1]:
        target = target[part]
    target[parts[-1]] = value
    return payload


def test_the_declaration_is_the_capture() -> None:
    """The declared leaf paths are exactly the captured body's leaf paths."""
    for platform in DOCUMENTED:
        captured = _json_leaves(recorded_payload(platform.name))
        declared = dict(platform.absent_body_fields)
        assert set(declared) == set(captured), platform.name


# --------------------------------------------------------------- the bypasses


@pytest.mark.parametrize("name", DOCUMENTED_NAMES)
def test_the_platform_wording_inside_a_longer_string_is_not_an_absence(name: str) -> None:
    """A pattern is fullmatched against the value, never searched inside it.

    This is the bypass the review reproduced: ``"Repository access blocked,
    resource not found"`` on github was a verified absence at 0.9.
    """
    payload = recorded_payload(name)
    first_path = next(iter(dict(DOCUMENTED_BY_NAME[name].absent_body_fields)))
    value = first_path.split(".")
    node: Any = payload
    for part in value:
        node = node[part]
    set_path(payload, first_path, f"{node} - blocked by proxy")

    detection = collector(name).interpret("alice", as_404(name, payload))

    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "absent_shape_unverified"


@pytest.mark.parametrize("name", DOCUMENTED_NAMES)
def test_an_extra_key_is_a_different_shape(name: str) -> None:
    """The key set must equal the captured set; a different shape is not an absence."""
    payload = recorded_payload(name)
    payload["detail"] = "backend not found"
    if "detail" in dict(DOCUMENTED_BY_NAME[name].absent_body_fields):
        payload["detail_extra"] = "backend not found"

    detection = collector(name).interpret("alice", as_404(name, payload))

    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "absent_shape_unverified"


@pytest.mark.parametrize("name", DOCUMENTED_NAMES)
def test_a_json_body_that_does_not_parse_is_not_an_absence(name: str) -> None:
    """No text fallback: an HTML block page with a JSON header is not the shape."""
    result = response(
        status=404,
        body=b"<html><body><h1>404 not found - blocked by proxy</h1></body></html>",
        headers={"content-type": recorded_media_type(name)},
    )

    detection = collector(name).interpret("alice", result)

    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "absent_shape_unverified"


@pytest.mark.parametrize("name", DOCUMENTED_NAMES)
def test_a_mixed_content_type_is_not_the_platforms_media_type(name: str) -> None:
    """``text/html; application/json`` is a text/html response, not a JSON one."""
    result = as_404(name, recorded_payload(name), content_type="text/html; application/json")

    detection = collector(name).interpret("alice", result)

    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "absent_shape_unverified"
    assert detection.detail["content_type"] == "text/html"


@pytest.mark.parametrize("name", DOCUMENTED_NAMES)
def test_a_content_type_that_merely_contains_the_media_type_is_not_an_absence(name: str) -> None:
    result = as_404(name, recorded_payload(name), content_type="application/jsonx")

    detection = collector(name).interpret("alice", result)

    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "absent_shape_unverified"


GATEWAY_BODIES: dict[str, list[dict[str, Any]]] = {
    "huggingface": [
        # The route 404 under the same prefix, in the platform's own words, and the
        # platform's bogus-route answer: both carry an "error" key and neither is the
        # absent shape, so neither is an absence.
        {"error": "Sorry, we can't find the page you are looking for."},
        {"error": "Invalid username or password."},
    ],
    # A gateway that answers 404 with its own body, in the platform's vocabulary.
    "dockerhub": [
        {"message": "User not found"},
        {"errinfo": {"username": "zzqtraceprobe9f3k2"}, "message": "User not found", "error": "gateway"},
    ],
    "devto": [
        {"status": 502, "detail": "backend not found"},
        {"error": "not found", "status": 404, "path": "/api/users/by_username"},
        {"error": "not found", "status": 500},
    ],
    "lichess": [
        {"error": "Not found", "path": "/api/user/zzqtraceprobe9f3k2"},
        {"error": "User not found"},
    ],
    "mastodon": [
        {"error": "Record not found", "path": "/api/v1/accounts/lookup"},
        {"error": "User record not found"},
    ],
    "codeberg": [
        {"message": "user redirect does not exist [name: zzq-trace-probe-9f3k2]"},
        {"message": "user redirect does not exist [name: zzq-trace-probe-9f3k2]", "url": "https://codeberg.org/api/v1/users"},
    ],
    "gitea": [
        {"message": "user not found"},
        {"message": "user not found", "url": "https://gitea.com/api/v1/users"},
    ],
    "chesscom": [
        {"code": 0, "message": 'User "zzqtraceprobe9f3k2" was not found.'},
        {"code": 1, "message": 'User "zzqtraceprobe9f3k2" not found.'},
    ],
    "mixcloud": [
        {"error": {"type": "ResourceNotFoundException", "message": "User does not exist"}},
        {"error": {"type": "ResourceNotFoundException", "message": "User does not exist.", "code": "gateway"}},
    ],
}


@pytest.mark.parametrize(
    ("name", "payload"),
    [
        (name, payload)
        for name, bodies in GATEWAY_BODIES.items()
        for payload in bodies
    ],
    ids=[
        f"{name}-{index}"
        for name, bodies in GATEWAY_BODIES.items()
        for index in range(len(bodies))
    ],
)
def test_a_gateway_not_found_body_is_not_an_absence(name: str, payload: dict[str, Any]) -> None:
    """A 404 with the platform's words but not its shape stays UNKNOWN."""
    detection = collector(name).interpret("alice", as_404(name, payload))

    assert detection.state is FindingState.UNKNOWN
    assert detection.verification is VerificationStatus.INCONCLUSIVE
    assert detection.confidence is None
    assert detection.detail["error_class"] == "absent_shape_unverified"


def test_every_platform_with_a_declared_shape_has_gateway_bodies_here() -> None:
    """A documented platform with no bypass fixture would be an untested rule."""
    assert set(GATEWAY_BODIES) == set(DOCUMENTED_NAMES)


def test_github_is_the_one_platform_whose_status_is_the_signal() -> None:
    """The exception, pinned where the rule it excepts is pinned.

    GitHub used to be a documented 404 body shape, and its gateway bodies were above.
    It is now status-only: a 404 from it is a verified absence because its definition
    records the capture showing that status telling an existing account from a missing
    one. The rule is not loosened for anyone else - the captures that produced it
    (bitbucket, hackerone and the lemmy probe each answered 404 for a handle that
    exists) are still why every other platform needs a body shape.
    """
    github = DOCUMENTED_BY_NAME["github"]
    assert github.detection == "html_status"
    assert github.status_discriminator_capture
    assert github.absent_body_fields == ()
    assert github.absent_content_types == ()
    # The gateway body it used to be tested with is still a 404, and it is now read as
    # an absence - by the status, with the capture quoted, not by the body.
    detection = collector("github").interpret("alice", as_404("github", {"message": "Not Found"}))
    assert detection.state is FindingState.NOT_FOUND
    assert detection.detail["absence"] == "status_discriminator"
    assert github.status_discriminator_capture in detection.evidence
    # And the probes that show a 404 is not a signal on their platforms are still on
    # record: each of these answered 404 for a handle that exists.
    for name in ("bitbucket", "hackerone", "lemmy"):
        probe = observed(name, "existing")
        assert probe.status == 404, name


# ------------------------------------------------------------------- reddit


def test_reddit_declares_no_absent_shape() -> None:
    """Reddit's probe was a 403 with an HTML body: the shape was never observed."""
    reddit = DOCUMENTED_BY_NAME.get("reddit")
    assert reddit is not None
    assert reddit.absent_content_types == ()
    assert reddit.absent_body_fields == ()


def test_a_404_in_the_shape_reddit_used_to_declare_is_unknown() -> None:
    """The guessed shape is gone, so even a body that matched it proves nothing."""
    guessed = {"message": "not found", "reason": "banned", "error": 404}
    detection = collector("reddit").interpret(
        "alice", as_404("reddit", guessed, content_type="application/json")
    )

    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "absent_shape_unverified"


# --------------------------------------------------------------- Retry-After


@pytest.mark.parametrize("value", ["²", "٤٥", "𝟒𝟓", "1e3", "12.5", "abc", "-5", "9999999", " ² "])
def test_a_retry_after_that_is_not_ascii_digits_is_unreadable(value: str) -> None:
    """``str.isdigit`` is true for these; ``int`` raises. Neither may reach a finding."""
    detection = collector("github").interpret(
        "alice", response(status=429, headers={"retry-after": value})
    )

    assert detection.state is FindingState.RATE_LIMITED
    assert detection.verification is VerificationStatus.INCONCLUSIVE
    assert detection.detail["retry_after"] == "unreadable"
    assert "retry_after_seconds" not in detection.detail
    assert value.strip() not in detection.evidence
    assert value.strip() not in json.dumps(detection.detail)


@pytest.mark.parametrize(("value", "seconds"), [("0", 0), ("120", 120), ("86400", 86400)])
def test_a_plain_ascii_retry_after_is_read(value: str, seconds: int) -> None:
    detection = collector("github").interpret(
        "alice", response(status=429, headers={"retry-after": value})
    )

    assert detection.state is FindingState.RATE_LIMITED
    assert detection.detail["retry_after_seconds"] == seconds

