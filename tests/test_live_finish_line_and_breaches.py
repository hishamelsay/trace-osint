"""What a finished email run says on the live screen.

Two things were wrong on ``/investigations/{id}/live``, and both are pinned here.

The first: the line a run ends with printed the placeholder itself - "out of 1
{checks}" - because the script filled ``ok``, ``bad`` and ``total`` and never filled
the counted noun. The noun is now read from the same plural table the server uses,
in both languages, and a test compares the placeholders the sentence names with the
ones the script passes, so a new placeholder cannot reach the screen unfilled again.

The second: the breach panel lived only on the report page, so a reader who stopped
on the live screen saw the platform counts and concluded there was no result. A
finished run now carries the same panel, built by the same builder, plus a line that
says what an email run actually asks - which is what makes a total of one read as a
total rather than as a fault.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.core.states import InvestigationStatus, TargetKind
from app.db.repositories import InvestigationRepository, TargetSpec
from app.db.session import Database
from app.web.i18n import ar, catalogue, en
from app.web import pages as pages_module

SCRIPT = Path("app/web/static/live.js").read_text(encoding="utf-8")
#: The call that builds the finished line, and the words it names.
FINISHED_CALL = re.compile(r't\("ended_complete",\s*\{([^}]*)\}\)')
I18N_PAYLOAD = re.compile(
    r'<script type="application/json" id="i18n">(.*?)</script>', re.S
)

FOUND = {
    "state": "found",
    "count": 2,
    "items": [{"name": "Adobe", "date": "2013-10-04"}, {"name": "Trello", "date": "2024-01-16"}],
    "source": "XposedOrNot",
}
CLEAN = {"state": "not_found", "count": 0, "items": [], "source": "XposedOrNot"}
UNREAD = {"state": "unknown", "count": None, "items": [], "source": "XposedOrNot"}


# ------------------------------------------------------------------ the line a run ends with


def test_the_finished_line_names_only_placeholders_the_script_fills() -> None:
    """The bug was a placeholder nobody filled. Every name in the sentence is passed."""
    call = FINISHED_CALL.search(SCRIPT)
    assert call is not None, "live.js no longer builds the finished line with ended_complete"
    passed = set(re.findall(r"(\w+)\s*:", call.group(1)))
    for lang in ("en", "ar"):
        line = catalogue(lang)["strings"]["js"]["ended_complete"]
        named = set(re.findall(r"\{(\w+)\}", line))
        assert named, f"the {lang} line has no placeholders at all, which cannot be right"
        assert named <= passed, f"the {lang} line names {sorted(named - passed)} and the script never fills it"


def test_the_finished_line_prints_the_number_and_its_noun() -> None:
    """Formatted the way the page formats it, the sentence carries a number, not a brace."""
    js = catalogue("en")["strings"]["js"]
    line = js["ended_complete"].format(ok=1, bad=0, total_phrase="1 check")
    assert line == (
        "Scan complete: 1 answered, 0 could not be checked or did not finish, out of 1 check."
    )
    assert "{" not in line and "}" not in line

    arabic = catalogue("ar")["strings"]["js"]["ended_complete"]
    line_ar = arabic.format(ok=1, bad=0, total_phrase="فحص واحد")
    assert "{" not in line_ar and "}" not in line_ar
    # Arabic carries one and two in the word itself, so the phrase must not repeat the numeral.
    assert "فحص واحد" in line_ar and "1 فحص" not in line_ar


@pytest.mark.parametrize("module", [en, ar])
def test_the_script_pluralises_from_the_same_table_as_the_server(module) -> None:  # type: ignore[no-untyped-def]
    """One plural table per language: the script cannot form a noun the page would not."""
    js = catalogue(module.LANG)["strings"]["js"]
    assert tuple(js["check_forms"]) == module.PLURALS["check"]


# ------------------------------------------------------------------ the panel on the live page


@pytest.fixture
def panel(monkeypatch):  # type: ignore[no-untyped-def]
    """The email panel the live page renders, and a count of how often it was built."""
    state: dict = {"calls": 0, "breaches": FOUND}

    async def fake(targets):  # type: ignore[no-untyped-def]
        state["calls"] += 1
        return {
            "email": {"normalized": "person@example.com", "breaches": state["breaches"]},
            "phone": None,
        }

    monkeypatch.setattr(pages_module, "panels_for", fake)
    return state


async def make_email_run(db: Database, *, status: str = "completed") -> str:
    async with db.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.create(
            [TargetSpec(kind=TargetKind.EMAIL, value="person@example.com")], label="email run"
        )
        await investigations.set_status(investigation.id, InvestigationStatus(status))
        return investigation.id


def i18n_of(html: str) -> dict:
    match = I18N_PAYLOAD.search(html)
    assert match is not None, "the page carries no script catalogue"
    return json.loads(match.group(1))


async def test_a_finished_email_run_shows_its_breaches_on_the_live_page(
    client: AsyncClient, db: Database, panel
) -> None:  # type: ignore[no-untyped-def]
    """The panel the report page shows is on the screen the reader is standing on."""
    investigation_id = await make_email_run(db)

    response = await client.get(f"/investigations/{investigation_id}/live")

    assert response.status_code == 200, response.text
    text = response.text
    assert 'id="live-breaches"' in text
    assert "Known breaches: Found in known breaches" in text
    assert "(2)" in text
    assert "Adobe" in text and "2013-10-04" in text
    assert "Trello" in text and "2024-01-16" in text
    # The panel says where it came from and what it does not cover.
    assert "XposedOrNot" in text
    # The link to the report is still the way to the rest of it.
    assert f'href="/investigations/{investigation_id}"' in text


async def test_the_live_page_says_what_an_email_run_asks(
    client: AsyncClient, db: Database, panel
) -> None:  # type: ignore[no-untyped-def]
    """A total of one is only honest if the page says what that one check was."""
    investigation_id = await make_email_run(db)

    response = await client.get(f"/investigations/{investigation_id}/live")

    assert response.status_code == 200, response.text
    assert 'id="live-email-scope"' in response.text
    assert "platforms that ask for a username do not apply" in response.text
    assert "Gravatar" in response.text


async def test_a_running_email_run_builds_no_panel(
    client: AsyncClient, db: Database, panel
) -> None:  # type: ignore[no-untyped-def]
    """While the run goes there is nothing to add, and the builders make network calls."""
    investigation_id = await make_email_run(db, status="running")

    response = await client.get(f"/investigations/{investigation_id}/live")

    assert response.status_code == 200, response.text
    assert panel["calls"] == 0
    assert 'id="live-breaches"' not in response.text
    # The line about what an email run asks is useful before the end, not after it.
    assert 'id="live-email-scope"' in response.text


@pytest.mark.parametrize(
    "breaches,expected",
    [
        (CLEAN, "Known breaches: No known breaches"),
        (UNREAD, "Known breaches: Could not check"),
    ],
)
async def test_the_panel_says_a_clean_or_an_unread_result(
    client: AsyncClient, db: Database, panel, breaches: dict, expected: str
) -> None:  # type: ignore[no-untyped-def]
    """A result that could not be read is never shown as a clean one."""
    panel["breaches"] = breaches
    investigation_id = await make_email_run(db)

    response = await client.get(f"/investigations/{investigation_id}/live")

    assert response.status_code == 200, response.text
    assert expected in response.text
    assert 'id="live-breaches"' in response.text
    assert "<tbody>" not in response.text.split('id="live-breaches"')[1].split("</section>")[0]


async def test_the_arabic_live_page_says_it_in_arabic(
    client: AsyncClient, db: Database, panel
) -> None:  # type: ignore[no-untyped-def]
    """Both the panel and the finished line are this language's words, not English ones."""
    investigation_id = await make_email_run(db)

    response = await client.get(f"/investigations/{investigation_id}/live?lang=ar")

    assert response.status_code == 200, response.text
    text = response.text
    assert "التسريبات" in text and "اتلاقت تسريبات" in text
    assert "المنصّات اللي بتسأل يوزرنيم مش بتنطبق عليه" in text
    payload = i18n_of(text)
    assert payload["ended_complete"].startswith("الفحص خلص")
    assert payload["check_forms"] == list(ar.PLURALS["check"])
    # The sentence the script prints carries no unresolved placeholder in this language either.
    assert "{" not in payload["ended_complete"].replace("{ok}", "").replace(
        "{bad}", ""
    ).replace("{total_phrase}", "")


async def test_the_english_live_page_carries_the_english_forms(
    client: AsyncClient, db: Database, panel
) -> None:  # type: ignore[no-untyped-def]
    investigation_id = await make_email_run(db)

    response = await client.get(f"/investigations/{investigation_id}/live")

    payload = i18n_of(response.text)
    assert payload["check_forms"] == ["check", "checks"]
    assert "out of {total_phrase}" in payload["ended_complete"]


# ------------------------------------------------------------------ a finished run stops


def _handler(name: str) -> str:
    match = re.search(r'es\.addEventListener\("%s".*?\n  \}\);' % name, SCRIPT, re.S)
    assert match is not None, f"live.js has no {name} handler"
    return match.group(0)


def test_a_finished_run_stops_instead_of_reloading_itself() -> None:
    """The page used to reload itself every 1.5 s after done, forever.

    The stream replays snapshot and done for a run that has ended, the handler scheduled
    a reload, and the reloaded page did the same. The handler now closes the stream,
    stops the staleness timer and schedules nothing.
    """
    done = _handler("done")
    assert "es.close()" in done
    assert "clearInterval(staleTimer)" in done
    assert "setTimeout" not in done
    assert "reload" not in done
    # Nothing in this script may reload the document or defer work to a later tick.
    assert "location.reload" not in SCRIPT
    assert "setTimeout" not in SCRIPT


def test_the_last_read_of_the_page_happens_once_and_not_on_a_timer() -> None:
    """The rows and the breach panel are server-rendered after the run; one fetch brings them in."""
    match = re.search(r"function settle\(\).*?\n  \}", SCRIPT, re.S)
    assert match is not None, "live.js has no settle step"
    body = match.group(0)
    assert body.count("fetch(") == 1
    assert "setInterval" not in body and "setTimeout" not in body
    # It reads this page, and it replaces the screen in place rather than navigating.
    assert "window.location.href" in body
    assert 'getElementById("live")' in body


# ------------------------------------------------- the result, not just the raw table


@pytest.mark.parametrize("lang", ["en", "ar"])
async def test_a_finished_run_ends_by_answering(
    client: AsyncClient, db: Database, panel, lang: str
) -> None:  # type: ignore[no-untyped-def]
    """The screen used to stop on the raw table when the run ended.

    A reader who waited here for a result got the audit of how it was reached and no
    answer: no counts, no list of what was found, and no obvious way into the report.
    """
    investigation_id = await make_email_run(db)
    strings = catalogue(lang)["strings"]
    suffix = "" if lang == "en" else "?lang=" + lang

    response = await client.get(f"/investigations/{investigation_id}/live{suffix}")
    text = response.text

    # The counters strip is untouched; the answer sits beside it as a button.
    assert 'id="live-found"' in text
    assert 'class="stats" style="--n:4"' in text
    assert strings["found"] in text
    # Opening it lists the sites in place: no navigation, no second page.
    assert '<details class="found-drawer"' in text
    # The way into the report is a button on the page, carrying the language with it.
    assert f'href="/investigations/{investigation_id}{suffix}"' in text


async def test_the_live_page_keeps_the_language_it_was_opened_in(
    client: AsyncClient, db: Database, panel
) -> None:  # type: ignore[no-untyped-def]
    """A link that drops ?lang= lands the reader in the English edition."""
    investigation_id = await make_email_run(db)

    text = (await client.get(f"/investigations/{investigation_id}/live?lang=ar")).text

    assert 'dir="rtl"' in text
    # Every link this screen offers back into the site keeps the language.
    for href in re.findall(r'href="(/investigations[^"]*)"', text):
        assert "lang=ar" in href, href


# --------------------------------------------- a number is analysed, not looked up


async def make_phone_run(db: Database) -> str:
    async with db.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.create(
            [TargetSpec(kind=TargetKind.PHONE, value="+12025550100")], label="phone run"
        )
        await investigations.set_status(investigation.id, InvestigationStatus("completed"))
        return investigation.id


@pytest.mark.parametrize("lang", ["en", "ar"])
async def test_a_phone_run_shows_its_analysis_instead_of_an_empty_state(
    client: AsyncClient, db: Database, lang: str
) -> None:  # type: ignore[no-untyped-def]
    """A number asks no platform, so this screen said "Nothing was checked" over four zeroes.

    The user read that as a fault. The number's own analysis is the result, and it is
    already in the report: it is on this screen now, with the report and the exports.
    """
    investigation_id = await make_phone_run(db)
    strings = catalogue(lang)["strings"]
    suffix = "" if lang == "en" else "?lang=" + lang

    text = (await client.get(f"/investigations/{investigation_id}/live{suffix}")).text

    assert 'id="live-phone"' in text
    assert strings["phone_h"] in text
    assert strings["phone_country"] in text and strings["phone_line"] in text
    # The line type is the word, not the stored code.
    assert strings["phone_type_mobile"] in text
    # It says what it is instead of claiming nothing happened.
    assert strings["live_phone_head"] in text
    assert strings["live_phone_note"] in text
    # And the ways out: the report, and both exports in this language.
    assert f'href="/investigations/{investigation_id}{suffix}"' in text
    assert f"/export?format=html&lang={lang}" in text
    assert f"/export?format=pdf&lang={lang}" in text


async def test_the_live_table_scrolls_instead_of_widening_the_page(
    client: AsyncClient, db: Database, panel
) -> None:  # type: ignore[no-untyped-def]
    """Five columns of checks are wider than a 390px phone.

    The table pushed the whole page to 395px on a 390px screen; in a scroll container it
    scrolls on its own and the page stays put.
    """
    investigation_id = await make_email_run(db)

    text = (await client.get(f"/investigations/{investigation_id}/live")).text

    assert 'class="doc-table-wrap"' in text
    assert text.index('class="doc-table-wrap"') < text.index('id="tasks"')
