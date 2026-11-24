"""Train the learned dispatchers (MOMAQL value tables) for one city.

Same recipe as the thesis (``scripts/run_experiments.py``), with two changes
that keep the test week unseen:

* fairness weights (omegas) come from an efficiency-only warm-up on the
  *training* week, and
* the agents learn in the dispatcher's view of the city (travel tables built
  only from trips before the test week).

Balance Ride-Pooling trains on the real training week only (it has no view of
future demand); Kang et al. and FairFare also train on a synthetic week drawn
from a seasonal-naive forecast (demand at the same hour one week earlier).

FairFare + riders learns no table; it needs one number from the training week,
its rider term's trip value U (``rider_term.json``), computed after FairFare.

Run:  ../.venv/bin/python -m fairfare.training nyc --episodes 60
      ../.venv/bin/python -m fairfare.training all --rider-term   (U only, no retraining)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

from . import paths, quiet_research_logs
from .algorithms import registry
from .bundle import load_bundle, load_bundle_from_path
from .sim import adapter as A


def training_scenarios(bundle, cfg, test_sc, sample_rate: float):
    """Real training week and synthetic forecast week, both in the dispatcher's view."""
    real = A.build_scenario(bundle, cfg, "train", sample_rate=sample_rate)
    real = A.with_utility(real, A.dispatch_utility_for(real, bundle))
    synth = A.seasonal_naive_week(cfg, test_sc, bundle)
    synth = A.with_utility(synth, A.dispatch_utility_for(synth, bundle))
    return real, synth


def _write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, default=float))


def train_city(city_id: str | None = None, *, bundle_path=None, models_dir=None,
               episodes: int = 60, unit: str = "money",
               algos=("brp", "kang", "ours"), log=None) -> dict:
    """Calibrate omegas, train the agents and save them to ``models_dir``."""
    say = log or (lambda msg: None)
    bundle = (load_bundle_from_path(bundle_path) if bundle_path is not None
              else load_bundle(city_id))
    mdir = Path(models_dir) if models_dir is not None else paths.models_dir(bundle.id)
    mdir.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    cfg = A.make_config(bundle.meta, unit)
    test_sc = A.build_scenario(bundle, cfg, "test")
    say(f"{bundle.id}: test week {test_sc.requests.n} requests, "
        f"{test_sc.drivers.n} drivers, offered load {test_sc.offered_load:.3f}")
    om = A.calibrate_city_omegas(bundle, cfg, test_sc=test_sc)
    A.apply_omegas(cfg, om)
    om["created"] = datetime.now().isoformat(timespec="seconds")
    _write_json(mdir / A.OMEGAS_FILE, om)
    say(f"{bundle.id}: omegas total={om['omega_total']:.4g} rate={om['omega_rate']:.4g} "
        f"util={om['omega_util']:.4g}")

    real, synth = training_scenarios(bundle, cfg, test_sc, om["sample_rate"])
    say(f"{bundle.id}: training week {real.requests.n} requests, "
        f"forecast week {synth.requests.n} requests")

    out = {"city": bundle.id, "models_dir": str(mdir), "unit": unit,
           "episodes": int(episodes), "omegas": om, "algos": {}}
    for algo in algos:
        agent = registry.new_momaql(algo, cfg, test_sc.n_nodes)
        scenarios = [real] if algo == "brp" else [real, synth]
        t1 = time.perf_counter()
        info = agent.train(scenarios, episodes=episodes)
        secs = time.perf_counter() - t1
        np.savez_compressed(mdir / f"{algo}.npz", V=agent.V)
        meta = {"algo": algo, "city": bundle.id, "episodes": int(episodes),
                "states_visited": int(info["states_visited"]),
                "states_total": int(info["states_total"]), "unit": unit,
                "omegas": {k: om[k] for k in ("omega_total", "omega_rate", "omega_util")},
                "fairness": {"target": agent.target, "lambda_fair": agent.lam,
                             "lambda_within": agent.lam_within,
                             "lambda_between": agent.lam_between,
                             "lambda_util": agent.lam_util},
                "trained_on": ["training week"] + ([] if algo == "brp"
                                                   else ["seasonal-naive forecast week"]),
                "sample_rate": om["sample_rate"],
                "utility_history": [float(x) for x in info["utility_history"]],
                "seconds": round(secs, 1),
                "created": datetime.now().isoformat(timespec="seconds")}
        _write_json(mdir / f"{algo}.json", meta)
        out["algos"][algo] = {"states_visited": meta["states_visited"],
                              "seconds": meta["seconds"]}
        say(f"{bundle.id}: trained {algo} in {secs:.0f}s, "
            f"{meta['states_visited']}/{meta['states_total']} states visited")
    if "ours" in algos:
        ref = _save_rider_term(bundle, cfg, real, mdir, unit, om["sample_rate"])
        out["rider_term"] = {"U": ref["U"], "trips": ref["trips"]}
        say(f"{bundle.id}: rider term U = {ref['U']:.4g} (FairFare's typical trip on the "
            f"training week, {ref['trips']} trips)")
    out["seconds"] = round(time.perf_counter() - t0, 1)
    return out


def _save_rider_term(bundle, cfg, real, mdir: Path, unit: str, sample_rate: float) -> dict:
    from .algorithms import new_policies as NP

    ref = NP.rider_reference(cfg, real, mdir)
    ref.update({"city": bundle.id, "unit": unit, "sample_rate": float(sample_rate),
                "created": datetime.now().isoformat(timespec="seconds")})
    _write_json(mdir / NP.RIDER_FILE, ref)
    return ref


def train_rider_term(city_id: str | None = None, *, bundle_path=None, models_dir=None,
                     unit: str = "money", log=None) -> dict:
    """Compute only FairFare + riders' rider term from already trained models
    (the saved omegas and FairFare's table), without retraining anything."""
    say = log or (lambda msg: None)
    bundle = (load_bundle_from_path(bundle_path) if bundle_path is not None
              else load_bundle(city_id))
    mdir = Path(models_dir) if models_dir is not None else paths.models_dir(bundle.id)
    om = A.read_omegas(mdir, unit)
    if om is None or not (mdir / "ours.npz").exists():
        raise FileNotFoundError(f"train {bundle.id} first: the rider term needs its omegas "
                                f"and FairFare's table in {mdir}")
    cfg = A.make_config(bundle.meta, unit)
    A.apply_omegas(cfg, om)
    test_sc = A.build_scenario(bundle, cfg, "test")
    real, _ = training_scenarios(bundle, cfg, test_sc, om["sample_rate"])
    ref = _save_rider_term(bundle, cfg, real, mdir, unit, om["sample_rate"])
    say(f"{bundle.id}: rider term U = {ref['U']:.6g} from {ref['trips']} training-week trips")
    return ref


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Train FairFare's learned dispatchers")
    ap.add_argument("city", choices=paths.CITY_IDS + ["all"])
    ap.add_argument("--episodes", type=int, default=60)
    ap.add_argument("--unit", default="money", choices=["money", "distance"])
    ap.add_argument("--rider-term", action="store_true",
                    help="only compute FairFare + riders' rider term from the saved models")
    args = ap.parse_args(argv)
    quiet_research_logs()
    cities = paths.CITY_IDS if args.city == "all" else [args.city]
    for c in cities:
        if args.rider_term:
            train_rider_term(c, unit=args.unit, log=lambda m: print(m, flush=True))
            continue
        res = train_city(c, episodes=args.episodes, unit=args.unit,
                         log=lambda m: print(m, flush=True))
        print(json.dumps({k: v for k, v in res.items() if k != "omegas"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
