"""Render the handbook's document model to DOCX with python-docx.

Headings use Word's built-in Heading 1-3 styles (so the Navigation pane works),
tables keep a repeated header row, formulas and pseudo-code are shaded
monospace paragraphs, and charts are PNGs drawn with Pillow
(:func:`.charts.to_png`) from the same specs as the PDF's vector charts.
"""
from __future__ import annotations

import io
import re
from datetime import datetime
from pathlib import Path

from .charts import to_png
from .model import Doc

BODY_FONT = "Arial"           # on every Mac and Windows machine, and the PDF's font
MONO_FONT = "Courier New"
NAVY = "1F3B5B"
TEAL = "2E7D6B"
GREEN = "10B981"
GREY = "5B6470"
RULE = "C9D2DE"
STRIPE = "F4F6F9"
PICKED = "DCFCE7"
CODE_BG = "F3F4F6"
FORMULA_BG = "EEF4FB"
BOX = {"green": ("ECFDF5", GREEN), "amber": ("FFF7E6", "D97706")}
TEXT_WIDTH_CM = 17.0
_TOKEN = re.compile(r"(\*\*.+?\*\*|`.+?`)")


# --------------------------------------------------------------------------
# low-level helpers
# --------------------------------------------------------------------------
def _rgb(hex6: str):
    from docx.shared import RGBColor

    return RGBColor.from_string(hex6)


def _set_fonts(rpr, name: str) -> None:
    """Name the font for every script and drop theme fonts, which Word prefers."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.insert(0, fonts)
    for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if fonts.get(qn(attr)) is not None:
            del fonts.attrib[qn(attr)]
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        fonts.set(qn(attr), name)


def _font(run, name: str) -> None:
    run.font.name = name
    _set_fonts(run._element.get_or_add_rPr(), name)


def _style_font(style, name: str) -> None:
    style.font.name = name
    _set_fonts(style.element.get_or_add_rPr(), name)


def _runs(par, text: str, size: float | None = None, bold: bool = False,
          italic: bool = False, color: str | None = None) -> None:
    """Add `text` to `par`, turning **bold** and `mono` marks into runs."""
    from docx.shared import Pt

    for part in _TOKEN.split(str(text)):
        if not part:
            continue
        b, mono, t = bold, False, part
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            b, t = True, part[2:-2]
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            mono, t = True, part[1:-1]
        r = par.add_run(t)
        if b:                       # leave unset otherwise, so heading styles stay bold
            r.bold = True
        if italic:
            r.italic = True
        if size:
            r.font.size = Pt(size)
        if color:
            r.font.color.rgb = _rgb(color)
        if mono:
            _font(r, MONO_FONT)


def _shade_cell(cell, fill: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tcPr = cell._element.get_or_add_tcPr()
    for old in tcPr.findall(qn("w:shd")):
        tcPr.remove(old)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tcPr.append(shd)


def _cell_borders(cell, color: str, size: int = 6) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tcPr = cell._element.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for edge in ("top", "left", "bottom", "right"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(size))
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), color)
        borders.append(el)
    tcPr.append(borders)


def _shade_par(par, fill: str, edge: str | None = None) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    pPr = par._element.get_or_add_pPr()
    if edge:
        bdr = OxmlElement("w:pBdr")
        left = OxmlElement("w:left")
        left.set(qn("w:val"), "single")
        left.set(qn("w:sz"), "18")
        left.set(qn("w:space"), "6")
        left.set(qn("w:color"), edge)
        bdr.append(left)
        pPr.append(bdr)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    pPr.append(shd)


def _widths(table, widths) -> None:
    """Column widths in the grid (what most viewers use) and on every cell (Word)."""
    for col, w in zip(table.columns, widths):
        col.width = w
    for row in table.rows:
        for cell, w in zip(row.cells, widths):
            cell.width = w


def _repeat_header(row) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    trPr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    trPr.append(el)


def _cant_split(row) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    trPr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:cantSplit")
    el.set(qn("w:val"), "true")
    trPr.append(el)


def _field(par, instr: str, size: float, color: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    def run(el=None, text=None):
        r = par.add_run(text or "")
        r.font.size = Pt(size)
        r.font.color.rgb = _rgb(color)
        if el is not None:
            r._r.append(el)
        return r

    def fld(kind):
        el = OxmlElement("w:fldChar")
        el.set(qn("w:fldCharType"), kind)
        return el

    instr_el = OxmlElement("w:instrText")
    instr_el.set(qn("xml:space"), "preserve")
    instr_el.text = f" {instr} "
    run(fld("begin"))
    run(instr_el)
    run(fld("separate"))
    run(text="1")                    # placeholder result, formatted like the footer
    run(fld("end"))


# --------------------------------------------------------------------------
# the writer
# --------------------------------------------------------------------------
class _Writer:
    def __init__(self, title: str, created: datetime | None):
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Cm, Pt

        self.d = Document()
        self.n_pictures = 0
        d = self.d
        normal = d.styles["Normal"]
        _style_font(normal, BODY_FONT)
        normal.font.size = Pt(9.5)
        normal.paragraph_format.space_after = Pt(3)
        normal.paragraph_format.line_spacing = 1.05
        for lvl, size, color, before in ((1, 18, NAVY, 0), (2, 13.5, NAVY, 8), (3, 10.5, TEAL, 6)):
            hs = d.styles[f"Heading {lvl}"]
            _style_font(hs, BODY_FONT)
            hs.font.size = Pt(size)
            hs.font.bold = True
            hs.font.italic = False
            hs.font.color.rgb = _rgb(color)
            hs.paragraph_format.space_before = Pt(before)
            hs.paragraph_format.space_after = Pt(3 if lvl == 3 else 5)
            hs.paragraph_format.keep_with_next = True
        _style_font(d.styles["List Bullet"], BODY_FONT)
        sec = d.sections[0]
        sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
        sec.left_margin = sec.right_margin = Cm(2.0)
        sec.top_margin, sec.bottom_margin = Cm(2.0), Cm(1.8)
        fp = sec.footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _runs(fp, f"{title}   |   page ", size=8, color=GREY)
        _field(fp, "PAGE", 8, GREY)
        cp = d.core_properties
        cp.title = title
        cp.author = "FairFare"
        cp.subject = "Revision handbook of the dispatch rules"
        cp.comments = "Generated by fairfare.handbook; every number is computed."
        if created is not None:
            cp.created = cp.modified = created
            cp.last_printed = created
        cp.revision = 1

    # -- text ----------------------------------------------------------------
    def par(self, text: str = "", size: float | None = None, bold: bool = False,
            italic: bool = False, color: str | None = None, after: float | None = None,
            before: float | None = None, keep: bool = False, style: str | None = None):
        from docx.shared import Pt

        p = self.d.add_paragraph(style=style) if style else self.d.add_paragraph()
        if text:
            _runs(p, text, size=size, bold=bold, italic=italic, color=color)
        pf = p.paragraph_format
        if after is not None:
            pf.space_after = Pt(after)
        if before is not None:
            pf.space_before = Pt(before)
        if keep:
            pf.keep_with_next = True
        return p

    def heading(self, text: str, level: int, new_page: bool = False):
        h = self.d.add_heading(level=level)
        _runs(h, text)
        if new_page:
            h.paragraph_format.page_break_before = True
        return h

    # -- blocks -----------------------------------------------------------------
    def cover(self, b: dict) -> None:
        from docx.shared import Cm, Pt

        self.par("", after=0).paragraph_format.space_before = Pt(110)
        self.par(b["title"], size=28, bold=True, color=NAVY, after=8)
        self.par(b["subtitle"], size=14, color=NAVY, after=8)
        self.par(b["tagline"], size=13, italic=True, color=GREEN, after=18)
        t = self.d.add_table(rows=len(b["facts"]), cols=2)
        t.autofit = False
        _widths(t, [Cm(4.2), Cm(TEXT_WIDTH_CM - 4.2)])
        for i, (k, v) in enumerate(b["facts"]):
            c0, c1 = t.rows[i].cells
            _runs(c0.paragraphs[0], k, size=10.5, bold=True, color=NAVY)
            _runs(c1.paragraphs[0], v, size=10.5)
        self.par("", after=10)
        for x in b["lines"]:
            self.par(x, size=10.5, after=6)

    def toc(self, entries: list[tuple[int, str]]) -> None:
        from docx.shared import Cm

        for level, text in entries:
            p = self.par(text, size=10.5 if level == 0 else 9.5, bold=level == 0,
                         color=NAVY if level == 0 else None, after=1,
                         before=6 if level == 0 else 0)
            if level:
                p.paragraph_format.left_indent = Cm(0.6)

    def bullets(self, items: list[str], numbered: bool) -> None:
        from docx.shared import Cm, Pt

        for i, x in enumerate(items, 1):
            if numbered:
                p = self.d.add_paragraph()
                p.paragraph_format.left_indent = Cm(0.7)
                p.paragraph_format.first_line_indent = Cm(-0.5)
                _runs(p, f"{i}.\u00a0 ", bold=True)
                _runs(p, x)
            else:
                p = self.d.add_paragraph(style="List Bullet")
                _runs(p, x)
            p.paragraph_format.space_after = Pt(2)

    def mono(self, lines: list[str], fill: str, edge: str, title: str | None) -> None:
        from docx.shared import Pt

        if title:
            self.par(title, size=8.5, bold=True, color=NAVY, keep=True, after=2)
        p = self.d.add_paragraph()
        for i, line in enumerate(lines):
            r = p.add_run(line)
            _font(r, MONO_FONT)
            r.font.size = Pt(8.2)
            if i < len(lines) - 1:
                r.add_break()
        pf = p.paragraph_format
        pf.space_before, pf.space_after = Pt(2), Pt(7)
        pf.line_spacing = 1.0
        _shade_par(p, fill, edge)

    def table(self, b: dict) -> None:
        from docx.enum.table import WD_TABLE_ALIGNMENT
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Cm, Pt

        if b.get("caption"):
            self.par(b["caption"], size=8.5, bold=True, color=NAVY, keep=True, after=2,
                     before=4)
        size = 7.5 if b.get("small") else 8.2
        n = len(b["header"])
        t = self.d.add_table(rows=1 + len(b["rows"]), cols=n)
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.LEFT
        t.autofit = False
        _widths(t, [Cm(w * TEXT_WIDTH_CM) for w in b["widths"]])
        aligns = {"l": WD_ALIGN_PARAGRAPH.LEFT, "r": WD_ALIGN_PARAGRAPH.RIGHT,
                  "c": WD_ALIGN_PARAGRAPH.CENTER}
        hl = set(b.get("highlight", []))
        for ri, row in enumerate([b["header"]] + list(b["rows"])):
            tr = t.rows[ri]
            _cant_split(tr)
            if ri == 0:
                _repeat_header(tr)
            for ci, text in enumerate(row):
                cell = tr.cells[ci]
                p = cell.paragraphs[0]
                p.alignment = aligns.get(b["align"][ci] if ci < len(b["align"]) else "l")
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.0
                if ri == 0:
                    _runs(p, text, size=size, bold=True, color="FFFFFF")
                    _shade_cell(cell, NAVY)
                else:
                    _runs(p, text, size=size)
                    if ri - 1 in hl:
                        _shade_cell(cell, PICKED)
                    elif ri % 2 == 0:
                        _shade_cell(cell, STRIPE)
        if b.get("note"):
            self.par(b["note"], size=8, italic=True, color=GREY, before=2, after=6)
        else:
            self.spacer(6)

    def spacer(self, height_pt: float) -> None:
        """A thin empty paragraph, so a table never runs into the next block."""
        from docx.enum.text import WD_LINE_SPACING
        from docx.shared import Pt

        p = self.d.add_paragraph()
        pf = p.paragraph_format
        pf.space_before = pf.space_after = Pt(0)
        pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        pf.line_spacing = Pt(height_pt)

    def chart(self, b: dict) -> None:
        from docx.shared import Cm

        png = to_png(b["chart"], width=470.0, scale=3.0)
        self.d.add_picture(io.BytesIO(png), width=Cm(16.6))
        self.n_pictures += 1
        if b.get("caption"):
            self.par(b["caption"], size=8, italic=True, color=GREY, after=6)

    def box(self, b: dict) -> None:
        from docx.shared import Cm, Pt

        fill, edge = BOX.get(b.get("tone", "green"), BOX["green"])
        t = self.d.add_table(rows=1, cols=1)
        t.autofit = False
        _widths(t, [Cm(TEXT_WIDTH_CM)])
        cell = t.rows[0].cells[0]
        _shade_cell(cell, fill)
        _cell_borders(cell, edge, 8)
        p = cell.paragraphs[0]
        _runs(p, b["title"], size=9.5, bold=True)
        p.paragraph_format.space_after = Pt(2)
        for x in b["items"]:
            q = cell.add_paragraph()
            q.paragraph_format.left_indent = Cm(0.4)
            q.paragraph_format.first_line_indent = Cm(-0.3)
            q.paragraph_format.space_after = Pt(1)
            _runs(q, "•\u00a0", size=9)
            _runs(q, x, size=9)
        self.spacer(8)

    def qa(self, b: dict) -> None:
        self.par(b["q"], size=10, bold=True, color=NAVY, keep=True, before=5, after=1)
        self.par(b["a"], after=3)

    def page_break(self) -> None:
        from docx.enum.text import WD_BREAK

        self.d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def build_docx(doc: Doc, path) -> dict:
    """Write the DOCX; return the path and what was written."""
    path = Path(path)
    created = None
    stamp = doc.meta.get("created")
    if stamp:
        try:
            created = datetime.fromisoformat(stamp)
        except ValueError:
            created = None
    W = _Writer(doc.meta.get("title", "Handbook"), created)
    counts: dict = {}
    for b in doc.blocks:
        k = b["kind"]
        counts[k] = counts.get(k, 0) + 1
        if k == "cover":
            W.cover(b)
        elif k == "toc":
            W.toc(doc.toc_entries())
        elif k == "pagebreak":
            W.page_break()
        elif k == "h1":
            W.heading(b["text"], 1, new_page=True)
        elif k == "h2":
            W.heading(b["text"], 2, new_page=bool(b.get("new_page")))
        elif k == "h3":
            W.heading(b["text"], 3)
        elif k == "p":
            style = b.get("style", "body")
            if style == "note":
                W.par(b["text"], size=8.5, italic=True, color=GREY)
            elif style == "tag":
                W.par(b["text"], size=8.5, color=TEAL, after=6)
            elif style == "lead":
                W.par(b["text"], size=10.5)
            else:
                W.par(b["text"])
        elif k in ("bullets", "numbered"):
            W.bullets(b["items"], numbered=(k == "numbered"))
        elif k == "code":
            W.mono(b["lines"], CODE_BG, RULE, b.get("title"))
        elif k == "formula":
            W.mono(b["lines"], FORMULA_BG, TEAL, b.get("title"))
        elif k == "table":
            W.table(b)
        elif k == "chart":
            W.chart(b)
        elif k == "box":
            W.box(b)
        elif k == "qa":
            W.qa(b)
        else:
            raise ValueError(f"handbook DOCX: unknown block kind '{k}'")
    W.d.save(str(path))
    return {"path": path, "blocks": counts, "pictures": W.n_pictures,
            "tables": len(W.d.tables)}
