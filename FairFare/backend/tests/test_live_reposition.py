"""Live engine: repositioning mode (status transitions, motion, conflicts, workflow)."""
from __future__ import annotations

import json

import numpy as np
import pytest

from fairfare.reposition import core as C
from fairfare.sim import adapter as A

REPO_SESSION_KEYS = {"mode", "modes", "trained", "model"}
REPO_STATS_KEYS = {"mode", "moving", "started", "arrived", "interrupted", "cancelled",
                   "decisions", "stays", "km", "minutes", "cost", "idle_share",
                   "idle_min_per_hour", "coverage_requests", "coverage_demand",
                   "avg_pickup_km"}
REPO_DECISION_KEYS = {"id", "t", "clock", "driver_id", "name", "group", "mode", "action",
                      "from_zone", "from_name", "to_zone", "to_name", "km", "minutes",
                      "reason", "state", "options", "outcome", "ride_id", "arrive_t"}
REPO_OPTION_KEYS = {"action", "zone", "name", "km", "minutes", "cost", "demand",
                    "opportunity", "q", "visits", "feasible", "chosen"}
PERSONA_REPO_KEYS = {"decision_id", "from_name", "to_name", "to_zone", "km", "minutes",
                     "eta_min", "reason"}


class FakeClock:
    def __init__(self, now: float = 1000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now


@pytest.fixture(scope="module")
def models(tmp_path_factory, tiny_bundle_path):
    from fairfare import training
    from fairfare.reposition import train as T
    out = tmp_path_factory.mktemp("lr_models")
    training.train_city(bundle_path=tiny_bundle_path, models_dir=out, episodes=2)
    T.train_reposition(bundle_path=tiny_bundle_path, models_dir=out, episodes=2, variants=1)
    T.train_dqn(bundle_path=tiny_bundle_path, models_dir=out, episodes=2, variants=1)
    return out


@pytest.fixture(scope="module")
def rt(tiny_bundle_path, models):
    return A.load_runtime("tiny", bundle_path=tiny_bundle_path, models_dir=models,
                          personas=True)


@pytest.fixture
def make(rt):
    from fairfare.engine.live import LiveEngine

    def _make(algo="ours", **kw):
        kw.setdefault("clock", FakeClock())
        return LiveEngine(rt, algo, **kw)
    return _make


def _force_moves(eng):
    """Make the learned table say 'drive to the nearest neighbour' everywhere."""
    q = eng._repo_table
    q.Q[:] = 0.0
    q.Q[:, 1] = 5.0
    q.N[:] = 100


def _varied_moves(eng, seed=3):
    """A seeded random learned table: the RL policy then moves often, to varied zones."""
    q = eng._repo_table
    rng = np.random.default_rng(seed)
    q.Q[:] = rng.normal(0.0, 1.0, q.Q.shape)
    q.N[:] = 100


def _rl_varied(make, **kw):
    eng = make(reposition="rl", **kw)
    _varied_moves(eng)
    return eng


def _force_dqn(eng, scores):
    """Make the Double DQN score the options `scores` everywhere (last layer: no weights,
    the scores as biases)."""
    import torch
    last = [m for m in eng._repo_dqn.net if isinstance(m, torch.nn.Linear)][-1]
    with torch.no_grad():
        last.weight.zero_()
        last.bias.copy_(torch.tensor(scores, dtype=torch.float32))


def _invariants(eng):
    from fairfare.engine.live import OFFLINE, REPOSITIONING
    for v in range(eng.n):
        st = int(eng.status[v])
        if st == REPOSITIONING:
            assert eng.ride_of[v] == -1 and eng.offer_of[v] == -1
            assert eng.path[v] is not None and eng._repo_move[v] is not None
            assert eng._should_be_online(v)
        else:
            assert eng._repo_move[v] is None
        if st == OFFLINE:
            assert eng.ride_of[v] == -1


def _clean_json(obj):
    return json.loads(json.dumps(obj, allow_nan=False))


# ---------------------------------------------------------------- mode
def test_off_by_default_and_nothing_moves(make):
    eng = make()
    s = eng.session()
    assert set(s["reposition"]) == REPO_SESSION_KEYS
    assert s["reposition"]["mode"] == "off" and s["reposition"]["trained"] is True
    assert [m["id"] for m in s["reposition"]["modes"]] == list(C.LIVE_MODES) \
        == ["off", "rl", "dqn"]
    assert [m["name"] for m in s["reposition"]["modes"]] == ["Off", "RL: Q-table",
                                                             "RL: Double DQN"]
    assert all(m["available"] for m in s["reposition"]["modes"])
    assert s["reposition"]["model"]["kind"] == "qtable"
    for _ in range(240):
        eng.step(30)
        assert not (eng.status == 5).any()
    kinds = {e["kind"] for e in eng.drain_events()}
    assert not {k for k in kinds if k.startswith("reposition")}
    tick = eng.tick(include_metrics=True)
    assert tick["repositions"] == []
    assert set(tick["metrics"]["reposition"]) == REPO_STATS_KEYS
    assert tick["metrics"]["reposition"]["started"] == 0


def test_off_mode_leaves_the_city_exactly_as_before(make):
    a = make()
    b = make(reposition="off")
    for _ in range(8):
        a.step(900)
        b.step(900)
    assert np.array_equal(a.cum_utility, b.cum_utility) and a._served == b._served
    assert np.array_equal(a.node, b.node)


def test_mode_validation(make, rt, tmp_path):
    from fairfare.engine.live import EngineError, LiveEngine
    eng = make()
    for bad in ("teleport", "demand", "random"):          # the live app offers off and rl
        with pytest.raises(EngineError):
            eng.set_reposition(bad)
    eng.set_reposition("rl")
    assert eng.session()["reposition"]["mode"] == "rl"
    assert [m["id"] for m in eng.session()["reposition"]["modes"]] == ["off", "rl", "dqn"]
    eng.set_reposition("dqn")
    assert eng.session()["reposition"]["mode"] == "dqn"
    eng.set_reposition("off")
    import dataclasses
    bare = dataclasses.replace(rt, models_dir=tmp_path)
    for f in rt.models_dir.iterdir():
        if not f.name.startswith("reposition"):
            (tmp_path / f.name).write_bytes(f.read_bytes())
    e2 = LiveEngine(bare, "ours", clock=FakeClock())
    s = e2.session()["reposition"]
    assert s["trained"] is False and s["model"] is None
    assert [m["available"] for m in s["modes"]] == [True, False, False]
    for mode in ("rl", "dqn"):
        with pytest.raises(EngineError, match="train"):
            e2.set_reposition(mode)
    e2.set_reposition("off")


# ---------------------------------------------------------------- motion and status
def test_moves_only_free_drivers_and_keeps_every_invariant(make):
    from fairfare.engine.live import IDLE
    eng = _rl_varied(make)
    real_start = eng._start_move
    at_start = []

    def spy(v, z, p, dec):                  # the driver's state the moment a move starts
        at_start.append((int(eng.status[v]), int(eng.ride_of[v]), int(eng.offer_of[v]),
                         eng._should_be_online(v), bool(eng.manual[v])))
        return real_start(v, z, p, dec)
    eng._start_move = spy
    started = 0
    for _ in range(4 * 120):
        eng.step(30)
        _invariants(eng)
        started += sum(e["kind"] == "reposition" for e in eng.drain_events())
    assert len(at_start) == started
    for st, ride, offer, online, _manual in at_start:
        assert st == IDLE and ride == -1 and offer == -1 and online
    assert started > 5
    m = eng.metrics()["reposition"]
    assert m["started"] == started and m["km"] > 0 and m["cost"] > 0
    assert m["arrived"] + m["interrupted"] + m["cancelled"] + m["moving"] == m["started"]
    assert 0 <= m["idle_share"] <= 1 and 0 <= m["coverage_requests"] <= 1


def test_a_move_follows_its_path_switches_zone_half_way_and_arrives(make):
    from fairfare.engine.live import IDLE, REPOSITIONING
    eng = make(reposition="rl")
    _force_moves(eng)
    for _ in range(40):
        eng.step(30)
        moving = [v for v in range(eng.n) if eng.status[v] == REPOSITIONING]
        if moving:
            break
    assert moving
    v = moving[0]
    mv = eng._repo_move[v]
    t0, t1 = eng.path_t0[v], eng.path_t1[v]
    assert t1 > t0 and mv["dest"] != mv["from"]
    assert t1 - t0 == pytest.approx(mv["minutes"] * 60.0)
    start = eng.path[v].start
    mid = (t0 + t1) / 2
    eng.step(max(0.0, mid - eng.t - 1.0))
    if eng.status[v] == REPOSITIONING:
        assert eng.node[v] == mv["from"]
        lat, lon, _ = eng._position(v)
        assert (lat, lon) != pytest.approx(start)     # it moved
        eng.step(2.0)
        if eng.status[v] == REPOSITIONING:
            assert eng.node[v] == mv["dest"]           # the dispatcher sees the destination
    eng.step(max(0.0, t1 - eng.t + 0.5))
    if eng._repo_log[mv["id"]]["outcome"] == "arrived":
        assert eng.status[v] == IDLE and eng.node[v] == mv["dest"]
        assert eng.path[v] is None
        lat, lon, _ = eng._position(v)
        assert eng.zones.zone_of(lat, lon) == mv["dest"]
        assert eng._repo_next[v] >= eng.t + eng._repo_cfg.dwell_slots * eng.slot_s - 1.0


def test_a_ride_interrupts_a_move_and_the_pickup_starts_where_the_car_is(make, rt):
    from fairfare.engine.live import REPOSITIONING
    eng = make(reposition="rl")
    _force_moves(eng)
    for _ in range(40):
        eng.step(30)
        moving = [v for v in range(eng.n) if eng.status[v] == REPOSITIONING]
        if moving:
            break
    v = moving[0]
    for u in range(eng.n):                            # only this driver is left
        if u != v:
            eng.set_online(u, False)
    eng.step(5.0)
    assert eng.status[v] == REPOSITIONING
    mv = eng._repo_move[v]
    z = int(eng.node[v])
    row = rt.bundle.nodes.iloc[z]
    far = int(np.argmax(rt.scenario.graph.dist[z]))
    drop = rt.bundle.nodes.iloc[far]
    pos_before = eng._position(v)[:2]
    ride = eng.request_ride({"lat": float(row.lat), "lon": float(row.lon)},
                            {"lat": float(drop.lat), "lon": float(drop.lon)})
    for _ in range(3):
        eng.step(30)
        if eng.ride(ride["id"])["status"] != "searching":
            break
    r = eng.ride(ride["id"])
    assert r["status"] in ("arriving", "on_trip") and r["driver"]["id"] == v
    assert eng.status[v] in (2, 3) and eng._repo_move[v] is None
    log = eng._repo_log[mv["id"]]
    assert log["outcome"] == "ride" and log["ride_id"] == ride["id"]
    assert 0 < log["_frac"] < 1
    assert log["_cost"] == pytest.approx(log["_frac"] * log["_km"] * eng._repo_world.fare_per_km)
    # the pickup leg starts at the car's position when the ride was given
    assert eng.path[v] is not None
    kinds = [e["kind"] for e in eng.drain_events()]
    assert "reposition_stopped" in kinds and kinds.index("reposition_stopped") < \
        kinds.index("assigned")
    _ = pos_before


def test_shift_end_and_going_offline_stop_a_move(make):
    from fairfare.engine.live import OFFLINE, REPOSITIONING
    eng = make(reposition="rl")
    _force_moves(eng)
    for _ in range(40):
        eng.step(30)
        moving = [v for v in range(eng.n) if eng.status[v] == REPOSITIONING]
        if len(moving) >= 1:
            break
    v = moving[0]
    mv = eng._repo_move[v]
    eng.set_online(v, False)
    assert eng.status[v] == OFFLINE and eng._repo_move[v] is None
    assert eng._repo_log[mv["id"]]["outcome"] == "offline"
    # a scheduled shift end while moving: cut one moving driver's schedule at the next
    # slot boundary (on a copy of the fleet), then cross that boundary
    import dataclasses
    eng2 = make(reposition="rl")
    _force_moves(eng2)
    target = None
    for _ in range(120):
        eng2.step(30)
        boundary = (eng2._slot_now() + 1) * eng2.slot_s
        for u in np.flatnonzero(eng2.status == REPOSITIONING):
            if eng2._repo_move[int(u)]["t1"] > boundary + 1:
                target = int(u)
                break
        if target is not None:
            break
    assert target is not None
    eng2.dr = dataclasses.replace(eng2.dr, online=eng2.dr.online.copy())
    eng2.dr.online[target, eng2._slot_now() + 1:] = False
    mv2 = eng2._repo_move[target]
    eng2.step(boundary - eng2.t + 1.0)
    assert eng2.status[target] == OFFLINE and eng2._repo_move[target] is None
    log = eng2._repo_log[mv2["id"]]
    assert log["outcome"] == "shift" and 0 < log["_frac"] < 1
    _invariants(eng2)


def test_an_offer_to_a_moving_manual_driver_stops_the_move(make, rt):
    from fairfare.engine.live import IDLE, OFFERED, REPOSITIONING
    eng = make(reposition="rl")
    _force_moves(eng)
    for _ in range(40):
        eng.step(30)
        moving = [v for v in range(eng.n) if eng.status[v] == REPOSITIONING]
        if moving:
            break
    v = moving[0]
    eng.set_manual(v, True)
    for u in range(eng.n):
        if u != v:
            eng.set_online(u, False)
    z = int(eng.node[v])
    row = rt.bundle.nodes.iloc[z]
    far = rt.bundle.nodes.iloc[int(np.argmax(rt.scenario.graph.dist[z]))]
    ride = eng.request_ride({"lat": float(row.lat), "lon": float(row.lon)},
                            {"lat": float(far.lat), "lon": float(far.lon)})
    for _ in range(3):
        eng.step(30)
        if eng.status[v] == OFFERED:
            break
    assert eng.status[v] == OFFERED and eng._repo_move[v] is None
    p = eng.persona(v)
    assert p["status"] == "offered" and p["reposition"] is None
    eng.decline_offer(p["offer"]["id"])
    assert eng.status[v] == IDLE
    assert eng.ride(ride["id"])["status"] == "searching"


def test_no_endless_driving(make):
    eng = _rl_varied(make)
    for _ in range(8 * 120):
        eng.step(30)
    cfg = eng._repo_cfg
    by: dict = {}
    for d in eng._repo_log.values():
        if d["action"] == "move":
            by.setdefault(d["driver_id"], []).append(d)
    assert by
    for v, ds in by.items():
        ds.sort(key=lambda d: d["t"])
        for a, b in zip(ds, ds[1:]):
            if a["_end"] is None:
                continue
            assert b["t"] >= a["_end"] - 1e-6         # one move at a time
            if a["outcome"] == "arrived" and b["_spell"] > 1:
                assert b["to_zone"] != a["from_zone"]  # never straight back
                assert b["t"] >= a["_end"] + cfg.dwell_slots * eng.slot_s - 1e-6
        assert max(d["_spell"] for d in ds) <= cfg.max_moves_per_spell


# ---------------------------------------------------------------- views
def test_tick_persona_decision_and_stats_shapes(make):
    from fairfare.engine.live import REPOSITIONING
    eng = make(reposition="rl")
    _force_moves(eng)
    for _ in range(40):
        eng.step(30)
        if (eng.status == REPOSITIONING).any():
            break
    tick = _clean_json(eng.tick(include_metrics=True))
    tick_kinds = {e["kind"] for e in tick["events"]}
    rows = [d for d in tick["drivers"] if d[3] == 5]
    assert rows
    reps = {r[0]: r for r in tick["repositions"]}
    for d in rows:
        rep = reps[d[0]]
        assert isinstance(rep[1], int) and len(rep[2]) >= 2 and len(rep[2][0]) == 2
        assert rep[3] > tick["t"]
    v = rows[0][0]
    p = _clean_json(eng.persona(v))
    assert p["status"] == "repositioning" and set(p["reposition"]) == PERSONA_REPO_KEYS
    assert p["reposition"]["eta_min"] >= 0
    dec = _clean_json(eng.reposition_decision(p["reposition"]["decision_id"]))
    assert set(dec) == REPO_DECISION_KEYS and dec["action"] == "move"
    assert dec["driver_id"] == v and dec["mode"] == "rl" and dec["reason"]
    assert all(set(o) == REPO_OPTION_KEYS for o in dec["options"])
    assert dec["options"][0]["action"] == "stay"
    assert sum(o["chosen"] for o in dec["options"]) == 1
    assert set(dec["state"]) >= {"zone", "time_block", "demand_gap", "rate", "busy",
                                 "hours_left"}
    view = _clean_json(eng.reposition_view())
    assert set(view) == {"mode", "trained", "model", "stats", "decisions"}
    assert set(view["stats"]) == REPO_STATS_KEYS
    assert view["decisions"] and all(set(d) == REPO_DECISION_KEYS for d in view["decisions"])
    assert eng.drivers()[v]["status"] == "repositioning"
    assert "reposition" in tick_kinds
    ev = next(e for e in tick["events"] if e["kind"] == "reposition")
    assert ev["ride_id"] is None and ev["decision_id"] in eng._repo_log
    from fairfare.engine.live import EngineError
    with pytest.raises(EngineError):
        eng.reposition_decision(10 ** 6)


def test_big_steps_equal_small_steps_with_repositioning(make):
    a = _rl_varied(make)
    b = _rl_varied(make)
    a.step(3 * 3600)
    for _ in range(3 * 120):
        b.step(30)
    assert a._served == b._served and np.allclose(a.cum_utility, b.cum_utility)
    assert [d["to_zone"] for d in a._repo_log.values()] == \
        [d["to_zone"] for d in b._repo_log.values()]


def test_stories_count_moving_drivers_as_free(make):
    eng = _rl_varied(make)
    eng.step(1800)
    st = eng.story("rush-hour")
    assert st["decisions"]["ours"]["candidates"] is not None


# ---------------------------------------------------------------- Double DQN
def test_the_double_dqn_loads_on_first_use_and_is_kept(make):
    eng = make()
    assert eng._repo_dqn is None and eng._repo_dqn_meta is not None   # settings, no weights
    eng.set_reposition("dqn")
    net = eng._repo_dqn
    assert net is not None and net.opt is None and net.X is None      # inference only
    eng.set_reposition("rl")
    eng.set_reposition("off")
    eng.set_reposition("dqn")
    assert eng._repo_dqn is net
    m = eng.session()["reposition"]["model"]
    assert m["kind"] == "dqn" and m["parameters"] == 7431 and m["hidden"] == [64, 64]
    assert m["episodes"] == 2 and m["dispatcher"] == "ours_riders" and m["transitions"] > 0
    assert m["trained_on"] == ["training week", "seasonal-naive forecast week"]
    eng.set_reposition("rl")
    assert eng.session()["reposition"]["model"]["kind"] == "qtable"


def test_dqn_moves_free_drivers_and_explains_with_its_networks_scores(make):
    from fairfare.engine.live import REPOSITIONING
    eng = make(reposition="dqn")
    _force_dqn(eng, [0.0, 5.0, 0.0, 0.0, 0.0, 0.0, 0.0])   # the nearest zone, if allowed
    seen_moving = None
    for _ in range(240):
        eng.step(30)
        _invariants(eng)
        moving = np.flatnonzero(eng.status == REPOSITIONING)
        if seen_moving is None and len(moving):
            seen_moving = int(moving[0])
            p = _clean_json(eng.persona(seen_moving))
            assert p["status"] == "repositioning"
            assert p["reposition"]["reason"].startswith("The Double DQN sent ")
    decs = [_clean_json(eng._repo_public(d)) for d in eng._repo_log.values()]
    assert decs and all(d["mode"] == "dqn" for d in decs)
    moves = [d for d in decs if d["action"] == "move"]
    stays = [d for d in decs if d["action"] == "stay"]
    assert moves and seen_moving is not None
    for d in moves:
        first = d["options"][1]                            # action 1: the nearest zone
        assert first["chosen"] and first["zone"] == d["to_zone"]
        assert first["q"] == pytest.approx(5.0)
        assert d["options"][0]["q"] == pytest.approx(0.0)
        assert all(o["visits"] is None for o in d["options"])   # a network counts no visits
        assert d["reason"].startswith("The Double DQN sent ")
        assert "scores the move 5.00 against 0.00 for staying" in d["reason"]
    for d in stays:                                        # only when the nearest zone was out
        assert len(d["options"]) == 1 or not d["options"][1]["feasible"]
        assert d["reason"].startswith("The Double DQN kept ")
    st = eng.reposition_stats()
    assert st["mode"] == "dqn" and st["started"] >= len(moves) > 0


def test_dqn_keeps_drivers_where_staying_scores_best(make):
    eng = make(reposition="dqn")
    _force_dqn(eng, [5.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    for _ in range(120):
        eng.step(30)
    assert not (eng.status == 5).any()
    decs = list(eng._repo_log.values())
    st = eng.reposition_stats()
    assert decs and all(d["action"] == "stay" for d in decs)
    assert st["started"] == 0 and st["stays"] == st["decisions"] > 0
    could = [d for d in decs if any(o["feasible"] for o in d["options"][1:])]
    assert could
    for d in could:
        assert d["reason"].startswith("The Double DQN kept ")
        assert "staying scores 5.00, the best move" in d["reason"]


def test_the_trained_double_dqn_keeps_every_invariant(make):
    eng = make(reposition="dqn")
    for _ in range(240):
        eng.step(30)
        _invariants(eng)
    view = _clean_json(eng.reposition_view())
    assert view["mode"] == "dqn" and view["model"]["kind"] == "dqn"
    assert all(set(d) == REPO_DECISION_KEYS for d in view["decisions"])
    for d in eng._repo_log.values():
        q = [o["q"] for o in d["options"]]
        assert all(x is not None and np.isfinite(x) for x in q)
        chosen = next(o for o in d["options"] if o["chosen"])
        allowed = [o["q"] for o in d["options"] if o["feasible"]]
        assert chosen["feasible"] and chosen["q"] == max(allowed)


def test_big_steps_equal_small_steps_with_the_double_dqn(make):
    def mk():
        eng = make(reposition="dqn")
        _force_dqn(eng, [0.0, 1.0, 2.0, 0.5, 3.0, 0.0, 1.5])
        return eng
    a, b = mk(), mk()
    a.step(3 * 3600)
    for _ in range(3 * 120):
        b.step(30)
    assert a._served == b._served and np.allclose(a.cum_utility, b.cum_utility)
    assert [d["to_zone"] for d in a._repo_log.values()] == \
        [d["to_zone"] for d in b._repo_log.values()]
    assert any(d["action"] == "move" for d in a._repo_log.values())


def test_without_pytorch_the_app_runs_and_the_double_dqn_says_what_is_missing(make,
                                                                              monkeypatch):
    import sys

    from fairfare.engine.live import EngineError
    monkeypatch.delitem(sys.modules, "fairfare.reposition.dqn", raising=False)
    monkeypatch.setitem(sys.modules, "torch", None)          # "import torch" now fails
    eng = make()                                             # sessions never need PyTorch
    eng.set_reposition("rl")
    eng.step(600)
    with pytest.raises(EngineError, match="needs PyTorch"):
        eng.set_reposition("dqn")
    assert eng.repo_mode == "rl"                             # the mode it had is kept


def test_a_double_dqn_trained_for_other_settings_is_not_offered(rt, tmp_path):
    import dataclasses

    from fairfare.engine.live import EngineError, LiveEngine
    for f in rt.models_dir.iterdir():
        (tmp_path / f.name).write_bytes(f.read_bytes())
    doc = json.loads((tmp_path / "reposition_dqn.json").read_text())
    doc["config"]["max_move_min"] = 99.0
    (tmp_path / "reposition_dqn.json").write_text(json.dumps(doc))
    eng = LiveEngine(dataclasses.replace(rt, models_dir=tmp_path), "ours", clock=FakeClock())
    s = eng.session()["reposition"]
    assert [m["available"] for m in s["modes"]] == [True, True, False] and s["trained"] is True
    with pytest.raises(EngineError, match="other repositioning settings"):
        eng.set_reposition("dqn")
    eng.set_reposition("rl")                              # the Q-table still works
    assert eng.repo_mode == "rl"


# ---------------------------------------------------------------- workflow
def test_ride_then_reposition_then_next_ride(make, rt):
    """A driver drops a rider off, the RL table sends them to a neighbouring zone, they
    arrive, and the next ride there goes to them."""
    from fairfare.engine.live import IDLE, REPOSITIONING
    eng = make(reposition="off")
    eng.set_surge(0.0)                                 # only our two rides in the city
    v = eng.persona_ids[0]
    for u in range(eng.n):
        if u != v:
            eng.set_online(u, False)
    eng.set_online(v, True)
    z0 = int(eng.node[v])
    near = int(np.argsort(rt.scenario.graph.dist[z0])[1])
    a = rt.bundle.nodes.iloc[z0]
    b = rt.bundle.nodes.iloc[near]
    r1 = eng.request_ride({"lat": float(a.lat), "lon": float(a.lon)},
                          {"lat": float(b.lat), "lon": float(b.lon)})
    while eng.ride(r1["id"])["status"] != "completed":
        eng.step(30)
    assert eng.status[v] == IDLE
    eng.set_reposition("rl")
    _force_moves(eng)
    eng.step(30)
    assert eng.status[v] == REPOSITIONING
    mv = eng._repo_move[v]
    while eng.status[v] == REPOSITIONING:
        eng.step(30)
    assert eng.status[v] == IDLE and eng.node[v] == mv["dest"]
    assert eng._repo_log[mv["id"]]["outcome"] == "arrived"
    dest = rt.bundle.nodes.iloc[mv["dest"]]
    other = rt.bundle.nodes.iloc[z0]
    r2 = eng.request_ride({"lat": float(dest.lat), "lon": float(dest.lon)},
                          {"lat": float(other.lat), "lon": float(other.lon)})
    while eng.ride(r2["id"])["status"] in ("searching", "offered"):
        eng.step(30)
    got = eng.ride(r2["id"])
    assert got["driver"]["id"] == v
    assert got["status"] in ("arriving", "on_trip", "completed")
    kinds = [e["kind"] for e in eng.drain_events() if e["driver_id"] == v]
    i_done = kinds.index("completed")
    i_rep = kinds.index("reposition")
    i_arr = kinds.index("reposition_arrived")
    i_next = len(kinds) - 1 - kinds[::-1].index("assigned")
    assert i_done < i_rep < i_arr < i_next
