"""Rider-side reinforcement learning (lab): the learned value of a waiting rider.

MOMAQL (Kang et al. and ours) learns values for drivers only. Here every waiting
request is an agent too, as in Ke, Xiao, Yang and Ye, "Learning to delay in
ride-sourcing systems: a multi-agent deep reinforcement learning framework"
(IEEE TKDE; arXiv:1902.06228), and the platform learns by TD(0), on the training
weeks only, how likely a rider is to still be served if the dispatcher passes
them over in this round:

    W[p, z, a] = P(served in a later round | left waiting after a round at time
                   profile p, pickup zone z, having waited a slots),   a < P

(the post-decision state of the rider). One round later the rider is served
(target 1), lost at its last chance (target 0), or left waiting again (target
W[p', z, a + 1]). Step size 1/n per state (a running mean), never below
``alpha_min`` because the dispatcher, and so the chances, change while it learns.

The dispatcher adds the rider's expected loss of service if skipped now,

    bonus_i = lam * (1 - W[p, z_i, a_i])        (lam at the last chance a_i = P),

to every pair of rider i. A contested driver goes first to the rider most likely
to be lost without them; a rider who will surely get another driver soon adds
almost nothing. ``lam`` is the price of a lost rider in money (lam = U, one
typical trip, is rule B's bonus at the last chance).

Ke et al. let a rider delay entering the matching to wait for a closer driver
(rounds of seconds). Here rounds are 5 minutes and a rider is never held back
while a free driver in reach would stay idle (the no-refusal weights of
``policies.rider_aware``), so the learned value only decides who goes first
when riders compete for the same drivers.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np


class RiderValue:
    def __init__(self, n_profiles: int, n_zones: int, patience: int, lam: float,
                 prior: float = 0.5, alpha_min: float = 0.05, learn: bool = False,
                 shrink: float = 3.0):
        P = max(int(patience), 1)
        self.patience = int(patience)
        self.lam = float(lam)
        self.W = np.full((int(n_profiles), int(n_zones), P), float(prior))
        self.N = np.zeros(self.W.shape, np.int64)
        self.alpha_min = float(alpha_min)
        self.learn = bool(learn)
        self.shrink = float(shrink)
        self._pending: dict = {}
        self._key = None
        self._val = None
        self.updates = 0
        self.abs_err = 0.0

    # -- the dispatcher's view --------------------------------------------
    def reset(self, sc) -> None:
        self._pending = {}
        self._key = None

    def chance_later(self, profile: int, zones, ages, patience: int) -> np.ndarray:
        """W for each rider (0 at the last chance: nobody serves them later)."""
        a = np.asarray(ages, np.int64)
        z = np.asarray(zones, np.int64)
        w = np.zeros(len(a))
        live = a < min(int(patience), self.W.shape[2])
        if live.any():
            w[live] = self.W[int(profile), z[live], a[live]]
        return w

    def bonus(self, ctx) -> np.ndarray:
        key = (id(ctx), ctx.t)
        if key == self._key:
            return self._val
        w = self.chance_later(ctx.profile, ctx.req_o, ctx.req_age, ctx.patience)
        self._key, self._val = key, self.lam * (1.0 - w)
        return self._val

    # -- learning (a lab hook) --------------------------------------------
    def on_round(self, t, profile, active, served, patience, rq) -> None:
        if not self.learn:
            return
        P = int(patience)
        got = {int(i) for i in served}
        pend = self._pending
        for i in active:
            i = int(i)
            prev = pend.pop(i, None)
            a = int(t) - int(rq.slot[i])
            if i in got:
                target = 1.0
            elif a >= P:
                target = 0.0
            else:
                nxt = (int(profile), int(rq.o[i]), a)
                target = float(self.W[nxt])
                pend[i] = nxt
            if prev is not None:
                self._update(prev, target)

    def _update(self, s, target: float) -> None:
        self.N[s] += 1
        step = max(1.0 / self.N[s], self.alpha_min)
        err = target - self.W[s]
        self.W[s] += step * err
        self.updates += 1
        self.abs_err += abs(err)

    def take_stats(self) -> tuple[int, float]:
        n, e = self.updates, self.abs_err
        self.updates, self.abs_err = 0, 0.0
        return n, (e / n if n else 0.0)

    # -- after training ---------------------------------------------------
    def finalize(self) -> "RiderValue":
        """Stop learning. A state seen n times is pulled towards its zone's mean
        (and a zone towards the city's) with weight shrink / (n + shrink), so a
        state seen twice does not decide alone and an unseen one gets its zone's."""
        W, N = self.W, self.N.astype(float)
        out = W.copy()
        m = self.shrink
        for a in range(W.shape[2]):
            n_a = N[:, :, a]
            tot = n_a.sum()
            city = float((W[:, :, a] * n_a).sum() / tot) if tot > 0 else float(W[:, :, a].mean())
            nz = n_a.sum(axis=0)
            zone = np.where(nz > 0, (W[:, :, a] * n_a).sum(axis=0) / np.maximum(nz, 1e-12), city)
            zone = (nz * zone + m * city) / (nz + m)
            out[:, :, a] = (n_a * W[:, :, a] + m * zone[None, :]) / (n_a + m)
        self.W = np.clip(out, 0.0, 1.0)
        self.learn = False
        self._pending = {}
        return self

    def frozen(self) -> "RiderValue":
        out = RiderValue(self.W.shape[0], self.W.shape[1], self.patience, self.lam)
        out.W = self.W.copy()
        out.N = self.N.copy()
        return out

    def save(self, path: Path) -> None:
        np.savez_compressed(path, W=self.W, N=self.N, lam=self.lam, patience=self.patience)

    @classmethod
    def load(cls, path: Path) -> "RiderValue":
        z = np.load(path)
        out = cls(z["W"].shape[0], z["W"].shape[1], int(z["patience"]), float(z["lam"]))
        out.W = z["W"].copy()
        out.N = z["N"].copy()
        return out
