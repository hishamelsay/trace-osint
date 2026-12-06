"""The report export: one investigation as a canonical JSON body and a PDF (2026-12-05).

Two files, one run, and a hash that ties them. The JSON body is canonical - sorted
keys, fixed separators, UTF-8, one trailing newline - so the same run exported twice
produces the same bytes and a reader can recompute the hash themselves. The PDF is
built from the same body and prints that hash in its footer, so a printed page can be
checked against the file it came from.

What the export does not do: it does not add a score, an identity line, or a single
finding the API would not report. Every number in it is read from the stored rows, and
the words for each outcome come from one strings dict shared with the HTML document.
"""

from __future__ import annotations

import hashlib
import io
import json
from typing import Any, Mapping

#: Version of the export body, so a reader can tell two shapes apart.
SCHEMA_VERSION = 1

#: Printed on every export, in the body and in the PDF.
DISCLAIMER = (
    "This report is the record of checks made against public platforms. Found means the "
    "platform answered for that identifier. Not found means the platform answered and did "
    "not know it. Could not check is neither: it is a question that was asked and not "
    "answered, or not asked at all. Results are leads, not proof of identity."
)


def build_body(
    investigation: Mapping[str, Any],
    *,
    progress: Mapping[str, Any] | None,
    plan: Mapping[str, Any] | None,
    exported_at: str,
    exported_by: str,
    app_version: str,
    schema_head: str,
) -> dict[str, Any]:
    """The export body: the stored investigation, the plan, and how this file was made."""
    return {
        "export": {
            "schema": SCHEMA_VERSION,
            "format": "json",
            "exported_at": exported_at,
            "exported_by": exported_by,
            "app_version": app_version,
            "schema_head": schema_head,
        },
        "investigation": dict(investigation),
        "progress": dict(progress) if progress is not None else None,
        "plan": dict(plan) if plan is not None else None,
        "not_checked": {
            "skipped_pairs": (plan or {}).get("skipped_pairs", 0),
            "not_asked_targets": (plan or {}).get("not_asked_targets", 0),
            "plan_available": plan is not None,
        },
        "disclaimer": DISCLAIMER,
    }


def canonical_json(body: Mapping[str, Any]) -> bytes:
    """The body as bytes: sorted keys, fixed separators, UTF-8, one trailing newline."""
    text = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"), indent=2)
    return (text + "\n").encode("utf-8")


def sha256_hex(data: bytes) -> str:
    """The hash a reader can recompute from the file they were handed."""
    return hashlib.sha256(data).hexdigest()


def _outcome(state: str) -> str:
    """One of three words, from any of the five stored states."""
    word = str(state).split(".")[-1]
    if word == "FOUND":
        return "found"
    if word == "NOT_FOUND":
        return "not_found"
    return "cnc"


def build_pdf(body: Mapping[str, Any], strings: Mapping[str, str], *, sha256: str) -> bytes:
    """The PDF, in the same order and words as the HTML document."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        KeepTogether,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    investigation = body["investigation"]
    findings = list(investigation.get("findings") or [])
    targets = list(investigation.get("targets") or [])
    buckets: dict[str, list[dict[str, Any]]] = {"found": [], "not_found": [], "cnc": []}
    for finding in findings:
        buckets[_outcome(finding.get("state", ""))].append(finding)

    styles = getSampleStyleSheet()
    body_style = ParagraphStyle("body", parent=styles["BodyText"], fontName="Helvetica", fontSize=9.5, leading=13)
    small = ParagraphStyle("small", parent=body_style, fontSize=8, leading=11, textColor=colors.HexColor("#555555"))
    head = ParagraphStyle("head", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=17, leading=21, spaceAfter=4)
    sub = ParagraphStyle("sub", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=11.5, leading=15, spaceBefore=10, spaceAfter=4)

    out: list[Any] = []
    values = ", ".join(str(target.get("value")) for target in targets) or strings["report_for"]
    out.append(Paragraph("%s %s" % (strings["report_for"], _escape(values)), head))
    out.append(
        Paragraph(
            "%s &middot; %s %s &middot; created %s &middot; exported %s by %s"
            % (
                _escape(str(investigation.get("status", "")).lower()),
                _escape(str(investigation.get("operator", ""))),
                _escape(strings["operator_note"]),
                _escape(str(investigation.get("created_at", ""))[:19].replace("T", " ")),
                _escape(str(body["export"]["exported_at"])[:19].replace("T", " ")),
                _escape(str(body["export"]["exported_by"])),
            ),
            small,
        )
    )
    out.append(Spacer(1, 6))

    status = str(investigation.get("status", "")).lower()
    band = {
        "pending": strings["banner_pending"],
        "running": strings["banner_running"],
        "cancelled": strings["banner_cancelled"],
        "failed": strings["banner_failed"],
    }.get(status)
    if band is None:
        no_answer = len(buckets["cnc"])
        band = (
            strings["banner_noanswer_head"].format(
                n=no_answer, noun="check" if no_answer == 1 else "checks"
            )
            + strings["banner_notneg"]
            if no_answer
            else None
        )
    if band:
        out.append(_band(band, body_style))

    phone_only = bool(targets) and all(str(target.get("kind")) == "phone" for target in targets)
    out.append(Paragraph(_escape(strings["proves_phone"] if phone_only else strings["proves_username"]), body_style))
    out.append(Spacer(1, 6))
    out.append(
        Paragraph(
            _escape(
                strings["complete_line"].format(
                    found=len(buckets["found"]),
                    cnc=len(buckets["cnc"]),
                    total=len(findings),
                    checks="check" if len(findings) == 1 else "checks",
                )
                if status == "completed"
                else strings["partial_line"].format(n=len(findings))
            ),
            body_style,
        )
    )

    # The row's identifier is the target's value, not its database id: printing the id
    # put a number under "Identifier" while the URL beside it carried the handle.
    target_values = {target.get("id"): str(target.get("value", "")) for target in targets}

    def rows(items: list[dict[str, Any]], with_reason: bool) -> Table:
        data = [["Platform", "Identifier", "Reason" if with_reason else "Link"]]
        for finding in items:
            source = (finding.get("source") or {}).get("name", "")
            detail = (
                strings["cnc_" + str(finding.get("state", "")).split(".")[-1].lower()]
                if with_reason
                and "cnc_" + str(finding.get("state", "")).split(".")[-1].lower() in strings
                else (finding.get("public_url") or finding.get("evidence_summary") or "")
            )
            identifier = target_values.get(finding.get("target_id")) or str(finding.get("target_id", ""))
            data.append([str(source), identifier, str(detail)[:90]])
        table = Table(data, colWidths=[42 * mm, 30 * mm, 90 * mm], repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8.5),
                    ("FONT", (0, 1), (-1, -1), "Helvetica", 8.5),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#dddddd")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        return table

    for key, heading in (
        ("found", strings["sec_found"]),
        ("not_found", strings["sec_not_found"]),
        ("cnc", strings["sec_cnc"]),
    ):
        if not buckets[key]:
            continue
        out.append(KeepTogether([Paragraph(_escape(heading), sub), rows(buckets[key], key == "cnc")]))

    not_checked = body["not_checked"]
    out.append(Paragraph(_escape(strings["not_checked"]), sub))
    out.append(Paragraph(_escape(strings["nc_intro"]), small))
    if not_checked["plan_available"]:
        out.append(
            Paragraph(
                _escape(
                    strings["doc_not_checked_line"].format(
                        skipped=not_checked["skipped_pairs"],
                        notasked=not_checked["not_asked_targets"],
                        skipped_word=(
                            "pair" if not_checked["skipped_pairs"] == 1 else "pairs"
                        ),
                        notasked_word=(
                            "identifier"
                            if not_checked["not_asked_targets"] == 1
                            else "identifiers"
                        ),
                    )
                ),
                small,
            )
        )
    else:
        out.append(Paragraph(_escape(strings["nc_plan_missing"]), small))

    out.append(Paragraph(_escape(strings["method_h"]), sub))
    out.append(Paragraph(_escape(strings["method_p"]), small))
    out.append(Spacer(1, 6))
    out.append(Paragraph(_escape(DISCLAIMER), small))
    out.append(Spacer(1, 4))
    out.append(
        Paragraph(
            "%s: <font face='Courier'>%s</font><br/>schema %s &middot; app %s &middot; %s"
            % (
                _escape(strings["footer_hash"]),
                _escape(sha256),
                _escape(str(body["export"]["schema_head"])),
                _escape(str(body["export"]["app_version"])),
                _escape(str(investigation.get("id", ""))),
            ),
            small,
        )
    )

    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="TRACE %s %s" % (strings["report_for"], values),
        author="TRACE",
    )
    document.build(out)
    return buffer.getvalue()


def _escape(text: str) -> str:
    """ReportLab's paragraphs read a little XML; the data must not."""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _band(text: str, style: Any) -> Any:
    """The incompleteness band: full width, above the content, impossible to miss."""
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Table, TableStyle

    from reportlab.lib.units import mm

    # The frame is A4 minus the two 18 mm margins: 174 mm. Handing the table a number
    # in points made the callout a 21 mm strip that wrapped seven lines deep.
    table = Table([[Paragraph(_escape(text), style)]], colWidths=[174 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fff4e5")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#c98a2b")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return table
