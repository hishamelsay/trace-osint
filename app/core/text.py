"""Counted nouns for the sentences the system writes for a reader.

A sentence that says "1 check(s)" has not decided what it is saying. One function
decides it, so every audit entry, warning and log line takes the same form and a new
sentence cannot invent a third one.

English makes two forms and they are built here. Arabic makes four, and that function
already exists beside the language tables in ``app.web.i18n.plural``: it is not copied
here, because the audit layer writes English and the report layer asks the tables for
its own language.
"""

from __future__ import annotations

#: Plurals English does not make by adding "s". Nothing here needs one today; the map is
#: where an irregular word goes when one arrives, so a sentence never grows a special case
#: of its own.
IRREGULAR: dict[str, str] = {}


def counted(count: int, singular: str, plural_form: str | None = None) -> str:
    """The count with its noun, in the form that count takes: "1 check", "3 checks"."""
    if count == 1:
        return f"{count} {singular}"
    if plural_form is not None:
        return f"{count} {plural_form}"
    return f"{count} {IRREGULAR.get(singular, singular + 's')}"
