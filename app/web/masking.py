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

#: The actor an entry carries when nobody named themselves. It is a word, not a name.
UNATTRIBUTED = "unattributed"


def mask_identifier(kind: object, value: str) -> str:
    """Return the short form of an identifier for a public list.

    A phone number keeps about a third of its digits at each end, never fewer
    than four at the front and three at the back; an email address keeps
    the first character of its local part and its domain; anything else - a
    username - is returned unchanged.
    """
    text = (value or "").strip()
    if not text:
        return ""
    name = str(getattr(kind, "value", kind)).casefold()
    if "phone" in name:
        digits = re.sub(r"\D", "", text)
        if len(digits) <= 7:
            return "..."
        head = max(4, len(digits) // 3)
        tail = max(3, len(digits) // 3)
        if head + tail >= len(digits):
            head, tail = 4, 3
        prefix = "+" if text.startswith("+") else ""
        return f"{prefix}{digits[:head]}...{digits[-tail:]}"
    if "email" in name or "@" in text:
        local, _, domain = text.partition("@")
        if not domain:
            return "..."
        return f"{local[:1]}***@{domain}" if len(local) > 1 else f"***@{domain}"
    return text


def mask_operator(name: str) -> str:
    """The short form of a self-declared operator name for a public list.

    A name typed into a box on a public page is a claim, not a byline: the system never
    authenticated it, so a list anyone can read shows enough to tell two runs apart and not
    enough to harvest a name. The run page still carries it, because a run page is about one
    investigation rather than a directory of them.
    """
    text = (name or "").strip()
    if not text or text == UNATTRIBUTED:
        return text
    if len(text) <= 3:
        return "..."
    return f"{text[0]}...{text[-1]}"
