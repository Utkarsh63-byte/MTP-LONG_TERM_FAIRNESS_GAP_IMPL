"""Build the FairFare Algorithm Handbook (PDF and DOCX).

    cd FairFare/backend
    PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/python -m fairfare.handbook.make
    PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/python -m fairfare.handbook.make --only pdf

Writes ``FairFare/docs/handbook/FairFare_Algorithm_Handbook.pdf`` and ``.docx``.
:func:`build` takes any folder (the tests use a temporary one); the command line
only writes inside ``FairFare/``.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .. import paths

OUT_DIR = paths.APP_ROOT / "docs" / "handbook"
PDF_NAME = "FairFare_Algorithm_Handbook.pdf"
DOCX_NAME = "FairFare_Algorithm_Handbook.docx"


def build(out_dir=None, formats=("pdf", "docx"), doc=None) -> dict:
    """Compute the content once and render the requested formats into `out_dir`.

    Returns ``doc`` (the content model), ``sections`` (part titles), and for the
    PDF ``pdf``, ``pages``, ``outline``, ``rendered_text``; for the DOCX ``docx``
    and ``docx_info``.
    """
    from .content import build_content

    out = Path(out_dir) if out_dir is not None else OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    doc = doc if doc is not None else build_content()
    res = {"doc": doc, "sections": doc.section_titles(), "out_dir": out}
    if "pdf" in formats:
        from .pdf import build_pdf

        info = build_pdf(doc, out / PDF_NAME)
        res.update(pdf=info["path"], pages=info["pages"], outline=info["outline"],
                   rendered_text=info["rendered_text"])
    if "docx" in formats:
        from .word import build_docx

        info = build_docx(doc, out / DOCX_NAME)
        res.update(docx=info["path"], docx_info=info)
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the FairFare Algorithm Handbook")
    ap.add_argument("--out", type=Path, default=OUT_DIR,
                    help="output folder inside FairFare/ (default docs/handbook)")
    ap.add_argument("--only", choices=["pdf", "docx"], default=None)
    args = ap.parse_args(argv)
    out = args.out.resolve()
    if paths.APP_ROOT.resolve() not in (out, *out.parents):
        ap.error(f"--out must be inside {paths.APP_ROOT}")
    res = build(out_dir=out, formats=(args.only,) if args.only else ("pdf", "docx"))
    for key in ("pdf", "docx"):
        if key in res:
            print(f"wrote {res[key]}")
    if "pages" in res:
        print(f"PDF pages: {res['pages']}")
    print("sections: " + " | ".join(res["sections"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
