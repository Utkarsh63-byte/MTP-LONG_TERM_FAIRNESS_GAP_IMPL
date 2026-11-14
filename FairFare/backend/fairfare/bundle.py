"""City bundles: one folder per city holding everything the app and the
research code need (see docs/CONTRACTS.md, section 2).

The travel tables are produced by the *research* builders
(``ltf.data.graph.build_graph`` and ``ltf.data.traveltime.build``) with their
cache writes blocked, so every city is estimated exactly the way New York was.
"""
from __future__ import annotations

import json
import math
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import paths

SLOT_MINUTES = 5
WEEK_SLOTS = 7 * 24 * 60 // SLOT_MINUTES          # 2016
GROUP_FULL_TIME, GROUP_PART_TIME, GROUP_IN_BETWEEN = 0, 1, 2
GROUP_NAMES = {0: "full-time", 1: "part-time", 2: "in-between"}
PLACE_KINDS = {"airport", "station", "landmark", "business", "shopping",
               "university", "park", "hospital", "stadium"}
N_PROFILES = 48

REQUIRED_META = ["id", "name", "country", "kind", "pipeline", "source",
                 "description", "currency", "timezone", "epoch", "data_start",
                 "data_end", "train_week", "test_week", "slot_minutes", "n_nodes",
                 "center", "zoom", "bbox", "grid_rotation_deg", "fare_per_km",
                 "tariff", "config_overrides", "limitations"]
_TT_KEYS = ["tau", "tau_bar", "c", "level", "n_obs", "city_speed", "city_mult"]
TABLE_KEYS = (["dist", "dist_source", "dist_n_obs", "intra"]
              + _TT_KEYS + [k + "_train" for k in _TT_KEYS])
TRIP_COLUMNS = ["pickup_ts", "o", "d", "km", "dur_min", "fare", "hour", "date",
                "is_weekend"]


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------
def standardize_trips(df: pd.DataFrame) -> pd.DataFrame:
    """Bring any city's trip records into the standard trip log (2.3)."""
    out = pd.DataFrame({
        "pickup_ts": pd.to_datetime(df["pickup_ts"]),
        "o": pd.to_numeric(df["o"], errors="coerce"),
        "d": pd.to_numeric(df["d"], errors="coerce"),
        "km": pd.to_numeric(df["km"], errors="coerce"),
        "dur_min": pd.to_numeric(df["dur_min"], errors="coerce"),
        "fare": (pd.to_numeric(df["fare"], errors="coerce")
                 if "fare" in df else np.nan),
    })
    out = out.dropna(subset=["pickup_ts", "o", "d", "km", "dur_min"])
    out = out[(out.km > 0) & (out.dur_min > 0)]
    out = out.sort_values("pickup_ts", kind="stable").reset_index(drop=True)
    out["o"] = out.o.astype(np.int16)
    out["d"] = out.d.astype(np.int16)
    out["km"] = out.km.astype(np.float32)
    out["dur_min"] = out.dur_min.astype(np.float32)
    out["fare"] = out.fare.astype(np.float32)
    out["hour"] = out.pickup_ts.dt.hour.astype(np.int8)
    out["date"] = out.pickup_ts.dt.strftime("%Y-%m-%d")
    out["is_weekend"] = (out.pickup_ts.dt.dayofweek >= 5).to_numpy()
    return out[TRIP_COLUMNS]


def schedule_row(shifts, T: int = WEEK_SLOTS,
                 slot_minutes: int = SLOT_MINUTES) -> np.ndarray:
    """Online slots for shifts given in hours from week start, e.g. [(8, 18)].

    A slot is online when its start time lies inside [start, end), the same
    rule the research fleet uses (``searchsorted`` on slot start times).
    """
    row = np.zeros(T, bool)
    for start_h, end_h in shifts:
        a = int(math.ceil(start_h * 60.0 / slot_minutes - 1e-9))
        b = int(math.ceil(end_h * 60.0 / slot_minutes - 1e-9))
        a, b = max(0, min(T, a)), max(0, min(T, b))
        if b > a:
            row[a:b] = True
    return row


def shift_starts(online: np.ndarray) -> np.ndarray:
    """First slot of every contiguous online run."""
    online = np.asarray(online, bool)
    prev = np.zeros_like(online)
    prev[..., 1:] = online[..., :-1]
    return online & ~prev


@dataclass
class Fleet:
    """Driver schedules for one city (2.4)."""

    group: np.ndarray
    home_node: np.ndarray
    online_test: np.ndarray
    online_train: np.ndarray
    target_hours: np.ndarray
    archetype: np.ndarray
    names: list
    source: str = ""
    notes: str = ""

    @property
    def n(self) -> int:
        return int(len(self.group))

    def problems(self, K: int, T: int = WEEK_SLOTS) -> list[str]:
        p: list[str] = []
        n = self.n
        if n == 0:
            return ["fleet: no drivers"]
        for name in ("home_node", "target_hours", "archetype"):
            if len(getattr(self, name)) != n:
                p.append(f"fleet: {name} has {len(getattr(self, name))} rows, expected {n}")
        if len(self.names) != n:
            p.append(f"fleet: {len(self.names)} names for {n} drivers")
        for name in ("online_test", "online_train"):
            a = np.asarray(getattr(self, name))
            if a.shape != (n, T) or a.dtype != bool:
                p.append(f"fleet: {name} shape {a.shape} dtype {a.dtype}, expected ({n}, {T}) bool")
        if not set(np.unique(self.group).tolist()) <= {0, 1, 2}:
            p.append("fleet: group values must be 0, 1 or 2")
        hn = np.asarray(self.home_node)
        if len(hn) and (hn.min() < 0 or hn.max() >= K):
            p.append(f"fleet: home_node outside 0..{K - 1}")
        if np.asarray(self.online_test).shape == (n, T):
            hours = np.asarray(self.online_test).sum(axis=1) * SLOT_MINUTES / 60.0
            if not np.allclose(hours, np.asarray(self.target_hours, float), atol=0.01):
                p.append("fleet: target_hours must equal online hours in the test week")
            if (hours == 0).any():
                p.append(f"fleet: {int((hours == 0).sum())} drivers never online in the test week")
        return p

    def save(self, out_dir: Path) -> None:
        np.savez_compressed(
            out_dir / "fleet.npz", group=np.asarray(self.group, np.int8),
            home_node=np.asarray(self.home_node, np.int16),
            online_test=np.asarray(self.online_test, bool),
            online_train=np.asarray(self.online_train, bool),
            target_hours=np.asarray(self.target_hours, np.float32),
            archetype=np.asarray(self.archetype, np.int8))
        (out_dir / "fleet.json").write_text(json.dumps(
            {"names": list(self.names), "source": self.source, "notes": self.notes},
            indent=1, ensure_ascii=False))

    @staticmethod
    def load(out_dir: Path) -> "Fleet":
        z = np.load(out_dir / "fleet.npz")
        j = json.loads((out_dir / "fleet.json").read_text())
        return Fleet(group=z["group"], home_node=z["home_node"],
                     online_test=z["online_test"], online_train=z["online_train"],
                     target_hours=z["target_hours"], archetype=z["archetype"],
                     names=j["names"], source=j.get("source", ""),
                     notes=j.get("notes", ""))


# --------------------------------------------------------------------------
# research builders, with their cache writes blocked
# --------------------------------------------------------------------------
@contextmanager
def research_cache_writes_blocked():
    """Run research builders without letting them write into ../cache."""
    from ltf.data import demand as dm
    from ltf.data import graph as gr
    from ltf.data import traveltime as tt

    saved = (gr.RoadGraph.save, tt.TravelTime.save, dm.Demand.save)

    def _blocked(self, *args, **kwargs):
        return None

    gr.RoadGraph.save = _blocked
    tt.TravelTime.save = _blocked
    dm.Demand.save = _blocked
    try:
        yield
    finally:
        gr.RoadGraph.save, tt.TravelTime.save, dm.Demand.save = saved


def build_tables(nodes_df: pd.DataFrame, trips: pd.DataFrame, test_start: str,
                 rotation_deg: float = 0.0) -> dict:
    """Distance matrix plus world and dispatcher travel-time tensors (2.2)."""
    from ltf.config import Config
    from ltf.data import graph as gr
    from ltf.data import traveltime as tt
    from ltf.data.prepare import NodeTable

    cfg = Config()
    cfg.data.manhattan_rotation_deg = float(rotation_deg)
    K = len(nodes_df)
    nodes = NodeTable(
        node_id=np.arange(K, dtype=np.int32),
        lat=nodes_df.lat.to_numpy(float), lon=nodes_df.lon.to_numpy(float),
        trips=nodes_df.trips.to_numpy(np.int64),
        cell_row=np.zeros(K, np.int32), cell_col=np.zeros(K, np.int32))
    cols = trips[["o", "d", "km", "dur_min", "is_weekend", "hour", "date"]]
    with research_cache_writes_blocked():
        g = gr.build_graph(cfg, nodes=nodes, trips=cols[["o", "d", "km"]])
        world = tt.build(cfg, graph=g, trips=cols)
        train = tt.build(cfg, graph=g, trips=cols, date_lt=test_start)
    out = {"dist": g.dist, "dist_source": g.source, "dist_n_obs": g.n_obs,
           "intra": g.intra}
    for key in _TT_KEYS:
        out[key] = getattr(world, key)
        out[key + "_train"] = getattr(train, key)
    return out


def build_demand(trips: pd.DataFrame, K: int, epoch, n_hours: int) -> dict:
    """Requests per OD pair per hour since `epoch` (the forecaster's input)."""
    epoch = pd.Timestamp(epoch)
    hidx = ((trips.pickup_ts.to_numpy().astype("datetime64[h]")
             - np.datetime64(epoch, "h")).astype(np.int64))
    ok = (hidx >= 0) & (hidx < n_hours)
    od = np.zeros((K, K, n_hours), np.int32)
    np.add.at(od, (trips.o.to_numpy()[ok].astype(np.int64),
                   trips.d.to_numpy()[ok].astype(np.int64), hidx[ok]), 1)
    hours = np.arange(n_hours, dtype=np.int32)
    dow = (epoch.dayofweek + hours // 24) % 7
    return {"od": od, "org": od.sum(axis=1).astype(np.int32), "hours": hours,
            "hour_of_day": (hours % 24).astype(np.int8),
            "is_weekend": (dow >= 5).astype(np.int8)}


# --------------------------------------------------------------------------
# writing, building, validating
# --------------------------------------------------------------------------
def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(type(o))


def write_bundle(out_dir, meta: dict, nodes_df: pd.DataFrame, zones: dict,
                 places: list, tables: dict, demand: dict,
                 trips: pd.DataFrame | None = None, fleet: Fleet | None = None) -> Path:
    """Write a bundle folder as is (callers own the content)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False,
                                                  default=_json_default))
    nodes_df[["node_id", "name", "lat", "lon", "trips"]].to_csv(
        out_dir / "nodes.csv", index=False)
    (out_dir / "zones.geojson").write_text(json.dumps(zones, default=_json_default))
    (out_dir / "places.json").write_text(json.dumps(places, indent=1,
                                                    ensure_ascii=False,
                                                    default=_json_default))
    np.savez_compressed(out_dir / "tables.npz", **{k: tables[k] for k in TABLE_KEYS})
    np.savez_compressed(out_dir / "demand.npz", **demand)
    if trips is not None:
        trips[TRIP_COLUMNS].to_parquet(out_dir / "trips.parquet", index=False)
    if fleet is not None:
        fleet.save(out_dir)
    return out_dir


def _input_problems(meta, nodes_df, zones, places, trips, fleet) -> list[str]:
    p: list[str] = []
    K = len(nodes_df)
    if not np.array_equal(nodes_df.node_id.to_numpy(), np.arange(K)):
        p.append("nodes: node_id must be 0..K-1 in order")
    if len(trips) and (trips.o.max() >= K or trips.d.max() >= K
                       or trips.o.min() < 0 or trips.d.min() < 0):
        p.append("trips: o/d outside the node range")
    if len(zones.get("features", [])) != K:
        p.append(f"zones: {len(zones.get('features', []))} features for {K} nodes")
    if any(not (0 <= int(pl["node_id"]) < K) for pl in places):
        p.append("places: node_id outside the node range")
    if fleet is not None:
        p += fleet.problems(K)
    for key in ("epoch", "data_start", "data_end", "train_week", "test_week"):
        if key not in meta:
            p.append(f"meta: missing {key}")
    return p


def build_bundle(meta: dict, nodes_df: pd.DataFrame, zones: dict, places: list,
                 trips_df: pd.DataFrame, fleet: Fleet, out_dir) -> Path:
    """Build every derived table from a standard trip log and write the bundle."""
    from ltf.utility import calibrate_fare_per_km

    trips = standardize_trips(trips_df)
    nodes_df = nodes_df.reset_index(drop=True).copy()
    problems = _input_problems(meta, nodes_df, zones, places, trips, fleet)
    if problems:
        raise ValueError("cannot build bundle:\n  " + "\n  ".join(problems))
    meta = dict(meta)
    K = len(nodes_df)
    meta["n_nodes"] = K
    meta.setdefault("pipeline", "bundle")
    meta.setdefault("slot_minutes", SLOT_MINUTES)
    if not meta.get("fare_per_km"):
        priced = trips[np.isfinite(trips.fare) & (trips.fare > 0)]
        meta["fare_per_km"] = round(float(calibrate_fare_per_km(priced)), 4)

    epoch = pd.Timestamp(meta["epoch"])
    n_hours = int((pd.Timestamp(meta["data_end"]) - epoch) / pd.Timedelta(hours=1))
    tables = build_tables(nodes_df, trips, meta["test_week"][0],
                          meta.get("grid_rotation_deg", 0.0))
    demand = build_demand(trips, K, epoch, n_hours)

    lo, hi = pd.Timestamp(meta["train_week"][0]), pd.Timestamp(meta["test_week"][1])
    weeks = trips[(trips.pickup_ts >= lo) & (trips.pickup_ts < hi)]
    stats = dict(meta.get("stats") or {})
    stats.update({"trips_in_tables": int(len(trips)),
                  "trips_train_week": int((weeks.pickup_ts < pd.Timestamp(meta["test_week"][0])).sum()),
                  "trips_test_week": int((weeks.pickup_ts >= pd.Timestamp(meta["test_week"][0])).sum()),
                  "drivers": fleet.n,
                  "od_pairs_observed_pct": round(100.0 * float((tables["dist_source"] == 0).mean()), 2),
                  "tt_direct_cells_pct": round(100.0 * float((tables["level"] == 0).mean()), 2)})
    meta["stats"] = stats
    fleet_meta = dict(meta.get("fleet") or {})
    fleet_meta.setdefault("n_drivers", fleet.n)
    fleet_meta.setdefault("source", fleet.source)
    meta["fleet"] = fleet_meta

    out = write_bundle(out_dir, meta, nodes_df, zones, places, tables, demand,
                       trips=weeks, fleet=fleet)
    problems = validate_bundle(out)
    if problems:
        raise ValueError("bundle failed validation:\n  " + "\n  ".join(problems))
    return out


def _inside(lat, lon, bbox, margin=0.05) -> bool:
    x0, y0, x1, y1 = bbox
    return (x0 - margin <= lon <= x1 + margin) and (y0 - margin <= lat <= y1 + margin)


def _ring_ok(ring) -> bool:
    a = np.asarray(ring, float)
    return a.ndim == 2 and a.shape[1] == 2 and len(a) >= 4 and np.isfinite(a).all()


def validate_bundle(path) -> list[str]:
    """Return a list of problems; an empty list means the bundle is valid."""
    path = Path(path)
    p: list[str] = []
    for f in ("meta.json", "nodes.csv", "zones.geojson", "places.json",
              "tables.npz", "demand.npz"):
        if not (path / f).exists():
            p.append(f"missing file {f}")
    if p:
        return p
    meta = json.loads((path / "meta.json").read_text())
    for key in REQUIRED_META:
        if key not in meta:
            p.append(f"meta: missing {key}")
    if p:
        return p
    if meta["kind"] not in ("real", "synthetic"):
        p.append("meta: kind must be real or synthetic")
    if not meta["limitations"]:
        p.append("meta: limitations must not be empty")
    if not meta["fare_per_km"] or meta["fare_per_km"] <= 0:
        p.append("meta: fare_per_km must be positive")
    for k in ("base", "per_km", "per_min", "min_fare"):
        if k not in meta["tariff"]:
            p.append(f"meta: tariff missing {k}")
    research = meta["pipeline"] == "research"
    if not research:
        for f in ("trips.parquet", "fleet.npz", "fleet.json"):
            if not (path / f).exists():
                p.append(f"missing file {f}")
    K = int(meta["n_nodes"])
    bbox = meta["bbox"]

    nodes = pd.read_csv(path / "nodes.csv")
    for c in ("node_id", "name", "lat", "lon", "trips"):
        if c not in nodes:
            p.append(f"nodes: missing column {c}")
    if not p:
        if len(nodes) != K or not np.array_equal(nodes.node_id.to_numpy(), np.arange(K)):
            p.append("nodes: node_id must be 0..K-1 and match n_nodes")
        names = nodes.name.astype(str)
        if names.duplicated().any() or (names.str.strip() == "").any():
            p.append("nodes: every name must be unique and non-empty")
        if not all(_inside(a, b, bbox) for a, b in zip(nodes.lat, nodes.lon)):
            p.append("nodes: a node lies outside meta.bbox")

    zones = json.loads((path / "zones.geojson").read_text())
    feats = zones.get("features", [])
    if zones.get("type") != "FeatureCollection" or len(feats) != K:
        p.append(f"zones: need a FeatureCollection with {K} features")
    else:
        ids = sorted(int(f["properties"]["node_id"]) for f in feats)
        if ids != list(range(K)):
            p.append("zones: node_id values must cover 0..K-1 once")
        for f in feats:
            g = f.get("geometry") or {}
            if g.get("type") == "Polygon":
                rings = g["coordinates"]
            elif g.get("type") == "MultiPolygon":
                rings = [r for poly in g["coordinates"] for r in poly]
            else:
                p.append("zones: geometry must be Polygon or MultiPolygon")
                break
            if not all(_ring_ok(r) for r in rings):
                p.append(f"zones: bad ring in node {f['properties'].get('node_id')}")
                break

    places = json.loads((path / "places.json").read_text())
    if len(places) < 10:
        p.append(f"places: need at least 10, found {len(places)}")
    for pl in places:
        if not {"name", "lat", "lon", "node_id", "kind"} <= set(pl):
            p.append("places: each place needs name, lat, lon, node_id, kind")
            break
        if not (0 <= int(pl["node_id"]) < K):
            p.append(f"places: {pl['name']} has node_id outside 0..K-1")
        if pl["kind"] not in PLACE_KINDS:
            p.append(f"places: {pl['name']} kind '{pl['kind']}' not allowed")
        if not _inside(pl["lat"], pl["lon"], bbox):
            p.append(f"places: {pl['name']} outside meta.bbox")

    t = np.load(path / "tables.npz")
    for k in TABLE_KEYS:
        if k not in t.files:
            p.append(f"tables: missing {k}")
    if not any(s.startswith("tables") for s in p):
        if t["dist"].shape != (K, K):
            p.append("tables: dist must be (K, K)")
        off = ~np.eye(K, dtype=bool)
        if not (np.isfinite(t["dist"]).all() and (t["dist"][off] > 0).all()):
            p.append("tables: dist must be finite and positive off the diagonal")
        for s in ("", "_train"):
            tau, c = t["tau" + s], t["c" + s]
            if tau.shape != (K, K, N_PROFILES) or c.shape != (K, K, N_PROFILES):
                p.append(f"tables: tau{s}/c{s} must be (K, K, 48)")
                continue
            if not (np.isfinite(tau).all() and (tau > 0).all()):
                p.append(f"tables: tau{s} must be finite and positive")
            if c.min() < 0.5 - 1e-5 or c.max() > 3.0 + 1e-5:
                p.append(f"tables: c{s} must lie in [0.5, 3]")
            if not set(np.unique(t["level" + s]).tolist()) <= {0, 1, 2}:
                p.append(f"tables: level{s} must be 0, 1 or 2")

    dem = np.load(path / "demand.npz")
    if dem["od"].shape[:2] != (K, K):
        p.append("demand: od must be (K, K, H)")
    elif not np.array_equal(dem["org"], dem["od"].sum(axis=1)):
        p.append("demand: org must equal od summed over destinations")
    if dem["od"].ndim == 3 and dem["od"].shape[2] < 14 * 24:
        p.append("demand: need at least 14 days of hours")

    if not research and (path / "trips.parquet").exists():
        tr = pd.read_parquet(path / "trips.parquet")
        missing = [c for c in TRIP_COLUMNS if c not in tr]
        if missing:
            p.append(f"trips: missing columns {missing}")
        else:
            tw0, tw1 = pd.Timestamp(meta["test_week"][0]), pd.Timestamp(meta["test_week"][1])
            rw0 = pd.Timestamp(meta["train_week"][0])
            if ((tr.pickup_ts >= tw0) & (tr.pickup_ts < tw1)).sum() == 0:
                p.append("trips: no trips in the test week")
            if ((tr.pickup_ts >= rw0) & (tr.pickup_ts < tw0)).sum() == 0:
                p.append("trips: no trips in the train week")
            if tr.o.max() >= K or tr.d.max() >= K:
                p.append("trips: o/d outside the node range")
    if not research and (path / "fleet.npz").exists():
        p += Fleet.load(path).problems(K)
    return p


# --------------------------------------------------------------------------
# loading
# --------------------------------------------------------------------------
class CityBundle:
    """Read-only view of a bundle folder, returning research-code objects."""

    def __init__(self, path):
        self.path = Path(path)
        self.meta = json.loads((self.path / "meta.json").read_text())
        self.nodes = pd.read_csv(self.path / "nodes.csv")
        self.zones = json.loads((self.path / "zones.geojson").read_text())
        self.places = json.loads((self.path / "places.json").read_text())
        self._tables = None
        self._trips = None
        self._fleet = None

    @property
    def id(self) -> str:
        return self.meta["id"]

    @property
    def n_nodes(self) -> int:
        return int(self.meta["n_nodes"])

    @property
    def epoch(self) -> pd.Timestamp:
        return pd.Timestamp(self.meta["epoch"])

    def tables(self) -> dict:
        if self._tables is None:
            z = np.load(self.path / "tables.npz")
            self._tables = {k: z[k] for k in z.files}
        return self._tables

    def road_graph(self):
        from ltf.data.graph import RoadGraph
        t = self.tables()
        return RoadGraph(dist=t["dist"], direct=t["dist"], source=t["dist_source"],
                         n_obs=t["dist_n_obs"], intra=t["intra"],
                         lat=self.nodes.lat.to_numpy(float),
                         lon=self.nodes.lon.to_numpy(float))

    def travel_time(self, kind: str = "world"):
        from ltf.data.traveltime import TravelTime
        if kind not in ("world", "train"):
            raise ValueError("kind must be 'world' or 'train'")
        t = self.tables()
        s = "" if kind == "world" else "_train"
        prof = np.stack([np.arange(N_PROFILES) // 24, np.arange(N_PROFILES) % 24],
                        axis=1).astype(np.int8)
        return TravelTime(tau=t["tau" + s], tau_bar=t["tau_bar" + s], c=t["c" + s],
                          level=t["level" + s], n_obs=t["n_obs" + s],
                          city_speed=t["city_speed" + s],
                          city_mult=t["city_mult" + s], profiles=prof)

    def demand(self):
        from ltf.data.demand import Demand
        z = np.load(self.path / "demand.npz")
        return Demand(od=z["od"], org=z["org"], hours=z["hours"],
                      hour_of_day=z["hour_of_day"], is_weekend=z["is_weekend"])

    def trips(self) -> pd.DataFrame | None:
        f = self.path / "trips.parquet"
        if self._trips is None and f.exists():
            self._trips = pd.read_parquet(f)
        return self._trips

    def fleet(self) -> Fleet | None:
        if self._fleet is None and (self.path / "fleet.npz").exists():
            self._fleet = Fleet.load(self.path)
        return self._fleet

    def node_name(self, node: int) -> str:
        return str(self.nodes.name.iloc[int(node)])


def load_bundle_from_path(path) -> CityBundle:
    return CityBundle(path)


def load_bundle(city_id: str) -> CityBundle:
    path = paths.bundle_dir(city_id)
    if not (path / "meta.json").exists():
        raise FileNotFoundError(f"no bundle for '{city_id}' at {path}; build it with "
                                f"`python -m fairfare.cities build {city_id}`")
    return CityBundle(path)
