"""Three shapes the catalog could not express before.

Each is a platform answer that is not a record:

* X answers with its own status word - ``{"valid": false, "reason": "taken"}`` for a
  name in use, ``{"valid": true, "reason": "available"}`` for a free one, and
  ``{"valid": false, "reason": "invalid_username"}`` for a name it will not accept.
  The word decides; the boolean beside it would read an unusable handle as taken.
* Telegram answers HTTP 200 whether or not the channel exists, and the difference is
  the ``tgme_page_title`` block. The status says nothing, so the marker is the signal.
* LinkedIn answers 200 for an account and refuses a name nobody holds with a status
  that is also what it gives a blocked request. It can confirm and can never deny.

The rule all three share: an answer that is neither of the platform's two documented
answers is unknown, never a guess in either direction.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.collectors import UsernameCollector
from app.collectors.detection import profile_url
from app.collectors.models import Platform
from app.collectors.verification import spec_for
from app.core.states import FindingState, VerificationStatus
from tests.collectors_shared import BODY_MARKER, json_response, marked, response

HANDLE = "alice"
CAPTURE = "Captured 2026-12-07: an existing account answered taken, a free name available."


def platform(**overrides: Any) -> Platform:
    """A declaration with every required field filled, so a test names only its shape."""
    fields: dict[str, Any] = {
        "name": "example",
        "category": "social",
        "api_template": "https://example.test/api/{value}",
        "profile_template": "https://example.test/{value}",
        "detection": "json_object",
        "identifier_field": "login",
        "policy_url": "https://example.test/terms",
        "policy_note": "test fixture",
        "rate_limit_note": "test fixture",
        "base_url": "https://example.test",
    }
    fields.update(overrides)
    return Platform(**fields)


STATUS_WORD = platform(
    detection="json_status_word",
    identifier_field=None,
    status_path=("reason",),
    present_status_values=("taken",),
    absent_status_values=("available",),
    status_discriminator_capture=CAPTURE,
    absent_http_statuses=(),
)

MARKER = platform(
    detection="html_marker",
    identifier_field=None,
    present_marker="tgme_page_title",
    status_discriminator_capture=CAPTURE,
    absent_http_statuses=(),
)

PRESENT_ONLY = platform(
    detection="html_present_only",
    identifier_field=None,
    status_discriminator_capture=CAPTURE,
    absent_http_statuses=(),
)


def read(declaration: Platform, payload: Any, handle: str = HANDLE):
    return UsernameCollector(declaration).interpret(handle, json_response(payload))


def read_html(declaration: Platform, body: str, status: int = 200, handle: str = HANDLE):
    return UsernameCollector(declaration).interpret(
        handle,
        response(status=status, body=body.encode("utf-8"), url=profile_url(declaration, handle)),
    )


# --------------------------------------------------- a status word instead of a record


class TestStatusWord:
    def test_the_word_for_a_name_in_use_is_found(self) -> None:
        detection = read(STATUS_WORD, {"valid": False, "reason": "taken"})

        assert detection.state is FindingState.FOUND
        assert detection.verification is VerificationStatus.VERIFIED

    def test_the_word_for_a_free_name_is_a_verified_absence(self) -> None:
        detection = read(STATUS_WORD, {"valid": True, "reason": "available"})

        assert detection.state is FindingState.NOT_FOUND
        assert detection.verification is VerificationStatus.VERIFIED

    def test_a_refusal_word_is_unknown_and_not_read_as_taken(self) -> None:
        # ``valid: false`` is what a name in use answers with. Reading the boolean
        # would report a 14-character name as taken on a platform whose limit is 15.
        detection = read(STATUS_WORD, {"valid": False, "reason": "invalid_username"})

        assert detection.state is FindingState.UNKNOWN
        assert detection.detail.get("error_class") == "status_word_unlisted"

    def test_a_word_nobody_declared_is_unknown(self) -> None:
        detection = read(STATUS_WORD, {"valid": True, "reason": "rate_limited"})

        assert detection.state is FindingState.UNKNOWN

    def test_a_missing_status_word_is_unknown(self) -> None:
        detection = read(STATUS_WORD, {"valid": True})

        assert detection.state is FindingState.UNKNOWN

    def test_a_non_string_status_word_is_unknown(self) -> None:
        detection = read(STATUS_WORD, {"valid": True, "reason": 1})

        assert detection.state is FindingState.UNKNOWN

    def test_the_word_is_matched_without_case_or_surrounding_space(self) -> None:
        detection = read(STATUS_WORD, {"valid": False, "reason": " Taken "})

        assert detection.state is FindingState.FOUND

    def test_no_text_from_the_body_reaches_the_evidence(self) -> None:
        detection = read(STATUS_WORD, {"valid": False, "reason": marked("taken")})

        # A word carrying anything else is not one of the declared words, so it is
        # unknown, and what the body said is nowhere in the finding.
        assert detection.state is FindingState.UNKNOWN
        assert BODY_MARKER not in detection.evidence
        assert BODY_MARKER not in str(detection.detail)

    def test_the_evidence_names_the_capture_that_gives_the_words_their_meaning(self) -> None:
        detection = read(STATUS_WORD, {"valid": True, "reason": "available"})

        assert CAPTURE in detection.evidence


class TestStatusWordDeclaration:
    def test_a_status_word_shape_without_a_capture_is_refused(self) -> None:
        with pytest.raises(ValueError, match="status_discriminator_capture"):
            platform(
                detection="json_status_word",
                identifier_field=None,
                status_path=("reason",),
                present_status_values=("taken",),
                absent_status_values=("available",),
                absent_http_statuses=(),
            )

    def test_a_status_word_shape_without_a_path_is_refused(self) -> None:
        with pytest.raises(ValueError, match="status_path"):
            platform(
                detection="json_status_word",
                identifier_field=None,
                present_status_values=("taken",),
                absent_status_values=("available",),
                status_discriminator_capture=CAPTURE,
                absent_http_statuses=(),
            )

    def test_a_status_word_shape_with_one_side_empty_is_refused(self) -> None:
        with pytest.raises(ValueError, match="both"):
            platform(
                detection="json_status_word",
                identifier_field=None,
                status_path=("reason",),
                present_status_values=("taken",),
                status_discriminator_capture=CAPTURE,
                absent_http_statuses=(),
            )

    def test_a_numeric_code_on_the_word_shape_is_refused(self) -> None:
        with pytest.raises(ValueError, match="numeric"):
            platform(
                detection="json_status_word",
                identifier_field=None,
                status_path=("reason",),
                present_status_values=(1,),
                absent_status_values=("available",),
                status_discriminator_capture=CAPTURE,
                absent_http_statuses=(),
            )

    def test_an_identifier_field_on_the_word_shape_is_refused(self) -> None:
        with pytest.raises(ValueError, match="identifier field"):
            platform(
                detection="json_status_word",
                identifier_field="login",
                status_path=("reason",),
                present_status_values=("taken",),
                absent_status_values=("available",),
                status_discriminator_capture=CAPTURE,
                absent_http_statuses=(),
            )

    def test_the_spec_declares_both_sides_and_names_the_words(self) -> None:
        spec = spec_for(STATUS_WORD)

        assert [signal.name for signal in spec.positive] == ["status_word_present"]
        assert [signal.name for signal in spec.negative] == ["status_word_absent"]
        assert "taken" in spec.positive[0].reads
        assert "available" in spec.negative[0].reads
        assert "unknown" in spec.negative[0].reads


# ------------------------------------------------- a marker on a page that is 200 both ways

TELEGRAM_PRESENT = (
    "<!DOCTYPE html><html><head><title>Telegram: Contact @alice</title></head><body>"
    '<div class="tgme_page_title" dir="auto"><span>alice</span></div>'
    "</body></html>"
)

TELEGRAM_ABSENT = (
    "<!DOCTYPE html><html><head><title>Telegram: Contact @alice</title></head><body>"
    '<div class="tgme_page_extra">If you have Telegram, you can contact bots right away.</div>'
    "</body></html>"
)


class TestHtmlMarker:
    def test_the_marker_on_a_200_page_is_found(self) -> None:
        detection = read_html(MARKER, TELEGRAM_PRESENT)

        assert detection.state is FindingState.FOUND
        assert detection.verification is VerificationStatus.VERIFIED

    def test_a_200_page_without_the_marker_is_a_verified_absence(self) -> None:
        detection = read_html(MARKER, TELEGRAM_ABSENT)

        assert detection.state is FindingState.NOT_FOUND
        assert detection.verification is VerificationStatus.VERIFIED

    def test_a_status_outside_the_declared_answers_is_unknown(self) -> None:
        # This platform answers 200 either way, so a 404 came from something else.
        detection = read_html(MARKER, TELEGRAM_PRESENT, status=404)

        assert detection.state is FindingState.UNKNOWN

    def test_a_rate_limited_answer_is_not_read_as_an_absence(self) -> None:
        detection = read_html(MARKER, TELEGRAM_PRESENT, status=429)

        assert detection.state is FindingState.RATE_LIMITED

    def test_the_page_text_is_never_copied_into_the_evidence(self) -> None:
        detection = read_html(MARKER, TELEGRAM_PRESENT.replace("alice", marked("alice")))

        assert BODY_MARKER not in detection.evidence
        assert BODY_MARKER not in str(detection.detail)

    def test_the_marker_shape_without_a_marker_is_refused(self) -> None:
        with pytest.raises(ValueError, match="present_marker"):
            platform(
                detection="html_marker",
                identifier_field=None,
                status_discriminator_capture=CAPTURE,
                absent_http_statuses=(),
            )

    def test_the_marker_shape_with_a_status_absence_is_refused(self) -> None:
        with pytest.raises(ValueError, match="absence by status"):
            platform(
                detection="html_marker",
                identifier_field=None,
                present_marker="tgme_page_title",
                status_discriminator_capture=CAPTURE,
            )

    def test_the_marker_shape_without_a_capture_is_refused(self) -> None:
        with pytest.raises(ValueError, match="status_discriminator_capture"):
            platform(
                detection="html_marker",
                identifier_field=None,
                present_marker="tgme_page_title",
                absent_http_statuses=(),
            )

    def test_the_spec_declares_both_sides_and_names_the_marker(self) -> None:
        spec = spec_for(MARKER)

        assert [signal.name for signal in spec.positive] == ["present_marker_found"]
        assert [signal.name for signal in spec.negative] == ["present_marker_absent"]
        assert "tgme_page_title" in spec.positive[0].reads


# ------------------------------------------- a platform that can confirm and never deny


class TestPresentOnly:
    def test_a_200_page_confirms(self) -> None:
        detection = read_html(PRESENT_ONLY, "<html><body>a profile</body></html>")

        assert detection.state is FindingState.FOUND
        assert detection.verification is VerificationStatus.VERIFIED

    def test_the_status_it_gives_a_name_nobody_holds_is_never_an_absence(self) -> None:
        # LinkedIn answers 999 for a name nobody holds - and 999 is also what it gives
        # a blocked request, so it cannot tell the two apart and never denies. A status
        # like that is recorded as a failed check, never as NOT_FOUND.
        detection = read_html(PRESENT_ONLY, "", status=999)

        assert detection.state is not FindingState.NOT_FOUND
        assert detection.state is FindingState.ERROR

    def test_a_404_is_unknown_rather_than_an_absence(self) -> None:
        detection = read_html(PRESENT_ONLY, "", status=404)

        assert detection.state is FindingState.UNKNOWN

    def test_a_200_challenge_page_is_unknown(self) -> None:
        detection = read_html(PRESENT_ONLY, "<html><body>Just a moment...</body></html>")

        assert detection.state is FindingState.UNKNOWN

    def test_the_present_only_shape_with_an_absence_is_refused(self) -> None:
        with pytest.raises(ValueError, match="absence"):
            platform(
                detection="html_present_only",
                identifier_field=None,
                status_discriminator_capture=CAPTURE,
                absent_http_statuses=(404,),
            )

    def test_the_present_only_shape_without_a_capture_is_refused(self) -> None:
        with pytest.raises(ValueError, match="status_discriminator_capture"):
            platform(
                detection="html_present_only",
                identifier_field=None,
                absent_http_statuses=(),
            )

    def test_the_spec_has_a_positive_signal_and_no_negative_one(self) -> None:
        spec = spec_for(PRESENT_ONLY)

        assert [signal.name for signal in spec.positive] == ["status_confirms"]
        assert spec.negative == ()
        assert "can only confirm" in spec.note
