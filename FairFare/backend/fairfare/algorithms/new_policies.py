"""New allocation rules for the app (docs/specs/algorithms.md, section 1).

Every rule follows the research policy protocol (``reset(scenario)``,
``assign(ctx) -> (a, 2)`` pairs of (request row, driver column)), plus the two
app hooks ``sync(state)`` and ``explain_candidates(ctx, row)``. Importing this
module registers them in :mod:`fairfare.algorithms.registry`.

* ``nearest``         the closest free driver, request by request.
* ``ours_hungarian``  FairFare's learned scores solved as one optimal matching
                      (learned values + KM matching, the DiDi KDD 2018 idea).
* ``ours_riders``     FairFare + riders: FairFare's fair scores without the learned
                      future value, plus a rider term that grows while a rider
                      waits, one optimal matching, and no refusals (the research
                      lab's rule B with the no-refusal floor, docs/RESEARCH_LAB.md).

Matchings reuse the research ``ltf.methods.classical._hungarian``. Pairs that
may not be matched (infeasible, or not worth anything) get weight 0 there, so
the result is the true maximum-weight matching over the allowed pairs: a pair
of weight 0 is the same as leaving the request and the driver unmatched.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from . import registry as R

EPS = 1e-12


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
# ours_riders: FairFare + riders (docs/RESEARCH_LAB.md, rule B + no-refusal floor)
# --------------------------------------------------------------------------
RIDER_FILE = "rider_term.json"
RIDER_BETA = 0.5        # a served rider is worth half a typical trip on top of the trip,
RIDER_KAPPA = 1.0       # growing to a whole typical trip at the end of their patience
RIDER_FLOOR = 1e-6      # x U: the largest weight a pair that scores <= 0 can get


def wait_fraction(ctx) -> np.ndarray:
    """How far through their patience each row's rider is: 0 just asked, 1 last chance.

    The live engine sets ``ctx.req_wait_frac`` (seconds waited / patience); the
    research lab gives ``req_age`` and ``patience`` in slots; in the research
    environment a request lives one slot, so every rider has just asked (0).
    """
    w = getattr(ctx, "req_wait_frac", None)
    if w is not None:
        return np.clip(np.asarray(w, float), 0.0, 1.0)
    age = getattr(ctx, "req_age", None)
    if age is not None:
        patience = max(int(getattr(ctx, "patience", 0) or 0), 1)
        return np.clip(np.asarray(age, float) / patience, 0.0, 1.0)
    return np.zeros(len(ctx.req_o))


def no_refusal_weights(score, trip_value: float) -> np.ndarray:
    """Matching weights that keep every feasible pair: a score above the floor
    (``RIDER_FLOOR x U``) is its own weight; a lower one gets a weight in
    (0, floor], larger for a less negative score. An optimal matching on
    positive weights never leaves a rider and a driver of a feasible pair both
    unmatched (adding the pair would raise the total), and the floor is so small
    that such pairs only fill drivers nothing better wants."""
    U = max(float(trip_value), 1e-12)
    eps = RIDER_FLOOR * U
    s = np.asarray(score, float)
    return np.where(s > eps, s, eps / (1.0 + np.maximum(0.0, -s) / U))


def _riders_class():
    from ltf.methods.momaql import MOMAQL

    class FairFareRiders(MOMAQL):
        """FairFare + riders (Gap 3: riders were missing from the objective).

            score(i, j) = u_ij - pay penalty - access penalty + U * beta * (1 + kappa * w_i)

        * pay and access penalties: FairFare's own (``ours``: value per hour within
          and between groups, busy share), from the same trackers;
        * no learned future value: in the research lab the learned table is what
          made FairFare decline riders (it learns only from trips, never from
          waiting, so it overrates staying put), and without it the rule serves
          more riders and earns more;
        * the rider term: U = the typical trip value (mean positive value of
          FairFare's trips on the training week, ``rider_term.json``), beta, kappa
          as validated on training data, w_i = ``wait_fraction``;
        * one optimal matching per batch on ``no_refusal_weights``: a rider and a
          free driver who can reach each other are never both left unmatched.
        """

        no_refusal = True
        score_parts = ("value", "pay_penalty", "access_penalty", "rider")

        def trip_value(self, ctx=None) -> float:
            if self.U is None:
                # no rider term file (tests, the Learn toy): this batch's typical value
                u = (np.asarray(ctx.utility, float)[np.asarray(ctx.feasible, bool)]
                     if ctx is not None else np.empty(0))
                u = u[u > 0]
                self.U = float(u.mean()) if len(u) else 1.0
                self.U_source = "the first batch (no rider term computed)"
            return float(self.U)

        def rider_bonus(self, ctx) -> np.ndarray:
            """The rider term of every row: U * beta * (1 + kappa * w)."""
            return self.trip_value(ctx) * self.beta * (1.0 + self.kappa * wait_fraction(ctx))

        def _score(self, ctx, ri, ci):
            gj = ctx.drv_idx[ci]
            u = ctx.utility[ri, ci]
            occ = ctx.occupancy[ri, ci].astype(float)
            r = u - self._penalty(gj, u, occ)
            b = self._bucket(gj)
            adv = np.maximum(1, (occ * self.cfg.time.slot_minutes / 60.0).astype(int))
            prof_next = (ctx.profile // 24) * 24 + (ctx.profile + adv) % 24
            return r + self.rider_bonus(ctx)[ri], r, occ, gj, b, prof_next

        def assign(self, ctx, learn: bool = False) -> np.ndarray:
            if learn:
                raise ValueError("FairFare + riders has no value table to learn")
            if ctx.m == 0 or ctx.k == 0:
                return _empty()
            ri, ci = np.nonzero(ctx.feasible)
            if len(ri) == 0:
                return _empty()
            W = np.zeros((ctx.m, ctx.k))
            W[ri, ci] = no_refusal_weights(self._score(ctx, ri, ci)[0], self.trip_value(ctx))
            pairs = _optimal_matching(W, ctx.feasible)
            for bi, bj in pairs:
                v = int(ctx.drv_idx[bj])
                self._tr_fair.apply(v, float(self._increment(
                    np.array([v]), np.array([ctx.utility[bi, bj]]))[0]))
                self._tr_util.apply(v, float(ctx.occupancy[bi, bj]) / self._online[v])
            return _as_pairs(pairs)

        def explain_candidates(self, ctx, row: int) -> list[dict]:
            """Registry rows (value, pay within / between, access, future = 0) plus
            ``rider``; score = value - pay - access + rider, best first."""
            ci = np.flatnonzero(ctx.feasible[row])
            if len(ci) == 0:
                return []
            ri = np.full(len(ci), int(row), np.int64)
            u = np.asarray(ctx.utility[ri, ci], float)
            occ = ctx.occupancy[ri, ci].astype(float)
            gj = ctx.drv_idx[ci]
            sw, sb = R._pay_scales(self)
            pw, pb = R._pay_parts(self, self._tr_fair, gj, u, sw, sb)
            acc = R._access(self, gj, occ)
            score = self._score(ctx, ri, ci)[0]
            rows = R._rows(ctx, ci, u, pw, pb, acc, np.zeros(len(ci)), score, occ)
            bonus = float(self.rider_bonus(ctx)[row])
            for r in rows:
                r["rider"] = bonus
            return rows

    return FairFareRiders


_RIDERS = None


def riders_class():
    global _RIDERS
    if _RIDERS is None:
        _RIDERS = _riders_class()
    return _RIDERS


def make_ours_riders(cfg, n_nodes: int, U: float | None = None, beta: float = RIDER_BETA,
                     kappa: float = RIDER_KAPPA):
    """FairFare + riders with FairFare's fairness settings (``registry.new_momaql``).
    ``U`` None: taken from the first batch it sees (untrained use only)."""
    base = R.new_momaql("ours", cfg, n_nodes)
    cls = riders_class()
    agent = cls.__new__(cls)
    agent.__dict__.update(base.__dict__)
    agent.name = "FairFare + riders"
    agent.U = None if U is None else float(U)
    agent.U_source = RIDER_FILE if U is not None else None
    agent.beta = float(beta)
    agent.kappa = float(kappa)
    agent.trained = U is not None
    return agent


def load_rider_term(models_dir) -> dict | None:
    """The city's rider term (``rider_term.json``), or None."""
    if models_dir is None:
        return None
    f = Path(models_dir) / RIDER_FILE
    if not f.exists():
        return None
    ref = json.loads(f.read_text())
    if not (isinstance(ref.get("U"), (int, float)) and math.isfinite(ref["U"])
            and ref["U"] > 0):
        raise ValueError(f"{f} has no positive trip value U")
    return ref


def rider_reference(cfg, train_scenario, models_dir) -> dict:
    """The rider term's trip value U for a city: the mean positive value of the
    trips FairFare (``ours``, its trained table) makes on the training week, in
    the dispatcher's view. The research lab validated beta on exactly this U
    (``lab.experiments.make_bench``), so the test week is never looked at."""
    from ..engine.replay import run_replay

    pol = R.make_policy("ours", cfg, train_scenario, models_dir=models_dir)
    res = run_replay(train_scenario, pol, None, method="ours")
    u = np.asarray(res.assign_utility, float)
    u = u[u > 0]
    if len(u) == 0:
        raise ValueError("FairFare made no trip worth anything on the training week")
    return {"U": float(u.mean()), "beta": RIDER_BETA, "kappa": RIDER_KAPPA,
            "floor": RIDER_FLOOR, "trips": int(len(u)),
            "definition": "mean positive trip value of FairFare (ours) on the training "
                          "week, dispatcher's view"}


# --------------------------------------------------------------------------
# factories and registration
# --------------------------------------------------------------------------
def _nearest(cfg, scenario, models_dir=None, allow_untrained=False):
    return NearestPolicy(cfg)


def _ours_hungarian(cfg, scenario, models_dir=None, allow_untrained=False):
    agent = make_ours_hungarian(cfg, scenario.n_nodes)
    R.load_value_table(agent, "ours", models_dir, allow_untrained)
    return agent


def _ours_riders(cfg, scenario, models_dir=None, allow_untrained=False):
    ref = load_rider_term(models_dir)
    if ref is None:
        if not allow_untrained:
            raise FileNotFoundError(
                f"no rider term ({RIDER_FILE}) in {models_dir}; compute it with "
                f"`python -m fairfare.training <city> --rider-term`")
        return make_ours_riders(cfg, scenario.n_nodes)
    return make_ours_riders(cfg, scenario.n_nodes, U=ref["U"],
                            beta=ref.get("beta", RIDER_BETA), kappa=ref.get("kappa", RIDER_KAPPA))


R.register("nearest", _nearest)
R.register("ours_hungarian", _ours_hungarian)
R.register("ours_riders", _ours_riders)
