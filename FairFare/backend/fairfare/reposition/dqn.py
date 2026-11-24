"""Double DQN repositioning (PyTorch).

The problem is the Q-table's (``core.py``): after a dispatch round a free driver
stays or drives to one of the 6 nearest zones; the same reward
(``core.reward_parts``), the same semi-MDP transitions from one decision of a
driver to the next (``sim.run_reposition_replay``), the same leak-free training
weeks (``train.py``). Only the value model differs. Instead of a table over
bucketed states, a small neural network reads continuous features of the state
and of every option (``core.features``: 7 options x 5 + 8 = 43 numbers) and
outputs one Q-value per option, so what it learns in one zone carries over to
zones and situations it saw less often.

Network: 43 -> 64 -> 64 -> 7, ReLU, He-normal weights, zero biases.

Double DQN (van Hasselt, Guez and Silver, AAAI 2016): the online network picks
the next option, the target network values it,

    y = r + gamma^d * Q_target(s', argmax over feasible a' of Q_online(s', a'))

with ``d`` the 5-minute slots until the driver's next decision and no bootstrap
when the shift ends. Huber loss (delta 1) on ``Q_online(s, a) - y``, Adam (lr
1e-3), experience replay (the last 200,000 transitions, batches of 128, one
gradient step per 16 new transitions once 2,000 are stored), the target network
copied from the online one every 1,000 steps. Options that are not allowed are
masked: never chosen, never bootstrapped from. Inference is greedy.

These are the settings of the research lab's numpy version (``lab/learners.py``,
E6), which this module reproduces step for step (tested).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from . import core as C

STEM = "reposition_dqn"         # data/models/<city>/reposition_dqn.pt (+ .json)


@dataclass
class DQNConfig:
    hidden: tuple = (64, 64)
    lr: float = 1e-3
    buffer: int = 200_000           # transitions kept for replay
    batch: int = 128
    train_every: int = 16           # one gradient step per this many new transitions
    target_every: int = 1000        # gradient steps between two target-network copies
    huber: float = 1.0
    warmup: int = 2000              # transitions stored before the first gradient step

    def to_dict(self) -> dict:
        d = asdict(self)
        d["hidden"] = [int(h) for h in self.hidden]
        return d

    @staticmethod
    def from_dict(d: dict | None) -> "DQNConfig":
        known = {k: v for k, v in (d or {}).items() if k in DQNConfig.__dataclass_fields__}
        if "hidden" in known:
            known["hidden"] = tuple(int(h) for h in known["hidden"])
        return DQNConfig(**known)


def build_network(n_in: int, n_actions: int, hidden, generator=None) -> torch.nn.Sequential:
    """MLP with ReLU; weights N(0, 2 / fan_in) (He), biases 0."""
    sizes = [int(n_in), *[int(h) for h in hidden], int(n_actions)]
    layers: list = []
    for i, (a, b) in enumerate(zip(sizes[:-1], sizes[1:])):
        lin = torch.nn.Linear(a, b)
        with torch.no_grad():
            torch.nn.init.kaiming_normal_(lin.weight, nonlinearity="relu", generator=generator)
            torch.nn.init.zeros_(lin.bias)
        layers.append(lin)
        if i < len(sizes) - 2:
            layers.append(torch.nn.ReLU())
    return torch.nn.Sequential(*layers)


class DoubleDQN:
    """Online and target network, replay buffer, Double DQN targets, Huber loss, Adam.

    ``add`` stores one transition and takes a gradient step every ``train_every``
    transitions (after ``warmup``); ``add_transition`` is the same from two
    ``core.Observation``s (the interface ``sim.run_reposition_replay`` learns
    through). The buffers, the target network and the optimiser are created on
    the first ``add``, so a network loaded for inference holds only its weights.
    """

    def __init__(self, n_in: int, n_actions: int, cfg: DQNConfig | None = None, seed: int = 0,
                 gamma: float = 0.9):
        torch.set_num_threads(1)            # tiny matrices: one thread is fastest, and exact
        self.cfg = cfg or DQNConfig()
        self.n_in, self.A = int(n_in), int(n_actions)
        self.seed = int(seed)
        self.gamma = float(gamma)
        gen = torch.Generator().manual_seed(self.seed)
        self.net = build_network(self.n_in, self.A, self.cfg.hidden, gen)
        self.tgt = None
        self.opt = None
        self.rng = np.random.default_rng([self.seed, 5150])     # replay sampling
        self.X = self.X2 = self.Aa = self.R = self.G = self.M2 = None
        self.cap = int(self.cfg.buffer)
        self.n = 0                  # transitions in the buffer
        self.i = 0                  # next slot to write
        self.added = 0              # transitions ever added
        self.steps = 0              # gradient steps
        self.losses: list[float] = []

    # ---------------------------------------------------------------- inference
    @property
    def n_parameters(self) -> int:
        return int(sum(p.numel() for p in self.net.parameters()))

    def q_values(self, x) -> np.ndarray:
        """Q of every option for one feature vector (float64 copy)."""
        xt = torch.from_numpy(np.ascontiguousarray(x, dtype=np.float32)).reshape(1, -1)
        with torch.inference_mode():
            out = self.net(xt)
        return out[0].numpy().astype(np.float64)

    def greedy(self, x, mask) -> tuple[int, np.ndarray]:
        """The best allowed option (the first on ties: staying wins a tie) and all Qs."""
        q = self.q_values(x)
        return int(np.argmax(np.where(np.asarray(mask, bool), q, -np.inf))), q

    # ---------------------------------------------------------------- learning
    def _ensure_training(self) -> None:
        if self.opt is not None:
            return
        self.tgt = build_network(self.n_in, self.A, self.cfg.hidden)
        self.tgt.load_state_dict(self.net.state_dict())
        self.tgt.requires_grad_(False)
        self.opt = torch.optim.Adam(self.net.parameters(), lr=self.cfg.lr)
        cap = self.cap
        self.X = np.zeros((cap, self.n_in), np.float32)
        self.X2 = np.zeros((cap, self.n_in), np.float32)
        self.Aa = np.zeros(cap, np.int64)
        self.R = np.zeros(cap, np.float32)
        self.G = np.zeros(cap, np.float32)
        self.M2 = np.zeros((cap, self.A), bool)

    def add(self, x, a: int, r: float, x2, mask2, duration: int, terminal: bool) -> None:
        """Store (x, a, r, x2) with discount gamma^duration (0 when terminal)."""
        self._ensure_training()
        j = self.i
        self.X[j] = x
        self.Aa[j] = int(a)
        self.R[j] = float(r)
        if terminal or x2 is None:
            self.G[j] = 0.0
            self.X2[j] = 0.0
            self.M2[j] = False
            self.M2[j, 0] = True
        else:
            self.G[j] = self.gamma ** max(1, int(duration))
            self.X2[j] = x2
            self.M2[j] = np.asarray(mask2, bool)
        self.i = (j + 1) % self.cap
        self.n = min(self.n + 1, self.cap)
        self.added += 1
        if self.n >= self.cfg.warmup and self.added % self.cfg.train_every == 0:
            self.train_step()

    def add_transition(self, obs, action: int, reward: float, nxt, duration: int,
                       cfg: C.RepositionConfig) -> None:
        """One semi-MDP step from decision ``obs`` to the next decision ``nxt``
        (None: the shift or the week ended)."""
        x = C.features_of(obs, cfg)
        if nxt is None:
            self.add(x, action, reward, None, None, duration, True)
        else:
            self.add(x, action, reward, C.features_of(nxt, cfg), nxt.mask, duration, False)

    def targets(self, R, G, X2, M2) -> torch.Tensor:
        """Double DQN targets: the online network picks a', the target network values it."""
        with torch.no_grad():
            pick = self.net(X2).masked_fill(~M2, float("-inf")).argmax(dim=1, keepdim=True)
            q2 = self.tgt(X2).gather(1, pick).squeeze(1)
            return R + G * torch.where(G > 0, q2, torch.zeros_like(q2))

    def train_step(self) -> float:
        idx = self.rng.integers(0, self.n, self.cfg.batch)
        X = torch.from_numpy(self.X[idx])
        A = torch.from_numpy(self.Aa[idx])
        R = torch.from_numpy(self.R[idx])
        G = torch.from_numpy(self.G[idx])
        X2 = torch.from_numpy(self.X2[idx])
        M2 = torch.from_numpy(self.M2[idx])
        y = self.targets(R, G, X2, M2)
        q = self.net(X).gather(1, A.unsqueeze(1)).squeeze(1)
        loss = F.huber_loss(q, y, delta=self.cfg.huber)
        self.opt.zero_grad(set_to_none=True)
        loss.backward()
        self.opt.step()
        self.steps += 1
        if self.steps % self.cfg.target_every == 0:
            self.tgt.load_state_dict(self.net.state_dict())
        val = float(loss.detach())
        self.losses.append(val)
        return val

    # ---------------------------------------------------------------- files
    def save(self, stem, neighbours, meta: dict) -> None:
        """``<stem>.pt`` (the online network's weights) and ``<stem>.json`` (settings,
        shapes, the neighbour zones and ``meta``)."""
        stem = Path(stem)
        stem.parent.mkdir(parents=True, exist_ok=True)
        weights = {k: v.detach().clone() for k, v in self.net.state_dict().items()}
        torch.save({"state_dict": weights, "n_in": self.n_in, "n_actions": self.A,
                    "hidden": [int(h) for h in self.cfg.hidden]}, stem.with_suffix(".pt"))
        doc = dict(meta)
        doc.update({"model": "double_dqn", "n_features": self.n_in, "n_actions": self.A,
                    "features_version": C.FEATURES_VERSION,
                    "feature_names": C.feature_names(self.A), "dqn": self.cfg.to_dict(),
                    "parameters": self.n_parameters, "seed": self.seed, "gamma": self.gamma,
                    "neighbours": np.asarray(neighbours, np.int64).tolist(),
                    "torch": torch.__version__})
        stem.with_suffix(".json").write_text(json.dumps(doc, indent=1, default=float))

    @staticmethod
    def load(stem, meta: dict | None = None) -> "DoubleDQN":
        """The saved online network, for inference (``meta``: its ``.json``)."""
        f = Path(stem).with_suffix(".pt")
        if not f.exists():
            raise FileNotFoundError(f"no Double DQN at {f}")
        doc = torch.load(f, map_location="cpu", weights_only=True)
        meta = meta or {}
        cfg = DQNConfig.from_dict(meta.get("dqn") or {"hidden": doc["hidden"]})
        if list(cfg.hidden) != [int(h) for h in doc["hidden"]]:
            raise ValueError(f"{f} has hidden layers {doc['hidden']}, its settings say "
                             f"{list(cfg.hidden)}")
        net = DoubleDQN(int(doc["n_in"]), int(doc["n_actions"]), cfg,
                        seed=int(meta.get("seed", 0)), gamma=float(meta.get("gamma", 0.9)))
        net.net.load_state_dict(doc["state_dict"])
        net.net.eval()
        return net


class DQNPolicy:
    """Repositioning by the Double DQN: the allowed option with the highest Q
    (epsilon-greedy while training, with the same random draws as the Q-table's)."""

    mode = "dqn"

    def __init__(self, cfg: C.RepositionConfig, network: DoubleDQN, epsilon: float = 0.0):
        self.cfg = cfg
        self.network = network
        self.epsilon = float(epsilon)

    def choose(self, obs: C.Observation, rng) -> tuple[int, dict]:
        mask = np.asarray(obs.mask, bool)
        if self.epsilon > 0 and rng.random() < self.epsilon:
            return int(rng.choice(np.flatnonzero(mask))), {"reason": "explore"}
        a, q = self.network.greedy(C.features_of(obs, self.cfg), mask)
        return a, {"q": [float(v) for v in q], "reason": "learned"}
