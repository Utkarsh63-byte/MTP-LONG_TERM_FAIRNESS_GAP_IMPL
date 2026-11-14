"""The handbook's document model and number formatting.

A document is a list of blocks, plain dicts with a ``kind``:

``cover``, ``toc``, ``pagebreak``, ``h1``, ``h2``, ``h3``, ``p``, ``bullets``,
``numbered``, ``code``, ``formula``, ``table``, ``chart``, ``box``, ``qa``.

Text may carry two inline marks: ``**bold**`` and ```mono```. Both renderers
(:mod:`.pdf`, :mod:`.word`) draw every block, and :func:`block_text` gives the
plain text of a block, so :meth:`Doc.text` is what both files say.
"""
from __future__ import annotations

import math
import re

CUR = "₹"                                  # the worked example's currency

_BOLD = re.compile(r"\*\*(.+?)\*\*")


# --------------------------------------------------------------------------
# formatting
# --------------------------------------------------------------------------
def money(x: float, cur: str = CUR, decimals: int | None = None) -> str:
    """₹4,000 / ₹61.11 / -₹21.66 (the Learn page's style when decimals is None)."""
    x = float(x)
    if not math.isfinite(x):
        return "n/a"
    sign = "-" if x < 0 else ""
    a = abs(x)
    if decimals is None:
        if a >= 1000 or abs(a - round(a)) < 0.005:
            return f"{sign}{cur}{a:,.0f}"
        return f"{sign}{cur}{a:,.2f}"
    return f"{sign}{cur}{a:,.{decimals}f}"


def per_hour(x: float, cur: str = CUR, decimals: int = 0) -> str:
    return f"{money(x, cur, decimals)}/h"


def sig(x: float, n: int = 3) -> str:
    """n significant digits, fixed notation, thousands separators: 0.00916, 9.42, 640."""
    x = float(x)
    if not math.isfinite(x):
        return "n/a"
    if x == 0:
        return "0"
    e = math.floor(math.log10(abs(x)))
    return f"{x:,.{max(0, n - 1 - e)}f}"


def pct(x: float, d: int = 0) -> str:
    x = float(x)
    return "n/a" if not math.isfinite(x) else f"{100.0 * x:.{d}f}%"


def pct_sig(x: float, n: int = 2) -> str:
    """A small share with n significant digits: 0.0104 -> '1.0%', 0.000104 -> '0.010%'."""
    return f"{sig(100.0 * float(x), n)}%"


def fixed(x: float, d: int = 2) -> str:
    x = float(x)
    return "n/a" if not math.isfinite(x) else f"{x:,.{d}f}"


def hrs(x: float) -> str:
    x = float(x)
    return f"{x:.0f} h" if abs(x - round(x)) < 1e-9 else f"{x:.1f} h"


def km(x: float) -> str:
    return f"{float(x):.1f} km"


def g(x: float) -> str:
    """A setting as Python prints it: 0.9, 16, 0.25."""
    return f"{float(x):g}"


def plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def short_name(name: str) -> str:
    """'REASSIGN (Lesmana et al. 2019)' -> 'REASSIGN'; 'Old rule: Kang et al. 2024 (...)'
    -> 'Kang et al. 2024'; 'FairFare (hours-aware fairness)' -> 'FairFare'."""
    s = re.sub(r"\s*\([^)]*\)\s*$", "", name)
    return s.split(": ", 1)[1] if ": " in s else s


def join_and(items: list[str]) -> str:
    items = [str(x) for x in items]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


RESULT_KEYS = ("rate_ratio", "rate_between", "total_value", "service_rate")


def fmt_metric(key: str, x: float, cur: str) -> str:
    """How the handbook quotes a methods.csv column (the tests use this too)."""
    x = float(x)
    if not math.isfinite(x):
        return "n/a"
    if key == "rate_ratio":
        return f"{x:.2f}"
    if key == "total_value":
        return money(x, cur, 0)
    if key == "service_rate":
        return pct(x, 1)
    if key in ("gini_rate", "gini_total"):
        return f"{x:.3f}"
    if key in ("rate_ft", "rate_pt", "rate_mean"):
        return per_hour(x, cur, 2)
    if key in ("idle", "served", "n_drivers", "n_assigned", "n_idle_drivers"):
        return f"{int(round(x)):,}"
    return sig(x)


def choice_sentence(name: str, choice_name: str) -> str:
    """The sentence every rule section states about the worked example."""
    return f"Worked example: {name} sends the ride to {choice_name}."


# --------------------------------------------------------------------------
# the document
# --------------------------------------------------------------------------
def strip_markup(s) -> str:
    return _BOLD.sub(r"\1", str(s)).replace("`", "")


CODE_WIDTH = 92


def wrap_code(lines: list[str], width: int = CODE_WIDTH) -> list[str]:
    """Break long monospace lines at spaces; continuation lines are indented 4 more."""
    out = []
    for line in lines:
        cur = str(line).rstrip()
        lead = len(cur) - len(cur.lstrip(" "))
        prefix = " " * (lead + 4)
        for _ in range(50):
            if len(cur) <= width:
                break
            indent = len(cur) - len(cur.lstrip(" "))
            cut = cur.rfind("  ", indent + 1, width + 1)       # prefer a gap of 2+ spaces
            if cut <= indent + width // 3:
                cut = cur.rfind(" ", indent + 1, width + 1)
            if cut <= indent:
                break
            out.append(cur[:cut].rstrip())
            cur = prefix + cur[cut:].lstrip()
        out.append(cur)
    return out


def block_text(b: dict) -> str:
    """Plain text of one block; '' for blocks with no text of their own."""
    k = b["kind"]
    if k in ("h1", "h2", "h3", "p"):
        return strip_markup(b["text"])
    if k in ("bullets", "numbered"):
        return "\n".join(strip_markup(x) for x in b["items"])
    if k in ("code", "formula"):
        head = [strip_markup(b["title"])] if b.get("title") else []
        return "\n".join(head + [str(x) for x in b["lines"]])
    if k == "table":
        out = [strip_markup(b["caption"])] if b.get("caption") else []
        for row in [b["header"]] + list(b["rows"]):
            out.append(" | ".join(strip_markup(c) for c in row))
        if b.get("note"):
            out.append(strip_markup(b["note"]))
        return "\n".join(out)
    if k == "chart":
        parts = [b["chart"].plain()]
        if b.get("caption"):
            parts.append(strip_markup(b["caption"]))
        return "\n".join(parts)
    if k == "box":
        return "\n".join([strip_markup(b["title"])] + [strip_markup(x) for x in b["items"]])
    if k == "qa":
        return strip_markup(b["q"]) + "\n" + strip_markup(b["a"])
    if k == "cover":
        lines = [b["title"], b["subtitle"], b["tagline"]] + list(b["lines"])
        lines += [f"{a}: {v}" for a, v in b["facts"]]
        return "\n".join(strip_markup(x) for x in lines)
    return ""


class Doc:
    """An ordered list of blocks plus facts the tests read (``meta``)."""

    def __init__(self) -> None:
        self.blocks: list[dict] = []
        self.meta: dict = {}

    # -- adding ---------------------------------------------------------
    def add(self, kind: str, **data) -> dict:
        b = {"kind": kind, **data}
        self.blocks.append(b)
        return b

    def h1(self, text: str, anchor: str) -> None:
        self.add("h1", text=text, anchor=anchor)

    def h2(self, text: str, anchor: str | None = None, new_page: bool = False,
           toc: bool = False) -> None:
        self.add("h2", text=text, anchor=anchor, new_page=new_page, toc=toc)

    def h3(self, text: str) -> None:
        self.add("h3", text=text)

    def p(self, text: str, style: str = "body") -> None:
        self.add("p", text=text, style=style)

    def bullets(self, items: list[str]) -> None:
        self.add("bullets", items=list(items))

    def numbered(self, items: list[str]) -> None:
        self.add("numbered", items=list(items))

    def code(self, lines: list[str], title: str | None = None) -> None:
        self.add("code", lines=wrap_code(lines), title=title)

    def formula(self, lines: list[str] | str, title: str | None = None) -> None:
        if isinstance(lines, str):
            lines = lines.split("\n")
        self.add("formula", lines=wrap_code(lines), title=title)

    def table(self, header: list[str], rows: list[list[str]], widths: list[float] | None = None,
              align: str | None = None, highlight: list[int] | None = None,
              caption: str | None = None, note: str | None = None, small: bool = False) -> None:
        n = len(header)
        rows = [[str(c) for c in r] for r in rows]
        if any(len(r) != n for r in rows):
            raise ValueError(f"table '{caption or header[0]}': ragged rows")
        if widths is None:
            widths = [1.0 / n] * n
        tot = float(sum(widths))
        self.add("table", header=[str(h) for h in header], rows=rows,
                 widths=[w / tot for w in widths], align=align or ("l" + "r" * (n - 1)),
                 highlight=list(highlight or []), caption=caption, note=note, small=small)

    def chart(self, chart, caption: str | None = None) -> None:
        self.add("chart", chart=chart, caption=caption)

    def box(self, title: str, items: list[str], tone: str = "green") -> None:
        self.add("box", title=title, items=list(items), tone=tone)

    def qa(self, q: str, a: str) -> None:
        self.add("qa", q=q, a=a)

    def pagebreak(self) -> None:
        self.add("pagebreak")

    # -- reading --------------------------------------------------------
    def text(self) -> str:
        return "\n".join(t for t in (block_text(b) for b in self.blocks) if t)

    def section_titles(self) -> list[str]:
        return [b["text"] for b in self.blocks if b["kind"] == "h1"]

    def toc_entries(self) -> list[tuple[int, str]]:
        out = []
        for b in self.blocks:
            if b["kind"] == "h1" and b.get("anchor") not in ("how", "contents"):
                out.append((0, b["text"]))
            elif b["kind"] == "h2" and b.get("toc"):
                out.append((1, b["text"]))
        return out

    def table_rows(self) -> list[list[str]]:
        out = []
        for b in self.blocks:
            if b["kind"] == "table":
                out.append([strip_markup(c) for c in b["header"]])
                out.extend([strip_markup(c) for c in r] for r in b["rows"])
        return out
