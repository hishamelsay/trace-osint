"""The email section says what it can and cannot answer.

The panel reads the address and its domain; it is not an account search, and only one
source answers without a key. A reader who is not told that reads an empty section as a
clean bill of health. Both languages have to say it, and the page has to render it.
"""

from __future__ import annotations

from pathlib import Path

from app.web.i18n import ar, en

TEMPLATE = Path("app/web/templates/investigation.html")


def test_both_languages_carry_the_warning():
    for strings in (en.STRINGS, ar.STRINGS):
        text = strings.get("email_warning", "")
        assert text.strip(), "the email warning is missing from a language"
        assert "Gravatar" in text


def test_the_email_panel_renders_the_warning():
    page = TEMPLATE.read_text(encoding="utf-8")
    email_section = page.split("{% if email %}", 1)[1].split("{% endif %}", 1)[0]
    assert "S['email_warning']" in email_section
