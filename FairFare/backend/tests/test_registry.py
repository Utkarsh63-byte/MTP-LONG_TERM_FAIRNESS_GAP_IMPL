"""Phase 1 - algorithm registry (research algorithms), explain, resync."""
from __future__ import annotations

import numpy as np
import pytest

from fairfare.algorithms import registry as R
from fairfare.sim import adapter as A

RESEARCH_IDS = ["greedy_eff", "greedy", "reassign", "laf", "brp", "kang", "ours"]
# the app's ten rules, in display order, with their families (user test 3)
TEN_RULES = [("nearest", "apps"), ("greedy_eff", "apps"),
             ("greedy", "paper"), ("reassign", "paper"), ("laf", "paper"), ("brp", "paper"),
             ("kang", "paper"), ("ours", "yours"),
             ("ours_hungarian", "new"), ("nash_hours", "new")]


@pytest.fixture(scope="module")
def world(tiny_bundle_path, tmp_path_factory):
    rt = A.load_runtime("tiny", bundle_path=tiny_bundle_path,
                        models_dir=tmp_path_factory.mktemp("m"), personas=False)
    return rt


def test_registry_lists_every_contract_algorithm():
    ids = [a["id"] for a in R.list_algorithms()]
    for i in RESEARCH_IDS:
        assert i in ids
    fams = {a["id"]: a["family"] for a in R.list_algorithms()}
    assert fams["kang"] == "paper" and fams["ours"] == "yours"
    assert fams["greedy_eff"] == "apps"


def test_the_app_has_exactly_the_ten_rules_in_order():
    algos = R.list_algorithms()
    assert [(a["id"], a["family"]) for a in algos] == TEN_RULES
    assert all(a["available"] for a in algos)
    for gone in ("hungarian", "maxmin_rate"):
        with pytest.raises(KeyError):
            R.get_spec(gone)
        with pytest.raises(KeyError):
            R.make_policy(gone, None, None)


def test_every_rule_says_what_fair_means_and_how_it_matches():
    for a in R.list_algorithms():
        assert isinstance(a["fair_means"], str) and a["fair_means"], a["id"]
        assert isinstance(a["matching"], str) and a["matching"], a["id"]
    by = {a["id"]: a for a in R.list_algorithms()}
    assert "weekly totals" in by["kang"]["fair_means"]
    assert "per hour" in by["ours"]["fair_means"]
    assert by["ours_hungarian"]["matching"] == "optimal matching per batch"


@pytest.mark.parametrize("algo", RESEARCH_IDS)
def test_every_research_algorithm_runs(world, algo):
    from ltf.sim.env import Environment
    pol = R.make_policy(algo, world.cfg, world.scenario, allow_untrained=True)
    res = Environment(world.scenario).run(pol, method=algo)
    assert res.n_assigned > 0
    # one open trip per driver at a time
    slots = res.assign_slot
    for v in np.unique(res.assign_drv):
        s = slots[res.assign_drv == v]
        occ = res.assign_occupancy[res.assign_drv == v]
        assert np.all(s[1:] >= s[:-1] + occ[:-1] - 0) or len(s) == 1


def _context_with_choices(world):
    """Advance a research Environment until a slot offers a real choice."""
    from ltf.sim.env import Environment

    captured = {}

    class Spy:
        def __init__(self, inner):
            self.inner = inner

        def reset(self, sc):
            self.inner.reset(sc)

        def assign(self, ctx):
            if "ctx" not in captured and ctx.m >= 1 and ctx.feasible[0].sum() >= 2:
                captured["ctx"] = ctx
            return self.inner.assign(ctx)

    pol = R.make_policy("ours", world.cfg, world.scenario, allow_untrained=True)
    pol.V[:] = np.random.default_rng(0).normal(0, 0.5, pol.V.shape)
    Environment(world.scenario).run(Spy(pol), method="spy")
    return pol, captured["ctx"]


def test_explain_matches_the_policy_score_exactly(world):
    pol, ctx = _context_with_choices(world)
    rows = R.explain(pol, ctx, 0)
    ci = np.flatnonzero(ctx.feasible[0])
    ri = np.zeros(len(ci), np.int64)
    score, *_ = pol._score(ctx, ri, ci)
    by_col = {r["driver_col"]: r for r in rows}
    for c, s in zip(ci, score):
        r = by_col[int(c)]
        assert r["score"] == pytest.approx(float(s), abs=1e-9)
        assert r["score"] == pytest.approx(
            r["value"] - r["pay_penalty"] - r["access_penalty"] + r["future"], abs=1e-9)
    assert [r["score"] for r in rows] == sorted((r["score"] for r in rows), reverse=True)


def test_resync_rebuilds_trackers_from_outcomes(world):
    from ltf.methods.greedy import make_efficiency_only
    from ltf.sim.env import Environment

    res = Environment(world.scenario).run(make_efficiency_only(world.cfg))
    pol = R.make_policy("ours", world.cfg, world.scenario, allow_untrained=True)
    pol.reset(world.scenario)
    st = R.FleetState.from_result(res, world.scenario.drivers)
    R.resync(pol, st)
    hours = np.maximum(world.scenario.drivers.online_hours, 1e-12)
    online = np.maximum(world.scenario.drivers.online_slots, 1)
    assert np.allclose(pol._tr_fair.x, res.cum_utility / hours)
    assert np.allclose(pol._tr_util.x, res.busy_slots / online)
    assert pol._tr_fair.total() == pytest.approx(float(np.var(res.cum_utility / hours)))


def test_trained_model_is_required_unless_allowed(world, tmp_path):
    with pytest.raises(FileNotFoundError):
        R.make_policy("ours", world.cfg, world.scenario, models_dir=tmp_path)
