"""Build MTP_Research_Interview_Guide.docx.

Run from the project root:
    PYTHONDONTWRITEBYTECODE=1 .venv/bin/python MTP_Interview_Preparation/make_interview_guide.py

Reads the project's result files (read-only) and writes only inside
MTP_Interview_Preparation/: the DOCX and three diagrams in figures/.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import guide_data  # noqa: E402
import guide_figures  # noqa: E402
import part_a  # noqa: E402
import part_b1_b4  # noqa: E402
import part_b5_b7  # noqa: E402
import part_b8_b11  # noqa: E402
from guide_docx import Guide  # noqa: E402

OUT_DOCX = HERE / "MTP_Research_Interview_Guide.docx"


def main() -> int:
    V = guide_data.load()
    F = guide_figures.build_all(V)
    G = Guide(footer_text="MTP Research Interview Guide - Utkarsh Pandey")

    # Part A - practise
    part_a.build(G, V)

    # Part B - understand
    part_b1_b4.b1_problem(G, V)
    G.page_break()
    part_b1_b4.b2_literature(G, V)
    G.page_break()
    part_b1_b4.b3_method(G, V, F)
    G.page_break()
    part_b1_b4.b4_equations(G, V)
    G.page_break()
    part_b5_b7.b5_workflow(G, V, F)
    G.page_break()
    part_b5_b7.b6_pipeline(G, V, F)
    G.page_break()
    part_b5_b7.b7_results(G, V, F)
    G.page_break()
    n_q = part_b8_b11.b8_qa(G, V)
    part_b8_b11.b9_mapping(G, V)          # opens a landscape section
    part_b8_b11.b10_issues(G, V)          # closes it, back to portrait
    part_b8_b11.b11_sources(G, V)
    part_b8_b11.glossary(G)

    G.save(OUT_DOCX)
    print(f"wrote {OUT_DOCX}")
    print(f"  speech words: {part_a.speech_word_count(V)}")
    print(f"  questions: {n_q}, figures: {G.n_fig}, captioned tables: {G.n_tab}")
    for k, p in F.items():
        print(f"  figure {k}: {p.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
