"""API: the repositioning mode over REST and the WebSocket."""
from __future__ import annotations

import json
import shutil
import warnings
from datetime import datetime, timezone

import pytest

with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    from fastapi.testclient import TestClient

from test_live import SESSION_KEYS, TICK_KEYS
from test_live_reposition import (REPO_DECISION_KEYS, REPO_SESSION_KEYS, REPO_STATS_KEYS,
                                  _force_moves)

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")
FRIDAY = datetime(2026, 11, 20, 18, 0, tzinfo=timezone.utc)
VIEW_KEYS = {"mode", "trained", "model", "stats", "decisions"}


@pytest.fixture(scope="module")
def models(tmp_path_factory, tiny_bundle_path):
    from fairfare import training
    from fairfare.reposition import train as T
    out = tmp_path_factory.mktemp("apir_models")
    training.train_city(bundle_path=tiny_bundle_path, models_dir=out, episodes=2)
    T.train_reposition(bundle_path=tiny_bundle_path, models_dir=out, episodes=2, variants=1)
    T.train_dqn(bundle_path=tiny_bundle_path, models_dir=out, episodes=2, variants=1)
    return out


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    return tmp_path_factory.mktemp("apir_results")


@pytest.fixture(scope="module")
def app(tiny_bundle_path, models, results, tmp_path_factory):
    from fairfare.api.app import create_app
    bare = tmp_path_factory.mktemp("apir_bare")
    for f in models.iterdir():
        if not f.name.startswith("reposition"):
            shutil.copy(f, bare / f.name)
    cities = {"tiny": {"bundle_path": tiny_bundle_path, "models_dir": models},
              "bare": {"bundle_path": tiny_bundle_path, "models_dir": bare}}
    return create_app(cities=cities, results_dir=results, start_engine=False,
                      default_city="tiny", frontend_dist=tmp_path_factory.mktemp("d"),
                      now=lambda: FRIDAY)


@pytest.fixture(scope="module")
def client(app):
    with TestClient(app) as c:
        yield c


def _engine(app):
    return app.state.fairfare.engine


def test_session_says_the_mode_and_control_switches_it(client, app):
    s = client.post("/api/session", json={"city": "tiny"}).json()
    assert set(s) == SESSION_KEYS and set(s["reposition"]) == REPO_SESSION_KEYS
    assert s["reposition"]["mode"] == "off" and s["reposition"]["trained"] is True
    assert [m["id"] for m in s["reposition"]["modes"]] == ["off", "rl", "dqn"]
    r = client.post("/api/session/control", json={"action": "reposition", "value": "rl"})
    assert r.status_code == 200 and r.json()["reposition"]["mode"] == "rl"
    assert r.json()["reposition"]["model"]["kind"] == "qtable"
    r = client.post("/api/session/control", json={"action": "reposition", "value": "dqn"})
    assert r.status_code == 200 and r.json()["reposition"]["mode"] == "dqn"
    assert r.json()["reposition"]["model"]["kind"] == "dqn"
    assert r.json()["reposition"]["model"]["parameters"] == 7431
    bad = client.post("/api/session/control", json={"action": "reposition", "value": "fly"})
    assert bad.status_code == 400 and "fly" in bad.json()["detail"]
    assert client.post("/api/session/control",
                       json={"action": "nope"}).json()["detail"].count("reposition") == 1
    client.post("/api/session/control", json={"action": "reposition", "value": "off"})


def test_the_mode_survives_a_restart_and_falls_back_where_no_table_exists(client):
    client.post("/api/session/control", json={"action": "reposition", "value": "rl"})
    s = client.post("/api/session", json={"city": "tiny"}).json()
    assert s["reposition"]["mode"] == "rl"
    s = client.post("/api/session", json={"city": "bare"}).json()
    assert s["reposition"]["mode"] == "off" and s["reposition"]["trained"] is False
    r = client.post("/api/session/control", json={"action": "reposition", "value": "rl"})
    assert r.status_code == 400 and "train" in r.json()["detail"]
    s = client.post("/api/session", json={"city": "tiny", "reposition": "rl"}).json()
    assert s["reposition"]["mode"] == "rl"
    for bad in (3, "demand", "random"):
        r = client.post("/api/session", json={"city": "tiny", "reposition": bad})
        assert r.status_code == 400
    # the Double DQN the same way: kept across a restart, off where it was never trained
    s = client.post("/api/session", json={"city": "tiny", "reposition": "dqn"}).json()
    assert s["reposition"]["mode"] == "dqn"
    s = client.post("/api/session", json={"city": "tiny"}).json()
    assert s["reposition"]["mode"] == "dqn"
    s = client.post("/api/session", json={"city": "bare"}).json()
    assert s["reposition"]["mode"] == "off"
    assert [m["available"] for m in s["reposition"]["modes"]] == [True, False, False]
    r = client.post("/api/session/control", json={"action": "reposition", "value": "dqn"})
    assert r.status_code == 400 and "--model dqn" in r.json()["detail"]
    client.post("/api/session", json={"city": "tiny"})
    client.post("/api/session/control", json={"action": "reposition", "value": "off"})


def test_the_placeholder_while_loading_knows_which_models_exist(app):
    st = app.state.fairfare
    tiny, bare = st.placeholder_reposition("tiny"), st.placeholder_reposition("bare")
    assert set(tiny) == REPO_SESSION_KEYS and set(bare) == REPO_SESSION_KEYS
    assert [(m["id"], m["available"]) for m in tiny["modes"]] == \
        [("off", True), ("rl", True), ("dqn", True)]
    assert [m["available"] for m in bare["modes"]] == [True, False, False]
    assert tiny["trained"] is True and bare["trained"] is False
    assert [m["name"] for m in tiny["modes"]] == ["Off", "RL: Q-table", "RL: Double DQN"]


def test_view_decisions_and_tick_over_the_socket(client, app):
    client.post("/api/session", json={"city": "tiny", "reposition": "rl"})
    eng = _engine(app)
    _force_moves(eng)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "hello", "role": "control"})
        assert ws.receive_json()["type"] == "session"
        for _ in range(60):
            eng.step(30)
            if (eng.status == 5).any():
                break
        import asyncio
        asyncio.run(app.state.fairfare.pump(0.0, metrics=True))
        tick = ws.receive_json()
        while tick.get("type") != "tick":
            tick = ws.receive_json()
    assert set(tick) == TICK_KEYS and tick["repositions"]
    assert set(tick["metrics"]["reposition"]) == REPO_STATS_KEYS
    view = client.get("/api/repositioning").json()
    assert set(view) == VIEW_KEYS and view["mode"] == "rl" and view["decisions"]
    did = view["decisions"][0]["id"]
    dec = client.get(f"/api/repositioning/decisions/{did}").json()
    assert set(dec) == REPO_DECISION_KEYS
    assert client.get("/api/repositioning/decisions/999999").status_code == 404
    assert client.get("/api/repositioning/decisions/abc").status_code == 404
    v = view["decisions"][0]["driver_id"]
    p = client.get(f"/api/drivers/{v}").json()
    assert p["status"] in ("repositioning", "idle", "to_pickup", "on_trip", "offered",
                           "offline")
    json.dumps(view, allow_nan=False)
    client.post("/api/session/control", json={"action": "reposition", "value": "off"})


def test_offline_results_endpoint(client, results):
    r = client.get("/api/repositioning/results/tiny")
    assert r.status_code == 404 and "experiments" in r.json()["detail"]
    (results / "tiny").mkdir(exist_ok=True)
    doc = {"city": "tiny", "runs": [], "summary": {}, "paired": {}, "notes": ["x"],
           "modes": ["none"], "labels": {}, "seeds": 1}
    (results / "tiny" / "repositioning.json").write_text(json.dumps(doc))
    got = client.get("/api/repositioning/results/tiny").json()
    assert got["city"] == "tiny" and got["notes"] == ["x"]
    assert client.get("/api/repositioning/results/..%2F..").status_code == 404
