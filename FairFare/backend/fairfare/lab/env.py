"""Lab simulator: the research slot environment with waiting requests.

``run_lab`` follows ``engine.replay.run_replay`` (the research ``Environment.run``)
slot by slot. Two generalisations, both off by default:

* ``patience`` (slots): a request not matched in its arrival slot waits up to
  ``patience`` more slots, oldest first in the dispatcher's rows. With
  ``patience=0`` a request lives one slot, as in the research environment.
* ``mover``: drivers left free after a dispatch round may reposition, with the
  same rules as ``fairfare.reposition.sim`` (a ride interrupts a move, the
  dispatcher sees the origin zone until half way, shift ends stop a move).

The dispatcher gets a ``LabContext``: the research ``SlotContext`` plus each
row's waiting age and patience left. ``hooks`` see every slot's arrivals and
assignments (zone prices learn from them).

With ``patience=0`` and no mover the result equals ``run_replay`` array for array.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass

import numpy as np

from ..reposition import core as RC
from ..reposition.sim import left_slots


def _slot_context_class():
    from ltf.sim.env import SlotContext

    @dataclass
    class LabContext(SlotContext):
        req_age: np.ndarray = None       # slots each row has waited (0 = arrived this slot)
        req_left: np.ndarray = None      # slots of patience left (0 = last chance)
        patience: int = 0

    return LabContext


_CTX = None


def LabContext(**kw):
    global _CTX
    if _CTX is None:
        _CTX = _slot_context_class()
    return _CTX(**kw)


def subset_fleet(sc, keep):
    """The scenario with only the drivers in `keep` (bool mask or indices)."""
    from ltf.sim.drivers import DriverPopulation

    dr = sc.drivers
    idx = np.flatnonzero(keep) if np.asarray(keep).dtype == bool else np.asarray(keep)
    pop = DriverPopulation(
        group=dr.group[idx].copy(), archetype=dr.archetype[idx].copy(),
        target_hours=dr.target_hours[idx].copy(), home_node=dr.home_node[idx].copy(),
        online=dr.online[idx].copy(), shift_start=dr.shift_start[idx].copy(),
        n_shifts=dr.n_shifts[idx].copy(), slot_hours=dr.slot_hours)
    return dataclasses.replace(sc, drivers=pop)


def fleet_keep(group, n_keep: int, seed: int = 0) -> np.ndarray:
    """A deterministic subset of `n_keep` drivers that keeps the group mix."""
    group = np.asarray(group)
    n = len(group)
    if n_keep >= n:
        return np.ones(n, bool)
    rng = np.random.default_rng([int(seed), 909])
    keep = np.zeros(n, bool)
    want = {}
    for g in np.unique(group):
        members = np.flatnonzero(group == g)
        want[int(g)] = int(round(n_keep * len(members) / n))
    diff = n_keep - sum(want.values())
    big = max(want, key=lambda g: want[g])
    want[big] += diff
    for g, k in want.items():
        members = np.flatnonzero(group == g)
        keep[rng.choice(members, size=min(k, len(members)), replace=False)] = True
    return keep


class LearnWrap:
    """A MOMAQL agent with learning on (epsilon-greedy TD updates in assign)."""

    def __init__(self, agent):
        self.agent = agent
        self.name = getattr(agent, "name", "agent")

    def reset(self, sc):
        self.agent.reset(sc)

    def assign(self, ctx):
        return self.agent.assign(ctx, learn=True)

    def idle_update(self, t, profile, drivers, nodes, profile_next=None):
        if hasattr(self.agent, "idle_update"):
            self.agent.idle_update(t, profile, drivers, nodes, profile_next)


def run_lab(scenario, policy, dispatch_utility=None, *, patience: int = 0, world=None,
            mover=None, seed: int = 0, method: str = "", hooks=(), reach_growth=None):
    """``reach_growth`` (optional): the pickup reach of a rider who has waited
    ``a`` slots is ``max_pickup_km * reach_growth[a]`` (last entry for older),
    in the dispatcher's view and the outcome alike. None = the fixed reach."""
    from ltf.sim.env import EpisodeResult

    growth = None if reach_growth is None else np.asarray(reach_growth, float)
    if growth is not None and (growth.ndim != 1 or len(growth) == 0 or (growth < 1).any()):
        raise ValueError("reach_growth: a non-empty sequence of factors >= 1")
    sc = scenario
    tl, dr, rq, um = sc.timeline, sc.drivers, sc.requests, sc.utility
    du = dispatch_utility
    n, T = dr.n, tl.n_slots
    P = max(0, int(patience))
    cfg = world.cfg if world is not None else RC.RepositionConfig()
    slot_min = float(tl.slot_minutes)

    cum_u = np.zeros(n)
    busy = np.zeros(n, np.int32)
    online_so_far = np.zeros(n, np.int32)
    n_trips = np.zeros(n, np.int32)
    node = dr.home_node.astype(np.int32).copy()
    busy_until = np.zeros(n, np.int32)
    online_total = dr.online_slots
    a_req, a_drv, a_slot, a_u, a_occ, a_from = [], [], [], [], [], []
    busy_by_slot = np.zeros(T, np.int32)
    online_by_slot = np.zeros(T, np.int32)
    n_servable = 0

    # per request
    N = rq.n
    asg_slot = np.full(N, -1, np.int32)
    pick_min = np.full(N, np.nan)
    pick_km = np.full(N, np.nan)
    reach = np.zeros(N, bool)          # some free driver was in reach while it waited
    refused = np.zeros(N, bool)        # left waiting in a round while a driver the
    #                                    dispatcher could have given it stayed free
    servable = np.zeros(N, bool)
    queue: list = []

    # repositioning
    moving = np.zeros(n, bool)
    cur: list = [None] * n
    spell = np.zeros(n, np.int32)
    last_from = np.full(n, -1, np.int64)
    next_ok = np.zeros(n, np.int64)
    idle_slots = np.zeros(n, np.int64)
    move_slots = np.zeros(n, np.int64)
    moves: list = []
    left = left_slots(dr.online) if mover is not None else None
    rng = np.random.default_rng([int(seed), 77])
    tau_w = um.tt.tau
    dist = sc.graph.dist
    fpk = float(um.fare_per_km)
    min_h = float(sc.cfg.fairness.min_hours_for_rate)
    slot_h = tl.slot_hours

    learner = mover if (mover is not None and hasattr(mover, "on_assign")) else None

    def end_move(v, t, outcome):
        m = cur[v]
        frac = 1.0 if outcome == "arrived" else min(
            1.0, (t - m["t0"]) * slot_min / max(m["minutes"], 1e-9))
        m.update(t1=int(t), outcome=outcome, frac=float(frac), cost=float(frac * m["km"] * fpk))
        moving[v] = False
        cur[v] = None
        if learner is not None:
            learner.on_move_end(v, frac * m["minutes"], m["cost"])

    if hasattr(policy, "reset"):
        policy.reset(sc)
    for h in hooks:
        if hasattr(h, "reset"):
            h.reset(sc)

    for t in range(T):
        online = dr.online[:, t]
        online_by_slot[t] = online.sum()
        online_so_far[online] += 1
        fresh = dr.shift_start[:, t]
        if fresh.any():
            node[fresh] = dr.home_node[fresh]
            busy_until[fresh] = t
            for v in np.flatnonzero(fresh & moving):
                end_move(int(v), t, "shift")
            spell[fresh] = 0
            last_from[fresh] = -1
            next_ok[fresh] = t
        if moving.any():
            for v in np.flatnonzero(moving):
                v = int(v)
                m = cur[v]
                if not online[v]:
                    end_move(v, t, "shift")
                elif t >= m["arr"]:
                    node[v] = m["dest"]
                    end_move(v, t, "arrived")
                    next_ok[v] = t + cfg.dwell_slots
                elif t >= m["mid"]:
                    node[v] = m["dest"]
        occupied = online & (busy_until > t)
        busy_by_slot[t] = occupied.sum()

        s0, s1 = int(rq.start[t]), int(rq.start[t + 1])
        if s1 > s0 and online_by_slot[t] > 0:
            n_servable += s1 - s0
            servable[s0:s1] = True
        active = queue + list(range(s0, s1))
        served_now: list = []
        if active:
            avail = np.where(online & (busy_until <= t))[0]
            if len(avail):
                p = int(tl.profile[t])
                rows = np.asarray(active, np.int64)
                m_ = len(rows)
                ro = rq.o[rows].astype(np.int32)
                rd = rq.d[rows].astype(np.int32)
                gn = node[avail]
                G = np.broadcast_to(gn[None, :], (m_, len(avail)))
                O = np.broadcast_to(ro[:, None], (m_, len(avail)))
                D = np.broadcast_to(rd[:, None], (m_, len(avail)))
                U = um.utility(G, O, D, p)
                OC = um.occupancy_slots(G, O, D, p)
                age = (t - rq.slot[rows]).astype(np.int32)
                if growth is None:
                    FS = um.feasible(G, O)
                else:
                    gr = growth[np.minimum(age, len(growth) - 1)][:, None]
                    FS = um.pickup_km(G, O) <= um.cfg.utility.max_pickup_km * gr
                if du is None:
                    Ud, OCd, FSd, ok = U, OC, FS, FS
                else:
                    Ud = du.utility(G, O, D, p)
                    OCd = du.occupancy_slots(G, O, D, p)
                    if growth is None:
                        FSd = du.feasible(G, O)
                    else:
                        FSd = du.pickup_km(G, O) <= du.cfg.utility.max_pickup_km * gr
                    ok = FSd & FS
                reach[rows[FS.any(axis=1)]] = True
                ctx = LabContext(
                    t=t, profile=p, req_idx=rows, req_o=ro, req_d=rd,
                    drv_idx=avail, drv_node=gn, utility=Ud, occupancy=OCd, feasible=FSd,
                    cum_utility=cum_u, busy_slots=busy, online_so_far=online_so_far,
                    n_trips=n_trips, group=dr.group, online_total=online_total,
                    req_age=age, req_left=(P - age).astype(np.int32), patience=P)
                pairs = policy.assign(ctx)
                taken = np.zeros(len(avail), bool)
                used = np.zeros(m_, bool)
                if pairs is not None and len(pairs) > 0:
                    pairs = np.asarray(pairs, np.int64).reshape(-1, 2)
                    for ri, dj in pairs:
                        if taken[dj] or used[ri] or not ok[ri, dj]:
                            continue
                        taken[dj] = True
                        used[ri] = True
                        v = int(avail[dj])
                        i = int(rows[ri])
                        u = float(U[ri, dj])
                        oc = int(OC[ri, dj])
                        if moving[v]:
                            end_move(v, t, "ride")
                        if learner is not None:
                            learner.on_assign(v, u, oc)
                        a_from.append(int(gn[dj]))
                        cum_u[v] += u
                        n_trips[v] += 1
                        busy[v] += oc
                        busy_until[v] = t + oc
                        node[v] = int(rd[ri])
                        a_req.append(i)
                        a_drv.append(v)
                        a_slot.append(t)
                        a_u.append(u)
                        a_occ.append(oc)
                        asg_slot[i] = t
                        pick_min[i] = float(tau_w[gn[dj], ro[ri], p])
                        pick_km[i] = float(dist[gn[dj], ro[ri]])
                        served_now.append(i)
                        spell[v] = 0
                        last_from[v] = -1
                        next_ok[v] = t + oc
                    if hasattr(policy, "observe"):
                        policy.observe(ctx, pairs)
                spare = ~used & ok[:, ~taken].any(axis=1)
                refused[rows[spare]] = True
        done = set(served_now)
        for h in hooks:
            if hasattr(h, "on_round"):
                h.on_round(t, int(tl.profile[t]), active, served_now, P, rq)
        queue = [i for i in active if i not in done and (t - int(rq.slot[i])) < P]
        if hasattr(policy, "idle_update"):
            waiting = np.flatnonzero(online & (busy_until <= t))
            if len(waiting):
                policy.idle_update(t, int(tl.profile[t]), waiting, node[waiting],
                                   int(tl.profile[min(t + 1, T - 1)]))
        for h in hooks:
            if hasattr(h, "on_slot"):
                h.on_slot(t, rq.o[s0:s1],
                          rq.o[served_now] if served_now else np.empty(0, int), queue)

        if mover is not None:
            free = online & (busy_until <= t)
            cand = np.flatnonzero(free & ~moving & (next_ok <= t))
            if len(cand):
                p = int(tl.profile[t])
                h_ = int(tl.hour_index[t])
                where = node.copy()
                for v in np.flatnonzero(moving):
                    where[v] = cur[int(v)]["dest"]
                counts = np.bincount(where[free], minlength=world.K).astype(float)
                lam = world.forecast.per_hour(h_)
                dem_all = world.kernel @ lam
                Dk = dem_all * (slot_min / 60.0)
                Sk = world.kernel @ counts
                hours = online_so_far * slot_h
                d_rate = RC.rate_deficits(cum_u, hours, min_h)
                d_busy = RC.busy_deficits(busy, online_so_far, hours, min_h)
                ctxm = {"t": t, "profile": p, "hour": h_, "queue": queue, "rq": rq,
                        "policy": policy, "node": node}
                for v in cand:
                    v = int(v)
                    g = int(node[v])
                    opp_all = Dk / (np.maximum(Sk - world.kernel[:, g], 0.0) + 1.0)
                    obs = world.observe(g, p, h_, int(left[v, t]), d_rate[v], d_busy[v], counts,
                                        last_from=int(last_from[v]),
                                        moves_in_spell=int(spell[v]), lam_hour=lam,
                                        opp_all=opp_all, demand_all=dem_all)
                    ctxm["d_rate"], ctxm["d_busy"] = float(d_rate[v]), float(d_busy[v])
                    ctxm["left"] = int(left[v, t])
                    if hasattr(mover, "choose_ctx"):
                        a, _ = mover.choose_ctx(obs, rng, v, ctxm)
                    else:
                        a, _ = mover.choose(obs, rng)
                    if a > 0:
                        z = int(obs.dests[a])
                        minutes = float(tau_w[g, z, p])
                        k = RC.slots_for(minutes, slot_min)
                        mid = t + max(1, int(np.ceil(minutes / (2.0 * slot_min) - 1e-9)))
                        spell[v] += 1
                        mv = {"driver": v, "t0": int(t), "from": g, "dest": z,
                              "km": float(dist[g, z]), "minutes": minutes, "arr": int(t + k),
                              "mid": int(mid), "spell": int(spell[v]), "t1": None,
                              "outcome": "open", "frac": 0.0, "cost": 0.0}
                        moves.append(mv)
                        cur[v] = mv
                        moving[v] = True
                        last_from[v] = g
                        counts[g] -= 1
                        counts[z] += 1
                        Sk += world.kernel[:, z] - world.kernel[:, g]
                    else:
                        next_ok[v] = t + 1

        free_now = online & (busy_until <= t)
        idle_slots[free_now & ~moving] += 1
        move_slots[moving] += 1
        if learner is not None:
            learner.on_slot_end(t, free_now & ~moving, ~online & (busy_until <= t))

    for v in np.flatnonzero(moving):
        cur[int(v)]["t1"] = int(T)
    if learner is not None:
        learner.on_episode_end(T)
    res = EpisodeResult(
        cum_utility=cum_u, busy_slots=busy, online_slots=online_total.copy(),
        n_trips=n_trips, group=dr.group.copy(), online_hours=online_total * tl.slot_hours,
        assign_req=np.asarray(a_req, np.int32), assign_drv=np.asarray(a_drv, np.int32),
        assign_slot=np.asarray(a_slot, np.int32), assign_utility=np.asarray(a_u, float),
        assign_occupancy=np.asarray(a_occ, np.int32), n_requests=rq.n,
        n_servable=n_servable, busy_by_slot=busy_by_slot, online_by_slot=online_by_slot,
        method=method or type(policy).__name__)
    res.meta["assign_from"] = np.asarray(a_from, np.int32)
    done_moves = [mv for mv in moves if mv["outcome"] != "open"]
    res.meta["lab"] = {
        "patience": P, "asg_slot": asg_slot, "pick_min": pick_min, "pick_km": pick_km,
        "reach": reach, "refused": refused, "servable": servable, "idle_slots": idle_slots,
        "move_slots": move_slots, "moves": len(moves),
        "repo_km": float(sum(mv["frac"] * mv["km"] for mv in done_moves)),
        "repo_cost": float(sum(mv["cost"] for mv in done_moves)),
        "repo_min": float(sum(mv["frac"] * mv["minutes"] for mv in done_moves))}
    return res


def train_agent(agent, scenarios, episodes: int, patience: int = 0, eps=None, log=None):
    """TD-train a MOMAQL agent in the lab env (its own epsilon schedule)."""
    r = agent.cfg.rl
    hist = []
    for ep in range(int(episodes)):
        frac = min(1.0, ep / max(r.epsilon_decay_episodes, 1))
        agent.epsilon = r.epsilon_start + frac * (r.epsilon_end - r.epsilon_start)
        if eps is not None:
            agent.epsilon = eps(ep)
        tot = 0.0
        for sc in scenarios:
            res = run_lab(sc, LearnWrap(agent), None, patience=patience, method="train")
            tot += float(res.cum_utility.sum())
        hist.append(tot)
        if log and (ep + 1) % 10 == 0:
            log(f"    episode {ep + 1}/{episodes}: utility {tot:.0f}")
    agent.epsilon = 0.0
    agent.trained = True
    return hist
