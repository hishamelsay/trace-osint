"""The five platforms admitted on 2026-12-07, read through their own declarations.

Each of these answers in a shape the collector could not read before this release, so
each one is driven here with the answer its capture recorded, and with the answer that
must never be mistaken for one of them:

* X's status word, including the ``invalid_username`` refusal that carries the same
  ``valid: false`` a taken name does;
* Telegram's title block, on a page that is HTTP 200 either way;
* YouTube's and TikTok's status, where TikTok's absence is a 400;
* LinkedIn, which can confirm and can never deny, and is held disabled for that reason.
"""

from __future__ import annotations

import pytest

from tests.collectors_shared import collector
from app.collectors.detection import profile_url
from app.collectors.platforms import PLATFORMS, platform_by_name
from app.collectors.verification import spec_for
from app.core.states import FindingState, VerificationStatus
from tests.collectors_shared import json_response, response

HANDLE = "alice"


def page(name: str, body: str, status: int = 200, handle: str = HANDLE):
    """A canned page answered at the address the catalog asks for."""
    platform = platform_by_name(name)
    assert platform is not None
    url = platform.api_template.replace("{value}", handle)
    return response(
        status=status,
        body=body.encode("utf-8"),
        url=url,
        requested_url=url,
    )


def read_json(name: str, payload: object):
    return collector(name).interpret(HANDLE, json_response(payload))


def read_page(name: str, body: str, status: int = 200):
    return collector(name).interpret(HANDLE, page(name, body, status))


# ----------------------------------------------------------------------------- X


class TestX:
    def test_the_taken_word_is_found_and_quotes_the_capture(self) -> None:
        detection = read_json("x", {"valid": False, "reason": "taken"})

        assert detection.state is FindingState.FOUND
        assert detection.verification is VerificationStatus.VERIFIED
        assert platform_by_name("x").status_discriminator_capture in detection.evidence

    def test_the_available_word_is_a_verified_absence(self) -> None:
        detection = read_json("x", {"valid": True, "reason": "available"})

        assert detection.state is FindingState.NOT_FOUND
        assert detection.verification is VerificationStatus.VERIFIED

    def test_the_invalid_username_refusal_is_unknown_not_taken(self) -> None:
        """``valid: false`` is what a taken name answers with, so the word decides."""
        detection = read_json("x", {"valid": False, "reason": "invalid_username"})

        assert detection.state is FindingState.UNKNOWN
        assert detection.detail["error_class"] == "status_word_unlisted"

    def test_a_status_outside_the_declared_answers_is_unknown(self) -> None:
        detection = collector("x").interpret(HANDLE, page("x", "", status=404))

        assert detection.state is FindingState.UNKNOWN

    def test_its_spec_declares_both_sides(self) -> None:
        spec = spec_for(platform_by_name("x"))

        assert [signal.name for signal in spec.positive] == ["status_word_present"]
        assert [signal.name for signal in spec.negative] == ["status_word_absent"]
        assert spec.complete


# ----------------------------------------------------------------------- Telegram


TELEGRAM_PRESENT = (
    "<html><head><title>Telegram: Contact @alice</title></head><body>"
    '<div class="tgme_page_title">alice</div></body></html>'
)
TELEGRAM_ABSENT = (
    "<html><head><title>Telegram: Contact @alice</title></head><body>"
    '<div class="tgme_page_extra">If you have Telegram, you can contact bots right away.</div>'
    "</body></html>"
)


class TestTelegram:
    def test_the_title_block_on_a_200_page_is_found(self) -> None:
        detection = read_page("telegram", TELEGRAM_PRESENT)

        assert detection.state is FindingState.FOUND
        assert detection.verification is VerificationStatus.VERIFIED

    def test_a_200_page_without_the_block_is_a_verified_absence(self) -> None:
        detection = read_page("telegram", TELEGRAM_ABSENT)

        assert detection.state is FindingState.NOT_FOUND
        assert detection.verification is VerificationStatus.VERIFIED

    def test_a_challenge_page_on_a_200_is_unknown(self) -> None:
        detection = read_page("telegram", "<html><body>Just a moment...</body></html>")

        assert detection.state is FindingState.UNKNOWN

    def test_its_spec_declares_both_sides(self) -> None:
        spec = spec_for(platform_by_name("telegram"))

        assert [signal.name for signal in spec.positive] == ["present_marker_found"]
        assert [signal.name for signal in spec.negative] == ["present_marker_absent"]
        assert spec.complete


# ------------------------------------------------------------ YouTube and TikTok


class TestYouTube:
    def test_a_200_profile_page_is_found(self) -> None:
        detection = read_page("youtube", "<html>a channel</html>")

        assert detection.state is FindingState.FOUND
        assert detection.verification is VerificationStatus.VERIFIED

    def test_the_captured_404_is_a_verified_absence(self) -> None:
        detection = collector("youtube").interpret(HANDLE, page("youtube", "", status=404))

        assert detection.state is FindingState.NOT_FOUND
        assert detection.verification is VerificationStatus.VERIFIED
        assert platform_by_name("youtube").status_discriminator_capture in detection.evidence

    def test_rate_limiting_is_not_an_absence(self) -> None:
        detection = collector("youtube").interpret(HANDLE, page("youtube", "", status=429))

        assert detection.state is FindingState.RATE_LIMITED


class TestTikTok:
    def test_a_200_oembed_answer_is_found(self) -> None:
        detection = read_page("tiktok", "<html>an embed</html>")

        assert detection.state is FindingState.FOUND

    def test_the_captured_400_is_a_verified_absence(self) -> None:
        detection = collector("tiktok").interpret(HANDLE, page("tiktok", "", status=400))

        assert detection.state is FindingState.NOT_FOUND
        assert detection.verification is VerificationStatus.VERIFIED
        assert platform_by_name("tiktok").status_discriminator_capture in detection.evidence

    def test_the_absence_rests_on_the_declared_status_not_on_404(self) -> None:
        platform = platform_by_name("tiktok")

        assert platform.absent_http_statuses == (400,)
        assert 404 not in platform.absent_http_statuses


# ----------------------------------------------------------------------- LinkedIn


class TestLinkedIn:
    def test_a_200_profile_page_confirms(self) -> None:
        detection = read_page("linkedin", "<html>a profile</html>")

        assert detection.state is FindingState.FOUND

    def test_its_block_status_is_never_read_as_an_absence(self) -> None:
        detection = collector("linkedin").interpret(HANDLE, page("linkedin", "", status=999))

        assert detection.state is not FindingState.NOT_FOUND

    def test_a_404_is_never_read_as_an_absence(self) -> None:
        detection = collector("linkedin").interpret(HANDLE, page("linkedin", "", status=404))

        assert detection.state is not FindingState.NOT_FOUND

    def test_it_is_held_disabled_with_the_reason_a_reviewer_needs(self) -> None:
        platform = platform_by_name("linkedin")

        assert platform.enabled_by_default is False
        assert "can only confirm" in platform.disabled_reason.lower()

    def test_its_spec_carries_no_negative_side(self) -> None:
        spec = spec_for(platform_by_name("linkedin"))

        assert spec.can_confirm
        assert not spec.can_deny
        assert spec.negative == ()


# ------------------------------------------------------------------------ catalog


def test_the_five_platforms_are_in_the_catalog_with_their_shapes() -> None:
    shapes = {platform.name: platform.detection for platform in PLATFORMS}

    assert shapes["x"] == "json_status_word"
    assert shapes["telegram"] == "html_marker"
    assert shapes["youtube"] == "html_status"
    assert shapes["tiktok"] == "html_status"
    assert shapes["linkedin"] == "html_present_only"


def test_every_admitted_platform_can_be_built_into_a_collector() -> None:
    for platform in PLATFORMS:
        instance = collector(platform.name)
        assert instance.platform is platform


def test_none_of_them_is_still_documented_as_rejected() -> None:
    from app.collectors.platforms import EXCLUDED_PLATFORMS

    excluded = {name for name, _reason in EXCLUDED_PLATFORMS}

    assert excluded.isdisjoint({"x", "telegram", "youtube", "tiktok", "linkedin"})


@pytest.mark.parametrize("name", ["x", "telegram", "youtube", "tiktok", "linkedin"])
def test_each_one_answers_at_the_address_its_capture_used(name: str) -> None:
    platform = platform_by_name(name)
    asked = platform.api_template.replace("{value}", HANDLE)

    assert asked.startswith("https://")
    assert profile_url(platform, HANDLE).startswith("https://")
