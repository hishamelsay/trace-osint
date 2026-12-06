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
    assert body["phone"]["normalized"] == "+201012345678"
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
