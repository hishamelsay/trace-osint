"""The report surface: one body, three renderings, two editions, one sample (2026-12-06).

What is held here is the thing that went wrong before this file existed: the PDF and
the page each kept their own arithmetic, so a fix in one did not reach the other. Every
test below compares the renderings with each other or with the body they came from, and
none of them trusts a rendering to know a number the body did not give it.

The Arabic edition is checked structurally here - direction, script, digits, embedded
font - and by eye on the rendered page, which is the only way a reversed or
disconnected letter shows up. A text extraction of a shaped Arabic PDF returns glyph
order, not sentence order, so an assertion on extracted Arabic proves nothing about
how the page looks; that check lives in the evidence attached to the change.
"""

from __future__ import annotations

import copy
import hashlib
import re

import pytest
from httpx import AsyncClient
from pypdf import PdfReader

from app.results.export import build_pdf, canonical_json, sha256_hex
from app.results.report_view import build_view
from app.core.config import get_settings
from app.db.schema_head import SCHEMA_HEAD
from app.results.sample import SAMPLE_HANDLE, sample_body
from app.web import document
from app.web.i18n import ar, catalogue
from app.db.session import Database
from tests.test_scan_adapter import finished_scan


def _sample() -> dict:
    """The sample body as the app builds it: this build's version and schema head."""
    return sample_body(app_version=get_settings().app_version, schema_head=SCHEMA_HEAD)

#: An Arabic-Indic or Eastern Arabic-Indic digit. The Arabic edition uses Western digits
#: everywhere, so one of these appearing means the edition mixes two numeral systems.
ARABIC_INDIC = re.compile(r"[\u0660-\u0669\u06f0-\u06f9]")

#: An Arabic letter, for "this edition really is in Arabic".
ARABIC_LETTER = re.compile(r"[\u0620-\u064a]")

COUNTED_SENTENCE = "Scan complete: {found} found, {cnc} could not be checked, out of {total} platform checks."


def _pdf_text(payload: bytes) -> str:
    """The text layer of a PDF, page by page. Reliable for Latin; not for shaped Arabic."""
    reader = PdfReader(__import__("io").BytesIO(payload))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _normalised(text: str) -> str:
    """One line, single spaces: a sentence that wrapped in the PDF still matches."""
    return re.sub(r"\s+", " ", text).strip()


# --------------------------------------------------------------- three formats, one run


async def test_all_three_formats_come_back_for_the_same_run(client: AsyncClient, db: Database) -> None:
    """json, pdf and html are each a file, from one finished investigation."""
    investigation_id = await finished_scan(db)

    for fmt, media in (("json", "application/json"), ("pdf", "application/pdf"), ("html", "text/html")):
        response = await client.get("/api/investigations/%s/export?format=%s" % (investigation_id, fmt))
        assert response.status_code == 200, (fmt, response.text)
        assert response.headers["content-type"].startswith(media)
        assert "attachment" in response.headers["content-disposition"]
        assert response.headers["x-export-sha256"] == hashlib.sha256(response.content).hexdigest()


async def test_the_three_renderings_carry_the_same_counts(client: AsyncClient, db: Database) -> None:
    """The one test that stops the renderings drifting apart.

    The counts are read from the body, the body is read by the PDF and the HTML file,
    and each rendering prints the same sentence with the same three numbers.
    """
    investigation_id = await finished_scan(db)

    as_json = await client.get("/api/investigations/%s/export" % investigation_id)
    body = as_json.json()
    summary = body["summary"]
    assert summary == {"found": 1, "not_found": 1, "could_not_check": 0, "total": 2}

    sentence = COUNTED_SENTENCE.format(
        found=summary["found"], cnc=summary["could_not_check"], total=2
    )

    as_pdf = await client.get("/api/investigations/%s/export?format=pdf" % investigation_id)
    assert sentence in _normalised(_pdf_text(as_pdf.content))

    as_html = await client.get("/api/investigations/%s/export?format=html" % investigation_id)
    html = as_html.text
    assert sentence in _normalised(html)
    # and the three numbers are on the page as their own block, not only in the sentence
    assert '<div class="s-found"><b>%d</b>' % summary["found"] in html
    assert "<b>%d</b><span>Not found</span>" % summary["not_found"] in html
    assert '<div class="s-cnc"><b>%d</b>' % summary["could_not_check"] in html


async def test_the_html_file_prints_the_hash_of_the_json_body(
    client: AsyncClient, db: Database
) -> None:
    """A reader can check the saved file against the JSON it came from."""
    investigation_id = await finished_scan(db)

    as_json = await client.get("/api/investigations/%s/export" % investigation_id)
    body_digest = sha256_hex(canonical_json(as_json.json()))

    as_html = await client.get("/api/investigations/%s/export?format=html" % investigation_id)
    assert body_digest in as_html.text
    # the JSON body's own hash, not the hash of the HTML file
    assert as_html.headers["x-export-sha256"] != body_digest


async def test_the_downloaded_file_and_the_page_are_one_rendering(
    client: AsyncClient, db: Database
) -> None:
    """The page a reader sees is the file they download, minus the links that leave it.

    The links are the language switch and the two downloads; they exist because the
    page is served, and a saved file is handed none. Everything else must be the same
    bytes, or the two have started to drift.
    """
    investigation_id = await finished_scan(db)

    # The page first: an export writes its own audit entry, and that entry is part of the
    # next body built for the same investigation. Reading the page after a download would
    # compare a log that grew in between, which is the log working, not a drift.
    as_page = await client.get("/investigations/%s/document" % investigation_id)
    as_file = await client.get("/api/investigations/%s/export?format=html" % investigation_id)
    assert as_page.status_code == 200, as_page.text

    # The page carries the language switch and the two downloads, and both were built a
    # moment apart, so the export time and the hash of the body differ. Nothing else may.
    def comparable(text: str) -> str:
        text = re.sub(r'<nav class="doc-links">.*?</nav>', "", text, flags=re.S)
        text = re.sub(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", "<when>", text)
        return re.sub(r"\b[0-9a-f]{64}\b", "<hash>", text)

    assert comparable(as_page.text) == comparable(as_file.text)


async def test_the_html_file_asks_no_server_for_anything(client: AsyncClient, db: Database) -> None:
    """Styles inlined, no stylesheet link, no script source, no image, no @import.

    A saved report has to open the same way in five years on a machine that has never
    run this project. A URL printed as text is content; a URL a browser would fetch is
    a dependency, and there is none.
    """
    investigation_id = await finished_scan(db)

    response = await client.get("/api/investigations/%s/export?format=html" % investigation_id)
    html = response.text

    assert "<link" not in html
    assert "@import" not in html
    assert "url(http" not in html
    assert not re.search(r"<script[^>]+src=", html)
    assert not re.search(r"<img[^>]+src=", html)
    # the stylesheet is in the file, so the page is styled with nothing else
    assert "<style>" in html and "--found-bg" in html


async def test_the_document_is_complete(client: AsyncClient, db: Database) -> None:
    """Every section a reader needs is in the file: results, what was not checked,
    the action log, the method, the limits and the hash."""
    investigation_id = await finished_scan(db)

    response = await client.get("/api/investigations/%s/export?format=html" % investigation_id)
    html = response.text

    for heading in ("Profiles found", "Not checked", "Action log", "Method", "Limits of this report"):
        assert heading in html
    assert "SHA-256 of the JSON export body" in html
    # the finding and its evidence are both there
    assert "github" in html and "github answered for octocat" in html


# --------------------------------------------------------------------- the Arabic edition


async def test_the_arabic_html_is_right_to_left_and_in_arabic(
    client: AsyncClient, db: Database
) -> None:
    """Direction, script, digits and Latin identifiers, on the file itself."""
    investigation_id = await finished_scan(db)

    response = await client.get(
        "/api/investigations/%s/export?format=html&lang=ar" % investigation_id
    )
    html = response.text

    assert 'lang="ar"' in html
    assert 'dir="rtl"' in html
    assert ARABIC_LETTER.search(html)
    # the method and limits sections are the Arabic ones, not the English ones left behind
    assert catalogue("ar")["strings"]["method_p"] in html
    assert catalogue("ar")["strings"]["limits_p"] in html
    assert "Each platform is asked directly" not in html
    # one numeral system, and the identifiers stay in Latin script
    assert ARABIC_INDIC.search(html) is None
    # the address carries a break opportunity after each slash, so compare without them
    assert "octocat" in html and "https://github.test/octocat" in html.replace("<wbr>", "")


def test_the_arabic_report_is_not_a_word_for_word_copy() -> None:
    """The Arabic catalogue is written in Arabic, and it says as much as the English one.

    This is a check on the shape of the translation, not its taste: every key the
    English catalogue has for the document exists in Arabic, and the limits and method
    sections are long enough to be a paragraph rather than a caption.
    """
    english = catalogue("en")["strings"]
    arabic = catalogue("ar")["strings"]

    for key in ("method_p", "limits_p", "disclaimer", "proves_username", "proves_phone"):
        assert key in ar.STRINGS, key
        assert ARABIC_LETTER.search(arabic[key]), key
        assert len(arabic[key]) > len(english[key]) * 0.6, key

    # every "does not cover" list exists in Arabic, with the same keys and as many items
    for key, items in catalogue("en")["missing"].items():
        assert key in ar.MISSING, key
        assert len(ar.MISSING[key]) == len(items), key


def test_every_key_the_document_reads_exists_in_arabic() -> None:
    """A key the report reads and the Arabic catalogue lacks would print English.

    The template and the PDF builder both name their keys literally, so the keys are
    read from the source rather than guessed at: a string added to the report and not
    to the Arabic catalogue fails here instead of on a supervisor's screen.
    """
    from pathlib import Path

    template = Path("app/web/templates/report.html").read_text(encoding="utf-8")
    builder = Path("app/results/export.py").read_text(encoding="utf-8")
    used = set(re.findall(r"S\[['\"]([a-z_0-9]+)['\"]\]", template))
    used |= set(re.findall(r"strings\[['\"]([a-z_0-9]+)['\"]\]", builder))
    # keys built at the point of use: the state, the kind and the reason of a row
    used |= {
        "kind_username",
        "kind_email",
        "kind_phone",
        "doc_cnc_rate_limited",
        "doc_cnc_error",
        "doc_cnc_unknown",
        "sec_found",
        "sec_not_found",
        "sec_could_not_check",
        "status_completed",
        "status_running",
        "status_pending",
        "status_cancelled",
        "status_failed",
    }

    missing = sorted(key for key in used if key not in ar.STRINGS)
    assert missing == []


async def test_the_arabic_pdf_embeds_its_font(client: AsyncClient, db: Database) -> None:
    """A reader whose machine has no Arabic typeface still sees Arabic.

    The font file travels inside the PDF (/FontFile2) and its name is in the file. The
    English edition uses the standard fonts and embeds nothing.
    """
    investigation_id = await finished_scan(db)

    arabic = await client.get("/api/investigations/%s/export?format=pdf&lang=ar" % investigation_id)
    english = await client.get("/api/investigations/%s/export?format=pdf" % investigation_id)

    assert arabic.content.startswith(b"%PDF")
    assert b"/FontFile2" in arabic.content
    assert b"Amiri" in arabic.content
    assert b"Amiri" not in english.content
    assert arabic.content != english.content


async def test_both_editions_read_their_numbers_from_the_body() -> None:
    """Change the body and both editions change: neither keeps a count of its own."""
    body = _sample()
    assert body["summary"]["found"] == 3

    changed = copy.deepcopy(body)
    changed["summary"]["found"] = 7

    for lang in ("en", "ar"):
        before = build_pdf(body, catalogue(lang), sha256=sha256_hex(canonical_json(body)))
        after = build_pdf(changed, catalogue(lang), sha256=sha256_hex(canonical_json(changed)))
        assert before != after, lang
        html_before = document.build_html(body, sha256="a", lang=lang)
        html_after = document.build_html(changed, sha256="a", lang=lang)
        assert html_before != html_after, lang

    assert b"<b>7</b>" in document.build_html(changed, sha256="a", lang="en")
    assert "<b>7</b>".encode() in document.build_html(changed, sha256="a", lang="ar")


# --------------------------------------------------------------------------- the sample


async def test_the_sample_page_shows_a_complete_report_for_a_placeholder_handle(
    client: AsyncClient, db: Database
) -> None:
    """A reviewer can see the product without running a scan, and is told it is a sample."""
    response = await client.get("/sample")

    assert response.status_code == 200, response.text
    html = response.text
    assert SAMPLE_HANDLE in html
    assert "Sample report" in html
    assert "not the result of a real check" in html
    # a complete report, not a screenshot of one
    for heading in ("Profiles found", "Not found", "Could not check", "Not checked", "Method"):
        assert heading in html
    # and it says what it is at the top, before any result
    assert html.index("Sample report") < html.index("Profiles found")


async def test_the_sample_page_stores_nothing(client: AsyncClient, db: Database) -> None:
    """The sample is a fixture: visiting it creates no investigation and writes no rows."""
    from app.db.repositories import InvestigationRepository

    await client.get("/sample")
    await client.get("/sample/ar")
    await client.get("/sample/pdf")

    async with db.transaction() as session:
        assert await InvestigationRepository(session).count() == 0


async def test_the_sample_exists_in_both_editions_and_as_a_pdf(client: AsyncClient) -> None:
    """Three addresses a reviewer can be given: English, Arabic, and a file to print."""
    arabic = await client.get("/sample/ar")
    assert arabic.status_code == 200, arabic.text
    assert 'dir="rtl"' in arabic.text and ARABIC_LETTER.search(arabic.text)
    assert SAMPLE_HANDLE in arabic.text

    pdf = await client.get("/sample/pdf")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")

    arabic_pdf = await client.get("/sample/ar/pdf")
    assert arabic_pdf.status_code == 200
    assert b"Amiri" in arabic_pdf.content


async def test_the_sample_page_says_the_handle_is_not_a_person(client: AsyncClient) -> None:
    """The one thing a sample must never be ambiguous about."""
    html = (await client.get("/sample")).text

    assert "it is not a real person" in html
    assert "sample data" in html


async def test_the_sample_prints_the_version_of_the_running_build(client: AsyncClient) -> None:
    """A sample that ages into contradicting /health is worse than no sample.

    The fixture stores no version: the route passes the running application's. This
    test is the tripwire, so a future change that pins one in the fixture, or lets
    the two drift apart, fails here rather than in a committee member's hands.
    """
    body = _sample()
    assert body["export"]["schema_head"] == SCHEMA_HEAD

    health = (await client.get("/api/health")).json()
    version = health["version"]
    assert version
    assert body["export"]["app_version"] == version

    for path in ("/sample", "/sample?lang=ar"):
        html = (await client.get(path)).text
        assert version in html, path
        assert SCHEMA_HEAD in html, path


async def test_the_sample_body_is_built_by_the_export_builder() -> None:
    """The sample is a body from build_body, marked as a sample, not a special case."""
    body = _sample()

    assert body["sample"]["handle"] == SAMPLE_HANDLE
    assert body["export"]["schema"] == 2
    assert body["summary"]["total"] == len(body["investigation"]["findings"])
    assert body["audit"]


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_the_sample_is_stable(lang: str) -> None:
    """A sample whose bytes changed on every look could not be quoted in a report."""
    first = document.build_html(
        _sample(),
        sha256="0" * 64,
        lang=lang,
    )
    second = document.build_html(
        _sample(),
        sha256="0" * 64,
        lang=lang,
    )
    assert first == second


# --------------------------------------------------------------- the identifier panels


#: A number reserved for fiction (NANP 555-0100), never a real subscriber.
_RESERVED_PHONE = "+12025550100"


def _phone_body():
    """A phone-only run: nothing was asked of any platform, and the panel is the result."""
    from app.results.phone import phone_panel

    body = copy.deepcopy(_sample())
    body["sample"] = None  # a real run, not the sample: the guard must not fire here
    body["investigation"]["targets"] = [
        {"id": 1, "kind": "phone", "value": _RESERVED_PHONE},
    ]
    body["investigation"]["findings"] = []
    body["summary"] = {"found": 0, "not_found": 0, "could_not_check": 0, "total": 0}
    body["progress"] = {"total_tasks": 0, "failed_tasks": 0, "interrupted_tasks": 0, "cancelled_tasks": 0}
    body["panels"] = {"email": None, "phone": phone_panel(_RESERVED_PHONE)}
    return body


def _email_body():
    """An email run: one finding, and the address's own panel beside it."""
    body = copy.deepcopy(_sample())
    body["sample"] = None
    body["investigation"]["targets"] = [
        {"id": 1, "kind": "email", "value": "example-user-0000@example.org"},
    ]
    body["panels"] = {
        "email": {
            "normalized": "example-user-0000@example.org",
            "domain": "example.org",
            "role": {"is_role": False, "detail": "not a functional mailbox"},
            "disposable": {"is_disposable": False, "detail": "not on the list"},
            "mx": {"state": "found", "detail": "One mail exchanger answers.", "records": [{"priority": 10, "host": "mx.example.org"}]},
            "spf": {"state": "found", "detail": "A policy is published.", "record": "v=spf1 -all"},
            "dmarc": {"state": "not_found", "detail": "No DMARC record.", "record": None},
            "rdap": {"state": "unknown", "detail": "Registration data was not reachable.", "facts": []},
            "notes": ["Everything on this panel is about the address and its domain."],
        },
        "phone": None,
    }
    return body


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_a_long_breach_list_still_exports_a_pdf(lang: str) -> None:
    """The live email export answered 500 when the address had a long breach list.

    Every breach name was a paragraph inside one table cell, so a list of a few hundred
    names made a cell taller than the page and ReportLab refused the table it could not
    split: ``LayoutError``, and the reader got a server error instead of their report.
    Each name is its own row now, so the table paginates at any length.
    """
    body = _email_body()
    items = [{"name": "Breach-%03d" % index, "date": "2013-10-04"} for index in range(215)]
    body["panels"]["email"]["breaches"] = {
        "state": "found",
        "count": 215,
        "items": items,
        "source": "XposedOrNot",
    }

    pdf = build_pdf(body, catalogue(lang), sha256=sha256_hex(canonical_json(body)))

    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 5000
    if lang == "en":
        # The Arabic text layer comes out in glyph order; the English one can be read
        # back, and every name has to be in it: a report that dropped the tail of its
        # own list would be printing less than the count beside it.
        text = _pdf_text(pdf)
        assert "Breach-000" in text and "Breach-214" in text
        assert text.count("Breach-") == 215


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_the_identifier_panels_reach_every_rendering(lang: str) -> None:
    """The page showed the panels and the PDF did not. They now come from the body."""
    strings = catalogue(lang)["strings"]

    phone = _phone_body()
    assert phone["panels"]["phone"], "the fixture must carry the panel it tests"
    html = document.build_html(phone, sha256="a", lang=lang)
    assert strings["phone_h"].encode() in html
    assert b"phone_h" not in html

    email = _email_body()
    html = document.build_html(email, sha256="a", lang=lang)
    assert strings["email_h"].encode() in html
    assert b"mx.example.org" in html

    # The Arabic PDF's text layer comes out in glyph order, so the panel is checked in
    # the image and in the HTML for that edition; the Latin values are checked here.
    if lang == "en":
        text = _pdf_text(build_pdf(phone, catalogue(lang), sha256=sha256_hex(canonical_json(phone))))
        assert "phone_h" not in text
        assert _RESERVED_PHONE in text, "the number itself must be in the PDF"
        text = _pdf_text(build_pdf(email, catalogue(lang), sha256=sha256_hex(canonical_json(email))))
        assert "mx.example.org" in text
        assert "v=spf1 -all" in text


def test_a_phone_only_run_says_nothing_was_contacted_and_shows_the_panel() -> None:
    """The live phone export had no banner and no panel. Both come from the body now.

    The sample plan leaves pairs out, so the sentence names them: the export says
    nothing was contacted and how many pairs were never put, instead of claiming
    there was nothing to ask while its own not-checked section counts them.
    """
    body = _phone_body()
    strings = catalogue("en")["strings"]
    view = build_view(body, missing=catalogue("en")["missing"], strings=strings, lang="en")
    body_text = strings[view["nothing_body_key"]].format(phrase=view["skipped_phrase"])

    html = document.build_html(body, sha256="a", lang="en").decode()
    assert body_text in html
    assert strings["phone_h"] in html

    text = _pdf_text(build_pdf(body, catalogue("en"), sha256=sha256_hex(canonical_json(body))))
    assert body_text[:40] in text
    assert "phone_h" not in text


def test_one_check_and_no_checks_do_not_print_bad_plurals() -> None:
    """The live email export printed "out of 1 checks" and "out of 0 checks"."""
    body = _email_body()
    body["progress"] = {"total_tasks": 1, "failed_tasks": 0, "interrupted_tasks": 0, "cancelled_tasks": 0}
    html = document.build_html(body, sha256="a", lang="en").decode()
    assert "out of one platform check" in html
    assert "out of 1 check" not in html
    assert "out of 1 platform checks" not in html

    body = _phone_body()
    html = document.build_html(body, sha256="a", lang="en").decode()
    assert "out of 0 checks" not in html


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_the_three_renderings_agree_on_a_one_check_and_a_zero_check_run(lang: str) -> None:
    """The parity promise holds for the runs the live site actually produced."""
    for body in (_email_body(), _phone_body()):
        view = build_view(body, missing=catalogue(lang)["missing"])
        sentence = view["counts"]
        text = _pdf_text(build_pdf(body, catalogue(lang), sha256=sha256_hex(canonical_json(body))))
        html = document.build_html(body, sha256="a", lang=lang).decode()
        for key in ("found", "not_found", "could_not_check"):
            assert str(sentence[key]) in text, (key, lang)
        if not view["phone_only"]:
            assert '<b>%d</b>' % sentence["found"] in html


def test_the_not_checked_section_names_the_platform_it_left_out() -> None:
    """A count of skipped pairs does not tell a reader which platform was skipped."""
    body = _sample()
    body["plan"] = dict(body.get("plan") or {})
    body["plan"]["skipped"] = [{"source": "mastodon", "kind": "phone"}]
    body["plan"]["skipped_pairs"] = 1

    html = document.build_html(body, sha256="a", lang="en").decode()
    # The platform is named the way a reader knows it, not by its catalog id.
    assert "Mastodon" in html
    text = _pdf_text(build_pdf(body, catalogue("en"), sha256=sha256_hex(canonical_json(body))))
    assert "Mastodon (phone)" in text


def test_the_action_log_folds_the_per_platform_probes_into_one_row() -> None:
    """Twelve probe paragraphs buried the three entries a reader needs, and on the Arabic
    page they were twelve English paragraphs. They print as one row now, and every entry is
    still in the body the JSON export carries."""
    body = _sample()
    before = list(body.get("audit") or [])
    body["audit"] = before + [
        {
            "action": "probe.recorded",
            "actor": "unattributed",
            "created_at": "2026-12-06T05:00:%02d" % index,
            "summary": "probe %d on some platform" % index,
            "detail": {},
        }
        for index in range(12)
    ]

    view = build_view(
        body, missing=catalogue("en")["missing"], strings=catalogue("en")["strings"]
    )

    probes = [row for row in view["audit"] if row["action"] == "probe.recorded"]
    assert len(probes) == 1
    assert "12" in probes[0]["summary"]
    assert len(view["audit"]) == len(before) + 1
    # The record keeps them: the fold is a rendering decision, not a deletion.
    assert len(body["audit"]) == len(before) + 12


def test_a_body_marked_as_a_sample_may_only_carry_the_reserved_handle() -> None:
    """The banner says "not a real person". A real identifier under it is the one
    thing on this site that could embarrass someone, so the view refuses it."""
    body = _sample()
    body["investigation"]["targets"] = [{"id": 1, "kind": "phone", "value": _RESERVED_PHONE}]
    with pytest.raises(ValueError, match="reserved handle"):
        build_view(body, missing=catalogue("en")["missing"])

    with pytest.raises(ValueError, match="reserved handle"):
        document.build_html(body, sha256="a", lang="en")


def test_the_sample_fixture_is_the_reserved_handle_and_nothing_else() -> None:
    body = sample_body(app_version="1.0.0", schema_head=SCHEMA_HEAD)
    assert [t["value"] for t in body["investigation"]["targets"]] == [SAMPLE_HANDLE]
    assert body["sample"]["handle"] == SAMPLE_HANDLE


def test_the_arabic_action_log_is_arabic() -> None:
    """The log stored finished English sentences, so the Arabic report printed them."""
    body = _sample()
    stored = body["audit"][1]["summary"]
    assert stored, "the fixture must carry the sentence this test is about"

    arabic = document.build_html(body, sha256="a", lang="ar").decode()
    assert stored not in arabic
    assert "بدأ التشغيل" in arabic

    english = document.build_html(body, sha256="a", lang="en").decode()
    assert stored in english


def test_an_audit_entry_without_stored_numbers_keeps_its_own_sentence() -> None:
    """A row written before the numbers were stored is not recomposed from zeros."""
    body = _sample()
    body["audit"][1]["detail"] = {"operator": "sample operator"}
    arabic = document.build_html(body, sha256="a", lang="ar").decode()
    assert body["audit"][1]["summary"] in arabic


def test_arabic_agrees_the_counted_noun_in_four_bands() -> None:
    """One, two, three to ten, eleven and above: Arabic does not have English's two forms."""
    from app.web.i18n import plural

    assert plural("ar", "check", 1) == "فحص واحد"
    assert plural("ar", "check", 2) == "فحصان"
    assert plural("ar", "check", 3) == "فحوص"
    assert plural("ar", "check", 10) == "فحوص"
    assert plural("ar", "check", 11) == "فحصًا"
    assert plural("ar", "pair", 3) == "أزواج"
    assert plural("ar", "pair", 11) == "زوجًا"
    assert plural("en", "check", 1) == "check"
    assert plural("en", "check", 9) == "checks"


def test_a_counted_phrase_never_says_one_twice() -> None:
    """Arabic carries one and two in the word, so a numeral in front of them doubles the
    count: the action log printed "1 زوج واحد" for a single skipped pair."""
    from app.web.i18n import counted_phrase

    assert counted_phrase("ar", "pair", 1) == "زوج واحد"
    assert counted_phrase("ar", "pair", 2) == "زوجان"
    assert counted_phrase("ar", "pair", 3) == "3 أزواج"
    assert counted_phrase("ar", "pair", 11) == "11 زوجًا"
    assert counted_phrase("ar", "check", 1) == "فحص واحد"
    assert counted_phrase("ar", "check", 12) == "12 فحصًا"
    assert counted_phrase("en", "check", 1) == "1 check"
    assert counted_phrase("en", "pair", 12) == "12 pairs"


def test_the_arabic_document_does_not_print_a_one_twice() -> None:
    """The rendered page, not just the function: the pair the sample skips is one."""
    body = _sample()
    body["plan"] = dict(body.get("plan") or {})
    body["plan"]["skipped_pairs"] = 1
    body["plan"]["skipped"] = [{"source": "mastodon", "kind": "phone"}]
    arabic = document.build_html(body, sha256="a", lang="ar").decode()
    assert "1 زوج واحد" not in arabic
    assert "زوج واحد" in arabic


def test_the_arabic_log_agrees_with_the_numbers_it_prints() -> None:
    """Nine checks take فحوص, not فحصًا: the sentence the sample actually renders."""
    body = _sample()
    arabic = document.build_html(body, sha256="a", lang="ar").decode()
    assert "9 فحوص" in arabic
    assert "9 فحصًا" not in arabic
    assert "3 أزواج" in arabic
    assert "لم يُرسل شيء" in arabic


def test_the_arabic_section_heading_puts_the_number_before_the_noun() -> None:
    """Arabic counts number-first. Heading-first read "حسابات وُجدت 3", which is wrong."""
    body = _sample()
    arabic = document.build_html(body, sha256="a", lang="ar").decode()
    heading = arabic.split("حسابات وُجدت", 1)
    assert len(heading) == 2
    assert '<span class="mono">3</span> حسابات وُجدت' in arabic

    english = document.build_html(body, sha256="a", lang="en").decode()
    assert "Profiles found <span class=\"mono\">3</span>" in english


def test_the_sample_never_lists_a_platform_it_also_checked() -> None:
    """The sample said it did not request the nine platforms whose results filled page 1."""
    body = _sample()
    view = build_view(body, missing=catalogue("en")["missing"], strings=catalogue("en")["strings"])
    checked = {row["platform"] for group in view["groups"] for row in group["rows"]}
    requested = set(view["not_checked"]["unselected"] or [])
    assert checked & requested == set()

    html = document.build_html(body, sha256="a", lang="en").decode()
    assert "did not record which platforms it requested" in html


def test_a_recorded_selection_is_printed_as_the_platforms_it_requested() -> None:
    """When a run does record a selection, the section names it and says so."""
    body = _sample()
    body["investigation"]["selected_sources"] = ["github", "gitlab"]
    html = document.build_html(body, sha256="a", lang="en").decode()
    assert "github, gitlab" in html
    text = _pdf_text(build_pdf(body, catalogue("en"), sha256=sha256_hex(canonical_json(body))))
    assert "github, gitlab" in text


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_the_not_checked_section_states_the_skipped_pairs_once(lang: str) -> None:
    """One fact, one sentence: the skipped pairs are counted once, in the phrase form.

    The merge of the report patch left the old hint line under the new phrase, three
    lines apart, saying the same number and the same reason again. A document whose
    argument is that it does not repeat itself cannot carry both.
    """
    import html as html_module

    body = _sample()
    markup = document.build_html(body, sha256="a", lang=lang).decode()
    strings = catalogue(lang)["strings"]
    start = markup.find(strings["nc_title"])
    assert start >= 0
    section = markup[start : markup.find(strings["action_log"], start)]
    text = re.sub(r"\s+", " ", html_module.unescape(re.sub(r"<[^>]+>", " ", section)))

    skipped = build_view(
        body,
        missing=catalogue(lang)["missing"],
        strings=strings,
        lang=catalogue(lang)["lang"],
    )["not_checked"]["skipped_phrase"]
    assert skipped in text
    # The sentence appears once; the removed hint line and its wording are gone.
    assert text.count(skipped) == 1
    assert "Left out of the plan:" not in text


# ------------------------------------------------- the link between the editions


async def test_each_edition_offers_the_other_edition_in_the_readers_language(
    client: AsyncClient,
) -> None:
    """A link labelled with the language it leads away from sends the reader the wrong way.

    The English page used to offer its Arabic counterpart labelled "English", because
    the label was read from the other edition's catalogue. The label has to be this
    edition's name for the other language.
    """
    english = (await client.get("/sample")).text
    arabic = (await client.get("/sample/ar")).text

    assert 'href="/sample?lang=ar">العربية</a>' in english
    assert 'href="/sample?lang=en">English</a>' in arabic
    assert 'href="/sample?lang=ar">English</a>' not in english
    assert 'href="/sample?lang=en">العربية</a>' not in arabic


def test_a_real_document_offers_its_other_edition_the_same_way() -> None:
    """The route that serves a stored run's document reads the same line."""
    import inspect

    from app.web import pages

    source = inspect.getsource(pages.export_document)
    assert 'catalogue(other)["strings"]["other_language"]' not in source
    assert 'strings["other_language"]' in source


def test_the_document_title_does_not_say_report_twice() -> None:
    """The tab, the bookmark and the file name all carry this title.

    "Report Report for example-user-0000" was a concatenation of the document title
    and the report heading, both of which say Report. The check is on the shape rather
    than the phrase, so a different concatenation cannot put a doubled word back.
    """
    body = _sample()
    digest = sha256_hex(canonical_json(body))
    for lang in ("en", "ar"):
        html = document.build_html(body, sha256=digest, lang=lang).decode()
        title = re.search(r"<title>(.*?)</title>", html, re.S).group(1)
        words = [word for word in re.split(r"\s+", title.strip()) if word]
        assert words, title
        for first, second in zip(words, words[1:]):
            assert first != second, "the document title repeats %r: %r" % (first, title)


def test_a_run_that_left_pairs_out_does_not_say_there_was_nothing_to_ask() -> None:
    """One run, one account of what it did not ask.

    The phone run whose plan left every pair out printed "There was nothing to ask"
    at the top and "Pairs left out of the plan. 13 pairs" further down the same page.
    The sentence is decided by the count now, in both editions, so the page cannot
    say it had nothing to ask while it is counting the questions it never put.
    """
    import html as html_module
    import re

    for lang in ("en", "ar"):
        book = catalogue(lang)
        strings = book["strings"]
        body = _sample()
        body["investigation"]["status"] = "completed"
        body["progress"] = {
            **(body.get("progress") or {}),
            "total_tasks": 0,
            "failed_tasks": 0,
            "interrupted_tasks": 0,
            "cancelled_tasks": 0,
        }
        body["plan"] = {**(body.get("plan") or {}), "skipped_pairs": 13}

        view = build_view(
            body, missing=book["missing"], strings=strings, lang=book["lang"]
        )
        assert view["band"] == "nothing"
        assert view["nothing_body_key"].endswith("_skipped"), view["nothing_body_key"]
        assert "13" in view["skipped_phrase"]

        markup = document.build_html(body, sha256="a", lang=lang).decode()
        text = re.sub(r"\s+", " ", html_module.unescape(re.sub(r"<[^>]+>", " ", markup)))
        assert view["skipped_phrase"] in text
        # The sentence that claimed there was nothing to ask is gone in this edition.
        assert strings["nothing_body"] not in text
        assert strings["nothing_body_phone"] not in text


# --------------------------------------------------- the Arabic PDF's line order (2026-12-07)

#: A sentence long enough to break over several lines, with clauses on both sides of
#: the break: the case where a paragraph shaped before it was broken came out with its
#: clauses back to front.
_LONG_ARABIC = (
    "ما لا يغطّيه هذا الدليل: لم يؤكّد مصدر ثانٍ مستقلّ المعرّف نفسه، "
    "والسجلّ يُظهر أن الحساب موجود، لا مَن يتحكّم به، "
    "والحساب المحذوف يبدو كالحساب الحيّ حتى الفحص التالي"
)


def test_a_shaped_paragraph_breaks_where_a_reader_walks_it() -> None:
    """A two-line Arabic sentence starts at its first line, not at its last.

    ReportLab's own RTL mode shaped the whole paragraph and then broke the visual
    string, so the line a reader met first was the end of the sentence. The break is
    decided on the logical sentence now, and only the finished line is ordered.
    """
    from reportlab.pdfbase.pdfmetrics import stringWidth

    from app.results.export import register_arabic_font, shape_line, wrap_shaped

    register_arabic_font()
    width = 250
    lines = wrap_shaped(_LONG_ARABIC, font="TraceArabic", size=8.5, width=width).split("<br/>")

    assert len(lines) > 2, lines
    # The first word of the sentence sits at the right-hand end of the first line, and
    # the last word at the left-hand end of the last one.
    assert lines[0].endswith(shape_line("ما")), lines[0]
    assert lines[-1].startswith(shape_line("التالي")), lines[-1]
    for line in lines:
        assert stringWidth(line, "TraceArabic", 8.5) <= width, line


def test_a_latin_paragraph_is_left_exactly_as_reportlab_would_draw_it() -> None:
    """The shaping class must not touch the English edition."""
    from reportlab.lib.styles import ParagraphStyle

    from app.results.export import _paragraph

    style = ParagraphStyle("latin", fontName="Helvetica", fontSize=10, leading=14)
    text = "One mail exchanger answers."
    paragraph = _paragraph()(text, style)
    paragraph.wrap(300, 100)

    assert paragraph.text == text


def test_an_arabic_panel_value_carries_the_embedded_face() -> None:
    """The value column is a Latin paragraph, and Helvetica has no Arabic glyphs.

    An Arabic state word drawn there printed as a row of black boxes. In the Arabic
    edition the word now carries the embedded face, and it is ordered with the sentence
    around it: the state word rightmost, the recorded English sentence beside it.
    """
    from app.results.export import panel_value, shape_line

    text, arabic_paragraph = panel_value(
        "موجود. One mail exchanger answers.", rtl=True, arabic_font="TraceArabic"
    )
    assert not arabic_paragraph
    assert "<font name='TraceArabic'>" in text
    assert shape_line("موجود") in text
    assert "One mail exchanger answers" in text
    # Right to left the state word comes first, so it is drawn last.
    assert text.rstrip().endswith("</font>")

    # A value that is Arabic and nothing else is laid out as an Arabic paragraph.
    plain, arabic_paragraph = panel_value("موجود", rtl=True, arabic_font="TraceArabic")
    assert arabic_paragraph and plain == "موجود"

    # The English edition is untouched: no font tag, no reordering.
    english, _ = panel_value("found. One mail exchanger answers.", rtl=False, arabic_font=None)
    assert english == "found. One mail exchanger answers."


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_an_email_panel_reaches_the_pdf_in_both_editions(lang: str) -> None:
    """The panel rows the page shows are in the file too, in either language."""
    body = _email_body()
    pdf = build_pdf(body, catalogue(lang), sha256=sha256_hex(canonical_json(body)))

    assert pdf.startswith(b"%PDF")
    if lang == "ar":
        # The embedded face travels with the file, which is what makes the Arabic
        # state words drawable at all.
        assert b"Amiri" in pdf
    else:
        assert "One mail exchanger answers" in _pdf_text(pdf)


def test_the_report_page_lets_a_long_token_wrap() -> None:
    """A 390px phone scrolled sideways because one unbroken token was wider than the column.

    The username report's "Why this confidence" paragraph carries a bare URL; without a
    break opportunity inside it the whole page widened to 485px on a 390px screen.
    """
    from pathlib import Path

    css = Path("app/web/static/trace.css").read_text(encoding="utf-8")
    rule = re.search(r"\.item details p\s*\{([^}]*)\}", css)
    assert rule is not None, "the report page's detail paragraph lost its rule"
    declarations = rule.group(1).replace(" ", "").replace("\n", "")
    assert "overflow-wrap:anywhere" in declarations, declarations


def test_the_phone_panel_prints_the_line_type_in_the_editions_language() -> None:
    """The page says «موبايل» in Arabic, and the PDF printed the stored word "mobile".

    The line type is a label rather than a recorded value, so the row carries the
    catalogue key and both renderings read the same word.
    """
    from app.results.phone import phone_panel
    from app.results.report_view import _phone_rows

    panel = phone_panel(_RESERVED_PHONE)
    row = next(item for item in _phone_rows(panel) if item["label_key"] == "phone_line")

    key = "phone_type_" + str(panel["line_type_key"])
    assert row["value_key"] == key
    assert catalogue("ar")["strings"][key] != panel["line_type"]
    assert catalogue("en")["strings"][key] == panel["line_type"]


# --------------------------------------------- the platform's name, and its category (2026-12-07)


def test_a_platform_is_read_by_its_name_and_stored_by_its_id() -> None:
    """The report printed "github", "chesscom", "devto": the id, not the name.

    The id is the key a run records and a request names; the label is what a reader
    sees. Both are on the row, so neither has to be re-derived from the other.
    """
    from app.collectors.registry import platform_label

    assert platform_label("github") == "GitHub"
    assert platform_label("chesscom") == "Chess.com"
    assert platform_label("devto") == "dev.to"
    assert platform_label("hackernews") == "Hacker News"
    # A name nothing knows is printed as it is, rather than blanked or title-cased.
    assert platform_label("some-unlisted-site") == "some-unlisted-site"

    body = _sample()
    body["investigation"]["findings"][0]["source"]["name"] = "github"
    view = build_view(
        body, missing=catalogue("en")["missing"], strings=catalogue("en")["strings"], lang="en"
    )
    row = next(row for group in view["groups"] for row in group["rows"])
    assert row["platform"] == "GitHub"
    assert row["platform_id"] == "github"


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_every_platform_and_category_has_a_name_a_reader_can_read(lang: str) -> None:
    """An id in the page is an English word inside the Arabic edition.

    The filter chips printed "code_hosting" and "community" in both editions, and the
    platform column printed the id. Every platform has a label, and every category the
    catalog uses has a word in both catalogues.
    """
    from app.collectors.registry import ALL_PLATFORMS

    strings = catalogue(lang)["strings"]
    missing = []
    for platform in ALL_PLATFORMS:
        if not platform.label.strip():
            missing.append(platform.name)
        if "category_" + platform.category not in strings:
            missing.append("category_" + platform.category)
    assert missing == []
