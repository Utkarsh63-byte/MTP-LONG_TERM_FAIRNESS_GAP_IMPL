"""Check "Interview Speak.docx" and "Interview Speak.pdf".

Independent of the builder: re-reads both files, confirms the PDF says the same
thing as the DOCX, and re-derives every spoken number from outputs/*.csv.

Run:  PYTHONDONTWRITEBYTECODE=1 .venv/bin/python MTP_Interview_Preparation/verify_interview_speak.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pandas as pd
from docx import Document
from pypdf import PdfReader

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "outputs"
DOCX = HERE / "Interview Speak.docx"
PDF = HERE / "Interview Speak.pdf"

BLOCKS = ["Opening", "The real-world problem", "Why I chose this, and my base paper",
          "A simple example", "The gaps I found", "My solution",
          "How I built it - the pipeline", "The results", "What is new - the novelty",
          "How it helps in real life", "Limits and next steps", "Closing line"]
MUST_COVER = {  # topic the user asked for -> phrase that must be spoken
    "why I made it": "I chose this topic because",
    "real-world problem": "is the app paying everyone fairly for their time?",
    "relatable example": "Ramesh works sixty hours a week",
    "gaps": "I found two gaps",
    "access-to-work example": "Mohan and Sohan",
    "solution": "I kept the same learning system but changed its goal",
    "pipeline": "Here is how I built it, step by step",
    "results": "where 1.00 means perfectly equal",
    "novelty": "So what is new?",
    "real-life use": "How does this help in real life?",
    "limitations": "My work has limits",
    "closing line": "equal weekly earnings are not equal pay",
}


def words(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'.,%\-]*", text))


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


def main() -> int:
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok &= bool(cond)
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))

    print("-- files --")
    check("Interview Speak.docx exists", DOCX.exists(),
          f"{DOCX.stat().st_size / 1024:.0f} KB" if DOCX.exists() else "")
    check("Interview Speak.pdf exists", PDF.exists(),
          f"{PDF.stat().st_size / 1024:.0f} KB" if PDF.exists() else "")

    d = Document(DOCX)
    paras = d.paragraphs
    dtext = norm("\n".join([p.text for p in paras]
                           + [c.text for t in d.tables for r in t.rows for c in r.cells]))
    pdf = PdfReader(str(PDF))
    ptext = norm(" ".join(pg.extract_text() or "" for pg in pdf.pages))
    check("PDF has pages", len(pdf.pages) > 0, f"{len(pdf.pages)} pages")
    fonts = set()
    for pg in pdf.pages:
        res = pg.get("/Resources") or {}
        for f in (res.get("/Font") or {}).values():
            fonts.add(str(f.get_object().get("/BaseFont")))
    check("PDF fonts embedded (TrueType subset)", any("+" in f for f in fonts),
          ", ".join(sorted(fonts)))

    print("\n-- the speech --")
    start = next(i for i, p in enumerate(paras) if p.text == "The speech")
    end = next(i for i, p in enumerate(paras) if p.text.startswith("Cue card"))
    speech = [p.text for p in paras[start:end] if p.runs
              and p.runs[0].font.size is not None and p.runs[0].font.size.pt == 13]
    n = sum(words(s) for s in speech)
    check("speech is 6-7 minutes at a normal pace (780-910 words)", 780 <= n <= 910,
          f"{n} words = {n / 130:.1f} min at 130 wpm, {n / 120:.1f} min at 120 wpm")
    heads = [p.text for p in paras if p.style.name.startswith("Heading")]
    for i, b in enumerate(BLOCKS, 1):
        check(f"block {i}: {b}", any(h.startswith(f"{i}. {b}") for h in heads))
    joined = norm(" ".join(speech))
    for topic, phrase in MUST_COVER.items():
        check(f"covers {topic}", phrase in joined)
    sents = [s for s in re.split(r"(?<=[.!?])\s+", joined) if s]
    longest = max(words(s) for s in sents)
    avg = n / len(sents)
    check("short sentences for memorising (avg <= 16, max <= 32 words)",
          avg <= 16 and longest <= 32, f"avg {avg:.1f}, longest {longest}")
    jargon = [w for w in ("variance", "MOMAQL", "scalarisation", "Markov", "utilisation",
                          "omega", "lambda", "ablation") if w.lower() in joined.lower()]
    check("no technical jargon in the spoken text", not jargon, ", ".join(jargon))

    print("\n-- PDF says the same as the DOCX --")
    missing = [s for s in speech if norm(s)[:60] not in ptext]
    check("every speech paragraph appears in the PDF", not missing,
          f"{len(speech) - len(missing)}/{len(speech)} found")
    check("no leftover markup", "**" not in dtext and "**" not in ptext)

    print("\n-- spoken numbers re-derived from the result files --")
    t1 = pd.read_csv(OUT / "table1_methods.csv").set_index("method")
    a = json.loads((OUT / "dataset_audit.json").read_text())
    fl = pd.read_csv(OUT / "phase2_driver_fleet.csv")
    k, o = t1.loc["Kang et al. (reproduced)"], t1.loc["Ours (Gap 1+2)"]
    prior = t1.drop(index="Ours (Gap 1+2)")
    checks = {
        "12 million raw trips": (round(a["raw_rows"] / 1e6) == 12, "about 12 million"),
        "10 million cleaned": (round(a["kept_rows"] / 1e6) == 10, "about 10 million"),
        "87 areas": (a["n_nodes"] == 87, "87 small areas"),
        "200 drivers": (len(fl) == 200, "200 virtual drivers"),
        "76 / 124 split": ((fl.group == "full-time").sum() == 76, "76 full-time and 124"),
        "62% premium": (round((k.rate_group_ratio - 1) * 100) == 62, "62 percent more"),
        "62-91% range": (round((prior.rate_group_ratio.max() - 1) * 100) == 91,
                         "from 62 to 91 percent"),
        "ratio 0.97": (f"{o.rate_group_ratio:.2f}" == "0.97", "the ratio is 0.97"),
        "gap fell > 99%": ((1 - o.rate_var_between / k.rate_var_between) > 0.99,
                           "more than 99 percent"),
        "access unfairness fell > 1/3": ((1 - o.util_var / k.util_var) > 1 / 3
                                         and (1 - o.util_adj_var / k.util_adj_var) > 1 / 3,
                                         "more than one third"),
        "cost < 1%": (abs(o.total_utility / k.total_utility - 1) < 0.01,
                      "less than one percent of total value"),
    }
    for name, (cond, phrase) in checks.items():
        check(f"{name} (data ok and spoken as '{phrase}')", cond and phrase in joined)

    print("\nALL CHECKS PASSED" if ok else "\nSOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
