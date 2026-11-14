"""Exact, slot-by-slot replay of the research environment (CONTRACTS 6.1).

``run_replay`` is ``ltf.sim.env.Environment.run`` line by line (same order of
operations, same capacity rule, same ``n_servable``, same ``observe`` hook),
with three additions the app needs:

* ``dispatch_utility``: the policy decides on what the dispatcher believes
  (travel tables built before the test week) while the credited utility and the
  occupied slots come from the world (``scenario.utility``).
* ``stop_slot``: stop before a slot and hand back the fleet state, so the live
  engine can continue in continuous time from exactly that point.
* ``record_hours``: one snapshot per simulated hour, for week timelines.

With ``dispatch_utility=None`` and ``stop_slot=None`` the result equals
``Environment(scenario).run(policy)`` array for array.
"""
from __future__ import annotations

import numpy as np


def _hour_snapshot(h, cum_u, busy, online_so_far, served, requests) -> dict:
    return {"h": int(h), "cum_utility": cum_u.copy(), "busy_slots": busy.copy(),
            "online_so_far": online_so_far.copy(), "served": int(served),
            "requests": int(requests)}


def run_replay(scenario, policy, dispatch_utility=None, method: str = "",
               stop_slot: int | None = None, record_hours: bool = False):
    """Run `policy` over `scenario` exactly as the research environment does.

    Returns an ``ltf.sim.env.EpisodeResult``. ``res.meta`` holds:

    * ``"state"``: per-driver numpy arrays ``node``, ``busy_until`` (slot),
      ``online_so_far`` (slots) and ``last_assign`` (index of the driver's
      latest trip in the ``assign_*`` arrays, or -1), taken just before
      ``stop_slot`` (or after the last slot).
    * ``"assign_from"``: the driver's node when each trip was assigned.
    * ``"hourly"`` (``record_hours=True``): one entry per completed hour,
      ``{"h", "cum_utility", "busy_slots", "online_so_far", "served",
      "requests"}``; ``h`` counts hours since the week start (1..168) and the
      arrays are the state at that moment.

    With ``stop_slot`` the slot arrays (``busy_by_slot``, ``online_by_slot``)
    are filled up to ``stop_slot - 1`` and ``n_requests`` counts the requests
    of the slots that were run; ``online_slots`` / ``online_hours`` stay the
    full-horizon schedule, as in the research result.
    """
    from ltf.sim.env import EpisodeResult, SlotContext

    sc = scenario
    tl, dr, rq, um = sc.timeline, sc.drivers, sc.requests, sc.utility
    du = dispatch_utility
    n, T = dr.n, tl.n_slots
    stop = T if stop_slot is None else int(min(max(int(stop_slot), 0), T))
    slots_per_hour = max(1, int(round(60 / tl.slot_minutes)))

    cum_u = np.zeros(n)
    busy = np.zeros(n, np.int32)
    online_so_far = np.zeros(n, np.int32)
    n_trips = np.zeros(n, np.int32)
    node = dr.home_node.astype(np.int32).copy()
    busy_until = np.zeros(n, np.int32)          # slot when driver frees up
    online_total = dr.online_slots
    last_assign = np.full(n, -1, np.int64)

    a_req, a_drv, a_slot, a_u, a_occ, a_from = [], [], [], [], [], []
    busy_by_slot = np.zeros(T, np.int32)
    online_by_slot = np.zeros(T, np.int32)
    n_servable = 0
    hourly: list[dict] | None = [] if record_hours else None

    if hasattr(policy, "reset"):
        policy.reset(sc)

    for t in range(stop):
        if hourly is not None and t > 0 and t % slots_per_hour == 0:
            hourly.append(_hour_snapshot(t // slots_per_hour, cum_u, busy, online_so_far,
                                         len(a_req), rq.start[t]))
        online = dr.online[:, t]
        online_by_slot[t] = online.sum()
        online_so_far[online] += 1
        # a driver returning for a new shift starts from their home node
        fresh = dr.shift_start[:, t]
        if fresh.any():
            node[fresh] = dr.home_node[fresh]
            busy_until[fresh] = t
        occupied = online & (busy_until > t)
        busy_by_slot[t] = occupied.sum()

        sl = rq.of_slot(t)
        m = sl.stop - sl.start
        if m == 0:
            continue
        if online_by_slot[t] > 0:
            n_servable += m

        avail = np.where(online & (busy_until <= t))[0]
        if len(avail) == 0:
            continue

        p = int(tl.profile[t])
        ro = rq.o[sl].astype(np.int32)
        rd = rq.d[sl].astype(np.int32)
        gn = node[avail]
        # (m,k) pairing tensors: the world's, and the dispatcher's view of them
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

        ctx = SlotContext(
            t=t, profile=p,
            req_idx=np.arange(sl.start, sl.stop), req_o=ro, req_d=rd,
            drv_idx=avail, drv_node=gn, utility=Ud, occupancy=OCd, feasible=FSd,
            cum_utility=cum_u, busy_slots=busy, online_so_far=online_so_far,
            n_trips=n_trips, group=dr.group, online_total=online_total)

        pairs = policy.assign(ctx)
        if pairs is None or len(pairs) == 0:
            continue
        pairs = np.asarray(pairs, np.int64).reshape(-1, 2)

        # apply, enforcing capacity: one open trip per driver per slot
        taken = np.zeros(len(avail), bool)
        for ri, dj in pairs:
            if taken[dj] or not ok[ri, dj]:
                continue
            taken[dj] = True
            v = int(avail[dj])
            u = float(U[ri, dj])
            oc = int(OC[ri, dj])
            a_from.append(int(gn[dj]))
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

        if hasattr(policy, "observe"):
            policy.observe(ctx, pairs)

    if hourly is not None and stop > 0 and stop % slots_per_hour == 0:
        hourly.append(_hour_snapshot(stop // slots_per_hour, cum_u, busy, online_so_far,
                                     len(a_req), rq.start[stop]))

    res = EpisodeResult(
        cum_utility=cum_u, busy_slots=busy,
        online_slots=online_total.copy(), n_trips=n_trips,
        group=dr.group.copy(),
        online_hours=online_total * tl.slot_hours,
        assign_req=np.asarray(a_req, np.int32),
        assign_drv=np.asarray(a_drv, np.int32),
        assign_slot=np.asarray(a_slot, np.int32),
        assign_utility=np.asarray(a_u, float),
        assign_occupancy=np.asarray(a_occ, np.int32),
        n_requests=rq.n if stop == T else int(rq.start[stop]),
        n_servable=n_servable,
        busy_by_slot=busy_by_slot, online_by_slot=online_by_slot,
        method=method or type(policy).__name__)
    res.meta["state"] = {"node": node, "busy_until": busy_until,
                         "online_so_far": online_so_far, "last_assign": last_assign,
                         "stop_slot": stop}
    res.meta["assign_from"] = np.asarray(a_from, np.int32)
    if hourly is not None:
        res.meta["hourly"] = hourly
    return res
