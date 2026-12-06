"""The confidence explanation, in Arabic, from the same fields the English one reads.

The English paragraph is built by :func:`app.results.explain.explain` from the state, the
verification class, the score and the stored evidence sentence. This module says the same
things from the same inputs: what the score rests on, which platform, what the evidence was,
and what the finding does not cover. The "does not cover" list is the catalogue's own Arabic
table, not a second translation of it.
"""

from __future__ import annotations

from typing import Any

from app.core.states import FindingState, VerificationStatus
from app.results.explain import missing_key
from app.web.i18n import ar

#: What a score means, said once, so every explanation ends the same way.
SEMANTICS = (
    "درجة الثقة بتوصف قوة الدليل ورا النتيجة الواحدة، ومش احتمال إن حسابين بتوع نفس الشخص، "
    "وتطابق المعرّفين عمره ما بيثبت هوية."
)

_BASIS: dict[str, str] = {
    "FOUND": "المنصّة ردّت بشكل بتعتبره قواعدها حساب موجود، والدليل محفوظ مع النتيجة",
    "NOT_FOUND": "المنصّة ردّت بإشارة الغياب اللي قواعدها بتوثّقها، والغياب صحيح وقت الفحص",
    "UNKNOWN": "الفحص ماخلصش بإجابة تقدر تفرّق بين موجود ومش موجود، فالدرجة بتوصف الدليل المتاح مش حكم على الحساب",
    "RATE_LIMITED": "المنصّة رفضت الفحص بسبب عدد الطلبات، فمفيش دليل على وجود أو غياب",
    "ERROR": "الطلب فشل قبل ما يوصل لإجابة، فمفيش دليل على وجود أو غياب",
}


def explain_arabic(
    *,
    state: str,
    verification: str,
    confidence: float | None,
    evidence: str | None,
    platform: str | None = None,
) -> dict[str, Any]:
    """The Arabic explanation, in the same shape the row renders."""
    state_key = str(state or "").split(".")[-1].upper()
    verification_key = str(verification or "").split(".")[-1].lower()
    try:
        missing = ar.MISSING.get(
            missing_key(FindingState(state_key), VerificationStatus(verification_key))
        ) or ()
    except ValueError:
        missing = ()

    basis = _BASIS.get(state_key, "الدليل المسجّل مع النتيجة هو اللي بتقوم عليه الدرجة")
    lrm = "\u200e"
    if confidence is None:
        opening = f"مفيش درجة ثقة مسجّلة، لأن {basis}."
    else:
        opening = f"درجة الثقة {confidence:.2f}، لأن {basis}."
    platform_line = f" المنصّة كانت {lrm}{platform}{lrm}." if platform else ""
    evidence_line = (
        " نص الدليل مش موجود في النتيجة، فمفيش حاجة مخزّنة بتقول الدرجة قامت على إيه."
        if not evidence
        else ""
    )
    summary = f"{opening}{platform_line}{evidence_line} اللي مش مغطّى: {'; '.join(missing)}. {SEMANTICS}"
    return {"score": confidence, "basis": basis, "evidence": evidence, "missing": tuple(missing), "summary": summary}
