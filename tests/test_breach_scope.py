"""The report says what this build does not do, in both languages and everywhere it prints.

Hisham decided not to buy a breach-data subscription, so the email path closes on address
format, MX records and Gravatar. That decision is only honest if the product says so: a
reader who sees no breach section must not read it as "no breaches". The sentence lives in
one key, and the method page, the report page and the exported document all print it.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.web.i18n import catalogue

COVERED = {"ar": "متغطية", "en": "covered"}
UNCOVERED = {"ar": "مش متغطي", "en": "Not covered"}


def test_the_sentence_names_the_free_source_and_what_is_still_uncovered():
    for language in ("ar", "en"):
        note = catalogue(language)["strings"]["breach_scope_note"]
        assert "XposedOrNot" in note
        assert COVERED[language] in note
        assert UNCOVERED[language] in note


def test_the_method_page_and_the_report_document_both_print_it():
    for path in ("app/web/templates/method.html", "app/web/templates/report.html"):
        page = open(path, encoding="utf-8").read()
        assert "breach_scope_note" in page, f"{path} does not print the breach scope note"


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["ar", "en"])
async def test_the_exported_document_carries_the_sentence(client: AsyncClient, language: str):
    """The export is the artifact a reader keeps, so it cannot be the one that omits it."""
    response = await client.get(f"/sample?lang={language}")

    assert response.status_code == 200
    assert catalogue(language)["strings"]["breach_scope_note"] in response.text


@pytest.mark.asyncio
async def test_the_method_page_carries_the_sentence(client: AsyncClient):
    response = await client.get("/method?lang=en")

    assert response.status_code == 200
    assert catalogue("en")["strings"]["breach_scope_note"] in response.text


def test_the_self_check_line_is_not_labelled_as_the_catalog():
    """14 built-ins were checked; the catalog holds 405. The line says which is which."""
    for language, marker in (("ar", "مش إجمالي الكتالوج"), ("en", "not the catalog total")):
        label = catalogue(language)["strings"]["home_catalog_health"]
        assert marker in label, f"{language} labels the service's own run as the catalog"
