"""Input validation for usernames, emails and phone numbers."""

from __future__ import annotations

import pytest

from app.core.identifiers import (
    describe_number,
    normalize_email,
    normalize_phone,
    normalize_username,
)

pytestmark = pytest.mark.integration


async def test_username_is_normalised_and_stored(client) -> None:  # type: ignore[no-untyped-def]
    response = await client.post("/api/investigations", json={"targets": [{"kind": "username", "value": "@Hisham.Elsayed"}]})

    assert response.status_code == 201
    assert response.json()["targets"][0]["value"] == "Hisham.Elsayed"


async def test_email_is_lower_cased(client) -> None:  # type: ignore[no-untyped-def]
    """An email run is created (gravatar answers for one), and the stored value is lower-cased.

    The normalisation happens before anything is decided about the target, so the value
    the run keeps is the value the checks were planned against.
    """
    response = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "email", "value": "Hisham@Example.COM"}]},
    )

    assert response.status_code == 201, response.text
    assert response.json()["targets"][0]["value"] == "hisham@example.com"


async def test_local_phone_uses_default_region(client) -> None:  # type: ignore[no-untyped-def]
    response = await client.post(
        "/api/investigations", json={"targets": [{"kind": "phone", "value": "01001234567"}]}
    )

    assert response.status_code == 201, response.text
    assert response.json()["targets"][0]["value"] == "+201001234567"


@pytest.mark.parametrize(
    ("kind", "value", "expected_fragment"),
    [
        ("username", "ab", "between 3 and 32"),
        ("username", "has space", "bare handle"),
        ("username", "https://github.com/torvalds", "bare handle"),
        ("username", "-leading-dash", "must start and end"),
        ("email", "not-an-email", "email"),
        ("phone", "12", "phone"),
        ("phone", "not-a-number", "phone"),
    ],
)
async def test_invalid_values_are_rejected_with_field_detail(  # type: ignore[no-untyped-def]
    client, kind: str, value: str, expected_fragment: str
) -> None:
    response = await client.post("/api/investigations", json={"targets": [{"kind": kind, "value": value}]})

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["request_id"]
    detail = error["details"][0]
    assert detail["field"].startswith("targets.0")
    assert expected_fragment in detail["message"].lower()


async def test_unknown_target_kind_is_rejected(client) -> None:  # type: ignore[no-untyped-def]
    response = await client.post("/api/investigations", json={"targets": [{"kind": "ip", "value": "1.2.3.4"}]})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_empty_target_list_is_rejected(client) -> None:  # type: ignore[no-untyped-def]
    response = await client.post("/api/investigations", json={"targets": []})

    assert response.status_code == 422


async def test_duplicate_targets_are_rejected(client) -> None:  # type: ignore[no-untyped-def]
    payload = {"targets": [{"kind": "username", "value": "torvalds"}, {"kind": "username", "value": "torvalds"}]}
    response = await client.post("/api/investigations", json=payload)

    assert response.status_code == 422
    assert "duplicate" in response.json()["error"]["details"][0]["message"].lower()


async def test_unexpected_field_is_rejected(client) -> None:  # type: ignore[no-untyped-def]
    payload = {"targets": [{"kind": "username", "value": "torvalds"}], "secret": "x"}
    response = await client.post("/api/investigations", json=payload)

    assert response.status_code == 422


async def test_too_many_targets_is_a_bad_request(client) -> None:  # type: ignore[no-untyped-def]
    payload = {"targets": [{"kind": "username", "value": f"user{index}"} for index in range(6)]}
    response = await client.post("/api/investigations", json=payload)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "bad_request"
    assert response.json()["error"]["details"]["max_targets"] == 5


def test_normalisers_are_directly_testable() -> None:
    assert normalize_username("  torvalds  ") == "torvalds"
    assert normalize_email("A.User+tag@Example.org") == "a.user+tag@example.org"
    assert normalize_phone("+20 100 123 4567") == "+201001234567"


def test_phone_metadata_carries_the_offline_disclaimer() -> None:
    described = describe_number("+201001234567")

    assert described["region"] == "EG"
    assert described["source"] == "libphonenumber offline metadata"
    assert "Not a real-time carrier lookup" in str(described["disclaimer"])
