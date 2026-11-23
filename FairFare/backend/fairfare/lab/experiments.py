"""Lab experiment grids. Each run: one city, one test-week seed, one fleet size,
one dispatcher spec, one patience, one mover. Rows go to data/lab/<name>.jsonl.

    ../.venv/bin/python -m fairfare.lab.experiments e1 --cities nyc chicago bengaluru
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .. import paths, quiet_research_logs
from ..algorithms import registry as R
from ..reposition import core as RC
from . import env as E
from . import metrics as M
from . import policies as LP

OUT = paths.DATA / "lab"
SEED_BASE = 1000


@dataclass
class Bench:
    city: str
    rt: object
    U: float                       # typical trip value (training week)
    low_zones: np.ndarray
    scenarios: dict = field(default_factory=dict)
    tables: dict = field(default_factory=dict)

    def scenario(self, seed: int, n_drivers: int | None = None):
        from ..sim import adapter as A
        key = (seed, n_drivers)
        if key not in self.scenarios:
            if seed == 0:
                sc = self.rt.scenario
            else:
                sc = A.build_scenario(self.rt.bundle, self.rt.cfg, "test", seed=SEED_BASE + seed,
                                      sample_rate=self.rt.scenario.requests.sample_rate)
            if n_drivers is not None and n_drivers < sc.drivers.n:
                sc = E.subset_fleet(sc, E.fleet_keep(sc.drivers.group, n_drivers, seed=seed))
            du = A.dispatch_utility_for(sc, self.rt.bundle)
            self.scenarios[key] = (sc, du)
        return self.scenarios[key]


def make_bench(city: str, log=None) -> Bench:
    from ..sim import adapter as A
    rt = A.load_runtime(city, personas=False)
    cache = OUT / f"refs_{city}.json"
    if cache.exists():
        ref = json.loads(cache.read_text())
    else:
        train = A.build_scenario(rt.bundle, rt.cfg, "train",
                                 sample_rate=rt.scenario.requests.sample_rate)
        train = A.with_utility(train, A.dispatch_utility_for(train, rt.bundle))
        pol = R.make_policy("ours", rt.cfg, train, models_dir=rt.models_dir)
        res = E.run_lab(train, pol, None)
        u = np.asarray(res.assign_utility, float)
        dem = rt.bundle.demand()
        import pandas as pd
        t0, t1 = (pd.Timestamp(x) for x in rt.meta["train_week"])
        h0 = int((t0 - rt.bundle.epoch) / pd.Timedelta(hours=1))
        h1 = int((t1 - rt.bundle.epoch) / pd.Timedelta(hours=1))
        org = np.asarray(dem.org)[:, h0:h1].sum(axis=1)
        low = np.argsort(org, kind="stable")[: max(1, len(org) // 4)]
        ref = {"U": float(u[u > 0].mean()), "low_zones": [int(z) for z in low]}
        OUT.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(ref))
    if log:
        log(f"{city}: U = {ref['U']:.2f}, {len(ref['low_zones'])} quiet zones")
    return Bench(city=city, rt=rt, U=ref["U"], low_zones=np.asarray(ref["low_zones"]))


# --------------------------------------------------------------------------
FLOOR = 1e-6       # x U: the score floor of "no refusal" dispatchers


def dispatcher(bench: Bench, spec: dict, sc, rider_value=None):
    """Build the dispatcher of a spec. Returns (policy, hooks, prices).

    ``rider_value``: a (learning) ``riders.RiderValue`` to use instead of the
    trained one named by ``spec["rider_value"]`` (training uses this)."""
    from ..algorithms.new_policies import make_ours_hungarian
    rt = bench.rt
    algo = spec.get("algo", "ours")
    table = spec.get("table")
    if algo in ("ours", "kang", "ours_myopic"):
        kind = "kang" if algo == "kang" else "ours"
        if spec.get("match", "greedy") == "optimal":
            agent = make_ours_hungarian(rt.cfg, sc.n_nodes)
        else:
            agent = R.new_momaql(kind, rt.cfg, sc.n_nodes)
        if algo != "ours_myopic":
            if table is not None:
                agent.V = np.array(bench.tables[table], np.float64)
            else:
                R.load_value_table(agent, kind, rt.models_dir, False)
        pol = agent
    else:
        pol = R.make_policy(algo, rt.cfg, sc, models_dir=rt.models_dir)
    hooks = []
    prices = None
    if spec.get("prices"):
        prices = LP.ZonePrices(sc.n_nodes, **spec["prices"])
        hooks.append(prices)
    terms = None
    if spec.get("beta") or prices is not None:
        terms = LP.RiderTerms(bench.U, beta=spec.get("beta", 0.0), kappa=spec.get("kappa", 0.0),
                              prices=prices, hard_last=spec.get("hard_last", False))
    if spec.get("rider_value") is not None:
        terms = rider_value if rider_value is not None else \
            bench.tables[rider_value_key(spec["rider_value"])].frozen()
    floor = FLOOR * bench.U if spec.get("floor") else None
    if terms is not None or "fw" in spec or floor is not None:
        pol = LP.rider_aware(pol, terms, in_reward=False, future_weight=spec.get("fw", 1.0),
                             floor=floor)
    return pol, hooks, prices


# --------------------------------------------------------------------------
# rider-side learned value (riders.RiderValue), training weeks only
# --------------------------------------------------------------------------
R_BASE = {"algo": "ours", "fw": 0.0, "match": "optimal", "floor": True}


def rider_value_key(lam: float) -> str:
    return f"rider_value_l{lam:g}"


def train_rider_values(bench: Bench, log, lams=(1.0,), episodes: int = 30, patience: int = 3):
    """TD-learn W on the training week and the forecast week, on-policy: the
    dispatcher uses the table while it learns (bonus lam * U * (1 - W)).
    Cached in data/lab/tables."""
    from ..training import training_scenarios
    from . import riders as RV
    rt = bench.rt
    tdir = OUT / "tables"
    tdir.mkdir(parents=True, exist_ok=True)
    weeks = None
    for lam in lams:
        key = rider_value_key(lam)
        f = tdir / f"{bench.city}_{key}.npz"
        if f.exists():
            bench.tables[key] = RV.RiderValue.load(f)
            continue
        if weeks is None:
            real, synth = training_scenarios(rt.bundle, rt.cfg, rt.scenario,
                                             rt.scenario.requests.sample_rate)
            weeks = [real, synth]
        rv = RV.RiderValue(48, rt.n_nodes, patience, lam=lam * bench.U, learn=True)
        spec = {"name": "R (training)", "patience": patience, "rider_value": lam, **R_BASE}
        t0 = time.perf_counter()
        for ep in range(episodes):
            served = []
            for w in weeks:
                pol, hooks, _ = dispatcher(bench, spec, w, rider_value=rv)
                res = E.run_lab(w, pol, None, patience=patience, hooks=[*hooks, rv])
                served.append(M.row(res, w, rt.cfg)["served_pct"])
            n, err = rv.take_stats()
            if (ep + 1) % 5 == 0 or ep == 0:
                log(f"{bench.city}: rider value lam {lam:g} episode {ep + 1}/{episodes}: "
                    f"served {served[0]:.1f}% / {served[1]:.1f}% (training / forecast week), "
                    f"{n} TD updates, mean |TD error| {err:.3f}")
        rv.finalize()
        rv.save(f)
        bench.tables[key] = rv
        log(f"{bench.city}: trained rider value lam {lam:g} in {time.perf_counter() - t0:.0f}s, "
            f"{int((rv.N > 0).sum())}/{rv.N.size} states seen")
    return bench


# --------------------------------------------------------------------------
# retrained value tables (lab env, training data only)
# --------------------------------------------------------------------------
TABLE_VARIANTS = {
    # name: (patience, idle_updates, idle_cost, beta_in_reward, kappa)
    "p3": (3, False, 0.0, 0.0, 0.0),
    "p3_idle": (3, True, 0.0, 0.0, 0.0),
    "p3_idle_rider": (3, True, 0.0, 0.5, 1.0),
}


def train_tables(bench: Bench, log, variants=None, episodes: int = 40, n_drivers=None):
    from ..training import training_scenarios
    rt = bench.rt
    tdir = OUT / "tables"
    tdir.mkdir(parents=True, exist_ok=True)
    weeks = None
    for name in variants or TABLE_VARIANTS:
        key = name if n_drivers is None else f"{name}_n{n_drivers}"
        f = tdir / f"{bench.city}_{key}.npz"
        if f.exists():
            bench.tables[key] = np.load(f)["V"]
            continue
        if weeks is None:
            real, synth = training_scenarios(rt.bundle, rt.cfg, rt.scenario,
                                             rt.scenario.requests.sample_rate)
            if n_drivers is not None:
                keep = E.fleet_keep(real.drivers.group, n_drivers, seed=0)
                real, synth = E.subset_fleet(real, keep), E.subset_fleet(synth, keep)
            weeks = [real, synth]
        P, idle, idle_cost, beta, kappa = TABLE_VARIANTS[name]
        agent = R.new_momaql("ours", rt.cfg, rt.n_nodes)
        terms = LP.RiderTerms(bench.U, beta=beta, kappa=kappa) if beta else None
        agent = LP.rider_aware(agent, terms, in_reward=bool(beta), idle_cost=idle_cost,
                               idle_updates=idle)
        t0 = time.perf_counter()
        E.train_agent(agent, weeks, episodes, patience=P)
        np.savez_compressed(f, V=agent.V)
        bench.tables[key] = agent.V.copy()
        log(f"{bench.city}: trained table {key} in {time.perf_counter() - t0:.0f}s")
    return bench


def mover_of(bench: Bench, spec: dict, sc, du, prices):
    kind = spec.get("mover", "none")
    if kind == "none":
        return None, None
    rcfg = RC.config_for_city(bench.rt.meta, bench.rt.cfg.utility.max_pickup_km)
    world = RC.RepositionWorld.from_scenario(sc, du.tt, rcfg)
    if kind == "demand":
        return RC.make_policy("demand", rcfg), world
    if kind == "random":
        return RC.make_policy("random", rcfg), world
    if kind == "value":
        return LP.ValueMover(margin=spec.get("margin", 0.0)), world
    if kind == "price":
        if prices is None:
            prices = LP.ZonePrices(sc.n_nodes)
        return LP.PriceMover(prices, bench.U, spec.get("horizon", 6.0)), world
    if kind in ("qtab", "dqn"):
        from . import learners as L
        rcfg2, refs = bench.tables[f"mover_cfg_{kind}"]
        world = RC.RepositionWorld.from_scenario(sc, du.tt, rcfg2)
        model = bench.tables[f"mover_{kind}"]
        mv = L.DecisionLearner(model, refs, rcfg2, sc.drivers.n, learn=False)
        return mv, world
    if kind == "rl":
        from ..reposition.sim import load_table
        q, meta = load_table(bench.rt.models_dir, world)
        rc = RC.RepositionConfig.from_dict(meta.get("config") or {})
        world = RC.RepositionWorld.from_scenario(sc, du.tt, rc)
        return RC.make_policy("rl", rc, table=q), world
    raise ValueError(kind)


def run_one(bench: Bench, spec: dict, seed: int) -> dict:
    sc, du = bench.scenario(seed, spec.get("drivers"))
    pol, hooks, prices = dispatcher(bench, spec, sc)
    mover, world = mover_of(bench, spec, sc, du, prices)
    if mover is not None and prices is not None and spec.get("mover") == "price":
        pass
    t0 = time.perf_counter()
    res = E.run_lab(sc, pol, du, patience=spec.get("patience", 0), world=world, mover=mover,
                    seed=SEED_BASE + seed, hooks=hooks, reach_growth=spec.get("reach"))
    row = M.row(res, sc, bench.rt.cfg, low_zones=bench.low_zones)
    row.update({"city": bench.city, "seed": int(seed), "spec": spec["name"],
                "seconds": round(time.perf_counter() - t0, 2)})
    return row


def run_grid(name: str, cities, specs, seeds=(0, 1, 2), log=print, train=None) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"{name}.jsonl"
    done = set()
    if out.exists():
        for line in out.read_text().splitlines():
            r = json.loads(line)
            done.add((r["city"], r["spec"], r["seed"]))
    with open(out, "a") as fh:
        for city in cities:
            bench = make_bench(city, log)
            if train is not None:
                train(bench, log)
            for spec in specs:
                for seed in seeds:
                    if (city, spec["name"], seed) in done:
                        continue
                    r = run_one(bench, spec, seed)
                    fh.write(json.dumps(r) + "\n")
                    fh.flush()
                    log(f"{city} {spec['name']:34s} s{seed} served {r['served_pct']:5.1f}% "
                        f"wait {r['wait_min'] or 0:5.2f} value {r['total_value']:9.0f} "
                        f"net {r['net_value']:9.0f} PT/FT {r['rate_ratio'] or 0:.3f} "
                        f"busyVar {r['util_var']:.4f} zoneSD {r['zone_service_sd'] or 0:.3f}")
    return out


# --------------------------------------------------------------------------
# grids
# --------------------------------------------------------------------------
def e1_specs():
    out = []
    for P in (0, 3):
        for algo in ("ours", "kang", "ours_myopic", "greedy_eff", "nearest"):
            out.append({"name": f"{algo} P{P}", "algo": algo, "patience": P})
    return out


def e2_specs():
    out = [{"name": "ours P3", "algo": "ours", "patience": 3}]
    for match in ("greedy", "optimal"):
        for beta in (0.1, 0.25, 0.5, 1.0, 2.0, 1e6):
            for kappa in (0.0, 1.0):
                if beta >= 1e6 and kappa:
                    continue
                b = "inf" if beta >= 1e6 else beta
                out.append({"name": f"ours {match} b{b} k{kappa:g} P3", "algo": "ours",
                            "match": match, "beta": beta, "kappa": kappa, "patience": 3})
    out.append({"name": "ours optimal P3", "algo": "ours", "match": "optimal", "patience": 3})
    return out


def e2b_specs():
    """Why does the learned value table decline so much, and what fixes it?"""
    S = []
    add = lambda name, **kw: S.append({"name": name, "algo": "ours", "patience": 3, **kw})  # noqa: E731
    add("ours (default table)")
    for fw in (0.0, 0.25, 0.5, 0.75):
        add(f"future weight {fw:g}", fw=fw)
    add("table p3 (retrained, waiting requests)", table="p3")
    add("table p3_idle (learns waiting)", table="p3_idle")
    add("table p3_idle_rider (rider term in reward)", table="p3_idle_rider")
    for beta in (0.25, 0.5, 1.0):
        add(f"default table + rider b{beta:g} k1", beta=beta, kappa=1.0)
        add(f"p3_idle + rider b{beta:g} k1", table="p3_idle", beta=beta, kappa=1.0)
    add("p3_idle optimal", table="p3_idle", match="optimal")
    add("p3_idle + rider b0.5 k1 optimal", table="p3_idle", beta=0.5, kappa=1.0,
        match="optimal")
    add("myopic + rider b0.5 k1 optimal", fw=0.0, beta=0.5, kappa=1.0, match="optimal")
    S.append({"name": "nearest P3", "algo": "nearest", "patience": 3})
    S.append({"name": "greedy_eff P3", "algo": "greedy_eff", "patience": 3})
    return S


def train_movers(bench: Bench, log, base_spec: dict, episodes: int = 24, kinds=("qtab", "dqn")):
    """Train tabular Q and Double DQN repositioning on the training weeks (dispatcher
    view), with the given dispatcher, patience 3. Cached in data/lab/tables."""
    import pickle

    from ..reposition.sim import reward_refs
    from ..training import training_scenarios
    from . import learners as L
    rt = bench.rt
    tdir = OUT / "tables"
    tdir.mkdir(parents=True, exist_ok=True)
    rcfg = RC.config_for_city(rt.meta, rt.cfg.utility.max_pickup_km)
    weeks = None
    for kind in kinds:
        f = tdir / f"{bench.city}_mover_{kind}.pkl"
        if f.exists():
            model, refs = pickle.loads(f.read_bytes())
            bench.tables[f"mover_{kind}"] = model
            bench.tables[f"mover_cfg_{kind}"] = (rcfg, refs)
            continue
        if weeks is None:
            real, synth = training_scenarios(rt.bundle, rt.cfg, rt.scenario,
                                             rt.scenario.requests.sample_rate)
            weeks = [real, synth]
            pol, hooks, _ = dispatcher(bench, base_spec, real)
            base = E.run_lab(real, pol, None, patience=3, hooks=hooks)
            refs = reward_refs(base, real.drivers, rt.cfg.fairness.min_hours_for_rate,
                               real.timeline.slot_minutes)
        worlds = [RC.RepositionWorld.from_scenario(w, w.utility.tt, rcfg) for w in weeks]
        if kind == "qtab":
            model = L.TabularBackend(RC.QTable(worlds[0].space.n, worlds[0].n_actions), rcfg)
        else:
            model = L.DQNBackend(L.n_features(worlds[0].n_actions), worlds[0].n_actions,
                                 seed=rcfg.seed)
        t0 = time.perf_counter()
        for ep in range(episodes):
            eps = rcfg.epsilon_start + min(1.0, ep / max(0.8 * (episodes - 1), 1)) * (
                rcfg.epsilon_end - rcfg.epsilon_start)
            for j, (w, world) in enumerate(zip(weeks, worlds)):
                pol, hooks, _ = dispatcher(bench, base_spec, w)
                mv = L.DecisionLearner(model, refs, rcfg, w.drivers.n, learn=True, epsilon=eps)
                E.run_lab(w, pol, None, patience=3, world=world, mover=mv,
                          seed=rcfg.seed + 100 * ep + j, hooks=hooks)
            if (ep + 1) % 6 == 0:
                extra = f", loss {np.mean(model.losses[-200:]):.4f}" if kind == "dqn" and \
                    model.losses else ""
                log(f"{bench.city}: {kind} episode {ep + 1}/{episodes} eps {eps:.2f} "
                    f"mean reward {np.mean(mv.rewards) if mv.rewards else 0:.3f}, "
                    f"moves {mv.moves}/{mv.decisions}{extra}")
        f.write_bytes(pickle.dumps((model, refs)))
        bench.tables[f"mover_{kind}"] = model
        bench.tables[f"mover_cfg_{kind}"] = (rcfg, refs)
        log(f"{bench.city}: trained {kind} mover in {time.perf_counter() - t0:.0f}s")
    return bench


BEST = {
    "A": {"table": "p3_idle", "beta": 0.5, "kappa": 1.0, "match": "optimal"},
    "B": {"fw": 0.0, "beta": 0.5, "kappa": 1.0, "match": "optimal"},
}


def e3_specs():
    """Zone prices (rider fairness across pickup zones) on the two best dispatchers."""
    S = []
    for k, base in BEST.items():
        S.append({"name": f"{k}", "algo": "ours", "patience": 3, **base})
        for eta in (0.02, 0.05, 0.1):
            for lam_max in (0.5, 1.0):
                S.append({"name": f"{k} + zone prices eta{eta:g} max{lam_max:g}", "algo": "ours",
                          "patience": 3, **base,
                          "prices": {"eta": eta, "lam_max": lam_max, "tau_slots": 12.0}})
    return S


def e4_specs():
    """Fleet size (supply tightness): 200, 150 and 120 drivers, same requests."""
    S = []
    for n in (200, 150, 120):
        tag = f"n{n}"
        S.append({"name": f"ours {tag}", "algo": "ours", "patience": 3, "drivers": n})
        S.append({"name": f"A {tag}", "algo": "ours", "patience": 3, "drivers": n, **BEST["A"]})
        S.append({"name": f"B {tag}", "algo": "ours", "patience": 3, "drivers": n, **BEST["B"]})
        S.append({"name": f"nearest {tag}", "algo": "nearest", "patience": 3, "drivers": n})
    return S


def e5_specs():
    """Repositioning under the best dispatchers, at 200 and 150 drivers."""
    S = []
    for n in (200, 150):
        for k in ("A", "B"):
            for mover in ("none", "demand", "random", "value", "price", "rl"):
                if mover == "value" and k == "B":
                    continue
                spec = {"name": f"{k} n{n} + {mover}", "algo": "ours", "patience": 3,
                        "drivers": n, "mover": mover, **BEST[k]}
                if mover == "price":
                    spec["prices"] = {"eta": 0.05, "lam_max": 1.0, "tau_slots": 12.0}
                S.append(spec)
    return S


def e6_specs():
    """Learned repositioning (tabular Q and Double DQN, trained with dispatcher B)
    against no repositioning and the heuristics, at 200 and 150 drivers."""
    S = []
    for n in (200, 150):
        for mover in ("none", "demand", "qtab", "dqn"):
            S.append({"name": f"B n{n} + {mover}", "algo": "ours", "patience": 3,
                      "drivers": n, "mover": mover, **BEST["B"]})
    return S


def _train_e6(bench, log):
    train_tables(bench, log, ["p3_idle"])
    train_movers(bench, log, {"name": "B", "algo": "ours", "patience": 3, **BEST["B"]})


def e7_specs():
    """The fix in the thesis protocol itself: a request lives one 5-minute slot."""
    return [{"name": "ours P0", "algo": "ours", "patience": 0},
            {"name": "B P0", "algo": "ours", "patience": 0, **BEST["B"]},
            {"name": "A P0", "algo": "ours", "patience": 0, **BEST["A"]},
            {"name": "kang P0", "algo": "kang", "patience": 0},
            {"name": "nearest P0", "algo": "nearest", "patience": 0}]


def e8_specs():
    """Never refuse a rider with a driver in reach (beta -> infinity) against beta 0.5."""
    hard = {**BEST["B"], "beta": 1e6, "kappa": 0.0}
    return [{"name": f"B P{P}", "algo": "ours", "patience": P, **BEST["B"]} for P in (0, 3)] + \
        [{"name": f"B hard P{P}", "algo": "ours", "patience": P, **hard} for P in (0, 3)] + \
        [{"name": "B hard at last chance P3", "algo": "ours", "patience": 3, **BEST["B"],
          "hard_last": True}]


R_LAMS = (1.0, 0.5, 2.0)


def e9_specs():
    """Refusals (a rider left waiting while a driver it could have had stays free),
    the no-refusal floor, and the rider-side learned value R against rule B."""
    hard = {**BEST["B"], "beta": 1e6, "kappa": 0.0}
    S = []
    for P in (0, 3):
        S += [{"name": f"ours P{P}", "algo": "ours", "patience": P},
              {"name": f"ours no-refusal P{P}", "algo": "ours", "patience": P, "floor": True},
              {"name": f"B P{P}", "algo": "ours", "patience": P, **BEST["B"]},
              {"name": f"B no-refusal P{P}", "algo": "ours", "patience": P, **BEST["B"],
               "floor": True},
              {"name": f"B hard P{P}", "algo": "ours", "patience": P, **hard}]
    for lam in R_LAMS:
        S.append({"name": f"R lam{lam:g} P3", "patience": 3, "rider_value": lam, **R_BASE})
    return S


def e10_specs():
    """Probe: how many riders would a wider pickup reach for riders who have
    waited serve (fixed schedules, no learning yet), on B with no refusals."""
    base = {"algo": "ours", "patience": 3, **BEST["B"], "floor": True}
    return [{"name": "B no-refusal P3", **base},
            {"name": "reach x1.5 at last chance", **base, "reach": (1, 1, 1, 1.5)},
            {"name": "reach x1.25 / x1.5 after 5 / 10 min", **base, "reach": (1, 1.25, 1.5, 1.5)},
            {"name": "reach x1.5 / x2 after 5 / 10 min", **base, "reach": (1, 1.5, 2, 2)}]


GRIDS = {"e1": e1_specs, "e2": e2_specs, "e2b": e2b_specs, "e3": e3_specs, "e4": e4_specs,
         "e5": e5_specs, "e6": e6_specs, "e7": e7_specs, "e8": e8_specs, "e9": e9_specs,
         "e10": e10_specs}
TRAIN = {"e2b": lambda bench, log: train_tables(bench, log),
         "e9": lambda bench, log: train_rider_values(bench, log, lams=R_LAMS),
         "e3": lambda bench, log: train_tables(bench, log, ["p3_idle"]),
         "e4": lambda bench, log: train_tables(bench, log, ["p3_idle"]),
         "e5": lambda bench, log: train_tables(bench, log, ["p3_idle"]),
         "e6": _train_e6,
         "e7": lambda bench, log: train_tables(bench, log, ["p3_idle"])}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("grid", choices=sorted(GRIDS))
    ap.add_argument("--cities", nargs="+", default=paths.CITY_IDS)
    ap.add_argument("--seeds", type=int, default=3)
    args = ap.parse_args(argv)
    quiet_research_logs()
    run_grid(args.grid, args.cities, GRIDS[args.grid](), seeds=tuple(range(args.seeds)),
             train=TRAIN.get(args.grid))
    return 0


if __name__ == "__main__":
    sys.exit(main())
