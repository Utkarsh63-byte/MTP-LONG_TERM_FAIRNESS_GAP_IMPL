"""Check the generated guide against the request and against the result files.

Independent of the builder: this does not import guide_data or the part_*
modules. It re-reads the DOCX and re-derives headline numbers straight from
outputs/*.csv, then confirms each formatted value appears in the document.

Run:  PYTHONDONTWRITEBYTECODE=1 .venv/bin/python MTP_Interview_Preparation/verify_guide.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pandas as pd
from docx import Document

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "outputs"
DOCX = HERE / "MTP_Research_Interview_Guide.docx"

REQUIRED_HEADINGS = [
    "Part A - What to practise",
    "A1. The 6-7 minute interview speech",
    "A2. Quick revision sheet",
    "A3. Numbers card",
    "Part B - Detailed technical reference",
    "B1. The real-world problem and why it matters",
    "B2. Literature review and the exact research gaps",
    "B3. Baseline method and proposed method",
    "B4. The key equations, explained simply",
    "B5. The complete research workflow, with a running example",
    "B6. The technical implementation pipeline",
    "B7. Experiments, metrics, results and comparisons",
    "B8. Interview questions and answers",
    "B9. Research gap-to-implementation mapping",
    "B10. Issues and uncertainties to clarify before the interview",
    "B11. Sources checked for this guide",
    "Glossary of terms in simple English",
]
SPEECH_PARTS = ["Part 1 - Introduction", "Part 2 - The real-world problem",
                "Part 3 - Literature review", "Part 4 - Proposed approach",
                "Part 5 - Technical implementation", "Part 6 - Experiments and results",
                "Part 7 - Contribution, limitations"]
MAPPING_HEADER = ["Research gap", "Evidence for the gap", "Proposed change",
                  "Implementation location", "Evaluation method", "Actual finding"]


def words(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'.,%\-–]*", text))


def main() -> int:
    ok = True

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal ok
        ok &= bool(cond)
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))

    print(f"file: {DOCX}")
    check("file exists", DOCX.exists(), f"{DOCX.stat().st_size / 1e6:.2f} MB" if DOCX.exists() else "")
    d = Document(DOCX)
    paras = d.paragraphs
    heads = [(p.style.name, p.text.strip()) for p in paras if p.style.name.startswith("Heading")]
    head_txt = [t for _, t in heads]
    cells = [c.text for t in d.tables for r in t.rows for c in r.cells]
    full = "\n".join([p.text for p in paras] + cells)

    print("\n-- required sections --")
    for h in REQUIRED_HEADINGS:
        check(h, any(t.startswith(h) for t in head_txt))
    pos = [next(i for i, t in enumerate(head_txt) if t.startswith(h)) for h in REQUIRED_HEADINGS]
    check("sections appear in order", pos == sorted(pos))

    print("\n-- the speech --")
    start = next(i for i, p in enumerate(paras) if p.text.startswith("A1. The 6-7 minute"))
    end = next(i for i, p in enumerate(paras) if p.text.startswith("Total:") and i > start)
    block = paras[start:end]
    found_parts = [h for h in SPEECH_PARTS if any(p.text.startswith(h) for p in block)]
    check("all 7 speech parts present", len(found_parts) == 7, f"{len(found_parts)}/7")
    speech = [p.text for p in block if not p.style.name.startswith("Heading")
              and p.runs and p.runs[0].font.size is not None and p.runs[0].font.size.pt == 12]
    n = sum(words(t) for t in speech)
    check("speech length 750-900 words", 750 <= n <= 900, f"{n} words, "
          f"{n / 130:.1f} min at 130 wpm, {n / 120:.1f} min at 120 wpm")
    transitions = ["To address these gaps", "Finally, I evaluated the approach"]
    check("uses the requested transitions", all(t in " ".join(speech) for t in transitions))
    long_sent = [s for s in re.split(r"(?<=[.!?])\s+", " ".join(speech)) if words(s) > 32]
    check("no very long sentences in the speech (>32 words)", not long_sent,
          f"{len(long_sent)} found")

    print("\n-- questions, tables, figures --")
    qs = [p.text for p in paras if re.match(r"Q\d+\. ", p.text)]
    check("at least 20 interview questions", len(qs) >= 20, f"{len(qs)} questions")
    tough = [q for q in qs if any(w in q for w in ("tune", "leakage", "simulated",
                                                   "really their", "significant"))]
    check("includes difficult follow-ups", len(tough) >= 4, f"{len(tough)}")
    headers = [[c.text.strip() for c in t.rows[0].cells] for t in d.tables]
    check("gap-to-implementation table has the six requested columns",
          MAPPING_HEADER in headers)
    n_img = len(d.inline_shapes)
    check("figures embedded (>= 5)", n_img >= 5, f"{n_img} images")
    check("no leftover markup (** or __)", "**" not in full and "__" not in full)
    five = ["1. Per hour, not per week.", "2. The headline is the ratio:",
            "3. Like-for-like comparison:", "4. Be honest about the weak parts:",
            "5. Know the caveats in B10"]
    check("revision sheet lists the five key points",
          "Five points to remember during the interview" in full
          and all(s in full for s in five))
    landscape = [s for s in d.sections if s.page_width > s.page_height]
    check("wide tables placed in a landscape section", len(landscape) >= 1,
          f"{len(landscape)} landscape section(s)")
    # Word is strict about child order inside cell properties (CT_TcPr sequence)
    seq = ["tcW", "gridSpan", "vMerge", "tcBorders", "shd", "noWrap", "tcMar", "vAlign"]
    bad = 0
    for tcPr in d.element.body.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tcPr"):
        names = [ch.tag.split("}")[1] for ch in tcPr]
        idx = [seq.index(n) for n in names if n in seq]
        bad += idx != sorted(idx) or len(set(names)) != len(names)
    check("cell properties in schema order (opens cleanly in Word)", bad == 0,
          f"{bad} cells out of order")

    print("\n-- numbers re-derived from the result files --")
    t1 = pd.read_csv(OUT / "table1_methods.csv").set_index("method")
    rob = pd.read_csv(OUT / "robustness.csv").set_index("method")
    iso = pd.read_csv(OUT / "gap_isolation.csv").set_index("method")
    hz = pd.read_csv(OUT / "fig4_horizon.csv")
    sw = pd.read_csv(OUT / "sweep_joint_grid.csv")
    a = json.loads((OUT / "dataset_audit.json").read_text())
    fc = json.loads((OUT / "forecaster_results.json").read_text())
    k = t1.loc["Kang et al. (reproduced)"]
    o = t1.loc["Ours (Gap 1+2)"]
    prior = t1.drop(index="Ours (Gap 1+2)")
    hk = hz[hz.method == "Kang et al. (reproduced)"].sort_values("days")
    km = rob.loc["Kang et al. (totals) [distance]"]
    lo = ["rate_var", "rate_var_between", "util_var", "util_normalised", "n_idle_drivers"]
    dom_main = int(sw.apply(lambda r: r.total_utility > k.total_utility
                            and all(r[c] <= k[c] for c in lo), axis=1).sum())
    dom_match = int(sw.apply(lambda r: r.total_utility > km.total_utility
                             and all(r[c] <= km[c] for c in lo), axis=1).sum())
    expect = {
        "raw rows": f"{a['raw_rows']:,}",
        "kept rows": f"{a['kept_rows']:,}",
        "nodes": f"{a['n_nodes']} nodes",
        "travel-time ratio": f"{a['ratio_median']:.2f}x",
        "base ratio": f"{k.rate_group_ratio:.2f}",
        "my ratio": f"{o.rate_group_ratio:.2f}",
        "prior ratio range": f"{prior.rate_group_ratio.min():.2f}-{prior.rate_group_ratio.max():.2f}",
        "between cut": f"{100 * (o.rate_var_between / k.rate_var_between - 1):+.1f}%",
        "rate var cut": f"{100 * (o.rate_var / k.rate_var - 1):+.1f}%",
        "util var cut": f"{100 * (o.util_var / k.util_var - 1):+.1f}%",
        "util adj cut": f"{100 * (o.util_adj_var / k.util_adj_var - 1):+.1f}%",
        "gini cut": f"{100 * (o.gini_rate / k.gini_rate - 1):+.1f}%",
        "utility change": f"{100 * (o.total_utility / k.total_utility - 1):+.1f}%",
        "base utility": f"{k.total_utility:,.0f}",
        "my utility": f"{o.total_utility:,.0f}",
        "base Var(total)": f"{k.fairness_total_var:,.0f}",
        "my Var(total)": f"{o.fairness_total_var:,.0f}",
        "horizon day 7": f"{hk.rate_var_between.iloc[-1]:.4f}",
        "horizon growth": f"{hk.rate_var_between.iloc[-1] / hk.rate_var_between.iloc[0]:.1f}x",
        "money FT base": f"${rob.loc['Kang et al. (totals) [money]'].rate_full_time:.2f}",
        "money PT mine": f"${rob.loc['Ours (Gap 1+2) [money]'].rate_part_time:.2f}",
        "gap 1b alone ratio": f"{iso.loc['2. Paper + Gap 1b only'].rate_group_ratio:.2f}",
        "sweep dominance (reported)": f"{dom_main} of 20",
        "sweep dominance (matched)": f"only {dom_match} does",
        "forecaster mse": f"{fc['demand_mse_counts']:.2f}",
        "forecaster naive": f"{fc['baseline_mse_counts']:.2f}",
    }
    for name, s in expect.items():
        check(f"{name}: '{s}'", s in full)

    print("\n-- summary --")
    print(f"  headings: {len(heads)}, tables: {len(d.tables)}, images: {n_img}, "
          f"questions: {len(qs)}, speech words: {n}, document words: {words(full):,}")
    print("ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
