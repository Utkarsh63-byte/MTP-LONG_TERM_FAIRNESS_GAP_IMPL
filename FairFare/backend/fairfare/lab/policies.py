"""Lab policies: rider-aware dispatch scores, zone prices, repositioning movers.

Rider-aware score (for any MOMAQL-family dispatcher, greedy or optimal matching):

    score'(i, j) = score(i, j) + U * [beta * (1 + kappa * age_i / P) + lambda_{zone(i)}]

* ``U``: typical trip value (mean positive trip value on the training week), so
  ``beta`` is in "trips": beta = 0.5 says serving a rider is worth half a typical
  trip on top of what the driver earns from it.
* ``kappa``: how fast that value grows while the rider waits (urgency).
* ``lambda_z``: a zone price from ``ZonePrices`` (online primal-dual), high where
  riders are being served less than the city average.

``in_reward=True`` also puts the bonus into the TD target, so a retrained value
table learns the rider term too.
"""
from __future__ import annotations

import math

import numpy as np


class RiderTerms:
    def __init__(self, trip_value: float, beta: float = 0.0, kappa: float = 0.0,
                 prices=None, hard_last: bool = False):
        self.U = float(trip_value)
        self.beta = float(beta)
        self.kappa = float(kappa)
        self.prices = prices
        self.hard_last = bool(hard_last)    # a rider at their last chance is always served
        self._key = None
        self._val = None

    def bonus(self, ctx) -> np.ndarray:
        key = (id(ctx), ctx.t)
        if key == self._key:
            return self._val
        m = len(ctx.req_o)
        b = np.zeros(m)
        if self.beta:
            age = getattr(ctx, "req_age", None)
            P = max(int(getattr(ctx, "patience", 0)), 1)
            urg = 0.0 if age is None else self.kappa * np.asarray(age, float) / P
            b += self.beta * (1.0 + urg)
        if self.prices is not None:
            b += self.prices.lam[np.asarray(ctx.req_o, np.int64)]
        if self.hard_last and getattr(ctx, "req_left", None) is not None:
            b = np.where(np.asarray(ctx.req_left) <= 0, 1e6, b)
        self._key, self._val = key, self.U * b
        return self._val


def rider_aware(agent, terms=None, in_reward: bool = False,
                future_weight: float = 1.0, idle_cost: float = 0.0, idle_updates: bool = False,
                no_refusal: float | None = None):
    """A copy of a MOMAQL-family agent with a modified score:

        score' = r + future_weight * (gamma^k V[s'] - V[s]) + rider bonus

    ``terms``: anything with ``bonus(ctx) -> per-row array`` (``RiderTerms``, or
    the learned ``riders.RiderValue``).

    ``no_refusal`` (the typical trip value U, or None): every feasible pair keeps
    a positive weight (``algorithms.new_policies.no_refusal_weights``, the same
    as the app's FairFare + riders), so a rider and a free driver in reach of each
    other are never both left unmatched (the matching may still give a contested
    driver to another rider). A pair that scored <= 0 is worth almost nothing to
    the matching: it only fills drivers that nothing better wants.

    ``idle_updates`` (training only): every slot, a free driver who got no trip
    also updates V towards ``-idle_cost + gamma * V[same state]``, so the table
    learns the value of *waiting* as well as of trips. The research MOMAQL only
    updates V when a trip is assigned, which overrates staying put.
    """
    base = type(agent)

    class Scored(base):
        def _score(self, ctx, ri, ci):
            score, r, occ, gj, b, prof_next = base._score(self, ctx, ri, ci)
            fut = score - r
            bonus = self._terms.bonus(ctx)[ri] if self._terms is not None else 0.0
            r_out = r + bonus if self._in_reward else r
            out = r + self._fw * fut + bonus
            if self._no_refusal is not None:
                from ..algorithms.new_policies import no_refusal_weights
                out = no_refusal_weights(out, self._no_refusal)
            return out, r_out, occ, gj, b, prof_next

        def idle_update(self, t, profile, drivers, nodes, profile_next=None):
            if not self._idle_updates or len(drivers) == 0:
                return
            pn = profile if profile_next is None else profile_next
            b = self._bucket(np.asarray(drivers)).astype(np.int64)
            g = np.asarray(nodes, np.int64)
            nb = self.V.shape[2]
            keys, inv = np.unique(g * nb + b, return_inverse=True)
            ug, ub = keys // nb, keys % nb
            target = -self._idle_cost + self.gamma * self.V[pn, ug, ub]
            # one update per (zone, bucket), however many drivers wait there
            _ = inv
            self.V[profile, ug, ub] += self.alpha * (target - self.V[profile, ug, ub])

    out = Scored.__new__(Scored)
    out.__dict__.update(agent.__dict__)
    out._terms = terms
    out._in_reward = bool(in_reward)
    out._fw = float(future_weight)
    out._idle_cost = float(idle_cost)
    out._idle_updates = bool(idle_updates)
    out._no_refusal = None if no_refusal is None else float(no_refusal)
    if out._no_refusal is not None and out._no_refusal <= 0:
        raise ValueError("no_refusal: the typical trip value, > 0")
    return out


class ZonePrices:
    """Online primal-dual prices that equalise service across pickup zones.

    Every slot: smoothed requests and served counts per zone (time constant
    ``tau_slots``); lambda_z += eta * (city service rate - zone service rate),
    clipped to [0, lam_max]. A zone served worse than the city gets a higher
    price, which every one of its requests carries in the dispatcher's score.
    """

    def __init__(self, n_zones: int, eta: float = 0.05, tau_slots: float = 12.0,
                 lam_max: float = 2.0, min_requests: float = 0.5):
        self.K = int(n_zones)
        self.eta = float(eta)
        self.rho = math.exp(-1.0 / max(tau_slots, 1e-6))
        self.lam_max = float(lam_max)
        self.min_req = float(min_requests)
        self.reset(None)

    def reset(self, sc) -> None:
        self.R = np.zeros(self.K)
        self.S = np.zeros(self.K)
        self.lam = np.zeros(self.K)

    def on_slot(self, t, arrivals, served, queue) -> None:
        self.R = self.rho * self.R + np.bincount(np.asarray(arrivals, np.int64),
                                                 minlength=self.K)
        self.S = self.rho * self.S + np.bincount(np.asarray(served, np.int64),
                                                 minlength=self.K)
        tot = self.R.sum()
        if tot <= 0:
            return
        city = min(1.0, self.S.sum() / tot)
        ok = self.R >= self.min_req
        rate = np.where(ok, np.minimum(1.0, self.S / np.maximum(self.R, 1e-9)), city)
        self.lam = np.clip(self.lam + self.eta * (city - rate), 0.0, self.lam_max)


# --------------------------------------------------------------------------
# repositioning movers (lab only)
# --------------------------------------------------------------------------
class DemandMover:
    """Research baseline (lab E5/E6 only, not in the app): go to the feasible zone
    with the most forecast demand nearby, if it has clearly (``margin``) more than
    where the driver is."""
    mode = "demand"

    def __init__(self, margin: float = 1.2):
        self.margin = float(margin)

    def choose(self, obs, rng):
        moves = np.flatnonzero(obs.mask)
        moves = moves[moves > 0]
        best = 0
        if len(moves):
            j = int(moves[np.argmax(obs.demand[moves])])
            if obs.demand[j] >= self.margin * obs.demand[0] and obs.demand[j] > 0:
                best = j
        return best, {"reason": "heuristic"}


class RandomMover:
    """Research baseline (lab E5 only, not in the app): any feasible action,
    uniformly (stay included)."""
    mode = "random"

    def choose(self, obs, rng):
        return int(rng.choice(np.flatnonzero(obs.mask))), {"reason": "random"}


def _agent_of(policy):
    return getattr(policy, "agent", policy)


class ValueMover:
    """Move if the dispatcher's own learned value of the destination, discounted
    for the drive, minus the drive's cost beats staying (no new training).

    gain(z) = gamma^k V[p', z, b] - cost(g -> z) - V[p, g, b]
    """
    mode = "value"

    def __init__(self, margin: float = 0.0):
        self.margin = float(margin)

    def choose_ctx(self, obs, rng, v, ctxm):
        ag = _agent_of(ctxm["policy"])
        V = getattr(ag, "V", None)
        if V is None or not V.any():
            return 0, {}
        p = int(ctxm["profile"])
        b = int(ag._bucket(np.array([v]))[0])
        here = float(V[p, int(obs.zone), b])
        best, gain_best = 0, self.margin
        for j in np.flatnonzero(obs.mask):
            if j == 0:
                continue
            k = max(1.0, math.ceil(obs.minutes[j] / 5.0))
            adv = int(k * 5 // 60)
            pn = (p // 24) * 24 + (p + adv) % 24
            g = ag.gamma ** k * float(V[pn, int(obs.dests[j]), b]) - float(obs.cost[j]) - here
            if g > gain_best:
                best, gain_best = int(j), g
        return best, {"gain": gain_best}


class PriceMover:
    """Move towards zones whose riders are under-served (zone prices) and where a
    free driver has a good chance of a ride, if that beats the drive's cost.

    benefit(z) = horizon * opp(z) * U * (1 + lambda_z);  move if
    benefit(z) - benefit(here) - cost > 0.
    """
    mode = "price"

    def __init__(self, prices: ZonePrices, trip_value: float, horizon_slots: float = 6.0):
        self.prices = prices
        self.U = float(trip_value)
        self.H = float(horizon_slots)

    def choose_ctx(self, obs, rng, v, ctxm):
        lam = self.prices.lam
        val = lambda j: self.H * min(1.0, obs.opp[j]) * self.U * (1.0 + lam[int(obs.dests[j])])  # noqa: E731
        here = val(0)
        best, gain_best = 0, 0.0
        for j in np.flatnonzero(obs.mask):
            if j == 0:
                continue
            g = val(j) - here - float(obs.cost[j])
            if g > gain_best:
                best, gain_best = int(j), g
        return best, {"gain": gain_best}
