"""The identifier panels, computed once and carried in the body (2026-12-06).

A username run is a list of platform answers. An email or a phone run is a panel:
facts about the identifier itself, which no platform check reports. Those panels
used to be built in the web layer, so the page showed them and the PDF did not -
the same drift the shared body exists to prevent. They are now computed once per
request and stored in the body, and every rendering reads them from there.

The builders are the ones the page always used (:mod:`app.results.email` and
:mod:`app.results.phone`); nothing here re-derives a fact of its own.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

from app.results.breaches import default_checker
from app.results.email import email_panel
from app.results.phone import phone_panel


def _kind(target: Mapping[str, Any]) -> str:
    return str(target.get("kind") or "").split(".")[-1].lower()


async def panels_for(targets: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """The panels for this investigation's targets, or ``None`` where none applies.

    One email target and one phone target: a run has one of each at most, and a
    second would be the same identifier checked twice.
    """
    email: dict[str, Any] | None = None
    phone: dict[str, Any] | None = None
    for target in targets:
        kind = _kind(target)
        value = str(target.get("value") or "")
        if kind == "email" and email is None:
            email = await email_panel(value, breach_check=default_checker().check)
        elif kind == "phone" and phone is None:
            phone = phone_panel(value)
    return {"email": email, "phone": phone}
