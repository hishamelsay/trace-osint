"""Language catalogues for the report document (2026-12-06).

One module per language, same keys, plus a ``MISSING`` table for the "what this
does not cover" lists. A catalogue is what a rendering receives: the strings, the
language, the writing direction, and that table. Nothing else varies between the
English edition and the Arabic one, which is why they cannot drift apart.

The interface outside the document is still English. A catalogue that has not
translated every key falls back to English for the rest, so a half-translated
screen cannot break; the report's own keys are the exception, and
``tests/test_report_language.py`` fails if one of them is missing rather than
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
    strings["js"] = en.STRINGS["js"]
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
