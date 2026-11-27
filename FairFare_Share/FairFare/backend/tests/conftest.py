"""Shared test setup.

* Makes `fairfare` importable (which also puts the research root on sys.path
  so `ltf` resolves to the research code, read-only).
* Fails the whole session if any research file changes while tests run.
* Provides a tiny synthetic city bundle, built once per session, that every
  test suite can use instead of a real city.
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import pytest  # noqa: E402

import fairfare  # noqa: E402,F401  (puts the research root on sys.path)
from fairfare.paths import RESEARCH_ROOT  # noqa: E402

logging.getLogger("ltf").setLevel(logging.WARNING)

_WATCH_DIRS = ["ltf", "cache", "outputs", "scripts", "short_paper",
               "MTP_Interview_Preparation", "dataset"]


def _snapshot() -> dict[str, tuple[int, int]]:
    snap: dict[str, tuple[int, int]] = {}
    for name in _WATCH_DIRS:
        root = RESEARCH_ROOT / name
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if "__pycache__" in p.parts or p.name == ".DS_Store" or not p.is_file():
                continue
            st = p.stat()
            snap[str(p)] = (st.st_size, st.st_mtime_ns)
    for p in RESEARCH_ROOT.iterdir():
        if p.is_file() and p.name != ".DS_Store":
            st = p.stat()
            snap[str(p)] = (st.st_size, st.st_mtime_ns)
    return snap


@pytest.fixture(scope="session", autouse=True)
def research_folder_untouched():
    """Every test session must leave the research project byte-for-byte alone."""
    before = _snapshot()
    yield
    after = _snapshot()
    changed = sorted(k for k in set(before) | set(after)
                     if before.get(k) != after.get(k))
    assert not changed, f"research files changed during tests: {changed[:10]}"


@pytest.fixture(scope="session")
def tiny_bundle_path(tmp_path_factory) -> Path:
    """A 6-zone, 2-week synthetic city. Builds in about a second."""
    from fairfare.testing import make_tiny_bundle
    return make_tiny_bundle(tmp_path_factory.mktemp("tiny") / "tiny")


@pytest.fixture(scope="session")
def tiny_bundle(tiny_bundle_path):
    from fairfare.bundle import load_bundle_from_path
    return load_bundle_from_path(tiny_bundle_path)
