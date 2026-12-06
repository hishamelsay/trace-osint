"""A run that asks nobody anything must say so, and must not be created at all.

2026-12-05: an email target was accepted, a run was created, and the page then
said "Finished: 0 of 0 checks." while a progress banner claimed the run was still
going. Nothing could answer for an email address, so the honest outcome is to
refuse the run up front, and, for any run that still ends up with no checks, to
state that fact instead of a score.
"""

from __future__ import annotations

import json
import re

import pytest
from sqlalchemy import update

from app.db.models import Source
from httpx import AsyncClient

from app.core.states import InvestigationStatus, TargetKind
from app.db.repositories import InvestigationRepository, TargetSpec
from app.db.session import Database

BANNER = re.compile(r'<div class="band" id="live-banner".*?</div>\s*</div>', re.S)


def banner(html: str) -> str:
    """The visible progress band only: the script bundle also carries the running words."""
    match = BANNER.search(html)
    assert match is not None, "the live page has no banner"
    return match.group(0)


NOTHING_HEAD = "Nothing was checked."
NOTHING_BODY = "No admitted platform can answer for this kind of identifier"


async def make_quiet_run(db: Database, *, status: str = "completed") -> str:
    """A run whose only target no admitted platform can answer for."""
    async with db.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.create(
            [TargetSpec(kind=TargetKind.EMAIL, value="person@example.com")], label="quiet run"
        )
        await investigations.set_status(investigation.id, InvestigationStatus(status))
        return investigation.id


async def _turn_every_source_off(db) -> None:  # type: ignore[no-untyped-def]
    async with db.transaction() as session:
        await session.execute(update(Source).values(enabled=False))


async def test_a_run_is_refused_before_it_exists_when_nothing_can_answer(
    client: AsyncClient, db
) -> None:  # type: ignore[no-untyped-def]
    """The API says why, and leaves no run behind.

    A phone number is no longer refused on its own: the offline panel is its result, so
    a phone-only run is created and completes (see ``tests/test_phone_only_run.py``).
    The refusal keeps the case that truly has no answer, which is no admitted platform
    and no panel: here every source is switched off.
    """
    await _turn_every_source_off(db)
    response = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "username", "value": "octocat"}]},
    )

    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["code"] == "bad_request"
    assert NOTHING_BODY in error["message"]
    assert error["details"]["kinds"] == ["username"]
    assert error["details"]["admitted_platforms"] == 0

    listed = await client.get("/api/investigations")
    assert listed.json()["total"] == 0


@pytest.mark.parametrize("kind,value", [("email", "person@example.com"), ("username", "octocat")])
async def test_every_unanswerable_kind_is_refused(
    client: AsyncClient, db, kind: str, value: str
) -> None:  # type: ignore[no-untyped-def]
    await _turn_every_source_off(db)
    response = await client.post("/api/investigations", json={"targets": [{"kind": kind, "value": value}]})

    assert response.status_code == 400, response.text
    assert response.json()["error"]["details"]["kinds"] == [kind]


async def test_a_username_run_is_still_created(client: AsyncClient) -> None:
    """The normal path is untouched."""
    response = await client.post(
        "/api/investigations", json={"targets": [{"kind": "username", "value": "octocat"}]}
    )

    assert response.status_code == 201, response.text
    assert response.json()["targets"][0]["kind"] == "username"


async def test_a_mixed_run_is_created_because_something_can_answer(
    client: AsyncClient,
) -> None:
    response = await client.post(
        "/api/investigations",
        json={
            "targets": [
                {"kind": "username", "value": "octocat"},
                {"kind": "email", "value": "person@example.com"},
            ]
        },
    )

    assert response.status_code == 201, response.text


async def test_the_live_page_of_a_run_that_asked_nothing_states_the_fact(
    client: AsyncClient, db: Database
) -> None:
    investigation_id = await make_quiet_run(db)

    response = await client.get(f"/investigations/{investigation_id}/live")

    assert response.status_code == 200, response.text
    text = response.text
    assert NOTHING_HEAD in text
    assert NOTHING_BODY in text
    # Nothing is in progress and nothing is partial, so nothing may say so.
    band = banner(text)
    assert NOTHING_HEAD in band
    assert "Run in progress" not in band
    assert "Results are partial" not in band
    assert "Finished: 0 of 0" not in text
    # The not-asked note is for a run that is still going; this one has ended.
    assert "not everything running now" not in text


async def test_the_live_page_of_a_running_run_still_says_it_is_running(
    client: AsyncClient, db: Database
) -> None:
    investigation_id = await make_quiet_run(db, status="running")

    response = await client.get(f"/investigations/{investigation_id}/live")

    assert response.status_code == 200, response.text
    band = banner(response.text)
    assert "Run in progress" in band
    assert NOTHING_HEAD not in band


async def test_the_report_page_of_a_run_that_asked_nothing_states_the_fact(
    client: AsyncClient, db: Database
) -> None:
    investigation_id = await make_quiet_run(db)

    response = await client.get(f"/investigations/{investigation_id}")

    assert response.status_code == 200, response.text
    assert NOTHING_HEAD in response.text
    assert NOTHING_BODY in response.text
    assert "out of 0 checks" not in response.text
    assert "Run in progress" not in response.text


async def test_the_document_of_a_run_that_asked_nothing_states_the_fact(
    client: AsyncClient, db: Database
) -> None:
    investigation_id = await make_quiet_run(db)

    response = await client.get(f"/investigations/{investigation_id}/document")

    assert response.status_code == 200, response.text
    assert NOTHING_HEAD in response.text
    assert "out of 0 checks" not in response.text


# ---------------------------------------------------------- no placeholder ever reaches the screen


def test_no_string_carries_a_plural_placeholder() -> None:
    """A "(s)" is a placeholder the interface never resolved. The catalogue has none."""
    from app.web.i18n.en import STRINGS

    blob = json.dumps(STRINGS)
    assert "(s)" not in blob


def test_the_no_answer_band_pluralises_like_the_report_page() -> None:
    from app.web.i18n.en import STRINGS

    js = STRINGS["js"]
    assert js["banner_noanswer_one"].format(bad=1) == "Complete, but 1 check gave no answer."
    assert js["banner_noanswer_other"].format(bad=3) == "Complete, but 3 checks gave no answer."
    # The head the server renders uses the same plural pair as the report page.
    assert STRINGS["banner_noanswer_head"].format(n=1, noun="check") == (
        "Complete, but 1 check gave no answer."
    )
    assert STRINGS["banner_noanswer_head"].format(n=3, noun="checks") == (
        "Complete, but 3 checks gave no answer."
    )


SCRIPT = re.compile(r"<script\b.*?</script>", re.S)
STYLE = re.compile(r"<style\b.*?</style>", re.S)


async def test_no_page_leaves_a_placeholder_on_screen(client: AsyncClient, db: Database) -> None:
    """Every screen, with a run that has answers: no stray brace, no "(s)"."""
    from app.core.states import FindingState
    from tests.test_pages import make_run

    first = await make_run(db, [("github", FindingState.FOUND), ("gitlab", FindingState.NOT_FOUND)])
    second = await make_run(db, [("github", FindingState.NOT_FOUND), ("gitlab", FindingState.UNKNOWN)])
    quiet = await make_quiet_run(db)

    pages = [
        "/",
        "/investigations",
        f"/investigations/{first}",
        f"/investigations/{first}/live",
        f"/investigations/{first}/audit",
        f"/investigations/{first}/document",
        f"/investigations/{quiet}",
        f"/investigations/{quiet}/live",
        f"/investigations/{quiet}/document",
        f"/diff?a={first}&b={second}",
    ]
    for path in pages:
        response = await client.get(path, follow_redirects=True)
        assert response.status_code == 200, path
        visible = STYLE.sub("", SCRIPT.sub("", response.text))
        assert "(s)" not in visible, path
        assert "{" not in visible, path
