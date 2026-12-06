"""The two copies a reader wants are on the page they are already reading.

The HTML and PDF links existed only on the export document, behind the button that
opens it, so a reader standing on the summary page asked where they were. The
summary page now offers both, in the edition of the page itself, and a run that
has not finished says when they open rather than offering a link the API refuses.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.core.states import FindingState
from app.db.session import Database
from tests.test_pages import make_run


@pytest.mark.parametrize(
    "lang,labels",
    [
        ("en", ("Download the HTML file", "Download the PDF")),
        ("ar", ("نسخة HTML", "نسخة PDF")),
    ],
)
async def test_the_summary_page_offers_both_copies_in_both_languages(
    client: AsyncClient, db: Database, lang: str, labels: tuple[str, str]
) -> None:  # type: ignore[no-untyped-def]
    investigation_id = await make_run(db, [("github", FindingState.FOUND)])

    response = await client.get(f"/investigations/{investigation_id}?lang={lang}")

    assert response.status_code == 200, response.text
    text = response.text
    assert 'id="export-links"' in text
    assert f'href="/api/investigations/{investigation_id}/export?format=html&lang={lang}"' in text
    assert f'href="/api/investigations/{investigation_id}/export?format=pdf&lang={lang}"' in text
    for label in labels:
        assert label in text


async def test_a_run_that_has_not_finished_says_when_the_copies_open(
    client: AsyncClient, db: Database
) -> None:
    """The API refuses an export of a running run with 409, so the page does not offer one."""
    investigation_id = await make_run(db, [("github", FindingState.FOUND)], status="running")

    response = await client.get(f"/investigations/{investigation_id}")

    assert response.status_code == 200, response.text
    assert 'id="export-links"' not in response.text
    assert 'id="export-waiting"' in response.text
    assert "/export?format=pdf" not in response.text
