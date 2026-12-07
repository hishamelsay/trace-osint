"""Per-platform detection accuracy (Phase 3.1.2).

Phase 3.0 acceptance criteria covered here:

* criterion 1 - each verified platform has fixtures for an existing record, a
  clean absence, a renamed record, a non-JSON ``200``, a wrong shape, ``429``,
  ``403``, ``5xx``, a transport failure and an invalid handle;
* criterion 3 - each platform's written edge-case list (see
  ``docs/collectors/EDGE_CASES.md``) is covered by a test here;
* criterion 4 - a shape change in the documented identifier field produces
  ``UNKNOWN`` plus a warning, never a silent misreading.

Every fixture is built from the shape the platform is documented to return, and
the shapes come from the live capture in ``phase3-evidence/platform-probes.json``
(2026-12-05). Nothing here reaches the network.
"""

from __future__ import annotations

import dataclasses
import logging
from contextlib import contextmanager
from typing import Any, Iterator

import pytest

from app.collectors import PLATFORMS, platform_by_name
from app.collectors.models import SUPPORTED_DETECTIONS, Platform
from app.core.states import FindingState
from tests.capture_fixtures import observed
from tests.collectors_shared import (
    RECORDLESS_DETECTIONS,
    collector,
    json_response,
    response,
)

VERIFIED = (
    "github",
    "gitlab",
    "codeberg",
    "hackernews",
    "keybase",
    "devto",
    "dockerhub",
    "mastodon",
    "chesscom",
    "lichess",
    "mixcloud",
    "gitea",
)

#: The ten situations criterion 1 requires for every verified platform:
#: ``situation -> (expected state, canned response)``.
SITUATIONS: dict[str, dict[str, tuple[FindingState, Any]]] = {
    "github": {
        # Status-only: the hit is the success status on the profile address, and the
        # absence is the not-found status its capture shows discriminating.
        "existing": (
            FindingState.FOUND,
            response(
                status=200,
                body=b"<html>a profile page</html>",
                url="https://github.com/alice",
            ),
        ),
        "absence": (FindingState.NOT_FOUND, observed("github", "absent")),
        "renamed": (FindingState.UNKNOWN, json_response({"login": "alice-renamed", "id": 1})),
        "non_json": (FindingState.UNKNOWN, response(body=b"<html><body>nope</body></html>")),
        "wrong_shape": (FindingState.UNKNOWN, json_response([{"login": "alice"}])),
        "rate_limited": (FindingState.RATE_LIMITED, response(status=429)),
        "forbidden": (FindingState.ERROR, response(status=403)),
        "server_error": (FindingState.ERROR, response(status=500)),
        "transport_failure": (
            FindingState.ERROR,
            response(status=None, error="cannot connect", error_type="ClientConnectorError"),
        ),
    },
    "gitlab": {
        "existing": (FindingState.FOUND, json_response([{"username": "alice", "id": 3}])),
        "absence": (FindingState.NOT_FOUND, json_response([])),
        "renamed": (FindingState.UNKNOWN, json_response([{"username": "alice-renamed"}])),
        "non_json": (FindingState.UNKNOWN, response(body=b"<html><body>nope</body></html>")),
        "wrong_shape": (FindingState.UNKNOWN, json_response({"username": "alice"})),
        "rate_limited": (FindingState.RATE_LIMITED, response(status=429)),
        "forbidden": (FindingState.ERROR, response(status=403)),
        "server_error": (FindingState.ERROR, response(status=502)),
        "transport_failure": (
            FindingState.ERROR,
            response(status=None, error="timeout", error_type="ServerTimeoutError"),
        ),
    },
    "codeberg": {
        "existing": (FindingState.FOUND, json_response({"login": "alice", "id": 2})),
        "absence": (FindingState.NOT_FOUND, observed("codeberg", "absent")),
        "renamed": (FindingState.UNKNOWN, json_response({"login": "alice-renamed"})),
        "non_json": (FindingState.UNKNOWN, response(body=b"<html><body>nope</body></html>")),
        "wrong_shape": (FindingState.UNKNOWN, json_response([{"login": "alice"}])),
        "rate_limited": (FindingState.RATE_LIMITED, response(status=429)),
        "forbidden": (FindingState.ERROR, response(status=403)),
        "server_error": (FindingState.ERROR, response(status=503)),
        "transport_failure": (
            FindingState.ERROR,
            response(status=None, error="reset", error_type="ClientPayloadError"),
        ),
    },
    "hackernews": {
        "existing": (FindingState.FOUND, json_response({"id": "alice", "karma": 12})),
        "absence": (FindingState.NOT_FOUND, json_response(None)),
        "renamed": (FindingState.UNKNOWN, json_response({"id": "alice-renamed"})),
        "non_json": (FindingState.UNKNOWN, response(body=b"<html><body>nope</body></html>")),
        "wrong_shape": (FindingState.UNKNOWN, json_response([{"id": "alice"}])),
        "rate_limited": (FindingState.RATE_LIMITED, response(status=429)),
        "forbidden": (FindingState.ERROR, response(status=403)),
        "server_error": (FindingState.ERROR, response(status=500)),
        "transport_failure": (
            FindingState.ERROR,
            response(status=None, error="dns", error_type="ClientConnectorDNSError"),
        ),
    },
    "keybase": {
        "existing": (
            FindingState.FOUND,
            json_response({"status": {"code": 0}, "them": [{"basics": {"username": "alice"}}]}),
        ),
        "absence": (FindingState.NOT_FOUND, json_response({"status": {"code": 205}, "them": None})),
        "renamed": (
            FindingState.UNKNOWN,
            json_response(
                {"status": {"code": 0}, "them": [{"basics": {"username": "alice-renamed"}}]}
            ),
        ),
        "non_json": (FindingState.UNKNOWN, response(body=b"<html><body>nope</body></html>")),
        "wrong_shape": (FindingState.UNKNOWN, json_response([{"basics": {"username": "alice"}}])),
        "rate_limited": (FindingState.RATE_LIMITED, response(status=429)),
        "forbidden": (FindingState.ERROR, response(status=403)),
        "server_error": (FindingState.ERROR, response(status=500)),
        "transport_failure": (
            FindingState.ERROR,
            response(status=None, error="timeout", error_type="ConnectionTimeoutError"),
        ),
    },
    "devto": {
        "existing": (FindingState.FOUND, json_response({"type_of": "user", "id": 1, "username": "alice"})),
        "absence": (FindingState.NOT_FOUND, observed("devto", "absent")),
        "renamed": (FindingState.UNKNOWN, json_response({"username": "alice-renamed"})),
        "non_json": (FindingState.UNKNOWN, response(body=b"<html><body>nope</body></html>")),
        "wrong_shape": (FindingState.UNKNOWN, json_response([{"username": "alice"}])),
        "rate_limited": (FindingState.RATE_LIMITED, response(status=429)),
        "forbidden": (FindingState.ERROR, response(status=403)),
        "server_error": (FindingState.ERROR, response(status=500)),
        "transport_failure": (
            FindingState.ERROR,
            response(status=None, error="timeout", error_type="ServerTimeoutError"),
        ),
    },
    "dockerhub": {
        "existing": (FindingState.FOUND, json_response({"id": "abc", "username": "alice"})),
        "absence": (FindingState.NOT_FOUND, observed("dockerhub", "absent")),
        "renamed": (FindingState.UNKNOWN, json_response({"username": "alice-renamed"})),
        "non_json": (FindingState.UNKNOWN, response(body=b"<html><body>nope</body></html>")),
        "wrong_shape": (FindingState.UNKNOWN, json_response([{"username": "alice"}])),
        "rate_limited": (FindingState.RATE_LIMITED, response(status=429)),
        "forbidden": (FindingState.ERROR, response(status=403)),
        "server_error": (FindingState.ERROR, response(status=502)),
        "transport_failure": (
            FindingState.ERROR,
            response(status=None, error="timeout", error_type="ServerTimeoutError"),
        ),
    },
    "mastodon": {
        "existing": (FindingState.FOUND, json_response({"id": "1", "username": "alice", "acct": "alice"})),
        "absence": (FindingState.NOT_FOUND, observed("mastodon", "absent")),
        "renamed": (FindingState.UNKNOWN, json_response({"username": "alice-renamed"})),
        "non_json": (FindingState.UNKNOWN, response(body=b"<html><body>nope</body></html>")),
        "wrong_shape": (FindingState.UNKNOWN, json_response([{"username": "alice"}])),
        "rate_limited": (FindingState.RATE_LIMITED, response(status=429)),
        "forbidden": (FindingState.ERROR, response(status=403)),
        "server_error": (FindingState.ERROR, response(status=503)),
        "transport_failure": (
            FindingState.ERROR,
            response(status=None, error="timeout", error_type="ServerTimeoutError"),
        ),
    },
    "chesscom": {
        "existing": (FindingState.FOUND, json_response({"player_id": 15448422, "username": "alice"})),
        "absence": (FindingState.NOT_FOUND, observed("chesscom", "absent")),
        "renamed": (FindingState.UNKNOWN, json_response({"username": "alice-renamed"})),
        "non_json": (FindingState.UNKNOWN, response(body=b"<html><body>nope</body></html>")),
        "wrong_shape": (FindingState.UNKNOWN, json_response([{"username": "alice"}])),
        "rate_limited": (FindingState.RATE_LIMITED, response(status=429)),
        "forbidden": (FindingState.ERROR, response(status=403)),
        "server_error": (FindingState.ERROR, response(status=500)),
        "transport_failure": (
            FindingState.ERROR,
            response(status=None, error="timeout", error_type="ServerTimeoutError"),
        ),
    },
    "lichess": {
        "existing": (FindingState.FOUND, json_response({"id": "alice", "username": "alice", "perfs": {}})),
        "absence": (FindingState.NOT_FOUND, observed("lichess", "absent")),
        "renamed": (FindingState.UNKNOWN, json_response({"username": "alice-renamed"})),
        "non_json": (FindingState.UNKNOWN, response(body=b"<html><body>nope</body></html>")),
        "wrong_shape": (FindingState.UNKNOWN, json_response([{"username": "alice"}])),
        "rate_limited": (FindingState.RATE_LIMITED, response(status=429)),
        "forbidden": (FindingState.ERROR, response(status=403)),
        "server_error": (FindingState.ERROR, response(status=502)),
        "transport_failure": (
            FindingState.ERROR,
            response(status=None, error="timeout", error_type="ServerTimeoutError"),
        ),
    },
    "mixcloud": {
        "existing": (FindingState.FOUND, json_response({"key": "/alice/", "username": "alice"})),
        "absence": (FindingState.NOT_FOUND, observed("mixcloud", "absent")),
        "renamed": (FindingState.UNKNOWN, json_response({"username": "alice-renamed"})),
        "non_json": (FindingState.UNKNOWN, response(body=b"<html><body>nope</body></html>")),
        "wrong_shape": (FindingState.UNKNOWN, json_response([{"username": "alice"}])),
        "rate_limited": (FindingState.RATE_LIMITED, response(status=429)),
        "forbidden": (FindingState.ERROR, response(status=403)),
        "server_error": (FindingState.ERROR, response(status=503)),
        "transport_failure": (
            FindingState.ERROR,
            response(status=None, error="timeout", error_type="ServerTimeoutError"),
        ),
    },
    "gitea": {
        "existing": (FindingState.FOUND, json_response({"id": 3, "login": "alice"})),
        "absence": (FindingState.NOT_FOUND, observed("gitea", "absent")),
        "renamed": (FindingState.UNKNOWN, json_response({"login": "alice-renamed"})),
        "non_json": (FindingState.UNKNOWN, response(body=b"<html><body>nope</body></html>")),
        "wrong_shape": (FindingState.UNKNOWN, json_response([{"login": "alice"}])),
        "rate_limited": (FindingState.RATE_LIMITED, response(status=429)),
        "forbidden": (FindingState.ERROR, response(status=403)),
        "server_error": (FindingState.ERROR, response(status=500)),
        "transport_failure": (
            FindingState.ERROR,
            response(status=None, error="timeout", error_type="ServerTimeoutError"),
        ),
    },
}

#: A handle each platform's own pattern rejects.
INVALID_HANDLES = {
    "github": "bad handle",
    "devto": "bad handle",
    "dockerhub": "Bad_Handle",  # Docker Hub handles are lower case only
    "mastodon": "bad handle",
    "chesscom": "bad handle",
    "lichess": "bad handle",
    "mixcloud": "bad handle",
    "gitea": "bad handle",
    "gitlab": "bad handle",
    "codeberg": "bad handle",
    "hackernews": "a",  # the platform's minimum is two characters
    "keybase": "bad handle",
}


class Recorder:
    """A fetcher that records calls and answers nothing."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def fetch(self, url: str, *, label: str = "") -> Any:  # pragma: no cover - never used
        self.calls.append((url, label))
        raise AssertionError(f"unexpected fetch: {url}")


@contextmanager
def capture_warnings(logger_name: str = "app.collectors.detection") -> Iterator[list[logging.LogRecord]]:
    """Collect the warnings one logger emits, whatever the app's logging setup is.

    A handler is attached to the logger itself, so the capture does not depend on
    propagation or on a previous test having configured logging.
    """
    records: list[logging.LogRecord] = []

    class _Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    logger = logging.getLogger(logger_name)
    handler = _Collect()
    previous_level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.WARNING)
    try:
        yield records
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)


# ------------------------------------------------- criterion 1: the ten cases


@pytest.mark.parametrize("platform", VERIFIED)
@pytest.mark.parametrize("situation", sorted(next(iter(SITUATIONS.values()))))
def test_every_platform_has_the_required_fixture(platform: str, situation: str) -> None:
    """The ten situations exist for every verified platform and land where they should."""
    expected, canned = SITUATIONS[platform][situation]
    detection = collector(platform).interpret("alice", canned)
    assert detection.state is expected
    assert detection.evidence.strip()


@pytest.mark.parametrize("platform", VERIFIED)
async def test_invalid_handle_never_reaches_the_network(platform: str) -> None:
    """A handle the platform would reject is refused before any request."""
    fetcher = Recorder()
    detection = await collector(platform).check(INVALID_HANDLES[platform], fetcher=fetcher)
    assert detection.state is FindingState.UNKNOWN
    assert detection.public_url is None
    assert fetcher.calls == []
    assert "Nothing was sent" in detection.evidence


def test_every_verified_platform_is_covered() -> None:
    """The fixture table covers the catalog, and the catalog covers the table."""
    assert set(SITUATIONS) == set(VERIFIED)
    assert all(platform_by_name(name) is not None for name in VERIFIED)


# ------------------------------------------------------- criterion 3: github


def test_github_records_the_signal_and_no_record_fields() -> None:
    """The status shape keeps the signal it read and nothing it did not.

    GitHub used to be a JSON record, and this test used to pin the account type it
    carried. Nothing is read from the page now, so a record field must not appear:
    structured detail is what the collector actually read, not what it could have.
    """
    detection = collector("github").interpret(
        "alice",
        response(
            status=200,
            body=b'{"login": "alice", "id": 1, "type": "Organization"}',
            url="https://github.com/alice",
        ),
    )
    assert detection.state is FindingState.FOUND
    assert detection.detail["signal"] == "status_discriminator"
    assert "account_type" not in detection.detail


def test_match_is_case_insensitive_on_a_record_shape() -> None:
    """A case-only difference is the same login, as the platform itself treats it.

    Asked of a platform that compares an identifier: a status-only platform compares
    nothing, which is the point of the shape.
    """
    detection = collector("codeberg").interpret("Alice", json_response({"login": "alice"}))
    assert detection.state is FindingState.FOUND


@pytest.mark.parametrize(("handle", "allowed"), [("al-ice", True), ("-alice", False), ("alice-", False)])
def test_github_hyphen_rule(handle: str, allowed: bool) -> None:
    """Hyphens are allowed inside a login but not at either edge."""
    reason = collector("github").invalid_reason(handle)
    assert (reason is None) is allowed


def test_github_reserved_name_is_answered_by_the_platform() -> None:
    """A reserved name is not special-cased: the platform's own answer stands."""
    detection = collector("github").interpret("settings", observed("github", "absent"))
    assert detection.state is FindingState.NOT_FOUND
    assert "at the time of the check" in detection.evidence


# ------------------------------------------------------- criterion 3: gitlab


def test_gitlab_partial_match_is_never_a_hit() -> None:
    """A username that merely contains the handle is a different account."""
    detection = collector("gitlab").interpret("alice", json_response([{"username": "alice2"}]))
    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "unexpected_identifier"
    assert detection.detail["identifier_matched"] is False
    # The other account's handle is neither quoted nor stored.
    assert "alice2" not in detection.evidence
    assert "alice2" not in str(detection.detail)


def test_gitlab_searches_every_record() -> None:
    """A match that is not the first record is still found."""
    payload = [{"username": "someone-else"}, {"username": "alice"}]
    detection = collector("gitlab").interpret("alice", json_response(payload))
    assert detection.state is FindingState.FOUND
    assert detection.detail["records_searched"] == 2


def test_gitlab_record_without_a_username_is_inconclusive() -> None:
    """A record that does not carry the identifier is a shape change, not an absence."""
    detection = collector("gitlab").interpret("alice", json_response([{"id": 7}]))
    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "missing_identifier"


# ------------------------------------------------------ criterion 3: codeberg


def test_codeberg_404_body_is_not_read_as_a_record() -> None:
    """Gitea's absent-account body is the recorded one, and it is not read as a record."""
    detection = collector("codeberg").interpret("alice", observed("codeberg", "absent"))
    assert detection.state is FindingState.NOT_FOUND
    # The body carries a message; nothing from it reaches the evidence or detail.
    assert "does not exist" not in detection.evidence


def test_codeberg_error_body_with_200_is_inconclusive() -> None:
    """The same body with a 200 is a shape change, never an absence."""
    detection = collector("codeberg").interpret(
        "alice", json_response({"message": "user does not exist [id: 0]"})
    )
    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "missing_identifier"


# ---------------------------------------------------- criterion 3: hackernews


def test_hackernews_empty_object_is_a_shape_change() -> None:
    """An empty object is not the documented null, so it is not an absence."""
    detection = collector("hackernews").interpret("alice", json_response({}))
    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "missing_identifier"


def test_hackernews_numeric_id_is_not_compared() -> None:
    """The id is documented as text; a number is a shape change."""
    detection = collector("hackernews").interpret("alice", json_response({"id": 42}))
    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "identifier_type"


def test_hackernews_large_record_still_matches() -> None:
    """Extra fields do not disturb the one identifier the platform documents."""
    payload = {"id": "alice", "karma": 9, "created": 1, "about": "x" * 500, "submitted": [1, 2, 3]}
    detection = collector("hackernews").interpret("alice", json_response(payload))
    assert detection.state is FindingState.FOUND


# ------------------------------------------------------- criterion 3: keybase


def test_keybase_record_may_be_an_object_or_a_list() -> None:
    """Both documented shapes of ``them`` resolve to the same record."""
    as_list = json_response(
        {"status": {"code": 0}, "them": [{"basics": {"username": "alice"}}]}
    )
    as_object = json_response({"status": {"code": 0}, "them": {"basics": {"username": "alice"}}})
    assert collector("keybase").interpret("alice", as_list).state is FindingState.FOUND
    assert collector("keybase").interpret("alice", as_object).state is FindingState.FOUND


def test_keybase_status_205_without_a_record_is_an_absence() -> None:
    """The documented absence is the status code, with no record at all."""
    detection = collector("keybase").interpret("alice", json_response({"status": {"code": 205}}))
    assert detection.state is FindingState.NOT_FOUND
    assert detection.detail["absence"] == "platform_status_code"


def test_keybase_empty_record_list_is_an_absence() -> None:
    """An empty ``them`` list is the same statement as a null one."""
    detection = collector("keybase").interpret(
        "alice", json_response({"status": {"code": 0}, "them": []})
    )
    assert detection.state is FindingState.NOT_FOUND


def test_keybase_record_without_basics_is_inconclusive() -> None:
    """A record that lost its identifier field is a shape change."""
    detection = collector("keybase").interpret(
        "alice", json_response({"status": {"code": 0}, "them": [{"id": "abc"}]})
    )
    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "missing_identifier"


def test_keybase_missing_status_object_still_matches() -> None:
    """If the status object disappears, the record itself still decides."""
    detection = collector("keybase").interpret(
        "alice", json_response({"them": [{"basics": {"username": "alice"}}]})
    )
    assert detection.state is FindingState.FOUND


# ------------------------------------------- criterion 3: reddit (disabled)


def test_reddit_nested_identifier_path() -> None:
    """The account object lives under ``data``; the path is read, not assumed."""
    detection = collector("reddit").interpret(
        "alice", json_response({"kind": "t2", "data": {"name": "alice", "id": "abc"}})
    )
    assert detection.state is FindingState.FOUND


def test_reddit_error_body_with_200_is_not_an_absence() -> None:
    """Reddit's error envelope is a shape change, never 'no such account'."""
    detection = collector("reddit").interpret(
        "alice", json_response({"message": "Not Found", "error": 404})
    )
    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "missing_identifier"


def test_reddit_is_still_disabled() -> None:
    """Criterion 8: the unverified platform is catalogued, not switched on."""
    reddit = platform_by_name("reddit")
    assert reddit is not None
    assert reddit.enabled_by_default is False
    assert reddit.disabled_reason


# ------------------------------------- criterion 4: the shape-change guard


SHAPE_CHANGES = {
    # github is status-only: it has no record shape to lose.
    "github": response(status=200, body=b'{"id": 1, "name": "Alice"}', url="https://github.com/alice"),
    "gitlab": json_response([{"id": 3, "name": "Alice"}]),
    "codeberg": json_response({"id": 2, "full_name": "Alice"}),
    "hackernews": json_response({"karma": 1}),
    "keybase": json_response({"status": {"code": 0}, "them": [{"id": "abc"}]}),
    "devto": json_response({"id": 1, "name": "Alice"}),
    "dockerhub": json_response({"id": "abc", "full_name": "Alice"}),
    "mastodon": json_response({"id": "1", "acct": "alice", "display_name": "Alice"}),
    "chesscom": json_response({"player_id": 15448422, "name": "Alice"}),
    "lichess": json_response({"id": "alice", "perfs": {}}),
    "mixcloud": json_response({"key": "/alice/", "name": "Alice"}),
    "gitea": json_response({"id": 3, "full_name": "Alice"}),
}


@pytest.mark.parametrize("platform", [name for name in VERIFIED if name != "github"])
def test_identifier_shape_change_is_unknown_and_warns(platform: str) -> None:
    """A record that loses the identifier field is reported, never guessed at.

    GitHub is excluded because it reads no record at all; the status shape has no
    identifier field to lose, and its own failure modes are pinned in
    ``tests/test_html_status.py``.
    """
    with capture_warnings() as records:
        detection = collector(platform).interpret("alice", SHAPE_CHANGES[platform])
    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "missing_identifier"
    assert any(record.levelno == logging.WARNING for record in records), (
        "a shape change must be logged, so an operator sees it without reading findings"
    )


def test_a_known_absence_does_not_warn() -> None:
    """The guard is for shape changes, not for answers the platform documents."""
    with capture_warnings() as records:
        detection = collector("hackernews").interpret("alice", json_response(None))
    assert detection.state is FindingState.NOT_FOUND
    assert records == []


def test_catalog_platforms_use_only_the_documented_detection_modes() -> None:
    """A catalog entry cannot smuggle in a shape the interpreter does not read."""
    for platform in PLATFORMS:
        assert platform.detection in SUPPORTED_DETECTIONS
        if platform.detection in RECORDLESS_DETECTIONS:
            # A shape that compares no record names no identifier field; what it must
            # carry instead is the capture that makes its answer a signal.
            assert platform.status_discriminator_capture, platform.name
        else:
            assert platform.identifier_field, platform.name


def test_the_page_shape_cannot_be_declared_at_all() -> None:
    """Round 7 removed it: "the handle appears in the body" is not an existence signal.

    A "no such account" page names the handle too, and a short handle matches inside
    other words, so the shape could only ever store a guess. The model refuses it.
    """
    assert all(platform.detection != "page" for platform in PLATFORMS)
    assert isinstance(platform_by_name("github"), Platform)

    with pytest.raises(ValueError, match="does not support"):
        dataclasses.replace(platform_by_name("github"), detection="page")
