"""Horizontal bar charts, drawn from one spec by two renderers.

matplotlib is not available and reportlab's PNG renderer does not work here,
so a chart is laid out once as simple primitives (rectangles, lines, text) in
points, with the origin at the top left, and then drawn

* as reportlab vector graphics for the PDF (:func:`to_drawing`), and
* as a PNG with Pillow for the DOCX (:func:`to_png`).

Both renderers measure text with the same TrueType font file, so the two
charts look the same.
"""
from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from pathlib import Path

FONT_DIRS = [Path("/System/Library/Fonts/Supplemental"), Path("/Library/Fonts"),
             Path("/usr/share/fonts/truetype/msttcorefonts"),
             Path("/usr/share/fonts/truetype/dejavu")]
SANS = ["Arial.ttf", "DejaVuSans.ttf"]
SANS_BOLD = ["Arial Bold.ttf", "DejaVuSans-Bold.ttf"]

INK = "#1F2937"
GREY = "#6B7280"
GRID = "#E5E7EB"
REF = "#DC2626"


@dataclass
class BarChart:
    """One horizontal bar per label; values must be finite."""

    title: str
    labels: list[str]
    values: list[float]
    texts: list[str]                     # printed at the end of each bar
    colors: list[str]                    # '#RRGGBB' per bar
    ref: float | None = None             # dashed reference line (e.g. 1.0)
    ref_label: str = ""
    note: str = ""                       # small line under the title (units)
    legend: list[tuple[str, str]] = field(default_factory=list)   # (label, colour)

    def plain(self) -> str:
        parts = [self.title, self.note]
        if self.legend:
            parts.append("Legend: " + ", ".join(lab for lab, _ in self.legend))
        if self.ref is not None and self.ref_label:
            parts.append(self.ref_label)
        return "\n".join(p for p in parts if p)


# --------------------------------------------------------------------------
# fonts
# --------------------------------------------------------------------------
def _find(names: list[str]) -> Path | None:
    for d in FONT_DIRS:
        for n in names:
            if (d / n).exists():
                return d / n
    return None


def font_files() -> tuple[Path, Path]:
    """(regular, bold) TrueType files: Arial if present, else reportlab's Vera."""
    reg, bold = _find(SANS), _find(SANS_BOLD)
    if reg is None or bold is None:
        import reportlab

        d = Path(reportlab.__file__).parent / "fonts"
        reg, bold = d / "Vera.ttf", d / "VeraBd.ttf"
    return reg, bold


# --------------------------------------------------------------------------
# layout (points, origin top left, y down)
# --------------------------------------------------------------------------
def nice_step(span: float, n: int = 4) -> float:
    if span <= 0:
        return 1.0
    raw = span / n
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def _tick_text(v: float, step: float) -> str:
    """Tick label with just enough decimals for the step (0.25 -> 2, 2.5 -> 1)."""
    d = 0
    while d < 6 and abs(round(step * 10 ** d) - step * 10 ** d) > 1e-9:
        d += 1
    return f"{v:,.{d}f}"


def layout(spec: BarChart, width: float, measure, row_h: float = 15.0) -> tuple[float, list]:
    """Primitives for the chart, and its height. `measure(text, size, bold)`."""
    prims: list[tuple] = []
    pad = 6.0
    y = 11.0
    prims.append(("text", 0.0, y, spec.title, 9.5, INK, "start", True))
    if spec.note:
        y += 12.0
        prims.append(("text", 0.0, y, spec.note, 7.5, GREY, "start", False))
    if spec.legend:
        y += 13.0
        x = 0.0
        for lab, col in spec.legend:
            prims.append(("rect", x, y - 7.0, 8.0, 8.0, col))
            prims.append(("text", x + 11.0, y, lab, 7.5, INK, "start", False))
            x += 11.0 + measure(lab, 7.5, False) + 14.0
    top = y + 12.0
    if spec.ref is not None and spec.ref_label:
        top += 10.0

    label_w = min(max(measure(t, 7.5, False) for t in spec.labels) + pad, width * 0.42)
    text_w = max(measure(t, 7.0, False) for t in spec.texts) + pad
    x0, x1 = label_w + pad, width - text_w - 2.0
    vals = [float(v) for v in spec.values]
    lo = min(0.0, min(vals))
    hi = max(max(vals), spec.ref if spec.ref is not None else -math.inf, 0.0)
    if hi <= lo:
        hi = lo + 1.0
    step = nice_step(hi - lo)
    hi_t = math.ceil(hi / step - 1e-9) * step
    lo_t = math.floor(lo / step + 1e-9) * step if lo < 0 else 0.0

    def X(v: float) -> float:
        return x0 + (v - lo_t) / (hi_t - lo_t) * (x1 - x0)

    n = len(vals)
    bars_top, bars_bot = top, top + n * row_h
    # grid and tick labels
    t = lo_t
    while t <= hi_t + step * 1e-6:
        xt = X(t)
        prims.append(("line", xt, bars_top - 2.0, xt, bars_bot + 2.0, GRID, 0.6, None))
        prims.append(("text", xt, bars_bot + 11.0, _tick_text(t, step), 6.8, GREY,
                      "middle", False))
        t += step
    # bars
    for i, (lab, v, txt, col) in enumerate(zip(spec.labels, vals, spec.texts, spec.colors)):
        cy = bars_top + i * row_h + row_h / 2.0
        prims.append(("text", label_w, cy + 2.6, lab, 7.5, INK, "end", False))
        xa, xb = sorted((X(0.0), X(v)))
        prims.append(("rect", xa, cy - row_h * 0.34, max(xb - xa, 0.8), row_h * 0.68, col))
        if v >= 0:
            xt = xb + 3.0
            if spec.ref is not None:              # keep the label clear of the dashed line
                xr, tw = X(spec.ref), measure(txt, 7.0, False)
                if xt - 2.0 <= xr <= xt + tw + 2.0:
                    xt = xr + 3.0
            prims.append(("text", xt, cy + 2.5, txt, 7.0, INK, "start", False))
        else:
            prims.append(("text", xa - 3.0, cy + 2.5, txt, 7.0, INK, "end", False))
    # axis at zero
    prims.append(("line", X(0.0), bars_top - 2.0, X(0.0), bars_bot + 2.0, GREY, 0.8, None))
    if spec.ref is not None:
        xr = X(spec.ref)
        prims.append(("line", xr, bars_top - 6.0, xr, bars_bot + 2.0, REF, 1.0, (3, 2)))
        if spec.ref_label:
            prims.append(("text", xr, bars_top - 8.0, spec.ref_label, 7.0, REF, "middle", False))
    height = bars_bot + 16.0
    return height, prims


# --------------------------------------------------------------------------
# reportlab (vector, for the PDF)
# --------------------------------------------------------------------------
def to_drawing(spec: BarChart, width: float, font: str, font_bold: str):
    """A reportlab Drawing `width` points wide. Fonts must be registered."""
    from reportlab.graphics.shapes import Drawing, Line, Rect, String
    from reportlab.lib import colors
    from reportlab.pdfbase.pdfmetrics import stringWidth

    def measure(text, size, bold):
        return stringWidth(text, font_bold if bold else font, size)

    height, prims = layout(spec, width, measure)
    d = Drawing(width, height)
    for p in prims:
        if p[0] == "rect":
            _, x, y, w, h, col = p
            d.add(Rect(x, height - y - h, w, h, fillColor=colors.HexColor(col),
                       strokeColor=None, strokeWidth=0))
        elif p[0] == "line":
            _, xa, ya, xb, yb, col, lw, dash = p
            ln = Line(xa, height - ya, xb, height - yb, strokeColor=colors.HexColor(col),
                      strokeWidth=lw)
            if dash:
                ln.strokeDashArray = list(dash)
            d.add(ln)
        else:
            _, x, y, s, size, col, anchor, bold = p
            d.add(String(x, height - y, s, fontName=font_bold if bold else font,
                         fontSize=size, fillColor=colors.HexColor(col), textAnchor=anchor))
    return d


# --------------------------------------------------------------------------
# Pillow (PNG, for the DOCX)
# --------------------------------------------------------------------------
def _rgb(col: str) -> tuple[int, int, int]:
    col = col.lstrip("#")
    return int(col[0:2], 16), int(col[2:4], 16), int(col[4:6], 16)


def to_png(spec: BarChart, width: float = 470.0, scale: float = 3.0) -> bytes:
    """PNG bytes of the chart, `width` points wide, drawn at `scale` px per point."""
    from PIL import Image, ImageDraw, ImageFont

    reg, bold = font_files()
    cache: dict = {}

    def font(size, b):
        key = (round(size * scale), b)
        if key not in cache:
            try:
                cache[key] = ImageFont.truetype(str(bold if b else reg), key[0])
            except OSError:
                cache[key] = ImageFont.load_default(size=key[0])
        return cache[key]

    def measure(text, size, b):
        return font(size, b).getlength(text) / scale

    height, prims = layout(spec, width, measure)
    W, H = int(math.ceil(width * scale)), int(math.ceil(height * scale))
    img = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(img)
    s = scale
    for p in prims:
        if p[0] == "rect":
            _, x, y, w, h, col = p
            dr.rectangle([x * s, y * s, (x + w) * s, (y + h) * s], fill=_rgb(col))
        elif p[0] == "line":
            _, xa, ya, xb, yb, col, lw, dash = p
            if dash:
                on, off = dash
                total = abs(yb - ya) + abs(xb - xa)
                pos = 0.0
                while pos < total:
                    a, b = pos, min(pos + on, total)
                    f0, f1 = a / total, b / total
                    dr.line([(xa + (xb - xa) * f0) * s, (ya + (yb - ya) * f0) * s,
                             (xa + (xb - xa) * f1) * s, (ya + (yb - ya) * f1) * s],
                            fill=_rgb(col), width=max(1, round(lw * s)))
                    pos += on + off
            else:
                dr.line([xa * s, ya * s, xb * s, yb * s], fill=_rgb(col),
                        width=max(1, round(lw * s)))
        else:
            _, x, y, txt, size, col, anchor, b = p
            a = {"start": "ls", "middle": "ms", "end": "rs"}[anchor]
            dr.text((x * s, y * s), txt, font=font(size, b), fill=_rgb(col), anchor=a)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False)
    return buf.getvalue()
