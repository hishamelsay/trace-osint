"""The report export: one canonical JSON body and the files built from it (2026-12-06).

One body, three renderings. The JSON is canonical - sorted keys, fixed separators,
UTF-8, one trailing newline - so the same run exported twice produces the same
bytes and a reader can recompute the hash themselves. The PDF and the standalone
HTML document are both built from that body, and both print its SHA-256, so a
printed page or a saved file can be checked against the JSON it came from.

Nothing a rendering prints is computed by the rendering. The counts, the grouping
and the identifier each row is about are derived once, in
:func:`app.results.report_view.build_view`, from the body. That is what stops the
PDF and the page from drifting apart: they have no arithmetic of their own to
drift with.

Two editions. The strings come in as a catalogue, and the catalogue carries the
language and the direction, so the Arabic edition is a second catalogue and a
second font, not a second builder. The Arabic PDF embeds its font (Amiri, SIL OFL)
instead of assuming the reader's machine has one, and every paragraph in it is
shaped and ordered right to left by ReportLab's HarfBuzz support. Identifiers,
platform names and URLs stay in Latin script; the report's own sentences are
Arabic.

What the export does not do: it does not add a score, an identity line, or a
single finding the API would not report. Every number in it is read from the
stored rows, and the words for each outcome come from one strings catalogue
shared by every rendering.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
from pathlib import Path
from typing import Any, Mapping

from app.results.report_view import build_view, outcome

#: Version of the export body, so a reader can tell two shapes apart.
#:
#: 2 (2026-12-06): the body carries ``summary`` (the counts every rendering
#: prints), ``audit`` (the action log the document prints) and ``sample`` (null
#: on a real run). A reader of a version 1 body has the findings but not the
#: counts, and must count for itself; that is exactly what this version removes.
SCHEMA_VERSION = 2

#: Printed on every export, in the body and in every rendering.
DISCLAIMER = (
    "This report is the record of checks made against public platforms. Found means the "
    "platform answered for that identifier. Not found means the platform answered and did "
    "not know it. Could not check is neither: it is a question that was asked and not "
    "answered, or not asked at all. Results are leads, not proof of identity."
)

#: The Arabic font, embedded in the PDF so the file renders the same on a machine
#: that has never seen an Arabic typeface. Amiri, SIL Open Font License 1.1; the
#: licence travels with the file in the same directory.
ARABIC_FONT_DIR = Path(__file__).resolve().parent.parent / "web" / "fonts"
ARABIC_FONT = ARABIC_FONT_DIR / "Amiri-Regular.ttf"
ARABIC_FONT_BOLD = ARABIC_FONT_DIR / "Amiri-Bold.ttf"


def _counts(findings: list[Mapping[str, Any]]) -> dict[str, int]:
    """Found / not found / could not check, counted once, here, for every rendering."""
    counts = {"found": 0, "not_found": 0, "could_not_check": 0}
    for finding in findings:
        counts[outcome(finding.get("state", ""))] += 1
    counts["total"] = counts["found"] + counts["not_found"] + counts["could_not_check"]
    return counts


def build_body(
    investigation: Mapping[str, Any],
    *,
    progress: Mapping[str, Any] | None,
    plan: Mapping[str, Any] | None,
    exported_at: str,
    exported_by: str,
    app_version: str,
    schema_head: str,
    panels: Mapping[str, Any] | None = None,
    audit: list[Mapping[str, Any]] | None = None,
    sample: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The export body: the stored investigation, its counts, and how this file was made.

    ``audit`` is the investigation's own action log, oldest first, as the audit
    route reports it. It travels in the body because the document prints it: a
    rendering that went looking for it separately would be printing something the
    hash does not cover.

    ``sample`` marks a body that was built for the sample page. It is null on a
    real run, and a rendering that sees it says so on every page it prints.
    """
    findings = list(dict(investigation).get("findings") or [])
    return {
        "export": {
            "schema": SCHEMA_VERSION,
            "format": "json",
            "exported_at": exported_at,
            "exported_by": exported_by,
            "app_version": app_version,
            "schema_head": schema_head,
        },
        # The identifier panels are facts about the target, not about the export, so they
        # sit beside the investigation rather than in its envelope.
        "panels": {
            "email": (panels or {}).get("email"),
            "phone": (panels or {}).get("phone"),
        },
        "investigation": dict(investigation),
        "progress": dict(progress) if progress is not None else None,
        "plan": dict(plan) if plan is not None else None,
        "summary": _counts(findings),
        "not_checked": {
            "skipped_pairs": (plan or {}).get("skipped_pairs", 0),
            "not_asked_targets": (plan or {}).get("not_asked_targets", 0),
            "plan_available": plan is not None,
        },
        "audit": [dict(entry) for entry in (audit or [])],
        "sample": dict(sample) if sample is not None else None,
        "disclaimer": DISCLAIMER,
    }


def canonical_json(body: Mapping[str, Any]) -> bytes:
    """The body as bytes: sorted keys, fixed separators, UTF-8, one trailing newline."""
    text = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"), indent=2)
    return (text + "\n").encode("utf-8")


def sha256_hex(data: bytes) -> str:
    """The hash a reader can recompute from the file they were handed."""
    return hashlib.sha256(data).hexdigest()


def register_arabic_font() -> tuple[str, str]:
    """Register the embedded Arabic face and return (regular, bold) font names.

    Idempotent: registering the same file twice is a no-op in ReportLab, and the
    names are fixed so a second call returns the same pair.
    """
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    names = ("TraceArabic", "TraceArabic-Bold")
    if names[0] not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(names[0], str(ARABIC_FONT)))
        pdfmetrics.registerFont(TTFont(names[1], str(ARABIC_FONT_BOLD)))
        pdfmetrics.registerFontFamily(
            names[0], normal=names[0], bold=names[1], italic=names[0], boldItalic=names[1]
        )
    return names


#: An Arabic letter or one of the presentation forms the reshaper produces.
ARABIC_RUN = re.compile(
    r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]+"
)
ARABIC_LETTER = ARABIC_RUN
LATIN_LETTER = re.compile(r"[A-Za-z]")

#: The shaping paragraph class, built on first use so importing this module stays cheap.
_PARAGRAPH: type | None = None


def has_arabic(text: str) -> bool:
    """Whether this run of text has to be shaped before ReportLab draws it."""
    return bool(ARABIC_LETTER.search(str(text)))


def shape_line(text: str) -> str:
    """One line in the order it is drawn: joined letters, right to left.

    ReportLab's own HarfBuzz shaping and its ``wordWrap='RTL'`` mode both reorder the
    text, and together they reverse a paragraph's words and break some of its letter
    joins: a sentence came out with its clauses back to front and its lam-alef pairs
    drawn as two separate letters. Doing the joining and the ordering here, on text
    ReportLab then treats as ordinary left-to-right text, leaves it nothing to reorder.
    """
    import arabic_reshaper
    from bidi.algorithm import get_display

    return get_display(arabic_reshaper.reshape(str(text)))


def plain_text(text: str) -> str:
    """The text with its inline markup taken out, for measuring and reordering."""
    import html as html_module

    return html_module.unescape(re.sub(r"<[^>]+>", "", str(text)))


def wrap_shaped(
    text: str,
    *,
    font: str,
    size: float,
    width: float,
    paint_digits: str | None = None,
) -> str:
    """A paragraph of Arabic, broken into lines in reading order and ordered per line.

    The break is decided on the logical sentence, the same way a reader walks it, and
    only then is each finished line put into visual order. Breaking the visual string
    instead is what put a two-line sentence's last line first: the first visual line
    is the end of the sentence.
    """
    from reportlab.pdfbase.pdfmetrics import stringWidth

    words = plain_text(text).split()
    if not words:
        return ""
    limit = width * 0.98 if width else 0
    lines: list[str] = []
    current: list[str] = []
    for word in words:
        candidate = " ".join(current + [word])
        if current and limit and stringWidth(shape_line(candidate), font, size) > limit:
            lines.append(" ".join(current))
            current = [word]
        else:
            current.append(word)
    if current:
        lines.append(" ".join(current))
    rendered: list[str] = []
    for line in lines:
        drawn = _escape(shape_line(line))
        if paint_digits:
            # The count in a section heading keeps its colour: a digit run reads left to
            # right in either direction, so wrapping it changes the colour and not the order.
            drawn = re.sub(
                r"(\d+)", r"<font color='%s'>\1</font>" % paint_digits, drawn, count=1
            )
        rendered.append(drawn)
    return "<br/>".join(rendered)


def _paragraph() -> type:
    """ReportLab's Paragraph, shaping its own Arabic before ReportLab lays it out.

    A paragraph with no Arabic in it behaves exactly like ReportLab's own, so the
    English edition is untouched.
    """
    global _PARAGRAPH
    if _PARAGRAPH is None:
        from reportlab.platypus import Paragraph

        class ShapedParagraph(Paragraph):
            def __init__(self, text: Any, style: Any, *args: Any, paint_digits: str | None = None, **kwargs: Any) -> None:
                self._logical_text = text
                self._paint_digits = paint_digits
                self._shaped_for: float | None = None
                super().__init__(text, style, *args, **kwargs)

            def wrap(self, availWidth: float, availHeight: float) -> Any:
                # Markup is left alone: the text is already in the order it is drawn,
                # and shaping it would reorder the tags and their contents with it.
                markup = "<" in str(self._logical_text)
                if not markup and self._shaped_for != availWidth and has_arabic(self._logical_text):
                    self._shaped_for = availWidth
                    super().__init__(
                        wrap_shaped(
                            self._logical_text,
                            font=self.style.fontName,
                            size=self.style.fontSize,
                            width=availWidth,
                            paint_digits=self._paint_digits,
                        ),
                        self.style,
                    )
                return super().wrap(availWidth, availHeight)

        _PARAGRAPH = ShapedParagraph
    return _PARAGRAPH


def build_pdf(
    body: Mapping[str, Any],
    catalogue: Mapping[str, Any],
    *,
    sha256: str,
) -> bytes:
    """The PDF, in the same order and words as the HTML document.

    ``catalogue`` is one language's report strings, direction and "does not cover"
    table (see :func:`app.web.i18n.catalogue`). The Arabic edition is the same
    builder with the Arabic catalogue: the font, the direction and the shaping
    follow from it, so the two editions cannot diverge in structure.

    Latin runs - identifiers, platform names, URLs, the recorded evidence sentence
    and the hash - are laid out in their own left-to-right paragraphs. Inside a
    right-to-left paragraph a URL's slashes and a quoted sentence's brackets are
    reordered by the bidi algorithm, which is how a correct sentence comes out
    looking wrong; giving them their own paragraph keeps the Arabic around them
    right-to-left and the Latin inside them left-to-right.
    """
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    # Every paragraph goes through the shaping class: it leaves Latin text alone.
    P = _paragraph()

    strings = catalogue["strings"]
    rtl = str(catalogue.get("dir", "ltr")) == "rtl"
    view = build_view(
        body,
        missing=catalogue["missing"],
        strings=catalogue["strings"],
        lang=catalogue["lang"],
    )
    if rtl:
        regular, bold = register_arabic_font()
    else:
        regular, bold = "Helvetica", "Helvetica-Bold"
    # The Arabic edition hands ReportLab text that is already joined and already in
    # visual order, so its own right-to-left mode and its own shaping are both off:
    # between them they reversed a paragraph's words and broke its letter joins.
    wrap = None
    align = TA_RIGHT if rtl else TA_LEFT
    shaping = 0

    styles = getSampleStyleSheet()
    body_style = ParagraphStyle(
        "body",
        parent=styles["BodyText"],
        fontName=regular,
        fontSize=10.5 if rtl else 9.5,
        leading=17.5 if rtl else 13,
        alignment=align,
        wordWrap=wrap,
        shaping=shaping,
    )
    small = ParagraphStyle(
        "small",
        parent=body_style,
        fontSize=9 if rtl else 8,
        leading=15.5 if rtl else 11,
        textColor=colors.HexColor("#444444"),
    )
    note = ParagraphStyle(
        "note",
        parent=small,
        fontSize=8.5 if rtl else 7.5,
        leading=13.5 if rtl else 10,
        textColor=colors.HexColor("#555555"),
    )
    head = ParagraphStyle(
        "head",
        parent=styles["Heading1"],
        fontName=bold,
        fontSize=18 if rtl else 17,
        leading=27 if rtl else 21,
        alignment=align,
        wordWrap=wrap,
        shaping=shaping,
        spaceAfter=4,
    )
    sub = ParagraphStyle(
        "sub",
        parent=styles["Heading2"],
        fontName=bold,
        fontSize=12.5 if rtl else 11.5,
        leading=20 if rtl else 15,
        alignment=align,
        wordWrap=wrap,
        shaping=shaping,
        spaceBefore=12,
        spaceAfter=5,
        # A heading alone at the foot of a page reads as a mistake; keep it with
        # the first rows it introduces.
        keepWithNext=1,
    )
    # Latin runs: their own paragraph, so the bidi algorithm has nothing to reorder
    # across and a URL keeps its slashes in the order a reader expects.
    latin = ParagraphStyle(
        "latin",
        parent=note,
        fontName="Helvetica",
        wordWrap="LTR",
        alignment=TA_LEFT,
    )
    latin_mono = ParagraphStyle(
        "latin_mono",
        parent=latin,
        fontName="Courier",
        fontSize=7.2 if not rtl else 7.6,
        leading=10.5,
    )

    out: list[Any] = []

    # The sample band comes first: a reader who prints one page of this must see
    # that it is a sample before they see a single result.
    sample = view["sample"]
    if sample:
        out.append(
            _band(
                [
                    P(
                        _escape(strings["sample_band_head"].format(handle=sample.get("handle", ""))),
                        small,
                    ),
                    P(_escape(strings["sample_band_body"]), note),
                ],
                background="#eef4ff",
                border="#5b7fb9",
            )
        )
        out.append(Spacer(1, 8))

    values = ", ".join(str(target["value"]) for target in view["targets"]) or strings["report_for"]
    out.append(P("%s %s" % (_escape(strings["report_for"]), _escape(values)), head))
    out.append(
        P(
            _escape(
                strings["doc_meta_line"].format(
                    status=strings["status_" + view["status"]],
                    operator=view["operator"],
                    operator_note=strings["operator_note"],
                    created=str(view["created_at"] or "")[:19].replace("T", " "),
                    exported=str(body["export"]["exported_at"])[:19].replace("T", " "),
                    exported_by=str(body["export"]["exported_by"]),
                )
            ),
            small,
        )
    )
    out.append(Spacer(1, 8))

    band_text = _band_text(view, strings)
    if band_text:
        out.append(_band([P(_escape(band_text), body_style)]))
        out.append(Spacer(1, 8))

    out.append(
        P(
            _escape(strings["proves_phone"] if view["phone_only"] else strings["proves_username"]),
            body_style,
        )
    )
    out.append(Spacer(1, 10))

    counts = view["counts"]
    if view["band"] == "nothing":
        pass  # the band above already says it; a second copy reads as a bug
    elif view["status"] == "completed" and view["checks_queued"] == 0:
        out.append(
            P(
                _escape("%s %s" % (strings["nothing_head"], _body_text(view, strings))),
                body_style,
            )
        )
    elif view["status"] == "completed":
        out.append(
            P(
                _escape(
                    strings[view["complete_line_key"]].format(
                        found=counts["found"],
                        cnc=counts["could_not_check"],
                        total=(
                            view["checks_queued"]
                            if view["checks_queued"] is not None
                            else counts["total"]
                        ),
                        total_word=view["total_word"],
                        total_phrase=view["total_phrase"],
                    )
                ),
                body_style,
            )
        )
    else:
        out.append(
            P(_escape(strings["doc_partial_line"].format(n=counts["total"])), body_style)
        )
    out.append(Spacer(1, 8))

    if not view["phone_only"]:
        out.append(_counts_table(counts, strings, body_style, rtl=rtl))
        out.append(Spacer(1, 10))

        for group in view["groups"]:
            heading = {
                "found": strings["sec_found"],
                "not_found": strings["sec_not_found"],
                "could_not_check": strings["sec_could_not_check"],
            }[group["key"]]
            out.append(
                P(
                    # Arabic puts the number before the noun it counts, and in an RTL
                    # paragraph the number sits at the right: number first reads
                    # "3 حسابات وُجدت", while heading first reads "حسابات وُجدت 3".
                    # The Arabic edition leaves the count's colour to the shaping pass,
                    # which paints the digit run once the line is in visual order.
                    (
                        "%d %s"
                        if rtl
                        else "%s <font color='#777777'>%d</font>"
                    )
                    % (
                        (len(group["rows"]), _escape(heading))
                        if rtl
                        else (_escape(heading), len(group["rows"]))
                    ),
                    sub,
                    paint_digits="#777777" if rtl else None,
                )
            )
            out.append(
                _rows_table(
                    group, strings, note=note, latin=latin, latin_mono=latin_mono, rtl=rtl, bold=bold
                )
            )

    for panel in view["panels"]:
        out.append(P(_escape(strings[panel["title_key"]]), sub))
        out.append(
            _panel_table(panel["rows"], strings, note=note, latin=latin, rtl=rtl, bold=bold)
        )
        for line in panel["notes"]:
            out.append(P(_escape(line), latin))

    not_checked = view["not_checked"]
    out.append(P(_escape(strings["nc_title"]), sub))
    out.append(P(_escape(strings["nc_intro"]), small))
    if not_checked["plan_available"]:
        if not_checked["not_asked"]:
            out.append(P(_escape(strings["doc_nc_not_asked"]) + ":", small))
            out.append(
                P(
                    _escape(
                        ", ".join(
                            "%s (%s)" % (item["value"], strings["kind_" + item["kind"]])
                            for item in not_checked["not_asked"]
                        )
                    ),
                    latin,
                )
            )
        else:
            out.append(
                P(
                    _escape(strings["doc_nc_not_asked"])
                    + ": "
                    + _escape(strings["none_inline"]),
                    small,
                )
            )
        if not_checked.get("phone_note"):
            out.append(P(_escape(strings["doc_nc_phone_note"]), small))
        skipped_line = (
            strings["doc_nc_skipped"]
            + ". "
            + not_checked["skipped_phrase"]
            + " "
            + strings["doc_nc_skipped_note"]
        )
        out.append(P(_escape(skipped_line), small))
        if not_checked["skipped_sources"]:
            out.append(
                P(
                    _escape(strings["doc_nc_skipped_names_intro"]),
                    small,
                )
            )
            out.append(
                P(
                    _escape(
                        ", ".join(
                            "%s (%s)" % (item["source"], item["kind"])
                            for item in not_checked["skipped_sources"]
                        )
                    ),
                    latin,
                )
            )
    else:
        out.append(P(_escape(strings["doc_nc_plan_missing"]), small))
    out.append(P(_escape(strings["doc_nc_unselected"]) + ":", small))
    if not not_checked["selection_recorded"]:
        out.append(P(_escape(strings["doc_nc_selection_missing"]), small))
    else:
        out.append(P(_escape(", ".join(not_checked["unselected"])), latin_mono))

    out.append(P(_escape(strings["action_log"]), sub))
    out.append(P(_escape(strings["action_log_note"]), small))
    if view["audit"]:
        out.append(
            _audit_table(view["audit"], strings, note=note, latin=latin, rtl=rtl, bold=bold)
        )
    else:
        out.append(P(_escape(strings["action_log_empty"]), small))

    out.append(P(_escape(strings["method_h"]), sub))
    out.append(P(_escape(strings["method_p"]), small))
    out.append(P(_escape(strings["limits_h"]), sub))
    out.append(P(_escape(strings["limits_p"]), small))
    out.append(Spacer(1, 8))
    out.append(P(_escape(strings["disclaimer"]), note))
    out.append(Spacer(1, 8))
    out.append(P(_escape(strings["footer_hash"]) + ":", small))
    out.append(P(_escape(sha256), latin_mono))
    out.append(
        P(
            _escape(
                strings["footer_meta"].format(
                    schema=body["export"]["schema_head"],
                    app=body["export"]["app_version"],
                    id=body["investigation"].get("id", ""),
                )
            ),
            note,
        )
    )
    out.append(P(_escape(strings["footer_limits"]), note))

    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="%s %s" % (strings["report_for"], values),
        author="TRACE",
        lang=str(catalogue.get("lang", "en")),
    )
    footer = _page_footer(strings, font=regular, rtl=rtl)
    document.build(out, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def _body_text(view: Mapping[str, Any], strings: Mapping[str, Any]) -> str:
    """The "nothing was checked" sentence for this run, with its count filled in.

    The body may carry a counted phrase - the pairs the plan left out - and the count
    comes from the view, so the sentence and the run's own not-checked section print
    the same number rather than two spellings of it.
    """
    return view.get("nothing_body") or strings[view["nothing_body_key"]]


def _band_text(view: Mapping[str, Any], strings: Mapping[str, Any]) -> str | None:
    """The one sentence a reader must see when the run is not a plain completed run."""
    band = view["band"]
    if band == "pending":
        return strings["banner_pending"]
    if band == "running":
        return strings["banner_running"]
    if band == "cancelled":
        return strings["banner_cancelled"]
    if band == "failed":
        return strings["banner_failed"]
    if band == "nothing":
        return "%s %s" % (
            strings["nothing_head"],
            _body_text(view, strings),
        )
    if band == "no_answer":
        numbers = view["band_numbers"]
        return "%s %s" % (
            strings["banner_noanswer_head"].format(n=view["no_answer"], noun=strings[view["no_answer_noun_key"]]),
            strings["banner_noanswer_body"].format(
                failed=numbers["failed"],
                interrupted=numbers["interrupted"],
                cancelled=numbers["cancelled"],
            ),
        )
    return None


def _page_footer(strings: Mapping[str, Any], *, font: str, rtl: bool) -> Any:
    """A quiet line at the bottom of every page: the page number, in the edition's font."""
    from reportlab.lib import colors
    from reportlab.lib.units import mm

    def draw(canvas: Any, document: Any) -> None:
        canvas.saveState()
        canvas.setFont(font, 8)
        canvas.setFillColor(colors.HexColor("#888888"))
        width, _height = document.pagesize
        # A canvas draw does not shape or reorder text, so the Arabic footer would come
        # out as disconnected, reversed letters. The RTL edition prints the number alone.
        text = str(document.page) if rtl else strings["page_footer"].format(n=document.page)
        if rtl:
            canvas.drawRightString(width - 18 * mm, 10 * mm, text)
        else:
            canvas.drawString(18 * mm, 10 * mm, text)
        canvas.restoreState()

    return draw


def _counts_table(
    counts: Mapping[str, int],
    strings: Mapping[str, Any],
    style: Any,
    *,
    rtl: bool,
) -> Any:
    """The three numbers, in one row, in the order the document reads them."""
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Table, TableStyle

    # Every paragraph goes through the shaping class: it leaves Latin text alone.
    P = _paragraph()

    cells = [
        (str(counts["found"]), strings["found"]),
        (str(counts["not_found"]), strings["not_found"]),
        (str(counts["could_not_check"]), strings["cnc"]),
    ]
    if rtl:
        cells = list(reversed(cells))
    data = [
        [P("<font size='16'>%s</font>" % number, style) for number, _word in cells],
        [P(_escape(word), style) for _number, word in cells],
    ]
    table = Table(data, colWidths=[58 * mm] * 3)
    table.setStyle(
        TableStyle(
            [
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#111111")),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f7f9fa")),
                ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#dddddd")),
                ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#e8e8e8")),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return table


def panel_value(logical: str, *, rtl: bool, arabic_font: str | None) -> tuple[str, bool]:
    """A panel value as it is drawn, and whether it belongs in the Arabic face.

    The value column is a Latin paragraph, and Helvetica has no Arabic glyphs: an
    Arabic state word put there printed as a row of black boxes. In the Arabic edition
    the whole line is put into the order a reader walks it - the state word rightmost,
    the recorded sentence left to right beside it - and only then is the Arabic run
    drawn in the embedded face. A value that is Arabic and nothing else is laid out as
    an Arabic paragraph of its own.
    """
    if not (rtl and has_arabic(logical)):
        return _escape(logical), False
    if not LATIN_LETTER.search(logical):
        return _escape(logical), True
    # A mixed line: ordered as one sentence, then the Arabic run alone carries the
    # embedded face, so the word is neither reversed nor boxed.
    ordered = _escape(shape_line(logical))
    return (
        ARABIC_RUN.sub(
            lambda match: "<font name='%s'>%s</font>" % (arabic_font, match.group(0)),
            ordered,
        ),
        False,
    )


def _panel_table(
    rows: list[Mapping[str, Any]],
    strings: Mapping[str, Any],
    *,
    note: Any,
    latin: Any,
    rtl: bool,
    bold: str,
) -> Any:
    """An identifier panel: a label column and a value column, in the edition's direction.

    The label is the catalogue's; the value is what the panel recorded, which is why a
    value can stay in the words the collector wrote even in the Arabic edition.
    """
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Table, TableStyle

    # Every paragraph goes through the shaping class: it leaves Latin text alone.
    P = _paragraph()

    # The value column is a Latin paragraph, and Helvetica has no Arabic glyphs: an
    # Arabic state word put there printed as a row of black boxes (see panel_value).
    arabic_font = note.fontName if rtl else None
    data: list[list[Any]] = []
    for row in rows:
        parts: list[str] = []
        for key in ("flag_key", "state_key"):
            if row.get(key):
                parts.append(str(strings[row[key]]) + ".")
        if row.get("value_key") and row["value_key"] in strings:
            parts.append(str(strings[row["value_key"]]))
        elif row.get("value"):
            parts.append(str(row["value"]))
        logical = " ".join(parts).strip()
        label = P(_escape(str(strings[row["label_key"]])), note)
        text, arabic_value = panel_value(logical, rtl=rtl, arabic_font=arabic_font)
        value = P(text, note if arabic_value else latin)
        data.append([value, label] if rtl else [label, value])
        # Every extra line is its own table row, in the value column, under the label.
        # A breach list of two hundred names in one cell is a cell taller than the page,
        # and ReportLab refuses a table it cannot split: the whole export failed with a
        # LayoutError and the reader got a 500 instead of their report. A row per line
        # lets the table break between them, so any length of list paginates.
        for extra in row.get("extra") or []:
            line = P(_escape(str(extra)), note)
            data.append([line, ""] if rtl else ["", line])

    widths = [45 * mm, 115 * mm]
    if rtl:
        widths = list(reversed(widths))
    table = Table(data, colWidths=widths, repeatRows=0)
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#dddddd")),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return table


def _break_url(url: str, *, width: float, font: str, size: float) -> list[str]:
    """The address in the largest pieces that fit one line, split at slashes.

    A reader who sees an address broken mid-token reads a rendering fault. Broken
    between two segments it reads as an address that continues on the next line, so
    the break is placed at a slash wherever one is available. A single segment wider
    than the column is left whole and the paragraph's own word splitting takes it.
    """
    from reportlab.pdfbase.pdfmetrics import stringWidth

    segments = [segment for segment in re.split(r"(?<=/)", url) if segment]
    lines: list[str] = []
    current = ""
    for segment in segments:
        candidate = current + segment
        if current and stringWidth(candidate, font, size) > width:
            lines.append(current)
            current = segment
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines or [url]


def _rows_table(
    group: Mapping[str, Any],
    strings: Mapping[str, Any],
    *,
    note: Any,
    latin: Any,
    latin_mono: Any,
    rtl: bool,
    bold: str,
) -> Any:
    """One group of findings: a header row, then a row and its notes per finding."""
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Table, TableStyle

    # Every paragraph goes through the shaping class: it leaves Latin text alone.
    P = _paragraph()

    headers = [
        strings["col_platform"],
        strings["col_identifier"],
        strings["col_reason"] if group["key"] == "could_not_check" else strings["col_link"],
        strings["col_confidence"],
    ]
    # The address column carries the widest run in the table. 72 mm holds a 44
    # character address at Courier 7.2 on one line; anything longer is broken at a
    # slash by _break_url rather than inside a token.
    widths = [38 * mm, 32 * mm, 72 * mm, 22 * mm]
    link_width = widths[2] - 12  # the table's own left and right cell padding
    if rtl:
        headers = list(reversed(headers))
        widths = list(reversed(widths))
    data: list[list[Any]] = [[P(_escape(header), note) for header in headers]]
    spans: list[tuple[Any, ...]] = []
    shaded: list[int] = []

    for row in group["rows"]:
        reason_key = "doc_cnc_" + row["state_word"]
        if group["key"] == "could_not_check":
            detail = strings[reason_key] if reason_key in strings else row["category"]
        else:
            # Found and Not found both show the address that was checked: for a Not found
            # row that address is where the platform said it had no account.
            detail = None
        cells: list[Any] = [
            P(_escape(row["platform"]), latin),
            P(_escape(row["identifier"]), latin_mono),
            (
                P(_escape(detail), note)
                if detail is not None
                else P(
                    "<br/>".join(
                        _escape(piece)
                        for piece in _break_url(
                            row["url"],
                            width=link_width,
                            font=latin_mono.fontName,
                            size=latin_mono.fontSize,
                        )
                    ),
                    latin_mono,
                )
            ),
            P(
                _escape(
                    "%.2f" % row["confidence"]
                    if row["confidence"] is not None
                    else strings["none_recorded"]
                ),
                latin if row["confidence"] is not None else note,
            ),
        ]
        if rtl:
            cells = list(reversed(cells))
        data.append(cells)
        if group["key"] == "found":
            shaded.append(len(data) - 1)

        notes: list[Any] = []
        if row["evidence"]:
            notes.append(P(_escape(strings["doc_recorded_evidence"]), note))
            notes.append(P(_escape(row["evidence"]), latin))
        if row["missing"]:
            notes.append(
                P(
                    _escape(strings["doc_does_not_cover"])
                    + " "
                    + _escape("; ".join(row["missing"])),
                    note,
                )
            )
        if notes:
            data.append([notes, "", "", ""])
            spans.append(("SPAN", (0, len(data) - 1), (-1, len(data) - 1)))

    table = Table(data, colWidths=widths, repeatRows=1)
    style: list[tuple[Any, ...]] = [
        ("FONT", (0, 0), (-1, 0), bold, 8),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.HexColor("#bbbbbb")),
        ("LINEBELOW", (0, 1), (-1, -1), 0.2, colors.HexColor("#e2e2e2")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    for index in shaded:
        style.append(("BACKGROUND", (0, index), (-1, index), colors.HexColor("#f1f8f5")))
    table.setStyle(TableStyle(style + spans))
    return table


def _audit_table(
    entries: list[Mapping[str, Any]],
    strings: Mapping[str, Any],
    *,
    note: Any,
    latin: Any,
    rtl: bool,
    bold: str,
) -> Any:
    """The action log: what was recorded for this investigation, oldest first."""
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Table, TableStyle

    # Every paragraph goes through the shaping class: it leaves Latin text alone.
    P = _paragraph()

    headers = [
        strings["col_when"],
        strings["col_actor"],
        strings["col_action"],
        strings["col_summary"],
    ]
    widths = [30 * mm, 26 * mm, 42 * mm, 62 * mm]
    if rtl:
        headers = list(reversed(headers))
        widths = list(reversed(widths))
    data: list[list[Any]] = [[P(_escape(header), note) for header in headers]]
    for entry in entries:
        cells: list[Any] = [
            P(_escape(str(entry["when"] or "")[:19].replace("T", " ")), latin),
            P(_escape(entry["actor"]), latin),
            P(_escape(entry["action"]), latin),
            P(
                _escape(strings["redacted"] if entry["redacted"] else entry["summary"]),
                note if not entry["redacted"] else note,
            ),
        ]
        if rtl:
            cells = list(reversed(cells))
        data.append(cells)
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, 0), bold, 8),
                ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.HexColor("#bbbbbb")),
                ("LINEBELOW", (0, 1), (-1, -1), 0.2, colors.HexColor("#e2e2e2")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return table


def _escape(text: str) -> str:
    """ReportLab's paragraphs read a little XML; the data must not."""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _band(
    flowables: list[Any],
    *,
    background: str = "#fff4e5",
    border: str = "#c98a2b",
) -> Any:
    """The incompleteness band: full width, above the content, impossible to miss."""
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.platypus import Table, TableStyle

    # The frame is A4 minus the two 18 mm margins: 174 mm. Handing the table a number
    # in points made the callout a 21 mm strip that wrapped seven lines deep.
    table = Table([[flowables]], colWidths=[174 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(background)),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor(border)),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return table
