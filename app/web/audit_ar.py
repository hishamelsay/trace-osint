"""The audit log in Arabic, rendered from the entry's own structured detail.

The log stores a plain-language English sentence beside the structured ``detail``, written at
the moment the entry is recorded. That sentence is the record and it never changes, which is
what an audit log is for. So the Arabic page does not translate the stored sentence: it reads
the same ``detail`` the sentence was written from and says the same thing in Arabic. When an
action has no Arabic rendering yet, the caller prints the stored sentence rather than a gap.
"""

from __future__ import annotations

from typing import Any, Final

#: How each identifier kind is named in a sentence.
KIND_WORDS: Final[dict[str, str]] = {
    "username": "اسم مستخدم",
    "email": "بريد إلكتروني",
    "phone": "رقم هاتف",
}

#: How each state is named, and what it means in one clause.
STATE_WORDS: Final[dict[str, str]] = {
    "FOUND": "موجود",
    "NOT_FOUND": "مش موجود",
    "UNKNOWN": "مش قادر أتحقق",
    "RATE_LIMITED": "مرفوض بسبب طلبات كثيرة",
    "ERROR": "الطلب فشل",
}

VERIFICATION_WORDS: Final[dict[str, str]] = {
    "verified": "بدليل متحقَّق",
    "indicator": "بإشارة غير مؤكَّدة",
}


def _targets_phrase(targets: list[dict[str, Any]]) -> str:
    """'اسم مستخدم «x»' for one, and a count for many, without a plural guess."""
    parts = []
    for target in targets or []:
        kind = KIND_WORDS.get(str(target.get("kind", "")), "معرّف")
        parts.append(f"{kind} «{target.get('value', '')}»")
    if not parts:
        return "بدون معرّفات"
    if len(parts) == 1:
        return parts[0]
    return "، ".join(parts[:-1]) + " و" + parts[-1]


def arabic_summary(action: str, detail: dict[str, Any] | None) -> str | None:
    """The Arabic sentence for one entry, or None when this action has no rendering yet."""
    d = detail or {}
    operator = d.get("operator") or "غير منسوب"

    if action == "investigation.created":
        sources = d.get("selected_sources")
        scope = (
            "كل المصادر المسجّلة" if not sources else "، ".join(str(s) for s in sources)
        )
        consent = (
            " والمشغّل أقرّ إن المعرّف بتاعه أو إن صاحبه وافق على الفحص"
            if d.get("consent_declared")
            else ""
        )
        return (
            f"المشغّل «{operator}» أنشأ تحقيقًا لـ{_targets_phrase(d.get('targets') or [])}. "
            f"نطاق الفحص: {scope}.{consent} مفيش أي حاجة اتفحصت لسه."
        )

    if action == "investigation.run_started":
        tasks = d.get("total_tasks")
        skipped = d.get("skipped_pairs") or 0
        tail = f" واتشال من الخطة {skipped} زوج." if skipped else ""
        return (
            f"المشغّل «{operator}» بدأ التشغيل: {tasks} فحص في الطابور، واحد لكل معرّف ولكل مصدر.{tail} "
            "مفيش أي حاجة اتكتبت على المنصّات؛ كل فحص قراءة عامة واحدة."
        )

    if action == "investigation.completed":
        return "التشغيل خلص، وكل فحص في خطته اتردّ عليه."

    if action == "investigation.failed":
        return "التشغيل وقف قبل ما يخلص، بسبب خطأ أو لأن العملية اتوقفت. اللي خلص مسجّل، والناقص مش سلبي."

    if action == "investigation.cancelled":
        return f"المشغّل «{operator}» ألغى التحقيق قبل ما يخلص. الفحوصات اللي ماتعملتش ناقصة، مش سلبية."

    if action == "investigation.deleted":
        return f"المشغّل «{operator}» حذف التحقيق وكل اللي اتبنى عليه. سطر التدقيق ده بيفضل."

    if action == "investigation.exported":
        digest = d.get("sha256") or d.get("body_sha256")
        tail = f" وهاش جسم التقرير {digest}." if digest else ""
        return f"المشغّل «{operator}» صدّر تقرير التحقيق.{tail}"

    if action in ("probe.recorded", "probe.changed"):
        platform = d.get("platform") or "منصّة"
        kind = KIND_WORDS.get(str(d.get("target_kind", "")), "معرّف")
        state = STATE_WORDS.get(str(d.get("state", "")), str(d.get("state", "")))
        verification = VERIFICATION_WORDS.get(
            str(d.get("verification_status", "")), str(d.get("verification_status", ""))
        )
        status = d.get("http_status")
        status_phrase = f"HTTP {status}، " if status is not None else ""
        confidence = d.get("confidence")
        confidence_phrase = f" وثقة {confidence}" if confidence is not None else ""
        changed = " الفحص الجديد اختلف عن المخزّن، والاتنين محفوظين." if d.get("changed") else ""
        verb = "اتسجّل" if action == "probe.recorded" else "اتسجّل التغيير"
        return (
            f"اتفحص {kind} «{d.get('target_value', '')}» على {platform}: {status_phrase}"
            f"{state} {verification}{confidence_phrase}. {verb} كـنتيجة رقم {d.get('finding_id', '')} "
            f"مرتبطة بمشاهدة رقم {d.get('observation_id', '')}.{changed}"
        )

    return None
