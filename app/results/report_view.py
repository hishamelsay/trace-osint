"""One view of the export body, for every rendering (2026-12-06).

The JSON body is canonical and every file is built from it: the PDF, the HTML
document and the JSON itself. This module is the step between the two. It reads
the body once and derives the things a rendering needs - which findings are in
which group, the identifier each row belongs to, the list of what the evidence
does not cover - so no rendering derives a fact of its own.

Why it exists: the PDF and the page had each grown their own copy of the same
arithmetic (counts, groups, the row's identifier), and a fix in one of them did
not reach the other. A rendering here may choose words and layout; it may not
count, group, or decide what a row is about.

Nothing in this module reads a database, the network or a clock: the body in,
the view out, the same view for every edition of the report. The one thing that
does vary by edition is the wording of the "does not cover" lists, which is
passed in as a table keyed by :func:`app.results.explain.missing_key`.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from app.collectors.registry import platform_label
from app.results.evidence_ar import arabic_evidence
from app.results.explain import MISSING, missing_key

#: The three outcomes a finding can be in, in the order the report prints them.
OUTCOME_KEYS = ("found", "not_found", "could_not_check")


def outcome(state: str) -> str:
    """One of three words, from any of the five stored states."""
    word = str(state).split(".")[-1]
    if word == "FOUND":
        return "found"
    if word == "NOT_FOUND":
        return "not_found"
    return "could_not_check"


def _state_word(state: str) -> str:
    """The stored state without its class prefix, for a string key."""
    return str(state).split(".")[-1].lower()



#: How an email panel's four policy blocks name their state.
_PANEL_STATE_PREFIX = "email_mx_"


def _flag(word: str) -> str:
    """A stored boolean as a catalogue key, so every edition translates its own yes."""
    return "yes" if word else "no"


def _email_rows(panel: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The email panel as label/value rows, in the order a reader asks for them."""
    rows: list[dict[str, Any]] = [
        {"label_key": "email_address", "value": str(panel.get("normalized") or ""), "mono": True},
        {"label_key": "email_domain", "value": str(panel.get("domain") or ""), "mono": True},
    ]
    role = panel.get("role") or {}
    rows.append(
        {
            "label_key": "email_role",
            "flag_key": _flag(bool(role.get("is_role"))),
            "value": str(role.get("detail") or ""),
        }
    )
    for field in ("mx", "spf", "dmarc", "rdap"):
        block = panel.get(field) or {}
        state = str(block.get("state") or "unknown")
        extra: list[str] = []
        records = block.get("records") or []
        if field == "mx":
            extra = [
                "%s %s" % (record.get("priority"), record.get("host"))
                for record in records
                if record.get("host")
            ]
        elif block.get("record"):
            extra = [str(block["record"])]
        elif field == "rdap":
            extra = [
                "%s: %s" % (fact.get("label"), fact.get("value"))
                for fact in (block.get("facts") or [])
            ]
        rows.append(
            {
                "label_key": "email_" + field,
                "state_key": _PANEL_STATE_PREFIX + state,
                "value": str(block.get("detail") or ""),
                "extra": extra,
                "mono_extra": True,
            }
        )
    breaches = panel.get("breaches")
    if breaches is not None:
        state = str(breaches.get("state") or "unknown")
        items = breaches.get("items") or []
        rows.append(
            {
                "label_key": "email_breaches",
                "state_key": "email_breach_" + state,
                "value": str(breaches.get("count")) if state == "found" else "",
                "extra": [
                    "%s (%s)" % (i.get("name"), i.get("date") or "-") for i in items
                ],
                "mono_extra": True,
            }
        )
    disposable = panel.get("disposable") or {}
    rows.append(
        {
            "label_key": "email_disposable",
            "flag_key": _flag(bool(disposable.get("is_disposable"))),
            "value": str(disposable.get("detail") or ""),
        }
    )
    return rows


def _phone_rows(panel: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The phone panel as label/value rows. Nothing here is a platform answer."""
    rows: list[dict[str, Any]] = []
    for label, field, mono in (
        ("phone_number", "normalized", True),
        ("phone_country", "country", False),
        ("phone_region", "region", False),
        ("phone_line", "line_type", False),
        ("phone_carrier", "carrier", False),
        ("phone_timezone", "timezone", False),
    ):
        value = panel.get(field)
        if value in (None, ""):
            continue
        row: dict[str, Any] = {"label_key": label, "value": str(value), "mono": mono}
        if field == "line_type" and panel.get("line_type_key"):
            # The line type is a label, not a stored value: the Arabic edition prints
            # «موبايل» where the English one prints "mobile". The page reads the key
            # from the panel; the PDF reads it from here, so both say the same word.
            row["value_key"] = "phone_type_" + str(panel["line_type_key"])
        rows.append(row)
    if panel.get("valid") is not None:
        rows.append({"label_key": "phone_valid", "flag_key": _flag(bool(panel.get("valid"))), "value": ""})
    breaches = panel.get("breaches")
    if breaches is not None:
        state = str(breaches.get("state") or "unknown")
        items = breaches.get("items") or []
        breach_row: dict[str, Any] = {
            "label_key": "phone_breaches",
            "state_key": "phone_breach_" + state,
            "value": "",
            "extra": [str(item.get("name")) for item in items if item.get("name")],
            "mono_extra": True,
        }
        # A check that produced no answer says why, in the reader's language: the reason
        # is a catalogue key, not an English sentence stored in the body.
        if state == "unknown" and breaches.get("reason_key"):
            breach_row["value_key"] = str(breaches["reason_key"])
        rows.append(breach_row)
    if panel.get("disclaimer"):
        rows.append({"label_key": "phone_disclaimer", "value": str(panel["disclaimer"])})
    return rows


def _notes_without_repeats(
    notes: list[str], rows: list[dict[str, Any]]
) -> list[str]:
    """Drop a note that only repeats a row.

    The phone panel carries its disclaimer twice: once as a row and once as a note,
    and the time zone appears in both. Printed as they come, the page says the same
    sentence twice, which reads as a rendering bug rather than as emphasis.
    """
    values = [str(row.get("value") or "").strip() for row in rows]
    out: list[str] = []
    for note in notes:
        text = str(note).strip()
        if not text:
            continue
        if any(value and (text == value or text in value or value in text) for value in values):
            continue
        out.append(text)
    return out


def _counted_phrase(lang: str, noun: str, count: int) -> str:
    """The numeral and its noun, in the one form the language prints."""
    from app.web.i18n import counted_phrase

    return counted_phrase(lang, noun, count)


def _plural(lang: str, noun: str, count: int) -> str:
    """The counted noun, from the language tables, without importing the web layer."""
    from app.web.i18n import plural

    return plural(lang, noun, count)


def _audit_numbers(detail: Mapping[str, Any], lang: str = "en") -> dict[str, Any]:
    """The numbers an audit sentence is built from, defaulted so a template cannot fail."""
    numbers: dict[str, Any] = {}
    for key in (
        "total_tasks",
        "completed_tasks",
        "failed_tasks",
        "interrupted_tasks",
        "skipped_pairs",
    ):
        numbers[key] = int(detail.get(key) or 0)
    numbers["outcome"] = str(detail.get("outcome") or "")
    for key, noun in (
        ("total_tasks", "check"),
        ("completed_tasks", "check"),
        ("failed_tasks", "check"),
        ("interrupted_tasks", "check"),
        ("skipped_pairs", "pair"),
    ):
        numbers[key + "_word"] = _plural(lang, noun, numbers[key])
        numbers[key + "_phrase"] = _counted_phrase(lang, noun, numbers[key])
    return numbers


def _audit_rows(
    entries: Sequence[Mapping[str, Any]],
    strings: Mapping[str, Any] | None,
    lang: str = "en",
) -> list[dict[str, Any]]:
    """The action log as a reader needs it, with the per-platform probes folded into one row.

    A twelve-platform run writes one probe entry per platform. Printed one per platform they
    bury the entries that describe the run, and in a report in another language they are
    paragraphs in the language of the run, because a probe's sentence is composed from the
    platform's answer rather than from the reader's catalogue. The log says how many there
    were and where their evidence is; the entries stay in the record and in the JSON.
    """
    rows: list[dict[str, Any]] = []
    probes = 0
    folded_at: int | None = None
    last_probe: Mapping[str, Any] | None = None
    for entry in entries:
        if str(entry.get("action") or "") == "probe.recorded":
            if folded_at is None:
                folded_at = len(rows)
            probes += 1
            last_probe = entry
            continue
        rows.append(_audit_row(entry, strings, lang))
    if probes and folded_at is not None and last_probe is not None:
        template = (strings or {}).get("action_log_probes") or (
            "{n} platform probes were recorded, one per platform. Each one's evidence is on "
            "this run's own page and in the export; the individual entries stay in this "
            "investigation's record and in its JSON."
        )
        rows.insert(
            folded_at,
            {
                "when": last_probe.get("created_at"),
                "actor": str(last_probe.get("actor") or ""),
                "action": "probe.recorded",
                "summary": template.format(n=probes),
                "stored_summary": str(last_probe.get("summary") or ""),
                "redacted": False,
            },
        )
    return rows


def _audit_row(
    entry: Mapping[str, Any], strings: Mapping[str, Any] | None, lang: str = "en"
) -> dict[str, Any]:
    """One entry as the log prints it."""
    return {
        "when": entry.get("created_at"),
        "actor": str(entry.get("actor") or ""),
        "action": str(entry.get("action") or ""),
        "summary": _audit_summary(entry, strings, lang) or str(entry.get("summary") or ""),
        "stored_summary": str(entry.get("summary") or ""),
        "redacted": entry.get("redacted_at") is not None,
    }


def _audit_summary(
    entry: Mapping[str, Any], strings: Mapping[str, Any] | None, lang: str = "en"
) -> str | None:
    """The entry's sentence in this edition's language, or None to keep the stored one.

    The log used to store a finished English sentence, which left the Arabic report
    with an Arabic heading over an English table. The entry carries the action and its
    numbers, so the sentence is composed here in the language being printed; a row
    written before those numbers were stored keeps the sentence it was written with.
    """
    if strings is None:
        return None
    key = "audit_" + str(entry.get("action") or "")
    template = strings.get(key)
    if not template:
        return None
    detail = entry.get("detail") or {}
    if key.startswith("audit_investigation.run") and "total_tasks" not in detail:
        # A row written before the numbers were stored keeps the sentence it was
        # written with, rather than being recomposed from zeros.
        return None
    numbers = _audit_numbers(detail, lang)
    try:
        return str(template).format(**numbers)
    except (KeyError, IndexError, ValueError):
        return None


def _panels(body: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The identifier panels the body carries, as rows every rendering can print."""
    stored = body.get("panels") or {}
    out: list[dict[str, Any]] = []
    phone = stored.get("phone")
    if phone:
        out.append(
            {
                "key": "phone",
                "title_key": "phone_h",
                "rows": _phone_rows(phone),
                "notes": _notes_without_repeats(
                    [str(note) for note in (phone.get("notes") or [])], _phone_rows(phone)
                ),
            }
        )
    email = stored.get("email")
    if email:
        out.append(
            {
                "key": "email",
                "title_key": "email_h",
                "rows": _email_rows(email),
                "notes": _notes_without_repeats(
                    [str(note) for note in (email.get("notes") or [])], _email_rows(email)
                ),
            }
        )
    return out


def nothing_sentence(
    strings: Mapping[str, Any], *, phone_only: bool, skipped: int | None, lang: str
) -> str:
    """The one sentence for a run that queued no checks, with its count filled in.

    A run whose plan left pairs out has something to say beyond "nothing was asked":
    those pairs were never put to a platform. The count decides the words, so the
    sentence and the run's own not-checked section print the same number - and the
    page, the HTML document and the PDF all print the sentence this function built
    rather than each filling in the same template for itself.
    """
    left_out = int(skipped or 0)
    if left_out > 0:
        key = "nothing_body_phone_skipped" if phone_only else "nothing_body_skipped"
    else:
        key = "nothing_body_phone" if phone_only else "nothing_body"
    body = strings[key]
    if "{phrase}" in body:
        body = body.format(phrase=_counted_phrase(lang, "pair", left_out))
    return body


def build_view(
    body: Mapping[str, Any],
    *,
    missing: Mapping[str, tuple[str, ...]] = MISSING,
    strings: Mapping[str, Any] | None = None,
    lang: str = "en",
) -> dict[str, Any]:
    """Everything a rendering needs, derived from the body and nothing else.

    The counts are read from ``body["summary"]``, which
    :func:`app.results.export.build_body` computes once from the stored findings.
    A body without them is a body that did not come from that function, and it
    fails here rather than letting a rendering count for itself.
    """
    investigation = body["investigation"]
    findings = list(investigation.get("findings") or [])
    targets = list(investigation.get("targets") or [])
    summary = body["summary"]
    progress = body.get("progress")
    plan = body.get("plan")

    counts = {
        "found": int(summary["found"]),
        "not_found": int(summary["not_found"]),
        "could_not_check": int(summary["could_not_check"]),
        "total": int(summary["total"]),
    }

    sample = body.get("sample")
    if sample:
        reserved = str((sample or {}).get("handle") or "").strip()
        carried = {str(target.get("value") or "").strip() for target in targets}
        if not reserved or carried - {reserved}:
            raise ValueError(
                "a body marked as a sample may only carry the reserved handle %r, not %r"
                % (reserved, sorted(carried))
            )

    target_by_id = {target.get("id"): target for target in targets}
    groups: dict[str, list[dict[str, Any]]] = {key: [] for key in OUTCOME_KEYS}
    for finding in findings:
        state = str(finding.get("state", ""))
        target = target_by_id.get(finding.get("target_id")) or {}
        source = finding.get("source") or {}
        groups[outcome(state)].append(
            {
                # The id stays the key; the label is what a reader sees ("GitHub",
                # not "github"). Both are on the row, so nothing has to re-derive one
                # from the other.
                "platform": platform_label(source.get("name")),
                "platform_id": str(source.get("name") or ""),
                "category": str(source.get("category") or ""),
                "identifier": str(target.get("value") or ""),
                "kind": str(target.get("kind") or "").split(".")[-1].lower(),
                "url": finding.get("public_url") or "",
                "confidence": finding.get("confidence"),
                "evidence": (finding.get("evidence_summary") or "").strip() or None,
                "evidence_ar": None,  # filled below, once the row is complete
                "state": state,
                "state_word": _state_word(state),
                "verification": str(finding.get("verification_status") or "").split(".")[-1].lower(),
                "missing": tuple(
                    missing[missing_key(_finding_state(state), _verification(finding))]
                ),
            }
        )
    for rows in groups.values():
        rows.sort(key=lambda row: (row["platform"], row["identifier"]))
        for row in rows:
            row["evidence_ar"] = arabic_evidence(row)

    skipped = (plan or {}).get("skipped_pairs")
    if skipped is None and progress is not None:
        skipped = progress.get("skipped_pairs")

    status = str(investigation.get("status", "")).split(".")[-1].lower()
    total_tasks = (progress or {}).get("total_tasks")
    no_answer = (
        int(progress.get("failed_tasks", 0))
        + int(progress.get("interrupted_tasks", 0))
        + int(progress.get("cancelled_tasks", 0))
        if progress is not None
        else 0
    )

    phone_only = bool(targets) and all(
        str(target.get("kind") or "").split(".")[-1].lower() == "phone" for target in targets
    )

    if status in ("pending", "running", "cancelled", "failed"):
        band = status
    elif progress is not None and total_tasks == 0:
        band = "nothing"
    elif no_answer:
        band = "no_answer"
    else:
        band = None

    return {
        "status": status,
        "counts": counts,
        "checks_queued": total_tasks,
        "no_answer": no_answer,
        # The words and keys that depend on a count. A rendering may print them; it may
        # not decide them, or one edition says "1 checks" while another says "check".
        "no_answer_noun_key": "check_one" if no_answer == 1 else "check_other",
        # A run whose plan left pairs out has something to say beyond "nothing was
        # asked": the pairs were never put to a platform, and a sentence that says
        # there was nothing to ask while the same page counts 13 pairs left out is two
        # statements about one run. The count decides the sentence, here, once.
        "nothing_body_key": (
            ("nothing_body_phone_skipped" if phone_only else "nothing_body_skipped")
            if int(skipped or 0) > 0
            else ("nothing_body_phone" if phone_only else "nothing_body")
        ),
        "skipped_phrase": _counted_phrase(lang, "pair", int(skipped or 0)),
        "nothing_body": (
            nothing_sentence(strings, phone_only=phone_only, skipped=skipped, lang=lang)
            if strings
            else ""
        ),
        "complete_line_key": (
            "doc_complete_line_one"
            if (total_tasks == 1 and status == "completed")
            else "doc_complete_line"
        ),
        "panels": _panels(body),
        # The counted noun for the summary line, in this edition's language.
        "total_word": _plural(lang, "check", counts["total"]),
        "total_phrase": _counted_phrase(lang, "check", counts["total"]),
        "band": band,
        "band_numbers": {
            "failed": int((progress or {}).get("failed_tasks", 0)),
            "interrupted": int((progress or {}).get("interrupted_tasks", 0)),
            "cancelled": int((progress or {}).get("cancelled_tasks", 0)),
        },
        "targets": [
            {
                "value": str(target.get("value") or ""),
                "kind": str(target.get("kind") or "").split(".")[-1].lower(),
            }
            for target in targets
        ],
        "phone_only": phone_only,
        "groups": [
            {"key": key, "rows": groups[key]} for key in OUTCOME_KEYS if groups[key]
        ],
        "operator": str(investigation.get("operator") or ""),
        "created_at": investigation.get("created_at"),
        "not_checked": {
            "plan_available": plan is not None,
            "not_asked_total": int(body["not_checked"]["not_asked_targets"]),
            "not_asked": [
                {
                    "value": str(item.get("value") or ""),
                    "kind": str(item.get("kind") or "").split(".")[-1].lower(),
                }
                for item in ((plan or {}).get("not_asked") or [])
            ],
            "skipped": skipped,
            "skipped_sources": [
                {
                    "source": platform_label(item.get("source")),
                    "kind": str(item.get("kind") or ""),
                }
                for item in ((plan or {}).get("skipped") or [])
                if item.get("source")
            ],
            "skipped_word": _plural(lang, "pair", int(skipped or 0)),
            "skipped_phrase": _counted_phrase(lang, "pair", int(skipped or 0)),
            "notasked_phrase": _counted_phrase(
                lang, "identifier", int(body["not_checked"]["not_asked_targets"])
            ),
            "notasked_word": _plural(
                lang, "identifier", int(body["not_checked"]["not_asked_targets"])
            ),
            "phone_note": bool(phone_only),
            "selection_recorded": investigation.get("selected_sources") is not None,
            "unselected": (
                list(investigation.get("selected_sources"))
                if investigation.get("selected_sources") is not None
                else None
            ),
        },
        "audit": _audit_rows(body.get("audit") or [], strings, lang),
        "sample": body.get("sample"),
        "export": dict(body["export"]),
        "disclaimer": body.get("disclaimer"),
    }


def _finding_state(state: str):  # type: ignore[no-untyped-def]
    """The stored state as the enum the explanation table is keyed on."""
    from app.core.states import FindingState

    return FindingState(str(state).split(".")[-1])


def _verification(finding: Mapping[str, Any]):  # type: ignore[no-untyped-def]
    """The stored verification status as its enum, defaulting to inconclusive."""
    from app.core.states import VerificationStatus

    word = str(finding.get("verification_status") or "").split(".")[-1]
    try:
        return VerificationStatus(word)
    except ValueError:
        return VerificationStatus.INCONCLUSIVE
