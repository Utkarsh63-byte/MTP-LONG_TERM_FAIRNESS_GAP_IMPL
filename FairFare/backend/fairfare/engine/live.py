"""The live engine: one city in continuous simulated time (CONTRACTS 6.2).

How it works
------------
* **Warm start.** ``run_replay`` plays the research environment with the
  session's rule up to the demo slot (Friday 18:00 in most cities); its fleet
  state becomes the starting state here, with busy drivers placed mid-trip.
* **Events.** Time moves by discrete events processed strictly in time order:
  request arrivals, slot boundaries (shift changes, day rollover), dispatch
  rounds every 30 s, pickups, drop-offs, expiries and the 10-minute metrics
  history. At equal times the order is arrivals, drop-offs, shift changes,
  dispatch, pickups, expiries, history (a drop-off at a boundary frees the
  driver for that boundary's dispatch, as in the research environment). Every
  event time is computed exactly, so ``step(3600)`` and 120 x ``step(30)``
  produce the same city.
* **Dispatch.** Waiting rides x free drivers become a research ``SlotContext``
  built on the dispatcher's tables; the policy is resynced to what really
  happened, every row is explained, then the policy assigns. A shadow policy
  (the other rule: ``kang``, or ``ours`` when the session runs ``kang``) is
  resynced to the same state for the counterfactual.
* **Money.** The world utility of a trip counts for fairness (``cum_utility``)
  the moment it is assigned, as in the research; it is paid out for display
  (``earned``) at drop-off.

All public methods return plain JSON-ready dicts (no NaN, ids are ints).
"""
from __future__ import annotations

import heapq
import math
import time
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np

from ..algorithms import registry
from ..bundle import GROUP_NAMES
from ..sim import people
from . import geometry as geo
from .replay import run_replay

OFFLINE, IDLE, TO_PICKUP, ON_TRIP, OFFERED, REPOSITIONING = 0, 1, 2, 3, 4, 5
STATUS_NAMES = {OFFLINE: "offline", IDLE: "idle", TO_PICKUP: "to_pickup",
                ON_TRIP: "on_trip", OFFERED: "offered", REPOSITIONING: "repositioning"}
REPO_EVENT_KINDS = ("reposition", "reposition_arrived", "reposition_stopped")
REPO_STOP_WHY = {"ride": "a ride was given to them", "offer": "a ride was offered to them",
                 "shift": "the shift ended", "offline": "they went offline"}
RIDE_CODES = {"searching": 0, "offered": 1, "arriving": 2, "on_trip": 3}
FINAL = ("completed", "cancelled", "expired")
STORIES = ("ramesh-or-suresh", "rush-hour", "mohan-waiting")
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
WEEKDAYS_FULL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
                 "Sunday"]
SHORT_ALGO = {"ours": "FairFare", "kang": "The old rule", "nearest": "The nearest-driver rule",
              "greedy_eff": "The value-only greedy rule",
              "greedy": "The paper's greedy rule", "brp": "Balance Ride-Pooling",
              "ours_hungarian": "FairFare with optimal matching",
              "ours_riders": "FairFare + riders"}

# event priorities at equal times
P_ARRIVAL, P_DROPOFF, P_SLOT, P_DISPATCH, P_PICKUP, P_EXPIRY, P_HISTORY = range(7)


class EngineError(Exception):
    """A request the engine cannot honour; ``status`` is the HTTP code to use."""

    status = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message

    def __str__(self) -> str:
        return self.message


class NotFound(EngineError):
    status = 404


class Conflict(EngineError):
    status = 409


class BadRequest(EngineError):
    status = 400


def _num(x, nd: int | None = None):
    """A JSON-safe float (None for NaN / inf), optionally rounded."""
    if x is None:
        return None
    x = float(x)
    if not math.isfinite(x):
        return None
    return round(x, nd) if nd is not None else x


def short_name(name: str) -> str:
    """'Ramesh Kumar' -> 'Ramesh K.'; names already short stay as they are."""
    parts = str(name).split()
    if len(parts) >= 2 and parts[-1].isalpha() and len(parts[-1]) > 2:
        return f"{' '.join(parts[:-1])} {parts[-1][0]}."
    return str(name)


def first_name(name: str) -> str:
    """'Ramesh Kumar' -> 'Ramesh', 'Carlos M.' -> 'Carlos'; 'Driver 2' stays whole."""
    parts = str(name).split()
    if len(parts) >= 2 and parts[1].rstrip(".").isalpha():
        return parts[0]
    return str(name)


def _unique(ids) -> list:
    out = []
    for v in ids:
        if v is not None and int(v) not in out:
            out.append(int(v))
    return out


@dataclass(eq=False)
class Ride:
    id: int
    o: int
    d: int
    pickup: tuple
    dropoff: tuple
    pickup_name: str
    dropoff_name: str
    requested_at: float
    expires_at: float
    manual: bool
    rider_name: str | None
    fare: float
    distance_km: float
    duration_min: float
    req_index: int = -1
    status: str = "searching"
    assigned_at: float | None = None
    picked_at: float | None = None
    dropped_at: float | None = None
    ended_at: float | None = None
    driver: int = -1
    decision_id: int | None = None
    offer_id: int | None = None
    declined: set = field(default_factory=set)
    utility: float = 0.0
    pickup_min: float = 0.0
    trip_min: float = 0.0
    drop_at: float = float("nan")
    slots_added: int = 0
    token: int = 0
    _trip_path: object = None
    pay: float = 0.0               # what the driver is paid: driver share x fare
    outside_km: float = 0.0        # drop-off beyond the zones (straight line)
    extra_min: float = 0.0         # minutes to drive that extra part


@dataclass(eq=False)
class Offer:
    id: int
    ride_id: int
    driver_id: int
    decision_id: int | None
    t: float
    expires_real: float
    pickup_km: float
    pickup_min: float
    trip_km: float
    trip_min: float
    utility: float
    slots: int
    fare: float
    traffic: float
    status: str = "open"           # open | accepted | declined | expired | withdrawn
    trip_value: float = 0.0        # what the loaded leg is worth (utility = this - deadhead)
    deadhead_cost: float = 0.0     # what the empty drive to the pickup costs


class LiveEngine:
    """One city, continuous simulated time, every number from the research code."""

    dispatch_interval_s = 30
    offer_timeout_s = 15
    patience_s = 120               # a rider gets a driver within 2 minutes or the ride expires
    min_group_for_ratio = 3        # drivers (>= 2 h online) per group before a PT/FT ratio
    default_driver_share = 0.75    # drivers keep this share of the fare if the city sets none
    history_every_s = 600
    history_keep = 1000
    decisions_keep = 500
    finished_keep = 2000
    events_keep = 5000
    top_candidates = 8

    def __init__(self, runtime, algo_id: str = "ours", speed: float = 10.0,
                 start_t: float | None = None, warm_start: bool = True,
                 allow_untrained: bool = False, clock=time.monotonic, seed: int = 0,
                 reposition: str = "off"):
        self.rt = runtime
        self.sc = sc = runtime.scenario
        self.cfg = runtime.cfg
        self.tl = sc.timeline
        self.dr = sc.drivers
        self.rq = sc.requests
        self.world = runtime.world_utility
        self.du = runtime.dispatch_utility
        self.graph = sc.graph
        self.tau = self.world.tt.tau
        self.n = int(self.dr.n)
        self.T = int(self.tl.n_slots)
        self.slot_s = float(self.tl.slot_minutes * 60)
        self.slot_minutes = float(self.tl.slot_minutes)
        self.slots_per_day = int(round(86400.0 / self.slot_s))
        self.t_end = self.T * self.slot_s
        self.clock = clock
        self.seed = int(seed)
        self.allow_untrained = bool(allow_untrained)
        self.speed = self._check_speed(speed)
        self.running = False
        self.traffic = 1.0
        self.surge = 1.0
        # Every ride competes with the whole fleet and waits at most `patience_s`. The
        # app's service guarantee is always on, the same for every rule: a rider-tab
        # ride is never left waiting while a free driver is within reach, and neither
        # is a background ride at its last dispatch round (see _dispatch_round).

        self.persona_ids = [int(v) for v in runtime.persona_ids]
        self._personas = set(self.persona_ids)
        self.names = list(runtime.driver_names)
        self.cars = list(runtime.driver_cars)
        self.group = np.asarray(self.dr.group)
        self.home = np.asarray(self.dr.home_node, np.int64)
        self.online_total = np.asarray(self.dr.online_slots)
        self.online_hours_total = np.asarray(self.dr.online_hours, float)
        self.zones = geo.ZoneIndex(runtime.bundle.zones)
        self.zone_names = [runtime.bundle.node_name(z) for z in range(runtime.n_nodes)]
        self.rotation = float(runtime.meta.get("grid_rotation_deg") or 0.0)
        self.tariff = dict(runtime.meta.get("tariff") or {})
        self.driver_share = float(self.tariff.get("driver_share", self.default_driver_share))
        self.currency = runtime.currency
        self.max_pickup_km = float(self.cfg.utility.max_pickup_km)
        self.min_hours_rate = float(self.cfg.fairness.min_hours_for_rate)
        self.places = list(runtime.bundle.places)
        ts0 = self.tl.ts[0].astype("datetime64[s]").astype(np.int64)
        self._week0 = datetime(1970, 1, 1) + timedelta(seconds=int(ts0))

        # the live clock starts at `exact` (a live session: the city's local time, to
        # the second); the warm start runs to the slot before it, then time moves on
        if start_t is None:
            exact = float(getattr(runtime, "demo_start_t", 0.0)
                          or runtime.demo_start_slot * self.slot_s)
        else:
            exact = float(start_t)
        start_slot = int(exact // self.slot_s)
        self.start_slot = min(max(start_slot, 0), self.T)
        self.start_t = self.start_slot * self.slot_s
        self.t = self.start_t

        self.algo_id = algo_id
        self.policy = self._new_policy(algo_id, reset=not warm_start)
        self.shadow_id, self.shadow = self._new_shadow()
        self._story_pols: dict = {}

        self._init_state()
        self._init_arrivals()
        if warm_start:
            self._warm_start()
        else:
            self._cold_start()
        self._repo_setup()
        if reposition != "off":
            self.set_reposition(reposition)
        self._next_slot_k = self.start_slot
        self._next_dispatch_k = int(math.ceil(self.start_t / self.dispatch_interval_s))
        self._next_hist_k = int(self.start_t // self.history_every_s) + 1
        if min(exact, self.t_end) > self.t:
            self.step(min(exact, self.t_end) - self.t)

    # ==================================================================
    # set-up
    # ==================================================================
    def _new_policy(self, algo_id: str, reset: bool = True):
        try:
            registry.get_spec(algo_id)
        except KeyError:
            raise BadRequest(f"Unknown algorithm '{algo_id}'.") from None
        try:
            pol = registry.make_policy(algo_id, self.cfg, self.sc,
                                       models_dir=self.rt.models_dir,
                                       allow_untrained=self.allow_untrained)
        except NotImplementedError:
            raise BadRequest(f"Algorithm '{algo_id}' is declared but not built yet.") from None
        if reset and hasattr(pol, "reset"):
            pol.reset(self.sc)
        return pol

    def _new_shadow(self):
        sid = "ours" if self.algo_id == "kang" else "kang"
        try:
            pol = registry.make_policy(sid, self.cfg, self.sc, models_dir=self.rt.models_dir,
                                       allow_untrained=self.allow_untrained)
        except (FileNotFoundError, KeyError, NotImplementedError):
            return sid, None
        pol.reset(self.sc)
        return sid, pol

    def _init_state(self) -> None:
        n = self.n
        self.status = np.zeros(n, np.int8)
        self.node = self.home.copy()
        self.lat = np.zeros(n)
        self.lon = np.zeros(n)
        self.bearing = np.zeros(n)
        self.path: list = [None] * n
        self.path_t0 = np.zeros(n)
        self.path_t1 = np.zeros(n)
        self.busy_until = np.full(n, np.nan)
        self.cum_utility = np.zeros(n)
        self.earned = np.zeros(n)
        self.busy_slots = np.zeros(n, np.int64)
        self.n_trips = np.zeros(n, np.int64)
        self.trips_done = np.zeros(n, np.int64)
        self.online_acc = np.zeros(n)
        self.online_since = np.full(n, np.nan)
        self.offer_of = np.full(n, -1, np.int64)
        self.ride_of = np.full(n, -1, np.int64)
        self.manual = np.zeros(n, bool)
        self.override = np.full(n, -1, np.int8)        # -1 schedule, 0 offline, 1 online
        self.idle_since = np.full(n, np.nan)
        self.day_online0 = np.zeros(n)
        self.day_earned0 = np.zeros(n)
        self.day_trips0 = np.zeros(n, np.int64)
        self.recent = [deque(maxlen=10) for _ in range(n)]
        self._cur_slot = self.start_slot - 1

        self._rides: dict[int, Ride] = {}             # active rides
        self._waiting: dict[int, Ride] = {}
        self._rider_rides: dict[int, Ride] = {}       # every rider-tab ride
        self._finished: OrderedDict[int, Ride] = OrderedDict()
        self._offers: dict[int, Offer] = {}
        self._decisions: OrderedDict[int, dict] = OrderedDict()
        self._events: deque = deque(maxlen=self.events_keep)
        self._ride_updates: dict[int, None] = {}
        self._heap: list = []
        self._seq = 0
        self._next_ride_id = int(self.rq.n) + 1
        self._next_offer_id = 1
        self._next_decision_id = 1
        self._served = 0
        self._expired = 0
        self._waits: deque = deque()                  # (picked_at, wait seconds)
        self._history: deque = deque(maxlen=self.history_keep)
        self._last_metrics = -math.inf

    def _init_arrivals(self) -> None:
        rq = self.rq
        n = int(rq.n)
        rel_min = ((rq.ts.astype("datetime64[m]") - self.tl.ts[0].astype("datetime64[m]"))
                   .astype(np.int64))
        off = np.random.default_rng([self.seed, 11]).integers(0, 60, n)
        self._arr_t = rel_min * 60.0 + off
        self._u_keep = np.random.default_rng([self.seed, 12]).random(n)
        self._u_extra = np.random.default_rng([self.seed, 13]).random(n)
        order = np.argsort(self._arr_t, kind="stable")
        self._arr_order = order
        self._arr_sorted = self._arr_t[order]
        self._arr_ptr = int(np.searchsorted(self._arr_sorted, self.start_t, side="left"))

    def _cold_start(self) -> None:
        s0 = self.start_slot
        for v in range(self.n):
            self.lat[v], self.lon[v] = self.zones.random_point(int(self.node[v]),
                                                               (self.seed, 21, v))
            if s0 > 0 and self.dr.online[v, s0 - 1]:
                self.status[v] = IDLE
                self.online_since[v] = self.start_t
                self.idle_since[v] = self.start_t
        self._snapshot_day(self._day_start(self.start_t))

    def _warm_start(self) -> None:
        sc, dr, rq = self.sc, self.dr, self.rq
        s0 = self.start_slot
        res = run_replay(sc, self.policy, self.du, method=self.algo_id, stop_slot=s0,
                         record_hours=True)
        st = res.meta["state"]
        self.cum_utility = np.asarray(res.cum_utility, float).copy()
        self.busy_slots = np.asarray(res.busy_slots, np.int64).copy()
        self.n_trips = np.asarray(res.n_trips, np.int64).copy()
        self.node = np.asarray(st["node"], np.int64).copy()
        self.online_acc = np.asarray(st["online_so_far"], float) * self.slot_s

        a_drv = res.assign_drv
        a_drop = (res.assign_slot.astype(float) + res.assign_occupancy) * self.slot_s
        done = a_drop <= self.start_t
        # pay for the replayed trips: the driver's share of each ride's fare
        a_pay = np.zeros(len(a_drv))
        for k in np.flatnonzero(done):
            ride = self._background_ride(int(res.assign_req[k]),
                                         float(res.assign_slot[k]) * self.slot_s)
            a_pay[k] = ride.pay
        self.earned = np.bincount(a_drv[done], weights=a_pay[done],
                                  minlength=self.n).astype(float)
        self.trips_done = np.bincount(a_drv[done], minlength=self.n).astype(np.int64)
        for k in np.flatnonzero(done)[np.argsort(a_drop[done], kind="stable")]:
            i = int(res.assign_req[k])
            self.recent[int(a_drv[k])].append({
                "t": _num(a_drop[k], 1), "clock": self.clock_str(a_drop[k]),
                "ride_id": i + 1, "earn": _num(a_pay[k], 2),
                "from": self.zone_names[int(rq.o[i])], "to": self.zone_names[int(rq.d[i])]})

        # "today" = since 00:00 of the current simulated day
        day0 = self._day_start(self.start_t)
        s_day = int(day0 // self.slot_s)
        today_online = dr.online[:, s_day:s0].sum(axis=1) * self.slot_s
        self.day_online0 = self.online_acc - today_online
        today = done & (a_drop > day0)
        self.day_earned0 = self.earned - np.bincount(
            a_drv[today], weights=a_pay[today], minlength=self.n)
        self.day_trips0 = self.trips_done - np.bincount(a_drv[today], minlength=self.n)

        busy_until = st["busy_until"]
        last = st["last_assign"]
        a_from = res.meta["assign_from"]
        for v in range(self.n):
            k = int(last[v])
            if busy_until[v] > s0 and k >= 0:
                self._resume_trip(v, k, res, a_from, float(busy_until[v]) * self.slot_s)
                continue
            self.lat[v], self.lon[v] = self.zones.random_point(int(self.node[v]),
                                                               (self.seed, 21, v))
            if s0 > 0 and dr.online[v, s0 - 1]:
                self.status[v] = IDLE
                self.online_since[v] = self.start_t
                starts = np.flatnonzero(dr.shift_start[v, :s0])
                since = starts[-1] * self.slot_s if len(starts) else 0.0
                if k >= 0:
                    since = max(since, float(a_drop[k]))
                self.idle_since[v] = min(since, self.start_t)

        sph = int(round(3600.0 / self.slot_s))
        for h in res.meta["hourly"]:
            hours = h["online_so_far"] * self.slot_s / 3600.0
            stats = self._rate_stats(h["cum_utility"], hours)
            self._history.append(self._history_point(h["h"] * sph * self.slot_s, stats,
                                                     float(np.sum(h["cum_utility"]))))

    def _resume_trip(self, v: int, k: int, res, a_from, drop_t: float) -> None:
        """Place a driver who is busy at the warm start mid-way through their trip."""
        rq = self.rq
        i = int(res.assign_req[k])
        g, o, d = int(a_from[k]), int(rq.o[i]), int(rq.d[i])
        slot = int(res.assign_slot[k])
        p = int(self.tl.profile[slot])
        t_assign = slot * self.slot_s
        pickup_min = float(self.tau[g, o, p])
        trip_min = float(self.tau[o, d, p])
        t_pick = min(t_assign + pickup_min * 60.0, drop_t)
        ride = self._background_ride(i, t_assign, copy=0)
        ride.status = "arriving"
        ride.assigned_at = t_assign
        ride.driver = v
        ride.utility = float(res.assign_utility[k])
        ride.pickup_min = pickup_min
        ride.trip_min = trip_min
        ride.duration_min = trip_min
        ride.drop_at = drop_t
        ride.slots_added = int(res.assign_occupancy[k])
        self._rides[ride.id] = ride
        self.ride_of[v] = ride.id
        self.online_since[v] = self.start_t
        self.busy_until[v] = drop_t
        start = self.zones.random_point(g, (self.seed, 23, k))
        if t_pick > self.start_t:
            self.status[v] = TO_PICKUP
            self._set_path(v, geo.l_path(start, ride.pickup, self.rotation), t_assign, t_pick)
            self._push(t_pick, P_PICKUP, "pickup", (ride.id, ride.token))
        else:
            ride.status = "on_trip"
            ride.picked_at = t_pick
            self.status[v] = ON_TRIP
            self._set_path(v, self._trip_path(ride), t_pick, drop_t)
            self._push(drop_t, P_DROPOFF, "dropoff", (ride.id, ride.token))
        lat, lon, brg = self._position(v)
        self.lat[v], self.lon[v], self.bearing[v] = lat, lon, brg

    # ==================================================================
    # small helpers
    # ==================================================================
    @staticmethod
    def _check_speed(x) -> float:
        try:
            x = float(x)
        except (TypeError, ValueError):
            raise BadRequest("Speed must be a number.") from None
        if not (0.0 < x <= 3600.0):
            raise BadRequest("Speed must be between 0 and 3600 times real time.")
        return x

    def _push(self, t: float, prio: int, kind: str, payload) -> None:
        self._seq += 1
        heapq.heappush(self._heap, (float(t), prio, self._seq, kind, payload))

    def _day_start(self, t: float) -> float:
        return math.floor(t / 86400.0) * 86400.0

    def _snapshot_day(self, _t: float) -> None:
        self.day_online0 = self.online_seconds()
        self.day_earned0 = self.earned.copy()
        self.day_trips0 = self.trips_done.copy()

    def _slot_now(self) -> int:
        return min(max(int(self.t // self.slot_s), 0), self.T - 1)

    def _profile_now(self) -> int:
        return int(self.tl.profile[self._slot_now()])

    def _when(self, t: float | None = None) -> datetime:
        return self._week0 + timedelta(seconds=float(self.t if t is None else t))

    def clock_str(self, t: float | None = None) -> str:
        w = self._when(t)
        return f"{WEEKDAYS[w.weekday()]} {w.hour:02d}:{w.minute:02d}"

    def _iso(self, t: float | None = None) -> str:
        return self._when(t).isoformat(timespec="seconds")

    def _money(self, x) -> str:
        x = float(x)
        sign = "-" if x < 0 else ""
        return f"{sign}{self.currency}{abs(x):,.2f}"

    def _algo_label(self, algo_id: str) -> str:
        if algo_id in SHORT_ALGO:
            return SHORT_ALGO[algo_id]
        return registry.algorithm_name(algo_id).split(" (")[0]

    def online_seconds(self) -> np.ndarray:
        """Seconds each driver has been online this week, up to now."""
        live = np.where(np.isnan(self.online_since), 0.0, self.t - self.online_since)
        return self.online_acc + live

    def _check_driver(self, driver_id) -> int:
        try:
            v = int(driver_id)
        except (TypeError, ValueError):
            raise NotFound(f"There is no driver {driver_id!r}.") from None
        if not 0 <= v < self.n:
            raise NotFound(f"There is no driver {driver_id}; ids run from 0 to {self.n - 1}.")
        return v

    def _should_be_online(self, v: int) -> bool:
        if self.override[v] >= 0:
            return bool(self.override[v] == 1)
        s = self._cur_slot
        return bool(0 <= s < self.T and self.dr.online[v, s])

    def _set_path(self, v: int, path, t0: float, t1: float) -> None:
        self.path[v] = path
        self.path_t0[v] = t0
        self.path_t1[v] = t1

    def _free_mask(self) -> np.ndarray:
        """Drivers the dispatcher may use: idle, or repositioning (a ride interrupts it)."""
        return (self.status == IDLE) | (self.status == REPOSITIONING)

    def _position(self, v: int) -> tuple[float, float, float]:
        st = self.status[v]
        p = self.path[v]
        if st in (TO_PICKUP, ON_TRIP, REPOSITIONING) and p is not None:
            t0, t1 = self.path_t0[v], self.path_t1[v]
            frac = 1.0 if t1 <= t0 else (self.t - t0) / (t1 - t0)
            return p.position(frac)
        return float(self.lat[v]), float(self.lon[v]), float(self.bearing[v])

    def _zone_now(self, v: int) -> int:
        if self.status[v] in (TO_PICKUP, ON_TRIP):    # moving drivers: node (half-way rule)
            lat, lon, _ = self._position(v)
            return self.zones.zone_of(lat, lon)
        return int(self.node[v])

    def _trip_path(self, ride: Ride):
        if ride._trip_path is None:
            ride._trip_path = geo.l_path(ride.pickup, ride.dropoff, self.rotation)
        return ride._trip_path

    def _trip_km_min(self, o: int, d: int, a, b, p: int) -> tuple[float, float]:
        if o == d:
            km = max(float(self.graph.intra[o]), 1.3 * geo.distance_km(a, b))
        else:
            km = float(self.graph.dist[o, d])
        return km, float(self.tau[o, d, p]) * self.traffic

    def _fare(self, km: float, minutes: float) -> float:
        t = self.tariff
        raw = (float(t.get("base", 0.0)) + float(t.get("per_km", 0.0)) * km
               + float(t.get("per_min", 0.0)) * minutes)
        return max(float(t.get("min_fare", 0.0)), raw) * max(1.0, self.surge)

    def _pay(self, fare: float) -> float:
        """The driver's pay for a trip: their share of the rider's fare."""
        return round(self.driver_share * float(fare), 2)

    def _slots_for(self, minutes: float) -> int:
        return max(1, int(math.ceil(minutes / self.slot_minutes)))

    # ==================================================================
    # time
    # ==================================================================
    def play(self) -> None:
        if self.t < self.t_end:
            self.running = True

    def pause(self) -> None:
        self.running = False

    def set_speed(self, x) -> None:
        self.speed = self._check_speed(x)

    def set_traffic(self, x) -> None:
        try:
            x = float(x)
        except (TypeError, ValueError):
            raise BadRequest("Traffic must be a number.") from None
        if not (0.25 <= x <= 4.0):
            raise BadRequest("Traffic must be between 0.25 and 4 (1 = normal).")
        self.traffic = x

    def _last_round(self, ride: Ride) -> bool:
        """True when this dispatch round is the ride's last: it expires before the next."""
        return self.t + self.dispatch_interval_s > ride.expires_at + 1e-9

    def _guarantee_reason(self, ride: Ride) -> str | None:
        """Why the service guarantee serves a ride the rule left waiting, if it does:
        a rider-tab ride at once, a background ride at its last round."""
        if ride.manual or self._last_round(ride):
            return "guarantee"
        return None

    def _patience_words(self) -> str:
        """'2 minutes' for the 120 s a rider waits."""
        m = self.patience_s / 60.0
        return f"{m:g} minute{'' if m == 1 else 's'}"

    def _wait_fraction(self, ride: Ride) -> float:
        """How much of its patience a ride has used, 0 (just asked) to 1."""
        span = max(ride.expires_at - ride.requested_at, 1e-9)
        return min(1.0, max(0.0, (self.t - ride.requested_at) / span))

    def suggested_pickup(self) -> dict | None:
        """The Rider tab's default pickup.

        Next to the drivers open in a Driver tab (the free ones first), else where
        most demo drivers can reach. Among the places most of them can reach, the
        one nearest (straight line) to all of them. Only a suggestion: the ride
        then competes with the whole fleet like any other.
        """
        if not self.places:
            return None
        manual = [int(v) for v in np.flatnonzero(self.manual)]
        free = self._free_mask()
        vs = ([v for v in manual if free[v]]
              or [v for v in manual if self.status[v] != OFFLINE]
              or [v for v in self.persona_ids if self.status[v] != OFFLINE]
              or list(self.persona_ids))
        if not vs:
            pl = self.places[0]
            return self._latlon((pl["lat"], pl["lon"]), pl["name"])
        dist = self.graph.dist
        pts = [self._position(v)[:2] for v in vs]

        def key(pl):
            z = self.zones.zone_of(pl["lat"], pl["lon"])
            reach = sum(float(dist[int(self.node[v]), z]) <= self.max_pickup_km for v in vs)
            far = max(geo.distance_km((pl["lat"], pl["lon"]), q) for q in pts)
            return (-reach, far)

        pl = min(self.places, key=key)
        return self._latlon((pl["lat"], pl["lon"]), pl["name"])

    def set_surge(self, x) -> None:
        try:
            x = float(x)
        except (TypeError, ValueError):
            raise BadRequest("Surge must be a number.") from None
        if not (0.0 <= x <= 5.0):
            raise BadRequest("Surge must be between 0 and 5 (1 = normal demand).")
        self.surge = x

    def advance(self, real_dt: float) -> None:
        """Move time by real_dt * speed if running; always time out late offers."""
        real_dt = max(0.0, float(real_dt))
        if self.running and real_dt > 0:
            self.step(real_dt * self.speed)
        self._expire_offers()

    def step(self, sim_seconds: float) -> None:
        """Move simulated time forward, processing every event once, in order."""
        dt = float(sim_seconds)
        if not (dt >= 0.0) or not math.isfinite(dt):
            raise BadRequest("Time can only move forward.")
        target = min(self.t + dt, self.t_end)
        self._run_until(target)
        if target > self.t:
            self._accumulate(target - self.t)
        self.t = max(self.t, target)
        if self.t >= self.t_end:
            self.running = False

    def _run_until(self, target: float) -> None:
        inf = math.inf
        while True:
            best_t, best_p, src = inf, 99, None
            if self._arr_ptr < len(self._arr_sorted):
                best_t, best_p, src = float(self._arr_sorted[self._arr_ptr]), P_ARRIVAL, "arr"
            if self._heap:
                ht, hp = self._heap[0][0], self._heap[0][1]
                if (ht, hp) < (best_t, best_p):
                    best_t, best_p, src = ht, hp, "heap"
            for t_, p_, s_ in ((self._next_slot_k * self.slot_s, P_SLOT, "slot"),
                               (self._next_dispatch_k * float(self.dispatch_interval_s),
                                P_DISPATCH, "dispatch"),
                               (self._next_hist_k * float(self.history_every_s),
                                P_HISTORY, "hist")):
                if (t_, p_) < (best_t, best_p):
                    best_t, best_p, src = t_, p_, s_
            if src is None or best_t > target:
                return
            if best_t > self.t:
                self._accumulate(best_t - self.t)
                self.t = best_t
            if src == "arr":
                i = int(self._arr_order[self._arr_ptr])
                self._arr_ptr += 1
                self._spawn_background(i)
            elif src == "heap":
                _, _, _, kind, payload = heapq.heappop(self._heap)
                if kind == "pickup":
                    self._on_pickup(*payload)
                elif kind == "dropoff":
                    self._on_dropoff(*payload)
                elif kind == "expiry":
                    self._on_expiry(payload)
                elif kind == "extra":
                    self._add_background(*payload)
                elif kind == "repo_mid":
                    self._on_repo_mid(*payload)
                elif kind == "repo_arrive":
                    self._on_repo_arrive(*payload)
            elif src == "slot":
                s = self._next_slot_k
                self._next_slot_k += 1
                self._on_slot(s)
            elif src == "dispatch":
                self._next_dispatch_k += 1
                self._dispatch()
            else:
                self._next_hist_k += 1
                self._history.append(self._history_point(
                    self.t, self._rate_stats(self.cum_utility, self.online_seconds() / 3600.0),
                    float(self.cum_utility.sum())))

    # ==================================================================
    # requests
    # ==================================================================
    def _background_ride(self, i: int, t: float, copy: int = 0) -> Ride:
        o, d = int(self.rq.o[i]), int(self.rq.d[i])
        a = self.zones.random_point(o, (self.seed, 1, i, copy, 0))
        b = self.zones.random_point(d, (self.seed, 1, i, copy, 1))
        p = int(self.tl.profile[min(int(t // self.slot_s), self.T - 1)])
        km, minutes = self._trip_km_min(o, d, a, b, p)
        if copy == 0:
            rid = i + 1
        else:
            rid = self._next_ride_id
            self._next_ride_id += 1
        fare = self._fare(km, minutes)
        return Ride(id=rid, o=o, d=d, pickup=a, dropoff=b, pickup_name=self.zone_names[o],
                    dropoff_name=self.zone_names[d], requested_at=float(t),
                    expires_at=float(t) + self.patience_s, manual=False, rider_name=None,
                    fare=fare, distance_km=km, duration_min=minutes,
                    req_index=i, pay=self._pay(fare))

    def _spawn_background(self, i: int) -> None:
        s = self.surge
        if s < 1.0 and self._u_keep[i] >= s:
            return
        self._add_background(i, 0)
        if s > 1.0:
            extra = s - 1.0
            k = int(math.floor(extra)) + (1 if self._u_extra[i] < extra - math.floor(extra)
                                          else 0)
            for c in range(1, k + 1):
                dt = float(np.random.default_rng([self.seed, 14, i, c]).random()) * self.slot_s
                self._push(self.t + dt, P_ARRIVAL, "extra", (i, c))

    def _add_background(self, i: int, copy: int) -> None:
        ride = self._background_ride(i, self.t, copy)
        self._enqueue(ride)

    def _enqueue(self, ride: Ride) -> None:
        free = np.flatnonzero(self._free_mask())
        self._cov[1] += 1
        if len(free) and bool((self.graph.dist[self.node[free], ride.o]
                               <= self.max_pickup_km).any()):
            self._cov[0] += 1
        self._rides[ride.id] = ride
        self._waiting[ride.id] = ride
        if ride.manual:
            self._rider_rides[ride.id] = ride
            self._ride_updates[ride.id] = None
        self._push(ride.expires_at, P_EXPIRY, "expiry", ride.id)
        self._event("requested", ride, text=f"Ride #{ride.id} requested at {ride.pickup_name}")

    @staticmethod
    def _parse_point(pt, label: str) -> tuple[float, float, str | None]:
        if not isinstance(pt, dict):
            raise BadRequest(f"The {label} must be an object with lat and lon.")
        try:
            lat, lon = float(pt["lat"]), float(pt["lon"])
        except (KeyError, TypeError, ValueError):
            raise BadRequest(f"The {label} needs numeric lat and lon.") from None
        if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90
                and -180 <= lon <= 180):
            raise BadRequest(f"The {label} is not a valid position.")
        name = pt.get("name")
        return lat, lon, (str(name) if name not in (None, "") else None)

    def _rider_trip(self, pickup, dropoff):
        """A rider-tab trip: pickups inside the service area, drop-offs up to
        `MAX_DROPOFF_OUT_KM` beyond it (the extra part priced by road distance)."""
        plat, plon, pname = self._parse_point(pickup, "pickup")
        dlat, dlon, dname = self._parse_point(dropoff, "drop-off")
        if geo.distance_km((plat, plon), (dlat, dlon)) < 0.05:
            raise BadRequest("The pickup and the drop-off are the same place; choose "
                             "somewhere to go.")
        city = self.rt.meta.get("name", "the city")
        o, out_o = self.zones.locate(plat, plon)
        if out_o > 0:
            raise BadRequest(f"Pickups must be inside FairFare's {city} area; this point is "
                             f"{out_o:.0f} km outside it.")
        d, out_d = self.zones.locate(dlat, dlon)
        if out_d > geo.MAX_DROPOFF_OUT_KM:
            raise BadRequest(f"That drop-off is {out_d:.0f} km outside FairFare's {city} "
                             f"area; drop-offs can be at most "
                             f"{geo.MAX_DROPOFF_OUT_KM:.0f} km outside it.")
        p = self._profile_now()
        km, minutes = self._trip_km_min(o, d, (plat, plon), (dlat, dlon), p)
        extra_min = 0.0
        if out_d > 0:
            extra_km = geo.ROAD_FACTOR * out_d
            speed = float(self.world.tt.city_speed[p])          # km/h at this hour
            extra_min = extra_km / max(speed, 1.0) * 60.0 * self.traffic
            km += extra_km
            minutes += extra_min
        return ((plat, plon), pname or self.zone_names[o], o,
                (dlat, dlon), dname or self.zone_names[d], d, km, minutes, p,
                out_d, extra_min)

    def _pickup_eta(self, o: int, p: int) -> float | None:
        free = np.flatnonzero(self._free_mask())
        if len(free) == 0:
            return None
        g = self.node[free]
        ok = self.graph.dist[g, o] <= self.max_pickup_km
        if not ok.any():
            return None
        return float(np.min(self.tau[g[ok], o, p])) * self.traffic

    def _latlon(self, pt, name) -> dict:
        return {"lat": round(float(pt[0]), 5), "lon": round(float(pt[1]), 5), "name": name}

    def quote(self, pickup, dropoff) -> dict:
        a, an, o, b, bn, d, km, minutes, p, out_d, _extra = self._rider_trip(pickup, dropoff)
        eta = self._pickup_eta(o, p)
        fare = self._fare(km, minutes)
        return {"fare": _num(fare, 2), "currency": self.currency,
                "distance_km": _num(km, 2), "duration_min": _num(minutes, 1),
                "pickup_eta_min": _num(eta, 1), "traffic_factor": self.traffic,
                "pickup": self._latlon(a, an), "dropoff": self._latlon(b, bn),
                "pickup_zone": self.zone_names[o], "dropoff_zone": self.zone_names[d],
                "dropoff_outside_km": _num(out_d, 2), "driver_pay": _num(self._pay(fare), 2),
                "driver_share": self.driver_share}

    def request_ride(self, pickup, dropoff, rider_name: str | None = None) -> dict:
        """A ride from the Rider tab; dispatched at the next 30 s boundary."""
        a, an, o, b, bn, d, km, minutes, _p, out_d, extra = self._rider_trip(pickup, dropoff)
        rid = self._next_ride_id
        self._next_ride_id += 1
        fare = self._fare(km, minutes)
        ride = Ride(id=rid, o=o, d=d, pickup=a, dropoff=b, pickup_name=an, dropoff_name=bn,
                    requested_at=self.t, expires_at=self.t + self.patience_s, manual=True,
                    rider_name=(str(rider_name) if rider_name else "Rider"),
                    fare=fare, distance_km=km, duration_min=minutes, pay=self._pay(fare),
                    outside_km=out_d, extra_min=extra)
        self._enqueue(ride)
        return self._ride_dict(ride)

    def _find_ride(self, ride_id) -> Ride:
        try:
            rid = int(ride_id)
        except (TypeError, ValueError):
            raise NotFound(f"There is no ride {ride_id!r}.") from None
        ride = self._rides.get(rid) or self._rider_rides.get(rid) or self._finished.get(rid)
        if ride is None:
            raise NotFound(f"There is no ride #{rid} (or it finished long ago).")
        return ride

    def ride(self, ride_id) -> dict:
        return self._ride_dict(self._find_ride(ride_id))

    def cancel_ride(self, ride_id) -> dict:
        ride = self._find_ride(ride_id)
        if ride.status in FINAL:
            raise Conflict(f"Ride #{ride.id} is already {ride.status}.")
        if ride.status == "on_trip":
            raise Conflict(f"Ride #{ride.id} is already on its way to the drop-off.")
        if ride.status == "offered":
            offer = self._offers.get(ride.offer_id) if ride.offer_id is not None else None
            if offer is not None and offer.status == "open":
                offer.status = "withdrawn"
                self.offer_of[offer.driver_id] = -1
                if self.status[offer.driver_id] == OFFERED:
                    self.status[offer.driver_id] = IDLE
            ride.offer_id = None
        elif ride.status == "arriving":
            self._release_driver(ride)
        self._waiting.pop(ride.id, None)
        ride.status = "cancelled"
        ride.ended_at = self.t
        ride.token += 1
        self._finish(ride)
        self._event("cancelled", ride, text=f"Ride #{ride.id} was cancelled")
        return self._ride_dict(ride)

    def _release_driver(self, ride: Ride) -> None:
        """A cancelled pickup: the driver stops where they are, nothing is earned."""
        v = ride.driver
        lat, lon, brg = self._position(v)
        self.lat[v], self.lon[v], self.bearing[v] = lat, lon, brg
        self.path[v] = None
        self.node[v] = self.zones.zone_of(lat, lon)
        self.cum_utility[v] -= ride.utility
        self.n_trips[v] -= 1
        spent = max(0.0, self.t - (ride.assigned_at or self.t))
        self.busy_slots[v] += (int(math.ceil(spent / self.slot_s)) if spent > 0 else 0) \
            - ride.slots_added
        self.busy_until[v] = np.nan
        self.ride_of[v] = -1
        self._served -= 1
        if self._should_be_online(v):
            self.status[v] = IDLE
            self.idle_since[v] = self.t
            self._repo_next[v] = self.t
        else:
            self._go_offline(v)

    def _finish(self, ride: Ride) -> None:
        self._rides.pop(ride.id, None)
        self._waiting.pop(ride.id, None)
        if ride.manual:
            self._ride_updates[ride.id] = None
        else:
            self._finished[ride.id] = ride
            while len(self._finished) > self.finished_keep:
                self._finished.popitem(last=False)

    def _on_expiry(self, ride_id: int) -> None:
        ride = self._rides.get(ride_id)
        if ride is None or ride.status != "searching" or self.t < ride.expires_at - 1e-9:
            return
        self._expire(ride)

    def _expire(self, ride: Ride) -> None:
        ride.status = "expired"
        ride.ended_at = self.t
        self._expired += 1
        self._finish(ride)
        mins = (self.t - ride.requested_at) / 60.0
        self._event("expired", ride, text=f"Ride #{ride.id} at {ride.pickup_name} expired "
                                          f"after {mins:.0f} minutes without a driver")

    # ==================================================================
    # shifts
    # ==================================================================
    def _go_online(self, v: int, at_home: bool) -> None:
        if at_home:
            h = int(self.home[v])
            self.node[v] = h
            self.lat[v], self.lon[v] = self.zones.random_point(
                h, (self.seed, 22, v, max(self._cur_slot, 0)))
        self.status[v] = IDLE
        self.online_since[v] = self.t
        self.idle_since[v] = self.t
        self._repo_next[v] = self.t
        self._repo_spell[v] = 0
        self._repo_last[v] = -1

    def _go_offline(self, v: int) -> None:
        if not np.isnan(self.online_since[v]):
            self.online_acc[v] += self.t - self.online_since[v]
        self.online_since[v] = np.nan
        self.status[v] = OFFLINE
        self.idle_since[v] = np.nan

    def _on_slot(self, s: int) -> None:
        self._cur_slot = s
        if s >= self.T:
            return
        if s % self.slots_per_day == 0:
            self._snapshot_day(self.t)
        sched = self.dr.online[:, s]
        desired = np.where(self.override >= 0, self.override == 1, sched)
        st = self.status
        for v in np.flatnonzero((st == OFFLINE) & desired):
            v = int(v)
            fresh = self.override[v] < 0 and bool(self.dr.shift_start[v, s])
            self._go_online(v, at_home=fresh)
        for v in np.flatnonzero(((st == IDLE) | (st == OFFERED) | (st == REPOSITIONING))
                                & ~desired):
            v = int(v)
            if self.status[v] == OFFERED:
                self._withdraw_offer(v)
            elif self.status[v] == REPOSITIONING:
                self._stop_move(v, "shift")
            self._go_offline(v)

    def set_online(self, driver_id, online: bool) -> dict:
        """Override the schedule: the Driver tab's GO / Offline button."""
        v = self._check_driver(driver_id)
        on = bool(online)
        self.override[v] = 1 if on else 0
        st = self.status[v]
        if on and st == OFFLINE:
            self._go_online(v, at_home=False)
        elif not on and st in (IDLE, OFFERED, REPOSITIONING):
            if st == OFFERED:
                self._withdraw_offer(v)
            elif st == REPOSITIONING:
                self._stop_move(v, "offline")
            self._go_offline(v)
        return self.persona(v)

    def set_manual(self, driver_id, manual: bool) -> None:
        """A Driver tab controls this driver: offers wait for Accept."""
        v = self._check_driver(driver_id)
        self.manual[v] = bool(manual)
        if not manual and self.offer_of[v] >= 0:
            self.accept_offer(int(self.offer_of[v]))

    # ==================================================================
    # dispatch
    # ==================================================================
    def _fleet_arrays(self):
        secs = self.online_seconds()
        so_far = np.ceil(secs / self.slot_s - 1e-9).astype(np.int32)
        return secs, so_far

    def _fleet_state(self, so_far=None):
        if so_far is None:
            so_far = self._fleet_arrays()[1]
        return registry.FleetState(
            cum_utility=self.cum_utility.copy(), busy_slots=self.busy_slots.astype(float),
            online_slots_total=self.online_total, online_hours_total=self.online_hours_total,
            group=self.group, n_trips=self.n_trips.astype(np.int32),
            online_so_far=np.asarray(so_far, np.int32).copy())

    def _context(self, rows: list, cols: np.ndarray, p: int):
        from ltf.sim.env import SlotContext

        ro = np.array([r.o for r in rows], np.int32)
        rd = np.array([r.d for r in rows], np.int32)
        gn = self.node[cols].astype(np.int32)
        m, k = len(rows), len(cols)
        G = np.broadcast_to(gn[None, :], (m, k))
        O = np.broadcast_to(ro[:, None], (m, k))
        D = np.broadcast_to(rd[:, None], (m, k))
        U = self.du.utility(G, O, D, p)
        OC = self.du.occupancy_slots(G, O, D, p)
        FS = np.asarray(self.graph.dist[G, O] <= self.max_pickup_km, dtype=bool)
        for i, ride in enumerate(rows):
            if ride.declined:
                FS[i, np.isin(cols, list(ride.declined))] = False
        secs, so_far = self._fleet_arrays()
        ctx = SlotContext(
            t=self._slot_now(), profile=int(p),
            req_idx=np.array([r.id for r in rows], np.int64), req_o=ro, req_d=rd,
            drv_idx=np.asarray(cols, np.int64), drv_node=gn, utility=U, occupancy=OC,
            feasible=FS, cum_utility=self.cum_utility.copy(),
            busy_slots=self.busy_slots.astype(np.int32), online_so_far=so_far,
            n_trips=self.n_trips.astype(np.int32), group=self.group,
            online_total=self.online_total)
        # how far through its 2 minutes each ride is (FairFare + riders' rider term)
        ctx.req_wait_frac = np.array([self._wait_fraction(r) for r in rows], float)
        return ctx, self._fleet_state(so_far), secs / 3600.0

    @staticmethod
    def _valid_pairs(raw, ctx) -> list[tuple[int, int]]:
        if raw is None or len(raw) == 0:
            return []
        pairs = np.asarray(raw, np.int64).reshape(-1, 2)
        used_r, used_c, out = set(), set(), []
        for r, c in pairs:
            r, c = int(r), int(c)
            if not (0 <= r < ctx.m and 0 <= c < ctx.k):
                continue
            if r in used_r or c in used_c or not ctx.feasible[r, c]:
                continue
            used_r.add(r)
            used_c.add(c)
            out.append((r, c))
        return out

    def _dispatch(self) -> None:
        """One round: every waiting ride, every free driver, one call to the rule;
        then drivers the rule left free may be repositioned (dispatch goes first)."""
        free = self._free_mask()
        if self._waiting and free.any():
            rows = sorted(self._waiting.values(), key=lambda r: (r.requested_at, r.id))
            cols = np.flatnonzero(free)
            self._dispatch_round(rows, cols, self._profile_now())
        if self._repo_policy is not None:
            self._reposition_round()

    def _dispatch_round(self, rows: list, cols: np.ndarray, p: int) -> None:
        ctx, state, hours = self._context(rows, cols, p)
        registry.resync(self.policy, state)
        expl = [registry.explain(self.policy, ctx, r) for r in range(ctx.m)]
        raw = self.policy.assign(ctx)
        pairs = self._valid_pairs(raw, ctx)
        if hasattr(self.policy, "observe") and raw is not None and len(raw):
            self.policy.observe(ctx, np.asarray(raw, np.int64).reshape(-1, 2))
        # A rule may "take no action" when every score is <= 0 (the research MDP's
        # no-op). In a live service that leaves a rider waiting next to free
        # drivers, so the app's service guarantee steps in, the same for every rule:
        # rider-tab rides at once and background rides at their last round before
        # they expire go to the rule's best-ranked free driver in reach (one whose
        # trip pays first), and the decision says why. FairFare + riders never
        # needs it: it does not leave a rider next to a free driver.
        forced: dict[int, str] = {}
        used_r = {r for r, _ in pairs}
        used_c = {c for _, c in pairs}
        for r in range(ctx.m):
            if r in used_r:
                continue
            why = self._guarantee_reason(rows[r])
            if why is None:
                continue
            j = self._forced_pick(expl[r], used_c, ctx, r)
            if j is not None:
                pairs.append((r, j))
                used_r.add(r)
                used_c.add(j)
                forced[r] = why
        if not pairs:
            return
        counter = self._counterfactual(self.shadow, self.shadow_id, ctx, state,
                                       [r for r, _ in pairs], force=set(forced))
        taken = frozenset(int(cols[c]) for _, c in pairs)
        nodes = self.node.copy()                  # zones as the policy saw them
        for r, c in pairs:
            ride, v = rows[r], int(cols[c])
            cf = None if counter is None else (self.shadow_id, counter[0].get(r, []),
                                               counter[1].get(r))
            dec = self._build_decision(ride, self.algo_id, expl[r], v, ctx, r, state, hours,
                                       p, cf, taken - {v}, nodes, forced=forced.get(r))
            if self.manual[v]:
                self._make_offer(ride, v, dec["id"], p)
            else:
                self._start_trip(ride, v, p, dec["id"], kind="assigned")

    def _counterfactual(self, pol, algo_id, ctx, state, rows_needed, force=frozenset()):
        if pol is None:
            return None
        registry.resync(pol, state)
        ex = {r: registry.explain(pol, ctx, r) for r in rows_needed}
        pairs = self._valid_pairs(pol.assign(ctx), ctx)
        picks = {r: int(ctx.drv_idx[c]) for r, c in pairs}
        if force:                       # the same service rule as the live policy
            used_c = {c for _, c in pairs}
            for r in rows_needed:
                if r in picks or r not in force:
                    continue
                j = self._forced_pick(ex[r], used_c, ctx, r)
                if j is not None:
                    picks[r] = int(ctx.drv_idx[j])
                    used_c.add(j)
        return ex, picks

    @staticmethod
    def _forced_pick(cands: list, used_c: set, ctx, r: int):
        """Service guarantee: the rule's best-ranked free driver in reach for whom the
        trip still pays (money value > 0), else its best-ranked one."""
        ranked = [c for c in cands                  # explain rows come best first
                  if int(c["driver_col"]) not in used_c and ctx.feasible[r, int(c["driver_col"])]]
        if not ranked:
            return None
        money = lambda c: float(c.get("utility", c["value"]))  # noqa: E731
        best = next((c for c in ranked if money(c) > 0), ranked[0])
        return int(best["driver_col"])

    # ------------------------------------------------------------------
    def _make_offer(self, ride: Ride, v: int, decision_id: int, p: int) -> None:
        if self.status[v] == REPOSITIONING:
            self._stop_move(v, "offer", ride.id)
        g, o, d = int(self.node[v]), ride.o, ride.d
        pickup_min = float(self.tau[g, o, p]) * self.traffic
        trip_min = float(self.tau[o, d, p]) * self.traffic + ride.extra_min
        u = float(self.world.utility(g, o, d, p))
        oid = self._next_offer_id
        self._next_offer_id += 1
        offer = Offer(id=oid, ride_id=ride.id, driver_id=v, decision_id=decision_id,
                      t=self.t, expires_real=float(self.clock()) + self.offer_timeout_s,
                      pickup_km=float(self.graph.dist[g, o]), pickup_min=pickup_min,
                      trip_km=ride.distance_km, trip_min=trip_min, utility=u,
                      slots=self._slots_for(pickup_min + trip_min), fare=ride.fare,
                      traffic=self.traffic,
                      trip_value=float(self.world.trip_value(o, d, p)),
                      deadhead_cost=float(self.world.deadhead_cost(g, o, p)))
        self._offers[oid] = offer
        self._waiting.pop(ride.id, None)
        ride.status = "offered"
        ride.offer_id = oid
        ride.driver = v
        ride.decision_id = decision_id
        self.status[v] = OFFERED
        self.offer_of[v] = oid
        if ride.manual:
            self._ride_updates[ride.id] = None
        self._event("offer", ride, v, decision_id,
                    text=f"{short_name(self.names[v])} got an offer for ride #{ride.id} "
                         f"at {ride.pickup_name}")

    def _start_trip(self, ride: Ride, v: int, p: int, decision_id, kind: str,
                    offer: Offer | None = None) -> None:
        if self.status[v] == REPOSITIONING:      # a ride interrupts a move, where the car is
            self._stop_move(v, "ride", ride.id)
        self._repo_spell[v] = 0
        self._repo_last[v] = -1
        g, o, d = int(self.node[v]), ride.o, ride.d
        self._pick[0] += float(self.graph.dist[g, o])
        self._pick[1] += 1
        if offer is not None:
            pickup_min, trip_min = offer.pickup_min, offer.trip_min
            u, slots = offer.utility, offer.slots
        else:
            pickup_min = float(self.tau[g, o, p]) * self.traffic
            trip_min = float(self.tau[o, d, p]) * self.traffic + ride.extra_min
            u = float(self.world.utility(g, o, d, p))
            slots = self._slots_for(pickup_min + trip_min)
        self.cum_utility[v] += u
        self.n_trips[v] += 1
        self.busy_slots[v] += slots
        self._waiting.pop(ride.id, None)
        ride.status = "arriving"
        ride.assigned_at = self.t
        ride.driver = v
        ride.utility = u
        ride.pickup_min = pickup_min
        ride.trip_min = trip_min
        ride.duration_min = trip_min
        ride.slots_added = slots
        ride.decision_id = decision_id
        ride.offer_id = None
        ride.token += 1
        t_pick = self.t + pickup_min * 60.0
        ride.drop_at = t_pick + trip_min * 60.0
        start = self._position(v)[:2]
        self.status[v] = TO_PICKUP
        self.ride_of[v] = ride.id
        self.offer_of[v] = -1
        self.node[v] = d
        self.busy_until[v] = ride.drop_at
        self._set_path(v, geo.l_path(start, ride.pickup, self.rotation), self.t, t_pick)
        self._push(t_pick, P_PICKUP, "pickup", (ride.id, ride.token))
        self._served += 1
        if ride.manual:
            self._ride_updates[ride.id] = None
        name = short_name(self.names[v])
        if kind == "accepted":
            text = f"{name} accepted ride #{ride.id} at {ride.pickup_name}"
        else:
            text = (f"Ride #{ride.id} at {ride.pickup_name} goes to {name}, "
                    f"{float(self.graph.dist[g, o]):.1f} km away")
        self._event(kind, ride, v, decision_id, text=text)

    def _on_pickup(self, ride_id: int, token: int) -> None:
        ride = self._rides.get(ride_id)
        if ride is None or ride.token != token or ride.status != "arriving":
            return
        v = ride.driver
        path = self.path[v]
        self.lat[v], self.lon[v] = ride.pickup
        if path is not None and path.bearings:
            self.bearing[v] = path.bearings[-1]
        ride.status = "on_trip"
        ride.picked_at = self.t
        self._waits.append((self.t, self.t - ride.requested_at))
        self.status[v] = ON_TRIP
        drop = ride.drop_at if math.isfinite(ride.drop_at) else self.t + ride.trip_min * 60.0
        drop = max(drop, self.t)
        ride.drop_at = drop
        self.busy_until[v] = drop
        self._set_path(v, self._trip_path(ride), self.t, drop)
        self._push(drop, P_DROPOFF, "dropoff", (ride.id, ride.token))
        if ride.manual:
            self._ride_updates[ride.id] = None
        self._event("picked_up", ride, v, ride.decision_id,
                    text=f"{short_name(self.names[v])} picked up ride #{ride.id} "
                         f"at {ride.pickup_name}")

    def _on_dropoff(self, ride_id: int, token: int) -> None:
        ride = self._rides.get(ride_id)
        if ride is None or ride.token != token or ride.status != "on_trip":
            return
        v = ride.driver
        path = self.path[v]
        ride.status = "completed"
        ride.dropped_at = self.t
        ride.ended_at = self.t
        self.earned[v] += ride.pay
        self.trips_done[v] += 1
        self.lat[v], self.lon[v] = ride.dropoff
        if path is not None and path.bearings:
            self.bearing[v] = path.bearings[-1]
        self.path[v] = None
        self.ride_of[v] = -1
        self.busy_until[v] = np.nan
        self.recent[v].append({"t": _num(self.t, 1), "clock": self.clock_str(),
                               "ride_id": ride.id, "earn": _num(ride.pay, 2),
                               "from": ride.pickup_name, "to": ride.dropoff_name})
        if self._should_be_online(v):
            self.status[v] = IDLE
            self.idle_since[v] = self.t
            self._repo_next[v] = self.t
        else:
            self._go_offline(v)
        self._finish(ride)
        self._event("completed", ride, v, ride.decision_id,
                    text=f"{short_name(self.names[v])} dropped off ride #{ride.id} at "
                         f"{ride.dropoff_name} and earned {self._money(ride.pay)}")

    # ==================================================================
    # offers
    # ==================================================================
    def _open_offer(self, offer_id) -> Offer:
        try:
            oid = int(offer_id)
        except (TypeError, ValueError):
            raise NotFound(f"There is no offer {offer_id!r}.") from None
        offer = self._offers.get(oid)
        if offer is None:
            raise NotFound(f"There is no offer #{oid}.")
        if offer.status != "open":
            raise Conflict(f"Offer #{oid} is no longer open ({offer.status}).")
        return offer

    def accept_offer(self, offer_id) -> dict:
        offer = self._open_offer(offer_id)
        ride = self._rides[offer.ride_id]
        v = offer.driver_id
        offer.status = "accepted"
        self.offer_of[v] = -1
        self._start_trip(ride, v, self._profile_now(), offer.decision_id, kind="accepted",
                         offer=offer)
        return self.persona(v)

    def decline_offer(self, offer_id) -> dict:
        offer = self._open_offer(offer_id)
        self._close_offer(offer, "declined")
        return self.persona(offer.driver_id)

    def _close_offer(self, offer: Offer, how: str) -> None:
        """Decline, time out or withdraw: the ride goes back to waiting."""
        ride = self._rides.get(offer.ride_id)
        v = offer.driver_id
        offer.status = how
        self.offer_of[v] = -1
        if self.status[v] == OFFERED:
            self.status[v] = IDLE
        if ride is None or ride.status != "offered":
            return
        ride.offer_id = None
        ride.driver = -1
        if how in ("declined", "expired"):
            ride.declined.add(v)
        name = short_name(self.names[v])
        if how != "withdrawn":
            text = (f"{name} declined ride #{ride.id}" if how == "declined"
                    else f"{name} let the offer for ride #{ride.id} run out")
            self._event("declined", ride, v, offer.decision_id, text=text)
        self._repo_next[v] = self.t
        if self.t >= ride.expires_at - 1e-9:
            ride.status = "searching"
            self._expire(ride)
            return
        ride.status = "searching"
        self._waiting[ride.id] = ride
        if ride.manual:
            self._ride_updates[ride.id] = None

    def _withdraw_offer(self, v: int) -> None:
        oid = int(self.offer_of[v])
        if oid >= 0 and self._offers[oid].status == "open":
            self._close_offer(self._offers[oid], "withdrawn")

    def _expire_offers(self) -> None:
        now = float(self.clock())
        for offer in list(self._offers.values()):
            if offer.status == "open" and now >= offer.expires_real:
                self._close_offer(offer, "expired")

    def _offer_dict(self, offer: Offer) -> dict:
        ride = self._rides.get(offer.ride_id) or self._find_ride(offer.ride_id)
        return {"id": offer.id, "ride_id": offer.ride_id, "driver_id": offer.driver_id,
                "decision_id": offer.decision_id,
                "pickup": self._latlon(ride.pickup, ride.pickup_name),
                "dropoff": self._latlon(ride.dropoff, ride.dropoff_name),
                "pickup_km": _num(offer.pickup_km, 2), "pickup_min": _num(offer.pickup_min, 1),
                "trip_km": _num(offer.trip_km, 2), "trip_min": _num(offer.trip_min, 1),
                "earn": _num(ride.pay, 2), "fare": _num(offer.fare, 2),
                "driver_share": self.driver_share,
                "dispatch_value": _num(offer.utility, 2),
                "trip_value": _num(offer.trip_value, 2),
                "deadhead_cost": _num(offer.deadhead_cost, 2),
                "traffic_factor": offer.traffic,
                "expires_in_s": _num(max(0.0, offer.expires_real - float(self.clock())), 1)}

    # ==================================================================
    # decisions
    # ==================================================================
    def _candidate(self, r: dict, chosen: bool, o: int, p: int, state, hours, nodes) -> dict:
        v = int(r["driver_id"])
        g = int(nodes[v])
        h = float(hours[v])
        so_far = max(int(state.online_so_far[v]), 1)
        return {"driver_id": v, "name": self.names[v], "group": int(self.group[v]),
                "pickup_km": _num(self.graph.dist[g, o], 2),
                "pickup_min": _num(float(self.tau[g, o, p]) * self.traffic, 1),
                "value": _num(r["value"]), "pay_penalty": _num(r["pay_penalty"]),
                "access_penalty": _num(r["access_penalty"]), "future": _num(r["future"]),
                "rider": _num(r.get("rider", 0.0)),
                "score": _num(r["score"]), "hours_week": _num(h, 2),
                "rate": _num(state.cum_utility[v] / h, 2) if h > 1e-9 else None,
                "pay_rate": _num(self.earned[v] / h, 2) if h > 1e-9 else None,
                "busy_share": _num(min(1.0, float(state.busy_slots[v]) / so_far), 3),
                "chosen": bool(chosen)}

    def _candidates(self, rows: list, chosen, o, p, state, hours, nodes, also=()) -> list:
        keep = {int(r["driver_id"]) for r in rows[:self.top_candidates]}
        keep |= {int(x) for x in also if x is not None}
        if chosen is not None:
            keep.add(int(chosen))
        keep |= self._personas
        return [self._candidate(r, int(r["driver_id"]) == chosen, o, p, state, hours, nodes)
                for r in rows if int(r["driver_id"]) in keep]

    def _build_decision(self, ride: Ride, algo_id: str, rows: list, chosen, ctx, row: int,
                        state, hours, p: int, counter=None, taken=frozenset(),
                        nodes=None, forced: str | None = None) -> dict:
        """Record one decision; `nodes` is the driver zones before this round moved anyone."""
        nodes = self.node.copy() if nodes is None else nodes
        did = self._next_decision_id
        self._next_decision_id += 1
        o = int(ctx.req_o[row])
        cf = None
        if counter is not None:
            c_algo, c_rows, c_chosen = counter
            cf = {"algorithm": c_algo, "algorithm_name": registry.algorithm_name(c_algo),
                  "chosen_driver_id": c_chosen,
                  "chosen_name": self.names[c_chosen] if c_chosen is not None else None,
                  "candidates": self._candidates(c_rows, c_chosen, o, p, state, hours, nodes,
                                                 also=(chosen,))}
        dec = {"id": did, "t": _num(self.t, 1), "clock": self.clock_str(), "ride_id": ride.id,
               "algorithm": algo_id, "algorithm_name": registry.algorithm_name(algo_id),
               "chosen_driver_id": chosen,
               "chosen_name": self.names[chosen] if chosen is not None else None,
               "candidates": self._candidates(rows, chosen, o, p, state, hours, nodes),
               "counterfactual": cf,
               "explanation": self._explanation(algo_id, rows, chosen, o, state, hours,
                                                nodes, taken)}
        if forced:
            label = self._algo_label(algo_id)
            if label.startswith("The "):                 # "the old rule", but "FairFare"
                label = "t" + label[1:]
            if ride.manual:
                why = ("a rider is never left waiting while a driver is free within reach, "
                       "so it goes to the best-ranked one")
            else:
                why = (f"before its {self._patience_words()} run out a rider is never left "
                       f"waiting while a driver is free within reach, so it goes to the "
                       f"best-ranked one")
            dec["explanation"] = (f"Every score was at or below zero, so {label} would "
                                  f"normally let the ride wait; {why}. " + dec["explanation"])
        elif getattr(self.policy, "no_refusal", False) and algo_id == self.algo_id and rows:
            c = next((r for r in rows if int(r["driver_id"]) == int(chosen)), None)
            if c is not None and c["score"] <= 0.0:
                label = self._algo_label(algo_id)
                what = ("Every pairing for this ride scored at or below zero"
                        if int(rows[0]["driver_id"]) == int(chosen)
                        else "This pairing scored at or below zero")
                dec["explanation"] = (
                    f"{what}, but {label} never leaves a rider waiting next to a free "
                    f"driver, so it goes ahead. " + dec["explanation"])
        self._decisions[did] = dec
        while len(self._decisions) > self.decisions_keep:
            self._decisions.popitem(last=False)
        return dec

    def _rate_phrase(self, v: int, state, hours) -> str:
        h = float(hours[v])
        if h < 0.05:
            return "who has only just come online"
        return f"with {self._money(state.cum_utility[v] / h)} of value an hour so far"

    def _explanation(self, algo_id: str, rows: list, chosen, o: int, state, hours, nodes,
                     taken=frozenset()) -> str:
        algo = self._algo_label(algo_id)
        if chosen is None:
            if not rows:
                return (f"{algo} has no free driver within {self.max_pickup_km:g} km "
                        f"of the pickup.")
            return (f"{algo} sends nobody yet: no pairing scores above zero, so the ride "
                    f"waits for the next round.")
        by = {int(r["driver_id"]): r for r in rows}
        name = short_name(self.names[chosen])
        phrase = self._rate_phrase(chosen, state, hours)
        c = by.get(int(chosen))
        others = [r for r in rows if int(r["driver_id"]) != chosen]
        if c is None:
            return f"{algo} chose {name}, {phrase}."
        if not others:
            return (f"{algo} chose {name}, {phrase}, the only free driver within "
                    f"{self.max_pickup_km:g} km of the pickup.")
        r = others[0]
        rv = int(r["driver_id"])
        rname = short_name(self.names[rv])
        me, them = first_name(name), first_name(rname)
        if me == them:                    # two drivers called Omar: keep the initials
            me, them = name, rname
        km_c = float(self.graph.dist[int(nodes[chosen]), o])
        km_r = float(self.graph.dist[int(nodes[rv]), o])
        rphrase = self._rate_phrase(rv, state, hours).replace("who makes ", "").replace(
            "who has only just come online", "just online")
        lead = f"{algo} chose {name}, {phrase}, over {rname} ({rphrase})"
        if r["score"] > c["score"] + 1e-9:
            if rv in taken:
                return (f"{algo} chose {name}, {phrase}, because {rname} scored higher but "
                        f"was matched to another ride in the same round.")
            if algo_id == "reassign":
                return (f"{lead} because REASSIGN moves trips to lower earners as long as the "
                        f"round gives up at most 15% of its value.")
            return (f"{algo} chose {name}, {phrase}: {rname} scored higher at the start of the "
                    f"round, but the fairness penalties moved as earlier rides in the same "
                    f"round were handed out.")
        if c.get("score_label") is not None:          # rules whose score is not money
            if algo_id == "nearest" and abs(km_c - km_r) < 0.05:
                return (f"{lead} because both are {km_c:.1f} km from the pickup and the trip "
                        f"is worth more with {me}.")
            if algo_id == "nearest":
                return (f"{lead} because {me} is closer to the pickup ({km_c:.1f} km "
                        f"against {km_r:.1f} km).")
        gains = {"value": c["value"] - r["value"],
                 "pay": r["pay_penalty"] - c["pay_penalty"],
                 "access": r["access_penalty"] - c["access_penalty"],
                 "future": c["future"] - r["future"]}
        key = max(gains, key=lambda k: gains[k])
        if key == "value":
            why = (f"the trip is worth more with {me} ({self._money(c['value'])} against "
                   f"{self._money(r['value'])}; pickup {km_c:.1f} km against {km_r:.1f} km)")
        elif key == "pay" and c["pay_penalty"] < 0:
            why = (f"giving it to {me} evens out value per hour the most (pay penalty "
                   f"{c['pay_penalty']:.2f} against {r['pay_penalty']:.2f})")
        elif key == "pay":
            why = (f"giving it to {them} would widen the pay gap more (pay penalty "
                   f"{r['pay_penalty']:.2f} against {c['pay_penalty']:.2f})")
        elif key == "access":
            why = (f"{me} has had less work for the hours online (access penalty "
                   f"{c['access_penalty']:.2f} against {r['access_penalty']:.2f})")
        else:
            why = (f"{me} ends the trip in a better place for the next ride (future value "
                   f"{c['future']:.2f} against {r['future']:.2f})")
        return f"{lead} mainly because {why}."

    def decision(self, decision_id) -> dict:
        try:
            did = int(decision_id)
        except (TypeError, ValueError):
            raise NotFound(f"There is no decision {decision_id!r}.") from None
        if did not in self._decisions:
            raise NotFound(f"There is no decision #{did} (the last {self.decisions_keep} "
                           f"are kept).")
        return self._decisions[did]

    # ==================================================================
    # repositioning: where a free driver waits (fairfare.reposition)
    # ==================================================================
    def _repo_setup(self) -> None:
        from ..reposition import core as RC
        from ..reposition import sim as RS

        n = self.n
        self.repo_mode = "off"
        self._repo_policy = None
        self._repo_move: list = [None] * n
        self._repo_token = np.zeros(n, np.int64)
        self._repo_next = np.zeros(n)
        self._repo_spell = np.zeros(n, np.int64)
        self._repo_last = np.full(n, -1, np.int64)
        self._repo_log: OrderedDict[int, dict] = OrderedDict()
        self._repo_moves: deque = deque(maxlen=60)
        self._next_repo_id = 1
        self._repo_rng = np.random.default_rng([self.seed, 41])
        self._repo_stats = {"started": 0, "arrived": 0, "interrupted": 0, "cancelled": 0,
                            "decisions": 0, "stays": 0, "km": 0.0, "minutes": 0.0,
                            "cost": 0.0}
        self._acc = {"idle": 0.0, "online": 0.0}
        self._cov = [0, 0]
        self._pick = [0.0, 0]
        self._repo_left = RS.left_slots(self.dr.online)
        cfg = RC.config_for_city(self.rt.meta, self.max_pickup_km)
        self._repo_table, self._repo_meta = None, None
        try:
            probe = RC.RepositionWorld.from_scenario(self.sc, self.du.tt, cfg)
            _q, meta = RS.load_table(self.rt.models_dir, probe)
            cfg = RC.RepositionConfig.from_dict(meta.get("config") or {})
            world = RC.RepositionWorld.from_scenario(self.sc, self.du.tt, cfg)
            self._repo_table, self._repo_meta = RS.load_table(self.rt.models_dir, world)
        except (FileNotFoundError, ValueError, OSError, KeyError):
            world = RC.RepositionWorld.from_scenario(self.sc, self.du.tt, cfg)
        self._repo_cfg = cfg
        self._repo_world = world
        # the Double DQN: its settings now (checked against this world, no PyTorch),
        # its network on first use
        self._repo_dqn, self._repo_dqn_meta, self._repo_dqn_why = None, None, None
        try:
            self._repo_dqn_meta = RS.dqn_meta(self.rt.models_dir, world)
        except (FileNotFoundError, ValueError, OSError, KeyError, TypeError) as e:
            self._repo_dqn_why = str(e)

    def _repo_available(self, mode: str) -> bool:
        if mode == "rl":
            return self._repo_table is not None
        if mode == "dqn":
            return self._repo_dqn_meta is not None
        return True

    def _dqn_network(self):
        """The city's trained Double DQN, loaded (with PyTorch) on first use."""
        from ..reposition import sim as RS
        if self._repo_dqn is not None:
            return self._repo_dqn
        if self._repo_dqn_meta is None:
            why = self._repo_dqn_why or ""
            hint = "" if why.startswith("no Double DQN") else f" ({why})"
            raise BadRequest(f"There is no trained Double DQN for this city{hint}; train it "
                             f"with `python -m fairfare.reposition.train <city> --model dqn`.")
        try:
            self._repo_dqn, _meta = RS.load_dqn(self.rt.models_dir, self._repo_world)
        except ImportError:
            raise BadRequest("Double DQN repositioning needs PyTorch: "
                             "pip install -r requirements.txt") from None
        except (FileNotFoundError, ValueError, OSError, RuntimeError, KeyError) as e:
            raise BadRequest(f"The Double DQN of this city could not be loaded: {e}") from None
        return self._repo_dqn

    def set_reposition(self, mode) -> None:
        """Turn repositioning off or on (the learned Q-table or the Double DQN). Moves
        already under way finish; new decisions follow the new mode."""
        from ..reposition import core as RC
        if mode not in RC.LIVE_MODES:
            raise BadRequest(f"Unknown repositioning mode {mode!r}; use one of "
                             f"{', '.join(RC.LIVE_MODES)}.")
        if mode == "rl" and self._repo_table is None:
            raise BadRequest("There is no trained repositioning table for this city; train "
                             "it with `python -m fairfare.reposition.train <city>`.")
        network = self._dqn_network() if mode == "dqn" else None
        self._repo_policy = RC.make_policy(mode, self._repo_cfg, table=self._repo_table,
                                           network=network)
        self.repo_mode = mode

    def _accumulate(self, dt: float) -> None:
        st = self.status
        self._acc["idle"] += dt * int((st == IDLE).sum())
        self._acc["online"] += dt * int((st != OFFLINE).sum())

    def _left_slots(self, v: int) -> int:
        """Slots left in the driver's shift from now (a forced-online driver: 3 h)."""
        if self.override[v] == 1:
            return 36
        s = self._slot_now()
        end = (s + int(self._repo_left[v, s])) * self.slot_s
        return max(0, int(math.ceil((end - self.t) / self.slot_s - 1e-9)))

    def _reposition_round(self) -> None:
        from ..reposition import core as RC

        st = self.status
        cand = [int(v) for v in np.flatnonzero(st == IDLE)
                if self.offer_of[v] < 0 and self._repo_next[v] <= self.t + 1e-9
                and self._should_be_online(int(v))]
        if not cand:
            return
        w = self._repo_world
        slot = self._slot_now()
        p = int(self.tl.profile[slot])
        h = int(self.tl.hour_index[slot])
        free = self._free_mask()
        where = self.node.copy()
        for v in np.flatnonzero(st == REPOSITIONING):
            where[v] = self._repo_move[int(v)]["dest"]
        counts = np.bincount(where[free], minlength=w.K).astype(float)
        lam = w.forecast.per_hour(h)
        dem_all = w.kernel @ lam
        Dk = dem_all * (self.slot_minutes / 60.0)
        Sk = w.kernel @ counts
        secs = self.online_seconds()
        hours = secs / 3600.0
        so_far = np.ceil(secs / self.slot_s - 1e-9)
        d_rate = RC.rate_deficits(self.cum_utility, hours, self.min_hours_rate)
        d_busy = RC.busy_deficits(self.busy_slots, so_far, hours, self.min_hours_rate)
        for v in cand:
            g = int(self.node[v])
            opp_all = Dk / (np.maximum(Sk - w.kernel[:, g], 0.0) + 1.0)
            obs = w.observe(g, p, h, self._left_slots(v), float(d_rate[v]), float(d_busy[v]),
                            counts, last_from=int(self._repo_last[v]),
                            moves_in_spell=int(self._repo_spell[v]), traffic=self.traffic,
                            lam_hour=lam, opp_all=opp_all, demand_all=dem_all)
            a, info = self._repo_policy.choose(obs, self._repo_rng)
            dec = self._repo_decision(v, obs, int(a), info, float(d_rate[v]),
                                      float(d_busy[v]), counts)
            self._repo_stats["decisions"] += 1
            if a > 0:
                z = int(obs.dests[a])
                self._start_move(v, z, p, dec)
                counts[g] -= 1
                counts[z] += 1
                Sk += w.kernel[:, z] - w.kernel[:, g]
            else:
                self._repo_stats["stays"] += 1
                self._repo_next[v] = self.t + self.slot_s

    def _repo_decision(self, v, obs, a, info, d_rate, d_busy, counts) -> dict:
        from ..reposition import core as RC

        did = self._next_repo_id
        self._next_repo_id += 1
        q = info.get("q")
        visits = info.get("visits")           # the Q-table's; a network has no visit counts
        if q is not None and visits is None and self.repo_mode == "rl" \
                and self._repo_table is not None:
            visits = [int(x) for x in self._repo_table.N[obs.state]]
        names = self.zone_names
        opts = []
        for j, z in enumerate(obs.dests):
            if z < 0:
                continue
            opts.append({"action": "stay" if j == 0 else "move", "zone": int(z),
                         "name": names[int(z)], "km": _num(obs.km[j], 2),
                         "minutes": _num(obs.minutes[j], 1), "cost": _num(obs.cost[j], 2),
                         "demand": _num(obs.demand[j], 3),
                         "opportunity": _num(obs.opp[j], 4),
                         "q": _num(q[j], 4) if q is not None else None,
                         "visits": int(visits[j]) if visits is not None else None,
                         "feasible": bool(obs.mask[j]), "chosen": j == a})
        z_to = int(obs.dests[a])
        b = obs.buckets
        state = {"zone": int(b[0]), "zone_name": names[int(b[0])],
                 "time_block": int(b[1]), "demand_gap": int(b[2]), "gap": _num(obs.gap, 3),
                 "rate": int(b[3]), "busy": int(b[4]), "hours_left": int(b[5]),
                 "rate_deficit": _num(d_rate, 3), "busy_deficit": _num(d_busy, 3),
                 "labels": {"demand_gap": ["no better zone", "a better zone near",
                                           "a much better zone near"][int(b[2])],
                            "rate": ["ahead", "on par", "behind"][int(b[3])],
                            "busy": ["ahead", "on par", "behind"][int(b[4])],
                            "hours_left": ["under 1 h", "1 to 3 h", "3 h or more"][int(b[5])],
                            "time_block": self._block_label(int(b[1]))}}
        dec = {"id": did, "t": _num(self.t, 1), "clock": self.clock_str(), "driver_id": int(v),
               "name": self.names[v], "group": int(self.group[v]), "mode": self.repo_mode,
               "action": "move" if a > 0 else "stay", "from_zone": int(obs.zone),
               "from_name": names[int(obs.zone)], "to_zone": z_to, "to_name": names[z_to],
               "km": _num(obs.km[a], 2), "minutes": _num(obs.minutes[a], 1),
               "reason": self._repo_reason(v, obs, a, info, counts, b),
               "state": state, "options": opts,
               "outcome": "moving" if a > 0 else "stayed", "ride_id": None, "arrive_t": None,
               # internal (not in the public shape)
               "_a": a, "_spell": int(self._repo_spell[v]) + (1 if a > 0 else 0),
               "_frac": 0.0, "_cost": 0.0, "_end": None, "_km": float(obs.km[a])}
        self._repo_log[did] = dec
        while len(self._repo_log) > self.decisions_keep:
            self._repo_log.popitem(last=False)
        _ = RC
        return dec

    @staticmethod
    def _block_label(tb: int) -> str:
        day = "weekend" if tb >= 6 else "weekday"
        h0 = (tb % 6) * 4
        return f"{day} {h0:02d}:00-{h0 + 4:02d}:00"

    def _repo_reason(self, v, obs, a, info, counts, b) -> str:
        nm = short_name(self.names[v])
        here = self.zone_names[int(obs.zone)]
        z = int(obs.dests[a])
        there = self.zone_names[z]
        mode = self.repo_mode
        moves = [j for j in range(1, len(obs.dests)) if obs.mask[j]]
        dem_here = float(obs.demand[0])
        if mode == "dqn":
            q = info.get("q") or []
            fair = ""
            if b[3] == 2:
                fair = f"; {first_name(nm)} is behind the fleet on value per hour"
            elif b[4] == 2:
                fair = f"; {first_name(nm)} has had less work than the fleet for the hours online"
            if a > 0:
                return (f"The Double DQN sent {nm} from {here} to {there} "
                        f"({obs.km[a]:.1f} km, {obs.minutes[a]:.0f} min): its network scores "
                        f"the move {q[a]:.2f} against {q[0]:.2f} for staying. Forecast "
                        f"{obs.demand[a]:.1f} requests an hour near {there} against "
                        f"{dem_here:.1f} near {here}{fair}.")
            if not moves:
                return (f"The Double DQN kept {nm} in {here}: no move fits (distance, travel "
                        f"time, shift end or the limit of moves between trips).")
            j = max(moves, key=lambda k: q[k])
            return (f"The Double DQN kept {nm} in {here}: staying scores {q[0]:.2f}, the best "
                    f"move ({self.zone_names[int(obs.dests[j])]}) {q[j]:.2f}{fair}.")
        if mode == "rl":
            q = info.get("q") or []
            if info.get("reason") == "unfamiliar":
                return (f"The learned table kept {nm} in {here}: this situation was rarely seen "
                        f"in training, so the table is not trusted here and staying is the safe "
                        f"choice.")
            fair = ""
            if b[3] == 2:
                fair = f"; {first_name(nm)} is behind the fleet on value per hour"
            elif b[4] == 2:
                fair = f"; {first_name(nm)} has had less work than the fleet for the hours online"
            if a > 0:
                return (f"The learned table sent {nm} from {here} to {there} "
                        f"({obs.km[a]:.1f} km, {obs.minutes[a]:.0f} min): moving there scores "
                        f"{q[a]:.2f} against {q[0]:.2f} for staying. Forecast {obs.demand[a]:.1f} "
                        f"requests an hour near {there} against {dem_here:.1f} near {here}"
                        f"{fair}.")
            trusted = [j for j in moves if j not in (info.get("gated") or [])]
            if not trusted:
                return (f"The learned table kept {nm} in {here}: no move fits (distance, "
                        f"travel time, shift end or the limit of moves between trips).")
            j = max(trusted, key=lambda k: q[k])
            return (f"The learned table kept {nm} in {here}: staying scores {q[0]:.2f}, the "
                    f"best move ({self.zone_names[int(obs.dests[j])]}) {q[j]:.2f}{fair}.")
        n_opt = 1 + len(moves)
        verb = "sent" if a > 0 else "kept"
        where = f"{nm} to {there}" if a > 0 else f"{nm} in {here}"
        return f"The repositioning policy {verb} {where} ({n_opt} options)."

    def _start_move(self, v: int, z: int, p: int, dec: dict) -> None:
        g = int(self.node[v])
        minutes = max(float(self.tau[g, z, p]) * self.traffic, 0.5)
        start = self._position(v)[:2]
        end = self.zones.random_point(z, (self.seed, 51, v, dec["id"]))
        t1 = self.t + minutes * 60.0
        self._repo_token[v] += 1
        tok = int(self._repo_token[v])
        self._repo_move[v] = {"id": dec["id"], "from": g, "dest": z,
                              "km": float(self.graph.dist[g, z]), "minutes": minutes,
                              "t0": self.t, "t1": t1}
        self.status[v] = REPOSITIONING
        self._set_path(v, geo.l_path(start, end, self.rotation), self.t, t1)
        self._push(self.t + minutes * 30.0, P_DROPOFF, "repo_mid", (v, tok))
        self._push(t1, P_DROPOFF, "repo_arrive", (v, tok))
        self._repo_spell[v] += 1
        self._repo_last[v] = g
        dec["arrive_t"] = _num(t1, 1)
        dec["minutes"] = _num(minutes, 1)
        self._repo_stats["started"] += 1
        self._repo_moves.append(dec["id"])
        self._repo_event("reposition", v, dec["id"],
                         f"{short_name(self.names[v])} is repositioning from "
                         f"{self.zone_names[g]} to {self.zone_names[z]} "
                         f"({float(self.graph.dist[g, z]):.1f} km, {minutes:.0f} min)")

    def _on_repo_mid(self, v: int, tok: int) -> None:
        if self._repo_token[v] == tok and self.status[v] == REPOSITIONING:
            self.node[v] = self._repo_move[v]["dest"]

    def _end_move(self, v: int, outcome: str, frac: float, ride_id=None) -> dict:
        mv = self._repo_move[v]
        dec = self._repo_log.get(mv["id"])
        frac = min(max(float(frac), 0.0), 1.0)
        cost = frac * mv["km"] * self._repo_world.fare_per_km
        s = self._repo_stats
        s["km"] += frac * mv["km"]
        s["minutes"] += frac * mv["minutes"]
        s["cost"] += cost
        if dec is not None:
            dec.update(outcome=outcome, ride_id=ride_id, _frac=frac, _cost=cost, _end=self.t)
        self._repo_move[v] = None
        self._repo_token[v] += 1
        return mv

    def _on_repo_arrive(self, v: int, tok: int) -> None:
        if self._repo_token[v] != tok or self.status[v] != REPOSITIONING:
            return
        path = self.path[v]
        mv = self._end_move(v, "arrived", 1.0)
        self.lat[v], self.lon[v] = path.end
        if path.bearings:
            self.bearing[v] = path.bearings[-1]
        self.path[v] = None
        self.node[v] = mv["dest"]
        self.status[v] = IDLE
        self.idle_since[v] = self.t
        self._repo_next[v] = self.t + self._repo_cfg.dwell_slots * self.slot_s
        self._repo_stats["arrived"] += 1
        self._repo_event("reposition_arrived", v, mv["id"],
                         f"{short_name(self.names[v])} arrived in "
                         f"{self.zone_names[mv['dest']]} and waits there for a ride")

    def _stop_move(self, v: int, outcome: str, ride_id=None) -> None:
        """A ride, an offer, the shift end or going offline stops a move where the car is."""
        mv = self._repo_move[v]
        lat, lon, brg = self._position(v)
        span = max(mv["t1"] - mv["t0"], 1e-9)
        self._end_move(v, outcome, (self.t - mv["t0"]) / span, ride_id)
        self.lat[v], self.lon[v], self.bearing[v] = lat, lon, brg
        self.path[v] = None
        self.status[v] = IDLE
        self.idle_since[v] = self.t
        self._repo_next[v] = self.t
        key = "interrupted" if outcome in ("ride", "offer") else "cancelled"
        self._repo_stats[key] += 1
        why = REPO_STOP_WHY.get(outcome, outcome)
        self._repo_event("reposition_stopped", v, mv["id"],
                         f"{short_name(self.names[v])} stopped repositioning to "
                         f"{self.zone_names[mv['dest']]}: {why}", ride_id=ride_id)

    def _repo_event(self, kind, v, decision_id, text, ride_id=None) -> None:
        self._events.append({"kind": kind, "ride_id": ride_id, "driver_id": int(v),
                             "decision_id": decision_id, "manual": bool(self.manual[v]),
                             "t": _num(self.t, 1), "clock": self.clock_str(), "text": text})

    def _coverage_demand(self) -> float | None:
        w = self._repo_world
        lam = w.forecast.per_hour(int(self.tl.hour_index[self._slot_now()]))
        tot = float(lam.sum())
        free = np.flatnonzero(self._free_mask())
        if tot <= 0:
            return None
        if not len(free):
            return 0.0
        zones = np.unique(self.node[free])
        reach = (self.graph.dist[zones, :] <= self.max_pickup_km).any(axis=0)
        return float(lam[reach].sum() / tot)

    def reposition_stats(self) -> dict:
        s = self._repo_stats
        share = self._acc["idle"] / self._acc["online"] if self._acc["online"] > 0 else None
        return {"mode": self.repo_mode, "moving": int((self.status == REPOSITIONING).sum()),
                "started": s["started"], "arrived": s["arrived"],
                "interrupted": s["interrupted"], "cancelled": s["cancelled"],
                "decisions": s["decisions"], "stays": s["stays"], "km": _num(s["km"], 2),
                "minutes": _num(s["minutes"], 1), "cost": _num(s["cost"], 2),
                "idle_share": _num(share, 4),
                "idle_min_per_hour": _num(60.0 * share, 2) if share is not None else None,
                "coverage_requests": (_num(self._cov[0] / self._cov[1], 4)
                                      if self._cov[1] else None),
                "coverage_demand": _num(self._coverage_demand(), 4),
                "avg_pickup_km": (_num(self._pick[0] / self._pick[1], 3)
                                  if self._pick[1] else None)}

    def _repo_public(self, dec: dict) -> dict:
        return {k: v for k, v in dec.items() if not k.startswith("_")}

    def reposition_decision(self, decision_id) -> dict:
        try:
            did = int(decision_id)
        except (TypeError, ValueError):
            raise NotFound(f"There is no repositioning decision {decision_id!r}.") from None
        if did not in self._repo_log:
            raise NotFound(f"There is no repositioning decision #{did} (the last "
                           f"{self.decisions_keep} are kept).")
        return self._repo_public(self._repo_log[did])

    def _repo_model(self) -> dict | None:
        """The learned model behind the current mode (the Q-table when off)."""
        if self.repo_mode == "dqn" and self._repo_dqn_meta:
            m = self._repo_dqn_meta
            return {"kind": "dqn", **{k: m.get(k) for k in (
                "episodes", "parameters", "transitions", "gradient_steps", "trained_on",
                "created", "dispatcher")},
                "hidden": list((m.get("dqn") or {}).get("hidden") or [])}
        m = self._repo_meta
        if not m:
            return None
        return {"kind": "qtable", **{k: m.get(k) for k in (
            "episodes", "states_visited", "states_total", "pairs_visited", "trained_on",
            "created", "dispatcher")}}

    def _repo_trained(self) -> bool:
        return self._repo_table is not None or self._repo_dqn_meta is not None

    def reposition_info(self) -> dict:
        from ..reposition import core as RC
        return {"mode": self.repo_mode, "trained": self._repo_trained(),
                "model": self._repo_model(),
                "modes": [{"id": m, "name": RC.MODE_NAMES[m],
                           "available": self._repo_available(m)} for m in RC.LIVE_MODES]}

    def reposition_view(self, limit: int = 40) -> dict:
        ids = [i for i in reversed(self._repo_moves) if i in self._repo_log][:int(limit)]
        return {"mode": self.repo_mode, "trained": self._repo_trained(),
                "model": self._repo_model(), "stats": self.reposition_stats(),
                "decisions": [self._repo_public(self._repo_log[i]) for i in ids]}

    # ==================================================================
    # algorithms
    # ==================================================================
    def set_algorithm(self, algo_id: str) -> None:
        """Switch rules mid-week: earnings and decisions so far are kept."""
        pol = self._new_policy(algo_id)
        registry.resync(pol, self._fleet_state())
        self.policy = pol
        self.algo_id = algo_id
        self.shadow_id, self.shadow = self._new_shadow()
        if self.shadow is not None:
            registry.resync(self.shadow, self._fleet_state())

    # ==================================================================
    # views
    # ==================================================================
    def _event(self, kind: str, ride: Ride, v: int = -1, decision_id=None, text="") -> None:
        has_v = v is not None and v >= 0
        self._events.append({
            "kind": kind, "ride_id": ride.id, "driver_id": int(v) if has_v else None,
            "decision_id": decision_id,
            "manual": bool(ride.manual or (has_v and self.manual[v])),
            "t": _num(self.t, 1), "clock": self.clock_str(), "text": text})

    def drain_events(self) -> list:
        out = list(self._events)
        self._events.clear()
        return out

    def drain_ride_updates(self) -> list:
        ids = list(self._ride_updates)
        self._ride_updates.clear()
        return [self._ride_dict(self._rider_rides[i]) for i in ids if i in self._rider_rides]

    def _card(self, v: int) -> dict:
        lat, lon, brg = self._position(v)
        car = self.cars[v]
        return {"id": int(v), "name": self.names[v], "car": car["car"],
                "colour": car["colour"], "plate": car["plate"], "rating": car["rating"],
                "lat": round(lat, 5), "lon": round(lon, 5), "bearing": round(brg, 1),
                "group": int(self.group[v])}

    def _ride_dict(self, ride: Ride) -> dict:
        v = ride.driver
        st = ride.status
        eta = None
        route = []
        if st == "arriving" and v >= 0:
            eta = max(0.0, (self.path_t1[v] - self.t) / 60.0)
            route = self.path[v].coords() if self.path[v] is not None else []
        elif st == "on_trip" and v >= 0:
            eta = max(0.0, (ride.drop_at - self.t) / 60.0)
            route = self._trip_path(ride).coords()
        elif st in ("searching", "offered", "completed"):
            route = self._trip_path(ride).coords()
        show_driver = v >= 0 and st in ("arriving", "on_trip", "completed")
        return {"id": ride.id, "status": st, "manual": ride.manual,
                "dropoff_outside_km": _num(ride.outside_km, 2),
                "rider_name": ride.rider_name,
                "pickup": self._latlon(ride.pickup, ride.pickup_name),
                "dropoff": self._latlon(ride.dropoff, ride.dropoff_name),
                "requested_at": _num(ride.requested_at, 1),
                "assigned_at": _num(ride.assigned_at, 1),
                "picked_at": _num(ride.picked_at, 1), "dropped_at": _num(ride.dropped_at, 1),
                "fare": _num(ride.fare, 2), "currency": self.currency,
                "distance_km": _num(ride.distance_km, 2),
                "duration_min": _num(ride.duration_min, 1), "eta_min": _num(eta, 1),
                "driver": self._card(v) if show_driver else None,
                "decision_id": ride.decision_id, "route": route}

    def _display_rates(self, secs) -> dict:
        h = secs / 3600.0
        ok = h >= self.min_hours_rate
        rho = np.where(ok, self.earned / np.maximum(h, 1e-9), np.nan)
        out = {}
        for key, mask in (("rate_avg", ok), ("rate_ft", ok & (self.group == 0)),
                          ("rate_pt", ok & (self.group == 1))):
            out[key] = _num(np.mean(rho[mask]), 2) if mask.any() else None
        return out

    def _persona_text(self, v: int) -> str:
        if v in self._personas:
            k = self.persona_ids.index(v)
            if k < len(people.PERSONAS):
                return people.persona_text(k)
        g = GROUP_NAMES.get(int(self.group[v]), "driver")
        return f"{g.capitalize()} driver, about {self.online_hours_total[v]:.0f} hours this week."

    def persona(self, driver_id) -> dict:
        v = self._check_driver(driver_id)
        secs = self.online_seconds()
        h = float(secs[v]) / 3600.0
        lat, lon, brg = self._position(v)
        so_far = max(int(math.ceil(secs[v] / self.slot_s - 1e-9)), 1)
        offer = None
        if self.offer_of[v] >= 0:
            offer = self._offer_dict(self._offers[int(self.offer_of[v])])
        ride = None
        if self.ride_of[v] >= 0 and int(self.ride_of[v]) in self._rides:
            ride = self._ride_dict(self._rides[int(self.ride_of[v])])
        today_h = max(0.0, float(secs[v] - self.day_online0[v])) / 3600.0
        return {"id": v, "name": self.names[v], "persona": self._persona_text(v),
                "group": int(self.group[v]),
                "group_name": GROUP_NAMES.get(int(self.group[v]), "driver"),
                "online": bool(self.status[v] != OFFLINE), "manual": bool(self.manual[v]),
                "status": STATUS_NAMES[int(self.status[v])],
                "lat": round(lat, 5), "lon": round(lon, 5), "bearing": round(brg, 1),
                "car": dict(self.cars[v]),
                "week": {"hours": _num(h, 2), "earnings": _num(self.earned[v], 2),
                         "rate": _num(self.earned[v] / h, 2) if h > 1e-9 else None,
                         "busy_share": _num(min(1.0, self.busy_slots[v] / so_far), 3),
                         "trips": int(self.trips_done[v]),
                         "scheduled_hours": _num(self.online_hours_total[v], 2)},
                "today": {"hours": _num(today_h, 2),
                          "earnings": _num(self.earned[v] - self.day_earned0[v], 2),
                          "trips": int(self.trips_done[v] - self.day_trips0[v])},
                "fleet": self._display_rates(secs), "offer": offer, "ride": ride,
                "recent": list(self.recent[v]), "reposition": self._persona_move(v)}

    def _persona_move(self, v: int) -> dict | None:
        mv = self._repo_move[v]
        if mv is None or self.status[v] != REPOSITIONING:
            return None
        dec = self._repo_log.get(mv["id"], {})
        return {"decision_id": mv["id"], "from_name": self.zone_names[mv["from"]],
                "to_name": self.zone_names[mv["dest"]], "to_zone": int(mv["dest"]),
                "km": _num(mv["km"], 2), "minutes": _num(mv["minutes"], 1),
                "eta_min": _num(max(0.0, (mv["t1"] - self.t) / 60.0), 1),
                "reason": dec.get("reason", "")}

    def personas(self) -> list:
        return [self.persona(v) for v in self.persona_ids]

    def session(self) -> dict:
        rt = self.rt
        return {"city": rt.city_id, "city_name": rt.meta.get("name", rt.city_id),
                "algorithm": self.algo_id,
                "algorithm_name": registry.algorithm_name(self.algo_id),
                "speed": self.speed, "running": self.running, "loading": False,
                "t": _num(self.t, 1), "clock": self.clock_str(), "sim_iso": self._iso(),
                "currency": self.currency, "traffic": self.traffic, "surge": self.surge,
                "persona_ids": list(self.persona_ids),
                "demo_start_t": _num(getattr(rt, "demo_start_t", 0.0)
                                     or rt.demo_start_slot * self.slot_s, 1),
                "n_drivers": self.n,
                "dispatch_interval_s": self.dispatch_interval_s,
                "offer_timeout_s": self.offer_timeout_s,
                "suggested_pickup": self.suggested_pickup(),
                "driver_share": self.driver_share, "reposition": self.reposition_info(),
                **self._time_info()}

    def _time_info(self) -> dict:
        """Which local time the session started at and which days of data it replays."""
        rt = self.rt
        win = getattr(rt, "window", None)
        if win is not None:
            return {"timezone": win.timezone, "local_start": win.local,
                    "data_window": [win.start, win.end]}
        last = self._week0 + timedelta(seconds=self.T * self.slot_s)
        return {"timezone": str(rt.meta.get("timezone") or "UTC"), "local_start": None,
                "data_window": [self._week0.date().isoformat(), last.date().isoformat()]}

    # ------------------------------------------------------------------
    def _rate_stats(self, cum, hours) -> dict:
        from ltf.metrics.fairness import decompose_variance, gini

        cum = np.asarray(cum, float)
        hours = np.asarray(hours, float)
        ok = hours >= self.min_hours_rate
        keys = ("rate_ratio", "rate_ft", "rate_pt", "rate_var", "rate_within",
                "rate_between", "gini_rate")
        if not ok.any():
            return dict.fromkeys(keys)
        rho = cum[ok] / hours[ok]
        grp = np.asarray(self.group)[ok]
        tot, win, btw = decompose_variance(rho, grp)
        ft = float(rho[grp == 0].mean()) if (grp == 0).any() else float("nan")
        pt = float(rho[grp == 1].mean()) if (grp == 1).any() else float("nan")
        ratio = pt / ft if (math.isfinite(ft) and math.isfinite(pt) and ft != 0) else None
        # with one or two drivers in a group the ratio swings wildly (early Monday)
        enough = min(int((grp == 0).sum()), int((grp == 1).sum())) >= self.min_group_for_ratio
        return {"rate_ratio": _num(ratio) if enough else None, "rate_ft": _num(ft),
                "rate_pt": _num(pt), "rate_var": _num(tot), "rate_within": _num(win),
                "rate_between": _num(btw) if enough else None, "gini_rate": _num(gini(rho))}

    def _pay_stats(self, hours) -> dict:
        """Take-home pay per hour by group (same 2 h and 3-driver rules as above)."""
        ok = np.asarray(hours, float) >= self.min_hours_rate
        none = {"pay_ratio": None, "pay_ft": None, "pay_pt": None}
        if not ok.any():
            return none
        rho = self.earned[ok] / np.asarray(hours, float)[ok]
        grp = np.asarray(self.group)[ok]
        n_ft, n_pt = int((grp == 0).sum()), int((grp == 1).sum())
        ft = float(rho[grp == 0].mean()) if n_ft else float("nan")
        pt = float(rho[grp == 1].mean()) if n_pt else float("nan")
        enough = min(n_ft, n_pt) >= self.min_group_for_ratio
        ratio = pt / ft if enough and math.isfinite(ft) and math.isfinite(pt) and ft else None
        return {"pay_ratio": _num(ratio), "pay_ft": _num(ft), "pay_pt": _num(pt)}

    def drivers(self) -> list:
        """Every driver, briefly: for the Driver tab's driver picker."""
        secs = self.online_seconds()
        out = []
        for v in range(self.n):
            h = float(secs[v]) / 3600.0
            st = int(self.status[v])
            car = self.cars[v]
            out.append({"id": v, "name": self.names[v], "group": int(self.group[v]),
                        "group_name": GROUP_NAMES.get(int(self.group[v]), "driver"),
                        "status": STATUS_NAMES[st], "online": st != OFFLINE,
                        "manual": bool(self.manual[v]), "persona": v in self._personas,
                        "zone": self.zone_names[self._zone_now(v)],
                        "hours_week": _num(h, 2), "pay_week": _num(self.earned[v], 2),
                        "pay_rate": _num(self.earned[v] / h, 2) if h >= 0.05 else None,
                        "trips": int(self.trips_done[v]), "car": car["car"],
                        "rating": car["rating"]})
        return out

    def suggestions(self, lat, lon, limit: int = 4) -> list:
        """The busiest destinations from this point's zone at this hour of the week.

        Rides per hour = trips from that zone to each destination at the same
        weekday and hour in the weeks before the test week (the city's trip data;
        Bengaluru's is synthetic), averaged over those weeks.
        """
        lat, lon = float(lat), float(lon)
        o, _out = self.zones.locate(lat, lon)
        od = self.sc.demand.od
        H = od.shape[2]
        h = int(self.tl.hour_index[min(self._slot_now(), self.T - 1)])
        hours = [h - 168 * k for k in range(1, 6) if 0 <= h - 168 * k < H] or \
                [x for x in (h,) if 0 <= x < H]
        if not hours:
            return []
        rate = od[o, :, hours].astype(float).mean(axis=0)
        by_zone: dict[int, list] = {}
        for pl in self.places:
            by_zone.setdefault(int(pl["node_id"]), []).append(pl)
        out, seen = [], set()
        for d in np.argsort(-rate, kind="stable"):
            d = int(d)
            if rate[d] <= 0 or len(out) >= int(limit):
                break
            options = [pl for pl in by_zone.get(d, [])
                       if geo.distance_km((lat, lon), (pl["lat"], pl["lon"])) > 0.3]
            if options:
                pl = options[0]
                name, plat, plon, kind = pl["name"], pl["lat"], pl["lon"], pl["kind"]
            else:
                (plat, plon), name, kind = self.zones.centroid(d), self.zone_names[d], "area"
                if geo.distance_km((lat, lon), (plat, plon)) <= 0.3:
                    continue
            if name in seen:
                continue
            seen.add(name)
            out.append({"name": name, "lat": round(float(plat), 5), "lon": round(float(plon), 5),
                        "kind": kind, "zone": self.zone_names[d],
                        "rides_per_hour": round(float(rate[d]), 1)})
        return out

    @staticmethod
    def _history_point(t: float, stats: dict, total: float) -> list:
        r, b = stats["rate_ratio"], stats["rate_between"]
        return [_num(t, 0), None if r is None else round(r, 4),
                None if b is None else float(f"{b:.6g}"), _num(total, 2)]

    def metrics(self) -> dict:
        secs = self.online_seconds()
        hours = secs / 3600.0
        stats = self._rate_stats(self.cum_utility, hours)
        ever = secs > 0
        so_far = np.maximum(np.ceil(secs / self.slot_s - 1e-9), 1.0)
        nu = self.busy_slots[ever] / so_far[ever]
        st = self.status
        while self._waits and self._waits[0][0] < self.t - 3600.0:
            self._waits.popleft()
        waits = [w for _, w in self._waits]
        resolved = self._served + self._expired
        scatter = [[round(float(hours[v]), 2), round(float(self.cum_utility[v]), 2),
                    int(self.group[v]), int(v)] for v in np.flatnonzero(ever)]
        out = dict(stats)
        out.update(self._pay_stats(hours))
        out.update({
            "util_var": _num(np.var(nu)) if len(nu) else None,
            "idle_now": int((st == IDLE).sum()),
            "avg_wait_min": _num(np.mean(waits) / 60.0, 2) if waits else None,
            "service_rate": _num(self._served / resolved, 4) if resolved else None,
            "total_value": _num(self.cum_utility.sum(), 2),
            "served": int(self._served), "expired": int(self._expired),
            "waiting": int(sum(1 for r in self._rides.values()
                               if r.status in ("searching", "offered"))),
            "online": int((st != OFFLINE).sum()),
            "busy": int(((st == TO_PICKUP) | (st == ON_TRIP)).sum()),
            "scatter": scatter, "history": list(self._history),
            "reposition": self.reposition_stats()})
        return out

    def tick(self, include_metrics: bool | None = None) -> dict:
        """The ~5 Hz WebSocket frame; metrics at most once per (real) second."""
        drivers = []
        for v in np.flatnonzero(self.status != OFFLINE):
            v = int(v)
            lat, lon, brg = self._position(v)
            drivers.append([v, round(lat, 5), round(lon, 5), int(self.status[v]),
                            round(brg, 1), int(self.group[v]), 1 if v in self._personas else 0])
        rides = []
        for ride in self._rides.values():
            code = RIDE_CODES.get(ride.status)
            if code is None:
                continue
            drv = ride.driver if code > 0 else -1
            rides.append([ride.id, code, round(ride.pickup[0], 5), round(ride.pickup[1], 5),
                          round(ride.dropoff[0], 5), round(ride.dropoff[1], 5), int(drv)])
        if include_metrics is None:
            now = float(self.clock())
            include_metrics = now - self._last_metrics >= 1.0
            if include_metrics:
                self._last_metrics = now
        repos = []
        for v in np.flatnonzero(self.status == REPOSITIONING):
            mv = self._repo_move[int(v)]
            if mv is None or self.path[v] is None:
                continue
            repos.append([int(v), int(mv["dest"]), self.path[v].coords(), _num(mv["t1"], 1)])
        return {"type": "tick", "t": _num(self.t, 1), "clock": self.clock_str(),
                "speed": self.speed, "running": self.running, "algorithm": self.algo_id,
                "drivers": drivers, "rides": rides, "repositions": repos,
                "metrics": self.metrics() if include_metrics else None,
                "events": self.drain_events()}

    # ==================================================================
    # stories
    # ==================================================================
    def story(self, name: str) -> dict:
        if name not in STORIES:
            raise NotFound(f"There is no story '{name}'; try {', '.join(STORIES)}.")
        if len(self.persona_ids) < 3:
            raise Conflict("This session has no demo personas, so the stories cannot run.")
        self._run_until(self.t)          # events due right now (e.g. a shift change) first
        return {"ramesh-or-suresh": self._story_choice, "rush-hour": self._story_rush,
                "mohan-waiting": self._story_mohan}[name]()

    def _story_policy(self, algo: str):
        if algo == self.algo_id:
            pol = self.policy
        elif algo == self.shadow_id and self.shadow is not None:
            pol = self.shadow
        else:
            pol = self._story_pols.get(algo)
            if pol is None:
                try:
                    pol = registry.make_policy(algo, self.cfg, self.sc,
                                               models_dir=self.rt.models_dir,
                                               allow_untrained=self.allow_untrained)
                except FileNotFoundError:
                    pol = registry.make_policy(algo, self.cfg, self.sc,
                                               models_dir=self.rt.models_dir,
                                               allow_untrained=True)
                pol.reset(self.sc)
                self._story_pols[algo] = pol
        return pol, getattr(pol, "trained", True) is False

    def _story_decisions(self, ride: Ride):
        """What kang and ours would each do with this ride, on the same snapshot."""
        cols = np.flatnonzero(self._free_mask())
        p = self._profile_now()
        ctx, state, hours = self._context([ride], cols, p)
        views, notes = {}, []
        for algo in ("kang", "ours"):
            pol, untrained = self._story_policy(algo)
            if untrained:
                notes.append(f"{self._algo_label(algo)}'s value table is not trained for "
                             f"this city, so its future values are zero.")
            registry.resync(pol, state)
            rows = registry.explain(pol, ctx, 0) if ctx.k else []
            pairs = self._valid_pairs(pol.assign(ctx), ctx) if ctx.k else []
            chosen = int(ctx.drv_idx[pairs[0][1]]) if pairs else None
            views[algo] = (rows, chosen)
        decisions = {}
        for algo, other in (("kang", "ours"), ("ours", "kang")):
            rows, chosen = views[algo]
            o_rows, o_chosen = views[other]
            decisions[algo] = self._build_decision(ride, algo, rows, chosen, ctx, 0, state,
                                                   hours, p, (other, o_rows, o_chosen))
        return decisions, views, notes, state, hours

    def _story_driver(self, v: int, o: int, state, hours) -> dict:
        h = float(hours[v])
        e = float(state.cum_utility[v])
        so_far = max(int(state.online_so_far[v]), 1)
        h2, e2 = round(h, 2), round(e, 2)
        return {"id": int(v), "name": self.names[v], "group": int(self.group[v]),
                "hours": h2, "earnings": e2,
                "rate": round(e2 / h2, 2) if h2 > 0 else None,
                "busy_share": _num(min(1.0, float(state.busy_slots[v]) / so_far), 3),
                "pickup_km": _num(self.graph.dist[self._zone_now(v), o], 2)}

    def _place_point(self, pl) -> dict:
        return {"lat": float(pl["lat"]), "lon": float(pl["lon"]), "name": str(pl["name"])}

    def _place_near(self, point) -> dict:
        return min(self.places, key=lambda pl: geo.distance_km((pl["lat"], pl["lon"]), point))

    def _place_at(self, origin_zone: int, km: float) -> dict:
        others = [pl for pl in self.places if int(pl["node_id"]) != origin_zone] or self.places
        return min(others, key=lambda pl: abs(
            float(self.graph.dist[origin_zone, int(pl["node_id"])]) - km))

    def _story_ride(self, pickup: dict, dropoff: dict) -> Ride:
        rid = self.request_ride(pickup, dropoff, rider_name="Story rider")["id"]
        return self._rides[rid]

    def _choice_text(self, chosen, state, hours) -> str:
        if chosen is None:
            return "nobody yet"
        h = float(hours[chosen])
        name = first_name(self.names[chosen])
        if h < 0.05:
            return f"{name}, who has only just come online"
        return f"{name} ({self._money(state.cum_utility[chosen] / h)} of value an hour so far)"

    def _story_dict(self, name, title, sentences, ride: Ride, drivers, decisions) -> dict:
        text = " ".join(s.strip() for s in sentences if s and s.strip())
        if not text.endswith("."):
            text += "."
        return {"name": name, "title": title, "text": text,
                "center": [round(ride.pickup[0], 5), round(ride.pickup[1], 5)],
                "t": _num(self.t, 1), "clock": self.clock_str(), "drivers": drivers,
                "rider": {"pickup": self._latlon(ride.pickup, ride.pickup_name),
                          "dropoff": self._latlon(ride.dropoff, ride.dropoff_name)},
                "decisions": decisions, "ride_id": ride.id}

    def _status_note(self, v: int) -> str | None:
        st = int(self.status[v])
        nm = first_name(self.names[v])
        if st in (IDLE, REPOSITIONING):
            return None
        if st == OFFLINE:
            return f"{nm} is offline right now."
        if st == OFFERED:
            return f"{nm} is looking at another offer right now."
        left = max(0.0, (float(self.busy_until[v]) - self.t) / 60.0)
        return f"{nm} is on another trip for {left:.0f} more minutes."

    def _driver_line(self, v: int, state, hours) -> str:
        nm = first_name(self.names[v])
        g = GROUP_NAMES.get(int(self.group[v]), "driver")
        h = float(hours[v])
        e = float(state.cum_utility[v])
        rate = f"{self._money(e / h)} of value an hour" if h > 0.05 else "no hours yet"
        return (f"{nm} is {g}: {h:.1f} hours online this week, {self._money(e)} of trip "
                f"value, {rate}.")

    def _story_choice(self) -> dict:
        ramesh, suresh = self.persona_ids[0], self.persona_ids[1]
        fm = self._free_mask()
        free = [v for v in (ramesh, suresh) if fm[v]]
        focus = free or [ramesh, suresh]
        pos = {v: self._position(v)[:2] for v in focus}
        pick = min(self.places, key=lambda pl: max(
            geo.distance_km((pl["lat"], pl["lon"]), pos[v]) for v in focus))
        drop = self._place_at(int(pick["node_id"]), 6.0)
        ride = self._story_ride(self._place_point(pick), self._place_point(drop))
        decisions, views, notes, state, hours = self._story_decisions(ride)
        kang_v, ours_v = views["kang"][1], views["ours"][1]
        featured = _unique([ramesh, suresh, kang_v, ours_v])
        w = self._when()
        title = (f"{WEEKDAYS_FULL[w.weekday()]} {w.hour:02d}:{w.minute:02d}: "
                 f"{first_name(self.names[ramesh])} or {first_name(self.names[suresh])}?")
        sentences = [f"It is {self.clock_str()} and a rider at {ride.pickup_name} wants to go "
                     f"to {ride.dropoff_name}, {ride.distance_km:.1f} km away.",
                     self._driver_line(ramesh, state, hours),
                     self._driver_line(suresh, state, hours),
                     self._status_note(ramesh), self._status_note(suresh),
                     f"The old rule, which evens out weekly totals, sends "
                     f"{self._choice_text(kang_v, state, hours)}; FairFare, which evens out "
                     f"value per hour, sends {self._choice_text(ours_v, state, hours)}."] + notes
        return self._story_dict("ramesh-or-suresh", title, sentences, ride,
                                [self._story_driver(v, ride.o, state, hours) for v in featured],
                                decisions)

    def _story_rush(self) -> dict:
        self.set_traffic(1.6)
        self.set_surge(1.5)
        free = np.flatnonzero(self._free_mask())

        def closeness(pl):          # mean pickup distance of the two nearest free drivers
            if not len(free):
                return 0.0
            km = np.sort(self.graph.dist[self.node[free], int(pl["node_id"])])
            return float(km[:2].mean())
        pick = min(self.places, key=closeness)
        z = int(pick["node_id"])
        drop = max(self.places, key=lambda pl: float(self.graph.dist[z, int(pl["node_id"])]))
        ride = self._story_ride(self._place_point(pick), self._place_point(drop))
        decisions, views, notes, state, hours = self._story_decisions(ride)
        kang_v, ours_v = views["kang"][1], views["ours"][1]
        featured = _unique([kang_v, ours_v] + [int(r["driver_id"]) for r in views["ours"][0][:3]])
        p = self._profile_now()
        normal = float(self.tau[ride.o, ride.d, p])
        sentences = [f"Rush hour at {self.clock_str()}: traffic is {self.traffic:.1f} times "
                     f"slower and {100 * (self.surge - 1):.0f}% more riders are asking.",
                     f"A rider at {ride.pickup_name} wants to cross town to "
                     f"{ride.dropoff_name}, {ride.distance_km:.1f} km: about {normal:.0f} "
                     f"minutes normally, {ride.duration_min:.0f} minutes now, for "
                     f"{self._money(ride.fare)} with the {self.surge:.1f}x surge.",
                     f"The old rule sends {self._choice_text(kang_v, state, hours)}; FairFare "
                     f"sends {self._choice_text(ours_v, state, hours)}."] + notes
        return self._story_dict("rush-hour", "Rush hour: a long trip across town", sentences,
                                ride,
                                [self._story_driver(v, ride.o, state, hours) for v in featured],
                                decisions)

    def _story_mohan(self) -> dict:
        mohan = self.persona_ids[2]
        lat, lon, _ = self._position(mohan)
        zone = self._zone_now(mohan)
        mine = [pl for pl in self.places if int(pl["node_id"]) == zone]
        if mine:
            pick = self._place_point(min(mine, key=lambda pl: geo.distance_km(
                (pl["lat"], pl["lon"]), (lat, lon))))
        else:
            plat, plon = self.zones.random_point(zone, (self.seed, 31, int(self.t)))
            pick = {"lat": plat, "lon": plon, "name": self.zone_names[zone]}
        drop = self._place_at(zone, 5.0)
        ride = self._story_ride(pick, self._place_point(drop))
        decisions, views, notes, state, hours = self._story_decisions(ride)
        kang_v, ours_v = views["kang"][1], views["ours"][1]
        featured = _unique([mohan, kang_v, ours_v])
        nm = first_name(self.names[mohan])
        h = float(hours[mohan])
        rate = (f"{self._money(state.cum_utility[mohan] / h)} of value an hour so far"
                if h > 0.05 else "no trip value yet")
        st = int(self.status[mohan])
        if st in (IDLE, REPOSITIONING):
            idle = max(0.0, (self.t - float(self.idle_since[mohan])) / 60.0)
            if idle < 1.0:                # a session starts him on a fresh shift
                first = (f"{nm} has just started a shift in {self.zone_names[zone]}, a quiet "
                         f"part of town, on {rate}.")
            else:
                first = (f"{nm} has been waiting {idle:.0f} minutes for a ride in "
                         f"{self.zone_names[zone]}, a quiet part of town, on {rate}.")
        elif st == OFFLINE:
            today = max(0.0, float(self.online_seconds()[mohan] - self.day_online0[mohan]))
            first = (f"{nm} is offline right now after {today / 60:.0f} minutes online today, "
                     f"on {rate}.")
        else:
            left = max(0.0, (float(self.busy_until[mohan]) - self.t) / 60.0)
            first = (f"{nm} is busy for another {left:.0f} minutes, on {rate}, so he cannot "
                     f"take this one.")
        sentences = [first,
                     f"A rider near him at {ride.pickup_name} wants to go to "
                     f"{ride.dropoff_name}.",
                     f"The old rule sends {self._choice_text(kang_v, state, hours)}; FairFare "
                     f"sends {self._choice_text(ours_v, state, hours)}."] + notes
        return self._story_dict("mohan-waiting", f"{nm} is waiting", sentences, ride,
                                [self._story_driver(v, ride.o, state, hours) for v in featured],
                                decisions)
