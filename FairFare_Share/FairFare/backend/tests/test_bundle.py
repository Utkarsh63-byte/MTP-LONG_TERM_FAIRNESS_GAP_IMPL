"""Phase 1 - city bundle: schema, builder, loader, validator (written first)."""
from __future__ import annotations

import json
import shutil

import numpy as np
import pandas as pd
import pytest

from fairfare import bundle as B


# ---------------------------------------------------------------- schedules
def test_schedule_row_marks_whole_slots():
    row = B.schedule_row([(8, 10)])
    assert row.shape == (2016,) and row.dtype == bool
    assert row.sum() == 24                       # 2 h of 5-minute slots
    assert row[96] and row[119] and not row[95] and not row[120]


def test_schedule_row_runs_past_midnight_and_clips_at_week_end():
    row = B.schedule_row([(23, 26)])             # 23:00 day 0 -> 02:00 day 1
    assert row.sum() == 36 and row[276] and row[311] and not row[312]
    tail = B.schedule_row([(166, 170)])          # last 2 h of the week only
    assert tail.sum() == 24


def test_shift_starts_marks_first_slot_of_each_run():
    online = np.zeros((2, 10), bool)
    online[0, 2:5] = True
    online[0, 7:9] = True
    online[1, 0:3] = True
    s = B.shift_starts(online)
    assert np.flatnonzero(s[0]).tolist() == [2, 7]
    assert np.flatnonzero(s[1]).tolist() == [0]


# ---------------------------------------------------------------- trips
def test_standardize_trips_adds_calendar_columns_and_sorts():
    df = pd.DataFrame({
        "pickup_ts": pd.to_datetime(["2024-01-06 10:30", "2024-01-01 08:05"]),
        "o": [1, 0], "d": [0, 2], "km": [3.0, 1.5], "dur_min": [9.0, 6.0],
        "fare": [8.0, np.nan]})
    out = B.standardize_trips(df)
    assert list(out.pickup_ts) == sorted(df.pickup_ts)
    assert out.hour.tolist() == [8, 10]
    assert out.date.tolist() == ["2024-01-01", "2024-01-06"]
    assert out.is_weekend.tolist() == [False, True]
    assert out.o.dtype == np.int16 and out.km.dtype == np.float32


def test_standardize_trips_drops_unusable_rows():
    df = pd.DataFrame({
        "pickup_ts": pd.to_datetime(["2024-01-01 08:00"] * 3),
        "o": [0, 1, 2], "d": [1, 2, 0], "km": [1.0, np.nan, 2.0],
        "dur_min": [5.0, 5.0, 0.0], "fare": [5.0, 5.0, 5.0]})
    out = B.standardize_trips(df)
    assert len(out) == 1


# ---------------------------------------------------------------- tiny city
def test_tiny_bundle_is_valid(tiny_bundle_path):
    assert B.validate_bundle(tiny_bundle_path) == []
    meta = json.loads((tiny_bundle_path / "meta.json").read_text())
    assert meta["n_nodes"] == 6 and meta["pipeline"] == "bundle"
    assert meta["fare_per_km"] > 0


def test_loader_returns_research_objects(tiny_bundle):
    from ltf.data.demand import Demand
    from ltf.data.graph import RoadGraph
    from ltf.data.traveltime import TravelTime

    K = tiny_bundle.n_nodes
    g = tiny_bundle.road_graph()
    assert isinstance(g, RoadGraph) and g.dist.shape == (K, K)
    assert (g.dist[~np.eye(K, dtype=bool)] > 0).all()
    for kind in ("world", "train"):
        tt = tiny_bundle.travel_time(kind)
        assert isinstance(tt, TravelTime) and tt.tau.shape == (K, K, 48)
        assert np.isfinite(tt.tau).all() and (tt.tau > 0).all()
        assert tt.c.min() >= 0.5 - 1e-6 and tt.c.max() <= 3.0 + 1e-6
    dem = tiny_bundle.demand()
    assert isinstance(dem, Demand) and dem.od.shape[:2] == (K, K)
    fl = tiny_bundle.fleet()
    assert fl.online_test.shape == (fl.n, 2016) and len(fl.names) == fl.n


def test_dispatcher_tables_never_see_the_test_week(tiny_bundle):
    trips = tiny_bundle.trips()
    test_start = tiny_bundle.meta["test_week"][0]
    world = tiny_bundle.travel_time("world")
    train = tiny_bundle.travel_time("train")
    n_before = int((trips.date < test_start).sum())
    assert int(train.n_obs.sum()) == n_before
    assert int(world.n_obs.sum()) == len(trips)
    assert int(world.n_obs.sum()) > int(train.n_obs.sum())


def test_demand_counts_every_trip(tiny_bundle):
    dem = tiny_bundle.demand()
    assert int(dem.od.sum()) == len(tiny_bundle.trips())
    assert dem.od.shape[2] == 14 * 24


def test_validator_reports_broken_bundles(tiny_bundle_path, tmp_path):
    broken = tmp_path / "broken"
    shutil.copytree(tiny_bundle_path, broken)
    (broken / "places.json").write_text("[]")
    nodes = pd.read_csv(broken / "nodes.csv")
    nodes.loc[0, "name"] = nodes.loc[1, "name"]
    nodes.to_csv(broken / "nodes.csv", index=False)
    problems = B.validate_bundle(broken)
    assert any("places" in p for p in problems)
    assert any("name" in p for p in problems)


def test_build_bundle_refuses_inconsistent_input(tiny_bundle, tmp_path):
    fl = tiny_bundle.fleet()
    bad = B.Fleet(group=fl.group, home_node=fl.home_node + 99,
                  online_test=fl.online_test, online_train=fl.online_train,
                  target_hours=fl.target_hours, archetype=fl.archetype,
                  names=fl.names, source="test")
    with pytest.raises(ValueError):
        B.build_bundle(dict(tiny_bundle.meta), tiny_bundle.nodes,
                       tiny_bundle.zones, tiny_bundle.places,
                       tiny_bundle.trips(), bad, tmp_path / "x")
