"""Language catalogues for the report document (2026-12-06).

One module per language, same keys, plus a ``MISSING`` table for the "what this
does not cover" lists. A catalogue is what a rendering receives: the strings, the
language, the writing direction, and that table. Nothing else varies between the
English edition and the Arabic one, which is why they cannot drift apart.

The interface outside the document is still English. A catalogue that has not
translated every key falls back to English for the rest, so a half-translated
screen cannot break; the report's own keys are the exception, and
``tests/test_report_surface.py`` fails if one of them is missing rather than
letting the Arabic edition quietly print English.
"""

from __future__ import annotations

from typing import Any

from app.results.explain import MISSING as MISSING_EN
from app.web.i18n import ar, en

#: The languages the report document exists in. The first is the default.
LANGUAGES: dict[str, Any] = {"en": en, "ar": ar}
DEFAULT_LANGUAGE = "en"


def is_supported(lang: str | None) -> bool:
    """Whether this catalogue name is one the report can be rendered in."""
    return (lang or DEFAULT_LANGUAGE) in LANGUAGES


def plural(lang: str, noun: str, count: int) -> str:
    """The counted noun in this language, for this count.

    English has two forms and Arabic four: one, two, three to ten (broken plural),
    and eleven and above (singular accusative). One function decides that, so no
    template has to guess which form a number takes.
    """
    forms = (ar.PLURALS if lang == "ar" else en.PLURALS).get(noun)
    if not forms:
        return ""
    if lang == "ar":
        if count == 1:
            return forms[0]
        if count == 2:
            return forms[1]
        if 3 <= count <= 10:
            return forms[2]
        return forms[3]
    return forms[0] if count == 1 else forms[1]


def counted_phrase(lang: str, noun: str, count: int) -> str:
    """The numeral with its noun as one phrase, in the form this language needs.

    English always prints the numeral. Arabic carries one and two in the word itself -
    "فحص واحد" is "one check" and "فحصان" is "two checks" - so a numeral in front of those
    two doubles the count: "1 فحص واحد" says one twice. There the word stands alone.
    """
    word = plural(lang, noun, count)
    if not word:
        return str(count)
    if lang == "ar" and count in (1, 2):
        return word
    return f"{count} {word}"


def catalogue(lang: str | None = None) -> dict[str, Any]:
    """The report catalogue for one language.

    ``strings`` holds every key the English catalogue holds; a key the translation
    has not reached yet keeps its English value. ``missing`` is the language's
    "what this does not cover" table, keyed the same way as the English one.
    """
    name = lang if lang in LANGUAGES else DEFAULT_LANGUAGE
    module = LANGUAGES[name]
    strings: dict[str, Any] = dict(en.STRINGS)
    strings.update({key: value for key, value in module.STRINGS.items() if key != "js"})
    # The browser scripts get the same treatment as the page: this language's words where
    # it has them, English for the rest. A script string the translation has not reached
    # yet stays readable instead of printing nothing, and a page that renders its own
    # language around a script line cannot end up with two languages in one sentence.
    scripts: dict[str, Any] = dict(en.STRINGS["js"])
    scripts.update(module.STRINGS.get("js") or {})
    strings["js"] = scripts
    return {
        "name": name,
        "strings": strings,
        "lang": module.LANG,
        "dir": module.DIR,
        "missing": getattr(module, "MISSING", MISSING_EN),
    }


def available() -> tuple[str, ...]:
    """The catalogue names, for a route that offers a language switch."""
    return tuple(LANGUAGES)
