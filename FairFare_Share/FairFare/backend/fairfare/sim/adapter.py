"""City bundle -> research objects (Config, Timeline, Scenario), and the app runtime.

Two pipelines produce a research `Scenario`:

* ``research`` (New York): calls ``ltf.sim.scenario.build_scenario`` itself, so
  the app runs exactly the scenario the thesis results came from.
* ``bundle`` (every other city): the same research building blocks
  (timeline, request thinning and calibration, utility model), fed from the
  bundle's tables, trip log and driver schedules.

The runtime adds what the live app needs on top: calibrated fairness weights,
a dispatcher utility that only knows pre-test-week traffic, the three demo
personas, names and cars.
"""
from __future__ import annotations

import copy
import dataclasses
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .. import paths
from ..bundle import (WEEK_SLOTS, CityBundle, load_bundle, load_bundle_from_path,
                      research_cache_writes_blocked, schedule_row, shift_starts)
from . import people

DEMO_DAY, DEMO_HOUR = 4, 18          # fixed runtimes (tests, offline) start on day 4, 18:00
OMEGAS_FILE = "omegas.json"
LIVE_WINDOW_DAYS = 7                 # a live session runs on 7 days of real data ...
LIVE_HISTORY_DAYS = 5                # ... and starts 5 to 6 days into them


# --------------------------------------------------------------------------
# config and timeline
# --------------------------------------------------------------------------
def make_config(meta: dict, unit: str = "money"):
    """Research `Config` for a city: its weeks, its overrides, the chosen unit."""
    from ltf.config import Config

    cfg = Config()
    cfg.utility.unit = unit
    p = cfg.protocol
    p.test_start, p.test_end = meta["test_week"]
    p.sim_train_start, p.sim_train_end = meta["train_week"]
    if meta.get("pipeline") != "research":
        p.forecast_train_start = meta["data_start"]
        p.forecast_train_end = meta["test_week"][0]
        cfg.data.manhattan_rotation_deg = float(meta.get("grid_rotation_deg", 0.0))
    if meta.get("slot_minutes"):
        cfg.time.slot_minutes = int(meta["slot_minutes"])
    for key, value in (meta.get("config_overrides") or {}).items():
        section, _, name = key.partition(".")
        obj = getattr(cfg, section, None)
        if obj is None or not name or not hasattr(obj, name):
            raise KeyError(f"unknown config override '{key}'")
        if isinstance(getattr(obj, name), tuple) and isinstance(value, list):
            value = tuple(value)
        setattr(obj, name, value)
    return cfg


def make_timeline(start, end, slot_minutes: int = 5, epoch=None,
                  n_days: int | None = None):
    """Research timeline for [start, end); `hour_index` counted from `epoch`.

    The research timeline counts hours from 2016-03-01 (the NYC demand
    tensor's hour 0). Other cities have their own epoch, so the hour index is
    recomputed against it; everything else comes from the research builder.
    """
    from ltf.config import Config
    from ltf.sim.timeline import build_timeline

    cfg = Config()
    cfg.time.slot_minutes = int(slot_minutes)
    cfg.protocol.protocol = "fullday"
    tl = build_timeline(cfg, start=str(start), end=str(end), n_days=n_days)
    if epoch is not None:
        e = np.datetime64(pd.Timestamp(epoch), "h")
        hour_index = (tl.ts.astype("datetime64[h]") - e).astype(np.int32)
        tl = dataclasses.replace(tl, hour_index=hour_index)
    return tl


# --------------------------------------------------------------------------
# scenarios
# --------------------------------------------------------------------------
def population_from_fleet(fleet, week: str, timeline):
    """Research `DriverPopulation` from a bundle fleet's real schedules."""
    from ltf.sim.drivers import DriverPopulation

    src = fleet.online_test if week == "test" else fleet.online_train
    online = np.asarray(src, bool)[:, :timeline.n_slots].copy()
    starts = shift_starts(online)
    return DriverPopulation(
        group=np.asarray(fleet.group, np.int8).copy(),
        archetype=np.asarray(fleet.archetype, np.int8).copy(),
        target_hours=(online.sum(axis=1) * timeline.slot_hours).astype(np.float32),
        home_node=np.asarray(fleet.home_node, np.int16).copy(),
        online=online, shift_start=starts,
        n_shifts=starts.sum(axis=1).astype(np.int32),
        slot_hours=timeline.slot_hours)


def build_scenario(bundle: CityBundle, cfg, week: str = "test", seed=None,
                   n_days: int | None = None, sample_rate: float | None = None):
    """Research `Scenario` for the city's test or training week."""
    if week not in ("test", "train"):
        raise ValueError("week must be 'test' or 'train'")
    c = copy.deepcopy(cfg)
    if week == "train":
        c.protocol.test_start = c.protocol.sim_train_start
        c.protocol.test_end = c.protocol.sim_train_end
    if sample_rate is not None:
        c.protocol.sample_rate = float(sample_rate)
    if bundle.meta.get("pipeline") == "research":
        from ltf.sim.scenario import build_scenario as research_build
        return research_build(c, n_days=n_days, seed=seed)
    return _bundle_scenario(bundle, c, week, seed, n_days)


def _bundle_scenario(bundle: CityBundle, c, week: str, seed, n_days):
    from ltf.sim.requests import (calibrate_sample_rate, estimate_occupancy_slots,
                                  refine_sample_rate)
    from ltf.sim.scenario import Scenario
    from ltf.utility import UtilityModel

    if c.time.slot_minutes != 5:
        raise ValueError("bundle fleets are stored in 5-minute slots")
    meta = bundle.meta
    start, end = meta[f"{week}_week"]
    tl = make_timeline(start, end, slot_minutes=c.time.slot_minutes,
                       epoch=bundle.epoch, n_days=n_days)
    drivers = population_from_fleet(bundle.fleet(), week, tl)
    graph = bundle.road_graph()
    tt = bundle.travel_time("world")
    dem = bundle.demand()
    trips = bundle.trips()
    um = UtilityModel(c, graph, tt, fare_per_km=float(meta["fare_per_km"]))
    occ = estimate_occupancy_slots(c, tl, trips, tt, graph)
    rate0 = calibrate_sample_rate(c, tl, trips,
                                  online_slots=int(drivers.online_slots.sum()),
                                  occupancy_slots=occ)
    rate, requests, load = refine_sample_rate(c, tl, trips, drivers, um, rate0, seed)
    return Scenario(cfg=c, timeline=tl, drivers=drivers, requests=requests,
                    graph=graph, tt=tt, demand=dem, utility=um,
                    n_nodes=bundle.n_nodes, offered_load=load)


def seasonal_naive_week(cfg, sc, bundle: CityBundle | None = None, weeks: int = 1,
                        seed: int | None = None):
    """A synthetic test week drawn from a seasonal-naive demand forecast.

    Forecast for every hour = demand at the same hour `weeks` week(s) earlier
    (averaged if `weeks` > 1). Requests are sampled from it exactly as the
    research code samples from its MLP forecast, on the test timeline and
    test fleet, so it plays the role of the research "synthetic week".
    """
    from ltf.sim.requests import synthetic_requests_from_prediction
    from ltf.sim.scenario import Scenario

    dem = bundle.demand() if bundle is not None else sc.demand
    od = dem.od
    H = od.shape[2]
    hours = np.unique(sc.timeline.hour_index)
    grid = np.zeros(od.shape[:2] + (len(hours),), np.float64)
    count = np.zeros(len(hours))
    for w in range(1, max(1, weeks) + 1):
        prev = hours - 168 * w
        ok = (prev >= 0) & (prev < H)
        grid[:, :, ok] += od[:, :, prev[ok]]
        count[ok] += 1
    grid /= np.maximum(count, 1)[None, None, :]
    rq = synthetic_requests_from_prediction(
        cfg, sc.timeline, grid, hours, sc.requests.sample_rate,
        seed=cfg.rl.seed if seed is None else seed)
    return Scenario(cfg=sc.cfg, timeline=sc.timeline, drivers=sc.drivers,
                    requests=rq, graph=sc.graph, tt=sc.tt, demand=sc.demand,
                    utility=sc.utility, n_nodes=sc.n_nodes,
                    offered_load=float("nan"))


# --------------------------------------------------------------------------
# live sessions start at the city's current local time
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class LiveWindow:
    """Seven days of data around the city's local weekday and time.

    ``start``/``end`` are data dates (00:00, end exclusive); the live clock starts
    ``start_t`` seconds after ``start``, on the same weekday and time of day as
    ``local`` (the city's wall clock when the session was built, ISO with offset).
    """

    start: str
    end: str
    start_t: float
    local: str
    timezone: str


def zone_of(meta: dict) -> ZoneInfo:
    return ZoneInfo(str(meta.get("timezone") or "UTC"))


def live_window(meta: dict, now: datetime | None = None) -> LiveWindow:
    """Map the city's current local time onto the same weekday and time in the data.

    The data are the training week followed by the test week. Among the days that
    leave ``LIVE_HISTORY_DAYS`` full days before them and the rest of a
    ``LIVE_WINDOW_DAYS`` window after them, the latest with the same weekday is
    used, so the window is 7 days from 00:00 five days earlier: 5 to 6 days of
    history before the start and 1 to 2 days after it. A naive ``now`` is UTC.
    """
    tz = zone_of(meta)
    now = datetime.now(timezone.utc) if now is None else now
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    local = now.astimezone(tz)
    d0 = date.fromisoformat(str(meta["train_week"][0]))
    d1 = date.fromisoformat(str(meta["test_week"][1]))
    if date.fromisoformat(str(meta["train_week"][1])) != date.fromisoformat(
            str(meta["test_week"][0])):
        raise ValueError("live sessions need the training week right before the test week")
    span = (d1 - d0).days
    after = LIVE_WINDOW_DAYS - LIVE_HISTORY_DAYS
    days = [d0 + timedelta(days=k) for k in range(LIVE_HISTORY_DAYS, span - after + 1)
            if (d0 + timedelta(days=k)).weekday() == local.weekday()]
    if not days:
        raise ValueError(f"the data ({d0} to {d1}) are too short for a live window")
    start = days[-1] - timedelta(days=LIVE_HISTORY_DAYS)
    tod = local.hour * 3600 + local.minute * 60 + local.second + local.microsecond / 1e6
    return LiveWindow(start=start.isoformat(),
                      end=(start + timedelta(days=LIVE_WINDOW_DAYS)).isoformat(),
                      start_t=float(LIVE_HISTORY_DAYS * 86400 + tod),
                      local=local.isoformat(timespec="seconds"), timezone=str(tz.key))


def _fleet_window(fleet, offset_slots: int, timeline):
    """Research `DriverPopulation` from the fleet's real schedules, training week then
    test week, from `offset_slots` after the training week starts."""
    from ltf.sim.drivers import DriverPopulation

    both = np.concatenate([np.asarray(fleet.online_train, bool),
                           np.asarray(fleet.online_test, bool)], axis=1)
    T = timeline.n_slots
    online = both[:, offset_slots:offset_slots + T].copy()
    if online.shape[1] != T:
        raise ValueError("the live window runs past the fleet's schedules")
    starts = shift_starts(online)
    return DriverPopulation(
        group=np.asarray(fleet.group, np.int8).copy(),
        archetype=np.asarray(fleet.archetype, np.int8).copy(),
        target_hours=(online.sum(axis=1) * timeline.slot_hours).astype(np.float32),
        home_node=np.asarray(fleet.home_node, np.int16).copy(),
        online=online, shift_start=starts,
        n_shifts=starts.sum(axis=1).astype(np.int32),
        slot_hours=timeline.slot_hours)


def build_window_scenario(bundle: CityBundle, cfg, start: str, end: str, seed=None):
    """Research `Scenario` for [start, end) inside the training + test weeks.

    Same building blocks as the test-week scenario; the request sample rate must be
    pinned (``cfg.protocol.sample_rate``) so the load matches the trained one.
    """
    from ltf.sim.requests import (calibrate_sample_rate, estimate_occupancy_slots,
                                  refine_sample_rate)
    from ltf.sim.scenario import Scenario
    from ltf.utility import UtilityModel

    c = copy.deepcopy(cfg)
    if c.protocol.sample_rate is None:
        raise ValueError("pin the sample rate before building a live window")
    c.protocol.test_start, c.protocol.test_end = str(start), str(end)
    if bundle.meta.get("pipeline") == "research":
        from ltf.sim.scenario import build_scenario as research_build
        with research_cache_writes_blocked():
            return research_build(c, start=str(start), end=str(end), seed=seed)
    if c.time.slot_minutes != 5:
        raise ValueError("bundle fleets are stored in 5-minute slots")
    meta = bundle.meta
    tl = make_timeline(start, end, slot_minutes=c.time.slot_minutes, epoch=bundle.epoch)
    off_days = (date.fromisoformat(str(start))
                - date.fromisoformat(str(meta["train_week"][0]))).days
    drivers = _fleet_window(bundle.fleet(), off_days * c.time.slots_per_day, tl)
    graph = bundle.road_graph()
    tt = bundle.travel_time("world")
    trips = bundle.trips()
    um = UtilityModel(c, graph, tt, fare_per_km=float(meta["fare_per_km"]))
    occ = estimate_occupancy_slots(c, tl, trips, tt, graph)
    rate0 = calibrate_sample_rate(c, tl, trips, online_slots=int(drivers.online_slots.sum()),
                                  occupancy_slots=occ)
    _rate, requests, load = refine_sample_rate(c, tl, trips, drivers, um, rate0, seed)
    return Scenario(cfg=c, timeline=tl, drivers=drivers, requests=requests, graph=graph,
                    tt=tt, demand=bundle.demand(), utility=um, n_nodes=bundle.n_nodes,
                    offered_load=load)


def dispatch_utility_for(sc, bundle: CityBundle):
    """Utility model on the dispatcher tables (trips before the test week only)."""
    from ltf.utility import UtilityModel
    return UtilityModel(sc.utility.cfg, sc.graph, bundle.travel_time("train"),
                        fare_per_km=sc.utility.fare_per_km)


def with_utility(sc, um):
    """The same scenario seen through another utility model."""
    return dataclasses.replace(sc, utility=um, tt=um.tt)


# --------------------------------------------------------------------------
# fairness weights
# --------------------------------------------------------------------------
def apply_omegas(cfg, om: dict) -> None:
    cfg.fairness.omega = float(om["omega_total"])
    cfg.fairness.omega_rate = float(om["omega_rate"])
    cfg.fairness.omega_util = float(om["omega_util"])


def read_omegas(models_dir, unit: str) -> dict | None:
    f = Path(models_dir) / OMEGAS_FILE
    if not f.exists():
        return None
    om = json.loads(f.read_text())
    if om.get("unit", unit) != unit:
        return None
    return om


def calibrate_city_omegas(bundle: CityBundle, cfg, test_sc=None) -> dict:
    """Fairness weights from an efficiency-only warm-up on the training week.

    The research code measures them on the test week; measuring on the
    training week (as the dispatcher sees it) keeps the test week unseen.
    """
    from ltf.methods.base import calibrate_omegas
    from ltf.methods.greedy import make_efficiency_only
    from ltf.sim.env import Environment

    test_sc = test_sc if test_sc is not None else build_scenario(bundle, cfg, "test")
    train_sc = build_scenario(bundle, cfg, "train",
                              sample_rate=test_sc.requests.sample_rate)
    train_sc = with_utility(train_sc, dispatch_utility_for(train_sc, bundle))
    warm = Environment(train_sc).run(make_efficiency_only(cfg), method="warm-up")
    om = calibrate_omegas(warm, train_sc.drivers, cfg)
    om = {k: float(v) for k, v in om.items()}
    om.update({"sample_rate": float(test_sc.requests.sample_rate),
               "unit": cfg.utility.unit,
               "calibrated_on": "training week, efficiency-only warm-up"})
    return om


# --------------------------------------------------------------------------
# personas
# --------------------------------------------------------------------------
def persona_homes(demand, n_nodes: int, dist=None, reach_km: float | None = None) -> dict:
    """Homes of the three personas, close enough to compete for one ride.

    Ramesh: the busiest pickup zone. Suresh: the busiest other zone within
    `reach_km` of Ramesh's. Mohan: a quiet zone (about the 25th percentile of
    pickups) among those within `reach_km` of both. Without `dist`, the
    city-wide busiest, second-busiest and 25th-percentile zones.
    """
    pickups = np.asarray(demand.org, float).sum(axis=1)[:n_nodes]
    order = [int(z) for z in np.argsort(-pickups, kind="stable")]
    ramesh = order[0]
    if dist is None or reach_km is None:
        asc = order[::-1]
        return {"busiest": ramesh, "second": order[1],
                "quiet": int(asc[int(round(0.25 * (n_nodes - 1)))])}
    near = lambda a, b: float(dist[a, b]) <= reach_km and float(dist[b, a]) <= reach_km  # noqa: E731
    suresh = next((z for z in order[1:] if near(ramesh, z)), order[1])
    pool = [z for z in order if z not in (ramesh, suresh) and near(ramesh, z) and near(suresh, z)]
    if not pool:
        pool = [z for z in order if z not in (ramesh, suresh) and near(ramesh, z)] or order[2:]
    asc = pool[::-1]                               # quietest first
    mohan = int(asc[int(round(0.25 * (len(asc) - 1)))])
    return {"busiest": ramesh, "second": int(suresh), "quiet": mohan}


def persona_rows(start_slot: int, T: int, slot_minutes: int = 5) -> np.ndarray:
    """The personas' online slots: their shifts are hours relative to `start_slot`
    (the live start), clipped to the timeline."""
    h0 = start_slot * slot_minutes / 60.0
    return np.stack([schedule_row([(h0 + a, h0 + b) for a, b in p["shifts"]], T=T,
                                  slot_minutes=slot_minutes) for p in people.PERSONAS])


def append_personas(sc, start_slot: int):
    """The scenario with Ramesh, Suresh and Mohan appended as the last drivers, all
    three starting a fresh shift at `start_slot`."""
    from ltf.sim.drivers import DriverPopulation

    dr = sc.drivers
    T = sc.timeline.n_slots
    homes = persona_homes(sc.demand, sc.n_nodes, dist=sc.graph.dist,
                          reach_km=0.8 * float(sc.utility.cfg.utility.max_pickup_km))
    rows = persona_rows(int(start_slot), T, int(sc.timeline.slot_minutes))
    starts = shift_starts(rows)
    pop = DriverPopulation(
        group=np.r_[dr.group, [p["group"] for p in people.PERSONAS]].astype(np.int8),
        archetype=np.r_[dr.archetype, [p["archetype"] for p in people.PERSONAS]].astype(np.int8),
        target_hours=np.r_[dr.target_hours, rows.sum(axis=1) * dr.slot_hours].astype(np.float32),
        home_node=np.r_[dr.home_node, [homes[p["home"]] for p in people.PERSONAS]].astype(np.int16),
        online=np.vstack([dr.online, rows]),
        shift_start=np.vstack([dr.shift_start, starts]),
        n_shifts=np.r_[dr.n_shifts, starts.sum(axis=1)].astype(np.int32),
        slot_hours=dr.slot_hours)
    return dataclasses.replace(sc, drivers=pop)


# --------------------------------------------------------------------------
# runtime
# --------------------------------------------------------------------------
@dataclass
class CityRuntime:
    city_id: str
    bundle: CityBundle
    meta: dict
    cfg: object
    scenario: object                 # test week, personas appended (if asked)
    world_utility: object            # what really happens (all trips)
    dispatch_utility: object         # what the dispatcher believes (pre-test trips)
    models_dir: Path
    omegas: dict
    driver_names: list
    driver_cars: list
    persona_ids: list
    node_lat: np.ndarray
    node_lon: np.ndarray
    demo_start_slot: int
    base_drivers: int
    demo_start_t: float = 0.0        # seconds after the timeline start (to the second)
    window: LiveWindow | None = None  # set for live sessions (current local time)

    @property
    def timeline(self):
        return self.scenario.timeline

    @property
    def drivers(self):
        return self.scenario.drivers

    @property
    def n_nodes(self) -> int:
        return int(self.scenario.n_nodes)

    @property
    def currency(self) -> str:
        return self.meta.get("currency", "$")


def base_driver_names(bundle: CityBundle, n: int) -> list[str]:
    fleet = bundle.fleet()
    if fleet is not None and len(fleet.names) == n:
        return list(fleet.names)
    return people.driver_names(bundle.id, n, bundle.meta.get("country"))


def load_runtime(city_id: str, personas: bool = True, unit: str = "money",
                 bundle_path=None, models_dir=None,
                 window: LiveWindow | None = None) -> CityRuntime:
    """Everything the live app and the offline experiments need for one city.

    Without `window`: the city's test week, starting on day 4 at 18:00 (offline
    results and tests). With a `window` (see :func:`live_window`): those 7 days of
    data, starting at the mapped local time.
    """
    bundle = (load_bundle_from_path(bundle_path) if bundle_path is not None
              else load_bundle(city_id))
    mdir = Path(models_dir) if models_dir is not None else paths.models_dir(bundle.id)
    cfg = make_config(bundle.meta, unit)
    om = read_omegas(mdir, unit)
    if om is not None and om.get("sample_rate"):
        cfg.protocol.sample_rate = float(om["sample_rate"])
    if window is None:
        sc = build_scenario(bundle, cfg, week="test")
        if om is None:
            om = calibrate_city_omegas(bundle, cfg, test_sc=sc)
    else:
        if om is None:          # calibrate on the test week first: it also pins the rate
            om = calibrate_city_omegas(bundle, cfg)
            cfg.protocol.sample_rate = float(om["sample_rate"])
        sc = build_window_scenario(bundle, cfg, window.start, window.end)
    apply_omegas(cfg, om)

    slot_s = cfg.time.slot_minutes * 60.0
    if window is None:
        start_t = float(min(DEMO_DAY * cfg.time.slots_per_day
                            + DEMO_HOUR * cfg.time.slots_per_hour,
                            sc.timeline.n_slots - 1) * slot_s)
    else:
        start_t = float(min(window.start_t, (sc.timeline.n_slots - 1) * slot_s))
    start_slot = int(start_t // slot_s)

    base_n = int(sc.drivers.n)
    names = base_driver_names(bundle, base_n)
    persona_ids: list[int] = []
    if personas:
        sc = append_personas(sc, start_slot)
        names = names + people.persona_names(bundle.id, bundle.meta.get("country"))
        persona_ids = [base_n, base_n + 1, base_n + 2]
    cars = people.driver_cars(bundle.id, sc.drivers.n, bundle.meta.get("country"))
    return CityRuntime(
        city_id=bundle.id, bundle=bundle, meta=bundle.meta, cfg=cfg, scenario=sc,
        world_utility=sc.utility, dispatch_utility=dispatch_utility_for(sc, bundle),
        models_dir=mdir, omegas=om, driver_names=names, driver_cars=cars,
        persona_ids=persona_ids, node_lat=bundle.nodes.lat.to_numpy(float),
        node_lon=bundle.nodes.lon.to_numpy(float), demo_start_slot=start_slot,
        base_drivers=base_n, demo_start_t=start_t, window=window)


def load_live_runtime(city_id: str, now: datetime | None = None, unit: str = "money",
                      bundle_path=None, models_dir=None) -> CityRuntime:
    """A live session's runtime: 7 days of the city's data, starting at its current
    local weekday and time (`now`, default the real clock)."""
    bundle = (load_bundle_from_path(bundle_path) if bundle_path is not None
              else load_bundle(city_id))
    return load_runtime(bundle.id, personas=True, unit=unit, bundle_path=bundle.path,
                        models_dir=models_dir, window=live_window(bundle.meta, now))
