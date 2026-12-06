"""How an identifier is shown in a list that anyone can read.

The history page is public, and a list of identifiers is a directory: a casual
visitor or a crawler can harvest phone numbers and email addresses from it. A
username is not private in the same way, so it is shown as it is.

This is a display change and not a security control: the row links to the run,
and the run page names the identifier in full, because a report that will not say
what it is about is useless.
"""

from __future__ import annotations

import re


def mask_identifier(kind: object, value: str) -> str:
    """Return the short form of an identifier for a public list.

    A phone number keeps its first two and last two digits; an email address keeps
    the first character of its local part and its domain; anything else - a
    username - is returned unchanged.
    """
    text = (value or "").strip()
    if not text:
        return ""
    name = str(getattr(kind, "value", kind)).casefold()
    if "phone" in name:
        digits = re.sub(r"\D", "", text)
        if len(digits) <= 4:
            return "…"
        prefix = "+" if text.startswith("+") else ""
        return f"{prefix}{digits[:2]}…{digits[-2:]}"
    if "email" in name or "@" in text:
        local, _, domain = text.partition("@")
        if not domain:
            return "…"
        return f"{local[:1]}***@{domain}" if len(local) > 1 else f"***@{domain}"
    return text
