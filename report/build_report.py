"""Build an IEEE-style two-column PDF from report.md using ReportLab."""
from __future__ import annotations

import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    NextPageTemplate,
    PageTemplate,
    Paragraph,
    Preformatted,
    Spacer,
    Table,
    TableStyle,
)

HERE = Path(__file__).resolve().parent
SRC = HERE / "report.md"
OUT = HERE / "report.pdf"

PAGE_W, PAGE_H = letter
MARGIN = 0.72 * inch
GAP = 0.25 * inch
COL_W = (PAGE_W - 2 * MARGIN - GAP) / 2
BODY_FONT = "Times-Roman"
BODY_SIZE = 9.9
LEAD = 12.0

styles = {
    "title": ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=17, leading=20, alignment=1, spaceAfter=6),
    "authors": ParagraphStyle("authors", fontName="Times-Roman", fontSize=10, leading=12, alignment=1, spaceAfter=1),
    "abstract": ParagraphStyle("abstract", fontName="Times-Bold", fontSize=8.6, leading=10.5, alignment=4, firstLineIndent=14, spaceBefore=4, spaceAfter=4),
    "keywords": ParagraphStyle("keywords", fontName="Times-Italic", fontSize=8.6, leading=10.5, alignment=4, firstLineIndent=14, spaceAfter=8),
    "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=10.2, leading=12, spaceBefore=9, spaceAfter=3),
    "h3": ParagraphStyle("h3", fontName="Times-BoldItalic", fontSize=9.8, leading=11.8, spaceBefore=5, spaceAfter=2),
    "body": ParagraphStyle("body", fontName=BODY_FONT, fontSize=BODY_SIZE, leading=LEAD, alignment=4, spaceAfter=4),
    "bullet": ParagraphStyle("bullet", fontName=BODY_FONT, fontSize=BODY_SIZE, leading=LEAD, alignment=4, leftIndent=10, bulletIndent=2, spaceAfter=3),
    "caption": ParagraphStyle("caption", fontName="Helvetica-Bold", fontSize=7.4, leading=8.8, alignment=1, spaceBefore=4, spaceAfter=2),
    "cell": ParagraphStyle("cell", fontName=BODY_FONT, fontSize=6.3, leading=7.5, alignment=0),
    "cellhead": ParagraphStyle("cellhead", fontName="Helvetica-Bold", fontSize=6.3, leading=7.5, alignment=0),
    "code": ParagraphStyle("code", fontName="Courier", fontSize=6.5, leading=7.9, leftIndent=2, backColor=colors.HexColor("#F2F2F2"), spaceBefore=2, spaceAfter=4),
}


def inline(text: str) -> str:
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"`([^`]+)`", r'<font name="Courier" size="8.2">\1</font>', text)
    return text


def parse_table(lines: list[str]) -> Table:
    rows = []
    for line in lines:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c or "-") for c in cells):
            continue
        rows.append(cells)
    ncols = max(len(r) for r in rows)
    rows = [r + [""] * (ncols - len(r)) for r in rows]
    data = []
    for i, row in enumerate(rows):
        st = styles["cellhead"] if i == 0 else styles["cell"]
        data.append([Paragraph(inline(c), st) for c in row])
    ratios = {
        2: [0.58, 0.42],
        3: [0.28, 0.30, 0.42],
        4: [0.18, 0.22, 0.24, 0.36],
    }.get(ncols, [1 / ncols] * ncols)
    widths = [COL_W * r for r in ratios]
    t = Table(data, colWidths=widths, repeatRows=1, splitByRow=1)
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#888888")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8E8E8")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    return t


def architecture_figure(width: float) -> Drawing:
    h = 2.55 * inch
    d = Drawing(width, h)
    line = colors.HexColor("#444444")
    fill = colors.HexColor("#EAF0F7")
    fill2 = colors.HexColor("#F4F4F4")

    def box(x, y, w, hh, text, fill_color=fill, fs=6.2, bold=False):
        d.add(Rect(x, y, w, hh, rx=3, ry=3, strokeColor=line, fillColor=fill_color, strokeWidth=0.6))
        for k, ln in enumerate(text.split("\n")):
            yy = y + hh / 2 + ((len(text.split("\n")) - 1) / 2 - k) * (fs + 1.6) - fs / 2 + 0.5
            d.add(String(x + w / 2, yy, ln, fontName="Helvetica-Bold" if bold else "Helvetica", fontSize=fs, textAnchor="middle", fillColor=colors.black))

    def arrow(x1, y1, x2, y2):
        d.add(Line(x1, y1, x2, y2, strokeColor=line, strokeWidth=0.6))

    # client and gateway
    box(width * 0.30, h - 0.30 * inch, width * 0.40, 0.22 * inch, "Clients (50 users)\nX-Session-Id sticky", fs=5.8)
    arrow(width * 0.5, h - 0.30 * inch, width * 0.5, h - 0.48 * inch)
    box(width * 0.14, h - 0.72 * inch, width * 0.72, 0.24 * inch, "Stateless Gateway\nSHA-1(X-Session-Id) mod N, timeout + failover", fs=5.8)

    # regions
    ra_y = h - 1.52 * inch
    rb_y = h - 1.52 * inch
    box(0.02, ra_y, width * 0.56, 0.56 * inch, "region-a  (tc netem 40 ms \u00b1 10 ms)", fill_color=fill2, fs=6.0, bold=True)
    box(width * 0.60, rb_y, width * 0.38, 0.56 * inch, "region-b  (70 ms \u00b1 15 ms)", fill_color=fill2, fs=6.0, bold=True)
    for i in range(3):
        bx = 0.06 + i * (width * 0.56 - 0.08) / 3
        box(bx, ra_y + 0.06 * inch, (width * 0.56 - 0.14) / 3, 0.24 * inch, f"node{i+1}", fs=6.0)
    for i in range(2):
        bx = width * 0.63 + i * (width * 0.38 - 0.08) / 2
        box(bx, rb_y + 0.06 * inch, (width * 0.38 - 0.12) / 2, 0.24 * inch, f"node{i+4}", fs=6.0)
    arrow(width * 0.36, h - 0.72 * inch, width * 0.26, ra_y + 0.56 * inch)
    arrow(width * 0.64, h - 0.72 * inch, width * 0.74, rb_y + 0.56 * inch)
    # mesh label
    d.add(Line(width * 0.58, ra_y + 0.28 * inch, width * 0.60, rb_y + 0.28 * inch, strokeColor=line, strokeWidth=0.6, strokeDashArray=[2, 2]))
    d.add(String(width * 0.5, ra_y - 0.13 * inch, "full-mesh gossip every 250 ms + inline push on edit", fontName="Helvetica-Oblique", fontSize=5.6, textAnchor="middle", fillColor=line))

    # observability
    oy = 0.02 * inch
    box(width * 0.06, oy, width * 0.38, 0.25 * inch, "Prometheus\n/metrics scrape", fill_color=fill2, fs=5.8)
    box(width * 0.56, oy, width * 0.38, 0.25 * inch, "Jaeger\nOTLP traces (gateway + replicas)", fill_color=fill2, fs=5.8)
    d.add(Line(width * 0.2, oy + 0.25 * inch, width * 0.2, ra_y - 0.02 * inch, strokeColor=line, strokeWidth=0.4, strokeDashArray=[2, 2]))
    d.add(Line(width * 0.8, oy + 0.25 * inch, width * 0.8, ra_y - 0.02 * inch, strokeColor=line, strokeWidth=0.4, strokeDashArray=[2, 2]))
    return d


def parse_markdown(text: str):
    lines = text.splitlines()
    flow = []
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip():
            i += 1
            continue
        if line.strip() == "[[FIGURE:architecture]]":
            flow.append(architecture_figure(COL_W))
            flow.append(Paragraph("Fig. 1. Five-replica deployment across two simulated regions with sticky gateway, full-mesh gossip and observability.", styles["caption"]))
            flow.append(Spacer(1, 4))
            i += 1
            continue
        if line.startswith("```"):
            i += 1
            code = []
            while i < len(lines) and not lines[i].startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            flow.append(Preformatted("\n".join(code), styles["code"]))
            continue
        if line.startswith("|"):
            tbl = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                tbl.append(lines[i])
                i += 1
            flow.append(parse_table(tbl))
            flow.append(Spacer(1, 4))
            continue
        if line.startswith("# "):
            flow.append(Paragraph(inline(line[2:].strip()), styles["title"]))
            i += 1
            continue
        if line.startswith("## "):
            heading = line[3:].strip()
            if heading.startswith("Abstract"):
                # Abstract heading is rendered by the abstract paragraph itself.
                i += 1
                continue
            flow.append(Paragraph(inline(heading), styles["h2"]))
            i += 1
            continue
        if line.startswith("### "):
            flow.append(Paragraph(inline(line[4:].strip()), styles["h3"]))
            i += 1
            continue
        if line.startswith("**TABLE") or line.startswith("**ALGORITHM"):
            flow.append(Paragraph(inline(line), styles["caption"]))
            i += 1
            continue
        if line.startswith("- "):
            flow.append(Paragraph(inline(line[2:].strip()), styles["bullet"], bulletText="\u2022"))
            i += 1
            continue
        # paragraph: join continuation lines until blank/other block
        para = [line.strip()]
        i += 1
        while i < len(lines) and lines[i].strip() and not lines[i].startswith(("#", "- ", "|", "```", "**TABLE")):
            para.append(lines[i].strip())
            i += 1
        ptext = " ".join(para)
        if ptext.startswith("**Team:**") or ptext.startswith("**Course:**") or ptext.startswith("**Topic 5:**"):
            flow.append(Paragraph(inline(ptext), styles["authors"]))
        elif ptext.startswith("**Index Terms**"):
            flow.append(Paragraph(inline(ptext), styles["keywords"]))
        elif ptext.startswith("**Abstract"):
            pass
        else:
            # detect abstract text (first paragraph after '# Abstract' heading is handled via marker)
            flow.append(Paragraph(inline(ptext), styles["body"]))
    return flow


def build():
    raw = SRC.read_text(encoding="utf-8")
    # Extract abstract paragraph explicitly (between '## Abstract' and '**Index Terms**').
    m = re.search(r"## Abstract\s*\n(.*?)\n\*\*Index Terms\*\*", raw, re.S)
    abstract = " ".join(x.strip() for x in m.group(1).splitlines() if x.strip()) if m else ""
    flow = parse_markdown(raw)
    # Remove title? keep. Split at Introduction heading.
    intro_idx = next((k for k, f in enumerate(flow) if isinstance(f, Paragraph) and f.text.startswith("I. Introduction")), len(flow))
    pre = flow[:intro_idx]
    # Drop the original abstract body paragraph that parser added (first non-title/authors paragraph after title).
    # Rebuild pre cleanly: title, author lines, abstract, keywords.
    title = next(f for f in pre if isinstance(f, Paragraph) and f.style.name == "title")
    authors = [f for f in pre if isinstance(f, Paragraph) and f.style.name == "authors"]
    keywords = [f for f in pre if isinstance(f, Paragraph) and f.style.name == "keywords"]
    pre = [title, Spacer(1, 3)] + authors + [Spacer(1, 4), Paragraph("<b>Abstract</b>\u2014" + inline(abstract), styles["abstract"])] + keywords
    body = flow[intro_idx:]

    first_frame = Frame(MARGIN, PAGE_H - MARGIN - 3.35 * inch, PAGE_W - 2 * MARGIN, 3.35 * inch, id="first", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    c1 = Frame(MARGIN, MARGIN + 12, COL_W, PAGE_H - 2 * MARGIN - 3.35 * inch - 12, id="c1", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    c2 = Frame(MARGIN + COL_W + GAP, MARGIN + 12, COL_W, PAGE_H - 2 * MARGIN - 3.35 * inch - 12, id="c2", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    l1 = Frame(MARGIN, MARGIN + 12, COL_W, PAGE_H - 2 * MARGIN - 12, id="l1", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    l2 = Frame(MARGIN + COL_W + GAP, MARGIN + 12, COL_W, PAGE_H - 2 * MARGIN - 12, id="l2", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Times-Roman", 8)
        canvas.drawCentredString(PAGE_W / 2, 0.35 * inch, str(doc.page))
        canvas.restoreState()

    doc = BaseDocTemplate(str(OUT), pagesize=letter, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=MARGIN, title="CE-439 CEP Report: Sequence CRDT", author="M-Rehan-050, alihamza736, MSherDilKhan")
    doc.addPageTemplates([
        PageTemplate(id="First", frames=[first_frame, c1, c2], onPage=footer),
        PageTemplate(id="Rest", frames=[l1, l2], onPage=footer),
    ])
    story = pre + [NextPageTemplate("Rest")] + body
    doc.build(story)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    build()
