"""Inline SVG diagrams for the study guide: sequence diagrams, box-and-arrow
diagrams, grouped bar charts and two timelines. Plain SVG, no scripts, so the
HTML prints to PDF exactly as it looks."""
from __future__ import annotations

import html
import math

INK = "#0B0F14"
GREY = "#6B7280"
LIGHT = "#9CA3AF"
LINE = "#D1D5DB"
PAPER = "#F6F6F3"
ACCENT = "#059669"
ACCENT_BG = "#ECFDF5"
BLUE = "#3B82F6"
ORANGE = "#F97316"
PURPLE = "#8B5CF6"
CYAN = "#06B6D4"
AMBER = "#D97706"
RED = "#DC2626"
FONT = "Inter Variable, Inter, -apple-system, sans-serif"
MONO = "Menlo, SF Mono, monospace"

LANE_FILL = {"browser": "#EFF6FF", "server": "#ECFDF5", "engine": "#F5F3FF", "rule": "#FFF7ED",
             "data": "#F3F4F6", "ext": "#FEF2F2"}
LANE_STROKE = {"browser": BLUE, "server": ACCENT, "engine": PURPLE, "rule": ORANGE,
               "data": GREY, "ext": RED}


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def _w(text: str, size: float) -> float:
    """Rough text width in px for Inter at `size`."""
    return len(text) * size * 0.54


def wrap(text: str, max_chars: int) -> list[str]:
    out = []
    for para in str(text).split("\n"):
        line = ""
        for word in para.split():
            if line and len(line) + 1 + len(word) > max_chars:
                out.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        out.append(line)
    return out


def _svg(width: float, height: float, body: list[str]) -> str:
    defs = (
        '<defs>'
        f'<marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
        f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{INK}"/></marker>'
        f'<marker id="ahg" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
        f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{GREY}"/></marker>'
        f'<marker id="aha" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
        f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{ACCENT}"/></marker>'
        f'<marker id="ahp" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
        f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{PURPLE}"/></marker>'
        '</defs>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" '
            f'width="100%" font-family="{FONT}">{defs}{"".join(body)}</svg>')


def _text(x, y, s, size=11, anchor="middle", weight=400, fill=INK, family=None, italic=False):
    fam = f' font-family="{family}"' if family else ""
    st = ' font-style="italic"' if italic else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" '
            f'font-weight="{weight}" fill="{fill}"{fam}{st}>{esc(s)}</text>')


# ---------------------------------------------------------------------------
# sequence diagrams
# ---------------------------------------------------------------------------
def sequence(lanes, steps, width: int = 680) -> str:
    """lanes: [(id, label, kind)], kind in LANE_FILL. steps:
    ("->", a, b, label)   request        ("-->", a, b, label)  response (dashed)
    ("ws", a, b, label)   WebSocket push ("self", a, label)    work inside one lane
    ("note", a | (a, b), text)           ("sep", text)          section divider
    """
    n = len(lanes)
    idx = {lid: i for i, (lid, _, _) in enumerate(lanes)}
    margin = 64
    xs = [margin + i * (width - 2 * margin) / max(n - 1, 1) for i in range(n)]
    gap = (width - 2 * margin) / max(n - 1, 1)
    head_w = min(124, gap - 8)
    body: list[str] = []
    y = 58.0

    def clamp_center(cx, text_w):
        lo, hi = 4 + text_w / 2, width - 4 - text_w / 2
        return min(max(cx, lo), hi) if lo <= hi else width / 2

    for st in steps:
        kind = st[0]
        if kind in ("->", "-->", "ws"):
            _, a, b, label = st
            lines = str(label).split("\n")
            xa, xb = xs[idx[a]], xs[idx[b]]
            y += 12 * len(lines) + 2
            cx = (xa + xb) / 2
            mono = [l.startswith(("GET ", "POST ", "WS ", "ws:")) for l in lines]
            sizes = [9.6 if mo else 10.2 for mo in mono]
            widths = [len(l) * sz * (0.61 if mo else 0.54) for l, sz, mo in zip(lines, sizes, mono)]
            tw = max(widths)
            cx = clamp_center(cx, tw)
            colour = {"->": INK, "-->": GREY, "ws": ACCENT}[kind]
            top = y - 15 - 12 * (len(lines) - 1)
            body.append(f'<rect x="{cx - tw / 2 - 3:.1f}" y="{top:.1f}" width="{tw + 6:.1f}" '
                        f'height="{12 * len(lines) + 2:.1f}" rx="2" fill="white" opacity="0.9"/>')
            for i, l in enumerate(lines):
                body.append(_text(cx, y - 5 - 12 * (len(lines) - 1 - i), l, size=sizes[i],
                                  fill=colour if kind != "-->" else "#4B5563",
                                  family=MONO if mono[i] else None))
            dash = ' stroke-dasharray="5 4"' if kind == "-->" else ""
            marker = {"->": "ah", "-->": "ahg", "ws": "aha"}[kind]
            sw = 1.6 if kind == "ws" else 1.2
            x2 = xb - 2 if xb > xa else xb + 2
            body.append(f'<line x1="{xa:.1f}" y1="{y:.1f}" x2="{x2:.1f}" y2="{y:.1f}" '
                        f'stroke="{colour}" stroke-width="{sw}"{dash} marker-end="url(#{marker})"/>')
            y += 10
        elif kind == "self":
            _, a, label = st
            lines = wrap(label, 46)
            xa = xs[idx[a]]
            y += 6
            h = max(16, 12 * len(lines) + 4)
            body.append(f'<path d="M{xa:.1f},{y:.1f} h22 v{h:.1f} h-20" fill="none" stroke="{PURPLE}" '
                        f'stroke-width="1.2" marker-end="url(#ahp)"/>')
            tx = xa + 28
            anchor = "start"
            tw = max(_w(l, 10.2) for l in lines)
            if tx + tw > width - 4:
                tx, anchor = xa - 8, "end"
            rx0 = tx - 3 if anchor == "start" else tx - tw - 3
            body.append(f'<rect x="{rx0:.1f}" y="{y + 1:.1f}" width="{tw + 6:.1f}" '
                        f'height="{12 * len(lines) + 2:.1f}" rx="2" fill="white" opacity="0.9"/>')
            for i, l in enumerate(lines):
                body.append(_text(tx, y + 11 + 12 * i, l, size=10.2, anchor=anchor, fill="#4C1D95"))
            y += h + 8
        elif kind == "note":
            _, who, text = st
            if isinstance(who, tuple):
                x0 = xs[idx[who[0]]] - 56
                x1 = xs[idx[who[1]]] + 56
            else:
                x0, x1 = xs[idx[who]] - 70, xs[idx[who]] + 70
            x0, x1 = max(4, x0), min(width - 4, x1)
            lines = wrap(text, int((x1 - x0 - 12) / (10 * 0.54)))
            h = 10 + 12.5 * len(lines)
            y += 6
            body.append(f'<rect x="{x0:.1f}" y="{y:.1f}" width="{x1 - x0:.1f}" height="{h:.1f}" rx="5" '
                        f'fill="#FFFBEB" stroke="#F59E0B" stroke-width="0.8"/>')
            for i, l in enumerate(lines):
                body.append(_text((x0 + x1) / 2, y + 14 + 12.5 * i, l, size=10, fill="#78350F"))
            y += h + 6
        elif kind == "sep":
            _, text = st
            y += 16
            body.append(f'<line x1="6" y1="{y:.1f}" x2="{width - 6}" y2="{y:.1f}" stroke="{LIGHT}" '
                        f'stroke-dasharray="2 3"/>')
            tw = _w(text, 10) + 16
            body.append(f'<rect x="{width / 2 - tw / 2:.1f}" y="{y - 9:.1f}" width="{tw:.1f}" height="17" '
                        f'rx="8" fill="#F3F4F6" stroke="{LINE}"/>')
            body.append(_text(width / 2, y + 3.5, text, size=10, weight=600, fill="#374151"))
            y += 12
        else:
            raise ValueError(kind)
    height = y + 16
    lifelines = [f'<line x1="{x:.1f}" y1="44" x2="{x:.1f}" y2="{height - 6:.1f}" stroke="{LINE}" '
                 f'stroke-width="1.2" stroke-dasharray="4 4"/>' for x in xs]
    heads = []
    for (lid, label, kind), x in zip(lanes, xs):
        lines = str(label).split("\n")
        heads.append(f'<rect x="{x - head_w / 2:.1f}" y="4" width="{head_w:.1f}" height="38" rx="7" '
                     f'fill="{LANE_FILL.get(kind, "#F3F4F6")}" stroke="{LANE_STROKE.get(kind, GREY)}" '
                     f'stroke-width="1.2"/>')
        for i, l in enumerate(lines):
            yy = 27 if len(lines) == 1 else 20 + 12 * i
            heads.append(_text(x, yy, l, size=10.5 if i == 0 else 9.5, weight=650 if i == 0 else 400,
                               fill=INK if i == 0 else GREY))
    return _svg(width, height, lifelines + heads + body)


# ---------------------------------------------------------------------------
# box-and-arrow diagrams
# ---------------------------------------------------------------------------
def _anchor(nd, side, frac=0.5):
    x, y, w, h = nd["x"], nd["y"], nd["w"], nd["h"]
    if side == "n":
        return x + w * frac, y
    if side == "s":
        return x + w * frac, y + h
    if side == "w":
        return x, y + h * frac
    return x + w, y + h * frac


def boxes(nodes, edges, width: int = 680, height: int = 400) -> str:
    """nodes: dict(id, x, y, w, h, title, lines, kind | fill/stroke, mono=False, small=False).
    edges: dict(a, sa, b, sb, label, dashed, colour, both, af, bf, lx, ly)."""
    by = {nd["id"]: nd for nd in nodes}
    body: list[str] = []
    for e in edges:
        a, b = by[e["a"]], by[e["b"]]
        sa, sb = e.get("sa", "s"), e.get("sb", "n")
        p1 = _anchor(a, sa, e.get("af", 0.5))
        p2 = _anchor(b, sb, e.get("bf", 0.5))
        if e.get("via"):
            pts = [p1, *e["via"], p2]
        elif sa in "ns" and sb in "ns":
            if abs(p1[0] - p2[0]) < 0.5:
                pts = [p1, p2]
            else:
                my = e.get("my", (p1[1] + p2[1]) / 2)
                pts = [p1, (p1[0], my), (p2[0], my), p2]
        elif sa in "ew" and sb in "ew":
            if abs(p1[1] - p2[1]) < 0.5:
                pts = [p1, p2]
            else:
                mx = e.get("mx", (p1[0] + p2[0]) / 2)
                pts = [p1, (mx, p1[1]), (mx, p2[1]), p2]
        elif sa in "ns":
            pts = [p1, (p1[0], p2[1]), p2]
        else:
            pts = [p1, (p2[0], p1[1]), p2]
        colour = e.get("colour", GREY)
        marker = {GREY: "ahg", INK: "ah", ACCENT: "aha", PURPLE: "ahp"}.get(colour, "ahg")
        dash = ' stroke-dasharray="5 4"' if e.get("dashed") else ""
        start = f' marker-start="url(#{marker})"' if e.get("both") else ""
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        body.append(f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="1.3"{dash}'
                    f' marker-end="url(#{marker})"{start}/>')
        if e.get("label"):
            if e.get("lpos"):
                lx, ly = e["lpos"]
            elif len(pts) == 2:
                lx, ly = (pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2
            else:
                k = len(pts) // 2
                lx, ly = (pts[k - 1][0] + pts[k][0]) / 2, (pts[k - 1][1] + pts[k][1]) / 2
            lx += e.get("lx", 0)
            ly += e.get("ly", 0)
            lines = str(e["label"]).split("\n")
            tw = max(_w(l, 9.5) for l in lines) + 8
            th = 12 * len(lines) + 3
            body.append(f'<rect x="{lx - tw / 2:.1f}" y="{ly - th / 2:.1f}" width="{tw:.1f}" '
                        f'height="{th:.1f}" rx="3" fill="white" opacity="0.92"/>')
            for i, l in enumerate(lines):
                body.append(_text(lx, ly - th / 2 + 10.5 + 12 * i, l, size=9.5, fill="#374151"))
    for nd in nodes:
        kind = nd.get("kind", "data")
        fill = nd.get("fill", LANE_FILL.get(kind, "#F3F4F6"))
        stroke = nd.get("stroke", LANE_STROKE.get(kind, GREY))
        dash = ' stroke-dasharray="5 3"' if nd.get("dashed") else ""
        body.append(f'<rect x="{nd["x"]}" y="{nd["y"]}" width="{nd["w"]}" height="{nd["h"]}" rx="8" '
                    f'fill="{fill}" stroke="{stroke}" stroke-width="1.3"{dash}/>')
        lines = nd.get("lines", [])
        title = nd.get("title", "")
        ts = nd.get("ts", 11.5)
        ls = nd.get("ls", 9.5)
        total = (ts + 3 if title else 0) + (ls + 2.5) * len(lines)
        if nd.get("valign") == "top":
            yy = nd["y"] + ts + 5
        else:
            yy = nd["y"] + nd["h"] / 2 - total / 2 + ts - 1
        cx = nd["x"] + nd["w"] / 2
        if nd.get("align") == "left":
            cx, anchor = nd["x"] + 8, "start"
        else:
            anchor = "middle"
        if title:
            body.append(_text(cx, yy, title, size=ts, weight=700, anchor=anchor,
                              fill=nd.get("title_colour", INK)))
            yy += ls + 5
        for l in lines:
            body.append(_text(cx, yy, l, size=ls, anchor=anchor, fill="#374151",
                              family=MONO if nd.get("mono") else None))
            yy += ls + 2.5
    return _svg(width, height, body)


# ---------------------------------------------------------------------------
# charts
# ---------------------------------------------------------------------------
def hbars(labels, series, ref=None, vmax=None, width: int = 680, fmt=None, label_w: int = 190,
          bar_h: float = 7.0, highlight=(), ref_label: str = "", log=False) -> str:
    """Grouped horizontal bars: one row per label, one bar per series."""
    fmt = fmt or (lambda v: f"{v:.2f}")
    k = len(series)
    row_h = k * (bar_h + 2) + 9
    top = 30
    height = top + row_h * len(labels) + 22
    vals = [v for _, _, vs in series for v in vs if v is not None]
    vmax = vmax or (max(vals) * 1.08 if vals else 1)
    x0, x1 = label_w, width - 58

    def X(v):
        if v is None:
            return x0
        if log:
            lo = math.log10(min(x for x in vals if x > 0) / 2)
            hi = math.log10(vmax)
            return x0 + (x1 - x0) * (math.log10(max(v, 10 ** lo)) - lo) / (hi - lo)
        return x0 + (x1 - x0) * min(v, vmax) / vmax

    body = []
    lx = x0
    for name, colour, _ in series:
        body.append(f'<rect x="{lx}" y="8" width="10" height="10" rx="2" fill="{colour}"/>')
        body.append(_text(lx + 14, 17, name, size=10, anchor="start", fill="#374151"))
        lx += 22 + _w(name, 10) + 14
    for i, lab in enumerate(labels):
        y = top + i * row_h
        if i in highlight:
            body.append(f'<rect x="2" y="{y - 2}" width="{width - 4}" height="{row_h - 3}" rx="4" '
                        f'fill="{ACCENT_BG}"/>')
        body.append(_text(label_w - 8, y + row_h / 2 + 1, lab, size=10, anchor="end",
                          weight=700 if i in highlight else 400))
        for j, (_, colour, vs) in enumerate(series):
            v = vs[i]
            by = y + j * (bar_h + 2)
            wbar = max(0.0, X(v) - x0)
            body.append(f'<rect x="{x0}" y="{by:.1f}" width="{wbar:.1f}" height="{bar_h}" rx="1.5" '
                        f'fill="{colour}"/>')
            body.append(_text(x0 + wbar + 4, by + bar_h - 0.5, fmt(v) if v is not None else "-",
                              size=8.5, anchor="start", fill="#374151"))
    if ref is not None:
        rx = X(ref)
        body.append(f'<line x1="{rx:.1f}" y1="{top - 6}" x2="{rx:.1f}" y2="{height - 18}" stroke="{INK}" '
                    f'stroke-width="1" stroke-dasharray="3 3"/>')
        body.append(_text(rx, height - 6, ref_label or fmt(ref), size=9, fill=INK))
    return _svg(width, height, body)


def persona_gantt(personas, width: int = 680) -> str:
    """Persona shifts in hours relative to the live start (0 = session start)."""
    h_lo, h_hi = -112, 12
    x0, x1 = 90, width - 16
    X = lambda h: x0 + (x1 - x0) * (h - h_lo) / (h_hi - h_lo)  # noqa: E731
    colours = {0: BLUE, 1: ORANGE, 2: PURPLE}
    body = []
    top = 26
    row = 30
    # day guides every 24 h
    for h in range(-96, 1, 24):
        body.append(f'<line x1="{X(h):.1f}" y1="{top - 8}" x2="{X(h):.1f}" '
                    f'y2="{top + row * len(personas)}" stroke="{LINE}" stroke-dasharray="2 3"/>')
        body.append(_text(X(h), top - 12, f"{h} h" if h else "0 = start", size=9, fill=GREY))
    body.append(f'<rect x="{X(0):.1f}" y="{top - 6}" width="{X(h_hi) - X(0):.1f}" '
                f'height="{row * len(personas) + 4}" fill="{ACCENT_BG}"/>')
    for i, p in enumerate(personas):
        y = top + i * row
        body.append(_text(x0 - 10, y + 15, f"{p.first} ({p.total:.0f} h)", size=10.5,
                          anchor="end", weight=600))
        for a, b in p.shifts:
            body.append(f'<rect x="{X(a):.1f}" y="{y + 5}" width="{X(b) - X(a):.1f}" height="14" rx="3" '
                        f'fill="{colours.get(p.group, GREY)}" opacity="{0.55 if b <= 0 else 1}"/>')
            body.append(_text((X(a) + X(b)) / 2, y + 30, f"{b - a} h", size=8, fill=GREY))
    height = top + row * len(personas) + 14
    body.append(f'<line x1="{X(0):.1f}" y1="{top - 8}" x2="{X(0):.1f}" y2="{height - 6}" '
                f'stroke="{ACCENT}" stroke-width="1.6"/>')
    return _svg(width, height, body)


def window_timeline(days, start_day_index: int, start_frac: float, width: int = 680,
                    labels=None) -> str:
    """The 7-day live window: days of history, the start moment, what is left."""
    n = len(days)
    x0, x1 = 20, width - 20
    dw = (x1 - x0) / n
    body = []
    sx = x0 + dw * (start_day_index + start_frac)
    body.append(f'<rect x="{x0}" y="26" width="{sx - x0:.1f}" height="26" rx="4" fill="#E5E7EB"/>')
    body.append(f'<rect x="{sx:.1f}" y="26" width="{x1 - sx:.1f}" height="26" rx="4" fill="{ACCENT_BG}" '
                f'stroke="{ACCENT}" stroke-width="1"/>')
    for i, d in enumerate(days):
        x = x0 + dw * i
        if i:
            body.append(f'<line x1="{x:.1f}" y1="26" x2="{x:.1f}" y2="52" stroke="white" stroke-width="2"/>')
        body.append(_text(x + dw / 2, 18, d, size=9.5, fill="#374151"))
    body.append(f'<line x1="{sx:.1f}" y1="14" x2="{sx:.1f}" y2="70" stroke="{ACCENT}" stroke-width="2"/>')
    lab = labels or ("history: replayed with the session's rule before it opens (warm start)", "live")
    body.append(f'<rect x="{(x0 + sx) / 2 - _w(lab[0], 9.5) / 2 - 6:.1f}" y="31" '
                f'width="{_w(lab[0], 9.5) + 12:.1f}" height="16" rx="3" fill="#E5E7EB"/>')
    body.append(_text((x0 + sx) / 2, 43, lab[0], size=9.5, fill="#374151"))
    body.append(_text(sx + (x1 - sx) / 2, 43, lab[1], size=10, fill=ACCENT, weight=700))
    body.append(_text(sx - 6, 84, "session start = the city's local weekday and time of day", size=10,
                      fill=ACCENT, weight=600, anchor="end"))
    return _svg(width, 92, body)
