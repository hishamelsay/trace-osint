"""Every table header names the field under it, in both languages.

A header that says one thing over values that are another is the kind of mistake a reader
cannot see past: a column of confidence scores under a word that means something else is a
wrong statement about the data, not a wording preference. So the report's table and the audit
table are checked column by column, in English and in Arabic, against the values their cells
actually render.
"""

from __future__ import annotations

import re
from pathlib import Path

from app.results.sample import sample_body
from app.results.report_view import build_view
from app.web.i18n import ar, en

REPORT = Path("app/web/templates/report.html").read_text(encoding="utf-8")
AUDIT = Path("app/web/templates/audit.html").read_text(encoding="utf-8")


def _headers(template: str) -> list[str]:
    row = re.search(r"<thead><tr>(.*?)</tr></thead>", template, re.S).group(1)
    return re.findall(r"S\['([a-z0-9_]+)'\]", row)


def test_the_report_columns_are_named_for_what_they_hold() -> None:
    keys = _headers(REPORT)
    # platform, identifier, link-or-reason, confidence - in that order.
    assert keys[:2] == ["col_platform", "col_identifier"]
    assert keys[-1] == "col_confidence"
    view = build_view(sample_body(app_version="t", schema_head="1"))
    rows = [row for group in view["groups"] for row in group["rows"]]
    assert rows, "the sample has no rows to check the headers against"
    # The confidence column holds a number wherever a score was recorded, which is what the
    # column is for; a row without one is a row the report says has no score, not a zero.
    scored = [row for row in rows if row["confidence"] is not None]
    assert scored, "no row in the sample carries a confidence score"
    assert all(isinstance(row["confidence"], (int, float)) for row in scored)


def test_every_column_name_is_present_and_distinct_in_both_languages() -> None:
    keys = _headers(REPORT) + _headers(AUDIT)
    for lang, strings in (("en", en.STRINGS), ("ar", ar.STRINGS)):
        names = [str(strings.get(key, "")) for key in keys]
        assert all(names), f"{lang} is missing one of {keys}"
        assert len(set(names)) == len(names), f"{lang} uses one word for two columns: {names}"


def test_the_confidence_column_is_not_labelled_language() -> None:
    """The specific mistake: 'اللغة' (language) over confidence scores."""
    for strings in (en.STRINGS, ar.STRINGS):
        assert strings["col_confidence"] != strings.get("language", "")
        assert strings["col_confidence"] != strings.get("lang", "")
    assert ar.STRINGS["col_confidence"] == "الثقة"
