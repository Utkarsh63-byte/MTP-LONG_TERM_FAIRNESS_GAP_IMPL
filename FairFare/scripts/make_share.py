"""Build a folder (and a zip) that runs FairFare on another computer.

FairFare needs three things from the thesis folder besides itself, so the package
holds all four side by side, exactly as here:

  FairFare/   the app: code, tests, data, models, results and the built web app
              (so Node.js is not needed)
  ltf/        the research code FairFare imports for every number
  cache/      the thesis's New York data (the New York city runs the research scenario)
  outputs/    the two thesis tables, only read when the offline results are rebuilt

plus a README for the recipient and install/run scripts (scripts/share/).

Left out: anything machine-specific or downloadable (.venv, node_modules, the raw
Chicago download), and our own working files that the app does not need: the
developer READMEs, TODO.md, docs/ (contracts, specs, handbook, study guide,
screenshots), the handbook generator and its test, and the developer scripts.

Run from FairFare/:
    PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/make_share.py
    PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/make_share.py --out ~/Desktop/FairFare_Share
"""
from __future__ import annotations

import argparse
import fnmatch
import shutil
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]           # FairFare/
ROOT = APP.parent                                   # the thesis folder
TEMPLATES = APP / "scripts" / "share"
CITIES = ("nyc", "chicago", "bengaluru")

# never shipped: machine-specific, downloadable, generated or personal
SKIP_NAMES = {".venv", "node_modules", "__pycache__", ".pytest_cache", ".vite", ".DS_Store",
              ".git"}
SKIP_GLOBS = ("*.pyc", "*.log")
SKIP_PATHS = {                                      # relative to FairFare/
    "data/raw",
    # our working files, not needed to run, test or rebuild the app
    "README.md", "TODO.md", ".gitignore", "docs", "frontend/README.md",
    "backend/fairfare/handbook", "backend/tests/test_handbook.py",
    "scripts/run.sh", "scripts/make_share.py", "scripts/share", "scripts/server_keys.py",
    "scripts/screenshots.mjs",
}
# packages only the handbook generator needs
SKIP_REQUIREMENTS = {"python-docx", "reportlab"}
THESIS_TABLES = ("table1_methods.csv", "table2_ablations.csv")
MARKER = ".fairfare_share"                          # marks a folder this script made


def _ignore(base: Path, skip_paths=frozenset()):
    def ignore(directory, names):
        rel = Path(directory).resolve().relative_to(base)
        out = set()
        for n in names:
            if n in SKIP_NAMES or any(fnmatch.fnmatch(n, g) for g in SKIP_GLOBS):
                out.add(n)
            elif (rel / n).as_posix() in skip_paths:
                out.add(n)
        return out
    return ignore


def check_app() -> list[str]:
    """What the package needs from FairFare/; returns the problems found."""
    problems = []
    dist = APP / "frontend" / "dist" / "index.html"
    if not dist.exists():
        problems.append("frontend/dist is missing: cd frontend && npx vite build")
    else:
        newer = [p for p in (APP / "frontend" / "src").rglob("*")
                 if p.is_file() and p.stat().st_mtime > dist.stat().st_mtime]
        if newer:
            problems.append(f"frontend/dist is older than {newer[0].relative_to(APP)}: "
                            f"cd frontend && npx vite build")
    for c in CITIES:
        b = APP / "data" / "bundles" / c
        if not (b / "meta.json").exists():
            problems.append(f"no {c} bundle (python -m fairfare.cities build {c})")
        if c != "nyc" and not (b / "trips.parquet").exists():
            problems.append(f"no {c} trips.parquet (python -m fairfare.cities build {c})")
        for f in ("brp.npz", "kang.npz", "ours.npz", "omegas.json"):
            if not (APP / "data" / "models" / c / f).exists():
                problems.append(f"no {c} model {f} (python -m fairfare.training {c})")
        if not (APP / "data" / "results" / c / "methods.csv").exists():
            problems.append(f"no {c} results (python -m fairfare.experiments {c})")
    for f in ("nodes.csv", "trips.parquet", "distance.npz", "traveltime.npz", "demand.npz"):
        if not (ROOT / "cache" / f).exists():
            problems.append(f"the thesis cache has no {f}")
    if not (ROOT / "ltf" / "__init__.py").exists():
        problems.append("the research code ltf/ is missing")
    return problems


def _size(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def build(out: Path, make_zip: bool = True) -> dict:
    problems = check_app()
    if problems:
        raise SystemExit("cannot build the package:\n  " + "\n  ".join(problems))
    out = out.resolve()
    sources = (APP, ROOT / "ltf", ROOT / "cache", ROOT / "outputs")
    if out in APP.parents or any(out == s or s in out.parents for s in sources):
        raise SystemExit(f"choose a new folder outside FairFare/, ltf/, cache/ and outputs/: {out}")
    if out.exists():
        if not (out / MARKER).exists():           # only ever replace an earlier package
            raise SystemExit(f"{out} exists and is not a FairFare package; choose another --out")
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / MARKER).write_text("FairFare share package (scripts/make_share.py)\n")

    shutil.copytree(APP, out / "FairFare", ignore=_ignore(APP, SKIP_PATHS))
    req = out / "FairFare" / "requirements.txt"
    lines = [ln for ln in req.read_text().splitlines()
             if ln.split("==")[0].strip() not in SKIP_REQUIREMENTS and "handbook" not in ln]
    req.write_text("\n".join(lines) + "\n")
    shutil.copytree(ROOT / "ltf", out / "ltf", ignore=_ignore(ROOT / "ltf"))
    shutil.copytree(ROOT / "cache", out / "cache", ignore=_ignore(ROOT / "cache"))
    (out / "outputs").mkdir()
    for name in THESIS_TABLES:
        src = ROOT / "outputs" / name
        if src.exists():
            shutil.copy2(src, out / "outputs" / name)

    for t in sorted(TEMPLATES.iterdir()):
        if not t.is_file() or t.name.startswith("."):
            continue
        dst = out / t.name
        if t.suffix == ".bat":                     # Windows wants CRLF line endings
            dst.write_bytes(t.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        else:
            shutil.copy2(t, dst)
        if t.suffix == ".sh":
            dst.chmod(0o755)

    info = {"folder": str(out), "folder_mb": round(_size(out) / 1e6, 1)}
    if make_zip:
        z = out.with_suffix(".zip")
        _zip(out, z)
        info["zip"] = str(z)
        info["zip_mb"] = round(z.stat().st_size / 1e6, 1)
    return info


def _zip(folder: Path, dest: Path) -> None:
    """Zip `folder` (as its own top-level folder), keeping file modes, without the marker."""
    import zipfile

    tmp = dest.with_suffix(".zip.part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(folder.rglob("*")):
            if p.name == MARKER and p.parent == folder:
                continue
            arc = Path(folder.name) / p.relative_to(folder)
            if p.is_dir():
                zf.write(p, arc.as_posix() + "/")
            elif p.is_file():
                zf.write(p, arc.as_posix())
    tmp.replace(dest)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Package FairFare to run on another computer")
    ap.add_argument("--out", type=Path, default=ROOT / "FairFare_Share",
                    help="package folder (default: FairFare_Share next to FairFare/)")
    ap.add_argument("--no-zip", action="store_true", help="only the folder, no zip")
    args = ap.parse_args(argv)
    for k, v in build(args.out, make_zip=not args.no_zip).items():
        print(f"{k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
