"""Learn page content: a worked example every allocation rule is run on.

The thesis's teaching example: Bengaluru, Friday 18:00, one ride from MG Road
to Koramangala and three free drivers, Ramesh (full-time), Suresh and Mohan
(part-time), in a small fleet. Everything is built from research objects
(``RoadGraph``, ``TravelTime``, ``UtilityModel``, ``DriverPopulation``,
``SlotContext``, ``EpisodeResult``), the fairness weights come from
``ltf.methods.base.calibrate_omegas``, and every rule is the real policy class
from the registry: reset, resynced to the toy fleet with ``registry.resync``,
explained with ``registry.explain`` and asked to ``assign``. No number on the
page is typed in; only the toy's inputs (distances, hours, earnings) are.

``build_learn()`` returns the contract ``Learn`` shape (docs/CONTRACTS.md, 7).
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np

from . import registry as R

CURRENCY = "₹"
SLOT_MIN = 5
SPH = 60 // SLOT_MIN                  # slots per hour
NOW_DAY, NOW_HOUR = 4, 18             # Friday 18:00 (the week starts on Monday)
NOW_SLOT = NOW_DAY * 24 * SPH + NOW_HOUR * SPH
PROFILE = NOW_HOUR                    # weekday profile = hour of day
FARE_PER_KM = 20.0                    # toy money utility, Rs per km
FREE_KMH = 24.0                       # free-flow speed of the toy roads
PEAK_C = 1.3                          # congestion multiplier at 17:00-20:59 on weekdays
PEAK_HOURS = (17, 18, 19, 20)
DISPATCH_BELIEF_C = 1.1               # leakage concept: what last week's traffic said
TRIP_KM = 6.0
INTRA_KM = 0.5
GROUP_NAMES = {0: "full-time", 1: "part-time", 2: "in-between"}

# toy map: node id, name
PLACES = ["MG Road", "Koramangala", "Shivajinagar", "Trinity Circle", "Cox Town"]
PICKUP, DROPOFF = 0, 1
# distance from each node to MG Road (km)
TO_PICKUP = {2: 2.0, 3: 1.2, 4: 3.5}

# the three candidates (thesis example) and a small background fleet:
# (key, name, group, hours online this week, earned this week, busy hours, trips, node)
PERSONAS = [
    ("ramesh", "Ramesh", 0, 40, 4000.0, 24.0, 33, 2),
    ("suresh", "Suresh", 1, 10, 2000.0, 8.0, 16, 3),
    ("mohan", "Mohan", 1, 8, 600.0, 2.0, 5, 4),
]
BACKGROUND = [   # (group, hours, earned, busy hours, trips)
    (0, 44, 4200.0, 27.0, 34), (0, 48, 4500.0, 29.0, 37), (0, 52, 4800.0, 31.0, 39),
    (0, 42, 4100.0, 26.0, 33), (0, 46, 4300.0, 28.0, 35),
    (1, 12, 2100.0, 9.5, 17), (1, 15, 2600.0, 12.0, 21), (1, 9, 1500.0, 7.0, 12),
    (1, 18, 3000.0, 14.0, 24),
]

ALGO_ORDER = ["nearest", "greedy_eff", "hungarian", "greedy", "reassign", "laf", "brp",
              "kang", "ours", "ours_hungarian", "nash_hours", "maxmin_rate"]
LEARNED = ("brp", "kang", "ours", "ours_hungarian")
UNTRAINED_NOTE = "Future value is 0 in this toy because the table is untrained."


# --------------------------------------------------------------------------
# the toy world
# --------------------------------------------------------------------------
def _distances() -> np.ndarray:
    K = len(PLACES)
    to0 = np.zeros(K)
    to0[DROPOFF] = TRIP_KM
    for node, km in TO_PICKUP.items():
        to0[node] = km
    D = to0[:, None] + to0[None, :]           # anything else goes via MG Road
    np.fill_diagonal(D, INTRA_KM)
    return D.astype(np.float32)


def _travel_time(D: np.ndarray, peak_c: float):
    from ltf.data.traveltime import TravelTime

    K, P = len(D), 48
    c = np.ones((K, K, P), np.float32)
    for h in PEAK_HOURS:
        c[:, :, h] = peak_c
    tau_bar = (D * 60.0 / FREE_KMH).astype(np.float32)
    tau = (tau_bar[:, :, None] * c).astype(np.float32)
    mult = c[0, 0].astype(np.float32)
    prof = np.array([(w, h) for w in (0, 1) for h in range(24)], np.int8)
    return TravelTime(tau=tau, tau_bar=tau_bar, c=c, level=np.zeros((K, K, P), np.int8),
                      n_obs=np.zeros((K, K, P), np.int32),
                      city_speed=(FREE_KMH / mult).astype(np.float32), city_mult=mult,
                      profiles=prof)


def _graph(D: np.ndarray):
    from ltf.data.graph import RoadGraph

    K = len(D)
    return RoadGraph(dist=D, direct=D.copy(), source=np.zeros((K, K), np.int8),
                     n_obs=np.zeros((K, K), np.int32),
                     intra=np.full(K, INTRA_KM, np.float32),
                     lat=np.zeros(K, np.float32), lon=np.zeros(K, np.float32))


def _row(blocks, T: int) -> np.ndarray:
    r = np.zeros(T, bool)
    for a, b in blocks:
        r[a:b] = True
    return r


def _shifts(group: int, hours: float, key: str | None) -> list[tuple[int, int]]:
    """Online slots this week, as blocks; their total is exactly `hours`."""
    total = int(round(hours * SPH))
    day = 24 * SPH
    if key == "mohan":                        # all of today from 10:00
        return [(NOW_SLOT - total, NOW_SLOT)]
    if group == 0:                            # weekday day shifts ending at 18:00
        lens = [len(x) for x in np.array_split(np.arange(total), 5)]
        return [(d * day + 18 * SPH - n, d * day + 18 * SPH) for d, n in enumerate(lens)]
    lens = [len(x) for x in np.array_split(np.arange(total), 4)]   # four evenings
    return [(d * day + 18 * SPH, d * day + 18 * SPH + n) for d, n in enumerate(lens)]


@dataclass
class ToyWorld:
    """Everything a policy needs to decide the Learn situation."""

    cfg: object
    cfg_paper: object
    scenario: object
    ctx: object
    state: object
    result: object
    omegas: dict
    utility: object
    utility_paper: object
    utility_dispatch: object
    names: list
    keys: list
    group: np.ndarray
    hours: np.ndarray
    earned: np.ndarray
    busy_hours: np.ndarray
    trips: np.ndarray
    candidates: np.ndarray      # global driver ids of the three candidates
    cand_nodes: np.ndarray

    @property
    def n(self) -> int:
        return len(self.names)


def toy_world() -> ToyWorld:
    """Build the Learn situation from research objects. Deterministic."""
    from ltf.config import Config
    from ltf.methods.base import calibrate_omegas
    from ltf.sim.drivers import DriverPopulation
    from ltf.sim.env import EpisodeResult, SlotContext
    from ltf.utility import UtilityModel

    from ..bundle import shift_starts
    from ..sim import people

    cfg = Config()
    cfg.utility.unit = "money"
    cfg.utility.mode = "time_aware"
    cfg.time.slot_minutes = SLOT_MIN

    bg_names = people.driver_names("bengaluru", len(BACKGROUND), "India")
    rows = [(None, bg_names[i], g, h, e, b, t, PICKUP)
            for i, (g, h, e, b, t) in enumerate(BACKGROUND)]
    rows += [(k, nm, g, h, e, b, t, node) for k, nm, g, h, e, b, t, node in PERSONAS]
    keys = [r[0] for r in rows]
    names = [r[1] for r in rows]
    group = np.array([r[2] for r in rows], np.int8)
    earned = np.array([r[4] for r in rows], float)
    busy_h = np.array([r[5] for r in rows], float)
    trips = np.array([r[6] for r in rows], np.int32)
    n, T = len(rows), NOW_SLOT

    online = np.stack([_row(_shifts(r[2], r[3], r[0]), T) for r in rows])
    starts = shift_starts(online)
    slot_h = SLOT_MIN / 60.0
    hours = online.sum(axis=1) * slot_h
    drivers = DriverPopulation(
        group=group, archetype=np.zeros(n, np.int8), target_hours=hours.astype(np.float32),
        home_node=np.array([r[7] for r in rows], np.int16), online=online,
        shift_start=starts, n_shifts=starts.sum(axis=1).astype(np.int32), slot_hours=slot_h)
    busy = np.round(busy_h * SPH).astype(np.int32)

    # a toy week of results, to calibrate the fairness weights as the app does
    a_drv = np.repeat(np.arange(n), trips)
    a_u = np.concatenate([np.full(t, e / t) for e, t in zip(earned, trips)])
    a_occ = np.concatenate([[len(x) for x in np.array_split(np.arange(b), t)]
                            for b, t in zip(busy, trips)]).astype(np.int32)
    res = EpisodeResult(
        cum_utility=earned.copy(), busy_slots=busy.copy(),
        online_slots=drivers.online_slots.copy(), n_trips=trips.copy(), group=group.copy(),
        online_hours=drivers.online_hours.astype(float), assign_req=np.arange(len(a_drv)),
        assign_drv=a_drv.astype(np.int32), assign_slot=np.zeros(len(a_drv), np.int32),
        assign_utility=a_u, assign_occupancy=a_occ, n_requests=len(a_drv),
        n_servable=len(a_drv), busy_by_slot=np.zeros(T, np.int32),
        online_by_slot=online.sum(axis=0).astype(np.int32), method="toy week")
    om = {k: float(v) for k, v in calibrate_omegas(res, drivers, cfg).items()}
    cfg.fairness.omega = om["omega_total"]
    cfg.fairness.omega_rate = om["omega_rate"]
    cfg.fairness.omega_util = om["omega_util"]

    D = _distances()
    graph = _graph(D)
    tt = _travel_time(D, PEAK_C)
    um = UtilityModel(cfg, graph, tt, fare_per_km=FARE_PER_KM)
    cfg_paper = copy.deepcopy(cfg)
    cfg_paper.utility.mode = "paper"
    um_paper = UtilityModel(cfg_paper, graph, tt, fare_per_km=FARE_PER_KM)
    um_disp = UtilityModel(cfg, graph, _travel_time(D, DISPATCH_BELIEF_C),
                           fare_per_km=FARE_PER_KM)

    timeline = SimpleNamespace(slot_minutes=SLOT_MIN, slot_hours=slot_h, n_slots=T)
    scenario = SimpleNamespace(cfg=cfg, timeline=timeline, drivers=drivers, graph=graph,
                               tt=tt, utility=um, n_nodes=len(PLACES), requests=None,
                               demand=None, offered_load=float("nan"))

    cand = np.array([keys.index(k) for k, *_ in PERSONAS])
    cnode = np.array([p[7] for p in PERSONAS], np.int32)
    G = cnode[None, :]
    O = np.full((1, len(cand)), PICKUP)
    Dd = np.full((1, len(cand)), DROPOFF)
    online_slots = drivers.online_slots.astype(np.int32)
    ctx = SlotContext(
        t=NOW_SLOT, profile=PROFILE, req_idx=np.array([0]),
        req_o=np.array([PICKUP], np.int32), req_d=np.array([DROPOFF], np.int32),
        drv_idx=cand, drv_node=cnode, utility=um.utility(G, O, Dd, PROFILE),
        occupancy=um.occupancy_slots(G, O, Dd, PROFILE), feasible=um.feasible(G, O),
        cum_utility=earned.copy(), busy_slots=busy.copy(),
        online_so_far=online_slots.copy(), n_trips=trips.copy(), group=group.copy(),
        online_total=online_slots.copy())
    state = R.FleetState(cum_utility=earned.copy(), busy_slots=busy.astype(float),
                         online_slots_total=online_slots.copy(),
                         online_hours_total=hours.astype(float), group=group.copy(),
                         n_trips=trips.copy(), online_so_far=online_slots.copy())
    return ToyWorld(cfg=cfg, cfg_paper=cfg_paper, scenario=scenario, ctx=ctx, state=state,
                    result=res, omegas=om, utility=um, utility_paper=um_paper,
                    utility_dispatch=um_disp, names=names, keys=keys, group=group,
                    hours=hours.astype(float), earned=earned, busy_hours=busy / SPH,
                    trips=trips, candidates=cand, cand_nodes=cnode)


def run_rule(algo_id: str, w: ToyWorld):
    """(policy, explanation rows, chosen driver id) for one rule on the toy."""
    pol = R.make_policy(algo_id, w.cfg, w.scenario, allow_untrained=True)
    pol.reset(w.scenario)
    R.resync(pol, w.state)
    rows = R.explain(pol, w.ctx, 0)
    probe = copy.deepcopy(pol)                # assign moves trackers; keep `pol` as it was
    pairs = probe.assign(w.ctx)
    chosen = int(w.ctx.drv_idx[pairs[0, 1]]) if len(pairs) else None
    return pol, rows, chosen


# --------------------------------------------------------------------------
# formatting
# --------------------------------------------------------------------------
def _rs(x: float) -> str:
    """Money in rupees: ₹4,000 / ₹61.11 / -₹21.66."""
    sign = "-" if x < 0 else ""
    a = abs(float(x))
    if a >= 1000 or abs(a - round(a)) < 0.005:
        return f"{sign}{CURRENCY}{a:,.0f}"
    return f"{sign}{CURRENCY}{a:,.2f}"


def _rate(x: float) -> str:
    return f"{CURRENCY}{float(x):,.0f}/h"


def _km(x: float) -> str:
    return f"{float(x):.1f} km"


def _num(x: float, d: int = 3) -> str:
    return f"{float(x):,.{d}f}"


def _hrs(x: float) -> str:
    x = float(x)
    return f"{x:.0f} h" if abs(x - round(x)) < 1e-9 else f"{x:.1f} h"


def _clean(x):
    """numpy -> plain Python, so the payload is JSON-ready."""
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, (np.bool_, bool)):
        return bool(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        return float(x)
    if isinstance(x, np.ndarray):
        return _clean(x.tolist())
    return x


# --------------------------------------------------------------------------
# facts about the situation (all computed)
# --------------------------------------------------------------------------
@dataclass
class Facts:
    w: ToyWorld
    cand: list              # one dict per candidate, situation order
    by_id: dict             # driver id -> candidate dict
    fleet: dict


def _facts(w: ToyWorld) -> Facts:
    from ltf.metrics.fairness import decompose_variance

    ctx, um, ump = w.ctx, w.utility, w.utility_paper
    p = ctx.profile
    rate = w.earned / w.hours
    util = w.busy_hours / w.hours
    cand = []
    for col, gid in enumerate(w.candidates):
        g, s, d = int(ctx.drv_node[col]), PICKUP, DROPOFF
        cand.append({
            "id": int(gid), "key": w.keys[gid], "name": w.names[gid],
            "group": int(w.group[gid]), "group_name": GROUP_NAMES[int(w.group[gid])],
            "place": PLACES[g], "pickup_km": float(um.pickup_km(g, s)),
            "pickup_min": float(um.travel_min(g, s, p)),
            "trip_km": float(w.scenario.graph.dist[s, d]),
            "trip_min": float(um.travel_min(s, d, p)),
            "occupancy_slots": int(ctx.occupancy[0, col]),
            "hours_week": float(w.hours[gid]), "earned_week": float(w.earned[gid]),
            "rate": float(rate[gid]), "busy_hours": float(w.busy_hours[gid]),
            "idle_hours": float(w.hours[gid] - w.busy_hours[gid]),
            "busy_share": float(util[gid]), "trips": int(w.trips[gid]),
            "trip_value": float(um.trip_value(s, d, p)),
            "deadhead_cost": float(um.deadhead_cost(g, s, p)),
            "value": float(ctx.utility[0, col]),
            "value_paper": float(ump.utility(g, s, d, p)),
            "value_dispatch": float(w.utility_dispatch.utility(g, s, d, p)),
        })
    by_id = {c["id"]: c for c in cand}
    tot, win, btw = decompose_variance(rate, w.group)
    ut, uw, ub = decompose_variance(util, w.group)
    ft, pt = w.group == 0, w.group == 1
    fleet = {
        "n_drivers": int(w.n), "n_full_time": int(ft.sum()), "n_part_time": int(pt.sum()),
        "mean_total": float(w.earned.mean()), "mean_rate": float(rate.mean()),
        "fleet_rate": float(w.earned.sum() / w.hours.sum()),
        "rate_ft": float(rate[ft].mean()), "rate_pt": float(rate[pt].mean()),
        "rate_ratio": float(rate[pt].mean() / rate[ft].mean()),
        "total_var": float(np.var(w.earned)), "rate_var": float(tot),
        "rate_within": float(win), "rate_between": float(btw),
        "util_mean": float(util.mean()), "util_var": float(ut), "util_within": float(uw),
        "util_between": float(ub),
        "drivers": [{"id": int(i), "name": w.names[i], "group": int(w.group[i]),
                     "hours": float(w.hours[i]), "earned": float(w.earned[i]),
                     "rate": float(rate[i]), "busy_share": float(util[i]),
                     "trips": int(w.trips[i]), "candidate": bool(i in set(w.candidates))}
                    for i in range(w.n)],
    }
    return Facts(w=w, cand=cand, by_id=by_id, fleet=fleet)


def _base(f: Facts, gid: int, chosen) -> dict:
    c = f.by_id[gid]
    return {"driver_id": gid, "name": c["name"], "group": c["group"],
            "group_name": c["group_name"], "chosen": bool(gid == chosen)}


def _score_rows(f: Facts, rows: list, chosen, keys=()) -> list[dict]:
    """The registry's explanation, one row per candidate, best first."""
    out = []
    for r in rows:
        gid = r["driver_id"]
        c = f.by_id[gid]
        row = _base(f, gid, chosen)
        row.update({"pickup_km": c["pickup_km"], "trip_value": c["value"],
                    "value": r["value"], "pay_penalty": r["pay_penalty"],
                    "pay_within": r["pay_within"], "pay_between": r["pay_between"],
                    "access_penalty": r["access_penalty"], "future": r["future"],
                    "score": r["score"]})
        for k in keys:
            row[k] = r.get(k, c.get(k))
        out.append(row)
    return out


def _cand_rows(f: Facts, chosen, keys) -> list[dict]:
    out = []
    for c in f.cand:
        row = _base(f, c["id"], chosen)
        row.update({k: c[k] for k in keys})
        out.append(row)
    return out


def _step(title: str, text: str, rows=None) -> dict:
    return {"title": title, "text": text, "rows": rows or []}


def _row_of(rows: list, gid) -> dict:
    return next(r for r in rows if r["driver_id"] == gid)


def _others(f: Facts, gid) -> list[dict]:
    return [c for c in f.cand if c["id"] != gid]


# --------------------------------------------------------------------------
# what each rule is (plain English; no numbers here)
# --------------------------------------------------------------------------
TEXT = {
    "nearest": {
        "how": "Sends the free driver who is closest to the pickup. Requests are served in "
               "the order they arrive, and each takes the nearest driver still free. It "
               "looks at nothing else: not what the trip is worth, not what anyone has earned.",
        "formula": "choose j = argmin_j Geo(g_j, s_r)    (ties: the higher value u_rj)",
        "strengths": ["Very simple and fast.", "Short pickup times for riders.",
                      "Easy to explain to drivers."],
        "weaknesses": ["Ignores what the trip is worth: it will send a driver on a "
                       "loss-making trip.",
                       "No fairness: drivers parked in busy areas get most of the work.",
                       "Request by request, so it can block better pairings in the same batch."],
        "paper": "Used in practice (early taxi and ride-hailing dispatch).",
    },
    "greedy_eff": {
        "how": "Scores every free driver-request pair by its value (what the driver earns "
               "minus the cost of driving empty to the pickup, adjusted for traffic) and "
               "repeatedly takes the best remaining pair. It stops when no pair is worth "
               "anything. It is the paper's greedy baseline with the fairness term switched off.",
        "formula": "repeat: take (i, j) = argmax u_ij over free pairs; stop when max u_ij <= 0",
        "strengths": ["Fast and simple.", "High value in every batch.",
                      "Never sends a driver on a trip worth nothing."],
        "weaknesses": ["No fairness: the same well-placed drivers keep winning.",
                       "Greedy order can miss a better total (see the matching concept)."],
        "paper": "Used in practice; the 'w/o fairness' ablation in Kang et al., ECML PKDD 2024.",
    },
    "hungarian": {
        "how": "Collects the requests of a batch and solves the assignment problem: the set "
               "of driver-request pairs with the largest total value, each request and each "
               "driver used at most once. FairFare uses the Hungarian (Kuhn-Munkres) method "
               "and keeps only pairs with a positive value.",
        "formula": "max sum_ij u_ij * x_ij   subject to  sum_j x_ij <= 1,  sum_i x_ij <= 1,  "
                   "x_ij in {0, 1},  only pairs with u_ij > 0",
        "strengths": ["Best possible total value for each batch.",
                      "Exact, and fast for batches of this size.",
                      "The standard batch dispatch method in industry."],
        "weaknesses": ["Still no fairness.",
                       "Optimal per batch only: it does not plan for later batches.",
                       "Waiting to form a batch adds a little delay."],
        "paper": "H. W. Kuhn, 'The Hungarian method for the assignment problem', Naval "
                 "Research Logistics Quarterly, 1955. Used for batch dispatch in practice.",
    },
    "greedy": {
        "how": "The paper's Greedy baseline. A pair's score is its value minus a fairness "
               "penalty: lambda times omega times how much the trip would change the "
               "variance of drivers' weekly totals. Drivers below the average total get a "
               "bonus, drivers above it a penalty; pairs are then taken greedily.",
        "formula": "score_ij = u_ij - lambda * omega * dVar(o | j earns u_ij)",
        "strengths": ["Adds fairness with one simple penalty.", "Fast.",
                      "The variance change is computed exactly, in constant time."],
        "weaknesses": ["Fair means equal weekly totals, blind to hours worked (Gap 1b).",
                       "Ignores whether drivers get work at all (Gap 2).",
                       "Myopic: no view of the future."],
        "paper": "Greedy baseline of Y. Kang, J. Chan, W. Shao, F. D. Salim, C. Leckie, "
                 "'Long-term Fairness in Ride-Hailing Platform', ECML PKDD 2024.",
    },
    "reassign": {
        "how": "Two stages. First the best matching on value alone. Then it tries to move "
               "each trip to a worse-off driver, if that lowers the variance of weekly totals "
               "and the value given up stays within 15% of the batch's total value. The "
               "original method lifts the lowest income; the paper (and FairFare) use the "
               "variance of totals instead.",
        "formula": "stage 1: max sum u_ij x_ij;   stage 2: move i from j to j' if "
                   "dVar(o | j') < dVar(o | j) and total value lost <= 0.15 * sum u",
        "strengths": ["Efficiency is protected by an explicit budget.",
                      "Easy to reason about: the best answer, then bounded fixes."],
        "weaknesses": ["Fairness is still equal weekly totals.",
                       "Only small moves inside one batch, no long-term view.",
                       "Checks many swaps, so it is slower."],
        "paper": "N. S. Lesmana, X. Zhang, X. Bei, 'Balancing Efficiency and Fairness in "
                 "On-Demand Ridesourcing', NeurIPS 2019.",
    },
    "laf": {
        "how": "Re-weights every driver-request pair before matching: its value minus its "
               "fairness effect on weekly totals (the original also adds a learned value of "
               "where the driver ends up). Then it solves the optimal matching on these "
               "weights, so fairness enters through the weights and the matching is exact.",
        "formula": "w_ij = u_ij - lambda * omega * dVar(o | j earns u_ij)  [+ V(d_i)];  "
                   "then max sum w_ij x_ij",
        "strengths": ["Optimal matching instead of greedy.",
                      "Value and fairness traded off in a single weight."],
        "weaknesses": ["Fairness on weekly totals (Gap 1b).", "No access fairness (Gap 2).",
                       "Runs here without learned node values (no LAF table is trained)."],
        "paper": "D. Shi, Y. Tong, Z. Zhou, B. Song, W. Lv, Q. Yang, 'Learning to Assign: "
                 "Towards Fair Task Assignment in Large-Scale Ride Hailing', KDD 2021.",
    },
    "brp": {
        "how": "A learned dispatcher. It keeps a table of how much each (time, place, "
               "fairness bucket) is worth, learned by reinforcement learning on the training "
               "week. A pair's score is its value minus the weekly-totals penalty plus the "
               "change in learned value. It is trained without any forecast of future demand.",
        "formula": "score = u - lambda * omega * dVar(o) + gamma^k * V(s') - V(s)",
        "strengths": ["Looks ahead: values where a trip leaves the driver.",
                      "Fairness is part of the score."],
        "weaknesses": ["Fair means equal weekly totals.",
                       "No view of future demand patterns.",
                       "Needs training; untrained it behaves like the paper's Greedy."],
        "paper": "N. Raman, S. Shah, J. P. Dickerson, 'Data-Driven Methods for Balancing "
                 "Fairness and Efficiency in Ride-Pooling', IJCAI 2021.",
    },
    "kang": {
        "how": "The base paper's method (multi-objective multi-agent Q-learning). Same score "
               "as Balance Ride-Pooling (value minus the weekly-totals penalty plus learned "
               "future value), but the table is also trained on forecast demand, so it "
               "anticipates where requests will appear. Fair means equal weekly totals, "
               "whatever the hours.",
        "formula": "score = u - lambda * omega * dVar(o) + gamma^k * V(s') - V(s),  "
                   "V trained on real + forecast weeks",
        "strengths": ["Long-term: learns where trips pay off later.",
                      "Uses demand prediction.", "Fairness over the whole week."],
        "weaknesses": ["Blind to hours: a 40 h and a 10 h driver on equal totals count as "
                       "fair (Gap 1b).",
                       "Ignores idle time (Gap 2).",
                       "The paper's utility has no traffic (Gap 1a)."],
        "paper": "Y. Kang, J. Chan, W. Shao, F. D. Salim, C. Leckie, 'Long-term Fairness in "
                 "Ride-Hailing Platform', ECML PKDD 2024 (arXiv:2407.17839).",
    },
    "ours": {
        "how": "FairFare, the thesis's method. The same learned machinery as Kang et al., but "
               "fairness is about pay per hour, split into a within-group and a "
               "between-group part (full-time vs part-time), plus a penalty for unequal "
               "access to work (busy share). The value is traffic-aware, so a trip in a jam "
               "is worth less.",
        "formula": "score = u - omega_rate * (lambda_w * dVar_within(rho) + lambda_b * "
                   "dVar_between(rho)) - lambda_nu * omega_util * dVar(nu) + gamma^k * V(s') "
                   "- V(s),  rho = o / H,  nu = busy / online",
        "strengths": ["Fair per hour worked, not per week (Gap 1b).",
                      "Its own weight on the full-time / part-time gap.",
                      "Rewards giving work to idle drivers (Gap 2).",
                      "Traffic-aware value (Gap 1a)."],
        "weaknesses": ["More weights to set (lambda_w, lambda_b, lambda_nu and the omegas).",
                       "Needs training.",
                       "Picks pairs one by one inside a batch (see FairFare + optimal "
                       "matching)."],
        "paper": "This thesis: Kang et al. (ECML PKDD 2024) extended with Gaps 1a, 1b and 2.",
    },
    "ours_hungarian": {
        "how": "FairFare's scores, but each batch is solved as one optimal matching instead "
               "of picking pairs one by one. Every feasible pair gets its FairFare score at "
               "the start of the batch, the Hungarian method finds the set with the largest "
               "total score, and pairs scoring zero or less are dropped.",
        "formula": "max sum score_ij * x_ij over pairs with score_ij > 0  "
                   "(score_ij = FairFare's score at the start of the batch)",
        "strengths": ["Best total FairFare score per batch.",
                      "Same learned table as FairFare, no extra training.",
                      "The industry pattern: learned values plus matching."],
        "weaknesses": ["Scores are fixed at the start of the batch, so two trips to the "
                       "same group are not seen adding up.",
                       "A little slower than picking greedily."],
        "paper": "Learned values + Kuhn-Munkres matching, as in Z. Xu et al., 'Large-Scale "
                 "Order Dispatch in On-Demand Ride-Hailing Platforms: A Learning and "
                 "Planning Approach', KDD 2018.",
    },
    "nash_hours": {
        "how": "Maximises Nash welfare: the hours-weighted sum of the logarithm of every "
               "driver's pay per hour. Because of the logarithm, the same trip adds more "
               "welfare for a driver who earns less per hour. Each batch is solved as the "
               "matching with the largest total welfare gain.",
        "formula": "W = sum_j h_j * log(o_j / h_j + kappa);   gain_ij = h_j * log(1 + u_ij / "
                   "(o_j + kappa * h_j));   kappa = 10% of the fleet's pay per hour",
        "strengths": ["Balances value and fairness with no weights to tune.",
                      "Hours-aware by construction.",
                      "Scale-free: doubling every price does not change a choice."],
        "weaknesses": ["No term for idle drivers (access).",
                       "kappa is a smoothing choice.", "Myopic: no learned future."],
        "paper": "Nash social welfare (M. Kaneko, K. Nakamura, 'The Nash Social Welfare "
                 "Function', Econometrica, 1979); the hours weights are FairFare's variant.",
    },
    "maxmin_rate": {
        "how": "Helps the worst-off first. For each request it keeps the drivers whose value "
               "is within 25% of the best on offer, then sends the one with the lowest pay "
               "per hour so far. The 25% budget stops it from sending a far-away driver on "
               "a near-worthless trip.",
        "formula": "among j with u_rj >= 0.75 * max_j u_rj and u_rj > 0:  "
                   "choose argmin_j o_j / max(h_j, 1 h)",
        "strengths": ["Directly lifts the lowest pay per hour.", "Simple to explain.",
                      "The value lost on each trip is bounded."],
        "weaknesses": ["Request by request, no matching.",
                       "The budget can block it (as in this example).",
                       "Ignores the group structure and idle time."],
        "paper": "Max-min (Rawlsian) fairness, J. Rawls, A Theory of Justice, 1971; also "
                 "the native objective of REASSIGN (Lesmana et al., NeurIPS 2019).",
    },
}


# --------------------------------------------------------------------------
# small computed examples shared by steps and concepts
# --------------------------------------------------------------------------
def _matching_example(w: ToyWorld) -> dict:
    """Two requests, two drivers: greedy vs the Hungarian method, run for real."""
    from ltf.sim.env import SlotContext

    u = np.array([[10.0, 8.0], [7.0, 1.0]]) * 10.0
    n = w.n
    ctx = SlotContext(
        t=NOW_SLOT, profile=PROFILE, req_idx=np.arange(2), req_o=np.zeros(2, np.int32),
        req_d=np.ones(2, np.int32), drv_idx=np.array([0, 1]), drv_node=np.zeros(2, np.int32),
        utility=u, occupancy=np.full((2, 2), 4, np.int32), feasible=np.ones((2, 2), bool),
        cum_utility=w.earned.copy(), busy_slots=np.zeros(n, np.int32),
        online_so_far=w.ctx.online_so_far.copy(), n_trips=w.trips.copy(),
        group=w.group.copy(), online_total=w.ctx.online_total.copy())
    out = {"values": u.tolist(), "requests": ["Request A", "Request B"],
           "drivers": ["Driver 1", "Driver 2"]}
    for algo in ("greedy_eff", "hungarian"):
        pol = R.make_policy(algo, w.cfg, w.scenario)
        pol.reset(w.scenario)
        pairs = pol.assign(ctx)
        out[algo] = {"pairs": [[int(i), int(j)] for i, j in pairs],
                     "total": float(sum(u[i, j] for i, j in pairs))}
    return out


def _pairs_text(ex: dict, algo: str) -> str:
    parts = [f"{ex['requests'][i]} to {ex['drivers'][j]} ({_rs(ex['values'][i][j])})"
             for i, j in ex[algo]["pairs"]]
    return " and ".join(parts)


def _penalty_word(x: float) -> str:
    return f"a bonus of {_rs(-x)}" if x < 0 else f"a penalty of {_rs(x)}"


def _list(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


# --------------------------------------------------------------------------
# per-rule worked steps and verdicts (numbers from the policy objects)
# --------------------------------------------------------------------------
def _value_step(f: Facts, chosen) -> dict:
    um = f.w.utility
    c_trip = float(um.c(PICKUP, DROPOFF, PROFILE))
    c_pick = float(um.c(f.w.cand_nodes[0], PICKUP, PROFILE))
    c0 = f.cand[0]
    return _step(
        "What the trip is worth to each driver",
        f"Value = fare for the ride minus the cost of the empty drive to the pickup, both "
        f"adjusted for traffic (time-aware utility). The ride is {_km(c0['trip_km'])} at "
        f"{_rs(FARE_PER_KM)}/km and the roads are {c_trip:.1f}x slower than usual, so it is "
        f"worth {_rs(c0['trip_value'])}; the empty drive costs {_rs(FARE_PER_KM)}/km x "
        f"pickup km x {c_pick:.1f}.",
        _cand_rows(f, chosen, ("place", "pickup_km", "pickup_min", "trip_value",
                               "deadhead_cost", "value", "value_paper")))


def _rank_text(rows: list, f: Facts, fmt=_rs) -> str:
    return _list([f"{f.by_id[r['driver_id']]['name']} {fmt(r['score'])}" for r in rows])


def _steps_nearest(f, pol, rows, chosen, ex):
    c = f.by_id[chosen]
    steps = [
        _step("How far is each driver?",
              f"Nearest driver ranks the free drivers by road distance to the pickup at "
              f"{PLACES[PICKUP]}. Its score is minus the distance in km, so the closest "
              f"driver scores highest: {_rank_text(rows, f, lambda x: _num(x, 1))}.",
              _score_rows(f, rows, chosen)),
        _step("Decision",
              f"{c['name']} is the closest ({_km(c['pickup_km'])}) and gets the ride. The rule "
              f"never looks at what the trip is worth ({_rs(c['value'])} for him) or at "
              f"anyone's earnings or hours.", _cand_rows(f, chosen, ("pickup_km", "value"))),
    ]
    verdict = (f"Nearest driver sends {c['name']}, the closest at {_km(c['pickup_km'])}; "
               f"value, earnings and hours play no part.")
    return steps, verdict


def _steps_value_only(f, pol, rows, chosen, ex, algo):
    c = f.by_id[chosen]
    others = _list([f"{o['name']} {_rs(o['value'])}" for o in _others(f, chosen)])
    if algo == "greedy_eff":
        last = _step("Decision",
                     f"It takes the best pair: {c['name']} at {_rs(c['value'])}. With one "
                     f"request there is nothing more to match.")
        verdict = (f"Greedy, value only sends {c['name']}: his pairing is worth the most "
                   f"({_rs(c['value'])}, against {others}).")
    else:
        last = _step("Solve the matching",
                     f"With one request the optimal matching is simply the most valuable "
                     f"pair, {c['name']} at {_rs(c['value'])}. With several requests it can "
                     f"beat greedy: in the matching example it finds "
                     f"{_rs(ex['hungarian']['total'])} where greedy gets "
                     f"{_rs(ex['greedy_eff']['total'])}.")
        verdict = (f"Batch optimal matching sends {c['name']}: with a single request the "
                   f"best matching is the most valuable pair ({_rs(c['value'])}, against "
                   f"{others}).")
    steps = [_value_step(f, chosen),
             _step("Score", "The score is the value itself; there is no fairness term.",
                   _score_rows(f, rows, chosen)),
             last]
    return steps, verdict


def _totals_step(f: Facts, chosen) -> dict:
    mean = f.fleet["mean_total"]
    rows = _cand_rows(f, chosen, ("earned_week", "hours_week", "rate"))
    for r in rows:
        r["vs_average_total"] = f.by_id[r["driver_id"]]["earned_week"] - mean
    return _step(
        "Weekly totals",
        f"The paper's fairness is the variance of weekly totals over all "
        f"{f.fleet['n_drivers']} drivers (average {_rs(mean)}). Hours online do not appear: "
        f"a driver below the average total gets a bonus, one above it a penalty.", rows)


def _penalty_text(f: Facts, rows: list) -> str:
    mean = f.fleet["mean_total"]
    parts = []
    for r in rows:
        c = f.by_id[r["driver_id"]]
        side = "below" if c["earned_week"] < mean else "above"
        parts.append(f"{c['name']} ({_rs(c['earned_week'])}, {side} average) gets "
                     f"{_penalty_word(r['pay_penalty'])}")
    return "; ".join(parts) + "."


def _totals_verdict(f: Facts, label: str, chosen, rows) -> str:
    c = f.by_id[chosen]
    r = _row_of(rows, chosen)
    mean = f.fleet["mean_total"]
    if c["earned_week"] < mean and r["pay_penalty"] < 0:
        why = (f"his weekly total ({_rs(c['earned_week'])}) is below the fleet average "
               f"({_rs(mean)}), so equal weekly totals favour him")
    else:
        why = f"value plus the totals term gives him the top score ({_rs(r['score'])})"
    # the blind spot: someone with a larger total but a lower pay per hour
    blind = [o for o in _others(f, chosen)
             if o["rate"] < c["rate"] and o["earned_week"] > c["earned_week"]]
    lower = blind or [o for o in _others(f, chosen) if o["rate"] < c["rate"]]
    tail = ""
    if lower:
        lo = min(lower, key=lambda o: o["rate"])
        tail = (f", although at {_rate(c['rate'])} he already earns "
                f"{c['rate'] / lo['rate']:.1f}x as much per hour as {lo['name']} "
                f"({_rate(lo['rate'])})")
        if blind:
            tail += ", who has the larger weekly total"
    return f"{label} sends {c['name']}: {why}{tail}."


def _steps_greedy(f, pol, rows, chosen, ex):
    c = f.by_id[chosen]
    r = _row_of(rows, chosen)
    steps = [
        _totals_step(f, chosen),
        _step("Score = value - fairness penalty",
              f"Penalty = lambda x omega x change in Var(weekly totals), with lambda = "
              f"{pol.lam:g} and omega = {pol.omega:.4g}. " + _penalty_text(f, rows),
              _score_rows(f, rows, chosen)),
        _step("Decision", f"{c['name']} has the highest score ({_rs(r['score'])}) and gets "
                          f"the ride."),
    ]
    return steps, _totals_verdict(f, "The paper's Greedy", chosen, rows)


def _steps_reassign(f, pol, rows, chosen, ex):
    from ltf.methods.classical import _hungarian

    ctx = f.w.ctx
    base = _hungarian(ctx.utility, ctx.feasible)
    i0, j0 = base[0]
    g0 = int(ctx.drv_idx[j0])
    u0 = float(ctx.utility[i0, j0])
    budget = pol.budget * max(u0, 0.0)
    d_now = pol._tr.delta_total(g0, u0)
    table = []
    for col, gid in enumerate(ctx.drv_idx):
        gid = int(gid)
        u = float(ctx.utility[0, col])
        row = _base(f, gid, chosen)
        loss = max(u0 - u, 0.0)
        d = pol._tr.delta_total(gid, u)
        row.update({"value": u, "value_given_up": loss, "budget": budget,
                    "within_budget": bool(gid == g0 or loss <= budget),
                    "var_change_totals": float(d),
                    "lowers_variance": bool(gid != g0 and d < d_now - 1e-12)})
        table.append(row)
    e = f.by_id[g0]
    alts = [r for r in table if r["driver_id"] != g0]
    alt_text = "; ".join(
        f"{r['name']}: gives up {_rs(r['value_given_up'])} "
        f"({'within' if r['within_budget'] else 'over'} budget), variance of totals "
        f"{'lower' if r['lowers_variance'] else 'not lower'} than with {f.by_id[g0]['name']}"
        for r in alts)
    c = f.by_id[chosen]
    steps = [
        _step("Stage 1: the best matching on value",
              f"First REASSIGN solves the matching on value alone: {e['name']} "
              f"({_rs(u0)}).", _score_rows(f, rows, chosen)),
        _step("Stage 2: move the trip to a worse-off driver?",
              f"A move is allowed if it lowers the variance of weekly totals and the value "
              f"given up stays within {pol.budget:.0%} of the batch's value, "
              f"{_rs(budget)} here. {alt_text}.", table),
        _step("Decision",
              f"The trip stays with {c['name']}." if chosen == g0 else
              f"The trip moves to {c['name']}."),
    ]
    if chosen == g0:
        if not any(r["within_budget"] for r in alts):
            verdict = (f"REASSIGN keeps {c['name']}, the most valuable choice: moving the "
                       f"trip to anyone else would give up more than its {_rs(budget)} "
                       f"budget.")
        else:
            verdict = (f"REASSIGN keeps {c['name']}, the most valuable choice; no move both "
                       f"fits the {_rs(budget)} budget and lowers the variance of totals.")
    else:
        verdict = (f"REASSIGN moves the trip from {e['name']} to {c['name']}: it lowers the "
                   f"variance of weekly totals and stays within the {_rs(budget)} budget.")
    return steps, verdict


def _steps_laf(f, pol, rows, chosen, ex):
    c = f.by_id[chosen]
    r = _row_of(rows, chosen)
    steps = [
        _totals_step(f, chosen),
        _step("Re-weight every pairing",
              "Weight = value - lambda x omega x change in Var(weekly totals). No learned "
              "node values are used here (none are trained for LAF). " +
              _penalty_text(f, rows), _score_rows(f, rows, chosen)),
        _step("Optimal matching on the weights",
              f"With one request the matching takes the highest weight: {c['name']} "
              f"({_rs(r['score'])})."),
    ]
    return steps, _totals_verdict(f, "LAF", chosen, rows)


def _future_step(f, pol, rows, chosen, extra: str) -> dict:
    table = []
    for r in rows:
        k = int(r["occupancy_slots"])
        row = _base(f, r["driver_id"], chosen)
        row.update({"occupancy_slots": k, "discount": float(pol.gamma ** max(k, 1)),
                    "future": r["future"]})
        table.append(row)
    return _step(
        "Future value",
        f"The learned part adds gamma^k x V(s') - V(s): what the drop-off spot is worth "
        f"later, discounted by the k five-minute slots the trip takes (gamma = "
        f"{pol.gamma:g}), minus what the driver's current spot is worth. {extra} "
        f"{UNTRAINED_NOTE}", table)


def _steps_learned_totals(f, pol, rows, chosen, ex, algo):
    c = f.by_id[chosen]
    r = _row_of(rows, chosen)
    extra = ("Balance Ride-Pooling learns its table on the training week only, with no "
             "forecast." if algo == "brp" else
             "Kang et al. also learn from a forecast week, so in the app the table "
             "anticipates demand.")
    steps = [
        _totals_step(f, chosen),
        _step("Value - weekly-totals penalty",
              f"Penalty = lambda x omega x change in Var(weekly totals), lambda = "
              f"{pol.lam:g}, omega = {pol.omega:.4g}. " + _penalty_text(f, rows),
              _score_rows(f, rows, chosen)),
        _future_step(f, pol, rows, chosen, extra),
        _step("Decision", f"{c['name']} has the highest score ({_rs(r['score'])}) and gets "
                          f"the ride."),
    ]
    label = "Balance Ride-Pooling" if algo == "brp" else "The old rule (Kang et al.)"
    return steps, _totals_verdict(f, label, chosen, rows)


def _group_rates(f: Facts) -> dict:
    return {0: f.fleet["rate_ft"], 1: f.fleet["rate_pt"]}


def _ours_score_steps(f, pol, rows, chosen) -> list[dict]:
    gr = _group_rates(f)
    fl = f.fleet
    rate_rows = _cand_rows(f, chosen, ("hours_week", "earned_week", "rate", "busy_share"))
    for row in rate_rows:
        row["group_rate"] = gr.get(row["group"], fl["mean_rate"])
        row["rate_increase"] = f.by_id[row["driver_id"]]["value"] / row["hours_week"]
    inc = _list([f"{f.by_id[r['driver_id']]['name']} +{_rs(r['rate_increase'])}/h"
                 for r in rate_rows])
    pay_text = "; ".join(
        f"{f.by_id[r['driver_id']]['name']}: within {_rs(r['pay_within'])}, between "
        f"{_rs(r['pay_between'])}, total {_penalty_word(r['pay_penalty'])}" for r in rows)
    acc_text = "; ".join(
        f"{f.by_id[r['driver_id']]['name']} (busy {f.by_id[r['driver_id']]['busy_share']:.0%}"
        f" of {_hrs(f.by_id[r['driver_id']]['hours_week'])}) gets "
        f"{_penalty_word(r['access_penalty'])}" for r in rows)
    acc_rows = []
    for r in rows:
        c = f.by_id[r["driver_id"]]
        row = _base(f, r["driver_id"], chosen)
        row.update({"busy_share": c["busy_share"], "idle_hours": c["idle_hours"],
                    "hours_week": c["hours_week"], "access_penalty": r["access_penalty"]})
        acc_rows.append(row)
    return [
        _step("Pay per hour (Gap 1b)",
              f"FairFare's fairness quantity is pay per hour: earned this week / hours "
              f"online. Full-timers average {_rate(fl['rate_ft'])}, part-timers "
              f"{_rate(fl['rate_pt'])} ({fl['rate_ratio']:.2f}x); the fleet average is "
              f"{_rate(fl['mean_rate'])}. A trip raises a driver's pay per hour by its value "
              f"divided by his hours: {inc}.", rate_rows),
        _step("Pay penalty, within and between groups",
              f"Penalty = omega_rate x (lambda_w x change in within-group variance + "
              f"lambda_b x change in between-group variance), omega_rate = "
              f"{pol.omega_rate:.4g}, lambda_w = {pol.lam_within:g}, lambda_b = "
              f"{pol.lam_between:g}. A negative part is a bonus. {pay_text}.",
              _score_rows(f, rows, chosen)),
        _step("Access penalty (Gap 2)",
              f"Busy share = busy time / online time (fleet average "
              f"{fl['util_mean']:.0%}). Work for a driver below the average lowers the "
              f"variance of busy shares. Penalty = lambda_nu x omega_util x change in "
              f"Var(busy share), lambda_nu = {pol.lam_util:g}, omega_util = "
              f"{pol.omega_util:,.0f}. {acc_text}.", acc_rows),
        _step("Score = value - pay penalty - access penalty + future",
              f"{UNTRAINED_NOTE} Ranking: {_rank_text(rows, f)}.",
              _score_rows(f, rows, chosen, keys=("rate",))),
    ]


def _ours_verdict(f: Facts, label: str, chosen, rows) -> str:
    c = f.by_id[chosen]
    r = _row_of(rows, chosen)
    fl = f.fleet
    gr = _group_rates(f)
    bits = []
    if c["rate"] < fl["mean_rate"]:
        bits.append(f"at {_rate(c['rate'])} he earns less per hour than the fleet average "
                    f"({_rate(fl['mean_rate'])})")
    if c["group"] in gr and (1 - c["group"]) in gr and gr[c["group"]] < gr[1 - c["group"]]:
        mine, other = gr[c["group"]], gr[1 - c["group"]]
        gname = "full-timers" if c["group"] == 0 else "part-timers"
        oname = "part-timers" if c["group"] == 0 else "full-timers"
        bits.append(f"{gname} as a group earn less per hour than {oname} "
                    f"({_rate(mine)} vs {_rate(other)})")
    why = (" and ".join(bits) + ", so the trip earns him "
           + _penalty_word(r["pay_penalty"]).replace("a bonus of", "a pay bonus of")) \
        if bits else f"he has the top score ({_rs(r['score'])})"
    top = max(_others(f, chosen), key=lambda o: o["rate"])
    tr = _row_of(rows, top["id"])
    tail = ""
    if tr["pay_penalty"] > 0:
        tail = (f"; for {top['name']}, at {_rate(top['rate'])}, the same trip would cost "
                f"{_rs(tr['pay_penalty'])} in pay penalty")
    return f"{label} sends {c['name']}: {why}{tail}."


def _steps_ours(f, pol, rows, chosen, ex):
    c = f.by_id[chosen]
    r = _row_of(rows, chosen)
    steps = _ours_score_steps(f, pol, rows, chosen)
    runner = rows[1] if len(rows) > 1 and rows[0]["driver_id"] == chosen else None
    text = f"{c['name']} has the highest score ({_rs(r['score'])}) and gets the ride."
    if runner is not None:
        rc = f.by_id[runner["driver_id"]]
        text += (f" {rc['name']} is second ({_rs(runner['score'])}): value "
                 f"{_rs(runner['value'])}, pay {_penalty_word(runner['pay_penalty'])}, access "
                 f"{_penalty_word(runner['access_penalty'])}.")
    steps.append(_step("Decision", text))
    return steps, _ours_verdict(f, "FairFare", chosen, rows)


def _steps_ours_hungarian(f, pol, rows, chosen, ex):
    c = f.by_id[chosen]
    r = _row_of(rows, chosen)
    steps = [
        _step("FairFare's scores",
              f"Each feasible pair gets FairFare's score once, at the start of the batch "
              f"(value - pay penalty - access penalty + future). {UNTRAINED_NOTE}",
              _score_rows(f, rows, chosen, keys=("rate",))),
        _step("One optimal matching",
              f"The Hungarian method picks the set of pairs with the largest total score, "
              f"keeping only positive scores. With one request that is the top score: "
              f"{c['name']} ({_rs(r['score'])}). With several requests it can find a better "
              f"total than picking pairs one by one, as in the matching example "
              f"({_rs(ex['hungarian']['total'])} vs {_rs(ex['greedy_eff']['total'])})."),
    ]
    return steps, _ours_verdict(f, "FairFare + optimal matching", chosen, rows)


def _steps_nash(f, pol, rows, chosen, ex):
    c = f.by_id[chosen]
    r = _row_of(rows, chosen)
    kappa = rows[0]["kappa"]
    fl = f.fleet
    inputs = []
    for x in rows:
        row = _base(f, x["driver_id"], chosen)
        row.update({k: x[k] for k in ("hours_so_far", "earned_so_far", "rate_so_far",
                                      "kappa")})
        row["trip_value"] = x["utility"]
        inputs.append(row)
    calc = "; ".join(
        f"{f.by_id[x['driver_id']]['name']}: {_num(x['hours_so_far'], 0)} x log(1 + "
        f"{_num(x['utility'], 2)} / ({_num(x['earned_so_far'], 0)} + {_num(kappa, 2)} x "
        f"{_num(x['hours_so_far'], 0)})) = {_num(x['score'])}" for x in rows)
    unw = sorted(rows, key=lambda x: -x["gain_without_hours"])
    best_unw = f.by_id[unw[0]["driver_id"]]
    steps = [
        _step("Inputs",
              f"h = hours online so far, o = earned so far. kappa is 10% of the fleet's pay "
              f"per hour so far (all earnings / all hours): 0.1 x {_rs(fl['fleet_rate'])}/h "
              f"= {_rs(kappa)}/h.", inputs),
        _step("Welfare gain of giving each driver the trip",
              f"gain = h x log(1 + u / (o + kappa x h)). {calc}. For a small trip the gain "
              f"is about u / (pay per hour + kappa), so pay per hour decides.",
              _score_rows(f, rows, chosen, keys=("gain_without_hours", "rate_so_far",
                                                 "hours_so_far", "earned_so_far"))),
        _step("Why the hours weights matter",
              f"Without the weight h the gain would be log(1 + u / (o + kappa x h)), which "
              f"follows the weekly total: it would favour {best_unw['name']} ("
              + _list([f"{f.by_id[x['driver_id']]['name']} {_num(x['gain_without_hours'])}"
                       for x in unw]) + "). Nash welfare on pay per hour without weights is "
              "the same as on weekly totals, because sum log(o / H) = sum log(o) - sum "
              "log(H) and the hours do not depend on the dispatch."),
        _step("Decision", f"{c['name']} adds the most welfare ({_num(r['score'])}) and gets "
                          f"the ride."),
    ]
    second = rows[1] if len(rows) > 1 and rows[0]["driver_id"] == chosen else rows[0]
    s = f.by_id[second["driver_id"]]
    verdict = (f"Hours-weighted Nash welfare sends {c['name']}: the trip adds the most "
               f"welfare for him ({_num(r['score'])} vs {_num(second['score'])} for "
               f"{s['name']}) because he earns {_rate(c['rate'])} against {s['name']}'s "
               f"{_rate(s['rate'])}.")
    return steps, verdict


def _steps_maxmin(f, pol, rows, chosen, ex):
    c = f.by_id[chosen]
    floor = rows[0]["budget_floor"]
    best = max(f.cand, key=lambda x: x["value"])
    budget = _cand_rows(f, chosen, ("value",))
    for row in budget:
        x = _row_of(rows, row["driver_id"])
        row.update({"budget_floor": floor, "eligible": x["eligible"],
                    "value_given_up": 1.0 - row["value"] / best["value"]})
    elig = [f.by_id[x["driver_id"]] for x in rows if x["eligible"]]
    outs = [f.by_id[x["driver_id"]] for x in rows if not x["eligible"]]
    steps = [
        _step("Value budget",
              f"The best value on offer is {_rs(best['value'])} ({best['name']}), so only "
              f"drivers whose trip is worth at least 75% of it, {_rs(floor)}, are eligible: "
              f"{_list([e['name'] for e in elig]) or 'nobody'}.", budget),
        _step("Lowest pay per hour among the eligible",
              "Score = minus pay per hour so far (hours below 1 count as 1); drivers "
              "outside the budget rank last.",
              _score_rows(f, rows, chosen, keys=("eligible", "rate_so_far",
                                                 "hours_so_far"))),
    ]
    out_text = _list([f"{o['name']} ({_rate(o['rate'])}, worth {_rs(o['value'])}, "
                      f"{1 - o['value'] / best['value']:.0%} less)" for o in outs])
    if len(elig) == 1:
        dec = (f"Only {c['name']} is eligible, so he gets the ride at {_rate(c['rate'])}. "
               f"Out of budget: {out_text}.")
        verdict = (f"Max-min pay per hour sends {c['name']}: the 25% value budget rules out "
                   f"{out_text}, so the only eligible driver gets the ride.")
    else:
        dec = (f"Among the eligible, {c['name']} has the lowest pay per hour "
               f"({_rate(c['rate'])}) and gets the ride.")
        verdict = (f"Max-min pay per hour sends {c['name']}, the lowest pay per hour "
                   f"({_rate(c['rate'])}) among drivers within 25% of the best value.")
    steps.append(_step("Decision", dec))
    return steps, verdict


STEPS = {
    "nearest": _steps_nearest,
    "greedy_eff": lambda *a: _steps_value_only(*a, algo="greedy_eff"),
    "hungarian": lambda *a: _steps_value_only(*a, algo="hungarian"),
    "greedy": _steps_greedy,
    "reassign": _steps_reassign,
    "laf": _steps_laf,
    "brp": lambda *a: _steps_learned_totals(*a, algo="brp"),
    "kang": lambda *a: _steps_learned_totals(*a, algo="kang"),
    "ours": _steps_ours,
    "ours_hungarian": _steps_ours_hungarian,
    "nash_hours": _steps_nash,
    "maxmin_rate": _steps_maxmin,
}


# --------------------------------------------------------------------------
# concepts
# --------------------------------------------------------------------------
def _concepts(f: Facts, ex: dict, results: dict) -> list[dict]:
    from ltf.metrics.fairness import decompose_variance

    w, fl = f.w, f.fleet
    key = {c["key"]: c for c in f.cand}
    ram, sur, moh = key["ramesh"], key["suresh"], key["mohan"]
    c_now = float(w.utility.c(PICKUP, DROPOFF, PROFILE))
    c_disp = float(w.utility_dispatch.c(PICKUP, DROPOFF, PROFILE))

    # the blind spot, computed
    tot_eq = np.array([4000.0, 4000.0])
    hrs_eq = np.array([40.0, 10.0])
    rate_eq = tot_eq / hrs_eq
    var_tot_eq = float(np.var(tot_eq))
    var_rate_eq = float(np.var(rate_eq))

    # Nash: logs of rates vs logs of totals over the toy fleet
    o, h = w.earned, w.hours
    lhs = float(np.sum(np.log(o / h)))
    rhs = float(np.sum(np.log(o)) - np.sum(np.log(h)))
    nrows = {r["driver_id"]: r for r in results["nash_hours"]["rows"]}

    # max-min without the budget: lowest pay per hour among positive values
    pos = [c for c in f.cand if c["value"] > 0]
    no_budget = min(pos, key=lambda c: c["rate"]) if pos else None
    mm_choice = f.by_id[results["maxmin_rate"]["choice"]]

    V_shape = results["ours"]["policy"].V.shape
    td_alpha, td_gamma = w.cfg.rl.alpha, w.cfg.rl.gamma
    _, win, btw = decompose_variance(o / h, w.group)

    return [
        {"id": "pay_vs_value", "title": "Pay and value: two different numbers",
         "text": ("In the thesis, and in this guide, a driver's earnings are the value of "
                  "their trips: what a trip is worth minus the cost of the empty drive to the "
                  "pickup, both at the same rate per km. That is a dispatch score; it can be "
                  "negative for a short trip with a long pickup. The fairness rules balance "
                  "this value per hour. In the live app drivers are paid a share of the "
                  "rider's fare (75% in New York and Chicago, 80% in Bengaluru), which is "
                  "always positive; the Driver tab shows that pay."),
         "formula": ("value u = f * Geo(s, d) / c - f * Geo(g, s) * c   (the rules' score)\n"
                     "pay     = driver share * fare                    (what drivers take home)")},
        {"id": "utility", "title": "Utility: what a trip is worth (Gap 1a)",
         "text": (f"Utility is what a trip is worth to the driver: the fare for the ride minus "
                  f"the cost of driving empty to the pickup. Kang et al. use a timeless "
                  f"version, as if the roads always moved at their average speed. FairFare's "
                  f"time-aware utility divides the paid part by the congestion multiplier c "
                  f"and multiplies the empty drive by it. At 18:00 the toy roads are "
                  f"{c_now:.1f}x slower than usual: for {ram['name']} ({_km(ram['pickup_km'])} "
                  f"from {PLACES[PICKUP]}) the paper's utility is {_rs(ram['value_paper'])}, "
                  f"the time-aware one {_rs(ram['value'])}; for {moh['name']} "
                  f"({_km(moh['pickup_km'])} away) {_rs(moh['value_paper'])} against "
                  f"{_rs(moh['value'])}. With c = 1 everywhere the two are identical."),
         "formula": ("paper:      U = f * Geo(s, d) - f * Geo(g, s)\n"
                     "time-aware: U = f * Geo(s, d) / c_p(s, d) - f * Geo(g, s) * c_p(g, s),"
                     "   c_p(a, b) = tau_p(a, b) / tau_bar(a, b)")},
        {"id": "variance", "title": "Variance and the law of total variance",
         "text": (f"Variance is the average squared distance from the mean: 0 when everyone "
                  f"is equal, larger the more spread out drivers are. The law of total "
                  f"variance splits it exactly into a within-group part (drivers compared "
                  f"with their own group) and a between-group part (the gap between group "
                  f"averages). In the toy fleet, pay per hour has variance "
                  f"{_num(fl['rate_var'], 1)} = within {_num(win, 1)} + between "
                  f"{_num(btw, 1)}: {btw / fl['rate_var']:.0%} of it is the gap between "
                  f"full-timers ({_rate(fl['rate_ft'])}) and part-timers "
                  f"({_rate(fl['rate_pt'])}). FairFare gives the two parts separate weights."),
         "formula": ("Var(rho) = sum_g w_g * Var(rho | g)  +  sum_g w_g * (mean(rho | g) - "
                     "mean(rho))^2\n           \\___ within ___/       \\______ between "
                     "______/        w_g = share of drivers in group g")},
        {"id": "totals_vs_rate", "title": "Weekly totals vs pay per hour (Gap 1b)",
         "text": (f"The paper calls drivers fair when their weekly totals are equal. Two "
                  f"drivers who both earned {_rs(tot_eq[0])}, one online {_hrs(hrs_eq[0])} and "
                  f"one {_hrs(hrs_eq[1])}, have Var(totals) = {_num(var_tot_eq, 0)}, "
                  f"'perfectly fair', yet one earns {_rate(rate_eq[0])} and the other "
                  f"{_rate(rate_eq[1])} (Var(pay per hour) = {_num(var_rate_eq, 0)}). In the "
                  f"example, {sur['name']} has half {ram['name']}'s total "
                  f"({_rs(sur['earned_week'])} vs {_rs(ram['earned_week'])}) but twice his pay "
                  f"per hour ({_rate(sur['rate'])} vs {_rate(ram['rate'])}), so the old rule "
                  f"treats {sur['name']} as the one who needs the trip."),
         "formula": "rho_v = o_v / H_v   (earned / hours online; drivers under 2 h left out)"},
        {"id": "utilisation", "title": "Utilisation: access to work (Gap 2)",
         "text": (f"Fair pay is not the whole story: a driver can sit online for hours "
                  f"without being given work. Busy share is the fraction of online time spent "
                  f"on trips. {moh['name']} was online {_hrs(moh['hours_week'])} and busy "
                  f"{_hrs(moh['busy_hours'])} (busy share {moh['busy_share']:.0%}, idle "
                  f"{_hrs(moh['idle_hours'])}); {sur['name']} was busy "
                  f"{sur['busy_share']:.0%} of his time. The paper only checks earnings, so "
                  f"that idle time goes unrecorded. FairFare adds a penalty on the variance "
                  f"of busy shares (toy fleet: mean {fl['util_mean']:.0%}, variance "
                  f"{_num(fl['util_var'], 4)}), so giving work to idle drivers scores better."),
         "formula": "nu_v = busy slots / online slots;   access penalty = lambda_nu * "
                    "omega_util * dVar(nu)"},
        {"id": "omega", "title": "Omega: putting fairness on the money scale",
         "text": (f"A variance is in squared rupees (or squared rupees per hour), so it cannot "
                  f"be added to a value in rupees as it is. Omega rescales each fairness term "
                  f"so that a typical trip's effect on it is about the size of a typical "
                  f"trip's value; lambda then sets the trade-off. FairFare measures the omegas "
                  f"from an efficiency-only warm-up week (calibrate_omegas). For the toy "
                  f"fleet: omega_total = {w.omegas['omega_total']:.4g}, omega_rate = "
                  f"{w.omegas['omega_rate']:.4g}, omega_util = "
                  f"{w.omegas['omega_util']:,.0f}. The paper fixed omega = 0.6, which does "
                  f"not carry over between fleets, horizons or units."),
         "formula": "omega_x = mean|u| / (2 * mean|x| * dx / n)   (dx = a typical trip's "
                    "change in x, n = drivers)"},
        {"id": "value_table", "title": "The learned value table and TD learning (MOMAQL)",
         "text": (f"MOMAQL (multi-objective multi-agent Q-learning, Kang et al.) is how the "
                  f"learned rules look ahead. They (Balance Ride-Pooling, Kang et al., FairFare) keep a table "
                  f"V[time, place, fairness bucket] of how much it is worth for a driver to be "
                  f"at a place at a time: {V_shape[0]} time profiles x {V_shape[1]} places x "
                  f"{V_shape[2]} buckets in this toy. A pair's score adds gamma^k x V(after "
                  f"the trip) - V(now), so a trip that leaves the driver somewhere busy scores "
                  f"higher. The table is learned by temporal-difference (TD) learning: after "
                  f"each trip, V(now) moves a step alpha = {td_alpha:g} towards reward + "
                  f"gamma^k x V(after), gamma = {td_gamma:g}. See the TD demo."),
         "formula": ("score = r + gamma^k * V(s') - V(s),   r = u - penalties\n"
                     "V(s) <- V(s) + alpha * (r + gamma^k * V(s') - V(s))")},
        {"id": "matching", "title": "Greedy vs Hungarian matching",
         "text": (f"Greedy takes the single best pair first, then the best of what is left. "
                  f"The Hungarian method finds the best total for the whole batch. Two "
                  f"requests and two drivers: {ex['requests'][0]} is worth "
                  f"{_rs(ex['values'][0][0])} with {ex['drivers'][0]} and "
                  f"{_rs(ex['values'][0][1])} with {ex['drivers'][1]}, {ex['requests'][1]} "
                  f"{_rs(ex['values'][1][0])} and {_rs(ex['values'][1][1])}. Greedy takes "
                  f"{_pairs_text(ex, 'greedy_eff')}, total {_rs(ex['greedy_eff']['total'])}; "
                  f"the Hungarian method takes {_pairs_text(ex, 'hungarian')}, total "
                  f"{_rs(ex['hungarian']['total'])}. With one request the two always agree."),
         "formula": "max sum_ij u_ij * x_ij   with every request and every driver used at "
                    "most once"},
        {"id": "nash", "title": "Nash welfare",
         "text": (f"Nash welfare adds up the logarithm of each driver's outcome. The log "
                  f"grows quickly at first and slowly later, so the same trip adds more "
                  f"welfare for a driver who has less. FairFare's version uses pay per hour, "
                  f"weighted by hours online. The weights matter: without them, Nash welfare "
                  f"on pay per hour equals Nash welfare on totals, because sum log(o/H) = sum "
                  f"log(o) - sum log(H) and the hours do not depend on the dispatch (toy "
                  f"fleet: {_num(lhs, 4)} = {_num(rhs, 4)}). Unweighted, the trip would go to "
                  f"the lower total ({sur['name']}: gain "
                  f"{_num(nrows[sur['id']]['gain_without_hours'])} vs {ram['name']} "
                  f"{_num(nrows[ram['id']]['gain_without_hours'])}); weighted, the gain is "
                  f"about trip value / (pay per hour + kappa) and goes to the lower pay per "
                  f"hour ({ram['name']} {_num(nrows[ram['id']]['score'])} vs {sur['name']} "
                  f"{_num(nrows[sur['id']]['score'])})."),
         "formula": ("W = sum_j h_j * log(o_j / h_j + kappa);   gain = h_j * log(1 + u / (o_j "
                     "+ kappa * h_j)) ~ u / (o_j / h_j + kappa)")},
        {"id": "maxmin", "title": "Max-min fairness",
         "text": (f"Max-min (Rawlsian) fairness helps the worst-off first: give the trip to "
                  f"the driver with the lowest pay per hour. Taken alone it can be very "
                  f"wasteful: here it would send "
                  f"{no_budget['name'] if no_budget else 'nobody'}"
                  + (f" ({_rate(no_budget['rate'])}) on a trip worth {_rs(no_budget['value'])}"
                     if no_budget else "")
                  + f". FairFare's max-min rule only considers drivers within 25% of the best "
                  f"value, and here that budget leaves {mm_choice['name']}."),
         "formula": "choose argmin_j o_j / max(h_j, 1 h)   among j with u_j >= 0.75 * max u"},
        {"id": "leakage", "title": "Why the dispatcher must not see test-week traffic",
         "text": (f"A dispatcher has to decide with what it could know at the time. FairFare "
                  f"keeps two sets of travel tables per city: the world's, from all trips "
                  f"(what really happens), and the dispatcher's, from trips before the test "
                  f"week only. A dispatcher given test-week traffic would know the future, "
                  f"and its results would look better than any real system could manage. In "
                  f"the toy, past weeks say the roads are {c_disp:.1f}x slower at 18:00, so "
                  f"the dispatcher values {ram['name']}'s trip at "
                  f"{_rs(ram['value_dispatch'])}; the roads are really {c_now:.1f}x slower "
                  f"and he earns {_rs(ram['value'])}."),
         "formula": "decide with U_dispatch (tables from trips before the test week); credit "
                    "U_world (tables from all trips)"},
    ]


# --------------------------------------------------------------------------
# TD demo: the real MOMAQL update, step by step
# --------------------------------------------------------------------------
def _td_demo(w: ToyWorld, episodes: int = 5) -> dict:
    from ltf.sim.drivers import DriverPopulation
    from ltf.sim.env import SlotContext

    cfg = copy.deepcopy(w.cfg)
    agent = R.new_momaql("ours", cfg, len(PLACES))
    # one driver online 40 h: every variance stays 0, so the reward is the trip value
    T = NOW_SLOT
    online = np.zeros((1, T), bool)
    online[0, :40 * SPH] = True
    starts = np.zeros((1, T), bool)
    starts[0, 0] = True
    pop = DriverPopulation(group=np.zeros(1, np.int8), archetype=np.zeros(1, np.int8),
                           target_hours=np.array([40.0], np.float32),
                           home_node=np.array([2], np.int16), online=online,
                           shift_start=starts, n_shifts=np.ones(1, np.int32),
                           slot_hours=SLOT_MIN / 60.0)
    agent.reset(SimpleNamespace(drivers=pop))
    um = w.utility
    trips = [   # (id, hour, driver node, pickup, drop-off)
        ("s1", NOW_HOUR, 2, PICKUP, DROPOFF),
        ("s2", NOW_HOUR + 1, DROPOFF, DROPOFF, PICKUP),
    ]
    labels = {"s1": f"Fri {NOW_HOUR}:00 at {PLACES[2]}",
              "s2": f"Fri {NOW_HOUR + 1}:00 at {PLACES[DROPOFF]}"}

    def ctx_for(hour, g, s, d):
        G, O, D = np.array([[g]]), np.array([[s]]), np.array([[d]])
        return SlotContext(
            t=NOW_SLOT, profile=hour, req_idx=np.array([0]), req_o=np.array([s], np.int32),
            req_d=np.array([d], np.int32), drv_idx=np.array([0]),
            drv_node=np.array([g], np.int32), utility=um.utility(G, O, D, hour),
            occupancy=um.occupancy_slots(G, O, D, hour), feasible=um.feasible(G, O),
            cum_utility=np.zeros(1), busy_slots=np.zeros(1, np.int32),
            online_so_far=np.array([40 * SPH]), n_trips=np.zeros(1, np.int32),
            group=np.zeros(1, np.int8), online_total=np.array([40 * SPH]))

    iters, trip_info = [], []
    for sid, hour, g, s, d in trips:
        ctx = ctx_for(hour, g, s, d)
        _, r, occ, _, b, prof_next = agent._score(ctx, np.array([0]), np.array([0]))
        trip_info.append({"state": sid, "label": labels[sid], "from": PLACES[s],
                          "to": PLACES[d], "reward": float(r[0]), "k": int(occ[0]),
                          "next_state": f"Fri {int(prof_next[0])}:00 at {PLACES[d]}",
                          "bucket": int(b[0])})
    for ep in range(1, episodes + 1):
        for (sid, hour, g, s, d), info in zip(trips, trip_info):
            ctx = ctx_for(hour, g, s, d)
            _, r, occ, _, b, prof_next = agent._score(ctx, np.array([0]), np.array([0]))
            sb = int(b[0])
            v_before = float(agent.V[hour, g, sb])
            v_next = float(agent.V[int(prof_next[0]), d, sb])
            k = int(occ[0])
            disc = float(agent.gamma ** max(k, 1))
            pairs = agent.assign(ctx, learn=True)
            v_after = float(agent.V[hour, g, sb])
            target = float(r[0]) + disc * v_next
            iters.append({"episode": ep, "state": sid, "label": labels[sid],
                          "v_before": v_before, "reward": float(r[0]), "k": k,
                          "discount": disc, "v_next": v_next, "target": target,
                          "td_error": target - v_before, "v_after": v_after,
                          "assigned": bool(len(pairs))})
    r1, r2 = trip_info[0]["reward"], trip_info[1]["reward"]
    d1 = agent.gamma ** max(trip_info[0]["k"], 1)
    fixed = {"s2": r2, "s1": r1 + d1 * r2}
    final = {sid: next(it["v_after"] for it in reversed(iters) if it["state"] == sid)
             for sid in ("s1", "s2")}
    return {
        "title": "TD learning in two states",
        "text": (f"{labels['s1']}: a trip to {PLACES[DROPOFF]} earns {_rs(r1)} and takes "
                 f"{trip_info[0]['k']} slots, then {labels['s2']}: a trip back earns "
                 f"{_rs(r2)}; nothing is learned after that, so its next value stays 0. Each "
                 f"episode runs the real MOMAQL update once per state (alpha = "
                 f"{agent.alpha:g}, gamma = {agent.gamma:g}). One driver only, so every "
                 f"fairness penalty is 0 and the reward is the trip's value. The values climb "
                 f"towards {_rs(fixed['s1'])} and {_rs(fixed['s2'])}: {labels['s1']} is worth "
                 f"its own trip plus the discounted value of where it leaves the driver."),
        "formula": "V(s) <- V(s) + alpha * (r + gamma^k * V(s') - V(s))",
        "alpha": float(agent.alpha), "gamma": float(agent.gamma),
        "states": [{"id": t["state"], "label": t["label"], "trip": f"{t['from']} -> {t['to']}",
                    "reward": t["reward"], "k": t["k"], "next_state": t["next_state"]}
                   for t in trip_info],
        "iterations": iters, "fixed_point": fixed, "final": final,
    }


# --------------------------------------------------------------------------
# the page
# --------------------------------------------------------------------------
def _situation(f: Facts, results: dict) -> dict:
    w, fl = f.w, f.fleet
    c0 = f.cand[0]
    key = {c["key"]: c for c in f.cand}
    return {
        "city": "Bengaluru", "currency": CURRENCY, "day": "Friday",
        "time": f"{NOW_HOUR}:00", "clock": f"Fri {NOW_HOUR}:00",
        "title": "One ride, three drivers",
        "text": (f"Friday {NOW_HOUR}:00 in Bengaluru. A rider at {PLACES[PICKUP]} wants to go "
                 f"to {PLACES[DROPOFF]} ({_km(c0['trip_km'])}). Three drivers are free: "
                 f"{key['ramesh']['name']} (full-time, {_hrs(key['ramesh']['hours_week'])} "
                 f"online this week, {_rs(key['ramesh']['earned_week'])} = "
                 f"{_rate(key['ramesh']['rate'])}), {key['suresh']['name']} (part-time, "
                 f"{_hrs(key['suresh']['hours_week'])}, {_rs(key['suresh']['earned_week'])} = "
                 f"{_rate(key['suresh']['rate'])}) and {key['mohan']['name']} (part-time, "
                 f"{_hrs(key['mohan']['hours_week'])} online, "
                 f"{_rs(key['mohan']['earned_week'])}, idle "
                 f"{_hrs(key['mohan']['idle_hours'])} of them). {fl['n_drivers'] - 3} more "
                 f"drivers are busy elsewhere; they count for fairness but cannot take this "
                 f"ride. Who should get it?"),
        "request": {"pickup": PLACES[PICKUP], "dropoff": PLACES[DROPOFF],
                    "trip_km": c0["trip_km"], "trip_min": c0["trip_min"],
                    "fare_per_km": FARE_PER_KM,
                    "congestion": float(w.utility.c(PICKUP, DROPOFF, PROFILE)),
                    "trip_value": c0["trip_value"],
                    "trip_value_paper": float(w.utility_paper.trip_value(PICKUP, DROPOFF,
                                                                          PROFILE))},
        "candidates": f.cand,
        "fleet": fl,
        "weights": {"omega_total": w.omegas["omega_total"],
                    "omega_rate": w.omegas["omega_rate"],
                    "omega_util": w.omegas["omega_util"],
                    "lambda_fair": float(w.cfg.fairness.lambda_fair),
                    "lambda_within": float(w.cfg.fairness.lambda_within),
                    "lambda_between": float(w.cfg.fairness.lambda_between),
                    "lambda_util": float(w.cfg.fairness.lambda_util),
                    "gamma": float(w.cfg.rl.gamma), "alpha": float(w.cfg.rl.alpha)},
        "choices": [{"algorithm": a, "name": R.algorithm_name(a),
                     "choice": results[a]["choice"],
                     "choice_name": f.by_id[results[a]["choice"]]["name"]
                     if results[a]["choice"] is not None else None}
                    for a in ALGO_ORDER],
        "notes": ["Toy numbers, rounded for teaching: a 5-place map, a fixed congestion "
                  "multiplier at the evening peak and a 12-driver fleet.",
                  "In this toy the week ends now, so hours online this week are the hours "
                  "so far.",
                  "Learned rules use an untrained (zero) value table here, so their future "
                  "value is 0."],
    }


def build_learn() -> dict:
    """The Learn payload (CONTRACTS 7 `Learn`), every number computed."""
    from .. import quiet_research_logs

    quiet_research_logs()
    w = toy_world()
    f = _facts(w)
    ex = _matching_example(w)
    results = {}
    for algo in ALGO_ORDER:
        pol, rows, chosen = run_rule(algo, w)
        results[algo] = {"policy": pol, "rows": rows, "choice": chosen}
    algos = []
    for algo in ALGO_ORDER:
        spec = R.get_spec(algo)
        res = results[algo]
        chosen = res["choice"]
        steps, verdict = STEPS[algo](f, res["policy"], res["rows"], chosen, ex)
        t = TEXT[algo]
        algos.append({
            "id": algo, "name": spec.name, "family": spec.family, "short": spec.short,
            "gaps": list(spec.gaps), "how": t["how"], "formula": t["formula"],
            "strengths": list(t["strengths"]), "weaknesses": list(t["weaknesses"]),
            "paper": t["paper"], "choice": chosen,
            "choice_name": f.by_id[chosen]["name"] if chosen is not None else "nobody",
            "score_label": res["rows"][0].get("score_label", "score") if res["rows"]
            else "score",
            "learned": algo in LEARNED, "steps": steps, "verdict": verdict})
    return _clean({
        "situation": _situation(f, results),
        "concepts": _concepts(f, ex, results),
        "algorithms": algos,
        "td_demo": _td_demo(w),
    })
