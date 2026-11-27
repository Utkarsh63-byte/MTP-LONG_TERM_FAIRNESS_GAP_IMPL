"""Readability sweep over the generated short paper.

Flags technical vocabulary left in the running prose and reports sentence
length, so the paper stays readable to someone outside the field.

Run:  .venv/bin/python -m short_paper.check_readability
"""
from __future__ import annotations

import re
import statistics
import sys
from pathlib import Path

from docx import Document

HERE = Path(__file__).resolve().parent

# words a reader outside the field would stumble on
JARGON = [
    "variance", "utility", "occupancy", "normalis", "normaliz", "marginal",
    "artefact", "denominator", "tensor", "decomposition", "ablation",
    "Pareto", "MOMAQL", "epoch", "allocator", "offered load", "stochastic",
    "scalaris", "instantiate", "knife-edge", "mutually", "unsatisfiable",
    "concurrency", "discretis", "augment", "calibrat", "coefficient",
]


def main() -> int:
    d = Document(HERE / "MTP_Short_Paper.docx")
    prose = [
        p.text for p in d.paragraphs
        if p.text.strip()
        and not p.text.startswith(("Table ", "Figure ", "["))
        and not p.style.name.startswith("Heading")
        and not p.text.startswith(("Keywords:",))
    ]
    body = " ".join(prose)

    print("technical words still in the running prose:")
    hits = [(j, len(re.findall(j, body, re.I))) for j in JARGON]
    hits = [(j, n) for j, n in hits if n]
    if hits:
        for j, n in sorted(hits, key=lambda t: -t[1]):
            print(f"  {j:16s} x{n}")
    else:
        print("  (none)")

    sents = [s.strip() for s in re.split(r"(?<=[.!?]) +", body)
             if len(s.strip()) > 1]
    lens = [len(s.split()) for s in sents]
    print()
    print(f"paragraphs       : {len(prose)}")
    print(f"sentences        : {len(sents)}")
    print(f"words            : {len(body.split())}")
    print(f"mean words/sent  : {statistics.mean(lens):.1f}")
    print(f"median           : {statistics.median(lens):.0f}")
    print(f"longest          : {max(lens)} words")
    over = [s for s, n in zip(sents, lens) if n > 45]
    print()
    if over:
        print(f"sentences over 45 words ({len(over)}):")
        for s in over:
            print(f"  - {s}")
    else:
        print("no sentence runs over 45 words")
    return 0


if __name__ == "__main__":
    sys.exit(main())
