"""Phase 0 probe: Jinja2 HTML report + ReportLab PDF report (table, chart, page numbering)."""
from jinja2 import Template
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.graphics.shapes import Drawing, Rect, String

# --- HTML report via Jinja2 ---
html = Template("""<!doctype html><html><head><meta charset="utf-8"><title>{{ t }}</title></head>
<body style="background:#0b1220;color:#e6edf7;font-family:system-ui">
<h1 style="color:#38bdf8">{{ t }}</h1>
<p>Findings: {{ rows|length }}</p>
<table border="1" cellpadding="6" style="border-collapse:collapse">
<tr><th>Platform</th><th>Status</th></tr>
{% for r in rows %}<tr><td>{{ r[0] }}</td><td>{{ r[1] }}</td></tr>{% endfor %}
</table></body></html>""").render(t="TRACE OSINT - reporting probe", rows=[("GitHub","FOUND"),("Instagram","UNKNOWN"),("Reddit","RATE_LIMITED")])
open("probe_report.html","w").write(html)

# --- PDF report via ReportLab ---
styles = getSampleStyleSheet()
styles.add(ParagraphStyle("H", parent=styles["Heading1"], textColor=colors.HexColor("#0b3d91")))
doc = SimpleDocTemplate("probe_report.pdf", pagesize=A4, leftMargin=18*mm, rightMargin=18*mm,
                        topMargin=18*mm, bottomMargin=18*mm, title="TRACE OSINT reporting probe")
story = [Paragraph("TRACE OSINT - reporting stack probe", styles["H"]), Spacer(1, 6*mm),
         Paragraph("This page verifies that ReportLab can render styled text, tables and vector charts.", styles["BodyText"]),
         Spacer(1, 5*mm)]
data = [["Platform", "Strategy", "Result state"]] + [["GitHub","status+marker","FOUND"],
        ["Instagram","marker (login wall detected)","UNKNOWN"],["Reddit","marker","RATE_LIMITED"]]
tbl = Table(data, colWidths=[45*mm, 60*mm, 45*mm])
tbl.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#0b3d91")),
    ("TEXTCOLOR",(0,0),(-1,0),colors.white),("GRID",(0,0),(-1,-1),0.4,colors.HexColor("#9fb3c8")),
    ("FONTSIZE",(0,0),(-1,-1),9),("VALIGN",(0,0),(-1,-1),"MIDDLE"),
    ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white, colors.HexColor("#eef3f9")])]))
story += [tbl, Spacer(1, 8*mm), Paragraph("Vector chart", styles["Heading3"])]
d = Drawing(400, 110)
for i, h in enumerate([70, 35, 20, 55]):
    d.add(Rect(30+i*70, 10, 40, h, fillColor=colors.HexColor("#0ea5e9"), strokeColor=None))
d.add(String(30, 92, "FOUND / UNKNOWN / RATE_LIMITED / ERROR (probe data)", fontSize=8))
story += [d, PageBreak(), Paragraph("Page 2", styles["H"]),
          Paragraph("Multi-page numbering and layout verified.", styles["BodyText"])]

def footer(canv, doc_):
    canv.setFont("Helvetica", 8)
    canv.setFillColor(colors.HexColor("#64748b"))
    canv.drawString(18*mm, 12*mm, "TRACE OSINT - Phase 0 probe")
    canv.drawRightString(A4[0]-18*mm, 12*mm, f"Page {doc_.page}")
doc.build(story, onFirstPage=footer, onLaterPages=footer)
print("wrote probe_report.html and probe_report.pdf")
