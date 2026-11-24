"""Double DQN repositioning: network, Double DQN learning, equivalence with the research
lab's numpy version, files, training and the slot environment. (The live engine and the
API: test_live_reposition.py, test_api_reposition.py; the features: test_reposition_core.)"""
from __future__ import annotations

import inspect
import json
import shutil

import numpy as np
import pytest
import torch

from fairfare.algorithms import registry as R
from fairfare.reposition import core as C
from fairfare.reposition import dqn as D
from fairfare.reposition import sim as S
from fairfare.sim import adapter as A


def _small(n_in, A, seed=0, **kw):
    """A small network for the learning tests (fast, one gradient step per transition)."""
    cfg = dict(hidden=(16, 16), batch=32, warmup=64, train_every=1, target_every=25,
               lr=5e-3, buffer=10_000)
    cfg.update(kw)
    return D.DoubleDQN(n_in, A, D.DQNConfig(**cfg), seed=seed, gamma=0.9)


def _linears(seq):
    return [m for m in seq if isinstance(m, torch.nn.Linear)]


def _line_world(**kw):
    """Three zones on a line, 1 km apart; zone 2 has most of the demand."""
    cfg = C.RepositionConfig(n_neighbours=2, max_move_km=5.0, max_move_min=20.0, **kw)
    dist = np.array([[0.4, 1.0, 2.0], [1.0, 0.4, 1.0], [2.0, 1.0, 0.4]], np.float32)
    tau = np.zeros((3, 3, 48), np.float32)
    tau[:] = (dist * 4.0)[:, :, None]
    org = np.zeros((3, 24 * 14), np.int32)
    org[0], org[1], org[2] = 10, 20, 70
    fc = C.SeasonalForecast(org, sample_rate=1.0, weeks=1)
    return C.RepositionWorld(dist=dist, tau=tau, forecast=fc, slot_minutes=5,
                             fare_per_km=2.0, cfg=cfg)


def _obs7(mask):
    k = np.arange(7, dtype=float)
    return C.Observation(state=0, mask=np.asarray(mask, bool), dests=np.arange(7), km=k,
                         minutes=4 * k, cost=2 * k, demand=k + 1, opp=0.1 * (k + 1),
                         p_match=0.1, gap=2.0, zone=0, buckets=(0, 0, 1, 1, 1, 2),
                         profile=18, d_rate=0.2, d_busy=-0.1, left_slots=30)


# ---------------------------------------------------------------- the network
def test_network_is_43_64_64_7_relu_with_he_weights_and_seeded():
    n_in = C.n_features(7)
    a = D.DoubleDQN(n_in, 7, seed=3)
    lins = _linears(a.net)
    assert [(m.in_features, m.out_features) for m in lins] == [(43, 64), (64, 64), (64, 7)]
    assert sum(isinstance(m, torch.nn.ReLU) for m in a.net) == 2
    assert a.n_parameters == 43 * 64 + 64 + 64 * 64 + 64 + 64 * 7 + 7 == 7431
    for m in lins:
        assert torch.count_nonzero(m.bias) == 0
        std = float(m.weight.detach().std())
        assert std == pytest.approx((2.0 / m.in_features) ** 0.5, rel=0.15)
    x = np.random.default_rng(0).normal(size=n_in).astype(np.float32)
    assert np.array_equal(a.q_values(x), D.DoubleDQN(n_in, 7, seed=3).q_values(x))
    assert not np.array_equal(a.q_values(x), D.DoubleDQN(n_in, 7, seed=4).q_values(x))
    # for inference only: no replay buffer, target network or optimiser until it learns
    assert a.X is None and a.tgt is None and a.opt is None


def test_settings_are_the_research_labs():
    from fairfare.lab import learners as L
    lab = inspect.signature(L.DQNBackend.__init__).parameters
    cfg = D.DQNConfig()
    for k in ("hidden", "lr", "buffer", "batch", "train_every", "target_every", "huber",
              "warmup"):
        assert getattr(cfg, k) == lab[k].default, k
    assert C.n_features(7) == L.n_features(7) == 43
    assert D.DQNConfig.from_dict(cfg.to_dict()) == cfg


def test_features_are_the_research_labs():
    from fairfare.lab import learners as L
    w = _line_world()
    rng = np.random.default_rng(1)
    for _ in range(40):
        p, left = int(rng.integers(0, 48)), int(rng.integers(1, 120))
        dr, db = (float(v) for v in rng.normal(0.0, 0.8, 2))
        o = w.observe(zone=int(rng.integers(0, 3)), profile=p,
                      hour_index=200 + int(rng.integers(0, 100)), hours_left_slots=left,
                      d_rate=dr, d_busy=db, counts=rng.integers(0, 4, 3).astype(float),
                      moves_in_spell=int(rng.integers(0, 4)))
        lab = L.features(o, {"profile": p, "d_rate": dr, "d_busy": db, "left": left}, w.cfg)
        assert np.array_equal(C.features(o, w.cfg), lab.astype(np.float32))


# ---------------------------------------------------------------- Double DQN
def test_target_online_network_picks_target_network_values():
    net = D.DoubleDQN(2, 3, D.DQNConfig(hidden=()), seed=0)
    net._ensure_training()
    on, tg = net.net[0], net.tgt[0]
    with torch.no_grad():
        on.weight.copy_(torch.tensor([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]]))
        on.bias.zero_()
        tg.weight.copy_(torch.tensor([[0.0, 0.0], [10.0, 0.0], [0.0, 20.0]]))
        tg.bias.copy_(torch.tensor([1.0, 2.0, 3.0]))
    X2 = torch.tensor([[2.0, 1.0], [2.0, 1.0], [1.0, 3.0], [5.0, 5.0]])
    M2 = torch.tensor([[1, 1, 1], [1, 0, 1], [1, 1, 1], [1, 0, 0]], dtype=torch.bool)
    R_ = torch.tensor([0.5, 0.5, -1.0, 2.0])
    G = torch.tensor([0.9, 0.81, 0.9, 0.0])
    y = net.targets(R_, G, X2, M2)
    # row 0: online [0, 2, 1] picks option 1, valued by the target at 10*2+2 = 22 (the
    #   target's own best, 23 for option 2, is not used: that is the Double in Double DQN)
    # row 1: option 1 is not allowed: online [0, -, 1] picks 2, target 20*1+3 = 23
    # row 2: online [0, 1, 3] picks 2, target 20*3+3 = 63
    # row 3: the shift ended (no discount factor): no bootstrap at all
    assert y.tolist() == pytest.approx([0.5 + 0.9 * 22, 0.5 + 0.81 * 23, -1.0 + 0.9 * 63,
                                        2.0])


def test_a_gradient_step_is_the_research_labs_numpy_step():
    """Same weights, same replay, same batch: the PyTorch gradients (Huber loss, Double
    DQN targets, masks, gamma^duration) equal the lab's hand-written backprop."""
    from fairfare.lab import learners as L
    n_in, A_, B = 6, 4, 16
    mine = D.DoubleDQN(n_in, A_, D.DQNConfig(hidden=(8, 8), batch=B, warmup=10 ** 9,
                                             buffer=64), seed=5)
    lab = L.DQNBackend(n_in, A_, seed=5, hidden=(8, 8), batch=B, buffer=64,
                       warmup=10 ** 9, target_every=10 ** 9)
    rng = np.random.default_rng(2)
    mine._ensure_training()
    with torch.no_grad():                     # a target network unlike the online one
        for p in mine.tgt.parameters():
            p.add_(torch.from_numpy(rng.normal(0.0, 0.3, tuple(p.shape)).astype(np.float32)))
    for seq, mlp in ((mine.net, lab.net), (mine.tgt, lab.tgt)):
        mlp.W = [m.weight.detach().numpy().T.astype(np.float64).copy() for m in _linears(seq)]
        mlp.b = [m.bias.detach().numpy().astype(np.float64).copy() for m in _linears(seq)]
    for _ in range(40):
        x = rng.normal(size=n_in).astype(np.float32)
        x2 = rng.normal(size=n_in).astype(np.float32)
        m2 = rng.random(A_) < 0.6
        m2[0] = True
        a = int(rng.integers(0, A_))
        r = float(np.float32(rng.normal()))
        dur = int(rng.integers(1, 4))
        term = bool(rng.random() < 0.2)
        mine.add(x, a, r, None if term else x2, None if term else m2, dur, term)
        lab.add(x.astype(np.float64), None, a, r, x2.astype(np.float64), None, m2, dur, term,
                gamma=0.9)
    mine.rng, lab.rng = np.random.default_rng(9), np.random.default_rng(9)
    grads = []
    lab.opt.step = lambda g: grads.extend(x.copy() for x in g)
    mine.opt.step = lambda: None              # keep the gradients to compare them
    lab.train_step()
    mine.train_step()
    for m, gw, gb in zip(_linears(mine.net), grads[:3], grads[3:]):
        assert m.weight.grad.numpy().T == pytest.approx(gw, rel=1e-4, abs=1e-6)
        assert m.bias.grad.numpy() == pytest.approx(gb, rel=1e-4, abs=1e-6)
    assert np.abs(grads[0]).sum() > 0         # a real step, not all zeros


def test_gradient_steps_replay_ring_and_target_copies_follow_the_schedule():
    net = _small(3, 2, warmup=10, train_every=4, target_every=3, batch=8, buffer=25, lr=1e-2)
    steps = []
    for k in range(1, 61):
        x = np.array([k / 60, 1.0 - k / 60, 1.0], np.float32)
        net.add(x, k % 2, 0.1 * (k % 5), x[::-1].copy(), [True, k % 3 > 0], 1 + k % 3,
                k % 7 == 0)
        steps.append(net.steps)
    # a gradient step on every 4th transition once 10 are stored: at 12, 16, ..., 60
    assert steps[10] == 0 and steps[11] == 1 and net.steps == len(range(12, 61, 4)) == 13
    # the replay keeps the last 25 transitions
    assert (net.n, net.added, net.i) == (25, 60, 60 % 25)
    j = (56 - 1) % 25                         # where transition 56 (terminal) was written
    assert net.G[j] == 0.0 and net.M2[j].tolist() == [True, False] and not net.X2[j].any()
    j = (59 - 1) % 25                         # transition 59: 3 slots, both options allowed
    assert net.G[j] == pytest.approx(0.9 ** 3) and net.M2[j].tolist() == [True, True]

    def same():
        return all(torch.equal(a, b) for a, b in
                   zip(net.net.state_dict().values(), net.tgt.state_dict().values()))
    while net.steps % 3:
        net.train_step()
    assert same()                             # copied right after every 3rd step
    net.train_step()
    assert not same()
    net.train_step()
    assert not same()
    net.train_step()
    assert same()
    assert len(net.losses) == net.steps and all(np.isfinite(net.losses))


def test_greedy_never_picks_an_option_that_is_not_allowed_and_a_tie_stays():
    net = D.DoubleDQN(2, 4, D.DQNConfig(hidden=()), seed=0)
    x = np.zeros(2, np.float32)
    with torch.no_grad():
        net.net[0].weight.zero_()
        net.net[0].bias.copy_(torch.tensor([0.0, 1.0, 100.0, 1.0]))
    assert net.greedy(x, [True, True, True, True])[0] == 2
    assert net.greedy(x, [True, True, False, True])[0] == 1     # 1 and 3 tie: the first
    assert net.greedy(x, [True, False, False, False])[0] == 0
    with torch.no_grad():
        net.net[0].bias.zero_()
    assert net.greedy(x, [True, True, True, True])[0] == 0      # all equal: stay


def test_policy_explores_with_the_same_draws_as_the_q_table():
    cfg = C.RepositionConfig()
    o = _obs7([True, False, True, True, True, False, True])
    net = D.DoubleDQN(C.n_features(7), 7, seed=0)
    dq = C.make_policy("dqn", cfg, network=net, epsilon=0.3)
    tb = C.make_policy("rl", cfg, table=C.QTable(1, 7), epsilon=0.3)
    assert isinstance(dq, D.DQNPolicy) and dq.mode == "dqn"
    r1, r2 = np.random.default_rng(7), np.random.default_rng(7)
    explored = 0
    for _ in range(300):
        a, info = dq.choose(o, r1)
        b, _ = tb.choose(o, r2)
        assert o.mask[a]
        if info["reason"] == "explore":
            explored += 1
            assert a == b                     # the same draw picks the same random option
        else:
            assert len(info["q"]) == 7 and info["reason"] == "learned"
            assert a == net.greedy(C.features(o, cfg), o.mask)[0]
    assert 50 < explored < 130
    greedy = C.make_policy("dqn", cfg, network=net)
    a, info = greedy.choose(o, None)          # greedy inference draws nothing
    assert info["q"] == pytest.approx(net.q_values(C.features(o, cfg)).tolist())


def test_learns_a_contextual_bandit():
    net = _small(4, 3, seed=1, lr=1e-2, target_every=20)
    rng = np.random.default_rng(0)
    eye = np.eye(3, dtype=np.float32)

    def x_of(c):
        return np.r_[eye[c], 1.0].astype(np.float32)
    for _ in range(1500):
        c, a = int(rng.integers(0, 3)), int(rng.integers(0, 3))
        net.add(x_of(c), a, 1.0 if a == c else 0.0, None, None, 1, True)
    for c in range(3):
        a, q = net.greedy(x_of(c), [True] * 3)
        assert a == c
        assert q[c] == pytest.approx(1.0, abs=0.1)
        assert np.delete(q, c) == pytest.approx([0.0, 0.0], abs=0.1)


@pytest.mark.parametrize("dur, best", [(1, 1), (3, 1), (8, 0)])
def test_bootstraps_through_a_chain_with_semi_mdp_discounting(dur, best):
    """From A: stop (0.5 now) or go (nothing now, B after `dur` slots). From B: stop (1.0;
    going is not allowed there). Q(A, go) = 0.9^dur: worth it after 1 or 3 slots (0.9,
    0.73), not after 8 (0.43)."""
    net = _small(3, 2, seed=2)
    a_, b_ = np.array([1, 0, 1], np.float32), np.array([0, 1, 1], np.float32)
    rng = np.random.default_rng(3)
    for _ in range(3000):
        if rng.random() < 0.5:
            net.add(a_, 0, 0.5, None, None, 1, True)
        else:
            net.add(a_, 1, 0.0, b_, [True, False], dur, False)
            net.add(b_, 0, 1.0, None, None, 1, True)
    a, q = net.greedy(a_, [True, True])
    assert a == best
    assert q[1] == pytest.approx(0.9 ** dur, abs=0.05)
    assert q[0] == pytest.approx(0.5, abs=0.05)
    assert net.greedy(b_, [True, False])[1][0] == pytest.approx(1.0, abs=0.05)


# ---------------------------------------------------------------- files
def test_save_load_and_every_check_on_a_saved_network(tmp_path):
    w = _line_world()
    net = D.DoubleDQN(C.n_features(w.n_actions), w.n_actions, seed=11)
    net.save(tmp_path / D.STEM, neighbours=w.neighbours,
             meta={"config": w.cfg.to_dict(), "episodes": 1, "city": "line"})
    meta = S.dqn_meta(tmp_path, w)
    assert meta["model"] == "double_dqn" and meta["episodes"] == 1
    assert (meta["n_features"], meta["n_actions"]) == (C.n_features(3), 3)
    assert meta["feature_names"] == C.feature_names(3)
    assert meta["parameters"] == net.n_parameters and meta["torch"] == torch.__version__
    assert D.DQNConfig.from_dict(meta["dqn"]) == net.cfg
    got, meta2 = S.load_dqn(tmp_path, w)
    assert meta2 == meta and got.opt is None and got.X is None
    x = np.random.default_rng(0).normal(size=C.n_features(3)).astype(np.float32)
    assert np.array_equal(got.q_values(x), net.q_values(x))

    with pytest.raises(FileNotFoundError):
        S.dqn_meta(tmp_path / "nowhere", w)
    other = tmp_path / "only_json"
    other.mkdir()
    shutil.copy(tmp_path / f"{D.STEM}.json", other / f"{D.STEM}.json")
    with pytest.raises(FileNotFoundError):
        S.dqn_meta(other, w)
    one_fewer = C.RepositionWorld(dist=w.dist, tau=w.tau, forecast=w.forecast, slot_minutes=5,
                                  fare_per_km=2.0, cfg=C.RepositionConfig(
                                      n_neighbours=1, max_move_km=5.0, max_move_min=20.0))
    with pytest.raises(ValueError):           # 2 options instead of 3
        S.dqn_meta(tmp_path, one_fewer)

    def broken(**change):
        d = tmp_path / f"broken_{len(list(tmp_path.iterdir()))}"
        d.mkdir()
        shutil.copy(tmp_path / f"{D.STEM}.pt", d / f"{D.STEM}.pt")
        doc = json.loads((tmp_path / f"{D.STEM}.json").read_text())
        doc.update(change)
        (d / f"{D.STEM}.json").write_text(json.dumps(doc))
        return d
    bad_nb = np.asarray(w.neighbours).copy()
    bad_nb[0] = bad_nb[0][::-1]
    for change in ({"neighbours": bad_nb.tolist()},
                   {"config": {**w.cfg.to_dict(), "max_move_min": 30.0}},
                   {"features_version": C.FEATURES_VERSION + 1},
                   {"n_features": 99}):
        with pytest.raises(ValueError):
            S.dqn_meta(broken(**change), w)
    with pytest.raises(ValueError):           # the weights disagree with the settings
        S.load_dqn(broken(dqn={**net.cfg.to_dict(), "hidden": [32]}), w)


# ---------------------------------------------------------------- training (tiny city)
@pytest.fixture(scope="module")
def models(tmp_path_factory, tiny_bundle_path):
    from fairfare import training
    out = tmp_path_factory.mktemp("dqn_models")
    training.train_city(bundle_path=tiny_bundle_path, models_dir=out, episodes=2)
    return out


@pytest.fixture(scope="module")
def rt(tiny_bundle_path, models):
    return A.load_runtime("tiny", bundle_path=tiny_bundle_path, models_dir=models,
                          personas=False)


def _world(rt, **kw):
    cfg = C.config_for_city(rt.meta, rt.cfg.utility.max_pickup_km)
    for k, v in kw.items():
        setattr(cfg, k, v)
    return C.RepositionWorld.from_scenario(rt.scenario, rt.dispatch_utility.tt, cfg)


def _copy_models(models, out):
    for f in models.iterdir():
        shutil.copy(f, out / f.name)
    return out


@pytest.fixture(scope="module")
def trained(tmp_path_factory, tiny_bundle_path, models):
    from fairfare.reposition import train as T
    out = _copy_models(models, tmp_path_factory.mktemp("dqn_trained"))
    info = T.train_dqn(bundle_path=tiny_bundle_path, models_dir=out, episodes=3, variants=2)
    T.train_reposition(bundle_path=tiny_bundle_path, models_dir=out, episodes=3, variants=2)
    return out, info


def _weights(models_dir):
    return torch.load(models_dir / f"{D.STEM}.pt", weights_only=True)["state_dict"]


def test_training_saves_the_network_with_its_settings(trained, rt):
    out, info = trained
    world = _world(rt)
    net, meta = S.load_dqn(out, world)
    assert meta["city"] == "tiny" and meta["episodes"] == 3 and meta["variants"] == 2
    assert meta["dispatcher"] == "ours_riders"
    assert meta["trained_on"] == ["training week", "seasonal-naive forecast week"]
    assert meta["config"] == world.cfg.to_dict()
    assert meta["parameters"] == net.n_parameters == info["parameters"] == 7431
    hist = meta["history"]
    assert [h["episode"] for h in hist] == [1, 2, 3]
    # the Q-table's exploration: 0.4 down to 0.05 over the first 80 % of the episodes
    assert [h["epsilon"] for h in hist] == pytest.approx([0.4, 0.18125, 0.05], abs=1e-4)
    assert sum(h["transitions"] for h in hist) == meta["transitions"] == info["transitions"]
    assert sum(h["gradient_steps"] for h in hist) == meta["gradient_steps"]
    # one gradient step per 16 transitions from the 2,000th on
    assert meta["gradient_steps"] == meta["transitions"] // 16 - 1999 // 16 > 0
    assert all(h["loss"] is None or np.isfinite(h["loss"]) for h in hist)
    assert hist[-1]["loss"] is not None
    # the same weeks and reward normalisers as the Q-table
    _q, qmeta = S.load_table(out, world)
    for k in ("refs", "config", "kernel_km", "trained_on", "dispatcher", "variants"):
        assert meta[k] == qmeta[k], k


def test_training_is_deterministic(trained, tiny_bundle_path, tmp_path, models):
    from fairfare.reposition import train as T
    out, _ = trained
    T.train_dqn(bundle_path=tiny_bundle_path, models_dir=_copy_models(models, tmp_path),
                episodes=3, variants=2)
    a, b = _weights(out), _weights(tmp_path)
    assert a.keys() == b.keys() and all(torch.equal(a[k], b[k]) for k in a)
    ha = json.loads((out / f"{D.STEM}.json").read_text())["history"]
    hb = json.loads((tmp_path / f"{D.STEM}.json").read_text())["history"]
    assert ha == hb


def test_training_never_sees_the_test_week(trained, tiny_bundle_path, tmp_path, models,
                                           monkeypatch):
    """Scramble everything of the test week (its demand, the travel tables built from all
    trips, its trips): the trained network must not change."""
    import pandas as pd

    from fairfare import bundle as B
    from fairfare.reposition import train as T
    out, _ = trained
    b = B.load_bundle_from_path(tiny_bundle_path)
    t0 = pd.Timestamp(b.meta["test_week"][0])
    first_test_hour = int((t0 - b.epoch) / pd.Timedelta(hours=1))
    real_demand, real_tt, real_trips = B.CityBundle.demand, B.CityBundle.travel_time, \
        B.CityBundle.trips

    def demand(self):
        d = real_demand(self)
        d.od[:, :, first_test_hour:] = 999
        d.org[:, first_test_hour:] = 999 * d.od.shape[1]
        return d

    def travel_time(self, kind="world"):
        tt = real_tt(self, kind)
        if kind == "world":
            tt.tau = tt.tau * 3.0 + 7.0
        return tt

    def trips(self):
        df = real_trips(self).copy()
        late = df.pickup_ts >= t0
        df.loc[late, "o"] = 0
        df.loc[late, "d"] = 5
        return df

    monkeypatch.setattr(B.CityBundle, "demand", demand)
    monkeypatch.setattr(B.CityBundle, "travel_time", travel_time)
    monkeypatch.setattr(B.CityBundle, "trips", trips)
    T.train_dqn(bundle_path=tiny_bundle_path, models_dir=_copy_models(models, tmp_path),
                episodes=3, variants=2)
    a, b2 = _weights(out), _weights(tmp_path)
    assert all(torch.equal(a[k], b2[k]) for k in a)


def test_training_needs_the_dispatchers_first(tiny_bundle_path, tmp_path):
    from fairfare.reposition import train as T
    with pytest.raises(FileNotFoundError, match="omegas"):
        T.train_dqn(bundle_path=tiny_bundle_path, models_dir=tmp_path, episodes=1)


# ---------------------------------------------------------------- the slot environment
class _Recorder:
    """A learner that only records what it is given (the DQN's interface)."""

    def __init__(self):
        self.rows = []

    def add_transition(self, obs, action, reward, nxt, duration, cfg):
        self.rows.append((int(obs.state), int(action), float(reward),
                          None if nxt is None else int(nxt.state), int(duration)))


class _RecordingTable(C.QTable):
    def __init__(self, *a):
        super().__init__(*a)
        self.rows = []

    def update(self, s, a, reward, s_next, mask_next, duration, cfg):
        self.rows.append((int(s), int(a), float(reward),
                          None if s_next is None else int(s_next), int(duration)))
        return super().update(s, a, reward, s_next, mask_next, duration, cfg)


def _ours(rt):
    return R.make_policy("ours_riders", rt.cfg, rt.scenario, models_dir=rt.models_dir)


def test_both_learners_get_the_same_transitions_and_rewards(rt):
    world = _world(rt)
    refs = C.RewardRefs(trip_value=5.0, rate_per_hour=2.0)
    runs = []
    for learner in (_RecordingTable(world.space.n, world.n_actions), _Recorder()):
        explorer = C.make_policy("rl", world.cfg, table=C.QTable(world.space.n,
                                                                  world.n_actions), epsilon=1.0)
        res = S.run_reposition_replay(rt.scenario, _ours(rt), rt.dispatch_utility, world,
                                      explorer, refs=refs, learn=learner, seed=5)
        runs.append((learner.rows, res.meta["reposition"]))
    (rows_q, rep_q), (rows_d, rep_d) = runs
    assert len(rows_q) > 100 and rows_q == rows_d
    assert rep_q["updates"] == rep_d["updates"] == len(rows_d)
    assert rep_q["moves"] == rep_d["moves"]
    assert any(r[3] is None for r in rows_d) and any(r[4] > 1 for r in rows_d)


def _random_network(world, seed=3):
    """A seeded untrained network with large weights: it moves often, to varied zones."""
    net = D.DoubleDQN(C.n_features(world.n_actions), world.n_actions, seed=seed)
    with torch.no_grad():
        for p in net.net.parameters():
            p.mul_(3.0)
    return net


def test_dqn_replay_follows_every_movement_rule_and_is_seeded(rt):
    sc = rt.scenario
    world = _world(rt)
    mover = C.make_policy("dqn", world.cfg, network=_random_network(world))
    res = S.run_reposition_replay(sc, _ours(rt), rt.dispatch_utility, world, mover, seed=0)
    rep = res.meta["reposition"]
    assert rep["mode"] == "dqn" and rep["decisions"] > 0 and rep["started"] > 20
    cfg = world.cfg
    tau = rt.world_utility.tt.tau
    for mv in rep["moves"]:
        v, t0 = mv["driver"], mv["t0"]
        assert sc.drivers.online[v, t0]
        assert mv["dest"] != mv["from"] and mv["km"] <= cfg.max_move_km + 1e-6
        p = int(sc.timeline.profile[t0])
        assert mv["minutes"] == pytest.approx(float(tau[mv["from"], mv["dest"], p]))
        assert mv["spell"] <= cfg.max_moves_per_spell
        assert mv["cost"] == pytest.approx(mv["frac"] * mv["km"] * sc.utility.fare_per_km)
    again = S.run_reposition_replay(sc, _ours(rt), rt.dispatch_utility, world,
                                    C.make_policy("dqn", world.cfg,
                                                  network=_random_network(world)), seed=0)
    assert again.meta["reposition"]["moves"] == rep["moves"]
    assert np.array_equal(again.assign_drv, res.assign_drv)


def test_the_trained_network_runs_greedy_in_the_replay(trained, rt):
    out, _ = trained
    world = _world(rt)
    net, _meta = S.load_dqn(out, world)
    res = S.run_reposition_replay(rt.scenario, _ours(rt), rt.dispatch_utility, world,
                                  C.make_policy("dqn", world.cfg, network=net), seed=0)
    rep = res.meta["reposition"]
    assert rep["mode"] == "dqn" and rep["decisions"] > 0
    assert rep["started"] <= rep["decisions"]
    assert net.opt is None                    # inference never trains
