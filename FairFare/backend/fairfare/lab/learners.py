"""Learned repositioning movers for the lab: tabular Q-learning and Double DQN.

Both share one learner (``DecisionLearner``) so the comparison is fair: the same
decisions, the same reward (``reposition.core.reward_parts``), the same
semi-MDP transitions (from one decision of a driver to its next), the same
training weeks. Only the value model differs:

* ``TabularBackend``: the Q-table of ``reposition.core`` (discrete state).
* ``DQNBackend``: a small numpy MLP (2 hidden layers, ReLU) over continuous
  features of the state *and of every option* (distance, minutes, forecast
  demand and opportunity per destination), Double DQN targets
  (online net picks a', target net values it), Huber loss, Adam, replay buffer,
  action masking, gamma^duration discounting.
"""
from __future__ import annotations

import math

import numpy as np

from ..reposition import core as RC


# --------------------------------------------------------------------------
# features
# --------------------------------------------------------------------------
def features(obs, ctxm, cfg: RC.RepositionConfig) -> np.ndarray:
    A = len(obs.dests)
    per = np.zeros((A, 5))
    per[:, 0] = obs.mask
    per[:, 1] = obs.km / max(cfg.max_move_km, 1e-6)
    per[:, 2] = obs.minutes / max(cfg.max_move_min, 1e-6)
    per[:, 3] = np.log1p(np.maximum(obs.demand, 0.0))
    per[:, 4] = np.minimum(obs.opp, 3.0)
    p = int(ctxm["profile"])
    hour = (p % 24) / 24.0
    glob = [math.sin(2 * math.pi * hour), math.cos(2 * math.pi * hour), float(p >= 24),
            math.log(max(obs.gap, 1e-3)), float(np.clip(ctxm.get("d_rate", 0.0), -1, 1)),
            float(np.clip(ctxm.get("d_busy", 0.0), -1, 1)),
            min(ctxm.get("left", 0), 72) / 72.0, float(obs.p_match)]
    return np.concatenate([per.ravel(), np.asarray(glob)]).astype(np.float64)


N_GLOBAL = 8


def n_features(n_actions: int) -> int:
    return n_actions * 5 + N_GLOBAL


# --------------------------------------------------------------------------
# backends
# --------------------------------------------------------------------------
class TabularBackend:
    def __init__(self, table: RC.QTable, cfg: RC.RepositionConfig):
        self.q = table
        self.cfg = cfg

    def act(self, x, state, mask, epsilon, rng, learn):
        if learn:
            return self.q.epsilon_greedy(state, mask, epsilon, rng)
        return self.q.greedy(state, mask, self.cfg.min_visits)[0]

    def add(self, x, state, a, r, x2, state2, mask2, dur, terminal):
        self.q.update(state, a, r, None if terminal else state2, mask2, dur, self.cfg)

    def end_episode(self):
        pass


class MLP:
    def __init__(self, sizes, rng):
        self.W, self.b = [], []
        for a, b in zip(sizes[:-1], sizes[1:]):
            self.W.append(rng.normal(0, math.sqrt(2.0 / a), (a, b)))
            self.b.append(np.zeros(b))

    def copy_from(self, other):
        self.W = [w.copy() for w in other.W]
        self.b = [b.copy() for b in other.b]

    def forward(self, X, keep=False):
        hs = [X]
        h = X
        for i, (W, b) in enumerate(zip(self.W, self.b)):
            h = h @ W + b
            if i < len(self.W) - 1:
                h = np.maximum(h, 0.0)
            hs.append(h)
        return (h, hs) if keep else h


class Adam:
    def __init__(self, params, lr=1e-3, b1=0.9, b2=0.999, eps=1e-8):
        self.p = params
        self.lr, self.b1, self.b2, self.eps = lr, b1, b2, eps
        self.m = [np.zeros_like(x) for x in params]
        self.v = [np.zeros_like(x) for x in params]
        self.t = 0

    def step(self, grads):
        self.t += 1
        for i, g in enumerate(grads):
            self.m[i] = self.b1 * self.m[i] + (1 - self.b1) * g
            self.v[i] = self.b2 * self.v[i] + (1 - self.b2) * g * g
            mh = self.m[i] / (1 - self.b1 ** self.t)
            vh = self.v[i] / (1 - self.b2 ** self.t)
            self.p[i] -= self.lr * mh / (np.sqrt(vh) + self.eps)


class DQNBackend:
    """Double DQN with action masking and per-transition discount gamma^duration."""

    def __init__(self, n_in, n_actions, seed=0, hidden=(64, 64), lr=1e-3, buffer=200_000,
                 batch=128, train_every=16, target_every=1000, huber=1.0, warmup=2000):
        self.rng = np.random.default_rng([int(seed), 5150])
        self.net = MLP([n_in, *hidden, n_actions], self.rng)
        self.tgt = MLP([n_in, *hidden, n_actions], self.rng)
        self.tgt.copy_from(self.net)
        self.opt = Adam(self.net.W + self.net.b, lr=lr)
        self.A = n_actions
        self.cap = int(buffer)
        self.X = np.zeros((self.cap, n_in))
        self.X2 = np.zeros((self.cap, n_in))
        self.Aa = np.zeros(self.cap, np.int64)
        self.R = np.zeros(self.cap)
        self.G = np.zeros(self.cap)
        self.M2 = np.zeros((self.cap, n_actions), bool)
        self.n = 0
        self.i = 0
        self.batch, self.train_every, self.target_every = batch, train_every, target_every
        self.huber = huber
        self.warmup = warmup
        self.steps = 0
        self.added = 0
        self.losses: list = []

    def q(self, x):
        return self.net.forward(np.atleast_2d(x))[0]

    def act(self, x, state, mask, epsilon, rng, learn):
        mask = np.asarray(mask, bool)
        if learn and epsilon > 0 and rng.random() < epsilon:
            return int(rng.choice(np.flatnonzero(mask)))
        qv = self.q(x)
        qv = np.where(mask, qv, -np.inf)
        return int(np.argmax(qv))

    def add(self, x, state, a, r, x2, state2, mask2, dur, terminal, gamma=0.9):
        gamma_d = gamma ** max(1, int(dur))
        j = self.i
        self.X[j], self.Aa[j], self.R[j] = x, a, r
        self.G[j] = 0.0 if terminal else gamma_d
        if not terminal:
            self.X2[j] = x2
            self.M2[j] = mask2
        else:
            self.M2[j] = False
            self.M2[j, 0] = True
        self.i = (self.i + 1) % self.cap
        self.n = min(self.n + 1, self.cap)
        self.added += 1
        if self.n >= self.warmup and self.added % self.train_every == 0:
            self.train_step()

    def train_step(self):
        idx = self.rng.integers(0, self.n, self.batch)
        X, A, R, G = self.X[idx], self.Aa[idx], self.R[idx], self.G[idx]
        X2, M2 = self.X2[idx], self.M2[idx]
        q2_online = np.where(M2, self.net.forward(X2), -np.inf)
        a2 = np.argmax(q2_online, axis=1)
        q2_t = self.tgt.forward(X2)[np.arange(len(idx)), a2]
        y = R + G * np.where(G > 0, q2_t, 0.0)
        out, hs = self.net.forward(X, keep=True)
        qa = out[np.arange(len(idx)), A]
        err = qa - y
        d = np.clip(err, -self.huber, self.huber) / len(idx)
        self.losses.append(float(np.mean(np.minimum(err ** 2, self.huber * np.abs(err)))))
        grad_out = np.zeros_like(out)
        grad_out[np.arange(len(idx)), A] = d
        gW, gb = [], []
        g = grad_out
        for li in range(len(self.net.W) - 1, -1, -1):
            h_in = hs[li]
            gW.insert(0, h_in.T @ g)
            gb.insert(0, g.sum(axis=0))
            if li > 0:
                g = (g @ self.net.W[li].T) * (hs[li] > 0)
        self.opt.step(gW + gb)
        self.steps += 1
        if self.steps % self.target_every == 0:
            self.tgt.copy_from(self.net)

    def end_episode(self):
        pass


# --------------------------------------------------------------------------
# the shared learner (a lab mover)
# --------------------------------------------------------------------------
class DecisionLearner:
    mode = "learned"

    def __init__(self, backend, refs: RC.RewardRefs, cfg: RC.RepositionConfig, n: int,
                 learn: bool = False, epsilon: float = 0.0):
        self.be = backend
        self.refs = refs
        self.cfg = cfg
        self.learn = learn
        self.epsilon = epsilon
        self.reset(n)

    def reset(self, n):
        self.open = np.zeros(n, bool)
        self.tr = [None] * n
        self.rewards = []
        self.decisions = 0
        self.moves = 0

    def _close(self, v, t, x2=None, state2=None, mask2=None, phi_end=None):
        d = self.tr[v]
        if d is None:
            return
        dur = max(1, int(t - d["t0"]))
        tr = RC.Transition(state=d["state"], action=d["a"], t0=d["t0"], value=d["value"],
                           busy_slots=d["busy"], idle_slots=d["idle"],
                           move_minutes=d["mmin"], move_cost=d["cost"], p_match=d["p"],
                           d_rate=d["dr"], d_busy=d["db"], phi_start=d["p"])
        r = RC.reward_parts(tr, dur, phi_end, self.refs, self.cfg)["total"]
        terminal = x2 is None
        if isinstance(self.be, DQNBackend):
            self.be.add(d["x"], d["state"], d["a"], r, x2, state2, mask2, dur, terminal,
                        gamma=self.cfg.gamma)
        else:
            self.be.add(d["x"], d["state"], d["a"], r, x2, state2, mask2, dur, terminal)
        self.rewards.append(r)
        self.tr[v] = None
        self.open[v] = False

    def choose_ctx(self, obs, rng, v, ctxm):
        x = features(obs, ctxm, self.cfg)
        t = int(ctxm["t"])
        if self.learn and self.open[v]:
            self._close(v, t, x, obs.state, obs.mask, obs.p_match)
        a = self.be.act(x, obs.state, obs.mask, self.epsilon, rng, self.learn)
        self.decisions += 1
        self.moves += int(a > 0)
        if self.learn:
            self.tr[v] = {"x": x, "state": obs.state, "a": int(a), "t0": t, "value": 0.0,
                          "busy": 0, "idle": 0, "mmin": 0.0, "cost": 0.0, "p": obs.p_match,
                          "dr": float(ctxm.get("d_rate", 0.0)),
                          "db": float(ctxm.get("d_busy", 0.0))}
            self.open[v] = True
        return int(a), {}

    # hooks from the lab env
    def on_assign(self, v, u, oc):
        if self.learn and self.open[v]:
            self.tr[v]["value"] += u
            self.tr[v]["busy"] += oc

    def on_move_end(self, v, minutes, cost):
        if self.learn and self.open[v]:
            self.tr[v]["mmin"] += minutes
            self.tr[v]["cost"] += cost

    def on_slot_end(self, t, idle_mask, done_mask):
        if not self.learn:
            return
        for v in np.flatnonzero(self.open & idle_mask):
            self.tr[v]["idle"] += 1
        for v in np.flatnonzero(self.open & done_mask):
            self._close(int(v), t + 1)

    def on_episode_end(self, T):
        if not self.learn:
            return
        for v in np.flatnonzero(self.open):
            self._close(int(v), T)
        self.be.end_episode()
