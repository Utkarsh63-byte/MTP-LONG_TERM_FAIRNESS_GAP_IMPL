"""Repositioning in the research slot environment: identity, movement rules, training."""
from __future__ import annotations

import numpy as np
import pytest

from fairfare.algorithms import registry as R
from fairfare.engine.replay import run_replay
from fairfare.reposition import core as C
from fairfare.reposition import sim as S
from fairfare.sim import adapter as A

ARRAYS = ["cum_utility", "busy_slots", "online_slots", "n_trips", "group", "online_hours",
          "assign_req", "assign_drv", "assign_slot", "assign_utility", "assign_occupancy",
          "busy_by_slot", "online_by_slot"]


@pytest.fixture(scope="module")
def models(tmp_path_factory, tiny_bundle_path):
    from fairfare import training
    out = tmp_path_factory.mktemp("models")
    training.train_city(bundle_path=tiny_bundle_path, models_dir=out, episodes=2)
    return out


@pytest.fixture(scope="module")
def rt(tiny_bundle_path, models):
    return A.load_runtime("tiny", bundle_path=tiny_bundle_path, models_dir=models,
                          personas=False)


def _world(rt, **kw):
    cfg = C.config_for_city(rt.meta, rt.cfg.utility.max_pickup_km)
    for k, v in kw.items():
        setattr(cfg, k, v)
    return C.RepositionWorld.from_scenario(rt.scenario, rt.dispatch_utility.tt, cfg)


def _ours(rt):
    return R.make_policy("ours", rt.cfg, rt.scenario, models_dir=rt.models_dir)


def _explorer(world):
    """RL exploring with epsilon 1 on an empty table: every feasible action is as likely
    (the training path of the RL mover; it moves often, which these tests need)."""
    return C.make_policy("rl", world.cfg, table=C.QTable(world.space.n, world.n_actions),
                         epsilon=1.0)


def _run(rt, seed=0):
    world = _world(rt)
    return S.run_reposition_replay(rt.scenario, _ours(rt), rt.dispatch_utility, world,
                                   _explorer(world), seed=seed, method="explore")


def test_left_slots_counts_the_rest_of_each_shift():
    on = np.array([[0, 1, 1, 1, 0, 1], [1, 1, 0, 0, 1, 1]], bool)
    assert S.left_slots(on).tolist() == [[0, 3, 2, 1, 0, 1], [2, 1, 0, 0, 2, 1]]


@pytest.mark.parametrize("algo", ["ours", "greedy"])
def test_without_repositioning_it_is_the_research_replay(rt, algo):
    pol = lambda: R.make_policy(algo, rt.cfg, rt.scenario, models_dir=rt.models_dir)  # noqa: E731
    ref = run_replay(rt.scenario, pol(), rt.dispatch_utility, method=algo)
    res = S.run_reposition_replay(rt.scenario, pol(), rt.dispatch_utility, _world(rt), None,
                                  method=algo)
    for k in ARRAYS:
        assert np.array_equal(getattr(res, k), getattr(ref, k)), k
    assert res.n_servable == ref.n_servable and res.n_requests == ref.n_requests
    rep = res.meta["reposition"]
    assert rep["started"] == 0 and rep["km"] == 0 and rep["mode"] == "off"
    assert np.array_equal(res.meta["assign_from"], ref.meta["assign_from"])


@pytest.fixture(scope="module")
def moved(rt):
    return _run(rt, seed=3)


def test_moves_start_only_for_free_online_drivers_and_follow_the_rules(rt, moved):
    sc = rt.scenario
    rep = moved.meta["reposition"]
    moves = rep["moves"]
    assert rep["started"] == len(moves) > 20
    cfg = _world(rt).cfg
    tau = rt.world_utility.tt.tau
    by_drv: dict = {}
    for mv in moves:
        v, t0 = mv["driver"], mv["t0"]
        assert sc.drivers.online[v, t0]                      # never an offline driver
        # never a driver who was given a trip in that slot or is still busy
        got = (moved.assign_drv == v) & (moved.assign_slot <= t0) \
            & (moved.assign_slot + moved.assign_occupancy > t0)
        assert not got.any()
        assert mv["dest"] != mv["from"] and mv["km"] <= cfg.max_move_km + 1e-6
        p = int(sc.timeline.profile[t0])
        assert mv["minutes"] == pytest.approx(float(tau[mv["from"], mv["dest"], p]))
        assert mv["outcome"] in ("arrived", "ride", "shift", "open")
        assert 0.0 <= mv["frac"] <= 1.0
        assert mv["cost"] == pytest.approx(mv["frac"] * mv["km"] * sc.utility.fare_per_km)
        if mv["outcome"] == "arrived":
            assert mv["frac"] == 1.0
        by_drv.setdefault(v, []).append(mv)
    # moves of one driver never overlap, never go straight back, at most 3 between trips
    for v, ms in by_drv.items():
        ms.sort(key=lambda m: m["t0"])
        for a, b in zip(ms, ms[1:]):
            assert b["t0"] >= a["t1"]
            trip_between = ((moved.assign_drv == v) & (moved.assign_slot >= a["t0"])
                            & (moved.assign_slot <= b["t0"])).any()
            fresh = sc.drivers.shift_start[v, a["t1"]:b["t0"] + 1].any()
            if a["outcome"] == "arrived" and not trip_between and not fresh:
                assert b["dest"] != a["from"]
                assert b["t0"] >= a["t1"] + cfg.dwell_slots
        assert max(m["spell"] for m in ms) <= cfg.max_moves_per_spell
    # a trip given to a moving driver interrupts the move, in that slot
    for mv in moves:
        if mv["outcome"] == "ride":
            k = np.flatnonzero((moved.assign_drv == mv["driver"])
                               & (moved.assign_slot == mv["t1"]))
            assert len(k) == 1
    # totals add up
    assert rep["km"] == pytest.approx(sum(m["frac"] * m["km"] for m in moves))
    assert rep["cost"] == pytest.approx(sum(m["cost"] for m in moves))
    n = {o: sum(m["outcome"] == o for m in moves) for o in ("arrived", "ride", "shift")}
    assert (rep["arrived"], rep["interrupted"], rep["cancelled"]) == \
        (n["arrived"], n["ride"], n["shift"])


def test_a_shift_end_stops_a_move(rt):
    # only far moves and long travel times: some must still be moving when shifts end
    world = _world(rt, max_move_min=60.0, dwell_slots=0)
    mover = _explorer(world)
    sc = rt.scenario
    import dataclasses
    slow = dataclasses.replace(rt.world_utility.tt, tau=rt.world_utility.tt.tau * 6)
    from ltf.utility import UtilityModel
    um = UtilityModel(rt.world_utility.cfg, sc.graph, slow,
                      fare_per_km=rt.world_utility.fare_per_km)
    res = S.run_reposition_replay(A.with_utility(sc, um), _ours(rt), rt.dispatch_utility,
                                  world, mover, seed=1)
    shift = [m for m in res.meta["reposition"]["moves"] if m["outcome"] == "shift"]
    # the planned arrival fits the shift (dispatcher-view time), the real trip may not
    assert shift
    for m in shift:
        assert not sc.drivers.online[m["driver"], m["t1"]]
        assert m["frac"] < 1.0


def test_idle_moving_and_busy_time_add_up(rt, moved):
    rep = moved.meta["reposition"]
    on = rt.scenario.drivers.online_slots
    assert (rep["idle_slots"] >= 0).all() and (rep["move_slots"] >= 0).all()
    assert (rep["idle_slots"] + rep["move_slots"] <= on).all()
    assert rep["move_slots"].sum() > 0
    a = len(moved.assign_req)
    assert len(rep["pickup_km"]) == len(rep["pickup_min"]) == a
    assert 0 <= rep["covered"] <= rep["coverable"] <= moved.n_servable


def test_same_seed_same_city_other_seed_other_moves(rt, moved):
    again = _run(rt, seed=3)
    assert again.meta["reposition"]["moves"] == moved.meta["reposition"]["moves"]
    assert np.array_equal(again.assign_drv, moved.assign_drv)
    other = _run(rt, seed=4)
    assert other.meta["reposition"]["moves"] != moved.meta["reposition"]["moves"]




# ---------------------------------------------------------------- training
@pytest.fixture(scope="module")
def trained(tmp_path_factory, tiny_bundle_path, models):
    import shutil

    from fairfare.reposition import train as T
    out = tmp_path_factory.mktemp("repo_models")
    for f in models.iterdir():
        shutil.copy(f, out / f.name)
    info = T.train_reposition(bundle_path=tiny_bundle_path, models_dir=out, episodes=3,
                              variants=2)
    return out, info


def test_training_saves_a_city_table_with_its_settings(trained, rt):
    out, info = trained
    q, nb, meta = C.QTable.load(out / "reposition")
    world = _world(rt)
    assert q.Q.shape == (world.space.n, world.n_actions)
    assert np.array_equal(nb, world.neighbours)
    assert q.N.sum() > 100 and np.isfinite(q.Q).all()
    assert meta["episodes"] == 3 and meta["city"] == "tiny"
    assert meta["trained_on"] == ["training week", "seasonal-naive forecast week"]
    assert set(meta["refs"]) == {"trip_value", "rate_per_hour", "slot_minutes"}
    assert meta["refs"]["trip_value"] > 0
    assert C.RepositionConfig.from_dict(meta["config"]).gamma == world.cfg.gamma
    assert len(meta["history"]) == 3 and meta["dispatcher"] == "ours_riders"
    assert info["states_visited"] == int((q.N.sum(axis=1) > 0).sum())


def test_training_is_deterministic(trained, tiny_bundle_path, tmp_path, models):
    import shutil

    from fairfare.reposition import train as T
    out, _ = trained
    for f in models.iterdir():
        shutil.copy(f, tmp_path / f.name)
    T.train_reposition(bundle_path=tiny_bundle_path, models_dir=tmp_path, episodes=3,
                       variants=2)
    a, _, _ = C.QTable.load(out / "reposition")
    b, _, _ = C.QTable.load(tmp_path / "reposition")
    assert np.array_equal(a.Q, b.Q) and np.array_equal(a.N, b.N)


def test_training_never_sees_the_test_week(trained, tiny_bundle_path, tmp_path, models,
                                           monkeypatch):
    """Scramble everything that belongs to the test week: test-week demand counts,
    the travel tables built from all trips and the test-week trips themselves.
    The trained table must not change."""
    import shutil

    import pandas as pd

    from fairfare import bundle as B
    from fairfare.reposition import train as T
    out, _ = trained
    for f in models.iterdir():
        shutil.copy(f, tmp_path / f.name)
    b = B.load_bundle_from_path(tiny_bundle_path)
    t0 = pd.Timestamp(b.meta["test_week"][0])
    first_test_hour = int((t0 - b.epoch) / pd.Timedelta(hours=1))
    real_demand, real_tt, real_trips = B.CityBundle.demand, B.CityBundle.travel_time, \
        B.CityBundle.trips

    def demand(self):
        d = real_demand(self)
        d.od[:, :, first_test_hour:] = 999
        d.org[:, first_test_hour:] = 999 * d.od.shape[1]
        return d

    def travel_time(self, kind="world"):
        tt = real_tt(self, kind)
        if kind == "world":
            tt.tau = tt.tau * 3.0 + 7.0
        return tt

    def trips(self):
        df = real_trips(self).copy()
        late = df.pickup_ts >= t0
        df.loc[late, "o"] = 0
        df.loc[late, "d"] = 5
        return df

    monkeypatch.setattr(B.CityBundle, "demand", demand)
    monkeypatch.setattr(B.CityBundle, "travel_time", travel_time)
    monkeypatch.setattr(B.CityBundle, "trips", trips)
    T.train_reposition(bundle_path=tiny_bundle_path, models_dir=tmp_path, episodes=3,
                       variants=2)
    a, _, _ = C.QTable.load(out / "reposition")
    b2, _, _ = C.QTable.load(tmp_path / "reposition")
    assert np.array_equal(a.N, b2.N) and np.allclose(a.Q, b2.Q)


def test_load_for_a_world_checks_the_shape(trained, rt):
    out, _ = trained
    q, meta = S.load_table(out, _world(rt))
    assert meta["city"] == "tiny"
    with pytest.raises(FileNotFoundError):
        S.load_table(out / "nowhere", _world(rt))
    small = _world(rt, n_neighbours=2)
    with pytest.raises(ValueError):
        S.load_table(out, small)


def test_rl_replay_with_the_trained_table(trained, rt):
    out, _ = trained
    world = _world(rt)
    q, _ = S.load_table(out, world)
    res = S.run_reposition_replay(rt.scenario, _ours(rt), rt.dispatch_utility, world,
                                  C.make_policy("rl", world.cfg, table=q), seed=0)
    rep = res.meta["reposition"]
    assert rep["mode"] == "rl" and rep["decisions"] > 0
    assert rep["started"] <= rep["decisions"]
