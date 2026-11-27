"""Engine - exact replay of the research environment (CONTRACTS 6.1)."""
from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from fairfare.algorithms import registry as R
from fairfare.sim import adapter as A

ALGOS = ["greedy_eff", "greedy", "laf", "reassign", "ours", "ours_random_v"]


@pytest.fixture(scope="module")
def rt(tiny_bundle_path, tmp_path_factory):
    return A.load_runtime("tiny", bundle_path=tiny_bundle_path,
                          models_dir=tmp_path_factory.mktemp("models"), personas=True)


def _policy(rt, algo):
    """A fresh policy; `ours_random_v` is an untrained `ours` with a seeded value table."""
    pol = R.make_policy(algo.replace("_random_v", ""), rt.cfg, rt.scenario,
                        allow_untrained=True)
    if algo.endswith("_random_v"):
        pol.V[:] = np.random.default_rng(3).normal(0.0, 2.0, pol.V.shape)
    return pol


def _arrays(res) -> dict:
    return {f.name: getattr(res, f.name) for f in dataclasses.fields(res)
            if isinstance(getattr(res, f.name), np.ndarray)}


@pytest.mark.parametrize("algo", ALGOS)
def test_replay_equals_the_research_environment(rt, algo):
    from ltf.sim.env import Environment

    from fairfare.engine.replay import run_replay

    ref = Environment(rt.scenario).run(_policy(rt, algo), method=algo)
    res = run_replay(rt.scenario, _policy(rt, algo), method=algo)
    a, b = _arrays(ref), _arrays(res)
    assert a.keys() == b.keys() and len(a) == 13
    for key in a:
        assert a[key].dtype == b[key].dtype, key
        assert np.array_equal(a[key], b[key]), key
    assert res.n_requests == ref.n_requests and res.n_servable == ref.n_servable
    assert res.n_assigned == ref.n_assigned > 0
    assert res.method == algo


def test_default_method_name_is_the_policy_class(rt):
    from fairfare.engine.replay import run_replay
    res = run_replay(rt.scenario, _policy(rt, "laf"))
    assert res.method == "LAFPolicy"


def test_dispatch_utility_decides_but_the_world_pays(rt):
    from fairfare.engine.replay import run_replay

    sc, du = rt.scenario, rt.dispatch_utility
    res = run_replay(sc, _policy(rt, "greedy_eff"), dispatch_utility=du)
    assert res.n_assigned > 0
    rq = sc.requests
    g = res.meta["assign_from"]
    o, d = rq.o[res.assign_req], rq.d[res.assign_req]
    p = sc.timeline.profile[res.assign_slot]
    world_u = sc.utility.utility(g, o, d, p).astype(float)
    world_occ = sc.utility.occupancy_slots(g, o, d, p)
    disp_u = du.utility(g, o, d, p).astype(float)
    assert np.allclose(res.assign_utility, world_u, rtol=0, atol=1e-6)
    assert np.array_equal(res.assign_occupancy, world_occ)
    # the dispatcher really believes different numbers, so the test is not vacuous
    assert np.abs(disp_u - world_u).max() > 1e-4
    n = sc.drivers.n
    assert np.allclose(np.bincount(res.assign_drv, weights=res.assign_utility, minlength=n),
                       res.cum_utility)
    assert np.array_equal(np.bincount(res.assign_drv, weights=res.assign_occupancy,
                                      minlength=n).astype(np.int64),
                          res.busy_slots.astype(np.int64))

    # the policy is shown the dispatcher's numbers, not the world's
    seen = []

    class Spy:
        def __init__(self, inner):
            self.inner = inner

        def reset(self, s):
            self.inner.reset(s)

        def assign(self, ctx):
            seen.append(ctx)
            return self.inner.assign(ctx)

    run_replay(sc, Spy(_policy(rt, "greedy_eff")), dispatch_utility=du, stop_slot=600)
    assert seen
    for ctx in seen[:20]:
        G = np.broadcast_to(ctx.drv_node[None, :], ctx.utility.shape)
        O = np.broadcast_to(ctx.req_o[:, None], ctx.utility.shape)
        D = np.broadcast_to(ctx.req_d[:, None], ctx.utility.shape)
        assert np.array_equal(ctx.utility, du.utility(G, O, D, ctx.profile))
        assert np.array_equal(ctx.occupancy, du.occupancy_slots(G, O, D, ctx.profile))


def test_stop_slot_state_is_consistent(rt):
    from fairfare.engine.replay import run_replay

    sc, dr, rq = rt.scenario, rt.scenario.drivers, rt.scenario.requests
    stop = rt.demo_start_slot
    res = run_replay(sc, _policy(rt, "greedy"), dispatch_utility=rt.dispatch_utility,
                     stop_slot=stop)
    st = res.meta["state"]
    for key in ("node", "busy_until", "online_so_far", "last_assign"):
        assert isinstance(st[key], np.ndarray) and len(st[key]) == dr.n
    assert res.n_assigned > 0 and (res.assign_slot < stop).all()
    assert res.n_requests == int(rq.start[stop])
    assert np.array_equal(st["online_so_far"], dr.online[:, :stop].sum(axis=1))
    for v in range(dr.n):
        k = int(st["last_assign"][v])
        starts = np.flatnonzero(dr.shift_start[v, :stop])
        last_start = int(starts[-1]) if len(starts) else -1
        mine = np.flatnonzero(res.assign_drv == v)
        if k < 0:
            assert len(mine) == 0
            assert st["node"][v] == dr.home_node[v]
            assert st["busy_until"][v] == max(last_start, 0)
            continue
        assert k == mine[-1] and res.assign_drv[k] == v
        if last_start > res.assign_slot[k]:          # a new shift re-homed the driver
            assert st["node"][v] == dr.home_node[v]
            assert st["busy_until"][v] == last_start
        else:
            assert st["node"][v] == rq.d[res.assign_req[k]]
            assert st["busy_until"][v] == res.assign_slot[k] + res.assign_occupancy[k]

    # the partial run is exactly the start of the full run
    full = run_replay(sc, _policy(rt, "greedy"), dispatch_utility=rt.dispatch_utility)
    a = res.n_assigned
    for key in ("assign_req", "assign_drv", "assign_slot", "assign_utility",
                "assign_occupancy"):
        assert np.array_equal(getattr(full, key)[:a], getattr(res, key)), key
    assert full.assign_slot[a] >= stop
    assert np.array_equal(full.busy_by_slot[:stop], res.busy_by_slot[:stop])
    assert not res.busy_by_slot[stop:].any() and not res.online_by_slot[stop:].any()


def test_record_hours_gives_one_entry_per_hour(rt):
    from fairfare.engine.replay import run_replay

    sc, dr, rq = rt.scenario, rt.scenario.drivers, rt.scenario.requests
    res = run_replay(sc, _policy(rt, "greedy_eff"), record_hours=True)
    hourly = res.meta["hourly"]
    assert len(hourly) == 168
    assert [h["h"] for h in hourly] == list(range(1, 169))
    for h in hourly:
        assert set(h) == {"h", "cum_utility", "busy_slots", "online_so_far", "served",
                          "requests"}
    last = hourly[-1]
    assert np.allclose(last["cum_utility"], res.cum_utility)
    assert np.array_equal(last["busy_slots"], res.busy_slots)
    assert np.array_equal(last["online_so_far"], dr.online_slots)
    assert last["served"] == res.n_assigned and last["requests"] == rq.n
    served = [h["served"] for h in hourly]
    assert served == sorted(served)

    h = hourly[99]                                  # state after 100 hours
    t = 100 * 12
    early = res.assign_slot < t
    assert h["requests"] == int(rq.start[t]) and h["served"] == int(early.sum())
    assert np.array_equal(h["online_so_far"], dr.online[:, :t].sum(axis=1))
    assert np.allclose(h["cum_utility"],
                       np.bincount(res.assign_drv[early], weights=res.assign_utility[early],
                                   minlength=dr.n))
    # entries are snapshots, not views of the running arrays
    assert not np.shares_memory(hourly[0]["cum_utility"], res.cum_utility)

    part = run_replay(sc, _policy(rt, "greedy_eff"), stop_slot=rt.demo_start_slot,
                      record_hours=True)
    assert len(part.meta["hourly"]) == rt.demo_start_slot // 12
