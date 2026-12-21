"""Build slides.pptx from slides.md using python-pptx."""
from __future__ import annotations

import re
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

HERE = Path(__file__).resolve().parent
SRC = HERE / "slides.md"
OUT = HERE / "slides.pptx"

NAVY = RGBColor(0x14, 0x28, 0x4B)
BLUE = RGBColor(0x2E, 0x75, 0xB6)
LIGHT = RGBColor(0xF4, 0xF7, 0xFB)
MID = RGBColor(0xD9, 0xE2, 0xF3)
ORANGE = RGBColor(0xC5, 0x5A, 0x11)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
DARK = RGBColor(0x22, 0x22, 0x22)
GREY = RGBColor(0x66, 0x66, 0x66)


def parse_slides(text: str):
    slides = []
    cur = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("# ") and not line.startswith("## "):
            if cur:
                slides.append(cur)
            cur = {"title": line[2:].strip(), "subtitle": "", "bullets": [], "arch": False, "notes": ""}
            continue
        if cur is None:
            continue
        if line.startswith("## "):
            cur["subtitle"] = line[3:].strip()
        elif line.startswith("- "):
            cur["bullets"].append(line[2:].strip())
        elif line.strip() == "[[ARCH]]":
            cur["arch"] = True
        else:
            m = re.match(r"<!--\s*notes:\s*(.*?)\s*-->", line.strip())
            if m:
                cur["notes"] = m.group(1)
    if cur:
        slides.append(cur)
    return slides


def add_textbox(slide, x, y, w, h, text, size, color, bold=False, align=PP_ALIGN.LEFT):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text
    p.alignment = align
    for run in p.runs:
        run.font.size = Pt(size)
        run.font.color.rgb = color
        run.font.bold = bold
        run.font.name = "Calibri"
    return tb


def box(slide, x, y, w, h, text, fill, size=10, color=WHITE, bold=False):
    sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    sh.line.color.rgb = BLUE
    sh.line.width = Pt(1)
    tf = sh.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.04)
    tf.margin_right = Inches(0.04)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    lines = text.split("\n")
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = ln
        p.alignment = PP_ALIGN.CENTER
        for run in p.runs:
            run.font.size = Pt(size)
            run.font.color.rgb = color
            run.font.bold = bold
            run.font.name = "Calibri"
    return sh


def add_arch(slide):
    # client -> gateway
    box(slide, 5.25, 1.02, 2.8, 0.38, "Clients (50 users)  |  X-Session-Id sticky", BLUE, 10, WHITE, True)
    box(slide, 4.35, 1.62, 4.6, 0.42, "Stateless Gateway  |  SHA-1(X-Session-Id) mod N  |  timeout + failover", NAVY, 10, WHITE, True)
    # regions
    box(slide, 0.55, 2.42, 6.35, 1.35, "", LIGHT, 9, DARK, True)
    add_textbox(slide, 0.7, 2.48, 6.1, 0.3, "region-a  (tc netem 40 ms \u00b1 10 ms)", 11, NAVY, True)
    for i in range(3):
        box(slide, 0.8 + i * 2.02, 2.9, 1.75, 0.55, f"node{i+1}\nCRDT replica", BLUE, 10, WHITE, True)
    box(slide, 7.15, 2.42, 5.6, 1.35, "", LIGHT, 9, DARK, True)
    add_textbox(slide, 7.3, 2.48, 5.3, 0.3, "region-b  (tc netem 70 ms \u00b1 15 ms)", 11, NAVY, True)
    for i in range(2):
        box(slide, 7.55 + i * 2.5, 2.9, 2.2, 0.55, f"node{i+4}\nCRDT replica", BLUE, 10, WHITE, True)
    add_textbox(slide, 2.1, 3.82, 9.1, 0.28, "full-mesh gossip every 250 ms + inline push on edit  |  restart catch-up from /state", 10, GREY)
    # observability
    box(slide, 1.6, 4.28, 4.4, 0.4, "Prometheus  |  /metrics scrape (gateway + replicas)", MID, 10, NAVY, True)
    box(slide, 7.3, 4.28, 4.4, 0.4, "Jaeger  |  OTLP traces across gateway + replicas", MID, 10, NAVY, True)


def build():
    slides = parse_slides(SRC.read_text(encoding="utf-8"))
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    for idx, s in enumerate(slides, start=1):
        slide = prs.slides.add_slide(blank)
        if idx == 1:
            bg = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
            bg.fill.solid(); bg.fill.fore_color.rgb = NAVY; bg.line.fill.background()
            bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.9), Inches(2.55), Inches(1.4), Inches(0.08))
            bar.fill.solid(); bar.fill.fore_color.rgb = ORANGE; bar.line.fill.background()
            add_textbox(slide, 0.9, 1.25, 11.6, 1.2, s["title"], 40, WHITE, True)
            add_textbox(slide, 0.9, 2.8, 11.6, 1.1, s["subtitle"], 23, RGBColor(0xB4, 0xCB, 0xE7), False)
            y = 4.55
            for b in s["bullets"]:
                add_textbox(slide, 0.9, y, 11.6, 0.45, b, 17, WHITE)
                y += 0.5
        else:
            # top bar
            top = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.9))
            top.fill.solid(); top.fill.fore_color.rgb = NAVY; top.line.fill.background()
            accent = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, Inches(0.9), prs.slide_width, Inches(0.06))
            accent.fill.solid(); accent.fill.fore_color.rgb = ORANGE; accent.line.fill.background()
            add_textbox(slide, 0.55, 0.16, 12.2, 0.62, s["title"], 25, WHITE, True)
            if s["arch"]:
                add_arch(slide)
                y0 = 4.85
                size = 13.5
                step = 0.34
            else:
                y0 = 1.35
                n = len(s["bullets"])
                size = 18 if n <= 6 else (16 if n <= 8 else 14.5)
                step = 0.62 if n <= 6 else (0.52 if n <= 8 else 0.44)
                y = y0
                for b in s["bullets"]:
                    is_sub = b.startswith(("every ", "local ", "tombstone ", "before ", "after ", "node", "1", "0", "2")) and False
                    tb = slide.shapes.add_textbox(Inches(0.7), Inches(y), Inches(12.0), Inches(step + 0.08))
                    tf = tb.text_frame; tf.word_wrap = True
                    p = tf.paragraphs[0]
                    p.text = "\u2022  " + b
                    for run in p.runs:
                        run.font.size = Pt(size); run.font.color.rgb = DARK; run.font.name = "Calibri"
                    y += step
            if s["arch"]:
                y = y0
                for b in s["bullets"]:
                    tb = slide.shapes.add_textbox(Inches(0.7), Inches(y), Inches(12.0), Inches(step + 0.08))
                    tf = tb.text_frame; tf.word_wrap = True
                    p = tf.paragraphs[0]
                    p.text = "\u2022  " + b
                    for run in p.runs:
                        run.font.size = Pt(size); run.font.color.rgb = DARK; run.font.name = "Calibri"
                    y += step
            # footer
            add_textbox(slide, 0.55, 7.08, 7.0, 0.28, "CE-439 CEP  |  Sequence CRDT for offline collaborative editing", 9, GREY)
            add_textbox(slide, 12.0, 7.08, 0.8, 0.28, str(idx), 10, GREY, False, PP_ALIGN.RIGHT)
        if s["notes"]:
            slide.notes_slide.notes_text_frame.text = s["notes"]

    prs.save(OUT)
    print(f"wrote {OUT} ({len(slides)} slides)")


if __name__ == "__main__":
    build()
