"""The Arabic edition says everything the English one says.

The catalogue falls back to English for a key it does not carry, which keeps a
half-translated screen from breaking and is also how English words end up inside an
Arabic page: the fallback is invisible in the code and very visible on the page. The
list of runs printed "Scan history", "asked by", "Open", "Delete" and "Compare two
runs" in English; the method page printed its self-check line in English inside an
Arabic paragraph; the search card refused an empty box in English.

These tests close that gap and keep it closed:

* every key either catalogue has, the other one has too - the top-level strings and the
  script table the browser reads;
* every key every template names exists in both languages, partials included;
* the pages a reader lands on are checked for the English words that used to be there.

A page that only carries a key by falling back is not translated, so the first test is
the one that matters: it fails before a reader can meet an English word.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.core.states import InvestigationStatus, TargetKind
from app.db.repositories import InvestigationRepository, TargetSpec
from app.db.session import Database
from app.web.i18n import ar, en

TEMPLATES = Path("app/web/templates")

KEY = re.compile(r"S\[['\"]([a-z0-9_]+)['\"]\]")
#: The English words the Arabic pages printed through the fallback, each one a string
#: this repository used to carry in English only. A page that prints one of them again
#: is a page that has fallen back.
LEAKED = (
    "Scan history",
    "asked by",
    "nobody was named",
    "Compare two runs",
    "Every investigation on this server is listed",
    "No investigations yet",
    "Nothing here",
    "This page does not exist",
    "Start a new scan",
    "Base run",
    "Watch live",
    "checked ",
    "verified within",
    "left out of the plan",
    "Could not check",
    "Copy link",
    "Why this confidence",
    "Does not cover",
)


def _keys(text: str) -> set[str]:
    return set(KEY.findall(text))


def test_every_string_in_one_catalogue_is_in_the_other() -> None:
    """Neither edition may fall back, in the page strings or in the script table.

    The other direction is not required: Arabic composes its own audit summaries under
    ``audit_investigation.<action>`` keys English does not need, because English prints the
    summary the server recorded. What matters is that no key English carries is missing.
    """
    assert sorted(set(en.STRINGS) - set(ar.STRINGS)) == [], "Arabic falls back to English"
    assert sorted(set(en.STRINGS["js"]) - set(ar.STRINGS["js"])) == [], (
        "the browser's messages fall back to English"
    )


@pytest.mark.parametrize("template", sorted(p.name for p in TEMPLATES.glob("*.html")))
def test_every_key_a_template_names_exists_in_both_languages(template: str) -> None:
    """Every template, partials included: the list, the compare screen, the audit, the 404."""
    keys = _keys((TEMPLATES / template).read_text(encoding="utf-8"))
    assert keys, f"{template} names no strings at all, which cannot be right"
    assert sorted(k for k in keys if k not in en.STRINGS) == [], f"{template} names a key English lacks"
    assert sorted(k for k in keys if k not in ar.STRINGS) == [], f"{template} would fall back to English"


def test_the_keys_the_script_reads_are_in_both_tables() -> None:
    """app.js and live.js name their messages as plain strings; each one is a key."""
    for script in ("app.js", "live.js"):
        text = (Path("app/web/static") / script).read_text(encoding="utf-8")
        named = set(re.findall(r'(?<![A-Za-z0-9_])t\(\s*"([a-z0-9_]+)"', text))
        # A key the script builds by concatenation ("k_" + the detected kind) is a prefix,
        # not a key; the words it completes to are checked below.
        named = {key for key in named if not key.endswith("_")}
        missing = sorted(
            key for key in named if key not in en.STRINGS["js"] or key not in ar.STRINGS["js"]
        )
        assert missing == [], f"{script} names {missing}, which a catalogue does not carry"
    # The kind tag is built from the detected kind, so its three words are named in the
    # script as one prefix and reach the page as k_username, k_email and k_phone.
    for key in ("k_username", "k_email", "k_phone"):
        assert key in en.STRINGS["js"] and key in ar.STRINGS["js"], key


def _text(markup: str) -> str:
    import html as html_module

    body = re.sub(r"(?s)<(script|style)\b.*?</\1>", " ", markup)
    return re.sub(r"\s+", " ", html_module.unescape(re.sub(r"(?s)<[^>]+>", " ", body)))


@pytest.mark.parametrize("path", ["/", "/method", "/statistics", "/investigations"])
async def test_no_arabic_page_prints_the_english_fallback(client: AsyncClient, path: str) -> None:
    """The four pages a reader moves between, read as Arabic and as text."""
    page = await client.get(path, params={"lang": "ar"})

    assert page.status_code == 200, page.text
    assert 'lang="ar"' in page.text
    text = _text(page.text)
    leaked = [word for word in LEAKED if word in text]
    assert leaked == [], f"{path} in Arabic still prints {leaked}"


async def test_the_history_page_speaks_arabic(client: AsyncClient, db: Database) -> None:
    """The page that listed every run in English words under an Arabic heading."""
    async with db.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.create(
            [TargetSpec(kind=TargetKind.USERNAME, value="octocat")], label="history run"
        )
        await investigations.set_status(investigation.id, InvestigationStatus.COMPLETED)

    page = await client.get("/investigations", params={"lang": "ar"})

    assert page.status_code == 200, page.text
    text = _text(page.text)
    assert "سجل الفحوص" in text
    assert "قارن تشغيلين" in text
    assert "افتح" in text and "احذف" in text
    assert "سأل:" in text


async def test_the_404_page_speaks_arabic(client: AsyncClient) -> None:
    """A missing page is a page too, and it has an edition."""
    page = await client.get("/investigations/" + "0" * 32, params={"lang": "ar"})

    assert page.status_code == 404
    text = _text(page.text)
    assert "مفيش حاجة هنا" in text
    assert "This page does not exist" not in text


async def test_the_method_page_says_the_self_check_line_in_arabic(client: AsyncClient) -> None:
    """The line about the last self-check was an English sentence in an Arabic paragraph."""
    page = await client.get("/method", params={"lang": "ar"})

    assert page.status_code == 200, page.text
    block = page.text.split('id="catalog-health"', 1)[1].split("</p>", 1)[0]
    sentence = _text(block)
    assert "مفيش فحص ذاتي مسجّل" in sentence or "اتفحص" in sentence
    assert "checked " not in sentence
    assert "verified within" not in sentence


async def test_the_history_page_prints_the_same_three_numbers_as_the_home_page(
    client: AsyncClient,
) -> None:
    """One question, one answer: what a run asks, what was verified, how big the catalog is."""
    numbers = re.compile(r'<div role="listitem"><b>(.*?)</b><span>([^<]*)</span></div>')

    def strip(markup: str) -> list[tuple[str, str]]:
        block = markup.split('class="strip', 1)[1]
        return [(number.strip(), label) for number, label in numbers.findall(block)]

    home = await client.get("/")
    history = await client.get("/investigations")

    assert home.status_code == 200 and history.status_code == 200
    assert strip(history.text) == strip(home.text)


async def test_a_finished_run_can_be_opened_for_its_audit_trail(client: AsyncClient, db: Database) -> None:
    """Every run has an audit page, and it opens in both editions."""
    async with db.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.create(
            [TargetSpec(kind=TargetKind.USERNAME, value="octocat")], label="audit run"
        )
        await investigations.set_status(investigation.id, InvestigationStatus.COMPLETED)
        investigation_id = investigation.id

    for language in ("en", "ar"):
        page = await client.get(f"/investigations/{investigation_id}/audit", params={"lang": language})
        assert page.status_code == 200, page.text
        assert investigation_id in page.text
