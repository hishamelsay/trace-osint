"""The phone panel: what the number itself shows, and nothing about accounts (Decision B).

A phone target is not checked against any platform: this build asks nobody about a phone
number. What it can say is what the number's own structure carries - the country it is
registered in, the area the prefix belongs to, the line type, and the carrier the
reference data maps it to. That is offline reference data from libphonenumber, not a
live lookup, and the panel says so in its own words.

The shape here is the one the report and the scan screen render:
``normalized, country, region, line_type, carrier, timezone, valid, disclaimer, notes[],
links[]``. Only
fields with a value are shown, so a number whose carrier is unknown shows no carrier
row rather than an empty one. ``links`` is empty on purpose: this build has no external
phone lookup to link to.
"""

from __future__ import annotations

from typing import Any

import phonenumbers
from phonenumbers import carrier, geocoder

from app.core.identifiers import describe_number

#: libphonenumber's number types by their numeric value, in the words the screens use.
#: The library hands back an enum whose str() is the number, so the value is read, not
#: formatted: mapping the string would call every number "unknown".
LINE_TYPE_KEYS = {
    0: "fixed_line",
    1: "mobile",
    2: "fixed_or_mobile",
    3: "toll_free",
    4: "premium",
    5: "shared_cost",
    6: "voip",
    7: "personal",
    8: "pager",
    9: "uan",
    10: "voicemail",
    99: "unknown",
}

LINE_TYPES = {
    0: "fixed line",
    1: "mobile",
    2: "fixed line or mobile",
    3: "toll free",
    4: "premium rate",
    5: "shared cost",
    6: "voip",
    7: "personal number",
    8: "pager",
    9: "uan",
    10: "voicemail",
    99: "unknown",
}


def phone_panel(e164: str, default_region: str = "EG") -> dict[str, Any]:
    """One number, as the panels render it: the number's own facts, with their limits."""
    facts = describe_number(e164, default_region)
    parsed = phonenumbers.parse(e164, default_region)
    raw = phonenumbers.number_type(parsed)
    kind = int(getattr(raw, "value", raw))

    notes: list[str] = []
    #: The same two notes as catalogue keys, with their values, so an Arabic page says
    #: them in Arabic. ``notes`` keeps the sentences a caller without a catalogue prints.
    note_keys: list[dict[str, Any]] = []
    zones = facts.get("time_zones") or []
    if zones:
        notes.append("Time zones in this number's region: %s." % ", ".join(str(z) for z in zones))
        note_keys.append({"key": "phone_note_timezones", "vars": {"zones": ", ".join(str(z) for z in zones)}})
    notes.append(str(facts["disclaimer"]))
    note_keys.append({"key": "phone_note_disclaimer", "vars": {}})

    return {
        **facts,
        # The panel contract. `country` is the ISO region code the number is registered
        # in; `region` is the area description the reference data gives for its prefix.
        "normalized": facts["e164"],
        "country": facts["region"],
        "region": facts["area_description"],
        # The area name in the other language, from the reference data's own tables: the
        # number's region is a fact, and how it is written is the page's business.
        "region_ar": geocoder.description_for_number(parsed, "ar") or None,
        "line_type": LINE_TYPES.get(kind, "unknown"),
        # The same fact as a catalogue key, so an Arabic page says «موبايل» where the
        # English edition says «mobile»: the word is a label, not a stored value.
        "line_type_key": LINE_TYPE_KEYS.get(kind, "unknown"),
        "carrier": facts["carrier"] or None,
        # The time zone is a property of the number's allocation range, not of where the
        # person holding it is: it is printed with that reading, not as a location.
        "timezone": ", ".join(str(z) for z in zones) or None,
        "valid": phonenumbers.is_valid_number(parsed),
        # Named on its own as well as in the notes, so a screen that prints one field can
        # print the limit with it.
        "disclaimer": str(facts["disclaimer"]),
        "notes": notes,
        "note_keys": note_keys,
        "links": [],
    }


def carrier_and_area(e164: str, default_region: str = "EG") -> dict[str, str | None]:
    """The two facts a reader asks for first, without the panel's plumbing."""
    parsed = phonenumbers.parse(e164, default_region)
    return {
        "carrier": carrier.name_for_number(parsed, "en") or None,
        "area": geocoder.description_for_number(parsed, "en") or None,
    }
