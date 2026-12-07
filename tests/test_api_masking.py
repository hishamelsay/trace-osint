"""What a JSON response says about the identifier it is about.

A response anyone can read is a directory, and the history page has shortened phone
numbers and email addresses since it was written. The API is the same list in another
shape, so it shortens them the same way: a phone number keeps a third of its digits at
each end, an email address keeps one letter and its domain, and a username is shown as
it is. The run page and the report still name the identifier in full, because a report
that will not say what it is about is useless.
"""

from __future__ import annotations

from httpx import AsyncClient

API = "/api/investigations"
PHONE = "+201012345678"
SHORT_PHONE = "+2010...5678"
EMAIL = "someone@example.com"
SHORT_EMAIL = "s***@example.com"


async def _create(client: AsyncClient, kind: str, value: str) -> dict:
    created = await client.post(API, json={"targets": [{"kind": kind, "value": value}]})
    assert created.status_code == 201, created.text
    return created.json()


async def test_the_list_shortens_a_phone_number(client: AsyncClient) -> None:
    created = await _create(client, "phone", PHONE)

    body = (await client.get(API)).json()

    row = next(item for item in body["items"] if item["id"] == created["id"])
    assert row["targets"][0]["value"] == SHORT_PHONE


async def test_the_detail_shortens_an_email_address(client: AsyncClient) -> None:
    created = await _create(client, "email", EMAIL)

    body = (await client.get(f"{API}/{created['id']}")).json()

    assert body["targets"][0]["value"] == SHORT_EMAIL


async def test_a_username_is_not_shortened(client: AsyncClient) -> None:
    created = await _create(client, "username", "octocat")

    listed = (await client.get(API)).json()["items"][0]
    detail = (await client.get(f"{API}/{created['id']}")).json()

    assert listed["targets"][0]["value"] == "octocat"
    assert detail["targets"][0]["value"] == "octocat"


async def test_the_run_page_still_names_the_identifier_in_full(client: AsyncClient) -> None:
    """Masking a directory must not hide the subject of the run it links to."""
    created = await _create(client, "phone", PHONE)

    page = await client.get(f"/investigations/{created['id']}")

    assert page.status_code == 200
    assert PHONE in page.text


async def test_the_scan_endpoint_shortens_its_target(client: AsyncClient) -> None:
    created = await _create(client, "phone", PHONE)

    body = (await client.get(f"/api/scan/{created['id']}")).json()

    assert body["target"] == SHORT_PHONE


async def test_a_task_row_carries_a_shortened_target() -> None:
    """The row-per-check endpoint names the target too, so it is shortened there as well."""
    from app.api.routers.investigations import _masked_target

    assert _masked_target({"kind": "phone", "value": PHONE}) == {
        "kind": "phone",
        "value": SHORT_PHONE,
    }
