"""API - FastAPI REST + WebSocket on the tiny city (CONTRACTS 7)."""
from __future__ import annotations

import csv
import importlib.util
import json
import shutil
import warnings
from datetime import datetime, timezone

import numpy as np
import pytest

with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    from fastapi.testclient import TestClient

from test_live import (CANDIDATE_KEYS, COUNTER_KEYS, DECISION_KEYS, EVENT_KEYS,
                       METRICS_KEYS, OFFER_KEYS, PERSONA_KEYS, QUOTE_KEYS, RIDE_KEYS,
                       SESSION_KEYS, STORY_KEYS, TICK_KEYS)

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

CITY_KEYS = {"id", "name", "country", "kind", "description", "currency", "center", "zoom",
             "n_nodes", "n_drivers", "limitations", "source", "source_url", "trained"}
GEO_KEYS = {"city", "zones", "nodes", "places", "center", "zoom", "bbox"}
ALGO_KEYS = {"id", "name", "family", "short", "gaps", "model", "trained", "available",
             "fair_means", "matching"}
COMPARE_KEYS = {"city", "currency", "a", "b", "a_name", "b_name", "hours", "frames",
                "scatter", "summary"}
RESULTS_KEYS = {"city", "currency", "created", "rows", "notes", "research_reference"}
ROW_KEYS = {"algorithm", "name", "family", "total_value", "rate_ratio", "rate_between",
            "rate_var", "gini_rate", "util_var", "util_adj_var", "idle", "service_rate",
            "served", "rate_ft", "rate_pt", "pay_ratio", "pay_ft", "pay_pt", "pay_total"}


# The live session starts at the city's local time; the tiny city is in UTC and the
# tests pin "now" to a Friday at 18:00 (the evening the old fixed demo started at).
FRIDAY = datetime(2026, 11, 20, 18, 0, tzinfo=timezone.utc)
NOW = {"t": FRIDAY}


def _now():
    return NOW["t"]


# ---------------------------------------------------------------- fixtures
@pytest.fixture(scope="module")
def models(tmp_path_factory, tiny_bundle_path):
    from fairfare import training
    out = tmp_path_factory.mktemp("api_models")
    training.train_city(bundle_path=tiny_bundle_path, models_dir=out, episodes=2)
    return out


@pytest.fixture(scope="module")
def dist(tmp_path_factory):
    d = tmp_path_factory.mktemp("dist")
    (d / "assets").mkdir()
    (d / "index.html").write_text("<!doctype html><title>FairFare test</title><div id=root>")
    (d / "assets" / "app.js").write_text("console.log('fairfare');")
    return d


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    return tmp_path_factory.mktemp("results")


@pytest.fixture(scope="module")
def app(tiny_bundle_path, models, dist, results, tmp_path_factory):
    from fairfare.api.app import create_app

    bare = tmp_path_factory.mktemp("bare_models")
    shutil.copy(models / "omegas.json", bare / "omegas.json")
    cities = {"tiny": {"bundle_path": tiny_bundle_path, "models_dir": models},
              "bare": {"bundle_path": tiny_bundle_path, "models_dir": bare}}
    return create_app(cities=cities, results_dir=results, start_engine=False,
                      default_city="tiny", frontend_dist=dist, now=_now)


@pytest.fixture(scope="module")
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def fresh(client):
    """A freshly reset session (FairFare on the tiny city)."""
    r = client.post("/api/session", json={"city": "tiny", "algorithm": "greedy_eff",
                                          "speed": 10})
    assert r.status_code == 200, r.text
    return client


def _engine(app):
    return app.state.fairfare.engine


def _detail(r) -> str:
    body = r.json()
    assert set(body) == {"detail"} and isinstance(body["detail"], str) and body["detail"]
    return body["detail"]


def _point(eng, zone: int, name: str | None = None) -> dict:
    lat, lon = eng.zones.centroid(zone)
    return {"lat": lat, "lon": lon, **({"name": name} if name else {})}


def _idle_zone(eng) -> int:
    eng.step(5.0)
    for v in list(eng.persona_ids) + list(range(eng.n)):
        if eng.persona(v)["status"] == "idle":
            return int(eng.node[v])
    raise AssertionError("no idle driver")


def _far(eng, zone: int) -> int:
    d = eng.graph.dist[zone].copy()
    d[zone] = -1
    return int(np.argmax(d))


def _receive_until(ws, kind: str, limit: int = 50, where=None) -> dict:
    for _ in range(limit):
        msg = ws.receive_json()
        if msg["type"] == kind and (where is None or where(msg)):
            return msg
    raise AssertionError(f"no {kind} message")


# ---------------------------------------------------------------- basics
def test_health_and_cities(client):
    assert client.get("/api/health").json() == {"ok": True, "app": "FairFare"}
    cities = client.get("/api/cities").json()
    assert [c["id"] for c in cities] == ["tiny", "bare"]
    for c in cities:
        assert set(c) == CITY_KEYS
    tiny = {c["id"]: c for c in cities}["tiny"]
    assert tiny["trained"] is True and tiny["n_nodes"] == 6 and tiny["n_drivers"] == 12
    assert tiny["center"] == pytest.approx([10.009, 20.0183], abs=1e-3)
    assert {c["id"]: c for c in cities}["bare"]["trained"] is False


def test_city_geo(client):
    g = client.get("/api/city/tiny/geo").json()
    assert set(g) == GEO_KEYS and g["city"] == "tiny"
    assert g["zones"]["type"] == "FeatureCollection" and len(g["zones"]["features"]) == 6
    ring = g["zones"]["features"][0]["geometry"]["coordinates"][0]
    assert all(len(str(x).split(".")[-1]) <= 5 for pt in ring for x in pt)
    assert len(g["nodes"]) == 6 and set(g["nodes"][0]) == {"node_id", "name", "lat", "lon"}
    assert len(g["places"]) >= 10
    assert set(g["places"][0]) == {"name", "lat", "lon", "node_id", "kind"}
    r = client.get("/api/city/atlantis/geo")
    assert r.status_code == 404 and "atlantis" in _detail(r)


def test_algorithms(client):
    algos = client.get("/api/algorithms?city=tiny").json()
    assert all(set(a) == ALGO_KEYS for a in algos)
    assert len(algos) == 10
    by = {a["id"]: a for a in algos}
    assert by["ours"]["trained"] is True and by["kang"]["trained"] is True
    assert by["ours_riders"]["trained"] is True and by["ours_riders"]["model"] is None
    bare = {a["id"]: a for a in client.get("/api/algorithms?city=bare").json()}
    assert bare["ours"]["trained"] is False and bare["greedy"]["trained"] is True
    assert bare["ours_riders"]["trained"] is False
    assert client.get("/api/algorithms").status_code == 200
    assert client.get("/api/algorithms?city=atlantis").status_code == 404


# ---------------------------------------------------------------- session
def test_session_builds_lazily_and_resets(client, app):
    s = client.get("/api/session").json()
    assert set(s) == SESSION_KEYS and s["loading"] is False and s["city"] == "tiny"
    r = client.post("/api/session", json={"algorithm": "greedy", "speed": 20})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["algorithm"] == "greedy" and s["speed"] == 20 and s["t"] == s["demo_start_t"]
    old = _engine(app)
    old.step(600.0)
    s2 = client.post("/api/session", json={}).json()
    assert _engine(app) is not old and s2["t"] == s2["demo_start_t"]
    assert s2["algorithm"] == "greedy"                   # kept when not given
    for body, code in (({"city": "atlantis"}, 404), ({"algorithm": "nope"}, 400),
                       ({"speed": -3}, 400), ({"speed": "fast"}, 400)):
        r = client.post("/api/session", json=body)
        assert r.status_code == code, body
        _detail(r)
    r = client.post("/api/session", content=b"not json",
                    headers={"content-type": "application/json"})
    assert r.status_code == 400 and _detail(r)


def test_missing_model_is_a_conflict_and_keeps_the_session(client, app):
    client.post("/api/session", json={"city": "tiny", "algorithm": "ours"})
    eng = _engine(app)
    r = client.post("/api/session", json={"city": "bare", "algorithm": "ours"})
    assert r.status_code == 409 and "train" in _detail(r)
    assert _engine(app) is eng and client.get("/api/session").json()["city"] == "tiny"
    r = client.post("/api/session", json={"city": "bare", "algorithm": "ours_riders"})
    assert r.status_code == 409 and "rider term" in _detail(r)
    s = client.post("/api/session", json={"city": "bare"}).json()
    assert s["city"] == "bare" and s["algorithm"] == "greedy"     # untrained city default
    s = client.post("/api/session", json={"city": "tiny"}).json()   # the app's default rule
    assert s["algorithm"] == "ours_riders" and s["algorithm_name"].startswith("FairFare + riders")


def test_every_control_action(fresh, app):
    c = fresh
    post = lambda action, value=None: c.post(  # noqa: E731
        "/api/session/control",
        json={"action": action} if value is None else {"action": action, "value": value})
    assert post("play").json()["running"] is True
    assert post("pause").json()["running"] is False
    assert post("speed", 30).json()["speed"] == 30
    s = post("algorithm", "ours").json()
    assert s["algorithm"] == "ours" and s["algorithm_name"].startswith("FairFare")
    assert post("traffic", 1.3).json()["traffic"] == 1.3
    assert post("surge", 1.2).json()["surge"] == 1.2
    for action, value, code in (("rewind", None, 400), ("speed", 0, 400),
                                ("traffic", "heavy", 400), ("algorithm", "nope", 400),
                                ("surge", 99, 400), ("spotlight", True, 400),
                                ("guarantee", False, 400)):
        r = post(action, value)
        assert r.status_code == code, (action, value)
        _detail(r)
    assert _engine(app).surge == 1.2


# ---------------------------------------------------------------- riders
def test_quote_ride_and_completion(fresh, app):
    eng = _engine(app)
    eng.set_surge(0.0)
    o = _idle_zone(eng)
    d = _far(eng, o)
    body = {"pickup": _point(eng, o, "Home"), "dropoff": _point(eng, d)}
    q = fresh.post("/api/quote", json=body)
    assert q.status_code == 200 and set(q.json()) == QUOTE_KEYS
    assert q.json()["pickup"]["name"] == "Home" and q.json()["dropoff_zone"] == eng.zone_names[d]
    r = fresh.post("/api/rides", json={**body, "rider_name": "Asha"})
    assert r.status_code == 200
    ride = r.json()
    assert set(ride) == RIDE_KEYS and ride["status"] == "searching"
    assert ride["rider_name"] == "Asha" and ride["fare"] == q.json()["fare"]
    rid = ride["id"]
    statuses = []
    for _ in range(400):
        eng.step(15.0)
        st = fresh.get(f"/api/rides/{rid}").json()["status"]
        if not statuses or statuses[-1] != st:
            statuses.append(st)
        if st == "completed":
            break
    assert statuses == ["searching", "arriving", "on_trip", "completed"]
    done = fresh.get(f"/api/rides/{rid}").json()
    assert done["driver"] is not None and done["dropped_at"] > done["picked_at"]
    dec = fresh.get(f"/api/decisions/{done['decision_id']}").json()
    assert set(dec) == DECISION_KEYS and dec["ride_id"] == rid
    assert all(set(x) == CANDIDATE_KEYS for x in dec["candidates"])
    assert dec["counterfactual"] is None or set(dec["counterfactual"]) == COUNTER_KEYS
    assert fresh.get("/api/decisions/999999").status_code == 404
    for bad in ({"pickup": {"lat": "x"}, "dropoff": body["dropoff"]}, {"pickup": body["pickup"]},
                {}):
        r = fresh.post("/api/rides", json=bad)
        assert r.status_code == 400, bad
        _detail(r)


def test_cancel_and_unknown_rides(fresh, app):
    eng = _engine(app)
    eng.set_surge(0.0)
    o = _idle_zone(eng)
    rid = fresh.post("/api/rides", json={"pickup": _point(eng, o),
                                         "dropoff": _point(eng, _far(eng, o))}).json()["id"]
    r = fresh.post(f"/api/rides/{rid}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    r = fresh.post(f"/api/rides/{rid}/cancel")
    assert r.status_code == 409 and _detail(r)
    for path in ("/api/rides/123456789", "/api/rides/abc"):
        r = fresh.get(path)
        assert r.status_code in (400, 404) and _detail(r)


# ---------------------------------------------------------------- drivers
def test_drivers_and_online_switch(fresh, app):
    eng = _engine(app)
    ps = fresh.get("/api/drivers/personas").json()
    assert [p["id"] for p in ps] == eng.persona_ids
    assert all(set(p) == PERSONA_KEYS for p in ps)
    assert set(fresh.get("/api/drivers/0").json()) == PERSONA_KEYS
    r = fresh.get(f"/api/drivers/{eng.n}")
    assert r.status_code == 404 and _detail(r)
    eng.step(5.0)
    idle = [v for v in range(eng.n) if eng.persona(v)["status"] == "idle"][0]
    p = fresh.post(f"/api/drivers/{idle}/online", json={"online": False}).json()
    assert p["status"] == "offline" and p["online"] is False
    p = fresh.post(f"/api/drivers/{idle}/online", json={"online": True}).json()
    assert p["status"] == "idle"
    r = fresh.post(f"/api/drivers/{idle}/online", json={"online": "maybe"})
    assert r.status_code == 400 and _detail(r)


def _offer_for_ramesh(client, eng) -> tuple[int, int, dict]:
    eng.set_surge(0.0)
    ramesh = eng.persona_ids[0]
    for v in range(eng.n):
        if v != ramesh:
            eng.set_online(v, False)
    eng.set_manual(ramesh, True)
    for _ in range(600):
        if eng.persona(ramesh)["status"] == "idle":
            break
        eng.step(30.0)
    eng.step(5.0)
    o = int(eng.node[ramesh])
    rid = client.post("/api/rides", json={"pickup": _point(eng, o),
                                          "dropoff": _point(eng, _far(eng, o))}).json()["id"]
    eng.step(25.0)
    offer = client.get(f"/api/drivers/{ramesh}").json()["offer"]
    assert offer is not None and set(offer) == OFFER_KEYS and offer["ride_id"] == rid
    return ramesh, rid, offer


def test_offer_accept_over_rest(fresh, app):
    eng = _engine(app)
    ramesh, rid, offer = _offer_for_ramesh(fresh, eng)
    assert fresh.get(f"/api/rides/{rid}").json()["status"] == "offered"
    p = fresh.post(f"/api/offers/{offer['id']}/accept").json()
    assert p["status"] == "to_pickup" and p["ride"]["id"] == rid
    r = fresh.post(f"/api/offers/{offer['id']}/accept")
    assert r.status_code == 409 and _detail(r)
    assert fresh.post("/api/offers/424242/decline").status_code == 404


def test_offer_decline_over_rest(fresh, app):
    eng = _engine(app)
    ramesh, rid, offer = _offer_for_ramesh(fresh, eng)
    p = fresh.post(f"/api/offers/{offer['id']}/decline").json()
    assert p["status"] == "idle" and p["offer"] is None
    assert fresh.get(f"/api/rides/{rid}").json()["status"] == "searching"


# ---------------------------------------------------------------- stories
def test_scenario_story(fresh):
    r = fresh.post("/api/scenario/ramesh-or-suresh")
    assert r.status_code == 200, r.text
    story = r.json()
    assert set(story) == STORY_KEYS and set(story["decisions"]) == {"kang", "ours"}
    assert fresh.get(f"/api/rides/{story['ride_id']}").status_code == 200
    s = fresh.post("/api/scenario/rush-hour").json()
    assert s["name"] == "rush-hour" and fresh.get("/api/session").json()["traffic"] == 1.6
    r = fresh.post("/api/scenario/moon-landing")
    assert r.status_code == 404 and _detail(r)


# ---------------------------------------------------------------- offline results
def _frames(algo: str, name: str, ratio: float) -> dict:
    row = {k: 1.0 for k in ROW_KEYS}
    row.update({"algorithm": algo, "name": name, "family": "paper", "served": 10})
    return {"algorithm": algo, "name": name, "hours": 168,
            "frames": [{"h": h, "rate_ratio": ratio, "rate_between": 0.1 * h,
                        "value": 10.0 * h, "served": h} for h in range(169)],
            "scatter": [[[1.0, 2.0, 0], [3.0, 4.0, 1]] for _ in range(29)], "row": row}


def test_compare_and_results_404_then_200(client, results):
    r = client.get("/api/compare/tiny?a=kang&b=ours")
    assert r.status_code == 404 and _detail(r)
    r = client.get("/api/results/tiny")
    assert r.status_code == 404 and _detail(r)
    d = results / "tiny"
    d.mkdir(exist_ok=True)
    (d / "frames_kang.json").write_text(json.dumps(_frames("kang", "Old rule", 1.5)))
    (d / "frames_ours.json").write_text(json.dumps(_frames("ours", "FairFare", 1.0)))
    c = client.get("/api/compare/tiny?a=kang&b=ours")
    assert c.status_code == 200, c.text
    cmp_ = c.json()
    assert set(cmp_) == COMPARE_KEYS and cmp_["a"] == "kang" and cmp_["b"] == "ours"
    assert cmp_["a_name"] == "Old rule" and cmp_["hours"] == 168 and cmp_["currency"] == "$"
    assert len(cmp_["frames"]) == 169 and set(cmp_["frames"][5]) == {"h", "a", "b"}
    assert cmp_["frames"][5]["a"] == {"rate_ratio": 1.5, "rate_between": 0.5, "value": 50.0,
                                      "served": 5, "pay_ratio": None}
    assert cmp_["frames"][5]["b"]["rate_ratio"] == 1.0
    assert len(cmp_["scatter"]["a"]) == 29 and set(cmp_["summary"]) == {"a", "b"}
    assert client.get("/api/compare/tiny?a=kang&b=laf").status_code == 404

    fields = sorted(ROW_KEYS) + ["total_utility", "n_assigned"]
    with open(d / "methods.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for algo, ratio in (("kang", "1.54"), ("ours", "0.97")):
            row = {k: "0.5" for k in fields}
            row.update({"algorithm": algo, "name": algo.title(), "family": "paper",
                        "rate_ratio": ratio, "served": "4095", "idle": "3",
                        "util_adj_var": "nan", "gini_rate": ""})
            w.writerow(row)
    (d / "summary.json").write_text(json.dumps({
        "city": "tiny", "created": "2026-01-01T00:00:00", "episodes": 2, "unit": "money",
        "notes": ["fixture"], "research_reference": None}))
    res = client.get("/api/results/tiny").json()
    assert set(res) == RESULTS_KEYS and res["created"] == "2026-01-01T00:00:00"
    assert [x["algorithm"] for x in res["rows"]] == ["kang", "ours"]
    for x in res["rows"]:
        assert set(x) == ROW_KEYS
    assert res["rows"][1]["rate_ratio"] == 0.97 and res["rows"][0]["served"] == 4095
    assert res["rows"][0]["util_adj_var"] is None and res["rows"][0]["gini_rate"] is None
    assert res["notes"] == ["fixture"] and res["research_reference"] is None
    assert client.get("/api/results/atlantis").status_code == 404


def test_learn_endpoint(client, app, monkeypatch):
    import fairfare.api.app as api

    real = importlib.util.find_spec("fairfare.algorithms.learn") is not None
    app.state.fairfare.learn_cache = None

    def missing():
        raise ModuleNotFoundError("No module named 'fairfare.algorithms.learn'",
                                  name="fairfare.algorithms.learn")

    monkeypatch.setattr(api, "_learn_module", missing)
    r = client.get("/api/learn")
    assert r.status_code == 503 and _detail(r)

    class Fake:
        calls = 0

        @staticmethod
        def build_learn():
            Fake.calls += 1
            return {"situation": {"x": float("nan")}, "concepts": [], "algorithms": [],
                    "td_demo": {}}

    monkeypatch.setattr(api, "_learn_module", lambda: Fake)
    for _ in range(2):
        r = client.get("/api/learn")
        assert r.status_code == 200
        assert set(r.json()) == {"situation", "concepts", "algorithms", "td_demo"}
    assert Fake.calls == 1 and r.json()["situation"]["x"] is None
    app.state.fairfare.learn_cache = None
    assert real in (True, False)


# ---------------------------------------------------------------- websocket
def test_websocket_hello_session_and_tick(fresh, app):
    state = app.state.fairfare
    eng = _engine(app)
    with fresh.websocket_connect("/ws") as ws:
        ws.send_json({"type": "hello", "role": "control"})
        msg = ws.receive_json()
        assert msg["type"] == "session" and set(msg["session"]) == SESSION_KEYS
        eng.step(300.0)
        fresh.portal.call(state.pump, 0.0)
        tick = _receive_until(ws, "tick")
        assert set(tick) == TICK_KEYS and tick["drivers"]
        assert all(set(e) == EVENT_KEYS for e in tick["events"])
        fresh.portal.call(state.pump, 0.0, False, True)
        tick = _receive_until(ws, "tick")
        assert tick["metrics"] is not None and set(tick["metrics"]) == METRICS_KEYS
        story = fresh.post("/api/scenario/mohan-waiting").json()
        msg = _receive_until(ws, "story")
        assert msg["story"]["ride_id"] == story["ride_id"]
        fresh.post("/api/session/control", json={"action": "speed", "value": 25})
        msg = _receive_until(ws, "session", where=lambda m: m["session"]["speed"] == 25)
        assert set(msg["session"]) == SESSION_KEYS


def test_websocket_rider_gets_ride_updates(fresh, app):
    state = app.state.fairfare
    eng = _engine(app)
    eng.set_surge(0.0)
    o = _idle_zone(eng)
    with fresh.websocket_connect("/ws") as ws:
        ws.send_json({"type": "hello", "role": "rider"})
        assert ws.receive_json()["type"] == "session"
        rid = fresh.post("/api/rides", json={"pickup": _point(eng, o),
                                             "dropoff": _point(eng, _far(eng, o))}).json()["id"]
        eng.step(30.0)
        fresh.portal.call(state.pump, 0.0)
        msg = _receive_until(ws, "ride")
        assert set(msg["ride"]) == RIDE_KEYS and msg["ride"]["id"] == rid


def test_driver_socket_makes_the_driver_manual(fresh, app):
    state = app.state.fairfare
    eng = _engine(app)
    ramesh = eng.persona_ids[0]
    assert not eng.manual[ramesh]
    with fresh.websocket_connect("/ws") as ws:
        ws.send_json({"type": "hello", "role": "driver", "driver_id": ramesh})
        assert ws.receive_json()["type"] == "session"
        msg = _receive_until(ws, "persona")
        assert msg["driver"]["id"] == ramesh and msg["driver"]["manual"] is True
        assert eng.manual[ramesh]
        with fresh.websocket_connect("/ws") as ws2:        # a second tab, same driver
            ws2.send_json({"type": "hello", "role": "driver", "driver_id": ramesh})
            assert ws2.receive_json()["type"] == "session"
        assert eng.manual[ramesh]                           # one tab still open
        fresh.portal.call(state.pump, 0.0, True)
        assert _receive_until(ws, "persona")["driver"]["id"] == ramesh
    assert not eng.manual[ramesh]
    # the flag follows the driver into a new session
    with fresh.websocket_connect("/ws") as ws:
        ws.send_json({"type": "hello", "role": "driver", "driver_id": ramesh})
        ws.receive_json()
        fresh.post("/api/session", json={})
        assert _engine(app) is not eng and _engine(app).manual[ramesh]
    assert not _engine(app).manual[ramesh]


# ---------------------------------------------------------------- static and edge cases
def test_spa_and_static_files(client):
    r = client.get("/")
    assert r.status_code == 200 and "FairFare test" in r.text
    assert "fairfare" in client.get("/assets/app.js").text
    deep = client.get("/rider")
    assert deep.status_code == 200 and "FairFare test" in deep.text
    assert client.get("/../../etc/passwd").status_code in (200, 404)
    assert "root:" not in client.get("/..%2F..%2Fetc%2Fpasswd").text
    r = client.get("/api/no-such-thing")
    assert r.status_code == 404 and _detail(r)
    pre = client.options("/api/health", headers={"Origin": "http://localhost:5173",
                                                 "Access-Control-Request-Method": "GET"})
    assert pre.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_app_without_bundles_or_frontend(tmp_path):
    from fairfare.api.app import create_app

    bare = create_app(cities={}, results_dir=tmp_path, start_engine=False,
                      frontend_dist=tmp_path / "missing")
    with TestClient(bare) as c:
        assert c.get("/api/cities").json() == []
        for method, path in (("get", "/api/session"), ("post", "/api/session"),
                             ("get", "/api/drivers/personas"), ("post", "/api/quote")):
            r = getattr(c, method)(path, **({"json": {}} if method == "post" else {}))
            assert r.status_code == 503, path
            _detail(r)
        page = c.get("/")
        assert page.status_code == 200 and "npm run build" in page.text


def test_module_level_app_imports():
    from fastapi import FastAPI

    from fairfare.api import app as api
    assert isinstance(api.app, FastAPI)


# ---------------------------------------------------------------- place search
@pytest.fixture(scope="module")
def search_client(tiny_bundle_path, models, results, dist):
    from test_geocode import FakePhoton, _feature

    from fairfare import geocode as G
    from fairfare.api.app import create_app
    from fairfare.bundle import load_bundle_from_path

    b = load_bundle_from_path(tiny_bundle_path)
    lat, lon = float(b.nodes.lat[1]) + 0.001, float(b.nodes.lon[1]) + 0.001
    fake = FakePhoton([_feature("Blue Door Cafe", lat, lon, street="Main St")],
                      reverse=[_feature("Blue Door Cafe", lat, lon)])
    app = create_app(cities={"tiny": {"bundle_path": tiny_bundle_path, "models_dir": models}},
                     results_dir=results, start_engine=False, default_city="tiny",
                     frontend_dist=dist, geocoder=G.Geocoder(fetch=fake, min_interval_s=0))
    with TestClient(app) as c:
        yield c, fake, (lat, lon)


def test_search_endpoint_merges_city_places_and_osm(search_client):
    from fairfare.geocode import RESULT_KEYS

    c, fake, _ = search_client
    r = c.get("/api/search", params={"city": "tiny", "q": "blue", "limit": 5})
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"query", "city", "results", "online"} and body["city"] == "tiny"
    hit = next(x for x in body["results"] if x["name"] == "Blue Door Cafe")
    assert set(hit) == RESULT_KEYS and hit["in_area"] is True and hit["source"] == "osm"
    r = c.get("/api/search", params={"q": "Central"})               # session city
    assert r.status_code == 200 and r.json()["results"][0]["name"].startswith("Central")
    assert c.get("/api/search", params={"city": "atlantis", "q": "x"}).status_code == 404


def test_reverse_endpoint_names_a_tapped_point(search_client):
    c, _, (lat, lon) = search_client
    r = c.get("/api/reverse", params={"city": "tiny", "lat": lat, "lon": lon})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Blue Door Cafe" and r.json()["in_area"] is True
    assert c.get("/api/reverse", params={"city": "tiny", "lat": "x", "lon": 1}).status_code == 400


# ---------------------------------------------------------------- user test 2
def test_every_driver_can_be_listed_and_opened(fresh, app):
    from test_live import DRIVER_SUMMARY_KEYS

    r = fresh.get("/api/drivers")
    assert r.status_code == 200, r.text
    rows = r.json()
    assert len(rows) == _engine(app).n and set(rows[0]) == DRIVER_SUMMARY_KEYS
    v = next(x["id"] for x in rows if not x["persona"])
    p = fresh.get(f"/api/drivers/{v}").json()
    assert p["id"] == v and set(p) == PERSONA_KEYS


def test_suggestions_endpoint_uses_the_trip_data(fresh):
    geo = fresh.get("/api/city/tiny/geo").json()
    n = geo["nodes"][0]
    r = fresh.get("/api/suggestions", params={"lat": n["lat"], "lon": n["lon"], "limit": 3})
    assert r.status_code == 200, r.text
    rows = r.json()
    assert 1 <= len(rows) <= 3 and all(x["rides_per_hour"] > 0 for x in rows)
    assert fresh.get("/api/suggestions", params={"lat": "x", "lon": 1}).status_code == 400


def test_the_demo_switches_are_gone(fresh):
    for action in ("spotlight", "guarantee"):
        r = fresh.post("/api/session/control", json={"action": action, "value": False})
        assert r.status_code == 400 and "Unknown action" in _detail(r)
    s = fresh.get("/api/session").json()
    assert set(s) == SESSION_KEYS and not {"spotlight", "guarantee", "focus_ids"} & set(s)


# ---------------------------------------------------------------- user test 3
def test_a_session_starts_at_the_city_local_time_and_restarts_from_the_new_time(client):
    try:
        s = client.post("/api/session", json={"city": "tiny"}).json()
        assert s["clock"] == "Fri 18:00" and s["timezone"] == "UTC"
        assert s["local_start"].startswith("2026-11-20T18:00:00")
        assert s["sim_iso"].startswith("2024-01-12T18:00")   # a real Friday in the data
        assert s["data_window"] == ["2024-01-07", "2024-01-14"]
        NOW["t"] = datetime(2026, 11, 18, 14, 5, 30, tzinfo=timezone.utc)   # a Wednesday
        s = client.post("/api/session", json={}).json()
        assert s["clock"] == "Wed 14:05" and s["sim_iso"] == "2024-01-10T14:05:30"
        assert s["local_start"].startswith("2026-11-18T14:05:30")
        assert s["t"] == s["demo_start_t"]
    finally:
        NOW["t"] = FRIDAY
        client.post("/api/session", json={"city": "tiny"})


def test_the_loading_session_already_shows_the_local_time(app):
    st = app.state.fairfare
    s = st.placeholder_session()
    assert set(s) == SESSION_KEYS
    assert s["clock"] == "Fri 18:00" and s["timezone"] == "UTC"
    assert s["local_start"].startswith("2026-11-20T18:00:00")
