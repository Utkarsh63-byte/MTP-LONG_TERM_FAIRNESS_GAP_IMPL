"""Build the FairFare study guide (Hinglish): HTML, then PDF through headless Chrome.

Every number comes from the project: offline results (data/results), trained
models (data/models), city bundles (data/bundles), the Learn content
(fairfare.algorithms.learn), the rule registry, the live-engine constants and
the thesis tables (../outputs, read-only).

Run from FairFare/:
    PYTHONDONTWRITEBYTECODE=1 .venv/bin/python docs/study_guide/build.py
    PYTHONDONTWRITEBYTECODE=1 .venv/bin/python docs/study_guide/build.py --html-only
"""
from __future__ import annotations

import argparse
import base64
import html
import re
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import facts  # noqa: E402
import part1  # noqa: E402
import part2  # noqa: E402
import part3  # noqa: E402
import part4  # noqa: E402
import part5  # noqa: E402

NAME = "FairFare_Study_Guide_Hinglish"
FONT_DIR = facts.FRONTEND / "node_modules" / "@fontsource-variable" / "inter" / "files"
FONTS = [  # (file, style, unicode-range) from @fontsource-variable/inter
    ("inter-latin-wght-normal.woff2", "normal",
     "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,"
     "U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"),
    ("inter-latin-ext-wght-normal.woff2", "normal",
     "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,"
     "U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,"
     "U+A720-A7FF"),
    ("inter-greek-wght-normal.woff2", "normal",
     "U+0370-0377,U+037A-037F,U+0384-038A,U+038C,U+038E-03A1,U+03A3-03FF"),
    ("inter-latin-wght-italic.woff2", "italic",
     "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,"
     "U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"),
]


def font_css() -> str:
    out = []
    for fname, style, rng in FONTS:
        f = FONT_DIR / fname
        if not f.exists():
            continue
        b64 = base64.b64encode(f.read_bytes()).decode()
        out.append(f'@font-face{{font-family:"Inter Variable";font-style:{style};font-display:block;'
                   f'font-weight:100 900;src:url(data:font/woff2;base64,{b64}) format("woff2");'
                   f'unicode-range:{rng};}}')
    return "\n".join(out)


def cover(F) -> str:
    nyc = F.city["nyc"]
    k, o = nyc.res["kang"], nyc.res["ours"]
    people = []
    colours = {0: "#3B82F6", 1: "#F97316"}
    toy = F.toy_cand
    for key in ("ramesh", "suresh", "mohan"):
        c = toy[key]
        people.append(
            f'<div class="person"><div class="nm"><span class="dot" style="background:'
            f'{colours[c["group"]]}"></span>{html.escape(c["name"])}</div>'
            f'<div class="d">{c["group_name"]} · {c["hours_week"]:.0f} h · '
            f'{facts.money(c["earned_week"], "₹", 0)} · {facts.money(c["rate"], "₹", 0)}/h</div></div>')
    chips = ["Tech stack", "Poora flow", "10 dispatch rules", "Har formula", "Paper vs thesis",
             "Complete API flow", "Live engine", "Viva drill"]
    return f"""
<div class="cover">
  <div class="mark">F</div>
  <div class="brand">FairFare</div>
  <div class="eyebrow">Study guide · Simple Hinglish</div>
  <h1>Poora project,<br>shuru se aakhir tak</h1>
  <div class="sub">Thesis (Kang et al., ECML PKDD 2024 ka extension) aur uske upar bana live app:
  tech stack, flow, har dispatch rule ka algorithm aur formula, paper se comparison, aur har
  API call ka raasta. Saare numbers project ki files se aate hain.</div>
  <div class="chips">{''.join(f'<span class="chip">{c}</span>' for c in chips)}</div>
  <div class="people">{''.join(people)}</div>
  <div class="sub" style="font-size:10pt;margin-top:10pt">Old rule (equal weekly totals) Suresh ko
  ride deta hai; FairFare (equal value per hour) Ramesh ko. New York test week mein part-time ÷
  full-time value per hour: <b style="color:#fff">{k['rate_ratio']:.2f} → {o['rate_ratio']:.2f}</b>
  (1.00 = barabar).</div>
  <div class="meta">
    <div><b>Branch</b> {html.escape(F.branch)} · <b>commit</b> {html.escape(F.commit)}</div>
    <div><b>Built</b> {html.escape(F.built)}</div>
    <div><b>Code</b> FairFare/ (app) + ltf/ (research, read-only)</div>
    <div><b>Rebuild</b> .venv/bin/python docs/study_guide/build.py</div>
  </div>
</div>"""


_SECTION = re.compile(r'<div class="ch-num">Chapter (?P<ch>[^<]+)</div>|<h2 id="(?P<id>[^"]+)">(?P<t>.*?)</h2>')


def number_sections(body: str) -> str:
    """Number every h2 as <chapter>.<k>."""
    state = {"ch": None, "k": 0}

    def rep(m):
        if m.group("ch"):
            state["ch"], state["k"] = m.group("ch"), 0
            return m.group(0)
        state["k"] += 1
        number = f"{state['ch']}.{state['k']}"
        title = m.group("t")
        written = re.match(r"(\d+\.\d+) ", title)
        if written:                       # a number written in the source must match
            if written.group(1) != number:
                raise ValueError(f"section '{title}' is numbered {written.group(1)}, expected {number}")
            title = title[written.end():]
        return f'<h2 id="{m.group("id")}"><span class="sec">{number}</span>{title}</h2>'

    return _SECTION.sub(rep, body)


def toc(body: str) -> str:
    items = re.findall(r'<section class="chapter" id="([^"]+)"><div class="ch-num">Chapter ([^<]+)</div>'
                       r'<h1>(.*?)</h1>|<h2 id="([^"]+)">(.*?)</h2>', body)
    chapters = []
    for cid, num, title, sid, stitle in items:
        if cid:
            chapters.append([cid, num, title, []])
        elif chapters:
            chapters[-1][3].append((sid, stitle))
    parts = []
    for cid, num, title, subs in chapters:
        s = "".join(f'<a href="#{sid}">{st}</a>' for sid, st in subs)
        parts.append(f'<div class="ch"><a class="t" href="#{cid}"><span>{num}</span>{title}</a>'
                     f'<div class="s">{s}</div></div>')
    return (f'<div class="toc"><h1>Contents</h1><div class="cols">{"".join(parts)}</div></div>')


def build(html_only: bool = False) -> dict:
    t0 = time.perf_counter()
    F = facts.load()
    chapters = number_sections("\n".join([part1.render(F), part2.render(F), part3.render(F),
                                          part4.render(F), part5.render(F)]))
    css = (HERE / "style.css").read_text().replace(
        "__COMMIT__", f"fairfare-app · {F.commit} · built {F.built}")
    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>FairFare Study Guide (Hinglish)</title>
<style>{font_css()}</style>
<style>{css}</style></head>
<body>
{cover(F)}
{toc(chapters)}
{chapters}
</body></html>"""
    out_html = HERE / f"{NAME}.html"
    out_html.write_text(doc)
    info = {"html": str(out_html), "html_bytes": len(doc.encode())}
    if not html_only:
        from printer import print_pdf
        out_pdf = HERE / f"{NAME}.pdf"
        info.update(print_pdf(out_html, out_pdf))
        info["pdf"] = str(out_pdf)
    info["seconds"] = round(time.perf_counter() - t0, 1)
    return info


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the FairFare Hinglish study guide")
    ap.add_argument("--html-only", action="store_true", help="write the HTML, skip the PDF")
    args = ap.parse_args(argv)
    info = build(html_only=args.html_only)
    for k, v in info.items():
        print(f"{k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
