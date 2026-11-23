"""Research lab: the generalised simulator stays the research environment at its defaults."""
from __future__ import annotations

import numpy as np
import pytest

from fairfare.algorithms import registry as R
from fairfare.engine.replay import run_replay
from fairfare.lab import env as E
from fairfare.lab import metrics as M
from fairfare.lab import policies as LP
from fairfare.sim import adapter as A

ARRAYS = ["cum_utility", "busy_slots", "n_trips", "assign_req", "assign_drv", "assign_slot",
          "assign_utility", "assign_occupancy", "busy_by_slot", "online_by_slot"]


@pytest.fixture(scope="module")
def rt(tmp_path_factory, tiny_bundle_path):
    from fairfare import training
    out = tmp_path_factory.mktemp("lab_models")
    training.train_city(bundle_path=tiny_bundle_path, models_dir=out, episodes=2)
    return A.load_runtime("tiny", bundle_path=tiny_bundle_path, models_dir=out, personas=False)


def _pol(rt, algo="ours"):
    return R.make_policy(algo, rt.cfg, rt.scenario, models_dir=rt.models_dir)


@pytest.mark.parametrize("algo", ["ours", "kang", "greedy_eff", "nearest"])
def test_no_patience_no_mover_is_the_research_replay(rt, algo):
    ref = run_replay(rt.scenario, _pol(rt, algo), rt.dispatch_utility)
    res = E.run_lab(rt.scenario, _pol(rt, algo), rt.dispatch_utility, patience=0)
    for k in ARRAYS:
        assert np.array_equal(getattr(res, k), getattr(ref, k)), k
    assert res.n_servable == ref.n_servable


def test_patience_lets_requests_wait_and_records_waits(rt):
    res = E.run_lab(rt.scenario, _pol(rt), rt.dispatch_utility, patience=3)
    lab = res.meta["lab"]
    rq = rt.scenario.requests
    got = lab["asg_slot"] >= 0
    delay = lab["asg_slot"][got] - rq.slot[got]
    assert (delay >= 0).all() and (delay <= 3).all() and (delay > 0).any()
    base = E.run_lab(rt.scenario, _pol(rt), rt.dispatch_utility, patience=0)
    assert got.sum() >= (base.meta["lab"]["asg_slot"] >= 0).sum()
    row = M.row(res, rt.scenario, rt.cfg)
    assert 0 < row["served_pct"] <= 100
    assert row["served_pct"] + row["lost_no_reach_pct"] + row["lost_declined_pct"] == \
        pytest.approx(100.0)
    assert row["wait_min"] > 0


def test_rider_terms_raise_service_and_infinite_beta_serves_everything_in_reach(rt):
    U = 5.0
    base = M.row(E.run_lab(rt.scenario, _pol(rt), rt.dispatch_utility, patience=2),
                 rt.scenario, rt.cfg)
    ra = LP.rider_aware(_pol(rt), LP.RiderTerms(U, beta=1e6))
    forced = M.row(E.run_lab(rt.scenario, ra, rt.dispatch_utility, patience=2),
                   rt.scenario, rt.cfg)
    assert forced["served_pct"] >= base["served_pct"]
    assert forced["lost_declined_pct"] <= base["lost_declined_pct"]


class _Never:
    """A dispatcher that matches nobody."""

    def assign(self, ctx):
        return np.empty((0, 2), np.int64)


def test_refusals_are_counted_and_a_score_floor_removes_them(rt):
    res = E.run_lab(rt.scenario, _Never(), rt.dispatch_utility, patience=1)
    lab = res.meta["lab"]
    assert lab["refused"].any()
    assert not (lab["refused"] & ~lab["reach"]).any()      # refused => a driver was in reach
    row = M.row(res, rt.scenario, rt.cfg)
    assert row["served_pct"] == 0
    assert row["refused_pct"] > 0
    assert row["lost_refused_pct"] == pytest.approx(row["refused_pct"])
    assert row["lost_refused_pct"] <= row["lost_declined_pct"] + 1e-9

    floor = LP.rider_aware(_pol(rt), None, future_weight=1.0, floor=1e-6)
    res2 = E.run_lab(rt.scenario, floor, rt.dispatch_utility, patience=2)
    assert not res2.meta["lab"]["refused"].any()
    row2 = M.row(res2, rt.scenario, rt.cfg)
    assert row2["refused_pct"] == 0 and row2["lost_refused_pct"] == 0


def test_rider_value_td_rule_on_a_hand_made_history():
    from types import SimpleNamespace

    from fairfare.lab import riders as RV
    rq = SimpleNamespace(o=np.array([0, 1]), slot=np.array([0, 0]))
    rv = RV.RiderValue(n_profiles=2, n_zones=2, patience=2, lam=10.0, prior=0.5, learn=True)
    rv.reset(None)
    rv.on_round(0, 0, [0, 1], [], 2, rq)        # both left waiting at age 0
    assert rv.N.sum() == 0                       # nothing to learn from yet
    rv.on_round(1, 1, [0, 1], [0], 2, rq)       # rider 0 served, rider 1 waits again
    assert rv.W[0, 0, 0] == pytest.approx(1.0)  # first visit: step 1, target "served"
    assert rv.W[0, 1, 0] == pytest.approx(0.5)  # bootstrap from W[1, 1, 1] (prior)
    rv.on_round(2, 1, [1], [], 2, rq)           # rider 1 at its last chance, not served
    assert rv.W[1, 1, 1] == pytest.approx(0.0)  # lost
    assert rv.N[0, 0, 0] == 1 and rv.N[0, 1, 0] == 1 and rv.N[1, 1, 1] == 1
    ctx = SimpleNamespace(t=3, profile=0, req_o=np.array([0, 1, 1]),
                          req_age=np.array([0, 0, 2]), patience=2)
    b = rv.bonus(ctx)
    assert b[0] == pytest.approx(0.0)           # would surely be served later anyway
    assert b[1] == pytest.approx(10.0 * (1 - rv.W[0, 1, 0]))
    assert b[2] == pytest.approx(10.0)          # last chance: full price of a lost rider


def test_rider_value_learns_on_the_simulator_and_never_refuses(rt):
    from fairfare.lab import riders as RV
    sc = rt.scenario
    rv = RV.RiderValue(n_profiles=48, n_zones=sc.n_nodes, patience=2, lam=5.0, learn=True)
    pol = LP.rider_aware(_pol(rt), rv, future_weight=0.0, floor=1e-6)
    for _ in range(3):
        E.run_lab(sc, pol, rt.dispatch_utility, patience=2, hooks=[rv])
    assert rv.N.sum() > 0
    assert (rv.W >= 0).all() and (rv.W <= 1).all()
    rv.finalize()
    assert not rv.learn
    assert (rv.W >= 0).all() and (rv.W <= 1).all()
    res = E.run_lab(sc, pol, rt.dispatch_utility, patience=2, hooks=[rv])
    assert not res.meta["lab"]["refused"].any()


def test_reach_growth_of_one_changes_nothing_and_growth_bounds_the_pickups(rt):
    def pol():
        return LP.rider_aware(_pol(rt), None, future_weight=0.0, floor=1e-6)
    a = E.run_lab(rt.scenario, pol(), rt.dispatch_utility, patience=2)
    b = E.run_lab(rt.scenario, pol(), rt.dispatch_utility, patience=2, reach_growth=(1, 1, 1))
    for k in ARRAYS:
        assert np.array_equal(getattr(a, k), getattr(b, k)), k
    grow = (1.0, 2.0, 4.0)
    c = E.run_lab(rt.scenario, pol(), rt.dispatch_utility, patience=2, reach_growth=grow)
    lab = c.meta["lab"]
    rq = rt.scenario.requests
    R = float(rt.scenario.cfg.utility.max_pickup_km)
    got = np.flatnonzero(lab["asg_slot"] >= 0)
    age = lab["asg_slot"][got] - rq.slot[got]
    assert (lab["pick_km"][got] <= R * np.asarray(grow)[age] + 1e-9).all()
    assert (lab["pick_km"][got][age == 0] <= R + 1e-9).all()


def test_zone_prices_rise_for_under_served_zones():
    zp = LP.ZonePrices(3, eta=0.5, tau_slots=1e9)
    for _ in range(5):
        zp.on_slot(0, [0, 0, 1, 1, 2, 2], [0, 0, 1, 1], [])
    assert zp.lam[2] > 0 and zp.lam[0] == 0 and zp.lam[1] == 0


def test_fleet_subset_keeps_the_group_mix(rt):
    g = rt.scenario.drivers.group
    keep = E.fleet_keep(g, 8, seed=1)
    assert keep.sum() == 8
    sub = E.subset_fleet(rt.scenario, keep)
    assert sub.drivers.n == 8
    assert abs((sub.drivers.group == 0).mean() - (g == 0).mean()) < 0.2
    assert np.array_equal(E.fleet_keep(g, 8, seed=1), keep)
