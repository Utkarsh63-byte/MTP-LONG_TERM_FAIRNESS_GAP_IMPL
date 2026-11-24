"""Repositioning RL: state, feasible actions, reward, the Q-table and the policies.

Decision
--------
A driver who is online and free after a dispatch round (not on a trip, not
driving to a pickup, not looking at an offer, not already moving) chooses where
to wait: **stay** in the current zone, or **move** to one of its
``n_neighbours`` nearest zones. Action 0 is stay; action j is the j-th nearest
zone (by road distance) of the current zone, so a table row's actions always
mean the same destinations.

State (one shared table for every driver of a city)
---------------------------------------------------
``(zone, time block, demand gap, value-per-hour deficit, busy-share deficit,
hours left)``

* time block: 4-hour block of the weekday or weekend profile (12 values). The
  research tables use 48 hourly profiles; 4-hour blocks keep the table small
  enough to learn from a few weeks of experience, and the hour-by-hour change of
  demand enters through the demand gap instead.
* demand gap: the best feasible move's *opportunity* divided by the current
  zone's. Opportunity of a zone = forecast requests near it per free driver
  near it (a distance kernel), with the forecast seasonal-naive (the same hour
  one and two weeks earlier, never anything more recent). It counts the drivers
  already moving there, so a crowd forming in one zone lowers its pull.
* deficits: how far the driver is behind the fleet's mean value per hour and
  mean busy share (behind / on par / ahead, +-15 %).
* hours left in the shift: under 1 h, 1 to 3 h, 3 h or more.

Reward (every part in units of one typical trip's value, see ``reward_parts``)
------------------------------------------------------------------------------
For one decision, until the driver's next decision (a semi-MDP step of
``duration`` 5-minute slots):

    r =  w_trip  * value of the trips the driver got / typical trip value
       + w_fair  * (rate deficit * that trip term + busy deficit * busy share)
       - w_idle  * idle slots * value of a slot of time
       - w_time  * minutes driven empty to reposition, as slots * value of a slot
       - w_dist  * money cost of those km (research deadhead price) / typical trip
       - w_opp   * chance of a match per slot at the origin * slots spent moving
       + w_shape * (gamma^duration * phi(next) - phi(now))

phi is the opportunity at the driver's zone. The shaping term is potential
based (Ng, Harada and Russell 1999), so it speeds learning without changing
which policy is best. The opportunity-cost term deliberately counts what
staying would have offered once more: it is a safety margin, so a move must
beat staying clearly (it also damps back-and-forth driving). Set its weight
to 0 for the plain realised return.

Learning: ``Q(s,a) <- Q(s,a) + alpha [r + gamma^duration max_a' Q(s',a') - Q(s,a)]``,
the standard update with the discount applied once per 5-minute slot elapsed
(a one-slot step is exactly the textbook form). ``alpha = max(alpha_min,
(1 + N(s,a))^-omega)``.

Two learned modes share everything above (decision, feasible actions, reward,
semi-MDP transitions, training weeks); only the value model differs:

* ``rl``: the Q-table over the bucketed state (this module);
* ``dqn``: a Double DQN over continuous features of the state and of every
  option (``dqn.py``, PyTorch).
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

MODES = ("off", "rl", "dqn")                  # every mode, live and offline
LIVE_MODES = MODES                            # what the live app offers
MODE_NAMES = {"off": "Off", "rl": "RL: Q-table", "dqn": "RL: Double DQN"}
LEARNED_MODES = ("rl", "dqn")
EPS = 1e-9


@dataclass
class RepositionConfig:
    # actions
    n_neighbours: int = 6
    max_move_km: float = 5.0
    max_move_min: float = 20.0
    max_moves_per_spell: int = 3        # moves between two trips (no endless driving)
    dwell_slots: int = 2                # wait this long after arriving before moving again
    # state
    gap_edges: tuple = (1.25, 2.0)
    deficit_edge: float = 0.15
    hours_edges: tuple = (1.0, 3.0)
    kernel_km: float | None = None      # None: median nearest-neighbour distance
    forecast_weeks: int = 2
    # reward weights (components are normalised, see reward_parts)
    w_trip: float = 1.0
    w_fair: float = 0.5
    w_idle: float = 1.0
    w_time: float = 1.0
    w_dist: float = 1.0
    w_opp: float = 0.5
    w_shape: float = 1.0
    # learning
    gamma: float = 0.9                  # per 5-minute slot, as the research MOMAQL
    alpha_omega: float = 0.7
    alpha_min: float = 0.05
    epsilon_start: float = 0.4
    epsilon_end: float = 0.05
    episodes: int = 40
    seed: int = 20260812
    # inference
    min_visits: int = 5

    def to_dict(self) -> dict:
        d = asdict(self)
        for k, v in d.items():
            if isinstance(v, tuple):
                d[k] = list(v)
        return d

    @staticmethod
    def from_dict(d: dict) -> "RepositionConfig":
        known = {k: v for k, v in (d or {}).items()
                 if k in RepositionConfig.__dataclass_fields__}
        for k in ("gap_edges", "hours_edges"):
            if k in known:
                known[k] = tuple(known[k])
        return RepositionConfig(**known)


def config_for_city(meta: dict, max_pickup_km: float) -> RepositionConfig:
    """Moves stay inside the dispatcher's pickup radius of the city."""
    cfg = RepositionConfig()
    cfg.max_move_km = float(max_pickup_km)
    over = (meta or {}).get("reposition") or {}
    for k, v in over.items():
        if hasattr(cfg, k):
            setattr(cfg, k, tuple(v) if isinstance(getattr(cfg, k), tuple) else v)
    return cfg


# --------------------------------------------------------------------------
# state space and buckets
# --------------------------------------------------------------------------
def gap_bucket(x: float, edges) -> int:
    return int(np.searchsorted(np.asarray(edges, float), float(x), side="right"))


def deficit_bucket(x: float, edge: float) -> int:
    """2 behind the fleet, 1 on par, 0 ahead (x > 0 means behind)."""
    if x > edge + 1e-12:
        return 2
    if x < -edge - 1e-12:
        return 0
    return 1


def hours_bucket(hours: float, edges) -> int:
    return int(np.searchsorted(np.asarray(edges, float), float(hours), side="right"))


class StateSpace:
    N_BLOCKS = 12

    def __init__(self, n_zones: int, cfg: RepositionConfig):
        self.n_zones = int(n_zones)
        self.shape = (self.n_zones, self.N_BLOCKS, len(cfg.gap_edges) + 1, 3, 3,
                      len(cfg.hours_edges) + 1)
        self.n = int(np.prod(self.shape))

    @staticmethod
    def time_block(profile: int) -> int:
        p = int(profile)
        return (p // 24) * 6 + (p % 24) // 4

    def encode(self, *idx) -> int:
        return int(np.ravel_multi_index(tuple(int(i) for i in idx), self.shape))

    def decode(self, s: int) -> tuple:
        return tuple(int(i) for i in np.unravel_index(int(s), self.shape))


def rate_deficits(cum, hours, min_hours: float) -> np.ndarray:
    """(fleet mean value per hour - own) / fleet mean; 0 below `min_hours` online."""
    cum = np.asarray(cum, float)
    hours = np.asarray(hours, float)
    ok = hours >= min_hours
    out = np.zeros(len(cum))
    if not ok.any():
        return out
    rho = cum[ok] / hours[ok]
    mean = float(rho.mean())
    if abs(mean) < EPS:
        return out
    out[ok] = (mean - rho) / abs(mean)
    return out


def busy_deficits(busy, online_slots, hours, min_hours: float) -> np.ndarray:
    """(fleet mean busy share - own) / fleet mean; 0 below `min_hours` online."""
    busy = np.asarray(busy, float)
    on = np.maximum(np.asarray(online_slots, float), 1.0)
    ok = np.asarray(hours, float) >= min_hours
    out = np.zeros(len(busy))
    if not ok.any():
        return out
    nu = np.minimum(busy[ok] / on[ok], 1.0)
    mean = float(nu.mean())
    if mean < EPS:
        return out
    out[ok] = (mean - nu) / mean
    return out


def neighbour_table(dist, n: int, max_km: float) -> np.ndarray:
    """(K, n) the n nearest other zones within `max_km` by road distance; -1 pads."""
    dist = np.asarray(dist, float)
    K = dist.shape[0]
    out = np.full((K, n), -1, np.int16)
    for z in range(K):
        d = dist[z].copy()
        d[z] = np.inf
        order = np.argsort(d, kind="stable")
        keep = [int(o) for o in order if d[o] <= max_km][:n]
        out[z, :len(keep)] = keep
    return out


# --------------------------------------------------------------------------
# forecast and the repositioning world
# --------------------------------------------------------------------------
class SeasonalForecast:
    """Requests per hour per zone (simulated scale): the same hour 1..`weeks`
    weeks earlier, averaged over the lags that exist. Never reads anything
    less than 168 hours old, so a test week sees only training-week demand."""

    def __init__(self, org, sample_rate: float, weeks: int = 2):
        self.org = np.asarray(org, float)
        self.rate = float(sample_rate)
        self.weeks = max(1, int(weeks))
        self._cache: dict = {}

    def per_hour(self, hour_index: int) -> np.ndarray:
        h = int(hour_index)
        got = self._cache.get(h)
        if got is not None:
            return got
        H = self.org.shape[1]
        lags = [h - 168 * w for w in range(1, self.weeks + 1) if 0 <= h - 168 * w < H]
        if lags:
            out = self.org[:, lags].mean(axis=1) * self.rate
        else:
            out = np.zeros(self.org.shape[0])
        self._cache[h] = out
        return out


@dataclass
class Observation:
    state: int
    mask: np.ndarray        # (A,) feasible actions (0 = stay, always feasible)
    dests: np.ndarray       # (A,) destination zone per action (-1 none)
    km: np.ndarray
    minutes: np.ndarray     # dispatcher-view travel minutes (with traffic)
    cost: np.ndarray        # money cost of the empty drive
    demand: np.ndarray      # forecast requests an hour near each destination
    opp: np.ndarray         # opportunity per slot at each destination
    p_match: float          # chance of a match per slot if the driver stays
    gap: float
    zone: int
    buckets: tuple = field(default_factory=tuple)
    # the unbucketed inputs of the state (the Double DQN reads these)
    profile: int = 0        # time profile (0-23 weekday hours, 24-47 weekend hours)
    d_rate: float = 0.0     # value-per-hour deficit (> 0: behind the fleet)
    d_busy: float = 0.0     # busy-share deficit (> 0: behind the fleet)
    left_slots: int = 0     # 5-minute slots left in the shift


class RepositionWorld:
    """What the repositioning layer may look at: dispatcher-view tables and a
    seasonal-naive forecast. Shared by training, the offline replay and the live
    engine, so all three build exactly the same observations."""

    def __init__(self, dist, tau, forecast: SeasonalForecast, slot_minutes: float,
                 fare_per_km: float, cfg: RepositionConfig, kernel_km: float | None = None):
        self.cfg = cfg
        self.dist = np.asarray(dist, float)
        self.tau = np.asarray(tau, float)
        self.forecast = forecast
        self.slot_minutes = float(slot_minutes)
        self.fare_per_km = float(fare_per_km)
        self.K = self.dist.shape[0]
        self.space = StateSpace(self.K, cfg)
        self.neighbours = neighbour_table(self.dist, cfg.n_neighbours, cfg.max_move_km)
        self.n_actions = 1 + cfg.n_neighbours
        off = self.dist + np.diag(np.full(self.K, np.inf))
        ell = kernel_km if kernel_km is not None else cfg.kernel_km
        if ell is None:
            ell = float(np.median(off.min(axis=1))) if self.K > 1 else 1.0
        self.kernel_km = max(float(ell), 0.05)
        k = np.exp(-self.dist / self.kernel_km)
        np.fill_diagonal(k, 1.0)
        self.kernel = k

    @staticmethod
    def from_scenario(sc, dispatch_tt, cfg: RepositionConfig, sample_rate=None,
                      demand=None) -> "RepositionWorld":
        dem = demand if demand is not None else sc.demand
        rate = sc.requests.sample_rate if sample_rate is None else sample_rate
        fc = SeasonalForecast(dem.org, rate, cfg.forecast_weeks)
        return RepositionWorld(sc.graph.dist, dispatch_tt.tau, fc, sc.timeline.slot_minutes,
                               sc.utility.fare_per_km, cfg)

    def dests_of(self, zone: int) -> np.ndarray:
        return np.r_[int(zone), self.neighbours[int(zone)]].astype(np.int64)

    def opportunity(self, lam_slot, counts, me_zone: int) -> np.ndarray:
        """Opportunity at every zone if this driver were there: forecast requests
        near it per slot / (other free drivers near it + 1)."""
        D = self.kernel @ np.asarray(lam_slot, float)
        S = self.kernel @ np.asarray(counts, float) - self.kernel[:, int(me_zone)]
        return D / (np.maximum(S, 0.0) + 1.0)

    def observe(self, zone: int, profile: int, hour_index: int, hours_left_slots: int,
                d_rate: float, d_busy: float, counts, last_from: int | None = None,
                moves_in_spell: int = 0, traffic: float = 1.0, lam_hour=None,
                opp_all=None, demand_all=None) -> Observation:
        cfg = self.cfg
        z = int(zone)
        dests = self.dests_of(z)
        valid = dests >= 0
        safe = np.where(valid, dests, z)
        km = np.where(valid, self.dist[z, safe], 0.0)
        km[0] = 0.0
        minutes = np.where(valid, self.tau[z, safe, int(profile)] * float(traffic), 0.0)
        minutes[0] = 0.0
        slots = np.ceil(minutes / self.slot_minutes - 1e-9)
        mask = valid & (minutes <= cfg.max_move_min + 1e-9) & (slots < int(hours_left_slots))
        if last_from is not None and last_from >= 0:
            mask &= dests != int(last_from)
        if moves_in_spell >= cfg.max_moves_per_spell:
            mask[:] = False
        mask[0] = True
        if lam_hour is None:
            lam_hour = self.forecast.per_hour(hour_index)
        if opp_all is None:
            opp_all = self.opportunity(lam_hour * self.slot_minutes / 60.0, counts, z)
        if demand_all is None:
            demand_all = self.kernel @ lam_hour
        opp = np.where(valid, opp_all[safe], 0.0)
        demand = np.where(valid, demand_all[safe], 0.0)
        p_match = float(min(1.0, opp[0]))
        moves = mask.copy()
        moves[0] = False
        gap = float(opp[moves].max() / max(opp[0], EPS)) if moves.any() else 1.0
        b = (z, self.space.time_block(profile), gap_bucket(gap, cfg.gap_edges),
             deficit_bucket(d_rate, cfg.deficit_edge), deficit_bucket(d_busy, cfg.deficit_edge),
             hours_bucket(int(hours_left_slots) * self.slot_minutes / 60.0, cfg.hours_edges))
        return Observation(state=self.space.encode(*b), mask=mask, dests=dests, km=km,
                           minutes=minutes, cost=km * self.fare_per_km, demand=demand,
                           opp=opp, p_match=p_match, gap=gap, zone=z, buckets=b,
                           profile=int(profile), d_rate=float(d_rate), d_busy=float(d_busy),
                           left_slots=int(hours_left_slots))


# --------------------------------------------------------------------------
# features: the Double DQN's input (the research lab's design, lab/learners.py)
# --------------------------------------------------------------------------
FEATURES_VERSION = 1
OPTION_FEATURES = ("feasible", "km", "minutes", "log_demand", "opportunity")
GLOBAL_FEATURES = ("hour_sin", "hour_cos", "weekend", "log_gap", "rate_deficit",
                   "busy_deficit", "shift_left", "p_match")
SHIFT_CAP_SLOTS = 72                    # "hours left" saturates at 6 h


def n_features(n_actions: int) -> int:
    return int(n_actions) * len(OPTION_FEATURES) + len(GLOBAL_FEATURES)


def feature_names(n_actions: int) -> list[str]:
    return [f"{f}_{j}" for j in range(int(n_actions)) for f in OPTION_FEATURES] \
        + list(GLOBAL_FEATURES)


def features(obs: Observation, cfg: RepositionConfig) -> np.ndarray:
    """Continuous features of the state and of every option (float32).

    Per option (stay first, then the nearest zones): feasible, km / max move km,
    minutes / max move minutes, log(1 + forecast requests an hour near it),
    opportunity (capped at 3). Global: sin and cos of the hour, weekend, log of
    the demand gap, value-per-hour and busy-share deficits (clipped to [-1, 1]),
    shift slots left / 72 (capped at 6 h), chance of a match if staying.
    """
    A = len(obs.dests)
    per = np.zeros((A, len(OPTION_FEATURES)))
    per[:, 0] = obs.mask
    per[:, 1] = obs.km / max(cfg.max_move_km, 1e-6)
    per[:, 2] = obs.minutes / max(cfg.max_move_min, 1e-6)
    per[:, 3] = np.log1p(np.maximum(obs.demand, 0.0))
    per[:, 4] = np.minimum(obs.opp, 3.0)
    p = int(obs.profile)
    hour = (p % 24) / 24.0
    glob = [math.sin(2 * math.pi * hour), math.cos(2 * math.pi * hour), float(p >= 24),
            math.log(max(obs.gap, 1e-3)), float(np.clip(obs.d_rate, -1, 1)),
            float(np.clip(obs.d_busy, -1, 1)),
            min(int(obs.left_slots), SHIFT_CAP_SLOTS) / float(SHIFT_CAP_SLOTS),
            float(obs.p_match)]
    return np.concatenate([per.ravel(), np.asarray(glob)]).astype(np.float32)


def features_of(obs: Observation, cfg: RepositionConfig) -> np.ndarray:
    """``features`` computed once per observation (the policy and the learner
    both need them for the same decision)."""
    x = getattr(obs, "_features", None)
    if x is None:
        x = features(obs, cfg)
        obs._features = x
    return x


# --------------------------------------------------------------------------
# reward
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class RewardRefs:
    """Normalisers measured on the training week (no repositioning)."""
    trip_value: float          # mean value of a positive trip
    rate_per_hour: float       # fleet mean value per hour
    slot_minutes: float = 5.0

    @property
    def slot_cost(self) -> float:
        """One slot of a driver's time, in typical trips."""
        return self.rate_per_hour * (self.slot_minutes / 60.0) / max(self.trip_value, EPS)


@dataclass
class Transition:
    state: int
    action: int
    t0: float
    value: float = 0.0          # money value of trips got (world utility)
    busy_slots: int = 0
    idle_slots: int = 0
    move_minutes: float = 0.0
    move_cost: float = 0.0
    p_match: float = 0.0
    d_rate: float = 0.0
    d_busy: float = 0.0
    phi_start: float = 0.0


def reward_parts(tr: Transition, duration: int, phi_end, refs: RewardRefs,
                 cfg: RepositionConfig) -> dict:
    dur = max(int(duration), 1)
    tv = max(refs.trip_value, EPS)
    trip = tr.value / tv
    parts = {
        "trip": trip,
        "fair": tr.d_rate * trip + tr.d_busy * tr.busy_slots / dur,
        "idle": tr.idle_slots * refs.slot_cost,
        "time": tr.move_minutes / refs.slot_minutes * refs.slot_cost,
        "dist": tr.move_cost / tv,
        "opp": tr.p_match * tr.move_minutes / refs.slot_minutes,
        "shape": (cfg.gamma ** dur) * (0.0 if phi_end is None else float(phi_end))
        - tr.phi_start,
    }
    parts["total"] = (cfg.w_trip * parts["trip"] + cfg.w_fair * parts["fair"]
                      - cfg.w_idle * parts["idle"] - cfg.w_time * parts["time"]
                      - cfg.w_dist * parts["dist"] - cfg.w_opp * parts["opp"]
                      + cfg.w_shape * parts["shape"])
    return parts


# --------------------------------------------------------------------------
# Q-table
# --------------------------------------------------------------------------
class QTable:
    def __init__(self, n_states: int, n_actions: int):
        self.Q = np.zeros((int(n_states), int(n_actions)), np.float64)
        self.N = np.zeros((int(n_states), int(n_actions)), np.int32)

    @property
    def shape(self) -> tuple:
        return self.Q.shape

    def best_value(self, s: int, mask) -> float:
        ok = np.asarray(mask, bool) & (self.N[s] > 0)
        return float(self.Q[s][ok].max()) if ok.any() else 0.0

    def alpha(self, s: int, a: int, cfg: RepositionConfig) -> float:
        return max(cfg.alpha_min, float((1.0 + self.N[s, a]) ** (-cfg.alpha_omega)))

    def update(self, s: int, a: int, reward: float, s_next, mask_next, duration: int,
               cfg: RepositionConfig) -> float:
        boot = 0.0 if s_next is None else (cfg.gamma ** max(int(duration), 1)
                                           * self.best_value(int(s_next), mask_next))
        target = float(reward) + boot
        al = self.alpha(s, a, cfg)
        self.Q[s, a] += al * (target - self.Q[s, a])
        self.N[s, a] += 1
        return target

    def _argmax(self, s: int, ok) -> int:
        idx = np.flatnonzero(ok)
        return int(idx[np.argmax(self.Q[s, idx])])

    def epsilon_greedy(self, s: int, mask, epsilon: float, rng) -> int:
        mask = np.asarray(mask, bool)
        if epsilon > 0 and rng.random() < epsilon:
            return int(rng.choice(np.flatnonzero(mask)))
        return self._argmax(s, mask)

    def greedy(self, s: int, mask, min_visits: int) -> tuple[int, dict]:
        mask = np.asarray(mask, bool)
        trusted = mask & (self.N[s] >= int(min_visits))
        gated = [int(a) for a in np.flatnonzero(mask & ~trusted)]
        info = {"q": [float(x) for x in self.Q[s]], "visits": [int(x) for x in self.N[s]],
                "gated": gated}
        if not trusted[0]:
            return 0, {**info, "reason": "unfamiliar"}
        return self._argmax(s, trusted), {**info, "reason": "learned"}

    def save(self, stem, neighbours, meta: dict) -> None:
        stem = Path(stem)
        stem.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(stem.with_suffix(".npz"), Q=self.Q, N=self.N,
                            neighbours=np.asarray(neighbours, np.int16))
        doc = dict(meta)
        doc["shape"] = list(self.Q.shape)
        stem.with_suffix(".json").write_text(json.dumps(doc, indent=1, default=float))

    @staticmethod
    def load(stem, n_states: int | None = None, n_actions: int | None = None):
        stem = Path(stem)
        f = stem.with_suffix(".npz")
        if not f.exists():
            raise FileNotFoundError(f"no repositioning table at {f}")
        z = np.load(f)
        Q, N = z["Q"], z["N"]
        if (n_states is not None and Q.shape[0] != n_states) or \
                (n_actions is not None and Q.shape[1] != n_actions):
            raise ValueError(f"{f} holds Q{Q.shape}, expected ({n_states}, {n_actions})")
        q = QTable(*Q.shape)
        q.Q = np.array(Q, np.float64)
        q.N = np.array(N, np.int32)
        j = stem.with_suffix(".json")
        meta = json.loads(j.read_text()) if j.exists() else {}
        return q, np.array(z["neighbours"], np.int64), meta


# --------------------------------------------------------------------------
# policies
# --------------------------------------------------------------------------
class RLPolicy:
    mode = "rl"

    def __init__(self, cfg: RepositionConfig, table: QTable, epsilon: float = 0.0):
        self.cfg = cfg
        self.table = table
        self.epsilon = float(epsilon)

    def choose(self, obs: Observation, rng) -> tuple[int, dict]:
        if self.epsilon > 0:
            a = self.table.epsilon_greedy(obs.state, obs.mask, self.epsilon, rng)
            return a, {"q": [float(x) for x in self.table.Q[obs.state]], "reason": "explore"}
        return self.table.greedy(obs.state, obs.mask, self.cfg.min_visits)


def make_policy(mode: str, cfg: RepositionConfig, table: QTable | None = None,
                epsilon: float = 0.0, network=None):
    """``table``: the Q-table of mode ``rl``; ``network``: the ``dqn.DoubleDQN`` of
    mode ``dqn`` (importing PyTorch only then)."""
    if mode == "off":
        return None
    if mode == "rl":
        if table is None:
            raise ValueError("RL repositioning needs a trained table")
        return RLPolicy(cfg, table, epsilon)
    if mode == "dqn":
        if network is None:
            raise ValueError("Double DQN repositioning needs a trained network")
        from .dqn import DQNPolicy
        return DQNPolicy(cfg, network, epsilon)
    raise ValueError(f"unknown repositioning mode '{mode}'; use one of {', '.join(MODES)}")


def slots_for(minutes: float, slot_minutes: float) -> int:
    return max(1, int(math.ceil(float(minutes) / float(slot_minutes) - 1e-9)))
