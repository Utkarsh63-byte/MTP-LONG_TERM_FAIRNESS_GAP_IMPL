"""New York City bundle, made from the research cache (read-only).

The tables are copied byte-for-byte from ``../cache`` so the app's New York
is the thesis's New York. The scenario itself is built by the research
pipeline (``meta.pipeline == "research"``), so no trip log or fleet is stored.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .. import paths
from ..bundle import write_bundle, validate_bundle
from . import nearest_node, unique_names

# Approximate neighbourhood centres, used only to give the grid cells names.
NEIGHBOURHOODS = [
    ("Battery Park City", 40.7115, -74.0160), ("Financial District", 40.7075, -74.0090),
    ("Tribeca", 40.7163, -74.0086), ("Civic Center", 40.7135, -74.0030),
    ("Chinatown", 40.7158, -73.9970), ("Two Bridges", 40.7105, -73.9900),
    ("Lower East Side", 40.7180, -73.9843), ("SoHo", 40.7233, -74.0030),
    ("Nolita", 40.7230, -73.9955), ("Hudson Square", 40.7265, -74.0075),
    ("West Village", 40.7358, -74.0036), ("Greenwich Village", 40.7336, -73.9990),
    ("NoHo", 40.7275, -73.9925), ("East Village", 40.7265, -73.9840),
    ("Alphabet City", 40.7250, -73.9780), ("Meatpacking District", 40.7410, -74.0070),
    ("Chelsea", 40.7465, -74.0014), ("Flatiron", 40.7410, -73.9897),
    ("Union Square", 40.7359, -73.9911), ("Gramercy", 40.7368, -73.9845),
    ("Stuyvesant Town", 40.7316, -73.9780), ("Kips Bay", 40.7420, -73.9790),
    ("Murray Hill", 40.7479, -73.9757), ("NoMad", 40.7450, -73.9880),
    ("Koreatown", 40.7478, -73.9866), ("Garment District", 40.7536, -73.9900),
    ("Hudson Yards", 40.7539, -74.0016), ("Hell's Kitchen", 40.7638, -73.9918),
    ("Theater District", 40.7590, -73.9865), ("Midtown", 40.7549, -73.9840),
    ("Midtown East", 40.7540, -73.9720), ("Turtle Bay", 40.7530, -73.9680),
    ("Sutton Place", 40.7580, -73.9620), ("Tudor City", 40.7490, -73.9710),
    ("Columbus Circle", 40.7681, -73.9819), ("Lincoln Square", 40.7740, -73.9850),
    ("Upper West Side", 40.7870, -73.9754), ("Manhattan Valley", 40.7980, -73.9650),
    ("Morningside Heights", 40.8100, -73.9620), ("Lenox Hill", 40.7660, -73.9600),
    ("Upper East Side", 40.7736, -73.9566), ("Yorkville", 40.7760, -73.9490),
    ("Carnegie Hill", 40.7840, -73.9550), ("Central Park", 40.7829, -73.9654),
    ("East Harlem", 40.7957, -73.9389), ("Harlem", 40.8116, -73.9465),
    ("Manhattanville", 40.8160, -73.9560), ("Hamilton Heights", 40.8240, -73.9490),
    ("Sugar Hill", 40.8290, -73.9420), ("Washington Heights", 40.8417, -73.9394),
    ("Hudson Heights", 40.8530, -73.9370), ("Roosevelt Island", 40.7620, -73.9510),
    ("Williamsburg", 40.7081, -73.9571), ("Greenpoint", 40.7300, -73.9540),
    ("Long Island City", 40.7447, -73.9485), ("Hunters Point", 40.7420, -73.9560),
    ("Queensbridge", 40.7560, -73.9420), ("Astoria", 40.7644, -73.9235),
    ("DUMBO", 40.7033, -73.9881), ("North Williamsburg", 40.7190, -73.9575),
    ("South Williamsburg", 40.7035, -73.9600), ("East Williamsburg", 40.7140, -73.9390),
    ("Brooklyn Navy Yard", 40.7005, -73.9720), ("McCarren Park", 40.7215, -73.9505),
    ("Dutch Kills", 40.7505, -73.9375), ("Ravenswood", 40.7615, -73.9375),
    ("Bryant Park", 40.7536, -73.9832), ("Riverside South", 40.7770, -73.9890),
    ("Central Harlem", 40.8050, -73.9450), ("Strivers' Row", 40.8180, -73.9440),
    ("Bloomingdale", 40.7990, -73.9690), ("Fort Washington", 40.8470, -73.9420),
]

PLACES = [
    ("Times Square", 40.7580, -73.9855, "landmark"),
    ("Grand Central Terminal", 40.7527, -73.9772, "station"),
    ("Penn Station", 40.7506, -73.9935, "station"),
    ("Empire State Building", 40.7484, -73.9857, "landmark"),
    ("Columbus Circle", 40.7681, -73.9819, "landmark"),
    ("Wall Street", 40.7060, -74.0090, "business"),
    ("Union Square", 40.7359, -73.9911, "park"),
    ("Washington Square Park", 40.7308, -73.9973, "park"),
    ("Rockefeller Center", 40.7587, -73.9787, "business"),
    ("The Met", 40.7794, -73.9632, "landmark"),
    ("Columbia University", 40.8075, -73.9626, "university"),
    ("Chelsea Market", 40.7424, -74.0060, "shopping"),
    ("One World Trade Center", 40.7127, -74.0134, "landmark"),
    ("Apollo Theater", 40.8100, -73.9500, "landmark"),
    ("Lincoln Center", 40.7725, -73.9835, "landmark"),
    ("Madison Square Garden", 40.7505, -73.9934, "stadium"),
    ("Port Authority Bus Terminal", 40.7570, -73.9903, "station"),
    ("NYU Langone Hospital", 40.7421, -73.9739, "hospital"),
    ("Mount Sinai Hospital", 40.7900, -73.9526, "hospital"),
    ("Hudson Yards", 40.7539, -74.0016, "business"),
    ("SoHo shops", 40.7233, -74.0030, "shopping"),
    ("New York University", 40.7295, -73.9965, "university"),
    ("Bethesda Terrace, Central Park", 40.7740, -73.9708, "park"),
]


def _cell_polygon(row: int, col: int, d) -> dict:
    lat0 = d.lat_min + row * d.grid_deg
    lon0 = d.lon_min + col * d.grid_deg
    lat1, lon1 = lat0 + d.grid_deg, lon0 + d.grid_deg
    ring = [[lon0, lat0], [lon1, lat0], [lon1, lat1], [lon0, lat1], [lon0, lat0]]
    return {"type": "Polygon", "coordinates": [[[round(x, 6), round(y, 6)] for x, y in ring]]}


def _zone_name(lat: float, lon: float) -> str:
    from . import haversine_km
    return min(NEIGHBOURHOODS, key=lambda n: haversine_km(lat, lon, n[1], n[2]))[0]


def build_nyc_bundle(out_dir=None, research_root=None) -> Path:
    from ltf.config import Config
    from ltf.utility import calibrate_fare_per_km

    root = Path(research_root) if research_root is not None else paths.RESEARCH_ROOT
    cache = root / "cache"
    out_dir = Path(out_dir) if out_dir is not None else paths.bundle_dir("nyc")
    cfg = Config()
    d = cfg.data

    raw_nodes = pd.read_csv(cache / "nodes.csv")
    K = len(raw_nodes)
    names = unique_names([_zone_name(a, b) for a, b in zip(raw_nodes.lat, raw_nodes.lon)],
                         raw_nodes.lat, raw_nodes.lon)
    nodes = pd.DataFrame({"node_id": raw_nodes.node_id.astype(int), "name": names,
                          "lat": raw_nodes.lat, "lon": raw_nodes.lon,
                          "trips": raw_nodes.trips.astype(np.int64)})
    zones = {"type": "FeatureCollection", "features": [
        {"type": "Feature",
         "properties": {"node_id": int(i), "name": names[i]},
         "geometry": _cell_polygon(int(raw_nodes.cell_row[i]), int(raw_nodes.cell_col[i]), d)}
        for i in range(K)]}
    places = [{"name": n, "lat": la, "lon": lo, "kind": kind,
               "node_id": nearest_node(la, lo, nodes.lat, nodes.lon)}
              for n, la, lo, kind in PLACES]

    dist = np.load(cache / "distance.npz")
    world = np.load(cache / "traveltime.npz")
    train = np.load(cache / "traveltime_train.npz")
    tables = {"dist": dist["dist"], "dist_source": dist["source"],
              "dist_n_obs": dist["n_obs"], "intra": dist["intra"]}
    for k in ("tau", "tau_bar", "c", "level", "n_obs", "city_speed", "city_mult"):
        tables[k] = world[k]
        tables[k + "_train"] = train[k]
    dem = np.load(cache / "demand.npz")
    demand = {k: dem[k] for k in ("od", "org", "hours", "hour_of_day", "is_weekend")}

    # fare per km exactly as ltf.sim.scenario.build_scenario measures it
    trips = pd.read_parquet(cache / "trips.parquet", columns=["km", "fare", "pickup_ts"])
    fpk = calibrate_fare_per_km(trips.sample(min(500_000, len(trips)), random_state=0))
    p = cfg.protocol
    in_test = (trips.pickup_ts >= p.test_start) & (trips.pickup_ts < p.test_end)
    in_train = (trips.pickup_ts >= p.sim_train_start) & (trips.pickup_ts < p.sim_train_end)
    stats = {"trips_kept": int(len(trips)), "trips_test_week": int(in_test.sum()),
             "trips_train_week": int(in_train.sum()),
             "od_pairs_observed_pct": round(100.0 * float((tables["dist_source"] == 0).mean()), 2),
             "tt_direct_cells_pct": round(100.0 * float((tables["level"] == 0).mean()), 2)}
    audit = root / "dataset" / "documentation" / "dataset_audit.json"
    if audit.exists():
        a = json.loads(audit.read_text())
        if "raw_rows" in a:
            stats["trips_raw"] = int(a["raw_rows"])
    del trips

    w = nodes.trips.to_numpy(float)
    meta = {
        "id": "nyc", "name": "New York City", "country": "USA", "kind": "real",
        "pipeline": "research",
        "source": "NYC TLC Yellow Taxi Trip Records, March 2016 (the thesis data)",
        "source_url": "https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page",
        "description": ("Manhattan yellow-taxi trips from March 2016, the city the thesis "
                        "was done on. The app runs exactly the research scenario here."),
        "currency": "$", "currency_code": "USD", "timezone": "America/New_York",
        "epoch": "2016-03-01T00:00:00", "data_start": "2016-03-01",
        "data_end": "2016-04-01",
        "train_week": [p.sim_train_start, p.sim_train_end],
        "test_week": [p.test_start, p.test_end],
        "slot_minutes": cfg.time.slot_minutes, "n_nodes": K,
        "center": [round(float(np.average(nodes.lat, weights=w)), 5),
                   round(float(np.average(nodes.lon, weights=w)), 5)],
        "zoom": 12.3,
        "bbox": [d.lon_min, d.lat_min, d.lon_max, d.lat_max],
        "grid_rotation_deg": d.manhattan_rotation_deg,
        "fare_per_km": float(fpk),
        # app tariff; drivers keep 75% of the fare (a typical ride-app commission of 25%)
        "tariff": {"base": 2.5, "per_km": 1.55, "per_min": 0.3, "min_fare": 3.0,
                   "driver_share": 0.75},
        "config_overrides": {},
        "fleet": {"n_drivers": cfg.driver.n_drivers,
                  "source": "simulated by the research driver model (the taxi data has no driver id)"},
        "stats": stats,
        "limitations": [
            "The taxi data has no driver id, so the drivers and their shifts are simulated "
            "by the research driver model.",
            "Zones are the research's 1.1 km grid cells; their names are the nearest "
            "neighbourhood, not official boundaries.",
            "Requests are a thinned sample of real 2016 trips, sized so the fleet faces "
            "about 60% load.",
            "Cars move along simple straight-line paths on the map; travel times come from "
            "the trip data.",
        ],
    }
    write_bundle(out_dir, meta, nodes, zones, places, tables, demand)
    problems = validate_bundle(out_dir)
    if problems:
        raise ValueError("NYC bundle failed validation:\n  " + "\n  ".join(problems))
    return out_dir
