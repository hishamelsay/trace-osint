"""Assemble the TRACE OSINT Phase 1.2 report PDF."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate

from p12_part1 import cover, cover_bg, section1, section2, section3
from p12_part2 import section4, section5
from p12_part3 import appendices, section6, section7, section8, section9
from rpt_common import MARGIN, PAGE_H, PAGE_W, NumberedCanvas, _running_header

OUT_DIR = "/downloads/trace-osint/reports"
OUT = os.path.join(OUT_DIR, "TRACE_OSINT_Phase1.2_Report.pdf")


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    doc = BaseDocTemplate(
        OUT, pagesize=A4,
        leftMargin=MARGIN, rightMargin=MARGIN, topMargin=19 * mm, bottomMargin=18 * mm,
        title="TRACE OSINT - Phase 1.2 Report: Production Database Migration Lifecycle",
        author="TRACE OSINT implementation team",
        subject="Phase 1.2: Alembic owns the schema, startup verifies the revision, migration lifecycle tests",
        creator="ReportLab",
    )
    frame = Frame(MARGIN, 18 * mm, PAGE_W - 2 * MARGIN, PAGE_H - 37 * mm, id="body",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([
        PageTemplate(id="cover", frames=[frame], onPage=cover_bg),
        PageTemplate(id="main", frames=[frame], onPage=_running_header),
    ])

    story = []
    story += cover()
    story += section1()
    story += section2()
    story += section3()
    story += section4()
    story += section5()
    story += section6()
    story += section7()
    story += section8()
    story += section9()
    story += appendices()

    doc.build(story, canvasmaker=NumberedCanvas)
    print("wrote", OUT, os.path.getsize(OUT), "bytes")


if __name__ == "__main__":
    main()
