"""Small python-docx helpers so the guide builder reads like a document.

Inline markup supported in every paragraph, bullet and table cell:
    **bold**        __italic__
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

sys.dont_write_bytecode = True

NAVY = RGBColor(0x1F, 0x3B, 0x5B)
TEAL = RGBColor(0x2E, 0x7D, 0x6B)
RUST = RGBColor(0xA6, 0x3D, 0x2F)
GREY = RGBColor(0x55, 0x55, 0x55)
BODY_FONT = "Calibri"
BODY_SIZE = 10.5

_TOKEN = re.compile(r"(\*\*.+?\*\*|__.+?__)")


# --------------------------------------------------------------------------
def _runs(par, text: str, size: float | None = None, bold: bool = False,
          italic: bool = False, color: RGBColor | None = None,
          font: str | None = None) -> None:
    for part in _TOKEN.split(text):
        if not part:
            continue
        b, i, t = bold, italic, part
        if part.startswith("**") and part.endswith("**"):
            b, t = True, part[2:-2]
        elif part.startswith("__") and part.endswith("__"):
            i, t = True, part[2:-2]
        r = par.add_run(t)
        r.bold = b
        r.italic = i
        if size:
            r.font.size = Pt(size)
        if color is not None:
            r.font.color.rgb = color
        if font:
            r.font.name = font
            r._element.rPr.rFonts.set(qn("w:eastAsia"), font)


def _shade(cell, hex_fill: str) -> None:
    tcPr = cell._element.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


def _cell_borders(cell, hex_color: str, size: int = 8) -> None:
    tcPr = cell._element.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for edge in ("top", "left", "bottom", "right"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(size))
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), hex_color)
        borders.append(el)
    tcPr.append(borders)


def _repeat_header(row) -> None:
    trPr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    trPr.append(el)


def _field(par, instr: str) -> None:
    """Insert a Word field such as PAGE or NUMPAGES."""
    r = par.add_run()
    b = OxmlElement("w:fldChar")
    b.set(qn("w:fldCharType"), "begin")
    t = OxmlElement("w:instrText")
    t.set(qn("xml:space"), "preserve")
    t.text = instr
    e = OxmlElement("w:fldChar")
    e.set(qn("w:fldCharType"), "end")
    r._r.append(b)
    r._r.append(t)
    r._r.append(e)


# --------------------------------------------------------------------------
class Guide:
    """Thin wrapper around a python-docx Document."""

    def __init__(self, footer_text: str):
        self.doc = Document()
        self.n_fig = 0
        self.n_tab = 0
        st = self.doc.styles["Normal"]
        st.font.name = BODY_FONT
        st.element.rPr.rFonts.set(qn("w:eastAsia"), BODY_FONT)
        st.font.size = Pt(BODY_SIZE)
        st.paragraph_format.space_after = Pt(5)
        st.paragraph_format.line_spacing = 1.12
        for lvl, size, color in ((1, 17, NAVY), (2, 13.5, NAVY), (3, 11.5, TEAL)):
            hs = self.doc.styles[f"Heading {lvl}"]
            hs.font.name = BODY_FONT
            hs.element.rPr.rFonts.set(qn("w:eastAsia"), BODY_FONT)
            hs.font.size = Pt(size)
            hs.font.bold = True
            hs.font.color.rgb = color
            hs.paragraph_format.space_before = Pt(12 if lvl > 1 else 6)
            hs.paragraph_format.space_after = Pt(5)
            hs.paragraph_format.keep_with_next = True
        sec = self.doc.sections[0]
        sec.left_margin = sec.right_margin = Inches(0.9)
        sec.top_margin = Inches(0.8)
        sec.bottom_margin = Inches(0.75)
        fp = sec.footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _runs(fp, footer_text + "   |   page ", size=8.5, color=GREY)
        _field(fp, "PAGE")
        _runs(fp, " of ", size=8.5, color=GREY)
        _field(fp, "NUMPAGES")

    # -- text ----------------------------------------------------------
    def h(self, text: str, level: int = 1):
        return self.doc.add_heading(text, level=level)

    def p(self, text: str = "", size: float | None = None, bold: bool = False,
          italic: bool = False, color: RGBColor | None = None,
          align: str | None = None, after: float | None = None,
          before: float | None = None, line: float | None = None, font=None):
        par = self.doc.add_paragraph()
        _runs(par, text, size=size, bold=bold, italic=italic, color=color, font=font)
        if align == "center":
            par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif align == "right":
            par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        if after is not None:
            par.paragraph_format.space_after = Pt(after)
        if before is not None:
            par.paragraph_format.space_before = Pt(before)
        if line is not None:
            par.paragraph_format.line_spacing = line
        return par

    def bullets(self, items, size: float | None = None, numbered: bool = False):
        style = "List Number" if numbered else "List Bullet"
        for it in items:
            par = self.doc.add_paragraph(style=style)
            _runs(par, it, size=size)
            par.paragraph_format.space_after = Pt(2.5)

    def eq(self, text: str, note: str | None = None):
        """A displayed equation in a light box."""
        t = self.doc.add_table(rows=1, cols=1)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        c = t.cell(0, 0)
        _cell_borders(c, "C9D2DE", 6)      # schema order: tcBorders before shd
        _shade(c, "F3F5F8")
        par = c.paragraphs[0]
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _runs(par, text, size=11, font="Cambria Math")
        if note:
            q = c.add_paragraph()
            q.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _runs(q, note, size=8.5, italic=True, color=GREY)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(1)

    def callout(self, title: str, lines, fill: str = "EEF2F7", border: str = "1F3B5B",
                size: float = 10, bullets: bool = False):
        t = self.doc.add_table(rows=1, cols=1)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        c = t.cell(0, 0)
        _cell_borders(c, border, 10)       # schema order: tcBorders before shd
        _shade(c, fill)
        par = c.paragraphs[0]
        _runs(par, title, size=size + 0.5, bold=True, color=NAVY)
        for ln in lines:
            q = c.add_paragraph(style="List Bullet" if bullets else None)
            _runs(q, ln, size=size)
            q.paragraph_format.space_after = Pt(2)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(1)

    # -- tables --------------------------------------------------------
    def table(self, header, rows, widths=None, size: float = 8.8,
              caption: str | None = None, first_bold: bool = False,
              header_fill: str = "1F3B5B", zebra: bool = True,
              highlight_rows: tuple = ()):
        if caption:
            self.n_tab += 1
            cp = self.p(f"**Table {self.n_tab}.** {caption}", size=9, color=NAVY,
                        after=2, before=4)
            cp.paragraph_format.keep_with_next = True
        t = self.doc.add_table(rows=1, cols=len(header))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        hdr = t.rows[0]
        _repeat_header(hdr)
        for j, htxt in enumerate(header):
            c = hdr.cells[j]
            _shade(c, header_fill)
            c.paragraphs[0].paragraph_format.space_after = Pt(0)
            _runs(c.paragraphs[0], htxt, size=size, bold=True,
                  color=RGBColor(0xFF, 0xFF, 0xFF))
        for i, row in enumerate(rows):
            cells = t.add_row().cells
            for j, val in enumerate(row):
                c = cells[j]
                par = c.paragraphs[0]
                par.paragraph_format.space_after = Pt(0)
                par.paragraph_format.line_spacing = 1.05
                txt = str(val)
                parts = txt.split("\n")
                _runs(par, parts[0], size=size, bold=(first_bold and j == 0))
                for extra in parts[1:]:
                    q = c.add_paragraph()
                    q.paragraph_format.space_after = Pt(0)
                    _runs(q, extra, size=size, bold=(first_bold and j == 0))
                if i in highlight_rows:
                    _shade(c, "FFF4D6")
                elif zebra and i % 2 == 1:
                    _shade(c, "F4F6F9")
        if widths:
            # never wider than the text block of the current section
            sec = self.doc.sections[-1]
            usable = (sec.page_width - sec.left_margin - sec.right_margin) / 914400
            scale = min(1.0, usable / sum(widths))
            t.autofit = False
            for j, wd in enumerate(widths):
                t.columns[j].width = Inches(wd * scale)
                for row in t.rows:
                    row.cells[j].width = Inches(wd * scale)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)
        return t

    # -- figures -------------------------------------------------------
    def figure(self, path: Path, width_in: float, caption: str):
        self.n_fig += 1
        par = self.doc.add_paragraph()
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        par.add_run().add_picture(str(path), width=Inches(width_in))
        par.paragraph_format.keep_with_next = True
        cp = self.p(f"**Figure {self.n_fig}.** {caption}", size=8.8, color=GREY, after=8)
        return cp

    # -- layout --------------------------------------------------------
    def page_break(self):
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def landscape(self):
        sec = self.doc.add_section(WD_SECTION.NEW_PAGE)
        sec.orientation = WD_ORIENT.LANDSCAPE
        if sec.page_width < sec.page_height:
            sec.page_width, sec.page_height = sec.page_height, sec.page_width
        sec.left_margin = sec.right_margin = Inches(0.7)
        sec.top_margin = sec.bottom_margin = Inches(0.7)

    def portrait(self):
        sec = self.doc.add_section(WD_SECTION.NEW_PAGE)
        sec.orientation = WD_ORIENT.PORTRAIT
        if sec.page_width > sec.page_height:
            sec.page_width, sec.page_height = sec.page_height, sec.page_width
        sec.left_margin = sec.right_margin = Inches(0.9)
        sec.top_margin = Inches(0.8)
        sec.bottom_margin = Inches(0.75)

    def save(self, path: Path):
        self.doc.save(str(path))
