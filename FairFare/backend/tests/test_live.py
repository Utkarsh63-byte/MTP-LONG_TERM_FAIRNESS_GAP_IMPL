"""Engine - the live, continuous-time engine (CONTRACTS 6.2, spec section 3)."""
from __future__ import annotations

import json
import math

import numpy as np
import pytest

from fairfare.algorithms import registry as R
from fairfare.sim import adapter as A

# ---------------------------------------------------------------- contract keys
SESSION_KEYS = {"city", "city_name", "algorithm", "algorithm_name", "speed", "running",
                "loading", "t", "clock", "sim_iso", "currency", "traffic", "surge",
                "persona_ids", "demo_start_t", "n_drivers", "dispatch_interval_s",
                "offer_timeout_s", "suggested_pickup", "driver_share", "timezone",
                "local_start", "data_window", "reposition"}
QUOTE_KEYS = {"fare", "currency", "distance_km", "duration_min", "pickup_eta_min",
              "traffic_factor", "pickup", "dropoff", "pickup_zone", "dropoff_zone",
              "dropoff_outside_km", "driver_pay", "driver_share"}
RIDE_KEYS = {"id", "status", "manual", "rider_name", "pickup", "dropoff", "requested_at",
             "assigned_at", "picked_at", "dropped_at", "fare", "currency", "distance_km",
             "duration_min", "eta_min", "driver", "decision_id", "route",
             "dropoff_outside_km"}
CARD_KEYS = {"id", "name", "car", "colour", "plate", "rating", "lat", "lon", "bearing",
             "group"}
PERSONA_KEYS = {"id", "name", "persona", "group", "group_name", "online", "manual",
                "status", "lat", "lon", "bearing", "car", "week", "today", "fleet",
                "offer", "ride", "recent", "reposition"}
WEEK_KEYS = {"hours", "earnings", "rate", "busy_share", "trips", "scheduled_hours"}
TODAY_KEYS = {"hours", "earnings", "trips"}
FLEET_KEYS = {"rate_avg", "rate_ft", "rate_pt"}
RECENT_KEYS = {"t", "clock", "ride_id", "earn", "from", "to"}
OFFER_KEYS = {"id", "ride_id", "driver_id", "decision_id", "pickup", "dropoff",
              "pickup_km", "pickup_min", "trip_km", "trip_min", "earn", "fare",
              "traffic_factor", "expires_in_s", "trip_value", "deadhead_cost",
              "driver_share", "dispatch_value"}
DECISION_KEYS = {"id", "t", "clock", "ride_id", "algorithm", "algorithm_name",
                 "chosen_driver_id", "chosen_name", "candidates", "counterfactual",
                 "explanation"}
COUNTER_KEYS = {"algorithm", "algorithm_name", "chosen_driver_id", "chosen_name",
                "candidates"}
CANDIDATE_KEYS = {"driver_id", "name", "group", "pickup_km", "pickup_min", "value",
                  "pay_penalty", "access_penalty", "future", "rider", "score", "hours_week",
                  "rate", "pay_rate", "busy_share", "chosen"}
METRICS_KEYS = {"rate_ratio", "rate_ft", "rate_pt", "rate_var", "rate_within",
                "rate_between", "gini_rate", "util_var", "idle_now", "avg_wait_min",
                "service_rate", "total_value", "served", "expired", "waiting", "online",
                "busy", "scatter", "history", "pay_ratio", "pay_ft", "pay_pt",
                "reposition"}
EVENT_KEYS = {"kind", "ride_id", "driver_id", "decision_id", "manual", "t", "clock", "text"}
EVENT_KINDS = {"requested", "assigned", "offer", "accepted", "declined", "picked_up",
               "completed", "expired", "cancelled", "reposition",
               "reposition_arrived", "reposition_stopped"}
TICK_KEYS = {"type", "t", "clock", "speed", "running", "algorithm", "drivers", "rides",
             "metrics", "events", "repositions"}
STORY_KEYS = {"name", "title", "text", "center", "t", "clock", "drivers", "rider",
              "decisions", "ride_id"}
STORY_DRIVER_KEYS = {"id", "name", "group", "hours", "earnings", "rate", "busy_share",
                     "pickup_km"}
LATLON_KEYS = {"lat", "lon", "name"}


class FakeClock:
    def __init__(self, now: float = 1000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now


@pytest.fixture(scope="module")
def models(tmp_path_factory, tiny_bundle_path):
    from fairfare import training
    out = tmp_path_factory.mktemp("models")
    training.train_city(bundle_path=tiny_bundle_path, models_dir=out, episodes=2)
    return out


@pytest.fixture(scope="module")
def rt(tiny_bundle_path, models):
    return A.load_runtime("tiny", bundle_path=tiny_bundle_path, models_dir=models,
                          personas=True)


@pytest.fixture
def make(rt):
    from fairfare.engine.live import LiveEngine

    def _make(algo="greedy_eff", **kw):
        kw.setdefault("clock", FakeClock())
        return LiveEngine(rt, algo, **kw)
    return _make


def _place_in(rt, zone: int) -> dict:
    """A rider point inside `zone` (the zone's node position)."""
    row = rt.bundle.nodes.iloc[zone]
    return {"lat": float(row.lat), "lon": float(row.lon), "name": f"{row['name']} stop"}


def _far_zone(rt, zone: int) -> int:
    d = rt.scenario.graph.dist[zone].copy()
    d[zone] = -1
    return int(np.argmax(d))


def _only_online(eng, keep):
    for v in range(eng.n):
        if v not in keep:
            eng.set_online(v, False)


def _idle_driver(eng) -> int:
    """Some driver who is online and idle right now (personas first)."""
    for v in list(eng.persona_ids) + list(range(eng.n)):
        if eng.persona(v)["status"] == "idle":
            return v
    raise AssertionError("no idle driver")


def _wait_idle(eng, v, limit_s=4 * 3600):
    spent = 0.0
    while eng.persona(v)["status"] != "idle":
        assert spent < limit_s, f"driver {v} never became idle"
        eng.step(30.0)
        spent += 30.0


def _wait_for(eng, ride_id, status, limit_s=4 * 3600, dt=10.0):
    spent = 0.0
    while eng.ride(ride_id)["status"] != status:
        assert spent < limit_s, f"ride {ride_id} never reached {status}"
        eng.step(dt)
        spent += dt
    return eng.ride(ride_id)


def _clean_json(obj):
    return json.loads(json.dumps(obj, allow_nan=False))


# ---------------------------------------------------------------- warm start
@pytest.mark.parametrize("algo", ["greedy", "ours"])
def test_warm_start_state_equals_the_replay(make, rt, algo):
    from fairfare.engine.replay import run_replay

    eng = make(algo)
    s0 = rt.demo_start_slot
    assert eng.t == eng.start_t == s0 * 300
    pol = R.make_policy(algo, rt.cfg, rt.scenario, models_dir=rt.models_dir)
    res = run_replay(rt.scenario, pol, rt.dispatch_utility, stop_slot=s0)
    st = res.meta["state"]
    assert np.array_equal(eng.cum_utility, res.cum_utility)
    assert np.array_equal(eng.busy_slots, res.busy_slots)
    assert np.array_equal(eng.n_trips, res.n_trips)
    assert np.allclose(eng.online_seconds(), st["online_so_far"] * 300.0)
    assert np.array_equal(eng.node, st["node"])          # busy: the trip's drop-off zone
    busy = st["busy_until"] > s0
    statuses = [eng.persona(v)["status"] for v in range(eng.n)]
    for v in range(eng.n):
        if busy[v]:
            assert statuses[v] in ("to_pickup", "on_trip")
        else:
            assert statuses[v] in ("idle", "offline")
            assert eng.node[v] == st["node"][v]
            want = "idle" if rt.scenario.drivers.online[v, s0 - 1] else "offline"
            assert statuses[v] == want
    # display earnings = the driver share of the fares of trips already dropped off
    done = (res.assign_slot + res.assign_occupancy) * 300 <= eng.start_t
    pays = np.array([eng._background_ride(int(i), float(s) * 300).pay
                     for i, s in zip(res.assign_req[done], res.assign_slot[done])])
    paid = np.bincount(res.assign_drv[done], weights=pays, minlength=eng.n)
    assert np.allclose(eng.earned, paid)
    assert (eng.earned >= 0).all()
    m = eng.metrics()
    assert m["served"] == 0 and m["expired"] == 0        # counters cover the live session
    assert m["total_value"] == pytest.approx(float(res.cum_utility.sum()), abs=0.01)
    assert len(m["history"]) > 0 and m["history"][-1][0] <= eng.start_t


def test_session_and_clock_at_the_demo_start(make, rt):
    eng = make("ours")
    s = eng.session()
    assert set(s) == SESSION_KEYS
    assert s["clock"] == "Fri 18:00" and s["sim_iso"].startswith("2024-01-12T18:00")
    assert s["persona_ids"] == rt.persona_ids and s["n_drivers"] == rt.scenario.drivers.n
    assert s["dispatch_interval_s"] == 30 and s["offer_timeout_s"] == 15
    assert s["demo_start_t"] == rt.demo_start_slot * 300 and s["loading"] is False
    assert s["algorithm"] == "ours" and s["currency"] == "$"
    assert s["traffic"] == 1.0 and s["surge"] == 1.0 and s["running"] is False


def test_play_pause_and_advance(make):
    eng = make()
    t0 = eng.t
    eng.advance(1.0)
    assert eng.t == t0                         # paused: time stands still
    eng.play()
    eng.set_speed(12.0)
    eng.advance(0.5)
    assert eng.t == pytest.approx(t0 + 6.0)
    eng.pause()
    eng.step(4.0)
    assert eng.t == pytest.approx(t0 + 10.0)  # step moves time even when paused
    eng.set_traffic(1.4)
    eng.set_surge(1.2)
    s = eng.session()
    assert s["speed"] == 12.0 and s["traffic"] == 1.4 and s["surge"] == 1.2
    from fairfare.engine.live import EngineError
    with pytest.raises(EngineError):
        eng.set_speed(0)
    with pytest.raises(EngineError):
        eng.set_traffic(-1)


# ---------------------------------------------------------------- requests
def test_arrivals_queue_and_dispatch_only_on_30s_boundaries(make, rt):
    eng = make()
    events = []
    for _ in range(3 * 3600 // 5):
        eng.step(5.0)
        events += eng.drain_events()
    req = {e["ride_id"]: e["t"] for e in events if e["kind"] == "requested"}
    assigned = [e for e in events if e["kind"] == "assigned"]
    assert len(req) > 3 and len(assigned) > 3
    offsets = {round(t % 60) for t in req.values()}
    assert len(offsets) > 1                    # arrivals are spread inside the minute
    for e in assigned:
        assert e["t"] % 30 == pytest.approx(0.0, abs=1e-6)
        if e["ride_id"] in req:
            assert req[e["ride_id"]] <= e["t"]
    assert {e["kind"] for e in events} <= EVENT_KINDS
    for e in events:
        assert set(e) == EVENT_KEYS and isinstance(e["text"], str) and e["text"]

    # a rider ride requested between boundaries waits for the next one
    eng2 = make()
    eng2.set_surge(0.0)
    eng2.step(7.0)
    o = int(eng2.node[_idle_driver(eng2)])
    ride = eng2.request_ride(_place_in(rt, o), _place_in(rt, _far_zone(rt, o)), "Asha")
    assert ride["status"] == "searching" and ride["requested_at"] == pytest.approx(eng2.t)
    eng2.step(22.0)
    assert eng2.ride(ride["id"])["status"] == "searching"
    eng2.step(1.0)
    r = eng2.ride(ride["id"])
    assert r["status"] == "arriving"
    assert r["assigned_at"] == pytest.approx(eng2.start_t + 30)


def test_surge_scales_background_requests(make):
    counts = {}
    for surge in (0.0, 1.0, 2.0):
        eng = make()
        eng.set_surge(surge)
        eng.step(4 * 3600)
        counts[surge] = sum(1 for e in eng.drain_events() if e["kind"] == "requested")
    assert counts[0.0] == 0
    assert counts[1.0] > 3
    assert counts[2.0] >= int(1.6 * counts[1.0])


def test_a_request_expires_after_two_minutes_without_a_driver(make, rt):
    eng = make()
    assert eng.patience_s == 120
    eng.set_surge(0.0)
    _only_online(eng, keep=())
    eng.step(5.0)
    ride = eng.request_ride(_place_in(rt, 0), _place_in(rt, 2))
    q = eng.quote(_place_in(rt, 0), _place_in(rt, 2))
    assert q["pickup_eta_min"] is None
    eng.step(119.0)
    assert eng.ride(ride["id"])["status"] == "searching"
    eng.step(1.0)
    r = eng.ride(ride["id"])
    assert r["status"] == "expired" and r["driver"] is None
    kinds = [e["kind"] for e in eng.drain_events() if e["ride_id"] == ride["id"]]
    assert kinds == ["requested", "expired"]
    assert eng.metrics()["expired"] >= 1


def test_rider_ride_full_flow_and_tariff(make, rt):
    eng = make()
    eng.set_surge(0.0)
    eng.step(5.0)
    o = int(eng.node[_idle_driver(eng)])
    d = _far_zone(rt, o)
    pk, dk = _place_in(rt, o), _place_in(rt, d)
    q = eng.quote(pk, dk)
    assert set(q) == QUOTE_KEYS and q["pickup_zone"] == rt.bundle.node_name(o)
    p = int(rt.timeline.profile[int(eng.t // 300)])
    tar = rt.meta["tariff"]
    km = float(rt.scenario.graph.dist[o, d])
    mins = float(rt.world_utility.tt.tau[o, d, p])
    fare = max(tar["min_fare"], tar["base"] + tar["per_km"] * km + tar["per_min"] * mins)
    assert q["fare"] == pytest.approx(fare, abs=0.01)
    assert q["distance_km"] == pytest.approx(km, abs=0.01)
    assert q["duration_min"] == pytest.approx(mins, abs=0.05)
    assert q["pickup_eta_min"] is not None and q["pickup_eta_min"] >= 0

    ride = eng.request_ride(pk, dk, rider_name="Asha")
    assert set(ride) == RIDE_KEYS and ride["manual"] is True and ride["rider_name"] == "Asha"
    assert ride["fare"] == pytest.approx(fare, abs=0.01)
    assert ride["pickup"]["name"] == pk["name"] and set(ride["pickup"]) == LATLON_KEYS
    assert ride["driver"] is None and ride["decision_id"] is None
    rid = ride["id"]
    eng.step(25.0)
    r = eng.ride(rid)
    assert r["status"] == "arriving" and r["assigned_at"] == pytest.approx(eng.start_t + 30)
    assert set(r["driver"]) == CARD_KEYS and r["decision_id"] is not None
    assert r["eta_min"] > 0 and len(r["route"]) >= 2
    v = r["driver"]["id"]
    assert eng.persona(v)["status"] == "to_pickup" and eng.persona(v)["ride"]["id"] == rid
    r = _wait_for(eng, rid, "on_trip", dt=5.0)
    assert r["picked_at"] > r["assigned_at"]
    assert eng.persona(v)["status"] == "on_trip"
    assert r["eta_min"] == pytest.approx(r["duration_min"] - (eng.t - r["picked_at"]) / 60,
                                         abs=0.1)
    r = _wait_for(eng, rid, "completed", dt=5.0)
    assert r["dropped_at"] - r["picked_at"] == pytest.approx(r["duration_min"] * 60, abs=6)
    assert r["requested_at"] <= r["assigned_at"] <= r["picked_at"] <= r["dropped_at"]
    assert r["eta_min"] is None
    kinds = [u["status"] for u in eng.drain_ride_updates() if u["id"] == rid]
    assert "completed" in kinds
    rec = eng.persona(v)["recent"]
    assert rec and rec[-1]["ride_id"] == rid and set(rec[-1]) == RECENT_KEYS
    seen = [e["kind"] for e in eng.drain_events() if e["ride_id"] == rid]
    assert seen == ["requested", "assigned", "picked_up", "completed"]


def test_earned_at_drop_off_and_cum_utility_at_assignment(make, rt):
    eng = make()
    eng.set_surge(0.0)
    eng.step(5.0)
    o = int(eng.node[_idle_driver(eng)])
    rid = eng.request_ride(_place_in(rt, o), _place_in(rt, _far_zone(rt, o)))["id"]
    cum0, earned0 = eng.cum_utility.copy(), eng.earned.copy()
    trips0 = eng.n_trips.copy()
    eng.step(25.0)
    v = eng.ride(rid)["driver"]["id"]
    gain = eng.cum_utility[v] - cum0[v]                # the rule's value, at assignment
    assert gain != 0 and eng.n_trips[v] == trips0[v] + 1
    assert eng.earned[v] == earned0[v]
    _wait_for(eng, rid, "on_trip")
    assert eng.earned[v] == earned0[v]
    r = _wait_for(eng, rid, "completed")
    pay = eng.driver_share * r["fare"]                  # the driver's pay, at drop-off
    assert eng.earned[v] == pytest.approx(earned0[v] + pay, abs=0.011)
    assert eng.persona(v)["recent"][-1]["earn"] == pytest.approx(pay, abs=0.011)


def test_cancel_a_ride(make, rt):
    from fairfare.engine.live import EngineError

    eng = make()
    eng.set_surge(0.0)
    eng.step(5.0)
    o = int(eng.node[_idle_driver(eng)])
    a = eng.request_ride(_place_in(rt, o), _place_in(rt, _far_zone(rt, o)))
    r = eng.cancel_ride(a["id"])
    assert r["status"] == "cancelled"
    with pytest.raises(EngineError):
        eng.cancel_ride(a["id"])
    eng.step(60.0)
    assert eng.ride(a["id"])["status"] == "cancelled"

    b = eng.request_ride(_place_in(rt, o), _place_in(rt, _far_zone(rt, o)))
    eng.step(30.0)
    rb = eng.ride(b["id"])
    assert rb["status"] == "arriving"
    v = rb["driver"]["id"]
    cum = eng.cum_utility[v]
    eng.cancel_ride(b["id"])
    assert eng.persona(v)["status"] == "idle"
    assert eng.cum_utility[v] < cum
    kinds = [e["kind"] for e in eng.drain_events() if e["ride_id"] in (a["id"], b["id"])]
    assert kinds.count("cancelled") == 2
    from fairfare.engine.live import NotFound
    with pytest.raises(NotFound):
        eng.ride(10 ** 9)


def test_a_driver_is_never_on_two_trips(make):
    eng = make("ours")
    eng.set_surge(2.0)
    for _ in range(3 * 60):
        eng.step(60.0)
        tick = eng.tick(include_metrics=False)
        active = [r for r in tick["rides"] if r[1] in (2, 3)]
        drivers = [r[6] for r in active]
        assert len(drivers) == len(set(drivers)) and -1 not in drivers
        busy = {d[0] for d in tick["drivers"] if d[3] in (2, 3)}
        assert busy == set(drivers)
        for r in tick["rides"]:
            if r[1] in (0, 1):
                assert r[1] == 0 or r[6] >= 0


# ---------------------------------------------------------------- manual drivers
def _manual_setup(make, rt, **kw):
    eng = make(**kw)
    eng.set_surge(0.0)
    ramesh = rt.persona_ids[0]
    _only_online(eng, keep=(ramesh,))
    eng.set_manual(ramesh, True)
    _wait_idle(eng, ramesh)
    eng.step(5.0)
    o = int(eng.node[ramesh])
    rid = eng.request_ride(_place_in(rt, o), _place_in(rt, _far_zone(rt, o)))["id"]
    eng.step(25.0)
    return eng, ramesh, rid


def test_manual_driver_gets_an_offer_and_accepts(make, rt):
    eng, ramesh, rid = _manual_setup(make, rt)
    p = eng.persona(ramesh)
    assert p["manual"] is True and p["status"] == "offered"
    offer = p["offer"]
    assert set(offer) == OFFER_KEYS and offer["ride_id"] == rid
    assert offer["driver_id"] == ramesh and offer["expires_in_s"] == pytest.approx(15.0)
    assert offer["earn"] > 0 and offer["fare"] > 0 and offer["decision_id"] is not None
    assert eng.ride(rid)["status"] == "offered"
    assert eng.decision(offer["decision_id"])["chosen_driver_id"] == ramesh
    cum = eng.cum_utility[ramesh]
    eng.step(60.0)                              # waits for the tab, however long
    assert eng.persona(ramesh)["status"] == "offered"
    p = eng.accept_offer(offer["id"])
    assert p["status"] == "to_pickup" and p["offer"] is None and p["ride"]["id"] == rid
    assert eng.ride(rid)["status"] == "arriving"
    assert eng.cum_utility[ramesh] == pytest.approx(cum + offer["dispatch_value"], abs=0.01)
    kinds = [e["kind"] for e in eng.drain_events() if e["ride_id"] == rid]
    assert kinds == ["requested", "offer", "accepted"]
    from fairfare.engine.live import EngineError
    with pytest.raises(EngineError):
        eng.accept_offer(offer["id"])


def test_declined_ride_returns_to_waiting_and_skips_that_driver(make, rt):
    eng, ramesh, rid = _manual_setup(make, rt)
    oid = eng.persona(ramesh)["offer"]["id"]
    p = eng.decline_offer(oid)
    assert p["status"] == "idle" and p["offer"] is None
    assert eng.ride(rid)["status"] == "searching"
    left = eng._rides[rid].expires_at - eng.t
    eng.step(left - 1.0)                                # three more rounds, to the last second
    assert eng.ride(rid)["status"] == "searching"      # never offered to Ramesh again
    assert eng.persona(ramesh)["offer"] is None
    eng.step(1.0)                                       # nobody else is online: it expires
    assert eng.ride(rid)["status"] == "expired"
    kinds = [e["kind"] for e in eng.drain_events() if e["ride_id"] == rid]
    assert kinds == ["requested", "offer", "declined", "expired"]


def test_offer_times_out_on_the_real_clock(make, rt):
    clock = FakeClock()
    eng, ramesh, rid = _manual_setup(make, rt, clock=clock)
    assert eng.persona(ramesh)["status"] == "offered"
    clock.now += 10.0
    eng.advance(0.0)
    assert eng.persona(ramesh)["offer"]["expires_in_s"] == pytest.approx(5.0)
    clock.now += 6.0
    eng.advance(0.0)
    assert eng.persona(ramesh)["status"] == "idle"
    assert eng.ride(rid)["status"] == "searching"
    assert any(e["kind"] == "declined" for e in eng.drain_events())


def test_manual_off_accepts_a_pending_offer(make, rt):
    eng, ramesh, rid = _manual_setup(make, rt)
    eng.set_manual(ramesh, False)
    assert eng.persona(ramesh)["status"] == "to_pickup"
    assert eng.ride(rid)["status"] == "arriving"


def test_set_online_false_while_busy_finishes_the_trip(make, rt):
    eng = make()
    eng.set_surge(0.0)
    ramesh = rt.persona_ids[0]
    _only_online(eng, keep=(ramesh,))
    _wait_idle(eng, ramesh)
    eng.step(5.0)
    o = int(eng.node[ramesh])
    rid = eng.request_ride(_place_in(rt, o), _place_in(rt, _far_zone(rt, o)))["id"]
    eng.step(25.0)
    assert eng.ride(rid)["driver"]["id"] == ramesh
    p = eng.set_online(ramesh, False)
    assert p["status"] == "to_pickup" and p["online"] is True
    _wait_for(eng, rid, "completed")
    p = eng.persona(ramesh)
    assert p["status"] == "offline" and p["online"] is False
    secs = eng.online_seconds()[ramesh]
    eng.step(600.0)
    assert eng.online_seconds()[ramesh] == pytest.approx(secs)   # the clock stopped
    p = eng.set_online(ramesh, True)
    assert p["status"] == "idle" and p["online"] is True


def test_shift_start_puts_an_idle_driver_at_home(make, rt):
    eng = make()
    eng.set_surge(0.0)                       # no requests, so nobody gets dispatched
    dr = rt.scenario.drivers
    s0 = rt.demo_start_slot
    best = None
    for v in range(eng.n):
        later = np.flatnonzero(dr.shift_start[v, s0 + 1:]) + s0 + 1
        if len(later) and eng.persona(v)["status"] == "offline":
            cand = (eng.node[v] == dr.home_node[v], int(later[0]), v)
            if best is None or cand < best:
                best = cand
    assert best is not None
    _, slot, v = best
    eng.step(slot * 300 - eng.t - 1.0)
    assert eng.persona(v)["status"] == "offline"
    eng.step(2.0)
    p = eng.persona(v)
    assert p["status"] == "idle" and p["online"] is True
    assert eng.node[v] == dr.home_node[v]
    assert eng.zones.zone_of(p["lat"], p["lon"]) == dr.home_node[v]


# ---------------------------------------------------------------- algorithms
def test_set_algorithm_keeps_earnings_and_decisions(make):
    eng = make("ours")
    eng.set_surge(2.0)
    eng.step(3600.0)
    dec_ids = [e["decision_id"] for e in eng.drain_events() if e["kind"] == "assigned"]
    assert dec_ids
    cum, earned = eng.cum_utility.copy(), eng.earned.copy()
    old = eng.decision(dec_ids[0])
    assert old["algorithm"] == "ours" and old["counterfactual"]["algorithm"] == "kang"
    eng.set_algorithm("kang")
    assert eng.algo_id == "kang" and eng.session()["algorithm"] == "kang"
    assert np.array_equal(eng.cum_utility, cum) and np.array_equal(eng.earned, earned)
    assert eng.decision(dec_ids[0]) == old
    eng.step(3600.0)
    new = [e["decision_id"] for e in eng.drain_events() if e["kind"] == "assigned"]
    assert new
    d = eng.decision(new[-1])
    assert d["algorithm"] == "kang" and d["counterfactual"]["algorithm"] == "ours"
    eng.set_algorithm("greedy")
    assert eng.policy.algo_id == "greedy"
    from fairfare.engine.live import EngineError
    with pytest.raises(EngineError):
        eng.set_algorithm("no-such-rule")


@pytest.mark.parametrize("algo", ["ours", "ours_riders"])
def test_decision_candidates_match_registry_explain(make, rt, monkeypatch, algo):
    calls = []
    orig = R.explain

    def spy(policy, ctx, row):
        out = orig(policy, ctx, row)
        calls.append((policy.algo_id, int(ctx.req_idx[row]), out))
        return out

    monkeypatch.setattr(R, "explain", spy)
    eng = make(algo)
    eng.set_surge(2.0)
    eng.step(4 * 3600.0)
    ids = [e["decision_id"] for e in eng.drain_events() if e["kind"] == "assigned"]
    assert len(ids) >= 3
    personas = set(rt.persona_ids)
    for did in ids:
        d = eng.decision(did)
        assert set(d) == DECISION_KEYS and isinstance(d["explanation"], str)
        assert d["explanation"].endswith(".")
        mine = [c for c in calls if c[0] == algo and c[1] == d["ride_id"]][-1][2]
        by_id = {r["driver_id"]: r for r in mine}
        cands = d["candidates"]
        assert cands and all(set(c) == CANDIDATE_KEYS for c in cands)
        assert [c["score"] for c in cands] == sorted((c["score"] for c in cands), reverse=True)
        for c in cands:
            r = by_id[c["driver_id"]]
            for key in ("score", "value", "pay_penalty", "access_penalty", "future"):
                assert c[key] == pytest.approx(r[key], abs=1e-6), key
            assert c["rider"] == pytest.approx(r.get("rider", 0.0), abs=1e-6)
            assert c["score"] == pytest.approx(c["value"] - c["pay_penalty"]
                                               - c["access_penalty"] + c["future"]
                                               + c["rider"], abs=1e-5)
            if algo == "ours":
                assert c["rider"] == 0.0
            else:
                assert c["future"] == 0.0 and c["rider"] > 0.0
        chosen = [c for c in cands if c["chosen"]]
        assert len(chosen) == 1 and chosen[0]["driver_id"] == d["chosen_driver_id"]
        top8 = {r["driver_id"] for r in mine[:8]}
        must = top8 | {d["chosen_driver_id"]} | (personas & set(by_id))
        assert {c["driver_id"] for c in cands} == must
        cf = d["counterfactual"]
        assert cf is not None and set(cf) == COUNTER_KEYS and cf["algorithm"] == "kang"
        theirs = [c for c in calls if c[0] == "kang" and c[1] == d["ride_id"]][-1][2]
        by_id_k = {r["driver_id"]: r for r in theirs}
        for c in cf["candidates"]:
            assert c["score"] == pytest.approx(by_id_k[c["driver_id"]]["score"], abs=1e-6)


def test_pickup_distances_use_where_drivers_were_at_dispatch(make, rt, monkeypatch):
    """Later decisions in a round must not see drivers already moved to their drop-off."""
    seen = {}
    orig = R.explain

    def spy(policy, ctx, row):
        if policy.algo_id == "greedy_eff":
            seen[int(ctx.req_idx[row])] = (dict(zip(ctx.drv_idx.tolist(),
                                                    ctx.drv_node.tolist())),
                                           int(ctx.req_o[row]))
        return orig(policy, ctx, row)

    monkeypatch.setattr(R, "explain", spy)
    eng = make("greedy_eff")
    eng.set_surge(3.0)
    eng.step(4 * 3600.0)
    ids = [e["decision_id"] for e in eng.drain_events() if e["kind"] == "assigned"]
    assert len(ids) > 5
    dist = rt.scenario.graph.dist
    for did in ids:
        d = eng.decision(did)
        nodes, o = seen[d["ride_id"]]
        for c in d["candidates"]:
            assert c["pickup_km"] == pytest.approx(float(dist[nodes[c["driver_id"]], o]),
                                                   abs=0.006)


@pytest.mark.parametrize("algo", ["nearest", "ours_hungarian", "laf",
                                  "reassign", "brp"])
def test_every_rule_runs_live_with_plain_explanations(make, algo):
    eng = make(algo)
    eng.set_surge(2.0)
    eng.step(3 * 3600.0)
    ids = [e["decision_id"] for e in eng.drain_events() if e["kind"] == "assigned"]
    assert ids, algo
    for did in ids:
        d = eng.decision(did)
        text = d["explanation"]
        assert text.endswith(".") and d["chosen_name"].split()[0] in text
        assert "nan" not in text.lower()
        if algo == "nearest" and "only free driver" not in text:
            assert "closer to the pickup" in text or "km from the pickup" in text
    _clean_json(eng.tick(include_metrics=True))


def test_explanations_tell_drivers_with_the_same_first_name_apart(make):
    eng = make("ours")
    a, b = 0, 1
    eng.names[a], eng.names[b] = "Omar B.", "Omar G."
    rows = [{"driver_id": a, "score": 4.0, "value": 5.0, "pay_penalty": 1.0,
             "access_penalty": 0.0, "future": 0.0},
            {"driver_id": b, "score": 2.0, "value": 5.0, "pay_penalty": 3.0,
             "access_penalty": 0.0, "future": 0.0}]
    state, hours = eng._fleet_state(), eng.online_seconds() / 3600.0

    def text():
        return eng._explanation("ours", rows, a, int(eng.node[a]), state, hours, eng.node.copy())

    assert "giving it to Omar G. would widen the pay gap more" in text()
    rows[0].update(pay_penalty=-1.0, score=6.0)            # now the chosen one evens it out
    assert "giving it to Omar B. evens out value per hour the most" in text()
    eng.names[b] = "Ivan P."                               # different first names stay short
    assert "giving it to Omar evens out value per hour the most" in text()


def test_counterfactual_is_null_without_a_shadow_model(rt, tmp_path, tiny_bundle_path):
    import shutil

    from fairfare.engine.live import LiveEngine

    for f in ("ours.npz", "omegas.json"):
        shutil.copy(rt.models_dir / f, tmp_path / f)
    rt2 = A.load_runtime("tiny", bundle_path=tiny_bundle_path, models_dir=tmp_path)
    eng = LiveEngine(rt2, "ours", clock=FakeClock())
    eng.step(3 * 3600.0)
    ids = [e["decision_id"] for e in eng.drain_events() if e["kind"] == "assigned"]
    assert ids and eng.decision(ids[0])["counterfactual"] is None
    with pytest.raises(FileNotFoundError):
        LiveEngine(rt2, "kang", clock=FakeClock())


# ---------------------------------------------------------------- shapes
def test_tick_metrics_session_persona_shapes(make, rt):
    eng = make("ours")
    eng.step(2 * 3600.0)
    tick = _clean_json(eng.tick(include_metrics=True))
    assert set(tick) == TICK_KEYS and tick["type"] == "tick"
    assert set(tick["metrics"]) == METRICS_KEYS
    assert tick["drivers"] and all(len(d) == 7 for d in tick["drivers"])
    for d in tick["drivers"]:
        assert d[3] in (1, 2, 3, 4) and d[6] in (0, 1) and d[5] in (0, 1, 2)
    assert all(len(r) == 7 for r in tick["rides"])
    personas = {d[0] for d in tick["drivers"] if d[6] == 1}
    assert personas <= set(rt.persona_ids)
    assert eng.tick(include_metrics=False)["metrics"] is None
    m = _clean_json(eng.metrics())
    assert m["online"] == len(tick["drivers"]) and m["served"] > 0
    assert all(len(p) == 4 for p in m["scatter"]) and all(len(h) == 4 for h in m["history"])
    assert m["rate_ratio"] is None or m["rate_ratio"] > 0
    assert set(_clean_json(eng.session())) == SESSION_KEYS
    for p in eng.personas():
        p = _clean_json(p)
        assert set(p) == PERSONA_KEYS
        assert set(p["week"]) == WEEK_KEYS and set(p["today"]) == TODAY_KEYS
        assert set(p["fleet"]) == FLEET_KEYS and set(p["car"]) == {"car", "colour", "plate",
                                                                    "rating"}
        assert p["status"] in ("offline", "idle", "offered", "to_pickup", "on_trip")
        assert len(p["recent"]) <= 10 and all(set(r) == RECENT_KEYS for r in p["recent"])
        assert p["persona"] and p["group_name"] in ("full-time", "part-time", "in-between")
        assert p["today"]["hours"] <= p["week"]["hours"] + 1e-6
    ramesh = eng.persona(rt.persona_ids[0])
    from fairfare.sim.people import persona_hours
    assert ramesh["name"].startswith("Ramesh")
    assert ramesh["week"]["scheduled_hours"] == pytest.approx(persona_hours(0))
    assert ramesh["today"]["hours"] > 0 and ramesh["week"]["trips"] >= ramesh["today"]["trips"]
    assert set(_clean_json(eng.persona(0))) == PERSONA_KEYS        # any driver id
    from fairfare.engine.live import NotFound
    with pytest.raises(NotFound):
        eng.persona(eng.n)
    with pytest.raises(NotFound):
        eng.decision(10 ** 9)
    with pytest.raises(NotFound):
        eng.accept_offer(10 ** 9)


def test_metrics_follow_the_research_definitions(make):
    from ltf.metrics.fairness import decompose_variance, gini

    eng = make("ours")
    eng.step(3600.0)
    m = eng.metrics()
    h = eng.online_seconds() / 3600.0
    ok = h >= 2.0
    rho = eng.cum_utility[ok] / h[ok]
    grp = eng.group[ok]
    tot, win, btw = decompose_variance(rho, grp)
    assert m["rate_var"] == pytest.approx(tot, rel=1e-6)
    assert m["rate_within"] == pytest.approx(win, rel=1e-6)
    assert m["rate_between"] == pytest.approx(btw, rel=1e-6)
    assert m["gini_rate"] == pytest.approx(gini(rho), rel=1e-6)
    ft, pt = rho[grp == 0].mean(), rho[grp == 1].mean()
    assert m["rate_ratio"] == pytest.approx(pt / ft, rel=1e-6)
    ever = h > 0
    assert len(m["scatter"]) == int(ever.sum())
    n_hist = len(m["history"])
    eng.step(1800.0)
    assert len(eng.metrics()["history"]) == n_hist + 3      # one point per 10 minutes


def test_big_steps_equal_small_steps(make):
    a, b, c = make("ours"), make("ours"), make("ours")
    a.step(3600.0)
    for _ in range(120):
        b.step(30.0)
    for _ in range(3600):
        c.step(1.0)
    for other in (b, c):
        assert other.t == a.t
        assert np.array_equal(a.cum_utility, other.cum_utility)
        assert np.array_equal(a.earned, other.earned)
        assert np.array_equal(a.busy_slots, other.busy_slots)
        assert np.array_equal(a.online_seconds(), other.online_seconds())
        ma, mo = a.metrics(), other.metrics()
        for key in ("served", "expired", "waiting", "online", "busy"):
            assert ma[key] == mo[key], key
    assert a.metrics()["served"] > b.metrics()["served"] - 1 >= 0


def test_week_end_stops_the_clock(make, rt):
    eng = make(start_t=(rt.timeline.n_slots - 12) * 300)
    eng.play()
    eng.step(7200.0)
    assert eng.t == rt.timeline.n_slots * 300 and eng.running is False


# ---------------------------------------------------------------- stories
@pytest.mark.parametrize("name", ["ramesh-or-suresh", "rush-hour", "mohan-waiting"])
def test_stories_return_two_decisions(make, rt, name):
    eng = make("ours")
    story = _clean_json(eng.story(name))
    assert set(story) == STORY_KEYS and story["name"] == name
    assert set(story["decisions"]) == {"kang", "ours"}
    for algo, d in story["decisions"].items():
        assert set(d) == DECISION_KEYS and d["algorithm"] == algo
        assert d["ride_id"] == story["ride_id"]
        assert eng.decision(d["id"])["id"] == d["id"]
    assert isinstance(story["ride_id"], int)
    assert eng.ride(story["ride_id"])["manual"] is True
    assert story["drivers"] and all(set(x) == STORY_DRIVER_KEYS for x in story["drivers"])
    assert set(story["rider"]) == {"pickup", "dropoff"}
    assert len(story["center"]) == 2 and story["title"] and story["text"].endswith(".")
    names = [x["name"] for x in story["drivers"]]
    if name == "ramesh-or-suresh":
        assert any(n.startswith("Ramesh") for n in names)
        assert any(n.startswith("Suresh") for n in names)
        assert "Ramesh" in story["text"] and "Suresh" in story["text"]
    if name == "mohan-waiting":
        assert any(n.startswith("Mohan") for n in names) and "Mohan" in story["text"]
        # at the very start his shift has just begun: no "waiting 0 minutes"
        assert "has just started a shift" in story["text"]
        assert "waiting 0 minutes" not in story["text"]
    if name == "rush-hour":
        s = eng.session()
        assert s["traffic"] == 1.6 and s["surge"] == 1.5
    for x in story["drivers"]:
        if x["hours"] > 0:
            assert x["rate"] == pytest.approx(x["earnings"] / x["hours"], rel=1e-2, abs=0.01)
    from fairfare.engine.live import NotFound
    with pytest.raises(NotFound):
        eng.story("no-such-story")


def test_mohan_story_says_how_long_he_has_waited(make, rt):
    eng = make("ours")
    eng.set_surge(0.0)                        # no background rides: Mohan stays idle
    mohan = rt.persona_ids[2]
    eng.step(20 * 60.0)
    assert eng.persona(mohan)["status"] == "idle"
    story = eng.story("mohan-waiting")
    assert "Mohan has been waiting 20 minutes for a ride in" in story["text"]


def test_story_without_models_says_so(rt, tmp_path, tiny_bundle_path):
    import shutil

    from fairfare.engine.live import LiveEngine

    shutil.copy(rt.models_dir / "omegas.json", tmp_path / "omegas.json")
    rt2 = A.load_runtime("tiny", bundle_path=tiny_bundle_path, models_dir=tmp_path)
    eng = LiveEngine(rt2, "greedy", clock=FakeClock())
    story = eng.story("ramesh-or-suresh")
    assert set(story["decisions"]) == {"kang", "ours"}
    assert "not trained" in story["text"]
    assert math.isfinite(story["decisions"]["ours"]["candidates"][0]["score"])


# ---------------------------------------------------------------- one fleet, no switches
# User test 3: no "Demo focus" and no "Never leave a rider waiting" switch. A
# rider-tab ride competes with the whole fleet like any other ride, and the app's
# service guarantee is always on, the same for every rule.
def _quiet(make, rt, algo="nearest"):
    eng = make(algo)
    eng.set_surge(0.0)                       # no background rides to compete with
    ramesh = rt.persona_ids[0]
    _wait_idle(eng, ramesh)
    eng.step(5.0)
    return eng, ramesh


def _decision_of(eng, rid):
    r = eng.ride(rid)
    assert r["decision_id"] is not None, r
    return r, eng.decision(r["decision_id"])


def test_there_are_no_demo_switches(make):
    eng = make()
    for name in ("set_spotlight", "set_guarantee", "spotlight", "guarantee", "_focus_ids",
                 "spotlight_fallback_s", "_focus_reach"):
        assert not hasattr(eng, name), name
    assert not {"spotlight", "guarantee", "focus_ids"} & set(eng.session())


def test_session_suggests_a_known_pickup(make, rt):
    sp = make().session()["suggested_pickup"]
    assert set(sp) == LATLON_KEYS
    assert sp["name"] in {pl["name"] for pl in rt.bundle.places}


def test_rider_rides_compete_with_the_whole_fleet(make, rt):
    eng, ramesh = _quiet(make, rt)
    fleet = [v for v in range(eng.n) if v not in rt.persona_ids and eng.status[v] == 1]
    assert fleet, "the tiny city needs an idle fleet driver at the demo start"
    o = int(eng.node[fleet[0]])                       # pickup right next to a fleet driver
    rid = eng.request_ride(_place_in(rt, o), _place_in(rt, _far_zone(rt, o)))["id"]
    nodes = eng.node.copy()
    idle = [v for v in range(eng.n) if eng.status[v] == 1]
    eng.step(25.0)
    r, dec = _decision_of(eng, rid)
    nearest_km = min(float(rt.scenario.graph.dist[nodes[v], o]) for v in idle)
    chosen = dec["chosen_driver_id"]
    assert float(rt.scenario.graph.dist[nodes[chosen], o]) == pytest.approx(nearest_km)
    assert any(c["driver_id"] not in rt.persona_ids for c in dec["candidates"])
    assert "spotlight" not in dec and "searching_among" not in r


def test_suggested_pickup_is_reachable_by_the_most_demo_drivers(make, rt):
    eng = make()
    dist = rt.scenario.graph.dist
    online = [v for v in rt.persona_ids if eng.status[v] != 0]

    def reach(pl):
        z = eng.zones.zone_of(pl["lat"], pl["lon"])
        return sum(float(dist[int(eng.node[v]), z]) <= eng.max_pickup_km for v in online)

    best = max(reach(pl) for pl in rt.bundle.places)
    sp = eng.session()["suggested_pickup"]
    pl = next(p for p in rt.bundle.places if p["name"] == sp["name"])
    assert reach(pl) == best


def test_suggested_pickup_sits_next_to_a_driver_open_in_a_driver_tab(make, rt):
    from fairfare.engine import geometry as geo

    eng, ramesh = _quiet(make, rt)
    fleet = [v for v in range(eng.n) if v not in rt.persona_ids and eng.status[v] == 1]
    v = fleet[0]
    before = eng.session()["suggested_pickup"]        # near the demo drivers
    eng.set_manual(v, True)                           # someone opened /driver?id=v
    here = eng._position(v)[:2]
    dist = rt.scenario.graph.dist

    def ok(pl):
        z = eng.zones.zone_of(pl["lat"], pl["lon"])
        return float(dist[int(eng.node[v]), z]) <= eng.max_pickup_km

    sp = eng.session()["suggested_pickup"]
    pl = next(p for p in rt.bundle.places if p["name"] == sp["name"])
    assert ok(pl)
    km = geo.distance_km((pl["lat"], pl["lon"]), here)
    assert all(km <= geo.distance_km((q["lat"], q["lon"]), here) + 1e-9
               for q in rt.bundle.places if ok(q))
    eng.set_manual(v, False)                          # tab closed: back to the personas
    assert eng.session()["suggested_pickup"] == before


def test_an_offer_reaches_the_driver_tab_when_the_rule_picks_that_driver(make, rt):
    eng, ramesh = _quiet(make, rt)
    _only_online(eng, [ramesh])                       # Ramesh is the only free driver
    eng.set_manual(ramesh, True)
    o = int(eng.node[ramesh])
    rid = eng.request_ride(_place_in(rt, o), _place_in(rt, _far_zone(rt, o)))["id"]
    eng.step(25.0)
    p = eng.persona(ramesh)
    assert p["status"] == "offered" and p["offer"]["ride_id"] == rid
    assert eng.ride(rid)["status"] == "offered"


def test_a_ride_must_go_somewhere(make, rt):
    from fairfare.engine.live import BadRequest

    eng = make()
    here = _place_in(rt, 0)
    with pytest.raises(BadRequest):
        eng.request_ride(here, dict(here))
    with pytest.raises(BadRequest):
        eng.quote(here, dict(here))


def test_demo_drivers_start_their_shift_idle_at_home_and_close_together(make, rt):
    eng = make("ours")
    eng.step(0.0)                                       # the start slot is processed
    dist = rt.scenario.graph.dist
    for v in rt.persona_ids:
        p = eng.persona(v)
        assert p["status"] == "idle", p["status"]
        assert int(eng.node[v]) == int(rt.scenario.drivers.home_node[v])
    sp = eng.session()["suggested_pickup"]
    z = eng.zones.zone_of(sp["lat"], sp["lon"])
    for v in rt.persona_ids:
        assert float(dist[int(eng.node[v]), z]) <= eng.max_pickup_km


def test_rate_ratio_waits_for_enough_drivers_in_each_group(make, rt):
    """Early in the week a ratio from one or two drivers would swing wildly."""
    eng = make("greedy_eff", start_t=0.0, warm_start=False)
    eng.step(3 * 3600)
    hours = eng.online_seconds() / 3600.0
    trusted = hours >= eng.min_hours_rate
    n_ft = int((trusted & (eng.group == 0)).sum())
    n_pt = int((trusted & (eng.group == 1)).sum())
    m = eng.metrics()
    if min(n_ft, n_pt) < eng.min_group_for_ratio:
        assert m["rate_ratio"] is None and m["rate_between"] is None
    for t, ratio, between, total in m["history"]:
        assert ratio is None or 0.05 < ratio < 20


def test_offer_shows_trip_value_minus_the_empty_drive(make, rt):
    eng, ramesh, rid = _manual_setup(make, rt)
    offer = eng.persona(ramesh)["offer"]
    assert {"trip_value", "deadhead_cost"} <= set(offer)
    assert offer["dispatch_value"] == pytest.approx(
        offer["trip_value"] - offer["deadhead_cost"], abs=0.02)
    assert offer["trip_value"] > 0 and offer["deadhead_cost"] >= 0


def test_forced_pick_prefers_a_paying_trip(make, rt, monkeypatch):
    eng, ramesh = _quiet(make, rt, algo="ours")
    real = R.explain

    def gloomy(policy, ctx, row):
        rows = real(policy, ctx, row)
        for k, r in enumerate(rows):
            r["score"] = -10.0 - k
        return rows

    monkeypatch.setattr(R, "explain", gloomy)
    monkeypatch.setattr(type(eng.policy), "assign",
                        lambda self, ctx, *a, **kw: np.empty((0, 2), np.int64))
    o = int(eng.node[ramesh])
    rid = eng.request_ride(_place_in(rt, o), _place_in(rt, _far_zone(rt, o)))["id"]
    eng.step(25.0)
    r, dec = _decision_of(eng, rid)
    ranked = sorted(dec["candidates"], key=lambda c: c["score"], reverse=True)
    paying = [c for c in ranked if c["value"] > 0]
    assert dec["chosen_driver_id"] == (paying or ranked)[0]["driver_id"]


# ---------------------------------------------------------------- pay (user test 2)
# "You earn -$0.61" was the thesis's dispatch score (trip value minus the empty
# drive, both at the same per-km rate), not pay. Drivers are paid a share of the
# rider's fare; the score stays the dispatcher's internal number.
def test_offer_pay_is_the_driver_share_of_the_fare(make, rt):
    eng, ramesh, rid = _manual_setup(make, rt)
    offer = eng.persona(ramesh)["offer"]
    share = eng.driver_share
    assert 0 < share < 1
    assert offer["earn"] == pytest.approx(share * offer["fare"], abs=0.011)
    assert offer["earn"] > 0 and offer["driver_share"] == share
    assert offer["dispatch_value"] == pytest.approx(
        offer["trip_value"] - offer["deadhead_cost"], abs=0.02)


def test_pay_is_credited_at_drop_off(make, rt):
    eng = make()
    eng.set_surge(0.0)
    eng.step(5.0)
    o = int(eng.node[_idle_driver(eng)])
    rid = eng.request_ride(_place_in(rt, o), _place_in(rt, _far_zone(rt, o)))["id"]
    eng.step(25.0)
    v = eng.ride(rid)["driver"]["id"]
    before = eng.earned[v]
    r = _wait_for(eng, rid, "completed")
    pay = eng.driver_share * r["fare"]
    assert eng.earned[v] == pytest.approx(before + pay, abs=0.011)
    assert eng.persona(v)["recent"][-1]["earn"] == pytest.approx(pay, abs=0.011)
    assert all(x["earn"] > 0 for x in eng.persona(v)["recent"])


def test_warm_start_pay_is_never_negative_and_follows_the_fares(make, rt):
    eng = make("ours")
    assert (eng.earned >= 0).all() and eng.earned.sum() > 0
    rides = eng.drivers()
    assert all(d["pay_week"] >= 0 for d in rides)


def test_metrics_report_pay_and_value_ratios(make):
    eng = make("greedy_eff")
    eng.step(3600.0)
    m = eng.metrics()
    for k in ("pay_ratio", "pay_ft", "pay_pt"):
        assert k in m
    if m["pay_ft"] is not None:
        assert m["pay_ft"] > 0


# ---------------------------------------------------------------- service guarantee
def _refuse_everything(monkeypatch, eng):
    """The rule takes 'no action' on every pairing (the research MDP's no-op)."""
    monkeypatch.setattr(type(eng.policy), "assign",
                        lambda self, ctx, *a, **kw: np.empty((0, 2), np.int64))


def test_a_rider_ride_is_never_left_waiting_with_a_free_driver_in_reach(make, rt, monkeypatch):
    eng = make("ours")
    eng.set_surge(0.0)
    _refuse_everything(monkeypatch, eng)
    eng.step(5.0)
    o = int(eng.node[_idle_driver(eng)])
    rid = eng.request_ride(_place_in(rt, o), _place_in(rt, _far_zone(rt, o)))["id"]
    eng.step(25.0)
    r, dec = _decision_of(eng, rid)
    assert r["status"] in ("arriving", "offered")
    assert "never left waiting" in dec["explanation"]
    assert "FairFare would normally let the ride wait" in dec["explanation"]   # brand capitals
    cf = dec["counterfactual"]                 # the old rule follows the same service rule
    assert cf is not None and cf["chosen_driver_id"] is not None


def test_a_background_ride_is_served_at_its_last_round_before_it_runs_out(make, rt,
                                                                          monkeypatch):
    eng = make("ours")
    _refuse_everything(monkeypatch, eng)
    eng.step(3 * 3600.0)                       # the tiny city gets a few rides an hour
    served = [d for d in eng._decisions.values()]
    assert served, "a waiting background ride should have been served"
    for d in served:
        ride = eng._find_ride(d["ride_id"])
        # the last dispatch round before the 2-minute expiry, never earlier
        assert ride.expires_at - eng.dispatch_interval_s < d["t"] <= ride.expires_at + 1e-9
        assert d["t"] - ride.requested_at <= eng.patience_s + 1e-9
        assert "before its 2 minutes run out" in d["explanation"]


def test_the_pickup_reach_never_grows_and_an_unreachable_ride_expires_in_two_minutes(make, rt):
    eng = make("nearest")
    eng.set_surge(0.0)
    v = _idle_driver(eng)
    o = int(eng.node[v])
    eng.max_pickup_km = 0.6 * float(rt.scenario.graph.intra[o])    # even the same zone is too far
    rid = eng.request_ride(_place_in(rt, o), _place_in(rt, _far_zone(rt, o)))["id"]
    eng.step(119.0)
    assert eng.ride(rid)["status"] == "searching"
    eng.step(1.0)
    r = eng.ride(rid)
    assert r["status"] == "expired" and r["driver"] is None and r["decision_id"] is None
    assert not hasattr(eng, "radius_growth_per_min") and not hasattr(eng, "radius_max_factor")


def _waiting_next_to_a_free_driver(eng) -> list[int]:
    """Searching rides that a free driver (not one who declined them) could reach."""
    free = np.flatnonzero(eng._free_mask())
    out = []
    for ride in eng._waiting.values():
        if ride.status != "searching":
            continue
        ok = [v for v in free if v not in ride.declined
              and eng.graph.dist[int(eng.node[v]), ride.o] <= eng.max_pickup_km]
        if ok:
            out.append(ride.id)
    return out


def _rounds(eng, n: int):
    """Step to the next dispatch boundary, then n rounds; yields after each round."""
    dt = float(eng.dispatch_interval_s)
    eng.step(math.ceil(eng.t / dt - 1e-9) * dt - eng.t)
    for _ in range(n):
        eng.step(dt)
        yield


def test_fairfare_riders_never_leaves_a_ride_waiting_next_to_a_free_driver(make, rt):
    eng = make("ours_riders")
    eng.set_surge(3.0)
    left = [len(_waiting_next_to_a_free_driver(eng)) for _ in _rounds(eng, 4 * 120)]
    assert len(left) == 480 and sum(left) == 0          # four hours, round by round
    decs = list(eng._decisions.values())
    assert len(decs) > 20
    assert not any("would normally let the ride wait" in d["explanation"] for d in decs)
    # FairFare without the rider term, in the same city, does leave rides next to free
    # drivers between the rounds where the service guarantee steps in
    old = make("ours")
    old.set_surge(3.0)
    assert sum(len(_waiting_next_to_a_free_driver(old)) for _ in _rounds(old, 4 * 120)) > 0


def test_fairfare_riders_sends_the_least_costly_driver_when_every_score_is_below_zero(
        make, rt, monkeypatch):
    eng = make("ours_riders")
    eng.set_surge(0.0)
    eng.step(5.0)
    o = int(eng.node[_idle_driver(eng)])
    # a rider term so negative that every pairing scores below zero
    monkeypatch.setattr(eng.policy, "rider_bonus",
                        lambda ctx: np.full(len(ctx.req_o), -1e6), raising=False)
    rid = eng.request_ride(_place_in(rt, o), _place_in(rt, _far_zone(rt, o)))["id"]
    eng.step(25.0)
    r, dec = _decision_of(eng, rid)
    assert r["status"] in ("arriving", "offered")
    assert all(c["score"] < 0 for c in dec["candidates"])
    assert dec["explanation"].startswith(
        "Every pairing for this ride scored at or below zero, but FairFare + riders never "
        "leaves a rider waiting next to a free driver, so it goes ahead. ")
    assert "would normally let the ride wait" not in dec["explanation"]   # no guarantee needed
    chosen = next(c for c in dec["candidates"] if c["chosen"])
    assert chosen["score"] == max(c["score"] for c in dec["candidates"])   # the least costly


def test_the_rider_term_sees_how_much_of_the_two_minutes_each_ride_has_waited(make, rt):
    eng = make("ours_riders")
    eng.set_surge(0.0)
    eng.step(5.0)
    o = int(eng.node[_idle_driver(eng)])
    a = eng.request_ride(_place_in(rt, o), _place_in(rt, _far_zone(rt, o)))["id"]
    eng.step(60.0)
    b = eng.request_ride(_place_in(rt, o), _place_in(rt, _far_zone(rt, o)))["id"]
    rows = [eng._rides[a], eng._rides[b]]
    ctx, _, _ = eng._context(rows, np.flatnonzero(eng._free_mask()), eng._profile_now())
    want = [(eng.t - r.requested_at) / eng.patience_s for r in rows]
    assert np.allclose(ctx.req_wait_frac, np.clip(want, 0.0, 1.0))
    bonus = eng.policy.rider_bonus(ctx)
    assert bonus[0] > bonus[1] > 0


# ---------------------------------------------------------------- every driver
DRIVER_SUMMARY_KEYS = {"id", "name", "group", "group_name", "status", "online", "manual",
                       "persona", "zone", "hours_week", "pay_week", "pay_rate", "trips",
                       "car", "rating"}


def test_every_driver_can_be_listed_and_driven(make, rt):
    eng = make()
    rows = eng.drivers()
    assert len(rows) == eng.n and [r["id"] for r in rows] == list(range(eng.n))
    for r in rows:
        assert set(r) == DRIVER_SUMMARY_KEYS
    assert sum(r["persona"] for r in rows) == len(rt.persona_ids)
    v = next(r["id"] for r in rows if not r["persona"])
    assert set(_clean_json(eng.persona(v))) == PERSONA_KEYS


# ---------------------------------------------------------------- suggestions
def test_suggestions_are_the_busiest_destinations_from_here_at_this_hour(make, rt):
    eng = make()
    o = 0
    out = eng.suggestions(*_place_point(rt, o), limit=3)
    assert 1 <= len(out) <= 3
    rates = [s["rides_per_hour"] for s in out]
    assert rates == sorted(rates, reverse=True) and rates[0] > 0
    for s in out:
        assert {"name", "lat", "lon", "kind", "zone", "rides_per_hour"} <= set(s)


def _place_point(rt, zone):
    row = rt.bundle.nodes.iloc[zone]
    return float(row.lat), float(row.lon)


# ---------------------------------------------------------------- service area
def test_drop_offs_a_little_outside_the_area_are_priced_to_the_point(make, rt):
    from fairfare.engine import geometry as geo

    eng = make()
    o = int(eng.node[_idle_driver(eng)])
    pk = _place_in(rt, o)
    lat0, lon0 = _place_point(rt, o)
    north = max(float(x) for x in rt.bundle.nodes.lat)
    far = {"lat": north + 0.06, "lon": lon0, "name": "Outside town"}   # about 6 km out
    q = eng.quote(pk, far)
    z = eng.zones.zone_of(far["lat"], far["lon"])
    inside_km = float(rt.scenario.graph.dist[o, z]) if z != o else 0.0
    extra = geo.distance_km(eng.zones.centroid(z), (far["lat"], far["lon"]))
    assert q["distance_km"] > inside_km + extra
    assert q["dropoff_outside_km"] == pytest.approx(extra, abs=0.05)
    with pytest.raises(Exception):
        eng.request_ride({"lat": north + 3.0, "lon": lon0, "name": "Too far"}, pk)
