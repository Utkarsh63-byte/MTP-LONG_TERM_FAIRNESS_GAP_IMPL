"""Phase 2 - synthetic Bengaluru (written first).

Generator unit tests run on reduced draws (two weeks, fewer trips) so they stay
fast; one test builds a small bundle end to end through the city registry, and
a `data` test checks the real bundle in ``data/bundles/bengaluru`` when it exists.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from fairfare import paths
from fairfare.bundle import PLACE_KINDS, load_bundle_from_path, shift_starts, validate_bundle
from fairfare.cities import bengaluru as BLR
from fairfare.sim import adapter as A
from fairfare.sim import people

K = 48


# ---------------------------------------------------------------- fixtures
@pytest.fixture(scope="module")
def nodes():
    return BLR.zone_table()


@pytest.fixture(scope="module")
def rings(nodes):
    return BLR.zone_rings(nodes.lat.to_numpy(), nodes.lon.to_numpy())


@pytest.fixture(scope="module")
def trips(nodes):
    """Two weeks (Mon 5 Feb - Sun 18 Feb 2024) at 6,000 trips a day."""
    return BLR.generate_trips(nodes, start="2024-02-05", n_days=14,
                              trips_per_day=6000, seed=11)


@pytest.fixture(scope="module")
def fleet(nodes):
    return BLR.generate_fleet(nodes, seed=11)


def _signed_area(ring) -> float:
    a = np.asarray(ring, float)
    x, y = a[:, 0], a[:, 1]
    return 0.5 * float(np.sum(x[:-1] * y[1:] - x[1:] * y[:-1]))


def _types(nodes, idx):
    return nodes.type.to_numpy()[np.asarray(idx, int)]


def _hours(df):
    return df.pickup_ts.dt.hour.to_numpy()


def _weekday(df):
    return df.pickup_ts.dt.dayofweek.to_numpy() < 5


def _speed(df):
    return df.km.to_numpy() / (df.dur_min.to_numpy() / 60.0)


# ---------------------------------------------------------------- zones
def test_zone_table_lists_48_real_neighbourhoods(nodes):
    assert len(nodes) == K
    assert nodes.node_id.tolist() == list(range(K))
    assert nodes.name.is_unique
    assert set(nodes.type) <= set(BLR.ZONE_TYPES)
    assert {"MG Road", "Koramangala", "Silk Board", "Whitefield",
            "Kempegowda Airport", "Majestic"} <= set(nodes.name)
    assert set(nodes.name[nodes.hotspot]) == set(BLR.HOTSPOTS)
    assert int(nodes.airport.sum()) == 1
    assert nodes.name[nodes.airport].item() == "Kempegowda Airport"
    assert (nodes["size"] > 0).all()
    assert nodes.lat.between(12.8, 13.25).all() and nodes.lon.between(77.45, 77.8).all()


def test_zone_polygons_are_closed_rings_around_their_own_centre(nodes, rings):
    assert len(rings) == K
    lat, lon = nodes.lat.to_numpy(), nodes.lon.to_numpy()
    for i, ring in enumerate(rings):
        a = np.asarray(ring, float)
        assert a.ndim == 2 and a.shape[1] == 2 and len(a) >= 4
        assert np.isfinite(a).all()
        assert a[0].tolist() == a[-1].tolist()            # closed
        assert _signed_area(a) > 0                          # counter-clockwise exterior
        assert BLR.point_in_ring(lat[i], lon[i], ring)      # centre inside its own cell
        inside_others = [j for j in range(K) if j != i
                         and BLR.point_in_ring(lat[i], lon[i], rings[j])]
        assert inside_others == []


def test_zone_polygons_tile_the_city_without_overlaps(nodes, rings):
    r = np.random.default_rng(0)
    idx = r.integers(0, K, (400, 3))
    w = r.dirichlet([1.0, 1.0, 1.0], 400)
    lat = (nodes.lat.to_numpy()[idx] * w).sum(axis=1)
    lon = (nodes.lon.to_numpy()[idx] * w).sum(axis=1)
    for la, lo in zip(lat, lon):                    # points inside the hull of centres
        assert sum(BLR.point_in_ring(la, lo, ring) for ring in rings) == 1


def test_zone_of_returns_the_containing_zone(nodes, rings):
    for i in range(K):
        assert BLR.zone_of(nodes.lat[i], nodes.lon[i], rings) == i
    assert BLR.zone_of(14.5, 79.0, rings) == -1     # far outside the city


def test_zones_geojson_is_a_feature_collection(nodes, rings):
    gj = BLR.zones_geojson(nodes, rings)
    assert gj["type"] == "FeatureCollection" and len(gj["features"]) == K
    f = gj["features"][3]
    assert f["geometry"]["type"] == "Polygon"
    assert f["properties"]["node_id"] == 3 and f["properties"]["name"] == nodes.name[3]


def test_places_sit_in_the_zone_that_contains_them(nodes, rings):
    places = BLR.build_places(rings, nodes)
    assert len(places) >= 15
    names = [p["name"] for p in places]
    assert len(set(names)) == len(names)
    for p in places:
        assert p["kind"] in PLACE_KINDS
        assert 0 <= p["node_id"] < K
        assert BLR.point_in_ring(p["lat"], p["lon"], rings[p["node_id"]])
    by_name = {p["name"]: p for p in places}
    air = int(np.flatnonzero(nodes.airport)[0])
    assert by_name["Kempegowda International Airport"]["node_id"] == air
    assert nodes.name[by_name["Infosys Electronic City"]["node_id"]] == "Electronic City"


# ---------------------------------------------------------------- generator
def test_generator_is_deterministic_for_a_seed(nodes):
    a = BLR.generate_trips(nodes, start="2024-02-05", n_days=2, trips_per_day=800, seed=3)
    b = BLR.generate_trips(nodes, start="2024-02-05", n_days=2, trips_per_day=800, seed=3)
    c = BLR.generate_trips(nodes, start="2024-02-05", n_days=2, trips_per_day=800, seed=4)
    pd.testing.assert_frame_equal(a, b)
    assert len(a) != len(c) or not np.array_equal(a.o.to_numpy(), c.o.to_numpy())


def test_trip_log_has_the_standard_columns_and_sane_values(trips):
    for col in ("pickup_ts", "o", "d", "km", "dur_min", "fare"):
        assert col in trips
    assert trips.pickup_ts.is_monotonic_increasing
    assert trips.pickup_ts.min() >= pd.Timestamp("2024-02-05")
    assert trips.pickup_ts.max() < pd.Timestamp("2024-02-19")
    assert trips.o.between(0, K - 1).all() and trips.d.between(0, K - 1).all()
    assert (trips.km > 0).all() and (trips.dur_min > 1).all()
    per_day = len(trips) / 14
    assert 5400 < per_day < 6600                 # about the requested 6,000 a day
    intra = trips[trips.o == trips.d]
    assert len(intra) > 0 and intra.km.between(1.2, 4.0).all()
    mins = trips.pickup_ts.dt.minute
    assert mins.nunique() == 60                  # pickup minute uniform in the hour


def test_full_scale_volume_is_about_20000_a_day(nodes):
    one_day = BLR.generate_trips(nodes, start="2024-02-07", n_days=1, seed=2024)
    assert 17000 < len(one_day) < 23000


def test_weekday_evening_volume_beats_the_small_hours(trips):
    h = _hours(trips)[_weekday(trips)]
    n03, n09, n18 = (h == 3).sum(), (h == 9).sum(), (h == 18).sum()
    assert n18 > 4 * n03
    assert n18 > n09 > n03                       # bigger evening peak than morning


def test_weekday_morning_commute_runs_from_homes_to_offices(nodes, trips):
    m = _weekday(trips) & np.isin(_hours(trips), [8, 9, 10])
    to, td = _types(nodes, trips.o[m]), _types(nodes, trips.d[m])
    forward = int(((to == "residential") & (td == "tech")).sum())
    reverse = int(((to == "tech") & (td == "residential")).sum())
    assert forward > 2 * reverse


def test_weekday_evening_commute_reverses(nodes, trips):
    m = _weekday(trips) & np.isin(_hours(trips), [17, 18, 19, 20])
    to, td = _types(nodes, trips.o[m]), _types(nodes, trips.d[m])
    home = int(((to == "tech") & (td == "residential")).sum())
    out = int(((to == "residential") & (td == "tech")).sum())
    assert home > 2 * out


def test_friday_and_saturday_nights_fill_the_nightlife_zones(nodes, trips):
    dow = trips.pickup_ts.dt.dayofweek.to_numpy()
    late = _hours(trips) >= 21
    nl = _types(nodes, trips.d) == "nightlife"
    fri = (dow == 4) & late
    tue = (dow == 1) & late
    assert fri.sum() > tue.sum()
    assert nl[fri].mean() > 1.3 * nl[tue].mean()


def test_airport_trips_run_all_day_with_an_early_morning_bump(nodes, trips):
    air = int(np.flatnonzero(nodes.airport)[0])
    is_air = ((trips.o == air) | (trips.d == air)).to_numpy()
    h = _hours(trips)
    assert 0.03 < is_air.mean() < 0.08
    per_hour = np.bincount(h[is_air], minlength=24)
    assert (per_hour > 0).all()                                   # spread over the day
    share = lambda hrs: is_air[np.isin(h, hrs)].mean()            # noqa: E731
    assert share([4, 5, 6]) > 2 * share([17, 18, 19])
    km = trips.km.to_numpy()
    assert np.median(km[is_air]) > 25 and np.median(km[~is_air]) < 12


# ---------------------------------------------------------------- traffic
def test_base_speeds_follow_the_hourly_profile():
    v = lambda h, w=False: float(BLR.base_speed_kmh(h, w))       # noqa: E731
    assert 30 <= v(3) <= 34                    # weekday night
    assert 13 <= v(9) <= 17                    # morning peak
    assert 18 <= v(13) <= 22                   # midday
    assert 10 <= v(18) <= 14                   # evening peak, the slowest
    assert 20 <= v(22) <= 24                   # late evening
    assert v(18) < v(9) < v(13) < v(3)
    assert v(13, True) == pytest.approx(1.25 * v(13), rel=0.02)   # weekends faster


def test_rush_hour_trips_are_slower_than_night_trips(trips):
    wd = _weekday(trips)
    h = _hours(trips)
    s = _speed(trips)
    assert np.median(s[wd & (h == 18)]) < 0.6 * np.median(s[wd & (h == 3)])


def test_hotspot_pair_is_slower_at_peak_than_a_plain_pair_of_similar_length(nodes, trips):
    idx = {n: i for i, n in enumerate(nodes.name)}
    km = BLR.expected_km(nodes)
    hot = nodes.hotspot.to_numpy()
    air = nodes.airport.to_numpy()
    a, b = idx["Silk Board"], idx["Jayanagar"]
    plain = [(i, j) for i in range(K) for j in range(K)
             if i != j and not (hot[i] or hot[j] or air[i] or air[j])]
    i, j = min(plain, key=lambda p: abs(km[p] - km[a, b]))
    assert abs(km[i, j] - km[a, b]) < 0.5
    v_hot = float(BLR.trip_speed_kmh(a, b, 18, False, nodes))
    v_plain = float(BLR.trip_speed_kmh(i, j, 18, False, nodes))
    assert v_hot == pytest.approx(0.75 * v_plain)
    assert float(BLR.trip_speed_kmh(a, b, 3, False, nodes)) == pytest.approx(
        float(BLR.trip_speed_kmh(i, j, 3, False, nodes)))         # no jam at night

    # the generated trips show the same jam
    o, d = trips.o.to_numpy(), trips.d.to_numpy()
    peak = _weekday(trips) & np.isin(_hours(trips), [8, 9, 10, 17, 18, 19, 20])
    mid = trips.km.between(4, 9).to_numpy()
    touches = hot[o] | hot[d]
    no_air = ~(air[o] | air[d])
    s = _speed(trips)
    v1 = np.median(s[peak & mid & touches & no_air])
    v0 = np.median(s[peak & mid & ~touches & no_air])
    assert v1 < 0.85 * v0


def test_airport_trips_are_fast_off_peak_and_slower_at_peak(nodes):
    idx = {n: i for i, n in enumerate(nodes.name)}
    a, b = idx["MG Road"], idx["Kempegowda Airport"]
    assert float(BLR.trip_speed_kmh(a, b, 14, False, nodes)) == pytest.approx(40.0)
    assert float(BLR.trip_speed_kmh(a, b, 18, False, nodes)) == pytest.approx(28.0)
    assert float(BLR.trip_speed_kmh(b, a, 18, True, nodes)) == pytest.approx(40.0)


# ---------------------------------------------------------------- fares
def test_fares_follow_the_indian_app_tariff(trips):
    t = BLR.TARIFF
    assert t == {"base": 50, "per_km": 15, "per_min": 1, "min_fare": 100, "driver_share": 0.80}
    fare = trips.fare.to_numpy()
    tip = trips.tip.to_numpy()
    meter = np.maximum(t["base"] + t["per_km"] * trips.km.to_numpy()
                       + t["per_min"] * trips.dur_min.to_numpy(), t["min_fare"])
    assert (fare >= t["min_fare"]).all()
    ride = fare - tip
    assert (ride >= meter - 0.5).all() and (ride <= 1.4 * meter + 0.5).all()
    flat = trips.surge.to_numpy() == 1.0
    assert np.allclose(ride[flat], np.round(meter[flat]))
    assert 0.02 < (tip > 0).mean() < 0.04
    assert tip[tip > 0].min() >= 20 and tip.max() <= 50
    surge = trips.surge.to_numpy()
    assert surge.min() >= 1.0 and surge.max() <= 1.4 and (surge > 1.0).any()
    peak = _weekday(trips) & np.isin(_hours(trips), [8, 9, 10, 17, 18, 19, 20])
    assert (surge[~peak & (_hours(trips) < 20) & (_hours(trips) > 5)] == 1.0).all()


# ---------------------------------------------------------------- fleet
def test_fleet_groups_hours_and_thresholds_agree(nodes, fleet):
    assert fleet.n == 200 and fleet.problems(K) == []
    g = fleet.group
    assert sorted(set(g.tolist())) == [0, 1, 2]
    assert (g == 0).sum() == 80 and (g == 1).sum() == 90 and (g == 2).sum() == 30
    for online in (fleet.online_test, fleet.online_train):
        h = online.sum(axis=1) * 5 / 60.0
        assert ((h >= 54) & (h <= 66))[g == 0].all()          # 6 days x 9-11 h
        assert ((h >= 9) & (h <= 20))[g == 1].all()           # 3-5 shifts x 3-4 h
        assert ((h > 20) & (h <= 35))[g == 2].all()           # 4-5 days x 5-7 h
        assert np.array_equal(h >= 40, g == 0)                # labels match thresholds
        assert np.array_equal(h <= 20, g == 1)
    assert np.allclose(fleet.target_hours, fleet.online_test.sum(axis=1) * 5 / 60.0)
    res = set(np.flatnonzero(nodes.type.to_numpy() == "residential").tolist())
    assert set(fleet.home_node.tolist()) <= res
    assert set(fleet.archetype.tolist()) <= {0, 1, 2, 3}
    assert len(set(fleet.archetype.tolist())) >= 3
    assert fleet.names == people.driver_names("bengaluru", 200, "India")
    assert fleet.source == "synthetic fleet"


def _shifts(row):
    """(start_slot, n_slots) of every contiguous online run in a week row."""
    starts = np.flatnonzero(shift_starts(row))
    out = []
    for s in starts:
        e = s
        while e < len(row) and row[e]:
            e += 1
        out.append((int(s), int(e - s)))
    return out


def test_fleet_shifts_sit_in_their_windows(fleet):
    for v in range(fleet.n):
        for start, n in _shifts(fleet.online_test[v]):
            day, hour = divmod(start * 5 / 60.0, 24)
            length = n * 5 / 60.0
            if fleet.group[v] == 0:
                assert 7 <= hour < 11 and 9 <= length <= 11
            elif fleet.group[v] == 1:
                assert 3 <= length <= 4
                if day < 5:                                   # weekday: evenings 17-22
                    assert hour >= 17 and hour + length <= 22
            else:
                assert 5 <= length <= 7
    n_shifts = shift_starts(fleet.online_test).sum(axis=1)
    assert (n_shifts[fleet.group == 0] == 6).all()
    assert np.isin(n_shifts[fleet.group == 1], [3, 4, 5]).all()
    assert np.isin(n_shifts[fleet.group == 2], [4, 5]).all()


def test_training_week_is_a_fresh_draw_of_the_same_drivers(fleet):
    assert not np.array_equal(fleet.online_test, fleet.online_train)
    same = (fleet.online_test == fleet.online_train).all(axis=1)
    assert same.mean() < 0.1


def test_fleet_is_deterministic_for_a_seed(nodes, fleet):
    again = BLR.generate_fleet(nodes, seed=11)
    other = BLR.generate_fleet(nodes, seed=12)
    assert np.array_equal(again.online_test, fleet.online_test)
    assert np.array_equal(again.online_train, fleet.online_train)
    assert np.array_equal(again.home_node, fleet.home_node)
    assert np.array_equal(again.group, fleet.group)
    assert not np.array_equal(other.online_test, fleet.online_test)


# ---------------------------------------------------------------- bundle
def test_small_bundle_builds_through_the_city_registry(tmp_path):
    from fairfare.cities import build_city

    path = build_city("bengaluru", out_dir=tmp_path / "blr", trips_per_day=2500)
    assert validate_bundle(path) == []
    meta = json.loads((path / "meta.json").read_text())
    assert meta["id"] == "bengaluru" and meta["kind"] == "synthetic"
    assert meta["pipeline"] == "bundle" and meta["n_nodes"] == K
    assert "synthetic" in meta["description"].lower()
    assert "synthetic" in meta["source"].lower() and meta["source_url"] == ""
    assert meta["currency"] == "₹" and meta["currency_code"] == "INR"
    assert meta["timezone"] == "Asia/Kolkata" and meta["country"] == "India"
    assert meta["epoch"] == "2024-02-05T00:00:00"
    assert meta["data_start"] == "2024-02-05" and meta["data_end"] == "2024-03-04"
    assert meta["train_week"] == ["2024-02-19", "2024-02-26"]
    assert meta["test_week"] == ["2024-02-26", "2024-03-04"]
    demo_day = pd.Timestamp(meta["test_week"][0]) + pd.Timedelta(days=4)
    assert demo_day.strftime("%A %d %B") == "Friday 01 March"
    assert meta["tariff"] == {"base": 50, "per_km": 15, "per_min": 1, "min_fare": 100,
                              "driver_share": 0.80}
    assert meta["config_overrides"] == {"utility.max_pickup_km": 7.0}
    assert meta["fare_per_km"] > 0 and meta["grid_rotation_deg"] == 0.0
    assert meta["fleet"] == {"n_drivers": 200, "source": "synthetic fleet"}
    assert len(meta["limitations"]) >= 4
    text = " ".join(meta["limitations"]).lower()
    assert "generated" in text and "voronoi" in text and "not evidence" in text
    x0, y0, x1, y1 = meta["bbox"]
    assert x0 < meta["center"][1] < x1 and y0 < meta["center"][0] < y1

    b = load_bundle_from_path(path)
    assert b.fleet().n == 200 and len(b.places) >= 15
    nodes = pd.read_csv(path / "nodes.csv")
    assert nodes.name.tolist() == BLR.zone_table().name.tolist()
    assert int(nodes.trips.sum()) == 2 * meta["stats"]["trips_generated"]


@pytest.mark.data
def test_built_bundle_is_valid_and_gives_a_contested_test_week():
    path = paths.bundle_dir("bengaluru")
    if not (path / "meta.json").exists():
        pytest.skip("Bengaluru bundle not built; run `python -m fairfare.cities build bengaluru`")
    assert validate_bundle(path) == []
    b = load_bundle_from_path(path)
    assert b.meta["kind"] == "synthetic" and b.n_nodes == K
    assert b.fleet().n == 200
    assert (path / "trips.parquet").stat().st_size < 15e6
    sc = A.build_scenario(b, A.make_config(b.meta), "test")
    assert 0.3 < sc.offered_load < 0.9
    demo_slot = A.DEMO_DAY * 288 + A.DEMO_HOUR * 12          # Friday 18:00
    assert sc.drivers.online[:, demo_slot].sum() >= 40
