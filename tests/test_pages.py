"""The server-rendered pages render, and they say the honest thing (2026-12-05).

These are not a substitute for looking at the screens; they are what stops a page
from breaking silently between demos. Each one asserts the words a reader depends
on rather than the markup: an incomplete run says it is incomplete above the
heading, a finding shows its evidence and what that evidence does not cover, and a
comparison never calls a check that did not run an absence.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from httpx import AsyncClient

from app.core.states import FindingState, InvestigationStatus, TargetKind, VerificationStatus
from app.db.repositories import InvestigationRepository, SourceRepository, TargetSpec
from app.db.repositories.findings import FindingRepository
from app.db.session import Database

ROOT = Path(__file__).resolve().parents[1]


async def make_run(
    db: Database,
    answers: list[tuple[str, FindingState]],
    *,
    status: str = "completed",
    label: str | None = None,
) -> str:
    """One run with a finding per answer."""
    async with db.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.create(
            [TargetSpec(kind=TargetKind.USERNAME, value="octocat")], label=label
        )
        findings = FindingRepository(session)
        sources = SourceRepository(session)
        for name, state in answers:
            source = await sources.get_or_create(
                name, category="code", base_url=f"https://{name}.test"
            )
            await findings.upsert_with_observation(
                investigation_id=investigation.id,
                target_id=investigation.targets[0].id,
                source=source,
                state=state,
                verification_status=VerificationStatus.VERIFIED,
                evidence_summary=f"{name} answered for octocat",
                confidence=0.9,
                public_url=f"https://{name}.test/octocat",
            )
        await investigations.set_status(investigation.id, InvestigationStatus(status))
        return investigation.id


async def test_the_list_page_renders(client: AsyncClient, db: Database) -> None:
    """The history page lists what exists."""
    await make_run(db, [("github", FindingState.FOUND)], label="Case 14")

    response = await client.get("/investigations")

    assert response.status_code == 200, response.text
    assert "Case 14" in response.text


async def test_the_old_create_address_points_at_the_home_search_card(client: AsyncClient) -> None:
    """The create form is the search card now, so the old address must not 404."""
    response = await client.get("/investigations/new", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/#hero"


async def test_the_home_page_carries_the_search_card(client: AsyncClient, db: Database) -> None:
    """The card is the only way to start a run, and it asks for consent before it will."""
    await make_run(db, [("github", FindingState.FOUND)], label="Case 14")

    response = await client.get("/")

    assert response.status_code == 200, response.text
    assert 'id="scan-form"' in response.text
    assert 'id="consent"' in response.text
    # The recent runs moved to /investigations when the landing page was made sparse: the
    # card is what belongs here, and the list has its own page.
    assert "Case 14" not in response.text
    history = await client.get("/investigations")
    assert "Case 14" in history.text


async def test_a_finding_page_shows_its_evidence_and_what_it_does_not_cover(
    client: AsyncClient, db: Database
) -> None:
    """The two honesty blocks are the product, not decoration."""
    run = await make_run(db, [("github", FindingState.FOUND)])

    response = await client.get(f"/investigations/{run}")

    assert response.status_code == 200, response.text
    assert "github answered for octocat" in response.text
    # The heading is upper-cased by the stylesheet, so match the text, not the pixels.
    assert "does not cover" in response.text.lower()
    assert "Confidence describes the evidence behind one finding" in response.text


async def test_an_unfinished_run_says_so_above_the_heading(
    client: AsyncClient, db: Database
) -> None:
    """A cancelled run is not a run that found nothing."""
    run = await make_run(db, [("github", FindingState.FOUND)], status="cancelled")

    response = await client.get(f"/investigations/{run}")

    assert response.status_code == 200, response.text
    assert "cancelled before it finished" in response.text.lower()


async def test_the_diff_page_reads_a_change_without_naming_a_disappearance(
    client: AsyncClient, db: Database
) -> None:
    """Two runs are compared with the words the log is allowed to use."""
    first = await make_run(db, [("github", FindingState.FOUND)], label="before")
    second = await make_run(db, [("github", FindingState.NOT_FOUND)], label="after")

    response = await client.get(f"/investigations/{first}/diff/{second}")

    assert response.status_code == 200, response.text
    assert "Answered differently" in response.text
    assert "disappeared" not in response.text
    assert "appeared" not in response.text


async def test_the_two_field_diff_form_redirects_to_the_comparison(
    client: AsyncClient, db: Database
) -> None:
    """The template's short form lands on the address the comparison actually has."""
    first = await make_run(db, [("github", FindingState.FOUND)])
    second = await make_run(db, [("github", FindingState.FOUND)])

    response = await client.get("/diff", params={"a": first, "b": second}, follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == f"/investigations/{first}/diff/{second}"


async def test_an_unknown_investigation_page_is_not_found(client: AsyncClient) -> None:
    """A page for something that does not exist says so rather than rendering empty."""
    response = await client.get("/investigations/" + "0" * 32)

    assert response.status_code == 404


async def _with_plan(db: Database, skipped_pairs: int) -> str:
    """A finished run whose plan entry says how many pairs it left out."""
    investigation_id = await make_run(db, [("github", FindingState.FOUND)])
    from app.audit import record_run_started
    from app.db.repositories.audit import AuditRepository

    async with db.transaction() as session:
        await record_run_started(
            AuditRepository(session),
            investigation_id=investigation_id,
            total_tasks=11,
            skipped_pairs=skipped_pairs,
        )
    return investigation_id


def _section(markup: str, heading_id: str = "not-checked") -> str:
    """One section of a rendered page as a reader meets it: tags gone, spaces collapsed."""
    import html as html_module
    import re as re_module

    start = markup.find(heading_id)
    assert start >= 0, "the section is on the page"
    body = markup[start : start + 2000]
    text = re_module.sub(r"<[^>]+>", " ", body)
    return re_module.sub(r"\s+", " ", html_module.unescape(text)).strip()


@pytest.mark.parametrize(
    ("skipped_pairs", "phrase"),
    [(1, "1 pair never sent"), (2, "2 pairs never sent"), (3, "3 pairs never sent")],
)
async def test_the_not_checked_section_counts_its_skipped_pairs_once(
    client: AsyncClient, db: Database, skipped_pairs: int, phrase: str
) -> None:
    """One sentence, with the noun the count needs, and no second copy of the fact.

    The page used to print the count bare in front of a plural verb ("1 were never
    sent") while the document printed a different sentence for the same number. Both now
    print the one counted phrase and the one note, so a reader cannot meet the same fact
    twice in two wordings, or a number and a verb that disagree.
    """
    investigation_id = await _with_plan(db, skipped_pairs)

    response = await client.get(f"/investigations/{investigation_id}")

    assert response.status_code == 200, response.text
    section = _section(response.text)
    assert phrase in section
    assert "were never sent" not in section
    assert section.count("never sent") == 1
    assert "Left out of the plan:" not in section


async def test_the_arabic_report_counts_its_skipped_pairs_in_arabic(
    client: AsyncClient, db: Database
) -> None:
    """The counted noun is the page's language, not the module's English constant.

    This phrase and the "nothing to ask" sentence were built from the English catalogue
    whatever language the request asked for, so the Arabic edition printed "3 pairs" in
    the middle of an Arabic sentence. Both are now built in the language the page is in.
    """
    investigation_id = await _with_plan(db, 3)

    response = await client.get(f"/investigations/{investigation_id}", params={"lang": "ar"})

    assert response.status_code == 200, response.text
    section = _section(response.text)
    assert "3 أزواج" in section
    assert "3 pairs" not in section
    assert "pairs" not in section


async def test_the_home_page_links_to_the_sample_document(client: AsyncClient) -> None:
    """A supervisor can reach the sample from the site instead of guessing its URL.

    The sample page and both Arabic editions existed and nothing linked to them, so for
    anyone reading the site they did not exist. The link points at the page, not at the
    PDF: the reader should arrive at the document, and the language switch takes them
    onward from there.
    """
    # The link lives on the method page now: the landing page is a product page, and the
    # method page is where a reader is already reading about how a result is produced.
    response = await client.get("/method")

    assert response.status_code == 200, response.text
    assert 'href="/sample"' in response.text
    assert 'href="/sample/pdf"' not in response.text


async def test_the_sample_page_still_answers(client: AsyncClient) -> None:
    """The link the home page now carries goes somewhere real, in both editions."""
    for path in ("/sample", "/sample/ar"):
        page = await client.get(path)
        assert page.status_code == 200, path


async def test_the_page_title_is_as_wide_as_the_page(client: AsyncClient) -> None:
    """The tab says what the page does. It accepted a username, an email and a phone
    number while the title said only username, so a reader with an email in the box was
    told the page was about something else."""
    response = await client.get("/")

    assert "<title>Check an identifier - TRACE</title>" in response.text


async def test_the_interface_renders_in_arabic_when_the_switch_asks(client: AsyncClient) -> None:
    """One page, two editions: the switch carries a parameter and the layout follows it."""
    english = await client.get("/")
    arabic = await client.get("/?lang=ar")

    assert 'dir="ltr"' in english.text and "Check a username" in english.text
    assert 'dir="rtl"' in arabic.text and "افحص اسم مستخدم" in arabic.text
    # The switch offers the other language back, and the numbers are the same in both.
    assert 'href="?lang=ar"' in english.text
    assert 'href="?lang=en"' in arabic.text
    from app.collectors.registry import ALL_PLATFORMS

    username = [p for p in ALL_PLATFORMS if "username" in p.target_kinds]
    enabled = sum(1 for p in username if p.enabled_by_default)
    for page in (english, arabic):
        assert str(len(username)) in page.text and str(enabled) in page.text


async def test_the_landing_page_prints_counts_the_code_computes(client: AsyncClient, app) -> None:
    """The three numbers come from the catalog, not a sentence in a template."""
    from app.collectors.registry import ALL_PLATFORMS
    from app.web.pages import _catalog

    catalog = _catalog([], app.state.settings)
    username = [p for p in ALL_PLATFORMS if "username" in p.target_kinds]
    page = await client.get("/")

    assert str(len(username)) in page.text
    assert str(catalog["username_contactable"]) in page.text
    assert str(catalog["username_verified"]) in page.text


async def test_the_home_card_can_show_the_refusal_it_writes(client: AsyncClient) -> None:
    """The alert is on the page, next to the button, and nothing hides it.

    A live report: type a handle, press Start scan, the button comes back and nothing
    happens. The card did write the refusal - "tick the box" - but the element sat past
    the collapsed options block, and the landing page's own stylesheet hid it outright
    (``.hero-min .scan .err{display:none}``). A refusal nobody can see is a button that
    does nothing, so the three things that made it invisible are pinned here: the element
    is present, it comes before the consent line (so it renders under the button), and no
    rule hides a non-empty alert.
    """
    response = await client.get("/")
    page = response.text

    assert 'id="form-err"' in page
    assert page.index('id="form-err"') < page.index('id="consent"'), (
        "the alert must render under the field, not past the options block"
    )

    stylesheet = (ROOT / "app" / "web" / "static" / "trace.css").read_text(encoding="utf-8")
    assert ".err:empty{display:none" in stylesheet, "an empty alert must not leave a gap"
    for rule in stylesheet.split("}"):
        if "display:none" in rule and ".err" in rule and ":empty" not in rule:
            raise AssertionError(f"a rule hides a filled alert: {rule.strip()}")


def test_every_refusal_the_card_can_write_has_words_in_both_languages() -> None:
    """The card refuses in five places; an empty string would be another silent button."""
    from app.web.i18n import ar, en

    keys = ("type_first", "tick_consent", "pick_platform", "kind_blocked", "server_refused",
            "cannot_reach")
    for language, module in (("en", en), ("ar", ar)):
        for key in keys:
            assert module.STRINGS["js"].get(key), f"{language}: {key} has no words"


def test_the_card_disables_its_button_when_it_refuses_and_releases_it_on_a_change() -> None:
    """A refusal the reader can see, on a button that stops looking ready.

    The handler used to write the message and return, leaving the button live: on a phone
    that read as "nothing happened". Every refusal now goes through one function that
    fills the alert, takes the button down, and points at what has to change; editing the
    field or the consent box is what makes the button usable again.
    """
    script = (ROOT / "app" / "web" / "static" / "app.js").read_text(encoding="utf-8")

    assert "function refuse(m, where)" in script
    refuse_body = script.split("function refuse(m, where)")[1].split("\n  }")[0]
    assert "go.disabled = true" in refuse_body
    assert 'classList.toggle("needs-consent"' in refuse_body

    submit = script.split('form.addEventListener("submit"')[1]
    assert "say(t(" not in submit, "a refusal bypasses the button state and stays invisible"
    for key in ("type_first", "tick_consent", "kind_blocked", "pick_platform"):
        assert f'refuse(t("{key}"' in submit, key

    # and the release: the field and the consent box are what clear it
    assert 'input.addEventListener("input", allow)' in script
    assert 'consent.addEventListener("change", allow)' in script

    stylesheet = (ROOT / "app" / "web" / "static" / "trace.css").read_text(encoding="utf-8")
    assert ".consent-line.needs-consent input{outline:2px solid var(--bad)" in stylesheet
    assert ".hero-min .scan .err{color:var(--bad)" in stylesheet


async def test_the_assets_are_asked_for_at_an_address_that_carries_their_contents(
    client: AsyncClient,
) -> None:
    """A cached app.js beside a fresh page is a form whose handler does not match it.

    The report was "the button comes back and nothing happens", and the handler that was
    meant to answer the press is a separate file a browser is free to keep. Both assets
    now carry the digest of their own bytes, so a deploy that changes either one changes
    the address, and a browser cannot pair an old script with a new page.
    """
    import hashlib

    from app.web.pages import ASSET_VERSION

    digest = hashlib.sha256()
    for name in ("trace.css", "app.js"):
        digest.update((ROOT / "app" / "web" / "static" / name).read_bytes())
    assert ASSET_VERSION == digest.hexdigest()[:12]

    page = (await client.get("/")).text
    assert f"trace.css?v={ASSET_VERSION}" in page
    assert f"app.js?v={ASSET_VERSION}" in page


def test_a_key_value_list_is_one_column_on_a_phone() -> None:
    """A 200px label column on a 390px screen leaves the value too narrow to read.

    The rule that keeps two columns was written after the small-screen rule, so it won on
    every width: a registry status wrapped one word per line on a phone. Two columns are
    now asked for only above 640px, and the value breaks anywhere only as a last resort,
    for a value with no spaces in it.
    """
    css = (ROOT / "app" / "web" / "static" / "trace.css").read_text(encoding="utf-8")

    assert "@media (min-width:641px){dl.defs.kv{grid-template-columns:200px 1fr}}" in css
    assert "\ndl.defs.kv{grid-template-columns:200px 1fr}" not in css
    start = css.index("@media (max-width:640px){\n  th,td{padding:9px 8px}")
    small = css[start : css.index("\n}\n", start) + 3]
    assert "dl.defs.kv,dl.defs{grid-template-columns:1fr}" in small
    assert "overflow-wrap:anywhere" in small
