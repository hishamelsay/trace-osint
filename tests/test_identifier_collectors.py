"""The identifier collectors: what they can say, and what they refuse to say."""

from __future__ import annotations

import base64
import json

import pytest

from app.collectors.bootstrap import registrable_platforms
from app.collectors.identifiers import (
    Credentials,
    GravatarCollector,
    HaveIBeenPwnedCollector,
    TwilioLookupCollector,
)
from app.collectors.platforms import PLATFORMS
from app.collectors.registry import ALL_PLATFORMS, CollectorRegistry
from app.core.states import FindingState, TargetKind
from app.engine.models import FetchResult

ADDRESS = "example-user-0000@example.org"
#: A number reserved for fiction (NANP 555-0100): no artefact of a test can carry a real one.
NUMBER = "+12025550100"


def _platform(name: str):
    return next(platform for platform in ALL_PLATFORMS if platform.name == name)


class FakeFetcher:
    """Returns one prepared response and records what it was asked for."""

    def __init__(self, status: int = 200, body: bytes = b"", headers=None) -> None:
        self.status = status
        self.body = body
        self.headers = headers or {}
        self.calls: list[tuple[str, dict]] = []

    async def fetch(self, url: str, *, label: str = "", headers=None) -> FetchResult:
        self.calls.append((url, dict(headers or {})))
        return FetchResult(
            url=url,
            status=self.status,
            body=self.body,
            headers=self.headers,
            attempts=1,
            elapsed_seconds=0.01,
        )


EMPTY = Credentials(hibp_api_key="", twilio_account_sid="", twilio_auth_token="")
TWILIO = Credentials(
    hibp_api_key="", twilio_account_sid="AC_test", twilio_auth_token="token_test"
)


def test_the_three_identifier_platforms_declare_their_kind() -> None:
    """An email platform says email, a phone platform says phone."""
    assert _platform("gravatar").target_kinds == (TargetKind.EMAIL.value,)
    assert _platform("haveibeenpwned").target_kinds == (TargetKind.EMAIL.value,)
    assert _platform("twilio_lookup").target_kinds == (TargetKind.PHONE.value,)


def test_only_the_free_source_that_cannot_deny_is_registered() -> None:
    """Gravatar is on because it needs no key and cannot produce NOT_FOUND."""
    registered = {platform.name for platform in registrable_platforms()}
    assert "gravatar" in registered
    assert not registered & {"haveibeenpwned", "twilio_lookup"}
    assert not _platform("haveibeenpwned").enabled_by_default
    assert not _platform("twilio_lookup").enabled_by_default


async def test_gravatar_found_is_an_indicator_not_a_record() -> None:
    collector = GravatarCollector(_platform("gravatar"), EMPTY)
    detection = await collector.check(ADDRESS, fetcher=FakeFetcher(status=200))
    assert detection.state is FindingState.FOUND
    assert detection.verification.value == "indicator"


async def test_gravatar_miss_is_unknown_and_never_not_found() -> None:
    """The rule that matters: a miss may not be reported as an absence."""
    collector = GravatarCollector(_platform("gravatar"), EMPTY)
    for status in (404, 403, 500, None):
        detection = await collector.check(ADDRESS, fetcher=FakeFetcher(status=status))
        assert detection.state is FindingState.UNKNOWN, status
        assert detection.state is not FindingState.NOT_FOUND


async def test_gravatar_hashes_the_address_the_way_gravatar_documents() -> None:
    collector = GravatarCollector(_platform("gravatar"), EMPTY)
    import hashlib

    expected = hashlib.md5(b"hisham@example.com").hexdigest()
    assert collector.hash_for("  Hisham@Example.COM ") == expected
    assert collector.hash_for("HISHAM@example.com") == collector.hash_for("hisham@example.com")


async def test_twilio_without_credentials_makes_no_request() -> None:
    collector = TwilioLookupCollector(_platform("twilio_lookup"), EMPTY)
    fetcher = FakeFetcher(status=200, body=json.dumps({"valid": True}).encode())
    detection = await collector.check(NUMBER, fetcher=fetcher)
    assert detection.state is FindingState.UNKNOWN
    assert "TWILIO_ACCOUNT_SID" in detection.evidence
    assert fetcher.calls == []


async def test_twilio_with_credentials_reports_an_allocated_number() -> None:
    collector = TwilioLookupCollector(_platform("twilio_lookup"), TWILIO)
    body = json.dumps(
        {"valid": True, "line_type": "mobile", "carrier": {"name": "Vodafone"}}
    ).encode()
    fetcher = FakeFetcher(status=200, body=body)
    detection = await collector.check(NUMBER, fetcher=fetcher)
    assert detection.state is FindingState.FOUND
    assert "Vodafone" in detection.evidence
    url, headers = fetcher.calls[0]
    assert url.endswith(NUMBER)
    assert headers["Authorization"] == "Basic " + base64.b64encode(
        b"AC_test:token_test"
    ).decode()


async def test_twilio_not_found_is_unknown() -> None:
    collector = TwilioLookupCollector(_platform("twilio_lookup"), TWILIO)
    detection = await collector.check(NUMBER, fetcher=FakeFetcher(status=404))
    assert detection.state is FindingState.UNKNOWN


async def test_haveibeenpwned_reports_the_decision_rather_than_breach_records() -> None:
    """Decision AA: no breach request is made, with or without a key."""
    without = HaveIBeenPwnedCollector(_platform("haveibeenpwned"), EMPTY)
    with_key = HaveIBeenPwnedCollector(
        _platform("haveibeenpwned"), Credentials(hibp_api_key="key_test")
    )
    fetcher = FakeFetcher(status=200, body=b"[]")
    for collector in (without, with_key):
        detection = await collector.check(ADDRESS, fetcher=fetcher)
        assert detection.state is FindingState.UNKNOWN
        assert "Decision AA" in detection.evidence
    assert fetcher.calls == []


def test_the_catalog_lists_all_three_with_a_status_and_a_reason() -> None:
    rows = {row["name"]: row for row in CollectorRegistry.with_identifiers().catalog_status()}
    for name, kind in (
        ("gravatar", "email"),
        ("haveibeenpwned", "email"),
        ("twilio_lookup", "phone"),
    ):
        assert name in rows
        assert rows[name]["kinds"] == kind
        expected = "enabled" if name == "gravatar" else "disabled"
        assert rows[name]["status"] == expected
        assert rows[name]["reason"]


async def test_a_username_platform_is_never_handed_an_email() -> None:
    collector = GravatarCollector(_platform("gravatar"), EMPTY)
    with pytest.raises(ValueError):
        await collector.check("octocat", fetcher=FakeFetcher(), kind=TargetKind.USERNAME.value)
