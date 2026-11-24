"""Offline experiments: the app's dispatch rule with and without RL repositioning.

1. none    the dispatcher without repositioning (exactly its offline result)
2. rl      the trained repositioning Q-table (greedy)
3. dqn     the trained Double DQN (greedy)

The dispatcher is the app's default rule, FairFare + riders (``ours_riders``),
the one both models are trained with. Every configuration of a seed runs on the
same test-week scenario (same fleet, same requests) with the leak-free protocol:
dispatcher and repositioning decide on travel tables built before the test
week; what happens uses the tables of every trip. Seed 0 is the canonical
offline week; other seeds re-sample the test week's requests (and, in New York,
the simulated fleet).

Run:  ../.venv/bin/python -m fairfare.reposition.experiments all --seeds 3
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

from .. import paths, quiet_research_logs
from ..algorithms import registry
from ..bundle import load_bundle, load_bundle_from_path
from . import core as C
from . import sim as S
from .train import DISPATCHER

MODES = ("none", "rl", "dqn")
_RULE = registry.get_spec(DISPATCHER).name.split(" (")[0]     # "FairFare + riders"
MODE_LABELS = {"none": f"{_RULE}, no repositioning",
               "rl": f"{_RULE} + RL repositioning (Q-table)",
               "dqn": f"{_RULE} + RL repositioning (Double DQN)"}
CORE_MODE = {"none": "off", "rl": "rl", "dqn": "dqn"}
RUN_KEYS = ["mode", "seed", "requests", "servable", "served", "served_pct", "avg_wait_min",
            "pickup_km", "idle_hours_per_driver", "idle_share", "reposition_km",
            "reposition_hours", "reposition_cost", "moves", "arrived", "interrupted",
            "cancelled", "total_value", "net_value", "rate_ratio", "rate_between", "rate_var",
            "gini_rate", "util_var", "util_adj_var", "idle_drivers", "coverage_pct",
            "driver_hours", "seconds"]
METRICS = ["served_pct", "avg_wait_min", "pickup_km", "idle_hours_per_driver",
           "reposition_cost", "total_value", "net_value", "rate_ratio", "rate_between",
           "util_var"]
HIGHER_IS_BETTER = {"served_pct": True, "avg_wait_min": False, "pickup_km": False,
                    "idle_hours_per_driver": False, "reposition_cost": False,
                    "total_value": True, "net_value": True, "rate_ratio": None,
                    "rate_between": False, "util_var": False}
SEED_BASE = 1000


def _f(x):
    x = float(x)
    return x if math.isfinite(x) else None


def run_row(mode, seed, res, sc, cfg, seconds) -> dict:
    from ltf.metrics import compute

    m = compute(res, sc.drivers, cfg)
    rep = res.meta["reposition"]
    online = sc.drivers.online_slots.astype(float)
    sh = sc.timeline.slot_hours
    served = int(m.n_assigned)
    total = float(m.total_utility)
    return {"mode": mode, "seed": int(seed), "requests": int(res.n_requests),
            "servable": int(res.n_servable), "served": served,
            "served_pct": 100.0 * served / max(res.n_servable, 1),
            "avg_wait_min": _f(np.mean(rep["pickup_min"])) if served else None,
            "pickup_km": _f(np.mean(rep["pickup_km"])) if served else None,
            "idle_hours_per_driver": float(rep["idle_slots"].sum() * sh / sc.drivers.n),
            "idle_share": float(rep["idle_slots"].sum() / max(online.sum(), 1)),
            "reposition_km": float(rep["km"]), "reposition_hours": float(rep["minutes"] / 60),
            "reposition_cost": float(rep["cost"]), "moves": int(rep["started"]),
            "arrived": int(rep["arrived"]), "interrupted": int(rep["interrupted"]),
            "cancelled": int(rep["cancelled"]), "total_value": total,
            "net_value": total - float(rep["cost"]), "rate_ratio": _f(m.rate_group_ratio),
            "rate_between": _f(m.rate_var_between), "rate_var": _f(m.rate_var),
            "gini_rate": _f(m.gini_rate), "util_var": _f(m.util_var),
            "util_adj_var": _f(m.util_adj_var), "idle_drivers": int(m.n_idle_drivers),
            "coverage_pct": 100.0 * rep["covered"] / max(rep["coverable"], 1),
            "driver_hours": float(online.sum() * sh), "seconds": round(seconds, 2)}


def test_scenarios(bundle, rt, seeds: int):
    from ..sim import adapter as A
    out = [(0, rt.scenario)]
    for k in range(1, seeds):
        out.append((k, A.build_scenario(bundle, rt.cfg, "test", seed=SEED_BASE + k,
                                        sample_rate=rt.scenario.requests.sample_rate)))
    return out


def paired_against(runs: list, mode: str, base_mode: str) -> dict:
    """Per metric: seed-by-seed differences ``mode - base_mode`` and the number of
    seeds on which ``mode`` is better (PT/FT: closer to 1)."""
    base = {r["seed"]: r for r in runs if r["mode"] == base_mode}
    rows = sorted([r for r in runs if r["mode"] == mode and r["seed"] in base],
                  key=lambda r: r["seed"])
    out = {}
    for k in METRICS:
        both = [(r[k], base[r["seed"]][k]) for r in rows
                if r[k] is not None and base[r["seed"]][k] is not None]
        diffs = [a - b for a, b in both]
        hib = HIGHER_IS_BETTER[k]
        if k == "rate_ratio":
            better = sum(abs(a - 1) < abs(b - 1) for a, b in both)
        else:
            better = sum((d > 0) if hib else (d < 0) for d in diffs)
        out[k] = {"diffs": diffs, "mean": float(np.mean(diffs)) if diffs else None,
                  "better_on": int(better), "seeds": len(diffs)}
    return out


def summarise(runs: list, modes) -> tuple[dict, dict]:
    summary, paired = {}, {}
    for mode in modes:
        rows = sorted([r for r in runs if r["mode"] == mode], key=lambda r: r["seed"])
        if not rows:
            continue
        summary[mode] = {}
        for k in RUN_KEYS[2:]:
            vals = [r[k] for r in rows if r.get(k) is not None]
            if not vals:
                summary[mode][k] = {"mean": None, "std": None, "n": 0}
                continue
            summary[mode][k] = {"mean": float(np.mean(vals)),
                                "std": float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0,
                                "n": len(vals)}
        if mode != "none":
            paired[mode] = paired_against(runs, mode, "none")
    return summary, paired


def run_city(city_id: str | None = None, *, bundle_path=None, models_dir=None,
             results_dir=None, seeds: int = 3, modes=MODES, log=None) -> dict:
    from ltf.metrics import compute

    from ..engine.replay import run_replay
    from ..sim import adapter as A

    say = log or (lambda msg: None)
    bundle = (load_bundle_from_path(bundle_path) if bundle_path is not None
              else load_bundle(city_id))
    cid = bundle.id
    mdir = Path(models_dir) if models_dir is not None else paths.models_dir(cid)
    out = (Path(results_dir) if results_dir is not None else paths.RESULTS) / cid
    out.mkdir(parents=True, exist_ok=True)
    rt = A.load_runtime(cid, personas=False, bundle_path=bundle.path, models_dir=mdir)
    cfg = rt.cfg
    rcfg = C.config_for_city(bundle.meta, cfg.utility.max_pickup_km)
    skipped, table, tmeta, net, nmeta = {}, None, None, None, None
    try:
        world0 = C.RepositionWorld.from_scenario(rt.scenario, rt.dispatch_utility.tt, rcfg)
        table, tmeta = S.load_table(mdir, world0)
        rcfg = C.RepositionConfig.from_dict(tmeta.get("config") or {})
    except (FileNotFoundError, ValueError) as e:
        skipped["rl"] = str(e)
    if "dqn" in modes:
        try:
            world0 = C.RepositionWorld.from_scenario(rt.scenario, rt.dispatch_utility.tt, rcfg)
            net, nmeta = S.load_dqn(mdir, world0)
        except (FileNotFoundError, ValueError) as e:
            skipped["dqn"] = str(e)
    modes = [m for m in modes if not (m == "rl" and table is None)
             and not (m == "dqn" and net is None)]

    runs = []
    identity = None
    for seed, sc in test_scenarios(bundle, rt, seeds):
        du = A.dispatch_utility_for(sc, bundle)
        world = C.RepositionWorld.from_scenario(sc, du.tt, rcfg)
        for mode in modes:
            mover = C.make_policy(CORE_MODE[mode], rcfg, table=table, network=net)
            pol = registry.make_policy(DISPATCHER, cfg, sc, models_dir=mdir)
            t0 = time.perf_counter()
            res = S.run_reposition_replay(sc, pol, du, world, mover, seed=SEED_BASE + seed,
                                          method=mode)
            row = run_row(mode, seed, res, sc, cfg, time.perf_counter() - t0)
            runs.append(row)
            say(f"{cid} seed {seed} {mode:7s} served {row['served_pct']:.1f}%  wait "
                f"{row['avg_wait_min']:.2f} min  value {row['total_value']:.0f}  net "
                f"{row['net_value']:.0f}  PT/FT {row['rate_ratio']:.3f}  moves {row['moves']}")
            if seed == 0 and mode == "none":
                ref = run_replay(sc, registry.make_policy(DISPATCHER, cfg, sc, models_dir=mdir),
                                 du)
                mref = compute(ref, sc.drivers, cfg)
                identity = {"equal": bool(np.array_equal(ref.assign_drv, res.assign_drv)
                                          and np.array_equal(ref.cum_utility, res.cum_utility)),
                            "total_value": float(mref.total_utility)}
    summary, paired = summarise(runs, modes)
    dqn_vs_rl = (paired_against(runs, "dqn", "rl") if {"dqn", "rl"} <= set(modes) else None)
    tl = rt.scenario.timeline
    notes = [
        f"Test week {tl.dates[0]} to {tl.dates[-1]}, {rt.scenario.drivers.n} drivers, seeds "
        f"0..{seeds - 1}; seed 0 is the offline Results week, other seeds re-sample its "
        f"requests at the same rate.",
        f"Dispatcher in every run: {registry.get_spec(DISPATCHER).name} ({DISPATCHER}), the "
        f"app's default rule and the one both repositioning models were trained with.",
        "Dispatcher and repositioning decide on travel tables from trips before the test "
        "week; the forecast is seasonal naive (1-2 weeks earlier). What happens uses tables "
        "from every trip.",
        "Average wait = travel minutes from the driver to the pickup at assignment (requests "
        "are served in the 5-minute slot they arrive in, as in the research environment).",
        "Repositioning cost = km driven empty to reposition x the city's value per km (the "
        "research price of an empty kilometre); net value = total value - that cost.",
    ]
    if tmeta:
        notes.append(f"RL table: {tmeta.get('episodes')} episodes on the training week and a "
                     f"seasonal-naive forecast week ({tmeta.get('states_visited')} of "
                     f"{tmeta.get('states_total')} states visited).")
    if nmeta:
        notes.append(f"Double DQN: {nmeta.get('episodes')} episodes on the same weeks "
                     f"({nmeta.get('transitions')} transitions, {nmeta.get('gradient_steps')} "
                     f"gradient steps, {nmeta.get('parameters')} weights).")
    if bundle.meta.get("kind") == "synthetic":
        notes.append("This city is synthetic.")
    doc = {"city": cid, "created": datetime.now().isoformat(timespec="seconds"),
           "seeds": int(seeds), "modes": list(modes), "labels": MODE_LABELS,
           "runs": runs, "summary": summary, "paired": paired, "dqn_vs_rl": dqn_vs_rl,
           "skipped": skipped, "identity_check": identity, "notes": notes, "table": tmeta and {
               k: tmeta.get(k) for k in ("episodes", "states_visited", "states_total",
                                         "created", "config")},
           "network": nmeta and {
               k: nmeta.get(k) for k in ("episodes", "transitions", "gradient_steps",
                                         "parameters", "dqn", "created", "config")}}
    (out / "repositioning.json").write_text(json.dumps(doc, indent=1, default=float))
    with open(out / "repositioning.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=RUN_KEYS)
        w.writeheader()
        w.writerows([{k: r.get(k) for k in RUN_KEYS} for r in runs])
    return doc


def _cell(st, nd=2):
    if st is None or st.get("mean") is None:
        return "-"
    if st.get("n", 0) > 1:
        return f"{st['mean']:.{nd}f} ± {st['std']:.{nd}f}"
    return f"{st['mean']:.{nd}f}"


def markdown(doc: dict) -> str:
    cols = [("Served %", "served_pct", 1), ("Wait min", "avg_wait_min", 2),
            ("Idle h/driver", "idle_hours_per_driver", 1), ("Pickup km", "pickup_km", 2),
            ("Repo km", "reposition_km", 0), ("Repo cost", "reposition_cost", 0),
            ("Total value", "total_value", 0), ("Net value", "net_value", 0),
            ("PT/FT value/h", "rate_ratio", 3), ("Between var", "rate_between", 4),
            ("Var(busy share)", "util_var", 4)]
    lines = [f"### {doc['city']} ({doc['seeds']} seeds, mean ± sd)", "",
             "| Configuration | " + " | ".join(c[0] for c in cols) + " |",
             "|---|" + "---|" * len(cols)]
    for mode in doc["modes"]:
        s = doc["summary"].get(mode)
        if s is None:
            continue
        lines.append(f"| {MODE_LABELS[mode]} | "
                     + " | ".join(_cell(s.get(k), nd) for _, k, nd in cols) + " |")
    lines += ["", "Seeds on which each configuration beats no repositioning "
              "(PT/FT: closer to 1.00):", "",
              "| Configuration | " + " | ".join(c[0] for c in cols if c[1] in METRICS) + " |",
              "|---|" + "---|" * sum(c[1] in METRICS for c in cols)]
    for mode, p in doc["paired"].items():
        lines.append(f"| {MODE_LABELS[mode]} | " + " | ".join(
            f"{p[k]['better_on']}/{p[k]['seeds']}" for _, k, _ in cols if k in METRICS) + " |")
    p = doc.get("dqn_vs_rl")
    if p:
        lines.append("| Double DQN against the Q-table | " + " | ".join(
            f"{p[k]['better_on']}/{p[k]['seeds']}" for _, k, _ in cols if k in METRICS) + " |")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Offline repositioning comparison")
    ap.add_argument("city", choices=paths.CITY_IDS + ["all"])
    ap.add_argument("--seeds", type=int, default=3)
    args = ap.parse_args(argv)
    quiet_research_logs()
    for c in (paths.CITY_IDS if args.city == "all" else [args.city]):
        doc = run_city(c, seeds=args.seeds, log=lambda m: print(m, flush=True))
        print(markdown(doc), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
