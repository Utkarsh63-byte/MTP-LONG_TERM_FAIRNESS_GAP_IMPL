"""Offline experiments: every allocation rule over one full test week.

For each city every available rule is replayed over the test week on the base
fleet (no demo personas) with the leak-free protocol: the dispatcher decides on
travel tables built only from trips before the test week, and what really
happens uses the tables built from every trip. Scores are the research
metrics (``ltf.metrics.compute``), unchanged.

Writes ``data/results/<city>/``: ``methods.csv`` (one row per rule),
``frames_<rule>.json`` (hour-by-hour curves and scatter snapshots for the
Compare page) and ``summary.json`` (CONTRACTS section 8).

Run:  ../.venv/bin/python -m fairfare.experiments nyc     (or chicago, bengaluru, all)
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

from . import paths, quiet_research_logs
from .algorithms import registry
from .bundle import load_bundle, load_bundle_from_path

ROW_KEYS = ["algorithm", "name", "family", "total_value", "rate_ratio", "rate_between",
            "rate_var", "gini_rate", "util_var", "util_adj_var", "idle", "service_rate",
            "served", "rate_ft", "rate_pt", "pay_ratio", "pay_ft", "pay_pt", "pay_total"]
DEFAULT_DRIVER_SHARE = 0.75
SCATTER_EVERY_H = 6
MIN_GROUP_FOR_RATIO = 3      # drivers (with enough hours) per group before a PT/FT ratio
REFERENCE_COLUMNS = ["method", "total_utility", "rate_group_ratio", "rate_var_between",
                     "rate_var", "util_var"]


def _f(x):
    """Plain float for JSON (None for NaN or infinity)."""
    x = float(x)
    return x if math.isfinite(x) else None


def assignment_pay(res, rt) -> np.ndarray:
    """What each assigned trip pays its driver: the driver share of the city
    tariff's fare (zone-to-zone road km, travel minutes at that hour)."""
    sc = rt.scenario
    t = rt.meta.get("tariff") or {}
    share = float(t.get("driver_share", DEFAULT_DRIVER_SHARE))
    o = sc.requests.o[res.assign_req].astype(int)
    d = sc.requests.d[res.assign_req].astype(int)
    p = sc.timeline.profile[res.assign_slot].astype(int)
    km = np.where(o == d, sc.graph.intra[o], sc.graph.dist[o, d]).astype(float)
    minutes = rt.world_utility.tt.tau[o, d, p].astype(float)
    fare = np.maximum(float(t.get("min_fare", 0.0)),
                      float(t.get("base", 0.0)) + float(t.get("per_km", 0.0)) * km
                      + float(t.get("per_min", 0.0)) * minutes)
    return share * fare


def pay_stats(pay_per_driver, hours, group, min_hours: float) -> tuple:
    """(PT/FT ratio of mean pay per hour, FT mean, PT mean)."""
    ratio, _ = rate_stats(pay_per_driver, hours, group, min_hours)
    ok = hours >= min_hours
    rho = np.where(ok, pay_per_driver / np.maximum(hours, 1e-9), np.nan)
    ft = np.nanmean(rho[(group == 0) & ok]) if ((group == 0) & ok).any() else math.nan
    pt = np.nanmean(rho[(group == 1) & ok]) if ((group == 1) & ok).any() else math.nan
    return ratio, _f(ft), _f(pt)


def result_row(algo_id: str, m, pay=None) -> dict:
    spec = registry.get_spec(algo_id)
    row = {"algorithm": algo_id, "name": spec.name, "family": spec.family,
           "total_value": _f(m.total_utility), "rate_ratio": _f(m.rate_group_ratio),
           "rate_between": _f(m.rate_var_between), "rate_var": _f(m.rate_var),
           "gini_rate": _f(m.gini_rate), "util_var": _f(m.util_var),
           "util_adj_var": _f(m.util_adj_var), "idle": int(m.n_idle_drivers),
           "service_rate": _f(m.service_rate), "served": int(m.n_assigned),
           "rate_ft": _f(m.rate_full_time), "rate_pt": _f(m.rate_part_time),
           "pay_ratio": None, "pay_ft": None, "pay_pt": None, "pay_total": None}
    if pay is not None:
        row.update(pay)
    return row


def rate_stats(cum, hours, group, min_hours: float) -> tuple:
    """(PT/FT ratio of mean pay per hour, between-group variance) on hours so far."""
    from ltf.metrics.fairness import decompose_variance

    ok = hours >= min_hours
    if not ok.any():
        return None, None
    rho = cum[ok] / hours[ok]
    g = group[ok]
    if min(int((g == 0).sum()), int((g == 1).sum())) < MIN_GROUP_FOR_RATIO:
        return None, None                   # one or two drivers per group: too noisy
    _, _, between = decompose_variance(rho, g)
    ft = rho[g == 0].mean() if (g == 0).any() else math.nan
    pt = rho[g == 1].mean() if (g == 1).any() else math.nan
    ratio = pt / ft if math.isfinite(ft) and math.isfinite(pt) and ft != 0 else math.nan
    return _f(ratio), _f(between)


def week_frames(res, drivers, cfg, pay=None) -> tuple[list, list]:
    """Hour-by-hour curves and a driver scatter every 6 hours from a replay.

    `pay` (per assignment, optional) adds the take-home pay ratio per hour.
    """
    slot_h = drivers.slot_hours
    group = np.asarray(drivers.group)
    slots_per_hour = int(round(1.0 / slot_h))
    frames, scatter = [], []
    for snap in res.meta["hourly"]:
        hours = np.asarray(snap["online_so_far"], float) * slot_h
        cum = np.asarray(snap["cum_utility"], float)
        ratio, between = rate_stats(cum, hours, group, cfg.fairness.min_hours_for_rate)
        frame = {"h": int(snap["h"]), "rate_ratio": ratio, "rate_between": between,
                 "value": _f(cum.sum()), "served": int(snap["served"])}
        if pay is not None:
            upto = res.assign_slot < int(snap["h"]) * slots_per_hour
            paid = np.bincount(res.assign_drv[upto], weights=pay[upto], minlength=len(group))
            frame["pay_ratio"] = rate_stats(paid, hours, group,
                                            cfg.fairness.min_hours_for_rate)[0]
        frames.append(frame)
        if snap["h"] % SCATTER_EVERY_H == 0:
            scatter.append([[round(float(h), 3), round(float(c), 3), int(g)]
                            for h, c, g in zip(hours, cum, group)])
    return frames, scatter


def research_reference(meta: dict) -> dict | None:
    """The thesis's own Table 1 numbers, for the city the thesis was run on."""
    if meta.get("pipeline") != "research":
        return None
    f = paths.RESEARCH_ROOT / "outputs" / "table1_methods.csv"
    if not f.exists():
        return None
    with open(f, newline="") as fh:
        rows = [{k: (r[k] if k == "method" else _f(r[k])) for k in REFERENCE_COLUMNS if k in r}
                for r in csv.DictReader(fh)]
    return {"source": "outputs/table1_methods.csv of the thesis run (research protocol)",
            "unit": "distance (km-equivalent), not money", "rows": rows}


def run_city(city_id: str | None = None, *, bundle_path=None, models_dir=None,
             results_dir=None, algos=None, unit: str = "money", log=None) -> dict:
    """Replay every rule over the city's test week and write the result files."""
    from ltf.metrics import compute

    from .engine.replay import run_replay
    from .sim import adapter as A

    say = log or (lambda msg: None)
    bundle = (load_bundle_from_path(bundle_path) if bundle_path is not None
              else load_bundle(city_id))
    cid = bundle.id
    mdir = Path(models_dir) if models_dir is not None else paths.models_dir(cid)
    out = (Path(results_dir) if results_dir is not None else paths.RESULTS) / cid
    out.mkdir(parents=True, exist_ok=True)

    rt = A.load_runtime(cid, personas=False, unit=unit, bundle_path=bundle.path,
                        models_dir=mdir)
    sc, cfg = rt.scenario, rt.cfg
    wanted = algos or [a["id"] for a in registry.list_algorithms() if a["available"]]
    done, skipped, rows, seconds = [], {}, [], {}
    for algo in wanted:
        try:
            pol = registry.make_policy(algo, cfg, sc, models_dir=mdir)
        except FileNotFoundError:
            skipped[algo] = "no trained model"
            say(f"{cid}: skip {algo} (no trained model)")
            continue
        t0 = time.perf_counter()
        res = run_replay(sc, pol, rt.dispatch_utility, method=algo, record_hours=True)
        m = compute(res, sc.drivers, cfg)
        seconds[algo] = round(time.perf_counter() - t0, 2)
        pay = assignment_pay(res, rt)
        per_driver = np.bincount(res.assign_drv, weights=pay, minlength=sc.drivers.n)
        pr, pft, ppt = pay_stats(per_driver, np.asarray(res.online_hours, float),
                                 np.asarray(res.group), cfg.fairness.min_hours_for_rate)
        row = result_row(algo, m, {"pay_ratio": pr, "pay_ft": pft, "pay_pt": ppt,
                                   "pay_total": _f(pay.sum())})
        frames, scatter = week_frames(res, sc.drivers, cfg, pay=pay)
        (out / f"frames_{algo}.json").write_text(json.dumps(
            {"algorithm": algo, "name": row["name"], "hours": len(frames), "frames": frames,
             "scatter": scatter, "row": row}, separators=(",", ":")))
        full = dict(row)
        for k, v in m.to_dict().items():
            full.setdefault(k, v)
        rows.append(full)
        done.append(algo)
        say(f"{cid}: {algo:15s} value {m.total_utility:10.1f}  PT/FT {m.rate_group_ratio:5.2f}"
            f"  between {m.rate_var_between:.4f}  served {m.n_assigned}  ({seconds[algo]} s)")

    if rows:
        fields = list(rows[0])
        with open(out / "methods.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)

    tl = sc.timeline
    meta = bundle.meta
    episodes = None
    mj = mdir / "ours.json"
    if mj.exists():
        episodes = json.loads(mj.read_text()).get("episodes")
    notes = [
        f"Full test week {tl.dates[0]} to {tl.dates[-1]}: {sc.drivers.n} drivers, "
        f"{sc.requests.n:,} requests (sample rate {sc.requests.sample_rate:.4f}, offered "
        f"load {sc.offered_load:.2f}).",
        f"Value (what the rules balance, the thesis measure): {meta.get('currency', '$')}"
        f"{float(meta['fare_per_km']):.2f} per loaded km, less in heavy traffic, minus the "
        f"empty drive to the pickup at the same rate.",
        f"Pay (what drivers take home): "
        f"{100 * float((meta.get('tariff') or {}).get('driver_share', DEFAULT_DRIVER_SHARE)):.0f}"
        f"% of the fare from the city tariff.",
        "The dispatcher decides on travel tables built only from trips before the test "
        "week; what really happens uses tables built from every trip.",
        "Pay per hour counts drivers with at least "
        f"{cfg.fairness.min_hours_for_rate:g} hours online, as in the thesis metrics.",
    ]
    if episodes:
        notes.append(f"Learned rules use value tables trained for {episodes} episodes on the "
                     "training week and a seasonal-naive forecast week.")
    for a, why in skipped.items():
        notes.append(f"{registry.algorithm_name(a)} ({a}) was skipped: {why}.")
    if meta.get("kind") == "synthetic":
        notes.append("This city is synthetic: the numbers show how the rules behave, "
                     "not what happens in the real city.")
    ref = research_reference(meta)
    if ref is not None:
        notes.append("The thesis reference numbers are in distance units and use the "
                     "research protocol, so compare their pattern, not their size.")
    summary = {"city": cid, "created": datetime.now().isoformat(timespec="seconds"),
               "unit": unit, "episodes": episodes, "algorithms": done, "skipped": skipped,
               "fleet": "base fleet, no demo personas",
               "dispatch": "train tables (trips before the test week)", "world": "all trips",
               "seconds": seconds, "notes": notes, "research_reference": ref}
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Offline comparison of every rule, per city")
    ap.add_argument("city", choices=paths.CITY_IDS + ["all"])
    args = ap.parse_args(argv)
    quiet_research_logs()
    for c in (paths.CITY_IDS if args.city == "all" else [args.city]):
        s = run_city(c, log=lambda m: print(m, flush=True))
        print(f"{c}: wrote {len(s['algorithms'])} rules to data/results/{c}"
              + (f"; skipped {s['skipped']}" if s["skipped"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
