"""Phase 2 - new allocation rules (docs/specs/algorithms.md, section 1).

nearest, hungarian, ours_hungarian, nash_hours, maxmin_rate: registered, run in
the research Environment, propose only feasible one-to-one pairs, and their
explanations add up.
"""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from fairfare.algorithms import registry as R
from fairfare.sim import adapter as A

NEW_IDS = ["nearest", "hungarian", "ours_hungarian", "nash_hours", "maxmin_rate"]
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
    assert algos["nearest"]["family"] == "apps" and algos["nash_hours"]["family"] == "new"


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
# hungarian
# --------------------------------------------------------------------------
def test_hungarian_beats_or_ties_greedy_on_random_batches(world):
    from ltf.methods.greedy import make_efficiency_only

    rng = np.random.default_rng(0)
    sc = toy_scenario(world.cfg, 9)
    hung = R.make_policy("hungarian", world.cfg, sc)
    greedy = make_efficiency_only(world.cfg)
    strictly_better = 0
    for _ in range(200):
        m, k = int(rng.integers(1, 7)), int(rng.integers(1, 9))
        u = rng.normal(5.0, 6.0, (m, k))
        feas = rng.random((m, k)) < 0.6
        ctx = make_ctx(u, feas, n=9)
        hung.reset(sc)
        greedy.reset(sc)
        ph, pg = hung.assign(ctx), greedy.assign(ctx)
        check_pairs(ctx, ph)
        assert all(u[i, j] > 0 for i, j in ph)
        assert total(u, ph) >= total(u, pg) - 1e-9
        strictly_better += total(u, ph) > total(u, pg) + 1e-9
    assert strictly_better > 0                 # the comparison is not vacuous


def test_hungarian_finds_the_better_matching(world):
    sc = toy_scenario(world.cfg, 2)
    pol = R.make_policy("hungarian", world.cfg, sc)
    pol.reset(sc)
    u = np.array([[10.0, 8.0], [7.0, 1.0]])
    pairs = pol.assign(make_ctx(u))
    assert sorted(map(tuple, pairs.tolist())) == [(0, 1), (1, 0)]   # 15 > 10 + 1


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
# nash_hours
# --------------------------------------------------------------------------
def test_nash_hours_prefers_the_lower_rate_driver(world):
    sc = toy_scenario(world.cfg, 3)
    pol = R.make_policy("nash_hours", world.cfg, sc)
    pol.reset(sc)
    u = np.array([[50.0, 50.0]])
    # equal hours: driver 1 has earned less, so a lower rate
    ctx = make_ctx(u, cum=[2000.0, 800.0, 1000.0], online_so_far=[240, 240, 240], n=3)
    assert pol.assign(ctx).tolist() == [[0, 1]]
    # Ramesh-like driver 0: 40 h, 4000 (100/h); Suresh-like driver 1: 10 h, 2000 (200/h).
    # Driver 0 has the larger total but the lower rate, and wins.
    ctx = make_ctx(u, cum=[4000.0, 2000.0, 3000.0], online_so_far=[480, 120, 300], n=3)
    assert pol.assign(ctx).tolist() == [[0, 0]]
    rows = R.explain(pol, ctx, 0)
    assert rows[0]["driver_col"] == 0
    assert rows[0]["rate_so_far"] == pytest.approx(100.0)
    assert rows[1]["rate_so_far"] == pytest.approx(200.0)


def test_nash_hours_maximises_value_when_rates_are_equal(world):
    sc = toy_scenario(world.cfg, 6)
    pol = R.make_policy("nash_hours", world.cfg, sc)
    hung = R.make_policy("hungarian", world.cfg, sc)
    pol.reset(sc)
    hung.reset(sc)
    # every driver earns 100 per hour, over different hours
    slots = np.array([480, 120, 240, 96, 600, 360])
    cum = 100.0 * slots / 12.0
    ctx = make_ctx(np.array([[10.0, 30.0, 20.0, 5.0]]), drv_idx=[0, 1, 2, 3],
                   cum=cum, online_so_far=slots, n=6)
    assert pol.assign(ctx).tolist() == [[0, 1]]
    rng = np.random.default_rng(2)
    for _ in range(50):
        m, k = int(rng.integers(1, 5)), int(rng.integers(1, 7))
        u = rng.uniform(1.0, 20.0, (m, k))
        feas = rng.random((m, k)) < 0.7
        ctx = make_ctx(u, feas, drv_idx=np.arange(k), cum=cum, online_so_far=slots, n=6)
        pn, ph = pol.assign(ctx), hung.assign(ctx)
        check_pairs(ctx, pn)
        assert total(u, pn) >= total(u, ph) * (1 - 1e-3) - 1e-9


def test_nash_hours_never_assigns_non_positive_value(world):
    sc = toy_scenario(world.cfg, 3)
    pol = R.make_policy("nash_hours", world.cfg, sc)
    pol.reset(sc)
    ctx = make_ctx(np.array([[-3.0, 0.0, -1.0]]), cum=[0.0, 0.0, 0.0])
    assert len(pol.assign(ctx)) == 0
    # negative earnings so far stay finite
    ctx = make_ctx(np.array([[4.0, 2.0]]), cum=[-50.0, 10.0, 0.0], n=3)
    pairs = pol.assign(ctx)
    assert pairs.tolist() == [[0, 0]]
    assert all(np.isfinite(r["score"]) for r in R.explain(pol, ctx, 0))


# --------------------------------------------------------------------------
# maxmin_rate
# --------------------------------------------------------------------------
def test_maxmin_rate_respects_the_value_budget(world):
    sc = toy_scenario(world.cfg, 3)
    pol = R.make_policy("maxmin_rate", world.cfg, sc)
    pol.reset(sc)
    # best value 10 -> floor 7.5. Driver 2 has the lowest rate but only 7.4.
    u = np.array([[10.0, 7.6, 7.4]])
    ctx = make_ctx(u, cum=[3000.0, 1000.0, 100.0], online_so_far=[120, 120, 120], n=3)
    assert pol.assign(ctx).tolist() == [[0, 1]]
    rows = {r["driver_col"]: r for r in R.explain(pol, ctx, 0)}
    assert rows[1]["eligible"] and rows[0]["eligible"] and not rows[2]["eligible"]
    assert rows[1]["score"] > rows[0]["score"] > rows[2]["score"]
    # hours below 1 count as 1 hour
    ctx = make_ctx(np.array([[10.0, 9.0]]), cum=[50.0, 30.0], online_so_far=[6, 60], n=2)
    assert pol.assign(ctx).tolist() == [[0, 1]]           # 50/1h > 30/5h
    # nothing positive, nothing assigned
    assert len(pol.assign(make_ctx(np.array([[-1.0, 0.0]])))) == 0


def test_maxmin_rate_budget_holds_inside_the_environment(world):
    from ltf.sim.env import Environment

    pol = R.make_policy("maxmin_rate", world.cfg, world.scenario)
    checked = []

    class Check(Spy):
        def assign(self, ctx):
            pairs = super().assign(ctx)
            free = np.ones(ctx.k, bool)
            for i, j in pairs:                  # pairs come back in arrival order
                ok = ctx.feasible[i] & free
                best = ctx.utility[i][ok].max()
                assert ctx.utility[i, j] > 0
                assert ctx.utility[i, j] >= 0.75 * best - 1e-9
                free[j] = False
                checked.append(1)
            assert list(pairs[:, 0]) == sorted(pairs[:, 0])
            return pairs

    Environment(world.scenario).run(Check(pol), method="maxmin")
    assert len(checked) > 0
