"""The public history lists identifiers in a short form, not in full."""

from __future__ import annotations

from app.web.masking import mask_identifier, mask_operator


def test_a_phone_number_keeps_a_third_of_its_digits_at_each_end() -> None:
    assert mask_identifier("phone", "+14155550123") == "+1415…123"


def test_a_phone_number_without_a_plus_keeps_the_same_shape() -> None:
    assert mask_identifier("phone", "14155550123") == "1415…123"


def test_an_email_keeps_one_letter_and_the_domain() -> None:
    assert mask_identifier("email", "hisham@example.com") == "h***@example.com"


def test_a_one_letter_local_part_is_masked_whole() -> None:
    assert mask_identifier("email", "h@example.com") == "***@example.com"


def test_a_username_is_shown_as_it_is() -> None:
    assert mask_identifier("username", "octocat") == "octocat"


def test_an_enum_kind_is_read_the_same_way() -> None:
    from app.core.states import TargetKind

    assert mask_identifier(TargetKind.PHONE, "+12025550100") == "+1202…0100"


def test_an_operator_name_is_shortened_to_its_ends() -> None:
    """A name typed into a public box is a claim, not a byline: the list shows enough to
    tell two runs apart and not enough to harvest a name."""
    assert mask_operator("hishamelsay") == "h…y"
    assert mask_operator("ahmedfarrag.21") == "a…1"


def test_a_very_short_operator_name_is_masked_whole() -> None:
    assert mask_operator("abc") == "…"


def test_unattributed_is_a_word_and_not_a_name() -> None:
    assert mask_operator("unattributed") == "unattributed"
    assert mask_operator("") == ""
