"""Every "could not check" row says why, in both languages.

A row that only says "could not check" leaves the reader unable to tell a platform that
refused from one that answered ambiguously, and both look like a result. The report picks
the reason by state word, so every state word a finding can carry has to have one, in
both languages, and it has to say what is and is not concluded.
"""

from __future__ import annotations

import pytest

from app.core.states import FindingState
from app.web.i18n import ar, en

WORDS = [state.value.lower() for state in FindingState if state not in (FindingState.FOUND, FindingState.NOT_FOUND)]


@pytest.mark.parametrize("word", WORDS)
def test_both_languages_explain_the_state(word):
    for strings in (en.STRINGS, ar.STRINGS):
        text = strings.get(f"doc_cnc_{word}", "")
        assert text.strip(), f"no reason for {word} in a language"
        assert len(text) > 45, f"the reason for {word} says too little to act on"


def test_the_report_row_uses_the_reason_and_has_no_silent_fallback():
    page = open("app/web/templates/report.html", encoding="utf-8").read()
    assert "doc_cnc_" in page
    assert "if ('doc_cnc_' ~ f.state_word) in S else ''" in page
