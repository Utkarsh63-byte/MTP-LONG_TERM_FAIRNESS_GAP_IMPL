"""Train the repositioning models of one city, offline and leak-free.

Two models learn the same decision from the same experience: the Q-table
(``train_reposition``) and the Double DQN (``train_dqn``, PyTorch). Experience
comes only from data before the test week, in the dispatcher's view of the city
(the same protocol as ``fairfare.training``):

* the real training week (its trips thinned at the calibrated sample rate, one
  request sample per variant seed), and
* a synthetic week drawn from the seasonal-naive forecast (demand one week
  earlier), one Poisson draw per variant seed.

Both run with travel tables built from trips before the test week only, for
what really happens as well as for what the dispatcher believes. The
dispatcher is the app's default rule, FairFare + riders (``ours_riders``),
unchanged; it allocates, the repositioning agent learns where free drivers
should wait. Each episode runs one training-week sample and one forecast week;
exploration falls from epsilon 0.4 to 0.05 over the first 80 % of the episodes.

Run:  ../.venv/bin/python -m fairfare.reposition.train nyc   (or chicago, bengaluru, all)
      --model qtable | dqn | both (default both)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from .. import paths, quiet_research_logs
from ..algorithms import registry
from ..bundle import load_bundle, load_bundle_from_path
from ..sim import adapter as A
from . import core as C
from . import sim as S

DISPATCHER = "ours_riders"      # the app's default rule (FairFare + riders)
TABLE = S.TABLE_STEM
MODELS = ("qtable", "dqn")


def city_world(sc, dispatch_tt, meta, cfg_rl, rcfg=None, sample_rate=None):
    rcfg = rcfg or C.config_for_city(meta, cfg_rl.utility.max_pickup_km)
    return C.RepositionWorld.from_scenario(sc, dispatch_tt, rcfg, sample_rate=sample_rate)


def training_weeks(bundle, cfg, sample_rate: float, variants: int, seed: int):
    """[(name, scenario)] in the dispatcher's view; nothing from the test week."""
    test_sc = A.build_scenario(bundle, cfg, "test", sample_rate=sample_rate)
    out = []
    for k in range(variants):
        s = int(seed) + k
        real = A.build_scenario(bundle, cfg, "train", sample_rate=sample_rate,
                                seed=None if k == 0 else s)
        real = A.with_utility(real, A.dispatch_utility_for(real, bundle))
        out.append((f"training week (sample {k})", real))
        synth = A.seasonal_naive_week(cfg, test_sc, bundle, seed=s)
        synth = A.with_utility(synth, A.dispatch_utility_for(synth, bundle))
        out.append((f"forecast week (draw {k})", synth))
    return out


@dataclass
class Setup:
    """Everything both learners share for one city."""
    bundle: object
    mdir: Path
    cfg: object
    weeks: list
    world: C.RepositionWorld
    rc: C.RepositionConfig
    dispatcher: object
    refs: C.RewardRefs
    variants: int
    unit: str
    t_start: float


def prepare(city_id: str | None = None, *, bundle_path=None, models_dir=None,
            variants: int = 3, rcfg=None, unit: str = "money", log=None) -> Setup:
    say = log or (lambda msg: None)
    bundle = (load_bundle_from_path(bundle_path) if bundle_path is not None
              else load_bundle(city_id))
    mdir = Path(models_dir) if models_dir is not None else paths.models_dir(bundle.id)
    om = A.read_omegas(mdir, unit)
    if om is None:
        raise FileNotFoundError(f"no omegas.json in {mdir}: train the dispatchers first "
                                f"(python -m fairfare.training {bundle.id})")
    cfg = A.make_config(bundle.meta, unit)
    cfg.protocol.sample_rate = float(om["sample_rate"])
    A.apply_omegas(cfg, om)
    t_start = time.perf_counter()

    weeks = training_weeks(bundle, cfg, float(om["sample_rate"]), variants,
                           seed=(rcfg or C.RepositionConfig()).seed)
    sc0 = weeks[0][1]
    world = city_world(sc0, sc0.utility.tt, bundle.meta, cfg, rcfg,
                       sample_rate=float(om["sample_rate"]))
    dispatcher = registry.make_policy(DISPATCHER, cfg, sc0, models_dir=mdir)

    # reward normalisers: the training week without repositioning
    base = S.run_reposition_replay(sc0, dispatcher, None, world, None, method="no repositioning")
    refs = S.reward_refs(base, sc0.drivers, cfg.fairness.min_hours_for_rate,
                         sc0.timeline.slot_minutes)
    say(f"{bundle.id}: refs trip {refs.trip_value:.2f}, value/h {refs.rate_per_hour:.2f}, "
        f"{len(weeks)} training weeks, {world.space.n} states x {world.n_actions} actions")
    return Setup(bundle=bundle, mdir=mdir, cfg=cfg, weeks=weeks, world=world, rc=world.cfg,
                 dispatcher=dispatcher, refs=refs, variants=int(variants), unit=unit,
                 t_start=t_start)


def epsilon_at(rc: C.RepositionConfig, ep: int, episodes: int) -> float:
    frac = ep / max(episodes - 1, 1)
    return rc.epsilon_start + min(1.0, frac / 0.8) * (rc.epsilon_end - rc.epsilon_start)


def run_episode(su: Setup, ep: int, mover, learn) -> dict:
    """One episode: a training-week sample and a forecast week, learning online."""
    rc, world = su.rc, su.world
    tot = {"reward": 0.0, "updates": 0, "moves": 0, "value": 0.0}
    for j in (2 * (ep % su.variants), 2 * (ep % su.variants) + 1):
        _name, sc = su.weeks[j]
        w = C.RepositionWorld(world.dist, sc.utility.tt.tau, world.forecast,
                              world.slot_minutes, world.fare_per_km, rc,
                              kernel_km=world.kernel_km)
        res = S.run_reposition_replay(sc, su.dispatcher, None, w, mover, refs=su.refs,
                                      learn=learn, seed=rc.seed + 1000 * ep + j)
        rep = res.meta["reposition"]
        tot["reward"] += rep["reward_sum"]
        tot["updates"] += rep["updates"]
        tot["moves"] += rep["started"]
        tot["value"] += float(res.cum_utility.sum())
    return tot


def _meta(su: Setup, episodes: int, hist: list, secs: float) -> dict:
    refs = su.refs
    return {"city": su.bundle.id, "episodes": episodes, "variants": su.variants,
            "dispatcher": DISPATCHER, "unit": su.unit,
            "trained_on": ["training week", "seasonal-naive forecast week"],
            "tables": "travel tables from trips before the test week (world and dispatcher)",
            "forecast": f"seasonal naive, {su.rc.forecast_weeks} week(s) of lags of 168 h or more",
            "refs": {"trip_value": refs.trip_value, "rate_per_hour": refs.rate_per_hour,
                     "slot_minutes": refs.slot_minutes},
            "config": su.rc.to_dict(), "kernel_km": su.world.kernel_km,
            "history": hist, "seconds": secs,
            "created": datetime.now().isoformat(timespec="seconds")}


def train_reposition(city_id: str | None = None, *, bundle_path=None, models_dir=None,
                     episodes: int | None = None, variants: int = 3, rcfg=None,
                     unit: str = "money", log=None) -> dict:
    """The Q-table (mode ``rl``): ``reposition.npz`` and ``reposition.json``."""
    say = log or (lambda msg: None)
    su = prepare(city_id, bundle_path=bundle_path, models_dir=models_dir, variants=variants,
                 rcfg=rcfg, unit=unit, log=log)
    rc, world = su.rc, su.world
    episodes = int(episodes if episodes is not None else rc.episodes)
    table = C.QTable(world.space.n, world.n_actions)
    hist = []
    for ep in range(episodes):
        eps = epsilon_at(rc, ep, episodes)
        mover = C.make_policy("rl", rc, table=table, epsilon=eps)
        tot = run_episode(su, ep, mover, table)
        hist.append({"episode": ep + 1, "epsilon": round(eps, 4),
                     "mean_reward": tot["reward"] / max(tot["updates"], 1),
                     "moves": tot["moves"], "value": tot["value"]})
        if (ep + 1) % 5 == 0 or ep == episodes - 1:
            say(f"{su.bundle.id}: episode {ep + 1}/{episodes} eps {eps:.2f} mean reward "
                f"{hist[-1]['mean_reward']:.3f} moves {tot['moves']}")

    visited = int((table.N.sum(axis=1) > 0).sum())
    secs = round(time.perf_counter() - su.t_start, 1)
    meta = _meta(su, episodes, hist, secs)
    meta.update({"states_visited": visited, "states_total": int(world.space.n),
                 "pairs_visited": int((table.N > 0).sum()), "updates": int(table.N.sum())})
    table.save(su.mdir / TABLE, neighbours=world.neighbours, meta=meta)
    say(f"{su.bundle.id}: saved {su.mdir / (TABLE + '.npz')} ({visited}/{world.space.n} states "
        f"visited, {secs}s)")
    return {"city": su.bundle.id, "model": "qtable", "states_visited": visited,
            "states_total": world.space.n, "seconds": secs, "models_dir": str(su.mdir)}


def train_dqn(city_id: str | None = None, *, bundle_path=None, models_dir=None,
              episodes: int | None = None, variants: int = 3, rcfg=None, dcfg=None,
              unit: str = "money", log=None) -> dict:
    """The Double DQN (mode ``dqn``): ``reposition_dqn.pt`` and ``reposition_dqn.json``.
    Same weeks, episodes, exploration, reward and transitions as the Q-table."""
    from . import dqn as D

    say = log or (lambda msg: None)
    su = prepare(city_id, bundle_path=bundle_path, models_dir=models_dir, variants=variants,
                 rcfg=rcfg, unit=unit, log=log)
    rc, world = su.rc, su.world
    episodes = int(episodes if episodes is not None else rc.episodes)
    dcfg = dcfg or D.DQNConfig()
    net = D.DoubleDQN(C.n_features(world.n_actions), world.n_actions, dcfg, seed=rc.seed,
                      gamma=rc.gamma)
    hist = []
    for ep in range(episodes):
        eps = epsilon_at(rc, ep, episodes)
        mover = C.make_policy("dqn", rc, network=net, epsilon=eps)
        steps0, n_loss = net.steps, len(net.losses)
        tot = run_episode(su, ep, mover, net)
        losses = net.losses[n_loss:]
        hist.append({"episode": ep + 1, "epsilon": round(eps, 4),
                     "mean_reward": tot["reward"] / max(tot["updates"], 1),
                     "moves": tot["moves"], "value": tot["value"],
                     "transitions": tot["updates"], "gradient_steps": net.steps - steps0,
                     "loss": float(np.mean(losses)) if losses else None})
        if (ep + 1) % 5 == 0 or ep == episodes - 1:
            loss = hist[-1]["loss"]
            say(f"{su.bundle.id}: dqn episode {ep + 1}/{episodes} eps {eps:.2f} mean reward "
                f"{hist[-1]['mean_reward']:.3f} moves {tot['moves']} loss "
                f"{'-' if loss is None else f'{loss:.4f}'}")

    secs = round(time.perf_counter() - su.t_start, 1)
    meta = _meta(su, episodes, hist, secs)
    meta.update({"transitions": int(net.added), "gradient_steps": int(net.steps)})
    net.save(su.mdir / D.STEM, neighbours=world.neighbours, meta=meta)
    say(f"{su.bundle.id}: saved {su.mdir / (D.STEM + '.pt')} ({net.n_parameters} weights, "
        f"{net.added} transitions, {net.steps} gradient steps, {secs}s)")
    return {"city": su.bundle.id, "model": "dqn", "parameters": net.n_parameters,
            "transitions": int(net.added), "gradient_steps": int(net.steps),
            "seconds": secs, "models_dir": str(su.mdir)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Train FairFare's repositioning models "
                                             "(the Q-table and the Double DQN)")
    ap.add_argument("city", choices=paths.CITY_IDS + ["all"])
    ap.add_argument("--model", choices=[*MODELS, "both"], default="both")
    ap.add_argument("--episodes", type=int, default=None)
    ap.add_argument("--variants", type=int, default=3)
    args = ap.parse_args(argv)
    quiet_research_logs()
    models = MODELS if args.model == "both" else (args.model,)
    for c in (paths.CITY_IDS if args.city == "all" else [args.city]):
        for m in models:
            fn = train_reposition if m == "qtable" else train_dqn
            out = fn(c, episodes=args.episodes, variants=args.variants,
                     log=lambda msg: print(msg, flush=True))
            print(json.dumps(out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
