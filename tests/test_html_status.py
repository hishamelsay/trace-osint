"""The status-only shape: a page read for its status code and nothing else.

``page`` was refused because a body that names the handle proves nothing. This shape
keeps that refusal and reads only the platform's own machine answer about whether the
address resolves to an account, and only on a platform whose recorded capture shows
that status distinguishing an existing account from a missing one.
"""

from __future__ import annotations

from typing import Mapping

import pytest

from app.collectors.models import Platform
from app.core.states import FindingState
from app.engine.models import FetchResult
from tests.collectors_shared import collector


class FakeFetcher:
    """Answers one canned response and records what it was asked."""

    def __init__(self, answer: FetchResult) -> None:
        self._answer = answer
        self.calls: list[tuple[str, str]] = []

    async def fetch(self, url: str, *, label: str = "") -> FetchResult:
        self.calls.append((url, label))
        return self._answer


def answer(
    status: int | None,
    body: bytes = b"",
    *,
    url: str,
    headers: Mapping[str, str] | None = None,
) -> FetchResult:
    return FetchResult(
        url=url,
        status=status,
        body=body,
        headers=dict(headers or {}),
        attempts=1,
        elapsed_seconds=0.01,
    )


async def test_the_profile_page_is_asked_not_the_api() -> None:
    github = collector("github")
    assert github.platform.detection == "html_status"
    assert github.url_for("octocat") == "https://github.com/octocat"


async def test_a_200_on_the_profile_address_is_found() -> None:
    url = collector("github").url_for("octocat")
    fetcher = FakeFetcher(answer(200, b"<html>a profile</html>", url=url))
    detection = await collector("github").check("octocat", fetcher=fetcher)

    assert detection.state is FindingState.FOUND
    assert fetcher.calls == [(url, "github")]


async def test_a_404_is_a_verified_negative() -> None:
    url = collector("github").url_for("no-such-handle-zz9q7")
    fetcher = FakeFetcher(answer(404, b"<html>not found</html>", url=url))
    detection = await collector("github").check("no-such-handle-zz9q7", fetcher=fetcher)

    assert detection.state is FindingState.NOT_FOUND
    assert "status" in detection.evidence
    assert "capture" in detection.evidence


async def test_a_login_wall_is_not_found_and_not_a_hit() -> None:
    """A 200 that landed on the login page is not the platform saying the account exists."""
    url = collector("github").url_for("octocat")
    fetcher = FakeFetcher(answer(200, b"<html>sign in</html>", url="https://github.com/login"))
    detection = await collector("github").check("octocat", fetcher=fetcher)

    assert detection.state is FindingState.UNKNOWN
    assert detection.confidence is None


async def test_a_challenge_page_is_not_a_hit() -> None:
    url = collector("github").url_for("octocat")
    body = b"<html><title>Just a moment...</title>checking your browser</html>"
    fetcher = FakeFetcher(answer(200, body, url=url))
    detection = await collector("github").check("octocat", fetcher=fetcher)

    assert detection.state is FindingState.UNKNOWN


def test_the_shape_is_refused_without_a_capture() -> None:
    with pytest.raises(ValueError, match="status_discriminator_capture"):
        Platform(
            name="example",
            category="code_hosting",
            api_template="https://example.test/{value}",
            profile_template="https://example.test/{value}",
            base_url="https://example.test",
            detection="html_status",
            identifier_field="",
            policy_url="https://example.test/terms",
            policy_note="a policy note",
            rate_limit_note="a rate-limit note",
        )


def test_the_shape_is_refused_with_a_body_shape_beside_it() -> None:
    with pytest.raises(ValueError, match="status-only shape"):
        Platform(
            name="example",
            category="code_hosting",
            api_template="https://example.test/{value}",
            profile_template="https://example.test/{value}",
            base_url="https://example.test",
            detection="html_status",
            identifier_field="",
            policy_url="https://example.test/terms",
            policy_note="a policy note",
            rate_limit_note="a rate-limit note",
            status_discriminator_capture="captured 2026-12-06",
            absent_body_fields=(("message", r"Not Found"),),
        )
