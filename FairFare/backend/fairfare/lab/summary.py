"""One table of the key configurations across all lab experiments (mean over seeds)."""
from __future__ import annotations

import json
import sys

import numpy as np

from .experiments import OUT

KEY = [
    ("1 Current FairFare (thesis setup: a request lives one 5-min slot)", "e1", "ours P0"),
    ("2 Current FairFare, requests wait up to 15 min", "e1", "ours P3"),
    ("3 Old rule (Kang et al.), wait 15 min", "e1", "kang P3"),
    ("4 Nearest driver, wait 15 min", "e1", "nearest P3"),
    ("5 FairFare, value table retrained to learn waiting", "e2b", "table p3_idle (learns waiting)"),
    ("6 A: fixed table + rider term + optimal matching", "e2b", "p3_idle + rider b0.5 k1 optimal"),
    ("7 B: no learned future + rider term + optimal matching", "e2b",
     "myopic + rider b0.5 k1 optimal"),
    ("8 B + zone prices", "e3", "B + zone prices eta0.05 max1"),
    ("9 B + DQN repositioning", "e6", "B n200 + dqn"),
    ("10 B + tabular-Q repositioning", "e6", "B n200 + qtab"),
    ("11 B + highest-demand repositioning", "e6", "B n200 + demand"),
]
COLS = [("Served %", "served_pct", 1), ("Wait min", "wait_min", 1),
        ("Value", "total_value", 0), ("Net value", "net_value", 0),
        ("PT/FT", "rate_ratio", 2), ("Between var", "rate_between", 4),
        ("Busy var", "util_var", 4), ("Idle h/drv", "idle_h_per_driver", 1)]


def main(argv=None) -> int:
    cache: dict = {}
    for city in ("nyc", "chicago", "bengaluru"):
        print(f"\n#### {city}\n")
        print("| Configuration | " + " | ".join(c[0] for c in COLS) + " |")
        print("|---|" + "---|" * len(COLS))
        for label, exp, spec in KEY:
            if exp not in cache:
                cache[exp] = [json.loads(x) for x in (OUT / f"{exp}.jsonl").read_text().splitlines()]
            rs = [r for r in cache[exp] if r["city"] == city and r["spec"] == spec]
            if not rs:
                continue
            cells = []
            for _, k, nd in COLS:
                v = [r[k] for r in rs if r.get(k) is not None]
                cells.append(f"{np.mean(v):,.{nd}f}" if v else "-")
            print(f"| {label} | " + " | ".join(cells) + " |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
