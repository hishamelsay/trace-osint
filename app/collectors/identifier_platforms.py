"""Catalog entries for the identifier sources that are not username probes.

All three ship with ``enabled_by_default=False``. A disabled platform is not
registered as a source and is never asked; it appears in the catalog with the
reason it is off, which is the difference between "we decided not to" and "we
forgot". None of them can report an absence as NOT_FOUND (see
:mod:`app.collectors.identifiers`).
"""

from __future__ import annotations

from app.collectors.identifiers import EMAIL_PATTERN, PHONE_PATTERN
from app.collectors.models import Platform

IDENTIFIER_PLATFORMS: tuple[Platform, ...] = (
    Platform(
        name="gravatar",
        display_name="Gravatar",
        category="email",
        api_template="https://gravatar.com/avatar/{value}?d=404",
        profile_template="https://gravatar.com/{value}",
        base_url="https://gravatar.com",
        detection="json_object",
        identifier_field=None,
        handle_pattern=EMAIL_PATTERN,
        target_kinds=("email",),
        policy_url="https://automattic.com/privacy/",
        policy_note=(
            "Public avatar endpoint, no account and no key. The lookup is Gravatar's own "
            "documented md5 of the trimmed, lowercased address."
        ),
        rate_limit_note="No published limit; one request per address per run, no retries beyond the engine's.",
        notes=(
            "Confirms that a profile exists for an address. A miss is UNKNOWN: Gravatar "
            "answers the same 404 for an address with no profile and for a hash it has "
            "never seen. **What the check sends:** the MD5 hash of the address, not the "
            "address itself, to gravatar.com - Gravatar's own documented lookup, so the "
            "request carries a pseudonymous identifier rather than the address in clear."
        ),
        enabled_by_default=True,
    ),
    Platform(
        name="haveibeenpwned",
        display_name="Have I Been Pwned",
        category="email",
        api_template="https://haveibeenpwned.com/api/v3/breachedaccount/{value}",
        profile_template="https://haveibeenpwned.com/",
        base_url="https://haveibeenpwned.com",
        detection="json_object",
        identifier_field=None,
        handle_pattern=EMAIL_PATTERN,
        target_kinds=("email",),
        policy_url="https://haveibeenpwned.com/API/v3",
        policy_note="Documented public API, requires a paid API key.",
        rate_limit_note="Rate limited per key; a 429 is reported as rate limited.",
        notes=(
            "Breach records. Deferred by Decision AA: the project has not answered whether "
            "it may hold and display breach records about people who did not ask to be in "
            "them. This build reports that instead of requesting records."
        ),
        enabled_by_default=False,
        disabled_reason=(
            "Needs HIBP_API_KEY, which this build does not have, and breach data is "
            "deferred by Decision AA."
        ),
    ),
    Platform(
        name="twilio_lookup",
        display_name="Twilio Lookup",
        category="phone",
        api_template="https://lookups.twilio.com/v1/PhoneNumbers/{value}",
        profile_template="https://www.twilio.com/lookup",
        base_url="https://lookups.twilio.com",
        detection="json_object",
        identifier_field=None,
        handle_pattern=PHONE_PATTERN,
        target_kinds=("phone",),
        policy_url="https://www.twilio.com/legal/tos",
        policy_note="Documented Lookup API; needs an account SID and auth token and is billed per lookup.",
        rate_limit_note="Per-account; a 429 is reported as rate limited.",
        notes=(
            "Confirms that a number is allocated and reports its line type and carrier. A "
            "number a carrier lookup does not resolve is not a number that does not exist, "
            "so its not-found answer is UNKNOWN."
        ),
        enabled_by_default=False,
        disabled_reason=(
            "Needs TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN, and each lookup is billed."
        ),
    ),
    Platform(
        name="breachdirectory",
        display_name="BreachDirectory",
        category="phone",
        api_template="https://breachdirectory.p.rapidapi.com/?func=auto&term={value}",
        profile_template="https://rapidapi.com/rohan-paul/api/breachdirectory",
        base_url="https://breachdirectory.p.rapidapi.com",
        detection="json_object",
        identifier_field=None,
        handle_pattern=PHONE_PATTERN,
        target_kinds=("phone",),
        policy_url="https://rapidapi.com/rohan-paul/api/breachdirectory",
        policy_note=(
            "Documented RapidAPI endpoint; needs an X-RapidAPI-Key and is metered by the "
            "plan, not by the request."
        ),
        rate_limit_note=(
            "The free plan allows ten requests a month. A 429 or the plan's own limit is "
            "reported as could not check, never as clean."
        ),
        notes=(
            "The breaches a phone number appears in, by name. **What the check sends:** the "
            "number itself, to breachdirectory.p.rapidapi.com, with this build's RapidAPI "
            "key. The source also returns passwords and hashes; this build reads the breach "
            "names and nothing else, so no credential can reach a page. A number the source "
            "holds no record for is its own zero, not a 404 guess - and it is still only "
            "the breaches this one source knows about."
        ),
        enabled_by_default=False,
        disabled_reason=(
            "Needs BREACH_API_KEY, which this build does not have. The phone panel's "
            "breach line turns on when the key is set."
        ),
    ),
)


