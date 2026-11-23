"""Pick the rider weight on training-week data only (no test-week selection).

Runs dispatcher B (fair scores, no learned future value, optimal matching,
patience 15 min) with several beta on the training week and on a second
request sample of it, in the dispatcher's view of the city.

    ../.venv/bin/python -m fairfare.lab.validate
"""
from __future__ import annotations

import json
import sys

import numpy as np

from .. import quiet_research_logs
from . import env as E
from . import metrics as M
from .experiments import OUT, dispatcher, make_bench

BETAS = (0.0, 0.1, 0.25, 0.5, 1.0, 2.0)


def main(argv=None) -> int:
    from ..sim import adapter as A
    quiet_research_logs()
    out = []
    for city in ("nyc", "chicago", "bengaluru"):
        bench = make_bench(city, print)
        rt = bench.rt
        for k in (0, 1):
            sc = A.build_scenario(rt.bundle, rt.cfg, "train", seed=None if k == 0 else 4242,
                                  sample_rate=rt.scenario.requests.sample_rate)
            sc = A.with_utility(sc, A.dispatch_utility_for(sc, rt.bundle))
            for beta in BETAS:
                spec = {"name": f"B b{beta:g}", "algo": "ours", "fw": 0.0, "beta": beta,
                        "kappa": 1.0, "match": "optimal", "patience": 3}
                pol, hooks, _ = dispatcher(bench, spec, sc)
                res = E.run_lab(sc, pol, None, patience=3, hooks=hooks)
                r = M.row(res, sc, rt.cfg)
                r.update({"city": city, "sample": k, "beta": beta})
                out.append(r)
                print(f"{city} train sample {k} beta {beta:<4g} served {r['served_pct']:5.1f}% "
                      f"wait {r['wait_min']:5.2f} value {r['total_value']:9.0f} PT/FT "
                      f"{r['rate_ratio']:.3f} busyVar {r['util_var']:.4f}", flush=True)
    (OUT / "validate_beta.json").write_text(json.dumps(out, indent=1))
    for city in ("nyc", "chicago", "bengaluru"):
        rows = [r for r in out if r["city"] == city]
        print(f"\n{city}: beta -> mean served %, value, PT/FT over the two training samples")
        for beta in BETAS:
            rs = [r for r in rows if r["beta"] == beta]
            print(f"  {beta:<4g} {np.mean([r['served_pct'] for r in rs]):6.1f}  "
                  f"{np.mean([r['total_value'] for r in rs]):9.0f}  "
                  f"{np.mean([r['rate_ratio'] for r in rs]):.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
