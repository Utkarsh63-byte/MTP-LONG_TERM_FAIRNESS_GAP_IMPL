"""Small HTML builders for the study guide.

Inline text uses a tiny markup: **bold**, *italic*, `code`. Everything else is
escaped, so content strings never need HTML. `Raw` marks a string that is
already HTML (diagrams, nested tables).
"""
from __future__ import annotations

import html
import re


class Raw(str):
    """A string that is already HTML."""


_CODE = re.compile(r"`([^`]+)`")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITAL = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])")
# math in running text: a single-letter symbol with a short subscript or superscript
# (λ_b, ω_rate, x_j, γ^k). Longer names such as table1_methods are left alone.
_TXT_SUB = re.compile(r"(?<![\w])([A-Za-zα-ωΔ])_([A-Za-z0-9α-ω]{1,6})(?![\w])")
_TXT_SUP = re.compile(r"(?<![\w])([A-Za-zα-ωΔ])\^(\{[^{}]*\}|[A-Za-z0-9]{1,6})(?![\w])")


def _text_math(t: str) -> str:
    t = _TXT_SUB.sub(r"\1<sub>\2</sub>", t)
    return _TXT_SUP.sub(lambda m: f"{m.group(1)}<sup>{m.group(2).strip('{}')}</sup>", t)


def md(s) -> str:
    """Inline markup to HTML (escaped)."""
    if isinstance(s, Raw):
        return str(s)
    s = str(s)
    parts = _CODE.split(s)
    out = []
    for i, part in enumerate(parts):
        if i % 2:
            out.append(f"<code>{html.escape(part)}</code>")
            continue
        t = html.escape(part, quote=False)
        t = _BOLD.sub(r"<b>\1</b>", t)
        t = _ITAL.sub(r"<i>\1</i>", t)
        out.append(_text_math(t))
    return "".join(out)


_SUBSUP = re.compile(r"([_^])(\{[^{}]*\}|[A-Za-z0-9αβγδλμνρσκτωθπεΔ]+)")


def fx(s: str) -> str:
    """A formula line: escape, then x_{ab} / x^{k} / x_v / x^k to sub and superscripts."""
    t = html.escape(s, quote=False)

    def rep(m):
        body = m.group(2)
        if body.startswith("{"):
            body = body[1:-1]
        tag = "sub" if m.group(1) == "_" else "sup"
        return f"<{tag}>{body}</{tag}>"

    return _SUBSUP.sub(rep, t)


def join(*parts) -> str:
    out = []
    for p in parts:
        if p is None:
            continue
        if isinstance(p, (list, tuple)):
            out.append(join(*p))
        else:
            out.append(str(p))
    return "\n".join(out)


# ---------------------------------------------------------------------------
# blocks
# ---------------------------------------------------------------------------
def chapter(cid: str, num: int | str, title: str, lead: str | None = None) -> Raw:
    lead_html = f'<p class="lead">{md(lead)}</p>' if lead else ""
    return Raw(f'<section class="chapter" id="{cid}"><div class="ch-num">Chapter {num}</div>'
               f'<h1>{md(title)}</h1>{lead_html}</section>')


def h2(sid: str, title: str) -> Raw:
    return Raw(f'<h2 id="{sid}">{md(title)}</h2>')


def h3(title: str) -> Raw:
    return Raw(f"<h3>{md(title)}</h3>")


def h4(title: str) -> Raw:
    return Raw(f"<h4>{md(title)}</h4>")


def p(*texts) -> Raw:
    return Raw("".join(f"<p>{md(t)}</p>" for t in texts))


def small(text: str) -> Raw:
    return Raw(f'<p class="small">{md(text)}</p>')


def ul(items, cls: str = "") -> Raw:
    c = f' class="{cls}"' if cls else ""
    return Raw(f"<ul{c}>" + "".join(f"<li>{md(i)}</li>" for i in items) + "</ul>")


def ol(items, cls: str = "") -> Raw:
    c = f' class="{cls}"' if cls else ""
    return Raw(f"<ol{c}>" + "".join(f"<li>{md(i)}</li>" for i in items) + "</ol>")


BOX_TITLES = {
    "idea": "Simple bhasha mein",
    "paper": "Paper vs thesis",
    "warn": "Dhyan dein (honest note)",
    "example": "Example",
    "remember": "Yaad rakhein",
    "code": "Code mein kahan",
    "why": "Kyun?",
}


def box(kind: str, body, title: str | None = None) -> Raw:
    t = title if title is not None else BOX_TITLES.get(kind, "")
    inner = body if isinstance(body, Raw) else (
        join(*[x if isinstance(x, Raw) else f"<p>{md(x)}</p>" for x in body])
        if isinstance(body, (list, tuple)) else f"<p>{md(body)}</p>")
    head = f'<div class="box-title">{md(t)}</div>' if t else ""
    return Raw(f'<div class="box box-{kind}">{head}{inner}</div>')


def formula(lines: str, title: str | None = None) -> Raw:
    """Formula card. Each line: math [‖ note]. Blank lines keep spacing."""
    rows = []
    for line in lines.strip("\n").split("\n"):
        if not line.strip():
            rows.append('<div class="f-row f-gap"></div>')
            continue
        math, _, note = line.partition("‖")
        note_html = f'<span class="f-note">{md(note.strip())}</span>' if note.strip() else ""
        rows.append(f'<div class="f-row"><span class="f-math">{fx(math.rstrip())}</span>'
                    f'{note_html}</div>')
    head = f'<div class="f-title">{md(title)}</div>' if title else ""
    return Raw(f'<div class="formula">{head}{"".join(rows)}</div>')


def glossary(items) -> Raw:
    """Term / definition pairs flowing in two columns (breaks across pages)."""
    body = "".join(f'<div class="g-item"><b>{md(k)}</b>: {md(v)}</div>' for k, v in items)
    return Raw(f'<div class="gloss">{body}</div>')


def code(text: str, title: str | None = None, lang: str = "", cls: str = "") -> Raw:
    head = f'<div class="code-title">{md(title)}</div>' if title else ""
    kw = re.compile(r"\b(for|if|else|elif|return|while|break|continue|def|in|and|or|not|"
                    r"repeat|until|stop|each|async|await|class)\b")
    lines = []
    for line in text.strip("\n").split("\n"):
        src, hash_, comment = line.partition("#")
        out = kw.sub(r'<span class="c-kw">\1</span>', html.escape(src, quote=False))
        if hash_:
            out += f'<span class="c-com">#{html.escape(comment, quote=False)}</span>'
        lines.append(out)
    return Raw(f'<div class="code {cls}">{head}<pre>{chr(10).join(lines)}</pre></div>')


def table(headers, rows, align: str | None = None, cls: str = "", caption: str | None = None,
          highlight=(), widths=None) -> Raw:
    """Rows of cells; cells pass through `md` unless they are `Raw`."""
    n = len(headers)
    al = (align or "l" * n).ljust(n, "l")
    cmap = {"l": "left", "r": "right", "c": "center"}
    col = ""
    if widths:
        col = "<colgroup>" + "".join(f'<col style="width:{w}">' for w in widths) + "</colgroup>"
    th = "".join(f'<th style="text-align:{cmap[al[i]]}">{md(h)}</th>'
                 for i, h in enumerate(headers))
    body = []
    for ri, r in enumerate(rows):
        hl = ' class="hl"' if ri in highlight else ""
        tds = "".join(f'<td style="text-align:{cmap[al[i]]}">{md(c)}</td>' for i, c in enumerate(r))
        body.append(f"<tr{hl}>{tds}</tr>")
    cap = f'<div class="t-cap">{md(caption)}</div>' if caption else ""
    if len(rows) > 8 and "long" not in cls.split():
        cls = f"{cls} long".strip()       # long tables may break across pages (header repeats)
    return Raw(f'<div class="tbl {cls}">{cap}<table>{col}<thead><tr>{th}</tr></thead>'
               f'<tbody>{"".join(body)}</tbody></table></div>')


def kv(rows, cls: str = "") -> Raw:
    """Two-column definition list."""
    body = "".join(f"<tr><th>{md(k)}</th><td>{md(v)}</td></tr>" for k, v in rows)
    return Raw(f'<div class="kv {cls}"><table>{body}</table></div>')


def figure(svg: str, caption: str | None = None, cls: str = "") -> Raw:
    cap = f"<figcaption>{md(caption)}</figcaption>" if caption else ""
    return Raw(f'<figure class="fig {cls}">{svg}{cap}</figure>')


def image(src: str, caption: str | None = None, width: str = "100%", cls: str = "") -> Raw:
    cap = f"<figcaption>{md(caption)}</figcaption>" if caption else ""
    return Raw(f'<figure class="fig img {cls}"><img src="{html.escape(src)}" '
               f'style="width:{width}" alt="">{cap}</figure>')


def two(left, right, ratio: str = "1fr 1fr", cls: str = "") -> Raw:
    return Raw(f'<div class="two {cls}" style="grid-template-columns:{ratio}">'
               f'<div>{left}</div><div>{right}</div></div>')


def qa(q: str, a) -> Raw:
    ans = a if isinstance(a, Raw) else f"<p>{md(a)}</p>"
    return Raw(f'<div class="qa"><div class="q">{md(q)}</div><div class="a">{ans}</div></div>')


def tag(text: str, kind: str = "") -> Raw:
    return Raw(f'<span class="tag {kind}">{md(text)}</span>')


def pagebreak() -> Raw:
    return Raw('<div class="pb"></div>')
