"""The phone panel: what a number itself shows, and the limits of that (Decision B).

Held here: the line type is read from libphonenumber's value and not its string form,
an invalid number says so instead of showing half a panel, and the disclaimer travels
with every answer because none of this is a live lookup.
"""

from __future__ import annotations

from httpx import AsyncClient

from app.results.phone import phone_panel

PANEL_KEYS = {
    "normalized",
    "country",
    "region",
    "line_type",
    "carrier",
    "timezone",
    "valid",
    "disclaimer",
    "notes",
    "links",
}


def test_an_egyptian_mobile_shows_its_country_area_type_and_carrier() -> None:
    """The number's own facts, in the words the panel prints."""
    panel = phone_panel("+201012345678")

    assert PANEL_KEYS <= set(panel)
    assert panel["normalized"] == "+201012345678"
    assert panel["country"] == "EG"
    assert panel["region"] == "Egypt"
    assert panel["line_type"] == "mobile"
    assert panel["carrier"] == "Vodafone"
    assert panel["timezone"] == "Africa/Cairo"
    assert panel["valid"] is True
    assert panel["links"] == []
    assert any("libphonenumber" in note for note in panel["notes"])
    # The limit is a field of its own, not only a note, so any screen can print it.
    assert "Not a real-time carrier lookup" in panel["disclaimer"]


def test_a_fixed_line_is_not_called_mobile() -> None:
    """The line type is read from the library's value, so a landline reads as one."""
    panel = phone_panel("+442071838750")

    assert panel["country"] == "GB"
    assert panel["region"] == "London"
    assert panel["line_type"] == "fixed line"


def test_a_number_that_is_not_valid_says_so_and_shows_no_area() -> None:
    """Half a panel would be worse than none: the invalid case is explicit."""
    panel = phone_panel("+2012345")

    assert panel["valid"] is False
    assert panel["line_type"] == "unknown"
    assert panel["region"] is None
    assert panel["carrier"] is None


async def test_a_phone_scan_carries_the_panel_and_its_disclaimer(client: AsyncClient) -> None:
    """The scan screen gets the same shape the report renders, disclaimer included."""
    created = await client.post("/api/scan", json={"target": "+201012345678", "consent": True})
    assert created.status_code == 202, created.text

    body = (await client.get("/api/scan/%s" % created.json()["id"])).json()

    assert body["kind"] == "phone"
    assert PANEL_KEYS <= set(body["phone"])
    assert body["phone"]["normalized"] == "+2010...5678", "the scan view shortens the number it prints"
    assert body["phone"]["line_type"] == "mobile"
    assert body["phone"]["disclaimer"]


async def test_a_username_scan_has_no_phone_block_at_all(client: AsyncClient) -> None:
    """Absent, not null: there is no number, so there is no panel to leave empty."""
    created = await client.post("/api/scan", json={"target": "octocat", "consent": True})

    body = (await client.get("/api/scan/%s" % created.json()["id"])).json()

    assert "phone" not in body


async def test_the_report_document_carries_the_time_zone_and_the_limit(
    client: AsyncClient,
) -> None:
    """The exported report says what the number shows and what that is worth.

    A phone-only run is refused before it exists (nothing admitted can check a number),
    so the number travels beside a username here: the panel is the run's own statement
    about the number, not a check of it.
    """
    created = await client.post(
        "/api/investigations",
        json={
            "targets": [
                {"kind": "username", "value": "octocat"},
                {"kind": "phone", "value": "+201012345678"},
            ]
        },
    )
    assert created.status_code == 201, created.text
    page = await client.get(f"/investigations/{created.json()['id']}/document")
    assert page.status_code == 200, page.text
    body = page.text
    assert "Phone analysis" in body
    assert "Time zone" in body
    assert "Africa/Cairo" in body
    assert "Not a real-time carrier lookup" in body


async def test_the_scan_route_carries_the_same_panel_the_pages_print(client: AsyncClient) -> None:
    """One panel, one shape: the scan API is where a phone scan reads it."""
    created = await client.post("/api/scan", json={"target": "+201012345678", "consent": True})
    assert created.status_code == 202, created.text
    body = (await client.get("/api/scan/%s" % created.json()["id"])).json()
    assert body["phone"]["timezone"] == "Africa/Cairo"
    assert body["phone"]["country"] == "EG"
    assert "Not a real-time carrier lookup" in body["phone"]["disclaimer"]


def test_the_panel_offers_the_same_notes_in_the_page_language() -> None:
    """The two notes are sentences, so they are keys the page fills, not English text."""
    from app.results.phone import phone_panel
    from app.web.i18n import ar, en

    panel = phone_panel("+201000000000")
    keys = [n["key"] for n in panel["note_keys"]]
    assert keys == ["phone_note_timezones", "phone_note_disclaimer"]
    for key in keys:
        assert key in en.STRINGS and key in ar.STRINGS, key
        assert en.STRINGS[key] != ar.STRINGS[key], key
    # the English sentences are still there for a caller with no catalogue
    assert panel["notes"][0].startswith("Time zones in this number's region:")


def test_the_area_name_is_offered_in_both_languages() -> None:
    """The region is a fact; how it is written comes from the reference data's tables."""
    from app.results.phone import phone_panel

    panel = phone_panel("+201000000000")
    assert panel["region"] == "Egypt"
    assert panel["region_ar"] == "مصر"


async def test_the_page_says_the_notes_and_the_area_in_its_own_language(client, db) -> None:  # type: ignore[no-untyped-def]
    """On ?lang=ar the panel's two notes and the area name are Arabic, not English.

    The notes are sentences and the area name is reference data, so both have to be
    chosen for the page's language. Latin words left in an Arabic panel show up here.
    """
    created = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "phone", "value": "+201000000000"}]},
    )
    assert created.status_code == 201, created.text
    path = f"/investigations/{created.json()['id']}"

    arabic = await client.get(f"{path}?lang=ar")
    assert arabic.status_code == 200, arabic.text
    body = arabic.text
    assert "مصر" in body
    assert "المناطق الزمنية في منطقة الرقم ده" in body
    assert "دي بيانات مرجعية من libphonenumber" in body
    for english in (
        "Time zones in this number",
        "Offline libphonenumber reference data",
        ">Egypt<",
    ):
        assert english not in body, english

    # the language sticks on the session, so the English page is asked for by name
    english_page = await client.get(f"{path}?lang=en")
    text = english_page.text
    assert ">Egypt<" in text
    # the catalogue's apostrophe is escaped in the markup, so the note is matched in two parts
    assert "Time zones in this number" in text and "region: Africa/Cairo." in text
    assert "Offline libphonenumber reference data" in text
    assert "مصر" not in text


async def test_the_number_is_laid_out_left_to_right_on_an_arabic_page(client, db) -> None:  # type: ignore[no-untyped-def]
    """A leading "+" is a neutral character: in a right-to-left line it moves to the end.

    The number cell and the target in the heading are marked as left-to-right runs, and
    the stylesheet gives that class its meaning, so the number reads as the same number.
    """
    from pathlib import Path

    created = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "phone", "value": "+201000000000"}]},
    )
    body = (await client.get(f"/investigations/{created.json()['id']}?lang=ar")).text
    assert '<dd class="mono ltr">+201000000000</dd>' in body
    assert '<span class="mono ltr">+201000000000</span>' in body

    css = Path("app/web/static/trace.css").read_text(encoding="utf-8")
    assert ".ltr{unicode-bidi:isolate;direction:ltr}" in css
