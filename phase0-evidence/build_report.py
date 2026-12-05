"""Assemble the TRACE OSINT Phase 0 report PDF."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import BaseDocTemplate, PageTemplate, Frame

from rpt_common import PAGE_W, PAGE_H, MARGIN, NumberedCanvas, _running_header
from rpt_part1 import cover_bg, cover, section1, section2_env
from rpt_part2 import (section2_arch, section2_struct, section2_roadmap, section2_risks)
from rpt_part3 import (section3_files, section4_modified, section5_deps,
                       section6_tests, section7_verification)
from rpt_part4 import (section8_issues, section9_coverage, section10_next, section11_handoff)
from rpt_part5 import appendix_a, appendix_b

OUT_DIR = "/downloads/trace-osint/reports"
OUT = os.path.join(OUT_DIR, "TRACE_OSINT_Phase0_Report.pdf")


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    doc = BaseDocTemplate(
        OUT, pagesize=A4,
        leftMargin=MARGIN, rightMargin=MARGIN, topMargin=19 * mm, bottomMargin=18 * mm,
        title="TRACE OSINT - Phase 0 Report: Environment Inspection and Architecture",
        author="TRACE OSINT implementation team",
        subject="Phase 0: Environment Inspection and Architecture",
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
    story += section2_env()
    story += section2_arch()
    story += section2_struct()
    story += section2_roadmap()
    story += section2_risks()
    story += section3_files()
    story += section4_modified()
    story += section5_deps()
    story += section6_tests()
    story += section7_verification()
    story += section8_issues()
    story += section9_coverage()
    story += section10_next()
    story += section11_handoff()
    story += appendix_a()
    story += appendix_b()

    doc.build(story, canvasmaker=NumberedCanvas)
    print("wrote", OUT, os.path.getsize(OUT), "bytes")


if __name__ == "__main__":
    main()
