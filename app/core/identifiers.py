"""Identifier validation and normalisation.

One place decides what a valid username, email or phone number is, so the API
and the future scanners cannot disagree. Each normaliser either returns the
canonical form or raises :class:`ValueError` with a message meant for the user.

Phone metadata returned here comes from the offline libphonenumber database
shipped with the ``phonenumbers`` package. It is reference data about number
allocation, never a live carrier lookup and never a location fix; see
:func:`describe_number`.
"""

from __future__ import annotations

import re

import phonenumbers
from email_validator import EmailNotValidError, validate_email
from phonenumbers import carrier, geocoder, timezone as phone_timezone

USERNAME_MIN_LENGTH = 3
USERNAME_MAX_LENGTH = 32
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9_.-]{1,30})[A-Za-z0-9]$")

PHONE_METADATA_DISCLAIMER = (
    "Offline libphonenumber reference data: number allocation only. Not a real-time "
    "carrier lookup and not a location or presence verification."
)


def normalize_username(raw: str) -> str:
    """Return a canonical username or raise ``ValueError``.

    Accepts a bare handle. Rejects URLs, ``@`` prefixes, whitespace and values
    outside 3-32 characters, because those are not usernames a platform would
    resolve.
    """
    value = (raw or "").strip()
    if not value:
        raise ValueError("username must not be empty")
    if value.startswith("@"):
        value = value[1:]
    if any(character in value for character in ("/", " ", "\\", "?", "#", ":")):
        raise ValueError("username must be a bare handle, not a URL or a path")
    if not USERNAME_MIN_LENGTH <= len(value) <= USERNAME_MAX_LENGTH:
        raise ValueError(
            f"username must be between {USERNAME_MIN_LENGTH} and {USERNAME_MAX_LENGTH} characters"
        )
    if not USERNAME_PATTERN.match(value):
        raise ValueError(
            "username may contain letters, digits, dot, dash and underscore, "
            "and must start and end with a letter or digit"
        )
    return value


def normalize_email(raw: str) -> str:
    """Return a canonical lower-case email address or raise ``ValueError``."""
    value = (raw or "").strip()
    if not value:
        raise ValueError("email must not be empty")
    try:
        result = validate_email(value, check_deliverability=False)
    except EmailNotValidError as error:
        raise ValueError(str(error)) from error
    return result.normalized.lower()


def normalize_phone(raw: str, default_region: str = "EG") -> str:
    """Return an E.164 phone number or raise ``ValueError``.

    ``default_region`` is used when the input has no country code, so a local
    Egyptian number such as ``01001234567`` can be understood without asking
    the user for a country.
    """
    value = (raw or "").strip()
    if not value:
        raise ValueError("phone number must not be empty")
    try:
        parsed = phonenumbers.parse(value, default_region)
    except phonenumbers.NumberParseException as error:
        raise ValueError(
            "phone number is not in a recognised format; use an international "
            "prefix such as +20 or a local number with a country region configured"
        ) from error
    if not phonenumbers.is_possible_number(parsed):
        raise ValueError("phone number has an impossible length for its region")
    if not phonenumbers.is_valid_number(parsed):
        raise ValueError("phone number is not valid for its region")
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def describe_number(e164: str, default_region: str = "EG") -> dict[str, object]:
    """Return offline reference metadata for a number.

    The ``disclaimer`` field is part of the contract: callers must not present
    these values as live carrier or location information.
    """
    parsed = phonenumbers.parse(e164, default_region)
    return {
        "e164": phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164),
        "region": phonenumbers.region_code_for_number(parsed),
        "carrier": carrier.name_for_number(parsed, "en") or None,
        "area_description": geocoder.description_for_number(parsed, "en") or None,
        "time_zones": list(phone_timezone.time_zones_for_number(parsed)),
        "line_type": str(phonenumbers.number_type(parsed)),
        "source": "libphonenumber offline metadata",
        "disclaimer": PHONE_METADATA_DISCLAIMER,
    }


def normalise_for_kind(kind: str, raw: str, default_region: str = "EG") -> str:
    """Dispatch to the right normaliser for a target kind."""
    if kind == "username":
        return normalize_username(raw)
    if kind == "email":
        return normalize_email(raw)
    if kind == "phone":
        return normalize_phone(raw, default_region)
    raise ValueError(f"unsupported target kind: {kind!r}")
