"""The catalog's one-line self-check statement, in Arabic, from the same facts.

The English line is written by :meth:`app.collectors.selfcheck.CatalogHealth.sentence`
from the report's own counts. The Arabic page carried that English sentence verbatim
inside an Arabic paragraph, which is the one thing the two editions are not allowed to
do: the reader is reading Arabic and the page hands them English. This module says the
same things from the same fields, and reads nothing the report does not hold.

It is presentation, not measurement: no count is recomputed here, and a field the
report did not record is left unsaid rather than guessed at.
"""

from __future__ import annotations

from typing import Any


def sentence_ar(health: Any) -> str:
    """The health of the catalog in Arabic, or the English line when it cannot be built."""
    try:
        return _build(health)
    except Exception:  # noqa: BLE001 - a page must still render when one line cannot be said
        return str(getattr(health, "sentence", "") or "")


def health_in(language: str, health: Any) -> Any:
    """The health with its sentence in this page's language, everything else unchanged.

    Only the sentence is language-bound; every count the page reads stays the report's
    own, so the two editions cannot disagree about a number.
    """
    if health is None or language != "ar":
        return health
    return _Said(health, sentence_ar(health))


class _Said:
    """One health object with its sentence replaced; every other attribute passes through."""

    __slots__ = ("_health", "sentence")

    def __init__(self, health: Any, sentence: str) -> None:
        self._health = health
        self.sentence = sentence

    def __getattr__(self, name: str) -> Any:
        return getattr(self._health, name)


def _build(health: Any) -> str:
    checked = int(getattr(health, "checked", 0) or 0)
    total = int(getattr(health, "coverage_total", 0) or 0)
    verified = int(getattr(health, "verified", 0) or 0)
    failed = int(getattr(health, "failed", 0) or 0)
    blocked = int(getattr(health, "blocked", 0) or 0)
    no_fixture = int(getattr(health, "no_fixture", 0) or 0)
    days = getattr(health, "oldest_fixture_days", None)
    enabled_clause = _enabled_clause(health)

    if getattr(health, "checked_at", None) is None:
        # Lead with the absence of a record, exactly as the English line does: a zero here
        # would read as a tool that is not ready, on a tool that will happily scan.
        window = (
            "ومنصّات الكتالوج ماتأكدتش من القياسات."
            if days is None
            else (
                "وآخر تأكيد لمنصّات الكتالوج على القياسات كان قبل يوم."
                if days == 1
                else f"وآخر تأكيد لمنصّات الكتالوج على القياسات كان قبل {days} يوم."
            )
        )
        return f"مفيش فحص ذاتي مسجّل على النسخة دي؛ {window}{enabled_clause}"

    window = (
        "والتحقّق تم في نفس اليوم"
        if days in (0, 1)
        else f"والتحقّق تم خلال {days} يوم"
    )
    line = (
        f"اتفحص {checked} من {total} منصّة، {window}: "
        f"{verified} متحقّقة، {failed} فاشلة، {blocked} محجوبة، "
        f"و{no_fixture} من غير قياس.{enabled_clause}{_missing_clause(health)}"
    )
    return line


def _enabled_clause(health: Any) -> str:
    """How much of the catalog a run contacts, said only when the report recorded it."""
    enabled = getattr(health, "enabled", None)
    total = int(getattr(health, "total", 0) or 0)
    if enabled is None:
        return ""
    counted = getattr(health, "enabled_current", None)
    if counted is not None and counted != enabled:
        return f" و{counted} من {total} مفعّلة."
    if getattr(health, "missing_checkable", ()):
        if int(enabled) == total:
            return f" وكل الـ{total} اللي بيغطيها مفعّلة."
        return f" و{enabled} من {total} اللي بيغطيها مفعّلة."
    return f" و{enabled} من {total} مفعّلة."


def _missing_clause(health: Any) -> str:
    """What this result cannot speak about: a stale row, or a platform with no collector."""
    parts: list[str] = []
    stale = tuple(getattr(health, "missing_checkable", ()) or ())
    if stale:
        parts.append(
            " ومفيش حكم على " + "، ".join(stale) + " لأن النتيجة دي اتكتبت قبل ما تدخل الكتالوج."
        )
    blind = tuple(getattr(health, "uncheckable", ()) or ())
    if blind:
        parts.append(
            " والكتالوج فيه " + "، ".join(blind) + " من غير جامع في النسخة دي، فمفيش حكم عليها."
        )
    return "".join(parts)
