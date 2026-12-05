"""Shared layout helpers for the TRACE OSINT reports (ReportLab)."""
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.enums import TA_LEFT, TA_JUSTIFY
from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer,
                                Table, TableStyle, KeepTogether, PageBreak, Flowable, Preformatted)
from reportlab.pdfgen import canvas as rl_canvas

NAVY = colors.HexColor("#0B1F3A")
NAVY_SOFT = colors.HexColor("#122A4B")
ACCENT = colors.HexColor("#0EA5E9")
CYAN = colors.HexColor("#22D3EE")
INK = colors.HexColor("#111827")
BODY_TXT = colors.HexColor("#1F2937")
MUTED = colors.HexColor("#5B6B7F")
LINE = colors.HexColor("#C9D6E4")
BG_SOFT = colors.HexColor("#F1F5F9")
BG_ROW = colors.HexColor("#F7FAFC")
OK = colors.HexColor("#0F766E")
WARN = colors.HexColor("#B45309")

PAGE_W, PAGE_H = A4
MARGIN = 19 * mm

_ss = getSampleStyleSheet()


def st(name, **kw):
    base = dict(fontName="Helvetica", fontSize=9.5, leading=13.6, textColor=BODY_TXT,
                alignment=TA_JUSTIFY, spaceAfter=4)
    base.update(kw)
    return ParagraphStyle(name, **base)


S = {
    "title": st("title", fontName="Helvetica-Bold", fontSize=25, leading=29, textColor=colors.white, alignment=TA_LEFT),
    "subtitle": st("subtitle", fontName="Helvetica", fontSize=12.5, leading=17, textColor=colors.HexColor("#CFE3F7"), alignment=TA_LEFT),
    "covermeta": st("covermeta", fontSize=9, leading=13, textColor=colors.HexColor("#E2ECF7"), alignment=TA_LEFT),
    "h1": st("h1", fontName="Helvetica-Bold", fontSize=14.5, leading=18, textColor=NAVY, spaceBefore=10, spaceAfter=6, alignment=TA_LEFT),
    "h2": st("h2", fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=NAVY_SOFT, spaceBefore=8, spaceAfter=4, alignment=TA_LEFT),
    "h3": st("h3", fontName="Helvetica-BoldOblique", fontSize=9.8, leading=13, textColor=ACCENT, spaceBefore=6, spaceAfter=3, alignment=TA_LEFT),
    "body": st("body"),
    "bodyL": st("bodyL", alignment=TA_LEFT),
    "small": st("small", fontSize=8.4, leading=11.6),
    "smallL": st("smallL", fontSize=8.4, leading=11.6, alignment=TA_LEFT),
    "cell": st("cell", fontSize=8.2, leading=10.8, alignment=TA_LEFT, spaceAfter=0),
    "cellb": st("cellb", fontSize=8.2, leading=10.8, fontName="Helvetica-Bold", alignment=TA_LEFT, spaceAfter=0),
    "head": st("head", fontSize=8.2, leading=10.8, fontName="Helvetica-Bold", textColor=colors.white, alignment=TA_LEFT, spaceAfter=0),
    "code": st("code", fontName="Courier", fontSize=7.6, leading=9.8, textColor=colors.HexColor("#0F172A"),
               alignment=TA_LEFT, backColor=BG_SOFT, borderPadding=5, spaceBefore=2, spaceAfter=6),
    "caption": st("caption", fontSize=8, leading=11, textColor=MUTED, alignment=TA_LEFT),
}


def P(text, style="body"):
    return Paragraph(text, S[style])


def H1(num, text):
    return Paragraph(f"{num}. {text}", S["h1"])


def H2(text):
    return Paragraph(text, S["h2"])


def H3(text):
    return Paragraph(text, S["h3"])


def SP(h=4):
    return Spacer(1, h)


def BULLETS(items, bullet="&bull;", style="body", indent=10):
    bstyle = ParagraphStyle(f"bullet_{style}_{indent}", parent=S[style],
                            leftIndent=indent, bulletIndent=0, spaceAfter=2.5,
                            alignment=0)  # left, so code tokens keep their spacing
    out = [Paragraph(f"<bullet>&bull;</bullet>{it}", bstyle) for it in items]
    out.append(Spacer(1, 3))
    return out


_CODE_STYLE = ParagraphStyle("codepre", fontName="Courier", fontSize=6.9, leading=8.7,
                             textColor=colors.HexColor("#0F172A"), backColor=BG_SOFT,
                             borderPadding=5, spaceBefore=2, spaceAfter=6)


def CODE(text):
    return Preformatted(text, _CODE_STYLE)


def TBL(rows, widths, header=True, zebra=True, font=8.2, valign="TOP", align_right_cols=()):
    data = []
    for r_i, row in enumerate(rows):
        line = []
        for c_i, cell in enumerate(row):
            if isinstance(cell, Flowable):
                line.append(cell)
                continue
            text = str(cell)
            if r_i == 0 and header:
                line.append(Paragraph(text, S["head"]))
            else:
                style = "cellb" if (c_i == 0 and header) else "cell"
                if c_i in align_right_cols:
                    style = "cell"
                line.append(Paragraph(text, S[style]))
        data.append(line)
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
    cmds = [("VALIGN", (0, 0), (-1, -1), valign),
            ("GRID", (0, 0), (-1, -1), 0.35, LINE),
            ("LEFTPADDING", (0, 0), (-1, -1), 4.5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4.5),
            ("TOPPADDING", (0, 0), (-1, -1), 3.4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.4)]
    if header:
        cmds += [("BACKGROUND", (0, 0), (-1, 0), NAVY),
                 ("LINEBELOW", (0, 0), (-1, 0), 0.8, ACCENT)]
    if zebra:
        cmds.append(("ROWBACKGROUNDS", (0, 1 if header else 0), (-1, -1), [colors.white, BG_ROW]))
    t.setStyle(TableStyle(cmds))
    return t


class Callout(Flowable):
    """Left-accent callout box with wrapped text."""

    def __init__(self, text, width, fill=BG_SOFT, bar=ACCENT, style="smallL", pad=7):
        Flowable.__init__(self)
        self.para = Paragraph(text, S[style])
        self.width = width
        self.fill, self.bar, self.pad = fill, bar, pad

    def wrap(self, availWidth, availHeight):
        self._w = availWidth
        _, h = self.para.wrap(availWidth - 2 * self.pad - 4, availHeight)
        self.height = h + 2 * self.pad
        return availWidth, self.height

    def draw(self):
        c = self.canv
        c.setFillColor(self.fill)
        c.setStrokeColor(self.fill)
        c.roundRect(0, 0, self._w, self.height, 3, stroke=0, fill=1)
        c.setFillColor(self.bar)
        c.rect(0, 0, 3, self.height, stroke=0, fill=1)
        self.para.drawOn(c, self.pad + 4, self.pad)


class HRule(Flowable):
    def __init__(self, width, thickness=0.8, color=LINE, space=2):
        Flowable.__init__(self)
        self.width, self.thickness, self.color, self.space = width, thickness, color, space

    def wrap(self, aw, ah):
        return aw, self.thickness + self.space * 2

    def draw(self):
        self.canv.setStrokeColor(self.color)
        self.canv.setLineWidth(self.thickness)
        self.canv.line(0, self.space, self.width, self.space)


class NumberedCanvas(rl_canvas.Canvas):
    """Two-pass canvas so the footer can print 'Page n of N'."""

    def __init__(self, *a, **kw):
        rl_canvas.Canvas.__init__(self, *a, **kw)
        self._saved = []

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved)
        for state in self._saved:
            self.__dict__.update(state)
            self._footer(total)
            rl_canvas.Canvas.showPage(self)
        rl_canvas.Canvas.save(self)

    def _footer(self, total):
        if self._pageNumber == 1:
            return
        self.setStrokeColor(LINE)
        self.setLineWidth(0.5)
        self.line(MARGIN, 14 * mm, PAGE_W - MARGIN, 14 * mm)
        self.setFont("Helvetica", 7.5)
        self.setFillColor(MUTED)
        self.drawString(MARGIN, 10 * mm, "TRACE OSINT - Digital Footprint Intelligence Platform  |  Phase 2 Report")
        self.drawRightString(PAGE_W - MARGIN, 10 * mm, f"Page {self._pageNumber} of {total}")


def _running_header(canv, doc):
    if canv.getPageNumber() == 1:
        return
    canv.saveState()
    canv.setFillColor(NAVY)
    canv.rect(0, PAGE_H - 12 * mm, PAGE_W, 12 * mm, stroke=0, fill=1)
    canv.setFillColor(ACCENT)
    canv.rect(0, PAGE_H - 12.9 * mm, PAGE_W, 0.9 * mm, stroke=0, fill=1)
    canv.setFont("Helvetica-Bold", 7.6)
    canv.setFillColor(colors.white)
    canv.drawString(MARGIN, PAGE_H - 8 * mm, "TRACE OSINT")
    canv.setFont("Helvetica", 7.6)
    canv.setFillColor(colors.HexColor("#BBD3EA"))
    canv.drawRightString(PAGE_W - MARGIN, PAGE_H - 8 * mm, "Phase 2 Report  |  5 December 2026  |  v2.0")
    canv.restoreState()


def build_doc(path, title):
    doc = BaseDocTemplate(path, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                          topMargin=19 * mm, bottomMargin=18 * mm,
                          title=title, author="TRACE OSINT implementation team",
                          subject="Phase 2: Asynchronous Investigation Engine and Task Orchestration")
    frame = Frame(MARGIN, 18 * mm, PAGE_W - 2 * MARGIN, PAGE_H - 37 * mm, id="body",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="main", frames=[frame], onPage=_running_header)])
    return doc


CONTENT_W = PAGE_W - 2 * MARGIN
