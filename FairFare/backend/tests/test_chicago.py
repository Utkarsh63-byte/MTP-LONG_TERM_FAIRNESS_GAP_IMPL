"""Phase 2 - Chicago bundle: real taxi trips (March 2019), real schedules from Taxi ID.

Unit tests use small hand-made frames (no network). One end-to-end test builds
a full bundle from a synthetic 77-area grid city written in the portal's
format, so the whole pipeline is checked before any download. The network
test runs only with FAIRFARE_NETWORK=1; the data test runs only once
`data/bundles/chicago` has been built.
"""
from __future__ import annotations

import json
import math
import os

import numpy as np
import pandas as pd
import pytest

from fairfare import bundle as B
from fairfare import paths
from fairfare.cities import chicago as C
from fairfare.sim import people

H = pd.Timedelta(hours=1)
M = pd.Timedelta(minutes=1)
T0 = pd.Timestamp("2019-03-05 00:00")          # a Tuesday


def _raw(rows) -> pd.DataFrame:
    """Rows in the portal's column order, typed like `load_raw_trips` output."""
    df = pd.DataFrame(rows, columns=C.COLUMNS)
    for c in ("trip_start_timestamp", "trip_end_timestamp"):
        df[c] = pd.to_datetime(df[c])
    for c in ("trip_seconds", "trip_miles", "pickup_community_area",
              "dropoff_community_area", "fare", "tips"):
        df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
    df["taxi_id"] = df["taxi_id"].astype(str)
    return df


def _trips(taxi, legs) -> pd.DataFrame:
    """Shift-inference input: (start offset from T0, minutes, pickup node) per trip."""
    rows = [{"taxi_id": taxi, "pickup_ts": T0 + start, "dur_min": float(dur), "o": o}
            for start, dur, o in legs]
    df = pd.DataFrame(rows)
    df["end_ts"] = df.pickup_ts + pd.to_timedelta(df.dur_min, unit="min")
    return df


# ---------------------------------------------------------------- download
def test_day_query_selects_one_day_with_both_areas():
    q = C.day_query("2019-03-31")
    assert q["$select"] == ",".join(C.COLUMNS)
    w = q["$where"]
    assert "trip_start_timestamp >= '2019-03-31T00:00:00'" in w
    assert "trip_start_timestamp < '2019-04-01T00:00:00'" in w
    assert "pickup_community_area IS NOT NULL" in w
    assert "dropoff_community_area IS NOT NULL" in w
    assert q["$order"].startswith("trip_start_timestamp")
    assert q["$limit"] == C.PAGE_LIMIT == 200_000 and q["$offset"] == 0
    assert C.day_query("2019-03-31", offset=400_000)["$offset"] == 400_000
    assert C.MONTH_DAYS[0] == "2019-03-01" and C.MONTH_DAYS[-1] == "2019-03-31"
    assert len(C.MONTH_DAYS) == 31


HEADER = ",".join(f'"{c}"' for c in C.COLUMNS)


def _csv_rows(n, day="2019-03-02"):
    return [f'"t{i}","{day}T08:00:00.000","{day}T08:15:00.000","600","2","8","32","9.25","2.00"'
            for i in range(n)]


def test_download_writes_part_then_renames_and_skips_days_on_disk(tmp_path):
    calls = []

    def fetch(url, params):
        calls.append((url, dict(params)))
        return "\n".join([HEADER] + _csv_rows(2)) + "\n"

    (tmp_path / "2019-03-01.csv").write_text(HEADER + "\n")
    res = C.download_trips(tmp_path, days=["2019-03-01", "2019-03-02"], fetch=fetch,
                           sleep=lambda s: None)
    assert len(calls) == 1 and "2019-03-02T00:00:00" in calls[0][1]["$where"]
    assert C.DATASET in calls[0][0]
    out = tmp_path / "2019-03-02.csv"
    assert out.exists() and not (tmp_path / "2019-03-02.csv.part").exists()
    assert len(pd.read_csv(out)) == 2
    assert res["failed"] == [] and res["days"]["2019-03-02"]["rows"] == 2
    assert res["days"]["2019-03-01"]["status"] == "on disk"


def test_download_pages_when_a_day_fills_the_limit(tmp_path):
    def fetch(url, params):
        rows = _csv_rows(3) if params["$offset"] == 0 else _csv_rows(1)
        return "\n".join([HEADER] + rows) + "\n"

    res = C.download_trips(tmp_path, days=["2019-03-02"], fetch=fetch,
                           sleep=lambda s: None, limit=3)
    text = (tmp_path / "2019-03-02.csv").read_text().strip().splitlines()
    assert text[0] == HEADER and sum(line == HEADER for line in text) == 1
    assert len(text) == 1 + 4
    assert res["days"]["2019-03-02"]["pages"] == 2


def test_download_retries_with_backoff_then_falls_back(tmp_path):
    sleeps, seen = [], []

    def flaky(url, params):
        seen.append(url)
        if len(seen) <= 2:
            raise RuntimeError("portal timeout")
        return "\n".join([HEADER] + _csv_rows(1)) + "\n"

    res = C.download_trips(tmp_path, days=["2019-03-02"], fetch=flaky,
                           sleep=sleeps.append, retries=3, backoff_s=10)
    assert res["failed"] == [] and len(seen) == 3
    assert sleeps == [10, 20]

    def dead_primary(url, params):
        if C.DATASET in url:
            raise RuntimeError("down")
        return "\n".join([HEADER] + _csv_rows(1)) + "\n"

    res = C.download_trips(tmp_path, days=["2019-03-03"], fetch=dead_primary,
                           sleep=lambda s: None, retries=1)
    assert res["failed"] == []
    assert res["days"]["2019-03-03"]["dataset"] == C.FALLBACK_DATASET

    def dead(url, params):
        raise RuntimeError("down")

    res = C.download_trips(tmp_path, days=["2019-03-04"], fetch=dead,
                           sleep=lambda s: None, retries=1)
    assert res["failed"] == ["2019-03-04"]
    assert not (tmp_path / "2019-03-04.csv").exists()
    assert not (tmp_path / "2019-03-04.csv.part").exists()


def test_load_raw_trips_reads_day_files(tmp_path):
    (tmp_path / "2019-03-01.csv").write_text("\n".join([HEADER] + _csv_rows(2, "2019-03-01")) + "\n")
    (tmp_path / "2019-03-02.csv").write_text("\n".join([HEADER] + _csv_rows(1, "2019-03-02")) + "\n")
    df = C.load_raw_trips(tmp_path)
    assert list(df.columns) == C.COLUMNS and len(df) == 3
    assert pd.api.types.is_datetime64_any_dtype(df.trip_start_timestamp)
    assert df.trip_start_timestamp.iloc[2] == pd.Timestamp("2019-03-02 08:00")
    assert df.trip_seconds.dtype.kind == "f" and df.fare.iloc[0] == 9.25
    assert sorted(df.taxi_id.astype(str).unique()) == ["t0", "t1"]
    assert len(C.load_raw_trips(tmp_path, days=["2019-03-02"])) == 1


# ---------------------------------------------------------------- filters
def test_filter_trips_applies_every_rule_and_counts_steps():
    good = ["a", "2019-03-05 08:00", "2019-03-05 08:15", 600, 2.0, 8, 32, 9.25, 2.0]
    rows = [good,
            ["a", "2019-03-05 09:00", "2019-03-05 09:00", 60, 0.1, 1, 77, 2.5, None],  # edges kept
            ["b", "2019-03-05 08:00", "2019-03-05 08:15", 600, 2.0, 0, 32, 9.0, 0.0],   # area 0
            ["b", "2019-03-05 08:00", "2019-03-05 08:15", 600, 2.0, 8, 78, 9.0, 0.0],   # area 78
            ["b", "2019-03-05 08:00", "2019-03-05 08:15", 600, 2.0, None, 3, 9.0, 0.0],  # no area
            ["b", "2019-03-05 08:00", "2019-03-05 08:00", 59, 0.5, 8, 32, 5.0, 0.0],    # too short
            ["b", "2019-03-05 08:00", "2019-03-05 10:00", 7201, 20.0, 8, 32, 50.0, 0.0],  # too long
            ["b", "2019-03-05 08:00", "2019-03-05 08:15", 600, 0.09, 8, 32, 5.0, 0.0],  # too close
            ["b", "2019-03-05 08:00", "2019-03-05 09:00", 3600, 40.1, 8, 32, 90.0, 0.0],  # too far
            ["b", "2019-03-05 08:00", "2019-03-05 10:00", 7200, 1.0, 8, 32, 9.0, 0.0],  # 0.5 mph
            ["b", "2019-03-05 08:00", "2019-03-05 08:15", 600, 11.0, 8, 32, 30.0, 0.0],  # 66 mph
            ["b", "2019-03-05 08:00", "2019-03-05 08:15", 600, 2.0, 8, 32, 2.0, 0.0],   # cheap
            ["b", "2019-03-05 08:00", "2019-03-05 08:15", 600, 2.0, 8, 32, 301.0, 0.0],  # dear
            ["b", "2019-03-05 08:00", "2019-03-05 08:15", 600, 2.0, 8, 32, None, 0.0]]  # no fare
    kept, steps = C.filter_trips(_raw(rows))
    assert list(steps) == ["raw", "areas", "duration", "distance", "speed", "fare"]
    assert list(steps.values()) == [14, 11, 9, 7, 5, 2]
    assert len(kept) == 2
    first = kept.iloc[0]
    assert first.o == 7 and first.d == 31
    assert first.km == pytest.approx(2.0 * 1.60934)
    assert first.dur_min == pytest.approx(10.0)
    assert first.fare == pytest.approx(11.25)            # fare + tips
    assert kept.iloc[1].fare == pytest.approx(2.5)       # missing tip counts as 0
    assert kept.iloc[1].o == 0 and kept.iloc[1].d == 76


# ---------------------------------------------------------------- jitter
def _many_trips(n=3000, seed=1):
    r = np.random.default_rng(seed)
    start = T0 + pd.to_timedelta(r.integers(0, 7 * 96, n) * 15, unit="min")
    return _raw({"taxi_id": [f"x{i % 37}" for i in range(n)],
                 "trip_start_timestamp": start, "trip_end_timestamp": start,
                 "trip_seconds": r.integers(60, 3000, n), "trip_miles": r.uniform(0.2, 9, n).round(1),
                 "pickup_community_area": r.integers(1, 78, n),
                 "dropoff_community_area": r.integers(1, 78, n),
                 "fare": r.uniform(4, 40, n).round(2), "tips": 0.0})


def test_jitter_is_deterministic_per_trip_and_within_7_5_minutes():
    df = _many_trips()
    j = C.jitter_minutes(df)
    assert j.shape == (len(df),)
    assert (j >= -7.5).all() and (j <= 7.5).all()
    assert np.allclose(j, C.jitter_minutes(df.copy()))
    shuffled = df.sample(frac=1.0, random_state=3)
    assert np.allclose(C.jitter_minutes(shuffled), j[shuffled.index.to_numpy()])
    assert 3.5 < float(np.std(j)) < 5.0                  # uniform on 15 min: 4.33
    assert abs(float(np.mean(j))) < 0.5
    assert not np.allclose(j, C.jitter_minutes(df, seed=C.SEED + 1))


def test_pickup_times_are_jittered_and_end_is_start_plus_duration():
    df = _many_trips(500)
    kept, _ = C.filter_trips(df)
    out = C.add_pickup_times(kept)
    shift = (out.pickup_ts - out.trip_start_timestamp) / M
    assert (shift.abs() <= 7.5 + 1e-9).all()
    assert (out.pickup_ts.dt.minute % 15 != 0).mean() > 0.8   # off the quarter hours
    assert ((out.end_ts - out.pickup_ts) / M).to_numpy() == pytest.approx(out.dur_min.to_numpy())
    assert out.pickup_ts.dtype == "datetime64[ns]"


# ---------------------------------------------------------------- shifts
def test_shifts_split_at_gaps_over_3_hours():
    df = pd.concat([
        _trips("A", [(8 * H, 20, 5), (10 * H + 30 * M, 20, 6),       # ends 10:50
                     (13 * H + 50 * M, 20, 7),                       # gap 3h00: same shift
                     (17 * H + 11 * M, 20, 8)]),                     # gap 3h01 after 14:10
        _trips("B", [(9 * H, 30, 2)])])
    sh = C.infer_shifts(df)
    a = sh[sh.taxi_id == "A"].reset_index(drop=True)
    assert len(a) == 2 and len(sh[sh.taxi_id == "B"]) == 1
    assert a.start[0] == T0 + 8 * H - 10 * M                         # first pickup - 10 min
    assert a.end[0] == T0 + 14 * H + 10 * M                          # last drop-off
    assert a.start[1] == T0 + 17 * H + 1 * M
    assert a.first_node.tolist() == [5, 8] and a.n_trips.tolist() == [3, 1]


def test_overlapping_trips_keep_the_shift_running():
    # a long trip that overlaps the next ones: the gap is measured from the
    # latest drop-off so far, not from the previous trip's drop-off
    df = _trips("A", [(8 * H, 110, 1), (8 * H + 30 * M, 10, 2), (12 * H, 10, 3)])
    sh = C.infer_shifts(df)
    assert len(sh) == 1 and sh.end.iloc[0] == T0 + 12 * H + 10 * M


def test_long_shifts_are_split_at_the_largest_gap_and_capped_at_14_hours():
    legs = [(k * 30 * M, 20, 1) for k in range(40)]                  # 00:00 .. 19:50
    legs = [lg for lg in legs if not (9 * H < lg[0] < 11 * H)]        # one 2 h hole
    sh = C.infer_shifts(_trips("A", legs))
    assert len(sh) == 2
    assert sh.end.iloc[0] == T0 + 9 * H + 20 * M                     # split at the hole
    assert sh.start.iloc[1] == T0 + 11 * H - 10 * M
    # no hole at all: still split until every piece fits in 14 h
    dense = [(k * 25 * M, 20, 1) for k in range(80)]                  # 33 h of work
    sh = C.infer_shifts(_trips("B", dense))
    hours = ((sh.end - sh.start) / H).to_numpy()
    assert len(sh) >= 3 and (hours <= 14 + 1e-9).all()
    assert int(sh.n_trips.sum()) == 80


def test_week_hours_clip_shifts_at_week_boundaries():
    w0 = pd.Timestamp("2019-03-25")
    starts = pd.to_datetime(["2019-03-24 22:00", "2019-03-27 08:00",
                             "2019-03-31 23:00", "2019-04-02 08:00"])
    ends = pd.to_datetime(["2019-03-25 03:00", "2019-03-27 18:30",
                           "2019-04-01 05:00", "2019-04-02 12:00"])
    got = C.week_hours(starts, ends, w0)
    assert got == [(0.0, 3.0), (56.0, 66.5), (167.0, 168.0)]
    row = B.schedule_row(got)
    assert row.sum() * 5 / 60 == pytest.approx(3 + 10.5 + 1)


def test_groups_follow_weekly_hours_thresholds():
    got = C.group_of_hours(np.array([0.5, 20.0, 20.01, 39.99, 40.0, 61.0]))
    assert got.tolist() == [1, 1, 2, 2, 0, 0] and got.dtype == np.int8


@pytest.mark.parametrize("hours,arch", [
    ([6, 7, 8], 0), ([5.0], 0), ([8.99], 0), ([9.0, 12, 14.9], 1),
    ([15, 17, 19.5], 2), ([20, 22, 23], 3), ([4.9], 3),
    ([23.5, 0.5, 1.0], 3), ([22, 23, 0, 1, 2], 3), ([7, 7, 8, 21], 0)])
def test_archetype_comes_from_the_median_shift_start(hours, arch):
    assert C.archetype_of(hours) == arch


def test_stratified_sample_keeps_the_group_mix_and_is_deterministic():
    groups = np.repeat([0, 1, 2], [500, 300, 200])
    rng = np.random.default_rng(0)
    rng.shuffle(groups)
    pick = C.stratified_sample(groups, 200, seed=11)
    assert len(pick) == 200 and len(set(pick.tolist())) == 200
    assert np.bincount(groups[pick], minlength=3).tolist() == [100, 60, 40]
    assert np.array_equal(pick, C.stratified_sample(groups, 200, seed=11))
    assert not np.array_equal(pick, C.stratified_sample(groups, 200, seed=12))
    assert np.all(np.diff(pick) > 0)
    # largest remainder: 13/5/2 of 20, 7 picks -> 4.55, 1.75, 0.70 -> 4, 2, 1
    g = np.repeat([0, 1, 2], [13, 5, 2])
    assert np.bincount(g[C.stratified_sample(g, 7, seed=1)], minlength=3).tolist() == [4, 2, 1]
    with pytest.raises(ValueError):
        C.stratified_sample(g, 21, seed=1)


# ---------------------------------------------------------------- zones
def _square(x0, y0, side, n=1):
    t = np.linspace(0, 1, n + 1)[:-1]
    ring = ([[x0 + side * s, y0] for s in t] + [[x0 + side, y0 + side * s] for s in t]
            + [[x0 + side * (1 - s), y0 + side] for s in t] + [[x0, y0 + side * (1 - s)] for s in t])
    return ring + [ring[0]]


def _feature(area, name, geom):
    return {"type": "Feature", "geometry": geom,
            "properties": {"area_numbe": str(area), "area_num_1": str(area), "community": name}}


def test_area_names_are_title_case_with_chicago_spellings():
    assert C.area_name("NEAR NORTH SIDE") == "Near North Side"
    assert C.area_name("LOOP") == "Loop"
    assert C.area_name("OHARE") == "O'Hare"
    assert C.area_name("MCKINLEY PARK") == "McKinley Park"
    assert C.area_name("LAKE VIEW") == "Lake View"


def test_nodes_map_area_number_to_node_id_with_centroids_and_counts():
    big = _square(-87.70, 41.80, 0.02)
    tiny = _square(-87.60, 41.80, 0.001)
    areas = {"type": "FeatureCollection", "features": [
        _feature(2, "LOOP", {"type": "Polygon", "coordinates": [_square(-87.64, 41.87, 0.01)]}),
        _feature(1, "OHARE", {"type": "MultiPolygon", "coordinates": [[big], [tiny]]}),
        _feature(3, "NEAR NORTH SIDE", {"type": "Polygon", "coordinates": [_square(-87.64, 41.89, 0.01)]})]}
    trips = pd.DataFrame({"o": [0, 0, 1], "d": [2, 0, 1]})
    nodes, zones, bbox = C.nodes_and_zones(areas, trips, n_areas=3)
    assert nodes.node_id.tolist() == [0, 1, 2]
    assert nodes.name.tolist() == ["O'Hare", "Loop", "Near North Side"]
    assert nodes.trips.tolist() == [3, 2, 1]                     # pickups + drop-offs
    # a MultiPolygon's node sits at the centroid of its largest polygon
    assert nodes.lat[0] == pytest.approx(41.81) and nodes.lon[0] == pytest.approx(-87.69)
    assert nodes.lat[1] == pytest.approx(41.875) and nodes.lon[1] == pytest.approx(-87.635)
    assert [f["properties"]["node_id"] for f in zones["features"]] == [0, 1, 2]
    assert [f["properties"]["name"] for f in zones["features"]] == nodes.name.tolist()
    assert bbox == pytest.approx([-87.70, 41.80, -87.599, 41.90])
    with pytest.raises(ValueError):
        C.nodes_and_zones(areas, trips, n_areas=4)


def test_centroid_is_area_weighted_and_ignores_holes_side():
    outer = _square(0.0, 0.0, 4.0)
    hole = _square(0.0, 0.0, 2.0)[::-1]                          # lower-left quarter
    lat, lon = C.geometry_centroid({"type": "Polygon", "coordinates": [outer, hole]})
    # 16 - 4 = 12 units; centroid (2*16 - 1*4) / 12 = 28/12 on both axes
    assert lon == pytest.approx(28 / 12) and lat == pytest.approx(28 / 12)


def _max_dist_to_outline(points, ring) -> float:
    """Largest distance from any point to the nearest segment of `ring`."""
    p = np.asarray(points, float)[:, None, :]
    a = np.asarray(ring[:-1], float)[None, :, :]
    b = np.asarray(ring[1:], float)[None, :, :]
    ab = b - a
    t = np.clip(((p - a) * ab).sum(-1) / np.maximum((ab * ab).sum(-1), 1e-30), 0, 1)
    d = np.linalg.norm(p - (a + t[..., None] * ab), axis=-1)
    return float(d.min(axis=1).max())


def test_simplified_rings_stay_valid_closed_and_small():
    th = np.linspace(0, 2 * np.pi, 2001)[:-1]
    circle = [[-87.65 + 0.02 * math.cos(t), 41.88 + 0.02 * math.sin(t)] for t in th]
    circle.append(circle[0])
    s = C.simplify_ring(circle, 0.0005)
    assert 4 <= len(s) < 120 and s[0] == s[-1]
    orig = {tuple(p) for p in circle}
    assert all(tuple(p) in orig for p in s)
    # every original point stays within the tolerance of the simplified outline
    assert _max_dist_to_outline(circle, s) <= 0.0005 + 1e-12
    # a ring smaller than the tolerance keeps at least 4 points and stays closed
    t = C.simplify_ring(_square(-87.6, 41.8, 0.0001, n=5), 0.0005)
    assert len(t) >= 4 and t[0] == t[-1]


def test_simplify_geometry_drops_collapsed_holes_and_specks_only():
    outer = _square(-87.70, 41.80, 0.05, n=50)
    speck_hole = _square(-87.66, 41.84, 0.0001, n=3)[::-1]
    real_hole = _square(-87.69, 41.81, 0.01, n=20)[::-1]
    speck = _square(-87.60, 41.80, 0.0001, n=3)
    geom = {"type": "MultiPolygon", "coordinates": [[outer, speck_hole, real_hole], [speck]]}
    out = C.simplify_geometry(geom, 0.0005)
    rings = [r for poly in out["coordinates"] for r in poly]
    assert all(B._ring_ok(r) and r[0] == r[-1] for r in rings)
    assert len(out["coordinates"]) == 1 and len(out["coordinates"][0]) == 2
    assert len(out["coordinates"][0][0]) == 5                    # square: 4 corners + close


def test_point_in_zone_with_holes_and_nearest_fallback():
    z0 = {"type": "Polygon", "coordinates": [_square(0, 0, 4), _square(1, 1, 1)[::-1]]}
    z1 = {"type": "Polygon", "coordinates": [_square(5, 0, 2)]}
    zones = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"node_id": 0, "name": "a"}, "geometry": z0},
        {"type": "Feature", "properties": {"node_id": 1, "name": "b"}, "geometry": z1}]}
    assert C.point_in_geometry(0.5, 0.5, z0) and not C.point_in_geometry(1.5, 1.5, z0)
    assert C.point_in_geometry(1.0, 6.0, z1) and not C.point_in_geometry(1.0, 4.5, z1)
    node_lat, node_lon = [2.0, 1.0], [2.0, 6.0]
    assert C.zone_of_point(0.5, 0.5, zones, node_lat, node_lon) == 0
    assert C.zone_of_point(1.0, 6.0, zones, node_lat, node_lon) == 1
    assert C.zone_of_point(1.0, 4.6, zones, node_lat, node_lon) == 1   # outside: nearest
    assert C.zone_of_point(1.5, 1.5, zones, node_lat, node_lon) == 0   # in the hole: nearest


def test_places_list_matches_the_spec():
    names = [p[0] for p in C.PLACES]
    assert len(C.PLACES) >= 10 and len(set(names)) == len(names)
    assert {"Willis Tower", "O'Hare Airport", "Midway Airport", "Navy Pier"} <= set(names)
    assert {p[3] for p in C.PLACES} <= B.PLACE_KINDS


# ---------------------------------------------------------------- end to end
GRID = dict(lon0=-87.94, lon1=-87.52, lat0=41.64, lat1=42.02, rows=7, cols=11)
SPECIAL = {8: "NEAR NORTH SIDE", 32: "LOOP", 76: "OHARE", 54: "RIVERDALE"}
KINDS = {"full": ([0, 1, 2, 3, 4, 5], 6.0, 16.5),     # ~65 h, mornings
         "part": ([4, 5, 6], 18.0, 22.0),              # ~13 h, evenings
         "mid": ([0, 1, 2, 3, 4], 10.0, 16.0),         # ~32 h, days
         "night": ([0, 1, 2, 3, 4], 21.0, 28.0)}       # ~37 h, nights past midnight


def _grid_areas():
    g = GRID
    dlon = (g["lon1"] - g["lon0"]) / g["cols"]
    dlat = (g["lat1"] - g["lat0"]) / g["rows"]
    feats = []
    for r in range(g["rows"]):
        for c in range(g["cols"]):
            a = r * g["cols"] + c + 1
            x0, y0 = g["lon0"] + c * dlon, g["lat0"] + r * dlat
            t = np.linspace(0, 1, 31)[:-1]
            ring = ([[x0 + dlon * s, y0] for s in t] + [[x0 + dlon, y0 + dlat * s] for s in t]
                    + [[x0 + dlon * (1 - s), y0 + dlat] for s in t]
                    + [[x0, y0 + dlat * (1 - s)] for s in t])
            ring.append(ring[0])
            feats.append(_feature(a, SPECIAL.get(a, f"AREA {a}"),
                                  {"type": "MultiPolygon", "coordinates": [[ring]]}))
    return {"type": "FeatureCollection", "features": feats}


def _grid_node(lat, lon):
    g = GRID
    col = int((lon - g["lon0"]) / ((g["lon1"] - g["lon0"]) / g["cols"]))
    row = int((lat - g["lat0"]) / ((g["lat1"] - g["lat0"]) / g["rows"]))
    return row * g["cols"] + col


def _synthetic_month(n_per_kind=9, seed=5):
    """Four kinds of taxi working regular shifts all March, in the portal format."""
    r = np.random.default_rng(seed)
    rows, homes = [], {}
    days = pd.date_range("2019-03-01", "2019-03-31")
    for k, (kind, (dows, h0, h1)) in enumerate(KINDS.items()):
        for i in range(n_per_kind):
            tid = f"{kind}{i:02d}" + "f" * 20
            home = 1 + (k * n_per_kind + i) * 2 % 77
            homes[tid] = home
            for day in days:
                if day.dayofweek not in dows:
                    continue
                t = day + pd.Timedelta(hours=h0) + pd.Timedelta(minutes=float(r.uniform(0, 5)))
                stop = day + pd.Timedelta(hours=h1)
                o = home
                while t < stop:
                    dur = float(r.uniform(8, 25))
                    d = int(r.integers(1, 78))
                    miles = round(max(0.4, dur / 60 * float(r.uniform(10, 20))), 1)
                    fare = round(3.25 + 2.25 * miles + 0.33 * dur, 2)
                    rows.append([tid, t.round("15min"), (t + pd.Timedelta(minutes=dur)).round("15min"),
                                 int(round(dur * 60)), miles, o, d, fare, float(r.choice([0, 2, 3]))])
                    t = t + pd.Timedelta(minutes=dur + float(r.uniform(2, 15)))
                    o = d
    junk = [["junk", "2019-03-12 08:00", "2019-03-12 08:15", 600, 2.0, None, 3, 9.0, 0.0],
            ["junk", "2019-03-12 08:00", "2019-03-12 08:15", 600, 2.0, 78, 3, 9.0, 0.0],
            ["junk", "2019-03-12 08:00", "2019-03-12 08:00", 30, 0.5, 8, 3, 5.0, 0.0],
            ["junk", "2019-03-12 08:00", "2019-03-12 08:15", 600, 0.0, 8, 3, 5.0, 0.0],
            ["junk", "2019-03-12 08:00", "2019-03-12 08:15", 600, 30.0, 8, 3, 70.0, 0.0],
            ["junk", "2019-03-12 08:00", "2019-03-12 08:15", 600, 2.0, 8, 3, 1.0, 0.0]]
    return _raw(rows + junk), homes


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory):
    raw, homes = _synthetic_month()
    areas = _grid_areas()
    path = C.build_from_frames(raw, areas, tmp_path_factory.mktemp("chi") / "chicago",
                               n_drivers=12)
    return {"raw": raw, "homes": homes, "areas": areas, "path": path,
            "bundle": B.load_bundle_from_path(path)}


def test_synthetic_month_builds_a_valid_bundle(synthetic):
    assert B.validate_bundle(synthetic["path"]) == []
    m = synthetic["bundle"].meta
    assert m["id"] == "chicago" and m["kind"] == "real" and m["pipeline"] == "bundle"
    assert m["n_nodes"] == 77 and m["timezone"] == "America/Chicago"
    assert m["train_week"] == ["2019-03-18", "2019-03-25"]
    assert m["test_week"] == ["2019-03-25", "2019-04-01"]
    assert m["epoch"] == "2019-03-01T00:00:00" and m["data_end"] == "2019-04-01"
    assert m["tariff"] == {"base": 3.25, "per_km": 1.40, "per_min": 0.33, "min_fare": 5.0,
                           "driver_share": 0.75}
    assert m["config_overrides"] == {"utility.max_pickup_km": 8.0}
    assert m["grid_rotation_deg"] == 0.0 and m["fare_per_km"] > 0
    assert m["bbox"] == pytest.approx([-87.94, 41.64, -87.52, 42.02])
    assert m["bbox"][0] < m["center"][1] < m["bbox"][2]
    assert m["bbox"][1] < m["center"][0] < m["bbox"][3]
    assert m["fleet"]["n_drivers"] == 12 and "Taxi ID" in m["fleet"]["source"]
    assert len(m["limitations"]) >= 4 and all(isinstance(s, str) for s in m["limitations"])
    st = m["stats"]
    raw = synthetic["raw"]
    assert st["trips_raw"] == len(raw)
    assert st["trips_kept"] == len(raw) - 6
    assert st["trips_after_areas"] == len(raw) - 2
    assert st["taxis_seen"] == 36 and st["taxis_in_both_weeks"] == 36
    assert st["trips_in_tables"] == st["trips_kept"]
    # airport queues: shift starts at O'Hare are counted and explained
    fl = synthetic["bundle"].fleet()
    assert st["fleet_homes_ohare"] == int((fl.home_node == 75).sum())
    assert 0 <= st["ohare_pickup_share_test_week_pct"] <= 100
    assert 0 <= st["ohare_shift_start_share_pct"] <= 100
    assert any("O'Hare" in s for s in m["limitations"])


def test_synthetic_nodes_zones_and_places(synthetic):
    b = synthetic["bundle"]
    assert b.nodes.name[75] == "O'Hare" and b.nodes.name[31] == "Loop"
    assert b.nodes.name[7] == "Near North Side" and b.nodes.name[0] == "Area 1"
    raw = synthetic["raw"]
    ok = raw.taxi_id != "junk"
    expected = (np.bincount(raw.pickup_community_area[ok].astype(int) - 1, minlength=77)
                + np.bincount(raw.dropoff_community_area[ok].astype(int) - 1, minlength=77))
    assert b.nodes.trips.tolist() == expected.tolist()
    feats = b.zones["features"]
    assert len(feats) == 77
    assert all(len(f["geometry"]["coordinates"][0][0]) == 5 for f in feats)
    assert (synthetic["path"] / "zones.geojson").stat().st_size < 100_000
    assert len(b.places) == len(C.PLACES)
    for p in b.places:
        assert p["node_id"] == _grid_node(p["lat"], p["lon"]), p["name"]


def test_synthetic_fleet_has_real_schedules(synthetic):
    fl = synthetic["bundle"].fleet()
    assert fl.n == 12 and fl.names == people.driver_names("chicago", 12)
    assert np.bincount(fl.group, minlength=3).tolist() == [3, 3, 6]
    hours = fl.online_test.sum(axis=1) * 5 / 60
    assert np.allclose(fl.target_hours, hours)
    assert (fl.online_train.sum(axis=1) * 5 / 60 >= 2).all()
    assert set(fl.archetype[fl.group == 0].tolist()) == {0}       # mornings
    assert set(fl.archetype[fl.group == 1].tolist()) == {2}       # evenings
    assert set(fl.archetype[fl.group == 2].tolist()) <= {1, 3}    # days or nights
    assert "Taxi ID" in fl.source


def test_fleet_homes_are_each_taxis_usual_first_pickup(synthetic):
    kept, _ = C.filter_trips(synthetic["raw"])
    shifts = C.infer_shifts(C.add_pickup_times(kept))
    fleet, info = C.build_fleet(shifts, n_drivers=12)
    assert len(info["taxis"]) == 12
    homes = synthetic["homes"]
    assert fleet.home_node.tolist() == [homes[t] - 1 for t in info["taxis"]]
    again, info2 = C.build_fleet(shifts, n_drivers=12)
    assert info2["taxis"] == info["taxis"]
    assert np.array_equal(again.online_test, fleet.online_test)
    assert info["pool_group_counts"] == [9, 9, 18]


def test_synthetic_scenario_runs_with_a_sensible_load(synthetic):
    from fairfare.sim import adapter as A
    b = synthetic["bundle"]
    sc = A.build_scenario(b, A.make_config(b.meta), "test")
    assert sc.drivers.n == 12 and sc.requests.n > 0
    assert 0.3 < sc.offered_load < 0.9


def test_chicago_is_a_registered_city():
    from fairfare import cities
    assert cities.BUILDERS["chicago"] == "build_chicago_bundle"
    assert callable(C.build_chicago_bundle)


# ---------------------------------------------------------------- network
@pytest.mark.network
@pytest.mark.skipif(os.environ.get("FAIRFARE_NETWORK") != "1",
                    reason="set FAIRFARE_NETWORK=1 to query the Chicago portal")
def test_portal_returns_the_expected_columns():
    import io
    q = C.window_query("2019-03-05T08:00:00", "2019-03-05T08:15:00", limit=3)
    text = C.fetch_text(C.trips_url(C.DATASET), q)
    df = pd.read_csv(io.StringIO(text))
    assert list(df.columns) == C.COLUMNS and len(df) == 3


# ---------------------------------------------------------------- built bundle
BUILT = paths.bundle_dir("chicago")


@pytest.mark.data
@pytest.mark.skipif(not (BUILT / "meta.json").exists(), reason="Chicago bundle not built")
def test_built_chicago_bundle_is_valid_and_runs():
    from fairfare.sim import adapter as A

    assert B.validate_bundle(BUILT) == []
    b = B.load_bundle("chicago")
    m = b.meta
    assert b.n_nodes == 77 and len(b.nodes) == 77
    assert {"Loop", "O'Hare", "Near North Side"} <= set(b.nodes.name)
    fl = b.fleet()
    assert fl.n == 200 and set(np.unique(fl.group).tolist()) == {0, 1, 2}
    trips = b.trips()
    t0, t1 = pd.Timestamp(m["test_week"][0]), pd.Timestamp(m["test_week"][1])
    r0 = pd.Timestamp(m["train_week"][0])
    assert ((trips.pickup_ts >= t0) & (trips.pickup_ts < t1)).sum() > 0
    assert ((trips.pickup_ts >= r0) & (trips.pickup_ts < t0)).sum() > 0
    st = m["stats"]
    assert st["trips_raw"] >= st["trips_kept"] > 0
    assert st["taxis_seen"] >= st["taxis_in_both_weeks"] >= 200
    assert (BUILT / "zones.geojson").stat().st_size < 650_000
    assert len(b.places) >= 16
    sc = A.build_scenario(b, A.make_config(m), "test")
    assert sc.drivers.n == 200
    assert 0.3 < sc.offered_load < 0.9
