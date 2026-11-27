"""Render the short paper to DOCX and LaTeX from one content model.

Both outputs come from short_paper/content.py, so they cannot diverge.

Run:  .venv/bin/python -m short_paper.make_short_paper
Produces:
  short_paper/MTP_Short_Paper.docx
  short_paper/short_paper.tex      (single column, compiles with pdflatex)
  short_paper/references.bib
  short_paper/figures/*.png
  short_paper/README.md
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor

from ltf.config import ROOT
from scripts import make_paper as mp
from short_paper.content import build, load_values

TITLE = ("Equal Earnings Are Not Equal Pay: Making Driver Fairness "
         "Hours-Aware in Ride-Hailing")
SUBTITLE = "Short paper \u2014 progress report"
AUTHORS = "Utkarsh Pandey"
AFFIL = "Master's Thesis Project"

NAVY = RGBColor(0x10, 0x25, 0x40)
ACCENT = RGBColor(0x1F, 0x4E, 0x79)
HERE = Path(__file__).resolve().parent


# ------------------------------------------------------------------ citations
CITEMAP: dict[str, str] = {}


def build_citemap(DOC) -> None:
    """Map bib keys to [1], [2], ... in document order for the DOCX."""
    CITEMAP.clear()
    for kind, payload in DOC:
        if kind == "bib":
            for i, (key, _text) in enumerate(payload, 1):
                CITEMAP[key] = str(i)


def plain(s: str) -> str:
    """DOCX prose: resolve \\cite to numbers, then strip remaining LaTeX."""
    def sub_cite(m):
        keys = [k.strip() for k in m.group(1).split(",")]
        return "[" + ", ".join(CITEMAP.get(k, k) for k in keys) + "]"

    s = re.sub(r"\\cite\{([^}]*)\}", sub_cite, s)
    return mp.prose_to_plain(s)


# ------------------------------------------------------------------ numbering
def assign_numbers(DOC):
    """Pre-pass so Table/Figure/Equation cross-references resolve identically
    in both renderers."""
    mp.REFMAP.clear()
    eq = tab = fig = 0
    for kind, payload in DOC:
        if kind == "eq" and payload[2]:
            eq += 1
            mp.REFMAP[payload[2]] = str(eq)
        elif kind == "table":
            tab += 1
        elif kind == "fig":
            fig += 1
    return eq, tab, fig


# ----------------------------------------------------------------------- DOCX
def emit_docx(DOC, out: Path) -> None:
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = "Times New Roman"
    st.font.size = Pt(10.5)
    for s in doc.sections:
        s.top_margin = s.bottom_margin = Inches(0.85)
        s.left_margin = s.right_margin = Inches(0.95)

    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(TITLE); r.bold = True; r.font.size = Pt(16)
    r.font.color.rgb = NAVY
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(SUBTITLE); r.font.size = Pt(10.5); r.italic = True
    r.font.color.rgb = ACCENT
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(AUTHORS); r.font.size = Pt(11.5)
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(AFFIL); r.font.size = Pt(9.5); r.italic = True
    doc.add_paragraph()

    sec = sub = eqn = tabn = fign = prop_n = 0

    for kind, payload in DOC:
        if kind == "abstract":
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            r = p.add_run("Abstract. "); r.bold = True; r.font.size = Pt(9.5)
            r2 = p.add_run(plain(payload)); r2.font.size = Pt(9.5)
            p.paragraph_format.space_after = Pt(6)
        elif kind == "keywords":
            p = doc.add_paragraph()
            r = p.add_run("Keywords: "); r.bold = True; r.font.size = Pt(9.5)
            r2 = p.add_run(plain(payload))
            r2.font.size = Pt(9.5); r2.italic = True
            doc.add_paragraph()
        elif kind == "h1":
            sec += 1; sub = 0
            h = doc.add_heading(f"{sec}  {payload}", level=1)
            for rr in h.runs:
                rr.font.color.rgb = NAVY; rr.font.size = Pt(13.5)
        elif kind == "h2":
            sub += 1
            h = doc.add_heading(f"{sec}.{sub}  {payload}", level=2)
            for rr in h.runs:
                rr.font.color.rgb = NAVY; rr.font.size = Pt(11.5)
        elif kind == "p":
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            r = p.add_run(plain(payload)); r.font.size = Pt(10.5)
            p.paragraph_format.space_after = Pt(5)
        elif kind == "box":
            head, body = payload
            t = doc.add_table(rows=1, cols=1)
            t.style = "Table Grid"
            c = t.rows[0].cells[0]
            mp.shade(c, "EAF1F8")
            c.text = ""
            pp = c.paragraphs[0]
            r = pp.add_run(plain(head) + "  ")
            r.bold = True; r.font.size = Pt(10); r.font.color.rgb = ACCENT
            r2 = pp.add_run(plain(body))
            r2.font.size = Pt(10); r2.italic = True
            doc.add_paragraph().paragraph_format.space_after = Pt(4)
        elif kind in ("bul", "enum"):
            for it in payload:
                p = doc.add_paragraph(
                    style="List Number" if kind == "enum" else "List Bullet")
                r = p.add_run(plain(it)); r.font.size = Pt(10)
                p.paragraph_format.space_after = Pt(3)
        elif kind == "prop":
            title, body = payload
            prop_n += 1
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            r = p.add_run(
                f"Proposition {prop_n} ({plain(title)}). ")
            r.bold = True; r.font.size = Pt(10.5)
            r2 = p.add_run(plain(body))
            r2.italic = True; r2.font.size = Pt(10.5)
            p.paragraph_format.left_indent = Inches(0.15)
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(4)
        elif kind == "proof":
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            r = p.add_run("Proof. "); r.italic = True; r.font.size = Pt(10.5)
            r2 = p.add_run(plain(payload) + " \u220e")
            r2.font.size = Pt(10.5)
            p.paragraph_format.left_indent = Inches(0.15)
            p.paragraph_format.space_after = Pt(6)
        elif kind == "eq":
            latex, eq_plain, lab = payload
            eqn += 1
            p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(eq_plain if eq_plain else mp.math_to_unicode(latex))
            r.font.name = "Cambria Math"; r.font.size = Pt(11)
            if lab:
                r2 = p.add_run(f"     ({eqn})"); r2.font.size = Pt(9.5)
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(6)
        elif kind == "table":
            cap, header, rows, widths = payload
            tabn += 1
            p = doc.add_paragraph()
            r = p.add_run(f"Table {tabn}. "); r.bold = True; r.font.size = Pt(9)
            r2 = p.add_run(plain(cap)); r2.font.size = Pt(9)
            p.paragraph_format.space_after = Pt(3)
            t = doc.add_table(rows=1, cols=len(header))
            t.style = "Table Grid"; t.alignment = WD_TABLE_ALIGNMENT.CENTER
            for i, hh in enumerate(header):
                c = t.rows[0].cells[i]; c.text = ""
                rr = c.paragraphs[0].add_run(plain(str(hh)))
                rr.bold = True; rr.font.size = Pt(7.8)
                mp.shade(c, "DDE5EE")
            for row in rows:
                cells = t.add_row().cells
                for i, v in enumerate(row):
                    cells[i].text = ""
                    txt = str(v)
                    bold = txt.startswith("\\textbf{")
                    rr = cells[i].paragraphs[0].add_run(plain(txt))
                    rr.font.size = Pt(7.8)
                    rr.bold = bold
            doc.add_paragraph().paragraph_format.space_after = Pt(6)
        elif kind == "fig":
            path, cap, width = payload
            fign += 1
            src = ROOT / path
            if src.exists():
                p = doc.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.add_run().add_picture(str(src), width=Inches(width))
            p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(f"Figure {fign}. "); r.bold = True; r.font.size = Pt(9)
            r2 = p.add_run(plain(cap)); r2.font.size = Pt(9)
            p.paragraph_format.space_after = Pt(8)
        elif kind == "pb":
            doc.add_page_break()
        elif kind == "bib":
            h = doc.add_heading("References", level=1)
            for rr in h.runs:
                rr.font.color.rgb = NAVY; rr.font.size = Pt(13.5)
            for i, (key, text) in enumerate(payload, 1):
                p = doc.add_paragraph()
                r = p.add_run(f"[{i}]  "); r.font.size = Pt(8.5); r.bold = True
                r2 = p.add_run(plain(text)); r2.font.size = Pt(8.5)
                p.paragraph_format.left_indent = Inches(0.35)
                p.paragraph_format.first_line_indent = Inches(-0.35)
                p.paragraph_format.space_after = Pt(2)
    doc.save(out)


# ---------------------------------------------------------------------- LaTeX
PREAMBLE = r"""% =====================================================================
%  """ + TITLE + r"""
%  """ + SUBTITLE + r"""
%
%  Compile:  pdflatex short_paper && bibtex short_paper
%            && pdflatex short_paper && pdflatex short_paper
%
%  Single column on purpose: the tables are wide and this is a short paper
%  meant to be read, not typeset to a venue limit. To move to a venue,
%  replace the \documentclass line:
%    Springer LNCS (ECML PKDD):  \documentclass{llncs}
%    ACM (KDD, FAccT):           \documentclass[sigconf]{acmart}
%    IEEE (ICDM):                \documentclass[conference]{IEEEtran}
% =====================================================================
\documentclass[11pt,a4paper]{article}

\usepackage[margin=0.95in]{geometry}
\usepackage{amsmath,amssymb,amsthm}
\usepackage{booktabs}
\usepackage{graphicx}
\usepackage{array}
\usepackage{caption}
\usepackage{enumitem}
\usepackage[hidelinks]{hyperref}
\usepackage{xcolor}
\usepackage{times}
\usepackage{tcolorbox}

\definecolor{navy}{HTML}{102540}
\definecolor{accent}{HTML}{1F4E79}

\captionsetup{font=small,labelfont=bf}
\captionsetup[table]{skip=4pt}
\setlength{\tabcolsep}{4pt}
\renewcommand{\arraystretch}{1.12}
\setlist{itemsep=2pt,topsep=3pt}

\newtheorem{proposition}{Proposition}

\newcommand{\Var}{\mathrm{Var}}

\title{\textbf{\color{navy}""" + TITLE + r"""}\\[4pt]
       \large\itshape\color{accent}""" + SUBTITLE + r"""}
\author{""" + AUTHORS + r"""\\ \small """ + AFFIL + r"""}
\date{}

\begin{document}
\maketitle
"""

TAIL = r"""
\bibliographystyle{plain}
\bibliography{references}

\end{document}
"""

# pdflatex refuses undeclared Unicode, so map the characters we actually emit
TEX_UNI = {
    "\u00d7": r"\(\times\)",
    "\u2014": "---",
    "\u2013": "--",
    "\u00b0": r"\(^\circ\)",
    "\u0394": r"\(\Delta\)",
    "\u03c1": r"\(\rho\)",
    "\u03bd": r"\(\nu\)",
    "\u03c9": r"\(\omega\)",
    "\u03bb": r"\(\lambda\)",
    "\u03c4": r"\(\tau\)",
    "\u2264": r"\(\leq\)",
    "\u2265": r"\(\geq\)",
    "\u2248": r"\(\approx\)",
    "\u2192": r"\(\rightarrow\)",
    "\u00b7": r"\(\cdot\)",
    "\u2026": r"\ldots{}",
    "\u201c": "``",
    "\u201d": "''",
    "\u2018": "`",
    "\u2019": "'",
    "\u00a0": " ",
    "\u2212": "-",
    "\u220e": r"\(\square\)",
}


def tex(s: str) -> str:
    """Make a prose/table string safe for pdflatex."""
    for k, v in TEX_UNI.items():
        s = s.replace(k, v)
    return s


def tex_table(cap, header, rows, label, colspec=None):
    ncol = len(header)
    if not isinstance(colspec, str):
        colspec = "l" + "r" * (ncol - 1)
    size = "\\footnotesize" if ncol >= 7 else "\\small"
    out = ["\\begin{table}[htbp]", "\\centering",
           f"\\caption{{{tex(cap)}}}", f"\\label{{{label}}}", size,
           f"\\begin{{tabular}}{{{colspec}}}", "\\toprule",
           " & ".join(tex(str(h)) for h in header) + " \\\\", "\\midrule"]
    for r in rows:
        out.append(" & ".join(tex(str(x)) for x in r) + " \\\\")
    out += ["\\bottomrule", "\\end{tabular}", "\\end{table}"]
    return "\n".join(out)


def emit_latex(DOC, out: Path, figdir: Path) -> None:
    L = [tex(PREAMBLE)]
    tabn = fign = 0
    for kind, payload in DOC:
        if kind == "abstract":
            L.append("\\begin{abstract}\n" + tex(payload) + "\n\\end{abstract}")
        elif kind == "keywords":
            L.append("\\noindent\\textbf{Keywords:} \\emph{" + tex(payload) + "}\n")
        elif kind == "h1":
            L.append("\\section{" + tex(payload) + "}")
        elif kind == "h2":
            L.append("\\subsection{" + tex(payload) + "}")
        elif kind == "p":
            L.append(tex(payload) + "\n")
        elif kind == "box":
            head, body = payload
            L.append("\\begin{tcolorbox}[colback=accent!6,colframe=accent!60,"
                     "boxrule=0.6pt,arc=2pt,left=6pt,right=6pt,top=4pt,"
                     "bottom=4pt]\n\\textbf{" + tex(head) + "}\\; \\emph{" + tex(body)
                     + "}\n\\end{tcolorbox}\n")
        elif kind == "bul":
            L.append("\\begin{itemize}")
            for it in payload:
                L.append("  \\item " + tex(it))
            L.append("\\end{itemize}")
        elif kind == "enum":
            L.append("\\begin{enumerate}")
            for it in payload:
                L.append("  \\item " + tex(it))
            L.append("\\end{enumerate}")
        elif kind == "prop":
            title, body = payload
            L.append("\\begin{proposition}[" + tex(title) + "]\n" + tex(body)
                     + "\n\\end{proposition}")
        elif kind == "proof":
            L.append("\\begin{proof}\n" + tex(payload) + "\n\\end{proof}")
        elif kind == "eq":
            latex, _plain, lab = payload
            if lab:
                L.append("\\begin{equation}\\label{" + lab + "}\n" + latex
                         + "\n\\end{equation}")
            else:
                L.append("\\begin{equation*}\n" + latex + "\n\\end{equation*}")
        elif kind == "table":
            cap, header, rows, spec = payload
            tabn += 1
            L.append(tex_table(cap, header, rows, f"tab:t{tabn}", spec))
        elif kind == "fig":
            path, cap, width = payload
            fign += 1
            name = Path(path).name
            src = ROOT / path
            dst = figdir / name
            if src.exists() and src.resolve() != dst.resolve():
                shutil.copy(src, dst)
            L.append(
                "\\begin{figure}[htbp]\n\\centering\n"
                f"\\includegraphics[width=\\linewidth]{{figures/{name}}}\n"
                f"\\caption{{{tex(cap)}}}\n\\label{{fig:f{fign}}}\n"
                "\\end{figure}")
        elif kind == "pb":
            L.append("\\clearpage")
        elif kind == "bib":
            bib = ["% Auto-generated; plain 'misc' entries so this compiles "
                   "anywhere.", ""]
            for key, text in payload:
                bib += ["@misc{" + key + ",", "  note = {" + tex(text) + "}", "}", ""]
            (out.parent / "references.bib").write_text("\n".join(bib))
    L.append(TAIL)
    out.write_text("\n".join(L))


# ----------------------------------------------------------------------- main
def main() -> int:
    figdir = HERE / "figures"
    figdir.mkdir(parents=True, exist_ok=True)

    V = load_values()
    DOC = build(V)
    build_citemap(DOC)
    assign_numbers(DOC)

    docx_out = HERE / "MTP_Short_Paper.docx"
    tex_out = HERE / "short_paper.tex"
    emit_docx(DOC, docx_out)
    emit_latex(DOC, tex_out, figdir)

    n_sec = sum(1 for k, _ in DOC if k == "h1")
    n_tab = sum(1 for k, _ in DOC if k == "table")
    n_fig = sum(1 for k, _ in DOC if k == "fig")
    n_eq = sum(1 for k, p in DOC if k == "eq")
    words = sum(len(plain(p).split())
                for k, p in DOC if k in ("p", "abstract"))

    (HERE / "README.md").write_text(f"""# Short Paper

Progress report for the conference paper. Shows the concept, the data, the
method and the measured results without the full paper's depth.

## Files

| File | What it is |
|---|---|
| `MTP_Short_Paper.docx` | Word version, open and read |
| `short_paper.tex` | LaTeX source, single column |
| `references.bib` | bibliography |
| `figures/` | all figures used |
| `content.py` | the content model (all numbers loaded from `outputs/`) |
| `make_short_paper.py` | renders both DOCX and LaTeX from `content.py` |
| `make_flow_figure.py` | draws `figures/fig_pipeline.png` |
| `validate_tex.py` | static checks on the `.tex` (no TeX install needed) |
| `verify_numbers.py` | re-derives every quoted number from the result files |
| `check_readability.py` | flags jargon and over-long sentences in the prose |

## Regenerate

```bash
.venv/bin/python -m short_paper.make_flow_figure   # pipeline diagram
.venv/bin/python -m short_paper.make_short_paper   # DOCX + LaTeX
```

## Check

```bash
.venv/bin/python -m short_paper.validate_tex       # LaTeX sanity
.venv/bin/python -m short_paper.verify_numbers     # 52 numbers vs source data
.venv/bin/python -m short_paper.check_readability  # jargon + sentence length
```

## Compile the PDF

```bash
cd short_paper
pdflatex short_paper && bibtex short_paper && pdflatex short_paper && pdflatex short_paper
```

No LaTeX locally? Upload this folder to Overleaf and it compiles unchanged.

## Statistics

{n_sec} sections, {n_tab} tables, {n_fig} figures, {n_eq} numbered equation,
~{words} words of prose.

## Where the numbers come from

Nothing in the paper is typed by hand. `content.py` reads:

- `outputs/table1_methods.csv` — main comparison
- `outputs/gap_isolation.csv` — per-gap ablation
- `outputs/fig4_horizon.csv` — horizon growth
- `outputs/robustness.csv` — seeds and utility unit
- `outputs/sweep_joint_grid.csv` — weight sweep
- `outputs/dataset_audit.json` — dataset attrition and graph properties
- `outputs/forecaster_results.json` — forecaster scores
- `outputs/phase2_driver_fleet.csv` — fleet composition
- `cache/distance.npz` — circuity is recomputed, not quoted

Re-run the experiments and the paper's numbers follow automatically.
""")

    print(f"wrote {docx_out}  ({docx_out.stat().st_size:,} bytes)")
    print(f"wrote {tex_out}  ({tex_out.stat().st_size:,} bytes)")
    print(f"wrote {HERE/'references.bib'}")
    print(f"wrote {HERE/'README.md'}")
    print(f"figures in {figdir}: {len(list(figdir.glob('*.png')))}")
    print(f"\n{n_sec} sections | {n_tab} tables | {n_fig} figures | "
          f"{n_eq} equations | ~{words} words prose")
    return 0


if __name__ == "__main__":
    sys.exit(main())
