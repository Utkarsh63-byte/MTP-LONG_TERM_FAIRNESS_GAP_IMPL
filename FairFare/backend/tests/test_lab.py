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
