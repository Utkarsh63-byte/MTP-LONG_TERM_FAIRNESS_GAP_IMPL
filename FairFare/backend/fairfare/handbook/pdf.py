"""Render the handbook's document model to PDF with reportlab.

* Arial for text (reportlab's Vera if Arial is missing), Courier New for code,
  and Georgia for the rupee sign, which Arial lacks.
* Charts are reportlab vector drawings (:func:`.charts.to_drawing`).
* A table of contents with page numbers (two passes) and PDF bookmarks for
  every part, building block, rule and city.
* ``invariant=1``: building twice gives the same bytes.
"""
from __future__ import annotations

import re
from pathlib import Path

from .charts import font_files, to_drawing
from .model import Doc, block_text

NAVY = "#1F3B5B"
TEAL = "#2E7D6B"
GREEN = "#10B981"
GREY = "#5B6470"
RULE = "#C9D2DE"
STRIPE = "#F4F6F9"
PICKED = "#DCFCE7"
CODE_BG = "#F3F4F6"
FORMULA_BG = "#EEF4FB"
BOX = {"green": ("#ECFDF5", GREEN), "amber": ("#FFF7E6", "#D97706")}
SUPP = Path("/System/Library/Fonts/Supplemental")


# --------------------------------------------------------------------------
# fonts
# --------------------------------------------------------------------------
_FONTS: dict | None = None


def fonts() -> dict:
    """Register the fonts once; return the names to use."""
    global _FONTS
    if _FONTS is not None:
        return _FONTS
    from reportlab.lib.fonts import addMapping
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    def reg(name: str, path: Path) -> bool:
        try:
            pdfmetrics.registerFont(TTFont(name, str(path)))
            return True
        except Exception:                            # noqa: BLE001 - font may be missing
            return False

    reg_file, bold_file = font_files()
    body = {"HB-Body": reg_file, "HB-Bold": bold_file,
            "HB-Italic": SUPP / "Arial Italic.ttf", "HB-BoldItalic": SUPP / "Arial Bold Italic.ttf"}
    if not body["HB-Italic"].exists():
        import reportlab

        d = Path(reportlab.__file__).parent / "fonts"
        body["HB-Italic"], body["HB-BoldItalic"] = d / "VeraIt.ttf", d / "VeraBI.ttf"
    for n, f in body.items():
        reg(n, f)
    addMapping("HB-Body", 0, 0, "HB-Body")
    addMapping("HB-Body", 1, 0, "HB-Bold")
    addMapping("HB-Body", 0, 1, "HB-Italic")
    addMapping("HB-Body", 1, 1, "HB-BoldItalic")

    mono = "Courier"
    if reg("HB-Mono", SUPP / "Courier New.ttf") and reg("HB-MonoBold", SUPP / "Courier New Bold.ttf"):
        mono = "HB-Mono"
        addMapping("HB-Mono", 0, 0, "HB-Mono")
        addMapping("HB-Mono", 1, 0, "HB-MonoBold")
        addMapping("HB-Mono", 0, 1, "HB-Mono")
        addMapping("HB-Mono", 1, 1, "HB-MonoBold")

    rupee = None
    rf = {"HB-Rupee": SUPP / "Georgia.ttf", "HB-RupeeBold": SUPP / "Georgia Bold.ttf",
          "HB-RupeeItalic": SUPP / "Georgia Italic.ttf",
          "HB-RupeeBoldItalic": SUPP / "Georgia Bold Italic.ttf"}
    if all(reg(n, f) for n, f in rf.items()):
        rupee = "HB-Rupee"
        addMapping("HB-Rupee", 0, 0, "HB-Rupee")
        addMapping("HB-Rupee", 1, 0, "HB-RupeeBold")
        addMapping("HB-Rupee", 0, 1, "HB-RupeeItalic")
        addMapping("HB-Rupee", 1, 1, "HB-RupeeBoldItalic")
    _FONTS = {"body": "HB-Body", "bold": "HB-Bold", "italic": "HB-Italic", "mono": mono,
              "rupee": rupee}
    return _FONTS


def markup(text: str, F: dict) -> str:
    """Model markup (**bold**, `mono`) to reportlab paragraph markup."""
    t = str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"`(.+?)`", lambda m: f'<font name="{F["mono"]}">{m.group(1)}</font>', t)
    if F["rupee"]:
        t = t.replace("₹", f'<font name="{F["rupee"]}">₹</font>')
    else:
        t = t.replace("₹", "Rs ")
    return t


# --------------------------------------------------------------------------
# styles
# --------------------------------------------------------------------------
def styles(F: dict) -> dict:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle

    c = colors.HexColor
    B, BB, BI = F["body"], F["bold"], F["italic"]
    st = {
        "title": ParagraphStyle("title", fontName=BB, fontSize=30, leading=36,
                                textColor=c(NAVY), alignment=TA_LEFT, spaceAfter=10),
        "subtitle": ParagraphStyle("subtitle", fontName=B, fontSize=14, leading=19,
                                   textColor=c(NAVY), spaceAfter=10),
        "tagline": ParagraphStyle("tagline", fontName=BI, fontSize=13, leading=17,
                                  textColor=c(GREEN), spaceAfter=18),
        "h1": ParagraphStyle("h1", fontName=BB, fontSize=19, leading=24, textColor=c(NAVY),
                             spaceAfter=10),
        # headings are kept with the next block by build_pdf (one flat KeepTogether),
        # so the styles carry no keepWithNext of their own
        "h2": ParagraphStyle("h2", fontName=BB, fontSize=13.5, leading=17.5,
                             textColor=c(NAVY), spaceBefore=10, spaceAfter=6),
        "h3": ParagraphStyle("h3", fontName=BB, fontSize=10.8, leading=14, textColor=c(TEAL),
                             spaceBefore=8, spaceAfter=3),
        "body": ParagraphStyle("body", fontName=B, fontSize=9.6, leading=13.4, spaceAfter=5),
        "lead": ParagraphStyle("lead", fontName=B, fontSize=10.4, leading=14.5, spaceAfter=6),
        "note": ParagraphStyle("note", fontName=BI, fontSize=8.4, leading=11.2,
                               textColor=c(GREY), spaceAfter=5),
        "tag": ParagraphStyle("tag", fontName=B, fontSize=8.3, leading=11, textColor=c(TEAL),
                              spaceAfter=6),
        "bullet": ParagraphStyle("bullet", fontName=B, fontSize=9.6, leading=13.2,
                                 leftIndent=13, bulletIndent=3, spaceAfter=2.5),
        "caption": ParagraphStyle("caption", fontName=BB, fontSize=8.6, leading=11,
                                  textColor=c(NAVY), spaceBefore=4, spaceAfter=3),
        "code": ParagraphStyle("code", fontName=F["mono"], fontSize=8.0, leading=10.4),
        "q": ParagraphStyle("q", fontName=BB, fontSize=9.8, leading=13, textColor=c(NAVY),
                            spaceBefore=5, spaceAfter=1),
        "boxtitle": ParagraphStyle("boxtitle", fontName=BB, fontSize=9.4, leading=12.5),
        "boxitem": ParagraphStyle("boxitem", fontName=B, fontSize=9.0, leading=12.2,
                                  leftIndent=10, bulletIndent=0),
        "fact_k": ParagraphStyle("fact_k", fontName=BB, fontSize=10, leading=13,
                                 textColor=c(NAVY)),
        "fact_v": ParagraphStyle("fact_v", fontName=B, fontSize=10, leading=13),
        "toc0": ParagraphStyle("toc0", fontName=BB, fontSize=10.2, leading=13,
                               textColor=c(NAVY), spaceBefore=4),
        "toc1": ParagraphStyle("toc1", fontName=B, fontSize=9.0, leading=11.0,
                               leftIndent=16),
    }
    for small, size, lead in (("", 7.9, 9.8), ("s", 7.3, 9.0)):
        for al, enum in (("l", TA_LEFT), ("r", TA_RIGHT), ("c", TA_CENTER)):
            st[f"cell{small}{al}"] = ParagraphStyle(f"cell{small}{al}", fontName=B,
                                                    fontSize=size, leading=lead, alignment=enum)
            st[f"head{small}{al}"] = ParagraphStyle(f"head{small}{al}", fontName=BB,
                                                    fontSize=size, leading=lead, alignment=enum,
                                                    textColor=colors.white)
    return st


# --------------------------------------------------------------------------
# the document template
# --------------------------------------------------------------------------
def _template_class():
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm
    from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate

    class HandbookTemplate(BaseDocTemplate):
        def __init__(self, filename, title: str, F: dict, **kw):
            super().__init__(filename, pagesize=A4, leftMargin=2.0 * cm, rightMargin=2.0 * cm,
                             topMargin=2.2 * cm, bottomMargin=2.0 * cm, title=title,
                             author="FairFare", subject="Revision handbook of the dispatch rules",
                             creator="fairfare.handbook", invariant=1, **kw)
            self.F = F
            self.hb_title = title
            self.section = ""
            self.outline: list[str] = []
            W, H = A4
            cover = Frame(2.4 * cm, 2.0 * cm, W - 4.8 * cm, H - 4.0 * cm, id="cover")
            body = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id="body")
            self.addPageTemplates([
                PageTemplate(id="cover", frames=[cover], onPage=self._cover_page),
                PageTemplate(id="body", frames=[body], onPageEnd=self._body_page),
            ])

        # -- decoration ---------------------------------------------------
        def _cover_page(self, canv, doc):
            W, H = A4
            canv.saveState()
            canv.setFillColor(colors.HexColor(NAVY))
            canv.rect(0, H - 1.6 * cm, W, 1.6 * cm, stroke=0, fill=1)
            canv.setFillColor(colors.HexColor(GREEN))
            canv.rect(0, H - 1.9 * cm, W, 0.3 * cm, stroke=0, fill=1)
            canv.restoreState()

        def _body_page(self, canv, doc):
            W, H = A4
            canv.saveState()
            canv.setStrokeColor(colors.HexColor(RULE))
            canv.setLineWidth(0.5)
            canv.line(self.leftMargin, H - 1.55 * cm, W - self.rightMargin, H - 1.55 * cm)
            canv.setFont(self.F["body"], 7.8)
            canv.setFillColor(colors.HexColor(GREY))
            canv.drawRightString(W - self.rightMargin, H - 1.35 * cm, self.section)
            canv.drawString(self.leftMargin, 1.2 * cm, self.hb_title)
            canv.drawRightString(W - self.rightMargin, 1.2 * cm, f"page {doc.page}")
            canv.restoreState()

        # -- bookmarks, contents, running header ---------------------------
        def beforeDocument(self):
            self.section = ""
            self.outline = []

        def afterFlowable(self, flowable):
            info = getattr(flowable, "_hb", None)
            if not info:
                return
            level, text, key, in_toc = info
            if level == 0:
                self.section = text
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(text, key, level=level, closed=level > 0)
            self.outline.append(text)
            if in_toc:
                self.notify("TOCEntry", (level, text, self.page, key))

    return HandbookTemplate


# --------------------------------------------------------------------------
# blocks -> flowables
# --------------------------------------------------------------------------
def _table(b: dict, st: dict, F: dict, width: float):
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Table, TableStyle

    sm = "s" if b.get("small") else ""
    al = b["align"]
    head = [Paragraph(markup(h, F), st[f"head{sm}{al[i] if i < len(al) else 'l'}"])
            for i, h in enumerate(b["header"])]
    body = [[Paragraph(markup(c, F), st[f"cell{sm}{al[i] if i < len(al) else 'l'}"])
             for i, c in enumerate(r)] for r in b["rows"]]
    t = Table([head] + body, colWidths=[w * width for w in b["widths"]], repeatRows=1,
              hAlign="LEFT")
    style = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(NAVY)),
             ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor(RULE)),
             ("TOPPADDING", (0, 0), (-1, -1), 2.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2),
             ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
    for i in range(2, len(body) + 1, 2):
        style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor(STRIPE)))
    for i in b.get("highlight", []):
        style.append(("BACKGROUND", (0, i + 1), (-1, i + 1), colors.HexColor(PICKED)))
    t.setStyle(TableStyle(style))
    return t


def _mono_block(b: dict, st: dict, F: dict, width: float, bg: str):
    from reportlab.lib import colors
    from reportlab.platypus import Table, TableStyle, XPreformatted

    text = "\n".join(markup(x, F).replace("**", "") for x in b["lines"])
    t = Table([[XPreformatted(text, st["code"])]], colWidths=[width], hAlign="LEFT")
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(bg)),
                           ("LINEBEFORE", (0, 0), (0, -1), 2,
                            colors.HexColor(TEAL if bg == FORMULA_BG else RULE)),
                           ("TOPPADDING", (0, 0), (-1, -1), 4),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                           ("LEFTPADDING", (0, 0), (-1, -1), 7)]))
    return t


def _box(b: dict, st: dict, F: dict, width: float):
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Table, TableStyle

    bg, edge = BOX.get(b.get("tone", "green"), BOX["green"])
    cells = [[Paragraph(markup(b["title"], F), st["boxtitle"])]]
    cells += [[Paragraph(markup(x, F), st["boxitem"], bulletText="•")] for x in b["items"]]
    t = Table(cells, colWidths=[width], hAlign="LEFT")
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(bg)),
                           ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor(edge)),
                           ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                           ("LEFTPADDING", (0, 0), (-1, -1), 8),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 8)]))
    return t


def _cover(b: dict, st: dict, F: dict, width: float) -> list:
    from reportlab.lib import colors
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

    out = [Spacer(1, 4.2 * cm), Paragraph(markup(b["title"], F), st["title"]),
           Paragraph(markup(b["subtitle"], F), st["subtitle"]),
           Paragraph(markup(b["tagline"], F), st["tagline"])]
    rows = [[Paragraph(markup(k, F), st["fact_k"]), Paragraph(markup(v, F), st["fact_v"])]
            for k, v in b["facts"]]
    t = Table(rows, colWidths=[4.2 * cm, width - 4.2 * cm], hAlign="LEFT")
    t.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, 0), 1.2, colors.HexColor(GREEN)),
                           ("LINEBELOW", (0, -1), (-1, -1), 1.2, colors.HexColor(GREEN)),
                           ("TOPPADDING", (0, 0), (-1, -1), 5),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    out += [t, Spacer(1, 0.8 * cm)]
    out += [Paragraph(markup(x, F), st["lead"]) for x in b["lines"]]
    return out


def build_pdf(doc: Doc, path) -> dict:
    """Write the PDF; return pages, bookmark titles and the text rendered."""
    from reportlab.lib.units import cm
    from reportlab.platypus import (CondPageBreak, KeepTogether, NextPageTemplate, PageBreak,
                                    Paragraph, Spacer)
    from reportlab.platypus.tableofcontents import TableOfContents

    F = fonts()
    st = styles(F)
    path = Path(path)
    T = _template_class()(str(path), doc.meta.get("title", "Handbook"), F)
    width = T.width
    story: list = []
    rendered: list[str] = []
    n_key = [0]

    def mark(par, level: int, text: str, in_toc: bool):
        n_key[0] += 1
        par._hb = (level, text, f"hb{n_key[0]}", in_toc)
        return par

    def said(b):
        t = block_text(b)
        if t:
            rendered.append(t)

    toc_skip = {"how", "contents"}
    # Headings wait in `pending` and are glued to the next block in ONE flat
    # KeepTogether: nesting KeepTogether (a keepWithNext heading followed by a
    # kept table) lets reportlab strand the heading at the bottom of a page.
    pending: list = []

    def emit(parts: list, keep: bool) -> None:
        group = pending + parts
        pending.clear()
        if keep or len(group) > len(parts):
            story.append(KeepTogether(group))
        else:
            story.extend(group)

    for b in doc.blocks:
        k = b["kind"]
        if k == "cover":
            story += _cover(b, st, F, width)
            story.append(NextPageTemplate("body"))
            said(b)
        elif k == "toc":
            from reportlab.platypus import TableStyle

            toc = TableOfContents()
            toc.levelStyles = [st["toc0"], st["toc1"]]
            toc.dotsMinLevel = 0
            toc.tableStyle = TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                         ("TOPPADDING", (0, 0), (-1, -1), 0.6),
                                         ("BOTTOMPADDING", (0, 0), (-1, -1), 0.6),
                                         ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                         ("RIGHTPADDING", (0, 0), (-1, -1), 0)])
            emit([toc], False)
        elif k == "pagebreak":
            emit([PageBreak()], False)
        elif k == "h1":
            emit([], False)
            story.append(PageBreak())
            pending.append(mark(Paragraph(markup(b["text"], F), st["h1"]), 0, b["text"],
                                b.get("anchor") not in toc_skip))
            said(b)
        elif k == "h2":
            emit([], False)
            story.append(PageBreak() if b.get("new_page") else CondPageBreak(3.2 * cm))
            par = Paragraph(markup(b["text"], F), st["h2"])
            pending.append(mark(par, 1, b["text"], True) if b.get("toc") else par)
            said(b)
        elif k == "h3":
            pending.append(Paragraph(markup(b["text"], F), st["h3"]))
            said(b)
        elif k == "p":
            emit([Paragraph(markup(b["text"], F), st.get(b.get("style", "body"), st["body"]))],
                 False)
            said(b)
        elif k in ("bullets", "numbered"):
            items = [Paragraph(markup(x, F), st["bullet"],
                               bulletText="•" if k == "bullets" else f"{i}.")
                     for i, x in enumerate(b["items"], 1)]
            emit(items + [Spacer(1, 3)], False)
            said(b)
        elif k in ("code", "formula"):
            parts = []
            if b.get("title"):
                parts.append(Paragraph(markup(b["title"], F), st["caption"]))
            parts.append(_mono_block(b, st, F, width, CODE_BG if k == "code" else FORMULA_BG))
            parts.append(Spacer(1, 5))
            emit(parts, True)
            said(b)
        elif k == "table":
            parts = []
            if b.get("caption"):
                parts.append(Paragraph(markup(b["caption"], F), st["caption"]))
            parts.append(_table(b, st, F, width))
            if b.get("note"):
                parts.append(Spacer(1, 2))
                parts.append(Paragraph(markup(b["note"], F), st["note"]))
            parts.append(Spacer(1, 6))
            emit(parts, len(b["rows"]) <= 14)
            said(b)
        elif k == "chart":
            parts = [to_drawing(b["chart"], width, F["body"], F["bold"])]
            if b.get("caption"):
                parts.append(Paragraph(markup(b["caption"], F), st["note"]))
            parts.append(Spacer(1, 8))
            emit(parts, True)
            said(b)
        elif k == "box":
            emit([_box(b, st, F, width), Spacer(1, 7)], True)
            said(b)
        elif k == "qa":
            emit([Paragraph(markup(b["q"], F), st["q"]),
                  Paragraph(markup(b["a"], F), st["body"])], True)
            said(b)
        else:
            raise ValueError(f"handbook PDF: unknown block kind '{k}'")
    emit([], False)
    T.multiBuild(story)
    return {"path": path, "pages": int(T.page), "outline": list(T.outline),
            "rendered_text": "\n".join(rendered)}
