"""Algorithm registry (docs/CONTRACTS.md, section 4).

Every rule follows the research policy protocol: ``reset(scenario)`` and
``assign(ctx) -> (a, 2)`` pairs of (request row, driver column). The research
methods are built straight from ``ltf.methods``; new rules register themselves
from ``new_policies.py`` with :func:`register`.

Two helpers serve the live app:

* :func:`resync` rebuilds a policy's fairness trackers from what really
  happened (a driver can decline an offer, so what a policy *planned* and
  what *happened* can differ).
* :func:`explain` breaks a policy's score for every feasible driver into
  value, pay penalty (within / between groups), access penalty and future
  value, so the app can show why a driver was chosen.
"""
from __future__ import annotations

import importlib
import importlib.util
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

EPS = 1e-12
MODEL_ALGOS = ("brp", "kang", "ours")


@dataclass
class AlgoSpec:
    id: str
    name: str
    family: str                 # apps | paper | yours | new
    short: str
    gaps: list = field(default_factory=list)
    model: str | None = None    # value table the policy loads (brp / kang / ours)
    factory: object = None      # factory(cfg, scenario, models_dir, allow_untrained)
    order: int = 0
    fair_means: str = ""        # what the rule calls fair, in a few words
    matching: str = ""          # how it pairs requests and drivers inside a batch
    needs: list = field(default_factory=list)   # other files in models_dir it needs

    def required_files(self) -> list[str]:
        """Files in the city's models folder this rule cannot run without."""
        return ([f"{self.model}.npz"] if self.model else []) + list(self.needs)


_SPECS: dict[str, AlgoSpec] = {}


def register(algo_id: str, factory, **spec) -> AlgoSpec:
    """Add or complete an algorithm. Fields not given keep their declared values."""
    cur = _SPECS.get(algo_id)
    if cur is None:
        cur = AlgoSpec(id=algo_id, name=spec.get("name", algo_id),
                       family=spec.get("family", "new"), short=spec.get("short", ""),
                       order=spec.get("order", 100 + len(_SPECS)))
    for key in ("name", "family", "short", "gaps", "model", "order", "fair_means",
                "matching", "needs"):
        if key in spec:
            setattr(cur, key, list(spec[key]) if key in ("gaps", "needs") else spec[key])
    cur.factory = factory
    _SPECS[algo_id] = cur
    return cur


def _declare(algo_id, name, family, short, fair_means, matching, gaps=(), model=None,
             needs=()):
    _SPECS[algo_id] = AlgoSpec(id=algo_id, name=name, family=family, short=short,
                               gaps=list(gaps), model=model, order=len(_SPECS),
                               fair_means=fair_means, matching=matching, needs=list(needs))


TOTALS = "equal weekly totals"
PER_HOUR = "equal value per hour (within and between groups) and equal busy share"
GREEDY = "greedy, best pair first"
OPTIMAL = "optimal matching per batch"

_declare("nearest", "Nearest driver", "apps",
         "Sends the closest free driver. How most ride apps started.",
         "nothing (distance only)", "request by request")
_declare("greedy_eff", "Greedy, value only", "apps",
         "Takes the pairings worth the most right now, one by one. No fairness at all.",
         "nothing (value only)", GREEDY)
_declare("greedy", "Greedy with the paper's fairness", "paper",
         "Value minus a penalty for making weekly totals unequal (the paper's Greedy baseline).",
         TOTALS, GREEDY)
_declare("reassign", "REASSIGN (Lesmana et al. 2019)", "paper",
         "Best matching first, then moves trips to poorer drivers within a 15% value budget.",
         TOTALS, "optimal matching, then bounded moves")
_declare("laf", "LAF (Shi et al. 2021)", "paper",
         "Adds a fairness penalty to every pairing, then solves the matching optimally.",
         TOTALS, "optimal matching on re-weighted pairs")
_declare("brp", "Balance Ride-Pooling (Raman et al. 2021)", "paper",
         "Learned value table with fairness on weekly totals, but no view of future demand.",
         TOTALS, GREEDY, model="brp")
_declare("kang", "Old rule: Kang et al. 2024 (equal weekly totals)", "paper",
         "Learned values plus forecast demand; fair means equal weekly totals.",
         TOTALS, GREEDY, model="kang")
_declare("ours", "FairFare (hours-aware fairness)", "yours",
         "Fair means equal value per hour (trip worth minus the empty drive), within and "
         "between groups, plus a fair share of work; trip worth knows traffic.",
         PER_HOUR, GREEDY, gaps=("1a", "1b", "2"), model="ours")
_declare("ours_riders", "FairFare + riders (no refusals)", "yours",
         "FairFare's fair scores plus a rider term that grows while a rider waits, solved "
         "as one optimal matching. A rider a free driver can reach is never refused.",
         PER_HOUR + ", and no rider refused",
         OPTIMAL + ", never leaving a rider next to a free driver",
         gaps=("1a", "1b", "2", "3"), needs=("rider_term.json",))
_declare("ours_hungarian", "FairFare + optimal matching", "new",
         "FairFare's scores, solved as one optimal matching per batch.",
         PER_HOUR, OPTIMAL, gaps=("1a", "1b", "2"), model="ours")


# --------------------------------------------------------------------------
# research policies
# --------------------------------------------------------------------------
def load_value_table(agent, model: str, models_dir, allow_untrained: bool) -> None:
    f = Path(models_dir) / f"{model}.npz" if models_dir is not None else None
    if f is not None and f.exists():
        V = np.load(f)["V"]
        if V.shape != agent.V.shape:
            raise ValueError(f"{f} holds V{V.shape}, policy expects V{agent.V.shape}")
        agent.V = np.array(V, np.float64)
        agent.trained = True
    elif not allow_untrained:
        raise FileNotFoundError(
            f"no trained '{model}' model in {models_dir}; "
            f"train it with `python -m fairfare.training <city>`")


def new_momaql(kind: str, cfg, n_nodes: int):
    """The three learned research dispatchers, configured as in the thesis."""
    from ltf.methods.momaql import MOMAQL

    if kind == "brp":
        return MOMAQL(cfg, n_nodes, name="Balance Ride-Pooling", use_lookahead=False,
                      fairness_target="total")
    if kind == "kang":
        return MOMAQL(cfg, n_nodes, name="Kang et al. (reproduced)", use_lookahead=True,
                      fairness_target="total")
    if kind == "ours":
        return MOMAQL(cfg, n_nodes, name="Ours (Gap 1+2)", use_lookahead=True,
                      fairness_target="rate_grouped", use_utilisation=True)
    raise KeyError(kind)


def _momaql_factory(kind: str):
    def factory(cfg, scenario, models_dir=None, allow_untrained=False):
        agent = new_momaql(kind, cfg, scenario.n_nodes)
        load_value_table(agent, kind, models_dir, allow_untrained)
        return agent
    return factory


def _greedy_eff(cfg, scenario, models_dir=None, allow_untrained=False):
    from ltf.methods.greedy import make_efficiency_only
    return make_efficiency_only(cfg)


def _greedy(cfg, scenario, models_dir=None, allow_untrained=False):
    from ltf.methods.greedy import make_paper_greedy
    return make_paper_greedy(cfg)


def _reassign(cfg, scenario, models_dir=None, allow_untrained=False):
    from ltf.methods.classical import ReassignPolicy
    return ReassignPolicy(cfg)


def _laf(cfg, scenario, models_dir=None, allow_untrained=False):
    from ltf.methods.classical import LAFPolicy
    return LAFPolicy(cfg)


register("greedy_eff", _greedy_eff)
register("greedy", _greedy)
register("reassign", _reassign)
register("laf", _laf)
for _k in MODEL_ALGOS:
    register(_k, _momaql_factory(_k))


# --------------------------------------------------------------------------
# public API
# --------------------------------------------------------------------------
def get_spec(algo_id: str) -> AlgoSpec:
    if algo_id not in _SPECS:
        raise KeyError(f"unknown algorithm '{algo_id}'")
    return _SPECS[algo_id]


def algorithm_name(algo_id: str) -> str:
    return get_spec(algo_id).name


def list_algorithms(models_dir=None) -> list[dict]:
    out = []
    for s in sorted(_SPECS.values(), key=lambda s: s.order):
        files = s.required_files()
        trained = not files or bool(models_dir is not None and all(
            (Path(models_dir) / f).exists() for f in files))
        out.append({"id": s.id, "name": s.name, "family": s.family, "short": s.short,
                    "gaps": list(s.gaps), "model": s.model, "trained": trained,
                    "available": s.factory is not None, "fair_means": s.fair_means,
                    "matching": s.matching})
    return out


def make_policy(algo_id: str, cfg, scenario, models_dir=None,
                allow_untrained: bool = False):
    """A fresh policy object. Learned rules need their trained value table."""
    spec = get_spec(algo_id)
    if spec.factory is None:
        raise NotImplementedError(f"algorithm '{algo_id}' is declared but not implemented")
    pol = spec.factory(cfg, scenario, models_dir=models_dir,
                       allow_untrained=allow_untrained)
    pol.algo_id = algo_id
    pol.algo_name = spec.name
    return pol


# --------------------------------------------------------------------------
# resync: trackers from what really happened
# --------------------------------------------------------------------------
@dataclass
class FleetState:
    """What really happened so far, per driver (global driver index)."""

    cum_utility: np.ndarray
    busy_slots: np.ndarray
    online_slots_total: np.ndarray
    online_hours_total: np.ndarray
    group: np.ndarray
    n_trips: np.ndarray | None = None
    online_so_far: np.ndarray | None = None

    @staticmethod
    def from_result(res, drivers) -> "FleetState":
        return FleetState(cum_utility=np.asarray(res.cum_utility, float),
                          busy_slots=np.asarray(res.busy_slots, float),
                          online_slots_total=np.asarray(drivers.online_slots),
                          online_hours_total=np.asarray(drivers.online_hours, float),
                          group=np.asarray(drivers.group),
                          n_trips=np.asarray(res.n_trips))


def _fair_quantity(policy, cum: np.ndarray) -> np.ndarray:
    if getattr(policy, "target", "total") == "total":
        return np.asarray(cum, float).copy()
    return np.asarray(cum, float) / policy._hours


def resync(policy, state: FleetState) -> None:
    """Rebuild the policy's fairness trackers from real outcomes."""
    if hasattr(policy, "sync"):
        policy.sync(state)
        return
    from ltf.methods.base import VarianceTracker

    group = np.asarray(state.group)
    if hasattr(policy, "_tr_fair"):                      # MOMAQL, ScalarisedGreedy
        if policy._hours is None:
            raise RuntimeError("reset the policy before resyncing it")
        policy._tr_fair = VarianceTracker(_fair_quantity(policy, state.cum_utility), group)
        policy._tr_util = VarianceTracker(
            np.asarray(state.busy_slots, float) / policy._online, group)
    elif hasattr(policy, "_tr"):                         # LAF, REASSIGN
        if policy._tr is None:
            raise RuntimeError("reset the policy before resyncing it")
        if getattr(policy, "_hours", None) is not None and getattr(policy, "target", "total") != "total":
            x = np.asarray(state.cum_utility, float) / policy._hours
        else:
            x = np.asarray(state.cum_utility, float).copy()
        policy._tr = VarianceTracker(x, group)


# --------------------------------------------------------------------------
# explain: the score of every feasible driver, broken into parts
# --------------------------------------------------------------------------
def _pay_parts(policy, tracker, gj, u, scale_within, scale_between):
    target = getattr(policy, "target", "total")
    dx = u if target == "total" else u / policy._hours[gj]
    w = tracker.delta_vector_within(gj, dx)
    t = tracker.delta_vector_total(gj, dx)
    return scale_within * w, scale_between * (t - w)


def _pay_scales(policy):
    target = getattr(policy, "target", "total")
    if target == "total":
        s = policy.lam * policy.omega
        return s, s
    if target == "rate":
        s = policy.lam * policy.omega_rate
        return s, s
    return policy.omega_rate * policy.lam_within, policy.omega_rate * policy.lam_between


def _access(policy, gj, occ):
    if getattr(policy, "lam_util", 0.0) > 0.0:
        du = occ / policy._online[gj]
        return policy.lam_util * policy.omega_util * policy._tr_util.delta_vector_total(gj, du)
    return np.zeros(len(gj))


def _rows(ctx, ci, value, pw, pb, access, future, score, occ):
    out = []
    for k, c in enumerate(ci):
        out.append({"driver_col": int(c), "driver_id": int(ctx.drv_idx[c]),
                    "value": float(value[k]), "pay_penalty": float(pw[k] + pb[k]),
                    "pay_within": float(pw[k]), "pay_between": float(pb[k]),
                    "access_penalty": float(access[k]), "future": float(future[k]),
                    "score": float(score[k]), "occupancy_slots": int(occ[k]),
                    "group": int(ctx.group[ctx.drv_idx[c]])})
    out.sort(key=lambda r: r["score"], reverse=True)
    return out


def explain(policy, ctx, row: int) -> list[dict]:
    """Every feasible driver for request `row`, best first, with score parts.

    ``score = value - pay_penalty - access_penalty + future`` and equals the
    policy's own score for that pairing given its current trackers.
    """
    if hasattr(policy, "explain_candidates"):
        return policy.explain_candidates(ctx, row)
    from ltf.methods.classical import LAFPolicy
    from ltf.methods.greedy import ScalarisedGreedy
    from ltf.methods.momaql import MOMAQL

    ci = np.flatnonzero(ctx.feasible[row])
    if len(ci) == 0:
        return []
    ri = np.full(len(ci), int(row), np.int64)
    u = np.asarray(ctx.utility[ri, ci], float)
    occ = ctx.occupancy[ri, ci].astype(float)
    gj = ctx.drv_idx[ci]
    zero = np.zeros(len(ci))

    if isinstance(policy, MOMAQL):
        score, _r, occ_s, _gj, b, prof_next = policy._score(ctx, ri, ci)
        sw, sb = _pay_scales(policy)
        pw, pb = _pay_parts(policy, policy._tr_fair, gj, u, sw, sb)
        acc = _access(policy, gj, occ)
        v_now = policy.V[ctx.profile, ctx.drv_node[ci], b]
        v_next = policy.V[prof_next, ctx.req_d[ri], b]
        future = policy.gamma ** np.maximum(occ_s, 1.0) * v_next - v_now
        return _rows(ctx, ci, u, pw, pb, acc, future, score, occ)

    if isinstance(policy, ScalarisedGreedy):
        score = u - policy._penalty(gj, u, occ)
        if policy.lam == 0.0 and policy.lam_util == 0.0:
            return _rows(ctx, ci, u, zero, zero, zero, zero, score, occ)
        sw, sb = _pay_scales(policy)
        pw, pb = _pay_parts(policy, policy._tr_fair, gj, u, sw, sb)
        acc = _access(policy, gj, occ)
        return _rows(ctx, ci, u, pw, pb, acc, zero, score, occ)

    if isinstance(policy, LAFPolicy):
        scale = policy.omega if policy.target == "total" else policy.omega_rate
        s = policy.lam * scale
        pw, pb = _pay_parts(policy, policy._tr, gj, u, s, s)
        future = (policy.V[ctx.profile, ctx.req_d[ri]] if policy.V is not None else zero)
        score = u - (pw + pb) + future
        return _rows(ctx, ci, u, pw, pb, zero, future, score, occ)

    return _rows(ctx, ci, u, zero, zero, zero, zero, u, occ)


# --------------------------------------------------------------------------
# extensions: new rules register themselves on import
# --------------------------------------------------------------------------
def _load_extensions() -> None:
    name = f"{__package__}.new_policies"
    if importlib.util.find_spec(name) is not None:
        importlib.import_module(name)


_load_extensions()
