"""New allocation rules for the app (docs/specs/algorithms.md, section 1).

Every rule follows the research policy protocol (``reset(scenario)``,
``assign(ctx) -> (a, 2)`` pairs of (request row, driver column)), plus the two
app hooks ``sync(state)`` and ``explain_candidates(ctx, row)``. Importing this
module registers them in :mod:`fairfare.algorithms.registry`.

* ``nearest``         the closest free driver, request by request.
* ``hungarian``       the maximum-total-value matching of each batch.
* ``ours_hungarian``  FairFare's learned scores solved as one optimal matching
                      (learned values + KM matching, the DiDi KDD 2018 idea).
* ``nash_hours``      hours-weighted Nash welfare on pay per hour.
* ``maxmin_rate``     lowest pay per hour among drivers within 25% of the best value.

Matchings reuse the research ``ltf.methods.classical._hungarian``. Pairs that
may not be matched (infeasible, or not worth anything) get weight 0 there, so
the result is the true maximum-weight matching over the allowed pairs: a pair
of weight 0 is the same as leaving the request and the driver unmatched.
"""
from __future__ import annotations

import numpy as np

from . import registry as R

EPS = 1e-12
VALUE_BUDGET = 0.25        # maxmin_rate: give up at most 25% of the best value
OUT_OF_BUDGET = 1e6        # maxmin_rate: explain() ranks out-of-budget drivers last
MIN_HOURS_NASH = 0.5       # nash_hours: hours online so far count as at least 30 min
MIN_HOURS_RATE = 1.0       # maxmin_rate: pay per hour uses at least one hour
KAPPA_SHARE = 0.10         # nash_hours: kappa = 10% of the fleet's mean pay per hour


def _empty() -> np.ndarray:
    return np.empty((0, 2), np.int64)


def _as_pairs(pairs) -> np.ndarray:
    return np.asarray(pairs, np.int64).reshape(-1, 2)


def _optimal_matching(weight: np.ndarray, allowed: np.ndarray) -> list[tuple[int, int]]:
    """Maximum-total-weight matching over the allowed pairs with weight > 0.

    Disallowed and non-positive pairs get weight 0 and every cell is offered
    to the research Hungarian routine, which then drops weight-0 pairs. (Marking
    them infeasible instead would make it prefer *more* pairs over a higher
    total, which is not what "best total" means.)
    """
    from ltf.methods.classical import _hungarian

    w = np.where(allowed, np.asarray(weight, float), 0.0)
    w = np.where(w > 0.0, w, 0.0)
    if not (w > 0.0).any():
        return []
    return _hungarian(w, np.ones(w.shape, bool), require_positive=True)


class _Rule:
    """Shared plumbing: settings, reset, and explanation rows."""

    name = "rule"
    score_label = "score"

    def __init__(self, cfg):
        self.cfg = cfg
        self.slot_hours = cfg.time.slot_minutes / 60.0
        self._dist = None

    def reset(self, scenario) -> None:
        graph = getattr(scenario, "graph", None)
        self._dist = None if graph is None else np.asarray(graph.dist)

    def sync(self, state) -> None:
        """Nothing to rebuild: the rule reads what happened from the context."""

    # -- helpers ----------------------------------------------------------
    def _pickup_km(self, ctx, rows, cols) -> np.ndarray | None:
        if self._dist is None:
            return None
        return np.asarray(self._dist[ctx.drv_node[cols], ctx.req_o[rows]], float)

    def _hours_so_far(self, ctx, drv: np.ndarray) -> np.ndarray:
        return np.asarray(ctx.online_so_far, float)[drv] * self.slot_hours

    def _rows(self, ctx, row, ci, score, tiebreak=None, extra=None) -> list[dict]:
        """Registry-shaped explanation rows: value = score, no penalty parts."""
        ri = np.full(len(ci), int(row))
        u = np.asarray(ctx.utility[ri, ci], float)
        km = self._pickup_km(ctx, ri, ci)
        tb = u if tiebreak is None else tiebreak
        order = sorted(range(len(ci)), key=lambda k: (-score[k], -tb[k], int(ci[k])))
        out = []
        for k in order:
            c = int(ci[k])
            gid = int(ctx.drv_idx[c])
            r = {"driver_col": c, "driver_id": gid, "value": float(score[k]),
                 "pay_penalty": 0.0, "pay_within": 0.0, "pay_between": 0.0,
                 "access_penalty": 0.0, "future": 0.0, "score": float(score[k]),
                 "occupancy_slots": int(ctx.occupancy[row, c]),
                 "group": int(ctx.group[gid]), "score_label": self.score_label,
                 "utility": float(u[k])}
            if km is not None:
                r["pickup_km"] = float(km[k])
            for key, vals in (extra or {}).items():
                v = vals[k]
                r[key] = bool(v) if isinstance(v, (bool, np.bool_)) else float(v)
            out.append(r)
        return out


# --------------------------------------------------------------------------
# nearest
# --------------------------------------------------------------------------
class NearestPolicy(_Rule):
    """The closest free driver, request by request (how ride apps started).

    Requests are served in arrival order (row order). Each takes the free
    feasible driver with the smallest pickup distance
    ``graph.dist[driver node, pickup]``; ties go to the higher value. It
    assigns even when the value is low or negative: distance is all it sees.
    """

    name = "Nearest driver"
    score_label = "minus pickup distance (km): closer is better"

    def _check(self):
        if self._dist is None:
            raise RuntimeError("reset the policy with a scenario (it needs the road graph)")

    def assign(self, ctx) -> np.ndarray:
        if ctx.m == 0 or ctx.k == 0:
            return _empty()
        self._check()
        free = np.ones(ctx.k, bool)
        pairs = []
        for i in range(ctx.m):
            ci = np.flatnonzero(ctx.feasible[i] & free)
            if len(ci) == 0:
                continue
            km = self._pickup_km(ctx, np.full(len(ci), i), ci)
            u = np.asarray(ctx.utility[i, ci], float)
            j = int(ci[np.lexsort((ci, -u, km))[0]])
            pairs.append((i, j))
            free[j] = False
        return _as_pairs(pairs)

    def explain_candidates(self, ctx, row: int) -> list[dict]:
        self._check()
        ci = np.flatnonzero(ctx.feasible[row])
        if len(ci) == 0:
            return []
        km = self._pickup_km(ctx, np.full(len(ci), int(row)), ci)
        return self._rows(ctx, row, ci, -km)


# --------------------------------------------------------------------------
# hungarian
# --------------------------------------------------------------------------
class HungarianPolicy(_Rule):
    """Batch optimal matching: the largest total value for each batch.

    Solves the assignment problem on ``ctx.utility`` (Hungarian / Kuhn-Munkres
    method) over feasible pairs with positive value. With one request it is the
    same as taking the highest value; with several it can beat greedy, which
    may grab one big pairing and block two good ones.
    """

    name = "Batch optimal matching"
    score_label = "value of the trip"

    def assign(self, ctx) -> np.ndarray:
        if ctx.m == 0 or ctx.k == 0:
            return _empty()
        u = np.asarray(ctx.utility, float)
        return _as_pairs(_optimal_matching(u, ctx.feasible & (u > 0.0)))

    def explain_candidates(self, ctx, row: int) -> list[dict]:
        ci = np.flatnonzero(ctx.feasible[row])
        if len(ci) == 0:
            return []
        return self._rows(ctx, row, ci, np.asarray(ctx.utility[row, ci], float))


# --------------------------------------------------------------------------
# nash_hours
# --------------------------------------------------------------------------
class NashHoursPolicy(_Rule):
    """Hours-weighted Nash welfare on pay per hour.

    Welfare ``W = sum_j h_j * log(o_j / h_j + kappa)`` with ``o_j`` what driver
    j earned so far, ``h_j`` hours online so far (at least 30 min) and
    ``kappa`` 10% of the fleet's mean pay per hour. Giving driver j a trip
    worth ``u`` raises W by

        gain = h_j * log(1 + u / (o_j + kappa * h_j))

    and each batch is solved as the matching with the largest total gain
    (positive values only). For a small trip the gain is about
    ``u / (o_j / h_j + kappa)``: the same trip helps a driver with a low pay
    per hour the most, however many hours they work.

    Why the ``h_j`` weights matter: without them, Nash welfare on rates equals
    Nash welfare on totals, ``sum log(o_j / H_j) = sum log o_j - sum log H_j``
    and the last sum does not depend on the dispatch. The gain then favours a
    low *total*, the old rule's blind spot. The hours weights are what make it
    hours-aware.

    Earnings below zero count as zero, so the logarithm is always defined.
    """

    name = "Hours-weighted Nash welfare"
    score_label = "gain in hours-weighted Nash welfare"

    def _state(self, ctx):
        cum = np.asarray(ctx.cum_utility, float)
        hours = np.asarray(ctx.online_so_far, float) * self.slot_hours
        on = hours > 0
        earned = float(cum[on].sum())
        if on.any() and earned > EPS:
            mean_rate = earned / float(hours[on].sum())
        else:   # no earnings yet: a typical positive trip value, as if earned in an hour
            u = np.asarray(ctx.utility, float)
            pos = u[ctx.feasible & (u > 0.0)]
            mean_rate = float(pos.mean()) if len(pos) else 1.0
        kappa = max(KAPPA_SHARE * mean_rate, EPS)
        h = np.maximum(hours, MIN_HOURS_NASH)
        o = np.maximum(cum, 0.0)
        return o, h, kappa

    @staticmethod
    def _gain(o, h, kappa, u):
        base = o + kappa * h
        return h * np.log(np.maximum(1.0 + u / base, 1e-12))

    def gains(self, ctx) -> tuple[np.ndarray, float]:
        """(m, k) welfare gain of every pairing, and kappa."""
        o, h, kappa = self._state(ctx)
        gj = np.asarray(ctx.drv_idx)
        u = np.asarray(ctx.utility, float)
        return self._gain(o[gj][None, :], h[gj][None, :], kappa, u), kappa

    def assign(self, ctx) -> np.ndarray:
        if ctx.m == 0 or ctx.k == 0:
            return _empty()
        g, _ = self.gains(ctx)
        u = np.asarray(ctx.utility, float)
        return _as_pairs(_optimal_matching(g, ctx.feasible & (u > 0.0)))

    def explain_candidates(self, ctx, row: int) -> list[dict]:
        ci = np.flatnonzero(ctx.feasible[row])
        if len(ci) == 0:
            return []
        o, h, kappa = self._state(ctx)
        gj = np.asarray(ctx.drv_idx)[ci]
        u = np.asarray(ctx.utility[row, ci], float)
        gain = self._gain(o[gj], h[gj], kappa, u)
        return self._rows(ctx, row, ci, gain, extra={
            "earned_so_far": np.asarray(ctx.cum_utility, float)[gj],
            "hours_so_far": h[gj], "rate_so_far": o[gj] / h[gj],
            "kappa": np.full(len(ci), kappa),
            "gain_without_hours": gain / h[gj]})


# --------------------------------------------------------------------------
# maxmin_rate
# --------------------------------------------------------------------------
class MaxMinRatePolicy(_Rule):
    """Max-min pay per hour with a 25% value budget per request.

    Requests in arrival order. For each, the candidates are the free feasible
    drivers whose value is positive and at least 75% of the best value on
    offer; among them the one with the lowest pay per hour so far
    (``o_j / max(h_j, 1 h)``) gets the trip, ties to the higher value. The
    budget stops it from sending a far-away driver for a near-worthless trip.
    """

    name = "Max-min value per hour"
    score_label = ("minus pay per hour so far: lower earners first; drivers more than "
                   "25% below the best value are not eligible and rank last")

    def _rates(self, ctx, drv) -> tuple[np.ndarray, np.ndarray]:
        h = self._hours_so_far(ctx, drv)
        o = np.asarray(ctx.cum_utility, float)[drv]
        return o / np.maximum(h, MIN_HOURS_RATE), h

    def assign(self, ctx) -> np.ndarray:
        if ctx.m == 0 or ctx.k == 0:
            return _empty()
        gj = np.asarray(ctx.drv_idx)
        o = np.asarray(ctx.cum_utility, float)[gj].copy()        # local, per column
        h = np.maximum(self._hours_so_far(ctx, gj), MIN_HOURS_RATE)
        free = np.ones(ctx.k, bool)
        pairs = []
        for i in range(ctx.m):
            ci = np.flatnonzero(ctx.feasible[i] & free)
            if len(ci) == 0:
                continue
            u = np.asarray(ctx.utility[i, ci], float)
            best = float(u.max())
            ok = (u > 0.0) & (u >= (1.0 - VALUE_BUDGET) * best)
            if not ok.any():
                continue
            ci, u = ci[ok], u[ok]
            rate = o[ci] / h[ci]
            j = int(ci[np.lexsort((ci, -u, rate))[0]])
            pairs.append((i, j))
            free[j] = False
            o[j] += float(ctx.utility[i, j])
        return _as_pairs(pairs)

    def explain_candidates(self, ctx, row: int) -> list[dict]:
        ci = np.flatnonzero(ctx.feasible[row])
        if len(ci) == 0:
            return []
        gj = np.asarray(ctx.drv_idx)[ci]
        u = np.asarray(ctx.utility[row, ci], float)
        floor = (1.0 - VALUE_BUDGET) * float(u.max())
        ok = (u > 0.0) & (u >= floor)
        rate, h = self._rates(ctx, gj)
        score = np.where(ok, -rate, -rate - OUT_OF_BUDGET)
        return self._rows(ctx, row, ci, score, extra={
            "eligible": ok, "budget_floor": np.full(len(ci), floor),
            "earned_so_far": np.asarray(ctx.cum_utility, float)[gj],
            "hours_so_far": h, "rate_so_far": rate})


# --------------------------------------------------------------------------
# ours_hungarian
# --------------------------------------------------------------------------
def _momaql_class():
    from ltf.methods.momaql import MOMAQL

    class OursHungarian(MOMAQL):
        """FairFare's learned scores, solved as one optimal matching per batch.

        The DiDi idea (Xu et al., KDD 2018): learned values plus Kuhn-Munkres
        matching. Every feasible pairing gets FairFare's score at the start of
        the batch (``MOMAQL._score``: value minus pay and access penalties plus
        the learned future value), the matching with the largest total score is
        taken, pairs with score <= 0 are dropped, and the fairness trackers move
        for the chosen pairs exactly as ``MOMAQL.assign`` moves them.

        A MOMAQL subclass, so ``registry.explain`` and ``registry.resync``
        treat it exactly like ``ours``. Training (``learn=True``) keeps the
        research update.
        """

        def assign(self, ctx, learn: bool = False) -> np.ndarray:
            if learn:
                return super().assign(ctx, learn=True)
            if ctx.m == 0 or ctx.k == 0:
                return _empty()
            ri, ci = np.nonzero(ctx.feasible)
            if len(ri) == 0:
                return _empty()
            score = self._score(ctx, ri, ci)[0]
            S = np.zeros((ctx.m, ctx.k))
            S[ri, ci] = score
            pairs = _optimal_matching(S, ctx.feasible)
            for bi, bj in pairs:
                v = int(ctx.drv_idx[bj])
                self._tr_fair.apply(v, float(self._increment(
                    np.array([v]), np.array([ctx.utility[bi, bj]]))[0]))
                self._tr_util.apply(v, float(ctx.occupancy[bi, bj]) / self._online[v])
            return _as_pairs(pairs)

    return OursHungarian


_OURS_HUNGARIAN = None


def ours_hungarian_class():
    global _OURS_HUNGARIAN
    if _OURS_HUNGARIAN is None:
        _OURS_HUNGARIAN = _momaql_class()
    return _OURS_HUNGARIAN


def make_ours_hungarian(cfg, n_nodes: int):
    """An untrained ``ours`` agent (same settings as ``registry.new_momaql``)
    that matches each batch optimally."""
    base = R.new_momaql("ours", cfg, n_nodes)
    cls = ours_hungarian_class()
    agent = cls.__new__(cls)
    agent.__dict__.update(base.__dict__)
    agent.name = "Ours + optimal matching"
    return agent


# --------------------------------------------------------------------------
# factories and registration
# --------------------------------------------------------------------------
def _nearest(cfg, scenario, models_dir=None, allow_untrained=False):
    return NearestPolicy(cfg)


def _hungarian_rule(cfg, scenario, models_dir=None, allow_untrained=False):
    return HungarianPolicy(cfg)


def _nash_hours(cfg, scenario, models_dir=None, allow_untrained=False):
    return NashHoursPolicy(cfg)


def _maxmin_rate(cfg, scenario, models_dir=None, allow_untrained=False):
    return MaxMinRatePolicy(cfg)


def _ours_hungarian(cfg, scenario, models_dir=None, allow_untrained=False):
    agent = make_ours_hungarian(cfg, scenario.n_nodes)
    R.load_value_table(agent, "ours", models_dir, allow_untrained)
    return agent


R.register("nearest", _nearest)
R.register("hungarian", _hungarian_rule)
R.register("ours_hungarian", _ours_hungarian)
R.register("nash_hours", _nash_hours)
R.register("maxmin_rate", _maxmin_rate)
