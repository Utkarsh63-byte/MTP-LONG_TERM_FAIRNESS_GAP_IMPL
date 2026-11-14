"""A tiny synthetic city for fast tests (6 zones, 2 weeks, 12 drivers).

Every test suite can build it in about a second, so tests never need a real
download. It goes through the same `build_bundle` path as the real cities.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

from .bundle import Fleet, build_bundle, schedule_row

NAMES = ["Central", "Riverside", "Market", "Station", "Airport", "Harbour"]
POP = np.array([0.30, 0.15, 0.20, 0.15, 0.10, 0.10])


def _square(lat, lon, half_lat, half_lon):
    ring = [[lon - half_lon, lat - half_lat], [lon + half_lon, lat - half_lat],
            [lon + half_lon, lat + half_lat], [lon - half_lon, lat + half_lat],
            [lon - half_lon, lat - half_lat]]
    return {"type": "Polygon", "coordinates": [ring]}


def _hav(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def make_tiny_bundle(out_dir, seed: int = 7, trips_per_day: int = 420) -> Path:
    rng = np.random.default_rng(seed)
    lat0, lon0 = 10.0, 20.0
    dlat = 0.018
    dlon = 0.018 / math.cos(math.radians(lat0))
    coords = [(lat0 + r * dlat, lon0 + c * dlon) for r in range(2) for c in range(3)]
    K = len(coords)
    nodes = pd.DataFrame({"node_id": np.arange(K), "name": NAMES,
                          "lat": [c[0] for c in coords],
                          "lon": [c[1] for c in coords],
                          "trips": np.zeros(K, np.int64)})
    zones = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"node_id": i, "name": NAMES[i]},
         "geometry": _square(coords[i][0], coords[i][1], dlat / 2, dlon / 2)}
        for i in range(K)]}

    epoch = pd.Timestamp("2024-01-01")          # a Monday
    hour_w = np.array([2, 1, 1, 1, 1, 2, 4, 7, 9, 7, 5, 5, 6, 5, 5, 6, 7, 9, 9,
                       7, 6, 5, 4, 3], float)
    hour_w /= hour_w.sum()
    rows = []
    for day in range(14):
        n_day = rng.poisson(trips_per_day)
        hours = rng.choice(24, size=n_day, p=hour_w)
        mins = rng.uniform(0, 60, n_day)
        o = rng.choice(K, size=n_day, p=POP)
        d = rng.choice(K, size=n_day, p=POP)
        weekend = (epoch + pd.Timedelta(days=day)).dayofweek >= 5
        for h, m, a, b in zip(hours, mins, o, d):
            if a == b:
                km = 0.8 * rng.uniform(0.7, 1.3)
            else:
                km = 1.3 * _hav(*coords[a], *coords[b]) + 0.3
            peak = h in (7, 8, 17, 18)
            speed = (30.0 if h < 6 or h >= 22 else 16.0 if peak else 22.0)
            if weekend:
                speed *= 1.2
            dur = km / speed * 60.0 * rng.lognormal(0.0, 0.12) + 1.0
            fare = 3.0 + 1.6 * km + rng.uniform(0, 1)
            rows.append((epoch + pd.Timedelta(days=day, hours=int(h), minutes=float(m)),
                         a, b, km, dur, fare))
    trips = pd.DataFrame(rows, columns=["pickup_ts", "o", "d", "km", "dur_min", "fare"])
    counts = np.bincount(trips.o, minlength=K) + np.bincount(trips.d, minlength=K)
    nodes["trips"] = counts

    # 5 full-time drivers (Mon-Fri 08-18), 7 part-time (three evenings 18-22)
    rows_on, group, arch, home = [], [], [], []
    for v in range(12):
        if v < 5:
            shifts = [(d * 24 + 8, d * 24 + 18) for d in range(5)]
            group.append(0)
            arch.append(1)
        else:
            days = [(v + k) % 7 for k in range(3)]
            shifts = [(d * 24 + 18, d * 24 + 22) for d in days]
            group.append(1)
            arch.append(2)
        rows_on.append(schedule_row(shifts))
        home.append(v % K)
    online = np.stack(rows_on)
    fleet = Fleet(group=np.array(group, np.int8), home_node=np.array(home, np.int16),
                  online_test=online, online_train=online.copy(),
                  target_hours=online.sum(axis=1) * 5 / 60.0,
                  archetype=np.array(arch, np.int8),
                  names=[f"Driver {i + 1}" for i in range(12)],
                  source="synthetic test fleet")
    places = [{"name": f"{NAMES[i % K]} {kind.title()}",
               "lat": coords[i % K][0] + 0.002 * (i // K),
               "lon": coords[i % K][1] + 0.002 * (i // K),
               "node_id": i % K, "kind": kind}
              for i, kind in enumerate(["landmark", "station", "shopping", "business",
                                        "airport", "park", "university", "hospital",
                                        "stadium", "landmark"])]
    lats = [c[0] for c in coords]
    lons = [c[1] for c in coords]
    meta = {
        "id": "tiny", "name": "Tiny Town", "country": "Testland", "kind": "synthetic",
        "pipeline": "bundle", "source": "fairfare.testing (synthetic)",
        "source_url": "", "description": "A six-zone test city.",
        "currency": "$", "currency_code": "USD", "timezone": "UTC",
        "epoch": "2024-01-01T00:00:00", "data_start": "2024-01-01",
        "data_end": "2024-01-15", "train_week": ["2024-01-01", "2024-01-08"],
        "test_week": ["2024-01-08", "2024-01-15"], "slot_minutes": 5,
        "center": [float(np.mean(lats)), float(np.mean(lons))], "zoom": 13,
        "bbox": [min(lons) - 0.02, min(lats) - 0.02, max(lons) + 0.02, max(lats) + 0.02],
        "grid_rotation_deg": 0.0, "fare_per_km": None,
        "tariff": {"base": 3.0, "per_km": 1.6, "per_min": 0.2, "min_fare": 4.0},
        "config_overrides": {"utility.max_pickup_km": 6.0},
        "fleet": {"n_drivers": 12, "source": "synthetic test fleet"},
        "limitations": ["Test fixture only."]}
    return build_bundle(meta, nodes, zones, places, trips, fleet, out_dir)
