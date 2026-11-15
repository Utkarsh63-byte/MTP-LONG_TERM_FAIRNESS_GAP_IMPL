"""Every number the study guide prints, read or computed from the project itself.

Nothing here writes a file. The research folder (``../ltf``, ``../outputs``) is only
read; bytecode writing is off so no ``__pycache__`` appears anywhere.
"""
from __future__ import annotations

import ast
import csv
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
APP = HERE.parents[1]                       # FairFare/
BACKEND = APP / "backend"
FRONTEND = APP / "frontend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import fairfare  # noqa: E402  (puts the research root on sys.path, read-only)
from fairfare import paths, quiet_research_logs  # noqa: E402

CITY_IDS = ["nyc", "chicago", "bengaluru"]
GROUP_NAMES = {0: "full-time", 1: "part-time", 2: "in-between"}


def _git(*args) -> str:
    try:
        return subprocess.run(["git", *args], cwd=APP, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def _read_csv(path: Path) -> list[dict]:
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def _num(x):
    if x is None:
        return None
    s = str(x).strip()
    if s == "" or s.lower() in ("nan", "none", "inf", "-inf"):
        return None
    try:
        return float(s)
    except ValueError:
        return s


def _results(cid: str) -> tuple[dict, list[str]]:
    rows = _read_csv(paths.RESULTS / cid / "methods.csv")
    out, order = {}, []
    for r in rows:
        aid = r["algorithm"]
        order.append(aid)
        out[aid] = {k: (v if k in ("algorithm", "name", "family", "method") else _num(v))
                    for k, v in r.items()}
    return out, order


def _fleet_groups(cid: str, meta: dict) -> dict:
    """Drivers per group in the test-week fleet."""
    if meta.get("pipeline") == "research":
        f = paths.RESEARCH_ROOT / "outputs" / "phase2_driver_fleet.csv"
        if f.exists():
            rows = _read_csv(f)
            names = [r["group"] for r in rows]
            return {"full-time": names.count("full-time"), "part-time": names.count("part-time"),
                    "in-between": 0}
        return {}
    import numpy as np
    z = np.load(paths.bundle_dir(cid) / "fleet.npz")
    g = z["group"]
    return {GROUP_NAMES[int(k)]: int((g == k).sum()) for k in (0, 1, 2)}


def _windows(meta: dict) -> list:
    """Where a live session would start for three example local times."""
    from fairfare.sim.adapter import live_window
    tz = ZoneInfo(meta["timezone"])
    out = []
    for when in (datetime(2026, 11, 13, 18, 0, tzinfo=tz), datetime(2026, 11, 15, 11, 0, tzinfo=tz),
                 datetime(2026, 11, 16, 9, 30, tzinfo=tz)):
        w = live_window(meta, when)
        data_t = datetime.fromisoformat(w.start) + timedelta(seconds=w.start_t)
        out.append(SimpleNamespace(local=when, start=w.start, end=w.end, start_t=w.start_t,
                                   data_time=data_t))
    return out


def _thesis_tables() -> dict:
    out = {}
    for key, name in (("table1", "table1_methods.csv"), ("table2", "table2_ablations.csv")):
        f = paths.RESEARCH_ROOT / "outputs" / name
        if f.exists():
            out[key] = [{k: (v if k == "method" else _num(v)) for k, v in r.items()}
                        for r in _read_csv(f)]
    return out


def _requirements() -> list[tuple[str, str]]:
    out = []
    for line in (APP / "requirements.txt").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, _, ver = line.partition("==")
        out.append((name.strip(), ver.strip() or "latest"))
    return out


def _package_json() -> dict:
    return json.loads((FRONTEND / "package.json").read_text())


def _installed_versions(names) -> dict:
    from importlib.metadata import PackageNotFoundError, version
    out = {}
    for n in names:
        try:
            out[n] = version(n)
        except PackageNotFoundError:
            out[n] = None
    return out


def _backend_tests() -> list[tuple[str, int, str]]:
    out = []
    for f in sorted((BACKEND / "tests").glob("test_*.py")):
        tree = ast.parse(f.read_text())
        doc = (ast.get_docstring(tree) or "").strip().split("\n")[0]
        n = sum(1 for x in ast.walk(tree)
                if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef)) and x.name.startswith("test_"))
        out.append((f.name, n, doc))
    return out


def _frontend_tests() -> list[tuple[str, int]]:
    out = []
    for f in sorted((FRONTEND / "src").rglob("*.test.jsx")):
        n = len(re.findall(r"^\s*(?:it|test)(?:\.each\([^)]*\))?\(", f.read_text(), flags=re.M))
        out.append((str(f.relative_to(FRONTEND)), n))
    return out


def load() -> SimpleNamespace:
    quiet_research_logs()
    from ltf.config import Config

    from fairfare.algorithms import registry
    from fairfare.algorithms.learn import build_learn
    from fairfare.engine import geometry
    from fairfare.engine.live import SHORT_ALGO, LiveEngine
    from fairfare.sim import adapter, people

    F = SimpleNamespace()
    F.commit = _git("rev-parse", "--short", "HEAD")
    F.branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    F.commit_subject = _git("log", "-1", "--format=%s")
    F.built = datetime.now().strftime("%d %b %Y, %H:%M")
    F.cfg = Config()

    # -- rules ------------------------------------------------------------
    F.algos = registry.list_algorithms(paths.models_dir("nyc"))
    F.algo = {a["id"]: a for a in F.algos}
    F.algo_ids = [a["id"] for a in F.algos]
    F.short_algo = dict(SHORT_ALGO)

    # -- Learn page content (the computed toy example) ----------------------
    F.learn = build_learn()
    F.learn_alg = {a["id"]: a for a in F.learn["algorithms"]}
    F.concepts = {c["id"]: c for c in F.learn["concepts"]}
    F.toy = F.learn["situation"]
    F.toy_cand = {c["key"]: c for c in F.toy["candidates"]}
    F.toy_choice = {c["algorithm"]: c for c in F.toy["choices"]}
    F.td = F.learn["td_demo"]

    # -- cities -------------------------------------------------------------
    F.cities = []
    F.city = {}
    for cid in CITY_IDS:
        meta = json.loads((paths.bundle_dir(cid) / "meta.json").read_text())
        mdir = paths.models_dir(cid)
        models = {a: json.loads((mdir / f"{a}.json").read_text()) for a in ("brp", "kang", "ours")}
        omegas = json.loads((mdir / "omegas.json").read_text())
        res, order = _results(cid)
        summary = json.loads((paths.RESULTS / cid / "summary.json").read_text())
        best = max(r["total_value"] for r in res.values())
        c = SimpleNamespace(id=cid, name=meta["name"], meta=meta, models=models, omegas=omegas,
                            res=res, order=order, summary=summary, best_value=best,
                            groups=_fleet_groups(cid, meta), windows=_windows(meta),
                            currency=meta.get("currency", "$"),
                            tariff=meta.get("tariff") or {},
                            max_pickup_km=float((meta.get("config_overrides") or {}).get(
                                "utility.max_pickup_km", F.cfg.utility.max_pickup_km)))
        import numpy as np
        t = np.load(paths.bundle_dir(cid) / "tables.npz")
        spd = np.asarray(t["city_speed"], float)[:24]          # weekday profiles 0..23
        c.speed_slow = (int(np.argmin(spd)), float(spd.min()))
        c.speed_fast = (int(np.argmax(spd)), float(spd.max()))
        c.mult18 = (float(t["city_mult"][18]), float(t["city_mult_train"][18]))
        c.mult04 = (float(t["city_mult"][4]), float(t["city_mult_train"][4]))
        c.l0_cells = float((np.asarray(t["level"]) == 0).mean())
        c.n_nodes = int(t["dist"].shape[0])
        m = re.search(r"([\d,]+) requests \(sample rate ([\d.]+), offered load ([\d.]+)\)",
                      " ".join(summary.get("notes", [])))
        c.n_requests = int(m.group(1).replace(",", "")) if m else None
        c.sample_rate = float(m.group(2)) if m else omegas.get("sample_rate")
        c.offered_load = float(m.group(3)) if m else None
        F.cities.append(c)
        F.city[cid] = c

    F.thesis = _thesis_tables()

    # -- live engine and API constants ---------------------------------------
    E = LiveEngine
    F.engine = SimpleNamespace(
        dispatch_s=E.dispatch_interval_s, offer_s=E.offer_timeout_s, patience_s=E.patience_s,
        guarantee_s=E.guarantee_after_s, radius_growth=E.radius_growth_per_min,
        radius_max=E.radius_max_factor, share=E.default_driver_share,
        history_s=E.history_every_s, decisions_keep=E.decisions_keep,
        top_candidates=E.top_candidates, min_group=E.min_group_for_ratio,
        max_dropoff_out_km=geometry.MAX_DROPOFF_OUT_KM, road_factor=geometry.ROAD_FACTOR,
        snap_km=geometry.SNAP_KM)
    F.window_days = adapter.LIVE_WINDOW_DAYS
    F.history_days = adapter.LIVE_HISTORY_DAYS
    F.demo_day, F.demo_hour = adapter.DEMO_DAY, adapter.DEMO_HOUR

    # -- personas --------------------------------------------------------------
    F.personas = []
    for k, p in enumerate(people.PERSONAS):
        past = sum(b - a for a, b in p["shifts"] if b <= 0)
        now = sum(b - a for a, b in p["shifts"] if a >= 0)
        F.personas.append(SimpleNamespace(
            key=p["key"], first=p["first"], group=p["group"], home=p["home"], shifts=p["shifts"],
            past=past, now=now, total=people.persona_hours(k), text=people.persona_text(k)))

    # -- versions and tests -------------------------------------------------------
    F.requirements = _requirements()
    F.installed = _installed_versions([n for n, _ in F.requirements] + ["starlette", "pydantic"])
    F.python = ".".join(map(str, sys.version_info[:3]))
    pj = _package_json()
    F.npm_deps = pj.get("dependencies", {})
    F.npm_dev = pj.get("devDependencies", {})
    F.backend_tests = _backend_tests()
    F.frontend_tests = _frontend_tests()
    F.screens = sorted(p.name for p in (APP / "docs" / "screenshots").glob("*.png"))
    return F


# ---------------------------------------------------------------------------
# number formatting shared by every chapter
# ---------------------------------------------------------------------------
def money(x, cur="₹", nd=2) -> str:
    if x is None:
        return "-"
    neg = x < 0
    s = f"{abs(x):,.{nd}f}"
    return f"{'-' if neg else ''}{cur}{s}"


def num(x, nd=2) -> str:
    if x is None:
        return "-"
    return f"{x:,.{nd}f}"


def pct(x, nd=1) -> str:
    """A fraction as a percentage."""
    if x is None:
        return "-"
    return f"{100 * x:.{nd}f}%"


def sig(x, n=3) -> str:
    """Significant digits, for variances spanning many orders of magnitude."""
    if x is None:
        return "-"
    if x == 0:
        return "0"
    s = f"{x:.{n}g}"
    if "e" in s:
        mant, exp = s.split("e")
        sup = str(int(exp)).translate(str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹"))
        return f"{mant}×10{sup}"
    return s


def big(x, cur="") -> str:
    """Large totals as 40.4k style."""
    if x is None:
        return "-"
    if abs(x) >= 1e6:
        return f"{cur}{x / 1e6:.2f}M"
    if abs(x) >= 1e3:
        return f"{cur}{x / 1e3:.1f}k"
    return f"{cur}{x:.0f}"
