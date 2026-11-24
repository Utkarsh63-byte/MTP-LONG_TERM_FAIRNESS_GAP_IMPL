"""Phase 2 - new allocation rules (docs/specs/algorithms.md, section 1).

nearest, ours_hungarian: registered, run in the research
Environment, propose only feasible one-to-one pairs, and their explanations add
up. The shared optimal-matching helper is checked against scipy and greedy.
"""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from fairfare.algorithms import new_policies as NP
from fairfare.algorithms import registry as R
from fairfare.sim import adapter as A

NEW_IDS = ["nearest", "ours_hungarian"]
PARTS = ("driver_col", "driver_id", "value", "pay_penalty", "pay_within", "pay_between",
         "access_penalty", "future", "score", "occupancy_slots", "group")


@pytest.fixture(scope="module")
def world(tiny_bundle_path, tmp_path_factory):
    return A.load_runtime("tiny", bundle_path=tiny_bundle_path,
                          models_dir=tmp_path_factory.mktemp("m"), personas=False)


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def make_ctx(utility, feasible=None, *, drv_idx=None, drv_node=None, req_o=None,
             req_d=None, occupancy=None, cum=None, online_so_far=None, group=None,
             n=None, profile=18):
    """A research SlotContext built by hand."""
    from ltf.sim.env import SlotContext

    u = np.asarray(utility, float)
    m, k = u.shape
    feas = np.ones((m, k), bool) if feasible is None else np.asarray(feasible, bool)
    drv_idx = np.arange(k) if drv_idx is None else np.asarray(drv_idx)
    n = int(n if n is not None else (drv_idx.max() + 1 if k else 1))
    occ = np.full((m, k), 3, np.int32) if occupancy is None else np.asarray(occupancy, np.int32)
    online = (np.full(n, 120, np.int32) if online_so_far is None
              else np.asarray(online_so_far, np.int32))
    return SlotContext(
        t=0, profile=profile, req_idx=np.arange(m),
        req_o=np.zeros(m, np.int32) if req_o is None else np.asarray(req_o, np.int32),
        req_d=np.ones(m, np.int32) if req_d is None else np.asarray(req_d, np.int32),
        drv_idx=drv_idx,
        drv_node=np.zeros(k, np.int32) if drv_node is None else np.asarray(drv_node, np.int32),
        utility=u, occupancy=occ, feasible=feas,
        cum_utility=np.zeros(n) if cum is None else np.asarray(cum, float),
        busy_slots=np.zeros(n, np.int32), online_so_far=online,
        n_trips=np.zeros(n, np.int32),
        group=np.zeros(n, np.int8) if group is None else np.asarray(group, np.int8),
        online_total=online.copy())


def toy_scenario(cfg, n, dist=None, hours=10.0, group=None):
    """Just enough of a research Scenario for `reset`."""
    from ltf.sim.drivers import DriverPopulation

    T = 12 * 60
    slots = int(round(hours * 12))
    online = np.zeros((n, T), bool)
    online[:, :slots] = True
    starts = np.zeros((n, T), bool)
    starts[:, 0] = True
    pop = DriverPopulation(
        group=np.zeros(n, np.int8) if group is None else np.asarray(group, np.int8),
        archetype=np.zeros(n, np.int8), target_hours=np.full(n, hours, np.float32),
        home_node=np.zeros(n, np.int16), online=online, shift_start=starts,
        n_shifts=np.ones(n, np.int32), slot_hours=cfg.time.slot_minutes / 60.0)
    if dist is None:
        dist = np.ones((4, 4), np.float32)
    return SimpleNamespace(cfg=cfg, drivers=pop, graph=SimpleNamespace(dist=np.asarray(dist)),
                           n_nodes=len(dist))


def total(u, pairs):
    return float(sum(u[i, j] for i, j in pairs))


def check_pairs(ctx, pairs):
    pairs = np.asarray(pairs)
    assert pairs.dtype == np.int64 and pairs.ndim == 2 and pairs.shape[1] == 2
    if len(pairs):
        assert len(np.unique(pairs[:, 0])) == len(pairs), "a request was assigned twice"
        assert len(np.unique(pairs[:, 1])) == len(pairs), "a driver was assigned twice"
        assert ctx.feasible[pairs[:, 0], pairs[:, 1]].all(), "an infeasible pair"


class Spy:
    """Wraps a policy inside the research Environment and checks every batch."""

    def __init__(self, inner, keep_ctx=False):
        self.inner = inner
        self.batches = 0
        self.ctx = None
        self.keep_ctx = keep_ctx

    def reset(self, sc):
        self.inner.reset(sc)

    def assign(self, ctx):
        if (self.keep_ctx and self.ctx is None and ctx.m >= 1
                and ctx.feasible[0].sum() >= 2):
            self.ctx = ctx
        pairs = self.inner.assign(ctx)
        check_pairs(ctx, pairs)
        self.batches += 1
        return pairs


# --------------------------------------------------------------------------
# registration and the research environment
# --------------------------------------------------------------------------
def test_new_rules_are_registered_and_available():
    algos = {a["id"]: a for a in R.list_algorithms()}
    for i in NEW_IDS:
        assert algos[i]["available"], i
    assert algos["ours_hungarian"]["model"] == "ours"
    assert algos["nearest"]["family"] == "apps" and algos["ours_hungarian"]["family"] == "new"


@pytest.mark.parametrize("algo", NEW_IDS)
def test_new_rule_runs_in_the_research_environment(world, algo):
    from ltf.sim.env import Environment

    pol = R.make_policy(algo, world.cfg, world.scenario, allow_untrained=True)
    assert pol.algo_id == algo
    spy = Spy(pol)
    res = Environment(world.scenario).run(spy, method=algo)
    assert spy.batches > 0
    assert res.n_assigned > 0
    assert np.isfinite(res.cum_utility).all()


@pytest.mark.parametrize("algo", NEW_IDS)
def test_explain_parts_add_up_and_are_sorted(world, algo):
    from ltf.sim.env import Environment

    pol = R.make_policy(algo, world.cfg, world.scenario, allow_untrained=True)
    if algo == "ours_hungarian":
        pol.V[:] = np.random.default_rng(1).normal(0, 0.5, pol.V.shape)
    spy = Spy(pol, keep_ctx=True)
    Environment(world.scenario).run(spy, method=algo)
    ctx = spy.ctx
    assert ctx is not None
    pol.reset(world.scenario)
    for row in range(ctx.m):
        rows = R.explain(pol, ctx, row)
        assert len(rows) == int(ctx.feasible[row].sum())
        for r in rows:
            assert set(PARTS) <= set(r)
            assert np.isfinite([r[p] for p in PARTS[2:9]]).all()
            assert r["score"] == pytest.approx(
                r["value"] - r["pay_penalty"] - r["access_penalty"] + r["future"], abs=1e-9)
            assert r["pay_penalty"] == pytest.approx(r["pay_within"] + r["pay_between"],
                                                     abs=1e-9)
            assert r["driver_id"] == int(ctx.drv_idx[r["driver_col"]])
            assert ctx.feasible[row, r["driver_col"]]
        scores = [r["score"] for r in rows]
        assert scores == sorted(scores, reverse=True)
        if algo != "ours_hungarian":
            assert all(isinstance(r.get("score_label"), str) for r in rows)


# --------------------------------------------------------------------------
# nearest
# --------------------------------------------------------------------------
def test_nearest_takes_the_closest_free_driver(world):
    D = np.array([[0.5, 4.0, 6.0, 9.0],
                  [4.0, 0.5, 3.0, 7.0],
                  [6.0, 3.0, 0.5, 2.0],
                  [9.0, 7.0, 2.0, 0.5]], np.float32)
    sc = toy_scenario(world.cfg, 3, dist=D)
    pol = R.make_policy("nearest", world.cfg, sc)
    pol.reset(sc)
    # request 0 at node 0, request 1 at node 3; drivers at nodes 1, 2, 3
    u = np.array([[1.0, 50.0, 80.0],
                  [5.0, 60.0, 2.0]])
    ctx = make_ctx(u, drv_node=[1, 2, 3], req_o=[0, 3], req_d=[1, 1])
    pairs = pol.assign(ctx)
    check_pairs(ctx, pairs)
    got = {int(i): int(j) for i, j in pairs}
    # request 0 (first in line): closest is driver 0 at 4 km, despite its low value
    assert got[0] == 0
    # request 1: driver 2 is 0.5 km away (driver 1 at 2 km is further)
    assert got[1] == 2
    rows = R.explain(pol, ctx, 0)
    assert rows[0]["driver_col"] == 0
    assert rows[0]["score"] == pytest.approx(-4.0)
    assert rows[0]["pickup_km"] == pytest.approx(4.0)


def test_nearest_breaks_distance_ties_by_value_and_serves_in_arrival_order(world):
    D = np.array([[0.5, 2.0], [2.0, 0.5]], np.float32)
    sc = toy_scenario(world.cfg, 3, dist=D)
    pol = R.make_policy("nearest", world.cfg, sc)
    pol.reset(sc)
    u = np.array([[3.0, 9.0, -1.0],
                  [8.0, 7.0, 6.0]])
    ctx = make_ctx(u, drv_node=[1, 1, 1], req_o=[0, 0], req_d=[1, 1])
    got = {int(i): int(j) for i, j in pol.assign(ctx)}
    assert got == {0: 1, 1: 0}          # same distance: higher value wins, first come first
    # a low (even negative) value does not stop the nearest rule
    ctx2 = make_ctx(np.array([[-2.0, 5.0]]), drv_node=[0, 1], req_o=[0], req_d=[1])
    assert pol.assign(ctx2).tolist() == [[0, 0]]


# --------------------------------------------------------------------------
# the shared optimal matching (used by ours_hungarian)
# --------------------------------------------------------------------------
def best_total(w, allowed):
    """Independent oracle: scipy's assignment solver on the allowed positive pairs."""
    from scipy.optimize import linear_sum_assignment

    W = np.where(allowed & (w > 0), w, 0.0)
    ri, ci = linear_sum_assignment(W, maximize=True)
    return float(W[ri, ci].sum())


def test_optimal_matching_is_the_best_total_and_beats_or_ties_greedy(world):
    from ltf.methods.greedy import make_efficiency_only

    rng = np.random.default_rng(0)
    sc = toy_scenario(world.cfg, 9)
    greedy = make_efficiency_only(world.cfg)
    strictly_better = 0
    for _ in range(200):
        m, k = int(rng.integers(1, 7)), int(rng.integers(1, 9))
        u = rng.normal(5.0, 6.0, (m, k))
        feas = rng.random((m, k)) < 0.6
        ctx = make_ctx(u, feas, n=9)
        greedy.reset(sc)
        po = np.asarray(NP._optimal_matching(u, feas), np.int64).reshape(-1, 2)
        pg = greedy.assign(ctx)
        check_pairs(ctx, po)
        assert all(u[i, j] > 0 for i, j in po)
        assert total(u, po) == pytest.approx(best_total(u, feas), abs=1e-9)
        assert total(u, po) >= total(u, pg) - 1e-9
        strictly_better += total(u, po) > total(u, pg) + 1e-9
    assert strictly_better > 0                 # the comparison is not vacuous


def test_optimal_matching_finds_the_better_pairing():
    u = np.array([[10.0, 8.0], [7.0, 1.0]])
    pairs = NP._optimal_matching(u, np.ones(u.shape, bool))
    assert sorted(map(tuple, pairs)) == [(0, 1), (1, 0)]            # 15 > 10 + 1
    # nothing worth anything, or nothing allowed: no pairs
    assert NP._optimal_matching(np.array([[-1.0, 0.0]]), np.ones((1, 2), bool)) == []
    assert NP._optimal_matching(u, np.zeros(u.shape, bool)) == []


# --------------------------------------------------------------------------
# ours_hungarian
# --------------------------------------------------------------------------
def test_ours_hungarian_requires_a_model_unless_allowed(world, tmp_path):
    from ltf.methods.momaql import MOMAQL

    with pytest.raises(FileNotFoundError):
        R.make_policy("ours_hungarian", world.cfg, world.scenario, models_dir=tmp_path)
    with pytest.raises(FileNotFoundError):
        R.make_policy("ours_hungarian", world.cfg, world.scenario)
    pol = R.make_policy("ours_hungarian", world.cfg, world.scenario, models_dir=tmp_path,
                        allow_untrained=True)
    assert isinstance(pol, MOMAQL) and not pol.trained
    ref = R.new_momaql("ours", world.cfg, world.scenario.n_nodes)
    assert (pol.target, pol.lam_util, pol.lam_between) == (ref.target, ref.lam_util,
                                                           ref.lam_between)


def test_ours_hungarian_loads_the_ours_table(world, tmp_path):
    V = np.random.default_rng(3).normal(size=(48, world.scenario.n_nodes, 25))
    np.savez(tmp_path / "ours.npz", V=V)
    pol = R.make_policy("ours_hungarian", world.cfg, world.scenario, models_dir=tmp_path)
    assert pol.trained and np.array_equal(pol.V, V)


def _batch_on_tiny_fleet(world, rng, m, k):
    dr = world.scenario.drivers
    drv = np.sort(rng.choice(dr.n, size=k, replace=False))
    return make_ctx(rng.normal(6.0, 5.0, (m, k)), rng.random((m, k)) < 0.7,
                    drv_idx=drv, drv_node=rng.integers(0, 6, k),
                    req_o=rng.integers(0, 6, m), req_d=rng.integers(0, 6, m),
                    occupancy=rng.integers(1, 6, (m, k)), n=dr.n,
                    cum=rng.normal(200, 80, dr.n), group=dr.group,
                    online_so_far=dr.online_slots)


def test_ours_hungarian_scores_at_least_as_much_as_sequential_momaql(world):
    from ltf.methods.greedy import make_efficiency_only
    from ltf.sim.env import Environment

    res = Environment(world.scenario).run(make_efficiency_only(world.cfg))
    state = R.FleetState.from_result(res, world.scenario.drivers)
    rng = np.random.default_rng(5)
    strictly_better = 0
    for _ in range(40):
        m, k = int(rng.integers(2, 6)), int(rng.integers(2, 8))
        ctx = _batch_on_tiny_fleet(world, rng, m, k)
        pols = {}
        for algo in ("ours_hungarian", "ours"):
            p = R.make_policy(algo, world.cfg, world.scenario, allow_untrained=True)
            p.reset(world.scenario)
            R.resync(p, state)
            pols[algo] = p
        ri, ci = np.nonzero(ctx.feasible)
        if len(ri) == 0:
            continue
        s0 = np.full((m, k), -np.inf)
        s0[ri, ci] = pols["ours"]._score(ctx, ri, ci)[0]
        ph = pols["ours_hungarian"].assign(ctx)
        ps = pols["ours"].assign(ctx)
        check_pairs(ctx, ph)
        assert all(s0[i, j] > 0 for i, j in ph)
        th, ts = total(s0, ph), total(s0, ps)
        assert th >= ts - 1e-9
        strictly_better += th > ts + 1e-9
        # trackers move exactly as MOMAQL moves them for the chosen pairs
        ref = R.make_policy("ours", world.cfg, world.scenario, allow_untrained=True)
        ref.reset(world.scenario)
        R.resync(ref, state)
        for i, j in ph:
            v = int(ctx.drv_idx[j])
            ref._tr_fair.apply(v, float(ctx.utility[i, j]) / ref._hours[v])
            ref._tr_util.apply(v, float(ctx.occupancy[i, j]) / ref._online[v])
        assert np.allclose(pols["ours_hungarian"]._tr_fair.x, ref._tr_fair.x)
        assert np.allclose(pols["ours_hungarian"]._tr_util.x, ref._tr_util.x)
    assert strictly_better > 0


# --------------------------------------------------------------------------
# ours_riders: FairFare + riders (research lab rule B with the no-refusal floor)
# --------------------------------------------------------------------------
RIDER_U = 7.5


def _write_rider_term(path, U=RIDER_U):
    import json
    (path / NP.RIDER_FILE).write_text(json.dumps({"U": U, "beta": NP.RIDER_BETA,
                                                  "kappa": NP.RIDER_KAPPA}))


def _riders(world, tmp_path, state=None, U=RIDER_U):
    _write_rider_term(tmp_path, U)
    pol = R.make_policy("ours_riders", world.cfg, world.scenario, models_dir=tmp_path)
    pol.reset(world.scenario)
    if state is not None:
        R.resync(pol, state)
    return pol


def _fleet_state(world):
    from ltf.methods.greedy import make_efficiency_only
    from ltf.sim.env import Environment

    res = Environment(world.scenario).run(make_efficiency_only(world.cfg))
    return R.FleetState.from_result(res, world.scenario.drivers)


def test_ours_riders_is_a_thesis_rule_that_needs_only_the_rider_term(world, tmp_path):
    spec = {a["id"]: a for a in R.list_algorithms(tmp_path)}["ours_riders"]
    assert spec["family"] == "yours" and spec["gaps"] == ["1a", "1b", "2", "3"]
    assert spec["model"] is None and spec["available"] and not spec["trained"]
    assert "no rider refused" in spec["fair_means"] and "optimal" in spec["matching"]
    _write_rider_term(tmp_path)
    assert {a["id"]: a for a in R.list_algorithms(tmp_path)}["ours_riders"]["trained"]
    ids = [a["id"] for a in R.list_algorithms()]
    assert ids.index("ours_riders") == ids.index("ours") + 1


def test_ours_riders_requires_the_rider_term_unless_allowed(world, tmp_path):
    from ltf.methods.momaql import MOMAQL

    with pytest.raises(FileNotFoundError, match="rider term"):
        R.make_policy("ours_riders", world.cfg, world.scenario, models_dir=tmp_path)
    pol = R.make_policy("ours_riders", world.cfg, world.scenario, models_dir=tmp_path,
                        allow_untrained=True)
    assert isinstance(pol, MOMAQL) and pol.U is None
    pol = _riders(world, tmp_path)
    assert pol.U == RIDER_U and pol.beta == NP.RIDER_BETA and pol.kappa == NP.RIDER_KAPPA
    ref = R.new_momaql("ours", world.cfg, world.scenario.n_nodes)
    assert (pol.target, pol.lam_util, pol.lam_between, pol.lam_within) == (
        ref.target, ref.lam_util, ref.lam_between, ref.lam_within)


def test_the_rider_term_starts_at_half_a_trip_and_grows_to_a_whole_one(world, tmp_path):
    pol = _riders(world, tmp_path)
    ctx = make_ctx(np.ones((3, 2)), n=world.scenario.drivers.n)
    assert np.allclose(pol.rider_bonus(ctx), 0.5 * RIDER_U)          # research replay: wait 0
    ctx.req_wait_frac = np.array([0.0, 0.5, 1.0])                     # live engine
    assert np.allclose(pol.rider_bonus(ctx), RIDER_U * np.array([0.5, 0.75, 1.0]))
    ctx2 = make_ctx(np.ones((2, 2)), n=world.scenario.drivers.n)
    ctx2.req_age, ctx2.patience = np.array([0, 3]), 3                 # research lab
    assert np.allclose(pol.rider_bonus(ctx2), RIDER_U * np.array([0.5, 1.0]))


def test_ours_riders_explanations_add_up_to_its_own_score(world, tmp_path):
    from ltf.sim.env import Environment

    _write_rider_term(tmp_path)
    pol = R.make_policy("ours_riders", world.cfg, world.scenario, models_dir=tmp_path)
    spy = Spy(pol, keep_ctx=True)
    res = Environment(world.scenario).run(spy, method="ours_riders")
    assert spy.batches > 0 and res.n_assigned > 0
    ctx = spy.ctx
    pol.reset(world.scenario)
    R.resync(pol, _fleet_state(world))
    ctx.req_wait_frac = np.linspace(0.0, 1.0, ctx.m)
    for row in range(ctx.m):
        rows = R.explain(pol, ctx, row)
        assert len(rows) == int(ctx.feasible[row].sum())
        ci = np.array([r["driver_col"] for r in rows])
        own = pol._score(ctx, np.full(len(ci), row), ci)[0]
        bonus = pol.rider_bonus(ctx)[row]
        for r, s in zip(rows, own):
            assert set(PARTS) | {"rider"} <= set(r)
            assert r["future"] == 0.0 and r["rider"] == pytest.approx(bonus)
            assert r["score"] == pytest.approx(s, abs=1e-9)
            assert r["score"] == pytest.approx(r["value"] - r["pay_penalty"]
                                               - r["access_penalty"] + r["rider"], abs=1e-9)
        scores = [r["score"] for r in rows]
        assert scores == sorted(scores, reverse=True)


def test_ours_riders_never_leaves_a_rider_and_a_free_driver_in_reach_unmatched(world, tmp_path):
    state = _fleet_state(world)
    rng = np.random.default_rng(11)
    refused_by_hungarian = 0
    for _ in range(60):
        m, k = int(rng.integers(1, 6)), int(rng.integers(1, 7))
        ctx = _batch_on_tiny_fleet(world, rng, m, k)
        ctx.utility = ctx.utility - 9.0                    # many pairs now score below zero
        pol = _riders(world, tmp_path, state)
        pairs = pol.assign(ctx)
        check_pairs(ctx, pairs)
        used_r = np.zeros(m, bool)
        used_c = np.zeros(k, bool)
        used_r[pairs[:, 0]] = True
        used_c[pairs[:, 1]] = True
        assert not (ctx.feasible[~used_r][:, ~used_c]).any(), "a refusal"
        hu = R.make_policy("ours_hungarian", world.cfg, world.scenario, allow_untrained=True)
        hu.reset(world.scenario)
        R.resync(hu, state)
        hp = hu.assign(ctx)
        refused_by_hungarian += len(pairs) > len(hp)
    assert refused_by_hungarian > 0            # the old optimal rule does refuse here


def test_when_every_score_is_below_zero_the_least_bad_pair_goes_ahead(world, tmp_path):
    pol = _riders(world, tmp_path)
    ctx = make_ctx([[-40.0, -6.0, -90.0]], n=world.scenario.drivers.n)
    ri, ci = np.zeros(3, np.int64), np.arange(3)
    assert (pol._score(ctx, ri, ci)[0] < 0).all()
    pairs = pol.assign(ctx)
    assert pairs.tolist() == [[0, 1]]
    w = NP.no_refusal_weights(np.array([5.0, 1e-9, 0.0, -2.0, -40.0]), RIDER_U)
    assert w[0] == 5.0 and (w[1:] > 0).all() and (np.diff(w) <= 0).all()
    assert w[1:].max() <= NP.RIDER_FLOOR * RIDER_U


def test_a_contested_driver_goes_to_the_rider_who_has_waited_longer(world, tmp_path):
    pol = _riders(world, tmp_path)
    ctx = make_ctx([[6.0], [6.0]], n=world.scenario.drivers.n)
    ctx.req_wait_frac = np.array([0.1, 0.9])
    assert pol.assign(ctx).tolist() == [[1, 0]]
    pol = _riders(world, tmp_path)
    ctx.req_wait_frac = np.array([0.9, 0.1])
    assert pol.assign(ctx).tolist() == [[0, 0]]


def test_ours_riders_is_the_research_lab_rule_b_with_the_floor(world, tmp_path):
    """Same assignments as the lab's B + no-refusal floor, with waiting requests."""
    from fairfare.lab import env as E
    from fairfare.lab import policies as LP

    _write_rider_term(tmp_path)
    app = R.make_policy("ours_riders", world.cfg, world.scenario, models_dir=tmp_path)
    lab = LP.rider_aware(NP.make_ours_hungarian(world.cfg, world.scenario.n_nodes),
                         LP.RiderTerms(RIDER_U, beta=NP.RIDER_BETA, kappa=NP.RIDER_KAPPA),
                         future_weight=0.0, no_refusal=RIDER_U)
    a = E.run_lab(world.scenario, app, None, patience=2)
    b = E.run_lab(world.scenario, lab, None, patience=2)
    assert a.n_assigned > 0
    for key in ("assign_req", "assign_drv", "assign_slot", "assign_utility", "cum_utility"):
        assert np.array_equal(getattr(a, key), getattr(b, key)), key
    assert not a.meta["lab"]["refused"].any()


def test_the_dropped_rules_are_gone_from_the_module():
    for name in ("HungarianPolicy", "MaxMinRatePolicy", "VALUE_BUDGET", "OUT_OF_BUDGET",
                 "MIN_HOURS_RATE", "NashHoursPolicy", "KAPPA_SHARE", "MIN_HOURS_NASH"):
        assert not hasattr(NP, name), name
