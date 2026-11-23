"""Summarise lab runs: mean +- sd over seeds, and paired seed-by-seed comparisons.

    ../.venv/bin/python -m fairfare.lab.report e1 --base "ours P0"
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict

import numpy as np

from .experiments import OUT

COLS = [("Served %", "served_pct", 1), ("Lost: no driver %", "lost_no_reach_pct", 1),
        ("Lost: declined %", "lost_declined_pct", 1), ("Refused %", "refused_pct", 2),
        ("Lost after refusal %", "lost_refused_pct", 2), ("Wait min", "wait_min", 2),
        ("Zone SD", "zone_service_sd", 3), ("Quiet zones", "quiet_zone_service", 3),
        ("Value", "total_value", 0), ("Net value", "net_value", 0),
        ("PT/FT", "rate_ratio", 3), ("Between", "rate_between", 4),
        ("Busy var", "util_var", 4), ("Idle h/drv", "idle_h_per_driver", 1),
        ("Empty km", "empty_km", 0)]
BETTER = {"served_pct": 1, "lost_no_reach_pct": -1, "lost_declined_pct": -1,
          "refused_pct": -1, "lost_refused_pct": -1, "wait_min": -1,
          "zone_service_sd": -1, "quiet_zone_service": 1, "total_value": 1, "net_value": 1,
          "rate_ratio": 0, "rate_between": -1, "util_var": -1, "idle_h_per_driver": -1,
          "empty_km": -1}


def load(name: str) -> list[dict]:
    f = OUT / f"{name}.jsonl"
    return [json.loads(x) for x in f.read_text().splitlines() if x.strip()]


def table(rows, city, specs=None, cols=COLS) -> str:
    by = defaultdict(list)
    for r in rows:
        if r["city"] == city:
            by[r["spec"]].append(r)
    order = specs or list(by)
    head = "| Config | " + " | ".join(c[0] for c in cols) + " |"
    out = [f"#### {city}", "", head, "|---|" + "---|" * len(cols)]
    for s in order:
        rs = by.get(s)
        if not rs:
            continue
        cells = []
        for _, k, nd in cols:
            v = [r[k] for r in rs if r.get(k) is not None]
            if not v:
                cells.append("-")
            elif len(v) > 1:
                cells.append(f"{np.mean(v):.{nd}f} ±{np.std(v, ddof=1):.{nd}f}")
            else:
                cells.append(f"{v[0]:.{nd}f}")
        out.append(f"| {s} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def paired(rows, city, base: str, specs=None, cols=COLS) -> str:
    """Mean difference to `base` and on how many seeds each config is better."""
    by = defaultdict(dict)
    for r in rows:
        if r["city"] == city:
            by[r["spec"]][r["seed"]] = r
    if base not in by:
        return ""
    head = "| vs " + base + " | " + " | ".join(c[0] for c in cols) + " |"
    out = ["", head, "|---|" + "---|" * len(cols)]
    for s in specs or list(by):
        if s == base or s not in by:
            continue
        cells = []
        for _, k, nd in cols:
            d, better, n = [], 0, 0
            for seed, r in by[s].items():
                b = by[base].get(seed)
                if b is None or r.get(k) is None or b.get(k) is None:
                    continue
                n += 1
                d.append(r[k] - b[k])
                if k == "rate_ratio":
                    better += abs(r[k] - 1) < abs(b[k] - 1)
                elif BETTER[k] > 0:
                    better += r[k] > b[k]
                elif BETTER[k] < 0:
                    better += r[k] < b[k]
            cells.append("-" if not d else f"{np.mean(d):+.{nd}f} ({better}/{n})")
        out.append(f"| {s} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--base", default=None)
    ap.add_argument("--cities", nargs="+", default=None)
    args = ap.parse_args(argv)
    rows = load(args.name)
    cities = args.cities or sorted({r["city"] for r in rows}, key=["nyc", "chicago",
                                                                    "bengaluru"].index)
    specs = list(dict.fromkeys(r["spec"] for r in rows))
    for c in cities:
        print(table(rows, c, specs))
        if args.base:
            print(paired(rows, c, args.base, specs))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
