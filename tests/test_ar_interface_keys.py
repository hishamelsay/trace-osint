"""Every string the interface renders exists in both languages.

The catalogue falls back to English when a key is missing, which is the right behaviour for
a half-translated screen: it cannot break. But a fallback is invisible in the code and very
visible on the page - the Arabic home page printed its whole Method section as empty rows
because twelve keys were missing and the fallback had nothing to fall back to for the report
surface. So the pages a reader actually lands on are checked: every key their templates name
has to exist in English and in Arabic.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.web.i18n import ar, en

TEMPLATES = Path("app/web/templates")
#: The pages the interface shows a reader: the landing page, a running scan, its report,
#: and the sample that stands in for a finished one. The audit and statistics pages are
#: still English and are listed in docs/stage5-i18n-gap.md.
PAGES = ("base.html", "home.html", "investigation.html", "report.html", "live.html")

KEY = re.compile(r"S\[['\"]([a-z0-9_]+)['\"]\]")


def _keys(page: str) -> set[str]:
    return set(KEY.findall((TEMPLATES / page).read_text(encoding="utf-8")))


@pytest.mark.parametrize("page", PAGES)
def test_every_key_the_page_names_exists_in_both_languages(page: str) -> None:
    keys = _keys(page)
    assert keys, f"{page} names no strings at all, which cannot be right"
    assert sorted(k for k in keys if k not in en.STRINGS) == [], f"{page} names a key English does not have"
    assert sorted(k for k in keys if k not in ar.STRINGS) == [], f"{page} would fall back to English"


def test_every_state_that_could_not_conclude_has_a_reason_in_both_languages() -> None:
    """The five stored states fold into three outcomes, and each refusal needs its reason.

    Found and not found have names; the three that could not conclude are shown with the
    reason the report picks by state word, so each of the three needs one in both languages
    or the row prints blank and reads as a result.
    """
    from app.core.states import FindingState

    for state in (FindingState.UNKNOWN, FindingState.RATE_LIMITED, FindingState.ERROR):
        key = f"doc_cnc_{state.value.lower()}"
        for strings in (en.STRINGS, ar.STRINGS):
            assert str(strings.get(key, "")).strip(), f"{key} is missing"

    for key in ("found", "not_found", "cnc"):
        for strings in (en.STRINGS, ar.STRINGS):
            assert str(strings.get(key, "")).strip(), f"{key} has no name"
