"""FairFare Algorithm Handbook: a revision guide built by code.

* :mod:`.content` computes every number and assembles one document model
  (headings, paragraphs, tables, formulas, charts, questions).
* :mod:`.charts` lays bar charts out once and draws them with reportlab
  (vector, for the PDF) or Pillow (PNG, for the DOCX).
* :mod:`.pdf` and :mod:`.word` render the model; :mod:`.make` writes both files
  to ``FairFare/docs/handbook/``.

Run from ``FairFare/backend``:  ``../.venv/bin/python -m fairfare.handbook.make``
"""
from __future__ import annotations

__all__ = ["build"]


def build(out_dir=None, formats=("pdf", "docx")) -> dict:
    """Build the handbook (see :func:`fairfare.handbook.make.build`)."""
    from .make import build as _build

    return _build(out_dir=out_dir, formats=formats)
