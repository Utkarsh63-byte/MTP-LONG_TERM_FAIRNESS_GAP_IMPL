"""Repositioning in the research slot environment.

``run_reposition_replay`` is ``engine.replay.run_replay`` (itself the research
``Environment.run`` line by line) with one extra phase at the end of every slot:
drivers left free after the dispatch round may be repositioned. With no
repositioning policy it returns exactly the replay's arrays.

Movement rules (the live engine follows the same ones):

* Only a driver who is online, free (not on a trip or driving to a pickup) and
  not already moving is repositioned, after the dispatcher had its chance in
  that slot. Dispatch has priority.
* A move from zone g to z takes the world's travel time ``tau[g, z, p]``; the
  dispatcher sees the car in g until half way, then in z.
* A moving car stays available to the dispatcher. A trip given to it
  **interrupts** the move where the car is: the pickup leg starts from there and
  only the part already driven is charged. (A car is never moving and on a trip.)
* A shift that ends mid-move stops the move; the next shift starts at home.
* No endless driving: after arriving a car waits ``dwell_slots`` before it may
  move again, it never drives straight back to the zone it came from, and it
  makes at most ``max_moves_per_spell`` moves between two trips.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import core as C


def left_slots(online) -> np.ndarray:
    """(n, T): online slots left in the current shift, counting this one."""
    on = np.asarray(online, bool)
    out = np.zeros(on.shape, np.int32)
    run = np.zeros(on.shape[0], np.int32)
    for t in range(on.shape[1] - 1, -1, -1):
        run = np.where(on[:, t], run + 1, 0)
        out[:, t] = run
    return out


def reward_refs(res, drivers, min_hours: float, slot_minutes: float) -> C.RewardRefs:
    """Normalisers from a replay without repositioning (the training week)."""
    u = np.asarray(res.assign_utility, float)
    pos = u[u > 0]
    trip = float(pos.mean()) if len(pos) else (float(np.abs(u).mean()) if len(u) else 1.0)
    h = np.asarray(res.online_hours, float)
    ok = h >= min_hours
    rate = float((np.asarray(res.cum_utility, float)[ok] / h[ok]).mean()) if ok.any() else 0.0
    return C.RewardRefs(trip_value=max(trip, 1e-6), rate_per_hour=max(rate, 0.0),
                        slot_minutes=float(slot_minutes))


TABLE_STEM = "reposition"            # the Q-table: reposition.npz + reposition.json
DQN_STEM = "reposition_dqn"          # the Double DQN: reposition_dqn.pt + reposition_dqn.json


def load_table(models_dir, world: C.RepositionWorld):
    q, nb, meta = C.QTable.load(Path(models_dir) / TABLE_STEM, n_states=world.space.n,
                                n_actions=world.n_actions)
    if nb.shape != world.neighbours.shape or not np.array_equal(nb, world.neighbours):
        raise ValueError("the repositioning table was trained with other neighbour zones")
    return q, meta


def dqn_meta(models_dir, world: C.RepositionWorld) -> dict:
    """The trained Double DQN's settings (``reposition_dqn.json``), checked against
    ``world``: options, features, neighbour zones and repositioning settings must be
    the ones it was trained with. Reads no weights (no PyTorch needed)."""
    stem = Path(models_dir) / DQN_STEM
    weights, doc = stem.with_suffix(".pt"), stem.with_suffix(".json")
    if not weights.exists() or not doc.exists():
        raise FileNotFoundError(f"no Double DQN at {weights}")
    meta = json.loads(doc.read_text())
    if int(meta.get("n_actions", -1)) != world.n_actions \
            or int(meta.get("n_features", -1)) != C.n_features(world.n_actions):
        raise ValueError(f"{weights} has {meta.get('n_actions')} options and "
                         f"{meta.get('n_features')} features, expected {world.n_actions} and "
                         f"{C.n_features(world.n_actions)}")
    if int(meta.get("features_version", -1)) != C.FEATURES_VERSION:
        raise ValueError(f"{weights} was trained on other features; retrain it")
    nb = np.asarray(meta.get("neighbours"), np.int64)
    if nb.shape != world.neighbours.shape or not np.array_equal(nb, world.neighbours):
        raise ValueError("the Double DQN was trained with other neighbour zones")
    if meta.get("config") != world.cfg.to_dict():
        raise ValueError("the Double DQN was trained with other repositioning settings; "
                         "retrain it")
    return meta


def load_dqn(models_dir, world: C.RepositionWorld):
    """(network, meta) of the city's trained Double DQN (imports PyTorch)."""
    meta = dqn_meta(models_dir, world)
    from .dqn import DoubleDQN
    return DoubleDQN.load(Path(models_dir) / DQN_STEM, meta), meta


def run_reposition_replay(scenario, policy, dispatch_utility=None, world=None, mover=None, *,
                          refs: C.RewardRefs | None = None, learn=None,
                          seed: int = 0, method: str = ""):
    """The research replay plus repositioning (see the module docstring).

    ``mover``: a policy from ``core.make_policy`` (None = no repositioning).
    ``learn``: a model to update online (needs ``refs``): a ``core.QTable``, or a
    learner with ``add_transition(obs, action, reward, next_obs, duration, cfg)``
    such as ``dqn.DoubleDQN``; the mover is then usually an epsilon-greedy policy
    on the same model. Both get the same transitions and rewards.
    ``res.meta["reposition"]`` holds every move and the totals.
    """
    from ltf.sim.env import EpisodeResult, SlotContext

    sc = scenario
    tl, dr, rq, um = sc.timeline, sc.drivers, sc.requests, sc.utility
    du = dispatch_utility
    n, T = dr.n, tl.n_slots
    cfg = world.cfg if world is not None else C.RepositionConfig()
    slot_min = float(tl.slot_minutes)
    if learn is not None and (refs is None or mover is None):
        raise ValueError("learning needs reward refs and a mover")

    cum_u = np.zeros(n)
    busy = np.zeros(n, np.int32)
    online_so_far = np.zeros(n, np.int32)
    n_trips = np.zeros(n, np.int32)
    node = dr.home_node.astype(np.int32).copy()
    busy_until = np.zeros(n, np.int32)
    online_total = dr.online_slots
    last_assign = np.full(n, -1, np.int64)
    a_req, a_drv, a_slot, a_u, a_occ, a_from = [], [], [], [], [], []
    pick_km, pick_min = [], []
    busy_by_slot = np.zeros(T, np.int32)
    online_by_slot = np.zeros(T, np.int32)
    n_servable = 0

    # repositioning state
    moving = np.zeros(n, bool)
    cur: list = [None] * n
    spell = np.zeros(n, np.int32)
    last_from = np.full(n, -1, np.int64)
    next_ok = np.zeros(n, np.int64)
    idle_slots = np.zeros(n, np.int64)
    move_slots = np.zeros(n, np.int64)
    moves: list = []
    stats = {"decisions": 0, "covered": 0, "coverable": 0, "updates": 0, "reward_sum": 0.0}
    left = left_slots(dr.online) if mover is not None else None
    rng = np.random.default_rng([int(seed), 77])
    tau_w = um.tt.tau
    dist = sc.graph.dist
    fpk = float(um.fare_per_km)
    min_h = float(sc.cfg.fairness.min_hours_for_rate)
    slot_h = tl.slot_hours

    # open learning transitions, one per driver
    deep = learn is not None and not isinstance(learn, C.QTable)   # learns from observations
    tr_obs: list = [None] * n
    tr_open = np.zeros(n, bool)
    tr_state = np.zeros(n, np.int64)
    tr_action = np.zeros(n, np.int64)
    tr_t0 = np.zeros(n, np.int64)
    tr_value = np.zeros(n)
    tr_busy = np.zeros(n, np.int64)
    tr_idle = np.zeros(n, np.int64)
    tr_mmin = np.zeros(n)
    tr_cost = np.zeros(n)
    tr_p = np.zeros(n)
    tr_dr = np.zeros(n)
    tr_db = np.zeros(n)

    def close(v, t, nxt=None):
        """End driver v's open transition at slot t; ``nxt`` = the observation of its
        next decision (None: the shift or the week ended, no bootstrap)."""
        if learn is None or not tr_open[v]:
            return
        tr = C.Transition(state=int(tr_state[v]), action=int(tr_action[v]), t0=float(tr_t0[v]),
                          value=float(tr_value[v]), busy_slots=int(tr_busy[v]),
                          idle_slots=int(tr_idle[v]), move_minutes=float(tr_mmin[v]),
                          move_cost=float(tr_cost[v]), p_match=float(tr_p[v]),
                          d_rate=float(tr_dr[v]), d_busy=float(tr_db[v]),
                          phi_start=float(tr_p[v]))
        dur = max(1, int(t - tr_t0[v]))
        r = C.reward_parts(tr, dur, None if nxt is None else nxt.p_match, refs, cfg)["total"]
        if deep:
            learn.add_transition(tr_obs[v], tr.action, r, nxt, dur, cfg)
            tr_obs[v] = None
        else:
            learn.update(tr.state, tr.action, r, None if nxt is None else nxt.state,
                         None if nxt is None else nxt.mask, dur, cfg)
        stats["updates"] += 1
        stats["reward_sum"] += r
        tr_open[v] = False

    def end_move(v, t, outcome):
        m = cur[v]
        if outcome == "arrived":
            frac = 1.0
        else:
            frac = min(1.0, (t - m["t0"]) * slot_min / max(m["minutes"], 1e-9))
        m.update(t1=int(t), outcome=outcome, frac=float(frac),
                 cost=float(frac * m["km"] * fpk))
        moving[v] = False
        cur[v] = None
        if tr_open[v]:
            tr_mmin[v] += frac * m["minutes"]
            tr_cost[v] += m["cost"]

    if hasattr(policy, "reset"):
        policy.reset(sc)

    for t in range(T):
        online = dr.online[:, t]
        online_by_slot[t] = online.sum()
        online_so_far[online] += 1
        fresh = dr.shift_start[:, t]
        if fresh.any():
            node[fresh] = dr.home_node[fresh]
            busy_until[fresh] = t
            for v in np.flatnonzero(fresh):
                v = int(v)
                if moving[v]:
                    end_move(v, t, "shift")
                close(v, t)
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
        if learn is not None:
            for v in np.flatnonzero(tr_open & ~online & (busy_until <= t)):
                close(int(v), t)                              # the shift is over
        occupied = online & (busy_until > t)
        busy_by_slot[t] = occupied.sum()

        sl = rq.of_slot(t)
        m = sl.stop - sl.start
        if m > 0:
            if online_by_slot[t] > 0:
                n_servable += m
                stats["coverable"] += m
            avail = np.where(online & (busy_until <= t))[0]
            if len(avail):
                p = int(tl.profile[t])
                ro = rq.o[sl].astype(np.int32)
                rd = rq.d[sl].astype(np.int32)
                gn = node[avail]
                G = np.broadcast_to(gn[None, :], (m, len(avail)))
                O = np.broadcast_to(ro[:, None], (m, len(avail)))
                D = np.broadcast_to(rd[:, None], (m, len(avail)))
                U = um.utility(G, O, D, p)
                OC = um.occupancy_slots(G, O, D, p)
                FS = um.feasible(G, O)
                if du is None:
                    Ud, OCd, FSd, ok = U, OC, FS, FS
                else:
                    Ud = du.utility(G, O, D, p)
                    OCd = du.occupancy_slots(G, O, D, p)
                    FSd = du.feasible(G, O)
                    ok = FSd & FS
                stats["covered"] += int(FS.any(axis=1).sum())
                ctx = SlotContext(
                    t=t, profile=p,
                    req_idx=np.arange(sl.start, sl.stop), req_o=ro, req_d=rd,
                    drv_idx=avail, drv_node=gn, utility=Ud, occupancy=OCd, feasible=FSd,
                    cum_utility=cum_u, busy_slots=busy, online_so_far=online_so_far,
                    n_trips=n_trips, group=dr.group, online_total=online_total)
                pairs = policy.assign(ctx)
                if pairs is not None and len(pairs) > 0:
                    pairs = np.asarray(pairs, np.int64).reshape(-1, 2)
                    taken = np.zeros(len(avail), bool)
                    for ri, dj in pairs:
                        if taken[dj] or not ok[ri, dj]:
                            continue
                        taken[dj] = True
                        v = int(avail[dj])
                        u = float(U[ri, dj])
                        oc = int(OC[ri, dj])
                        if moving[v]:
                            end_move(v, t, "ride")
                        a_from.append(int(gn[dj]))
                        pick_km.append(float(dist[gn[dj], ro[ri]]))
                        pick_min.append(float(tau_w[gn[dj], ro[ri], p]))
                        cum_u[v] += u
                        n_trips[v] += 1
                        busy[v] += oc
                        busy_until[v] = t + oc
                        node[v] = int(rd[ri])
                        last_assign[v] = len(a_req)
                        a_req.append(int(sl.start + ri))
                        a_drv.append(v)
                        a_slot.append(t)
                        a_u.append(u)
                        a_occ.append(oc)
                        spell[v] = 0
                        last_from[v] = -1
                        next_ok[v] = t + oc
                        if tr_open[v]:
                            tr_value[v] += u
                            tr_busy[v] += oc
                    if hasattr(policy, "observe"):
                        policy.observe(ctx, pairs)

        # ---- repositioning: drivers the dispatcher left free decide where to wait
        if mover is not None:
            free = online & (busy_until <= t)
            cand = np.flatnonzero(free & ~moving & (next_ok <= t))
            if len(cand):
                p = int(tl.profile[t])
                h = int(tl.hour_index[t])
                where = np.where(moving, [mv["dest"] if mv else 0 for mv in cur], node)
                counts = np.bincount(where[free], minlength=world.K).astype(float)
                lam = world.forecast.per_hour(h)
                dem_all = world.kernel @ lam
                Dk = dem_all * (slot_min / 60.0)
                Sk = world.kernel @ counts
                hours = online_so_far * slot_h
                d_rate = C.rate_deficits(cum_u, hours, min_h)
                d_busy = C.busy_deficits(busy, online_so_far, hours, min_h)
                for v in cand:
                    v = int(v)
                    g = int(node[v])
                    opp_all = Dk / (np.maximum(Sk - world.kernel[:, g], 0.0) + 1.0)
                    obs = world.observe(g, p, h, int(left[v, t]), d_rate[v], d_busy[v], counts,
                                        last_from=int(last_from[v]),
                                        moves_in_spell=int(spell[v]), lam_hour=lam,
                                        opp_all=opp_all, demand_all=dem_all)
                    close(v, t, obs)
                    a, _info = mover.choose(obs, rng)
                    stats["decisions"] += 1
                    if a > 0:
                        z = int(obs.dests[a])
                        minutes = float(tau_w[g, z, p])
                        k = C.slots_for(minutes, slot_min)
                        mid = t + max(1, int(np.ceil(minutes / (2.0 * slot_min) - 1e-9)))
                        spell[v] += 1
                        mv = {"driver": v, "t0": int(t), "from": g, "dest": z,
                              "km": float(dist[g, z]), "minutes": minutes, "arr": int(t + k),
                              "mid": int(mid), "spell": int(spell[v]), "t1": None,
                              "outcome": "open", "frac": 0.0, "cost": 0.0, "action": int(a)}
                        moves.append(mv)
                        cur[v] = mv
                        moving[v] = True
                        last_from[v] = g
                        counts[g] -= 1
                        counts[z] += 1
                        Sk += world.kernel[:, z] - world.kernel[:, g]
                    else:
                        next_ok[v] = t + 1
                    if learn is not None:
                        tr_open[v] = True
                        if deep:
                            tr_obs[v] = obs
                        tr_state[v], tr_action[v], tr_t0[v] = obs.state, a, t
                        tr_value[v] = tr_busy[v] = tr_idle[v] = 0
                        tr_mmin[v] = tr_cost[v] = 0.0
                        tr_p[v], tr_dr[v], tr_db[v] = obs.p_match, d_rate[v], d_busy[v]

        free_now = online & (busy_until <= t)
        idle_now = free_now & ~moving
        idle_slots[idle_now] += 1
        move_slots[moving] += 1
        if learn is not None:
            tr_idle[tr_open & idle_now] += 1

    for v in np.flatnonzero(moving):
        cur[int(v)]["t1"] = int(T)
    for v in range(n):
        close(v, T)

    res = EpisodeResult(
        cum_utility=cum_u, busy_slots=busy, online_slots=online_total.copy(),
        n_trips=n_trips, group=dr.group.copy(), online_hours=online_total * tl.slot_hours,
        assign_req=np.asarray(a_req, np.int32), assign_drv=np.asarray(a_drv, np.int32),
        assign_slot=np.asarray(a_slot, np.int32), assign_utility=np.asarray(a_u, float),
        assign_occupancy=np.asarray(a_occ, np.int32), n_requests=rq.n,
        n_servable=n_servable, busy_by_slot=busy_by_slot, online_by_slot=online_by_slot,
        method=method or type(policy).__name__)
    res.meta["state"] = {"node": node, "busy_until": busy_until,
                         "online_so_far": online_so_far, "last_assign": last_assign,
                         "stop_slot": T}
    res.meta["assign_from"] = np.asarray(a_from, np.int32)
    done = [mv for mv in moves if mv["outcome"] != "open"]
    res.meta["reposition"] = {
        "mode": getattr(mover, "mode", "off") if mover is not None else "off",
        "moves": moves, "started": len(moves),
        "arrived": sum(mv["outcome"] == "arrived" for mv in moves),
        "interrupted": sum(mv["outcome"] == "ride" for mv in moves),
        "cancelled": sum(mv["outcome"] == "shift" for mv in moves),
        "km": float(sum(mv["frac"] * mv["km"] for mv in done)),
        "minutes": float(sum(mv["frac"] * mv["minutes"] for mv in done)),
        "cost": float(sum(mv["cost"] for mv in done)),
        "idle_slots": idle_slots, "move_slots": move_slots,
        "pickup_km": np.asarray(pick_km, float), "pickup_min": np.asarray(pick_min, float),
        **stats}
    return res
