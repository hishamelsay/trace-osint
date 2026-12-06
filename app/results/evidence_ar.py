"""The recorded evidence, said in Arabic from the row's own fields.

The stored ``evidence_summary`` is written in English by the collector that made the check,
and it is the record: it stays exactly as written, in the JSON export and in the log. The
Arabic edition of the report says the same thing from the fields the row already carries -
the platform, the identifier, the state and the verification class - and keeps the stored
sentence one click away rather than dropping it. What the Arabic sentence may not do is claim
a detection rule the row cannot prove, so each class has one sentence that is true of every
check in it.
"""

from __future__ import annotations

from typing import Any

#: One sentence per (outcome, verification class). Every check in a class is described by
#: the same true sentence rather than by a rule the row does not record.
_BY_CLASS: dict[tuple[str, str], str] = {
    ("FOUND", "verified"): (
        "المنصّة «{platform}» رجّعت سجل حسابها نفسه للمعرّف «{identifier}»، والسجل بيطابق المعرّف. "
        "الحساب موجود وقت الفحص، وده مش دليل إنه بتاع شخص معيّن."
    ),
    ("FOUND", "indicator"): (
        "المنصّة «{platform}» ردّت بصفحة فيها المعرّف «{identifier}»، لكن سجلها الرسمي للحساب "
        "مكانش متاح في الفحص. مسجّل كإشارة مش حساب متحقّق: الصفحة ممكن تكون قالب عام أو 404 ناعم."
    ),
    ("NOT_FOUND", "verified"): (
        "المنصّة «{platform}» ردّت بإشارة الغياب الموثّقة عندها للمعرّف «{identifier}»، ونفس المضيف "
        "مابيردّش على مسار غير موجود بالشكل ده. يعني مفيش حساب بالمعرّف ده وقت الفحص."
    ),
    ("NOT_FOUND", "indicator"): (
        "المنصّة «{platform}» ردّت بشكل بيدل على الغياب للمعرّف «{identifier}»، لكن الإشارة مش "
        "موثّقة كإشارة غياب عندها. مسجّل كإشارة مش غياب متحقّق."
    ),
    ("FOUND", ""): (
        "المنصّة «{platform}» ردّت بشكل بتعتبره قواعدها حساب موجود للمعرّف «{identifier}». "
        "الدليل محفوظ في السجل."
    ),
    ("NOT_FOUND", ""): (
        "المنصّة «{platform}» ردّت بشكل بتعتبره قواعدها مفيش حساب للمعرّف «{identifier}». "
        "الغياب صحيح وقت الفحص، وممكن يتعمل حساب بعده."
    ),
    ("UNKNOWN", ""): (
        "الفحص على «{platform}» للمعرّف «{identifier}» ماخلصش بإجابة تقدر تفرّق بين موجود ومش موجود. "
        "السبب مكتوب في سطر السبب تحت."
    ),
    ("RATE_LIMITED", ""): (
        "المنصّة «{platform}» رفضت الفحص بسبب عدد الطلبات للمعرّف «{identifier}». الرفض مش غياب."
    ),
    ("ERROR", ""): (
        "الطلب على «{platform}» للمعرّف «{identifier}» فشل قبل ما يوصل لإجابة. الفشل مش غياب."
    ),
}


def arabic_evidence(row: dict[str, Any]) -> str | None:
    """The Arabic sentence for one finding row, or None when the class has none yet."""
    state = str(row.get("state") or "").upper()
    verification = str(row.get("verification") or "")
    template = _BY_CLASS.get((state, verification)) or _BY_CLASS.get((state, ""))
    if template is None:
        return None
    # Latin platform names and handles sit inside Arabic sentences, so each is isolated with
    # directional marks: without them the punctuation of a quoted value jumps to the wrong end
    # of the line and the sentence reads backwards at the seam.
    lrm = "\u200e"
    return template.format(
        platform=f"{lrm}{row.get('platform') or 'منصّة'}{lrm}",
        identifier=f"{lrm}{row.get('identifier') or ''}{lrm}",
    )
