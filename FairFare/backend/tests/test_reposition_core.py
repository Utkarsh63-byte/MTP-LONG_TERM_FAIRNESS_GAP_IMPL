"""Repositioning RL core: state, feasible actions, forecast, reward, Q-table, policies."""
from __future__ import annotations

import json
import math

import numpy as np
import pytest

from fairfare.reposition import core as C


# ---------------------------------------------------------------- state space
def test_state_space_encodes_every_combination_once():
    cfg = C.RepositionConfig()
    sp = C.StateSpace(5, cfg)
    assert sp.shape == (5, 12, 3, 3, 3, 3)
    assert sp.n == 5 * 12 * 81
    seen = set()
    for z in range(5):
        for tb in range(12):
            for g in range(3):
                for r in range(3):
                    for b in range(3):
                        for h in range(3):
                            s = sp.encode(z, tb, g, r, b, h)
                            assert 0 <= s < sp.n
                            assert sp.decode(s) == (z, tb, g, r, b, h)
                            seen.add(s)
    assert len(seen) == sp.n


@pytest.mark.parametrize("profile,block", [(0, 0), (3, 0), (4, 1), (18, 4), (23, 5),
                                           (24, 6), (24 + 18, 10), (47, 11)])
def test_time_block_is_four_hours_of_the_weekday_or_weekend_profile(profile, block):
    sp = C.StateSpace(3, C.RepositionConfig())
    assert sp.time_block(profile) == block


def test_buckets():
    cfg = C.RepositionConfig()
    assert [C.gap_bucket(x, cfg.gap_edges) for x in (0.5, 1.0, 1.24, 1.25, 1.9, 2.0, 9.0)] == \
        [0, 0, 0, 1, 1, 2, 2]
    # deficit > 0 means behind the fleet: bucket 2 behind, 1 on par, 0 ahead
    assert [C.deficit_bucket(x, cfg.deficit_edge) for x in (-0.5, -0.15, 0.0, 0.15, 0.3)] == \
        [0, 1, 1, 1, 2]
    assert [C.hours_bucket(x, cfg.hours_edges) for x in (0.0, 0.99, 1.0, 2.9, 3.0, 8.0)] == \
        [0, 0, 1, 1, 2, 2]


def test_rate_and_busy_deficits_are_relative_to_the_fleet_and_ignore_short_hours():
    cum = np.array([10.0, 30.0, 20.0, 99.0])
    hours = np.array([2.0, 2.0, 4.0, 1.0])          # driver 3: under 2 h, not trusted
    d = C.rate_deficits(cum, hours, min_hours=2.0)
    rates = np.array([5.0, 15.0, 5.0])
    mean = rates.mean()
    assert d[:3] == pytest.approx((mean - rates) / mean)
    assert d[3] == 0.0
    assert d[0] > 0 > d[1]                           # 0 is behind, 1 is ahead

    busy = np.array([6, 18, 12, 1])
    online = np.array([24, 24, 48, 12])
    bd = C.busy_deficits(busy, online, hours, min_hours=2.0)
    nu = np.array([0.25, 0.75, 0.25])
    assert bd[:3] == pytest.approx((nu.mean() - nu) / nu.mean())
    assert bd[3] == 0.0
    # nobody trusted yet: everyone on par
    assert np.all(C.rate_deficits(cum, np.ones(4), 2.0) == 0)


def test_neighbour_table_is_sorted_by_road_distance_and_padded():
    dist = np.array([[0.5, 2.0, 1.0, 9.0],
                     [2.0, 0.5, 3.0, 1.5],
                     [1.0, 3.0, 0.5, 4.0],
                     [9.0, 1.5, 4.0, 0.5]], np.float32)
    nb = C.neighbour_table(dist, n=3, max_km=5.0)
    assert nb.shape == (4, 3)
    assert list(nb[0]) == [2, 1, -1]                 # 9 km is beyond 5 km
    assert list(nb[1]) == [3, 0, 2]
    assert list(nb[3]) == [1, 2, -1]
    assert all(z != i for i, row in enumerate(nb) for z in row)


# ---------------------------------------------------------------- forecast
def test_forecast_reads_only_demand_at_least_one_week_old():
    rng = np.random.default_rng(0)
    K, H = 4, 24 * 21
    org = rng.integers(0, 50, (K, H)).astype(np.int32)
    fc = C.SeasonalForecast(org, sample_rate=0.1, weeks=2)
    h = 24 * 20 + 9
    want = 0.1 * (org[:, h - 168] + org[:, h - 336]) / 2.0
    assert fc.per_hour(h) == pytest.approx(want)
    # nothing in the last 167 hours (the "future" for a test week) is ever read
    leaked = org.copy()
    leaked[:, h - 167:] = 10 ** 6
    assert C.SeasonalForecast(leaked, 0.1, weeks=2).per_hour(h) == pytest.approx(want)
    # one week of history only: the one lag that exists
    assert fc.per_hour(200) == pytest.approx(0.1 * org[:, 200 - 168])
    # no history at all: no forecast
    assert np.all(fc.per_hour(100) == 0)


# ---------------------------------------------------------------- world and observations
def _world(cfg=None, **kw):
    """Three zones on a line, 1 km apart; zone 2 has most of the demand."""
    cfg = cfg or C.RepositionConfig(n_neighbours=2, max_move_km=5.0, max_move_min=20.0)
    dist = np.array([[0.4, 1.0, 2.0],
                     [1.0, 0.4, 1.0],
                     [2.0, 1.0, 0.4]], np.float32)
    tau = np.zeros((3, 3, 48), np.float32)
    tau[:] = (dist * 4.0)[:, :, None]                     # 4 minutes a km
    H = 24 * 14
    org = np.zeros((3, H), np.int32)
    org[0], org[1], org[2] = 10, 20, 70
    fc = C.SeasonalForecast(org, sample_rate=1.0, weeks=1)
    return C.RepositionWorld(dist=dist, tau=tau, forecast=fc, slot_minutes=5,
                             fare_per_km=2.0, cfg=cfg, **kw)


def test_opportunity_is_demand_near_a_zone_per_free_driver_near_it():
    w = _world()
    lam = w.forecast.per_hour(200) * (5 / 60.0)            # requests a slot
    counts = np.array([3.0, 1.0, 0.0])
    D = w.kernel @ lam
    S = w.kernel @ counts
    opp = w.opportunity(lam, counts, me_zone=0)
    # if I were at z: demand near z / (other free drivers near z + me)
    want = D / (S - w.kernel[:, 0] + 1.0)
    assert opp == pytest.approx(want)
    assert np.allclose(np.diag(w.kernel), 1.0)
    assert w.kernel[0, 1] > w.kernel[0, 2] > 0


def test_observation_feasible_actions():
    w = _world()
    counts = np.array([1.0, 0.0, 0.0])
    o = w.observe(zone=0, profile=18, hour_index=200, hours_left_slots=24, d_rate=0.0,
                  d_busy=0.0, counts=counts)
    assert list(o.dests) == [0, 1, 2]                      # stay, then nearest first
    assert o.mask.tolist() == [True, True, True]
    assert o.minutes[1] == pytest.approx(4.0) and o.km[2] == pytest.approx(2.0)
    # money cost of the empty drive = the research deadhead price (km x fare per km)
    assert o.cost[2] == pytest.approx(2.0 * 2.0)

    # the shift ends before the car could arrive: only near moves (or none) are feasible
    o = w.observe(zone=0, profile=18, hour_index=200, hours_left_slots=2, d_rate=0.0,
                  d_busy=0.0, counts=counts)
    assert o.mask.tolist() == [True, True, False]          # 4 min = 1 slot ok, 8 min = 2 not
    o = w.observe(zone=0, profile=18, hour_index=200, hours_left_slots=1, d_rate=0.0,
                  d_busy=0.0, counts=counts)
    assert o.mask.tolist() == [True, False, False]

    # no going straight back, at most `max_moves_per_spell` moves between trips
    o = w.observe(zone=1, profile=18, hour_index=200, hours_left_slots=24, d_rate=0.0,
                  d_busy=0.0, counts=np.array([0.0, 1.0, 0.0]), last_from=2)
    assert o.mask.tolist() == [True, True, False]          # dests: 1(stay), 0, 2
    o = w.observe(zone=1, profile=18, hour_index=200, hours_left_slots=24, d_rate=0.0,
                  d_busy=0.0, counts=np.array([0.0, 1.0, 0.0]), moves_in_spell=3)
    assert o.mask.tolist() == [True, False, False]

    # heavy traffic makes the far move too long
    tight = _world(C.RepositionConfig(n_neighbours=2, max_move_km=5.0, max_move_min=6.0))
    o = tight.observe(zone=0, profile=18, hour_index=200, hours_left_slots=24, d_rate=0.0,
                      d_busy=0.0, counts=counts, traffic=1.4)
    assert o.mask.tolist() == [True, True, False]          # 5.6 min ok, 11.2 min not
    assert o.minutes[1] == pytest.approx(5.6)


def test_observation_state_reflects_demand_gap_fairness_and_hours():
    w = _world()
    o = w.observe(zone=0, profile=24 + 18, hour_index=200, hours_left_slots=30, d_rate=0.4,
                  d_busy=-0.4, counts=np.array([1.0, 0.0, 0.0]))
    z, tb, gap, rate, busy, hours = w.space.decode(o.state)
    assert (z, tb, rate, busy, hours) == (0, 10, 2, 0, 1)   # 30 slots = 2.5 h
    # the unbucketed inputs travel with the observation (the Double DQN reads them)
    assert (o.profile, o.left_slots) == (42, 30)
    assert (o.d_rate, o.d_busy) == pytest.approx((0.4, -0.4))
    assert o.gap > 2.0 and gap == 2                          # zone 2 is far busier
    assert o.opp[2] > o.opp[1] > o.opp[0]
    assert o.p_match == pytest.approx(min(1.0, o.opp[0]))
    # nothing feasible to move to: no gap
    o = w.observe(zone=0, profile=18, hour_index=200, hours_left_slots=1, d_rate=0.0,
                  d_busy=0.0, counts=np.array([1.0, 0.0, 0.0]))
    assert o.gap == 1.0 and w.space.decode(o.state)[2] == 0


# ---------------------------------------------------------------- reward
def test_reward_components_are_normalised_and_weighted():
    cfg = C.RepositionConfig()
    refs = C.RewardRefs(trip_value=10.0, rate_per_hour=12.0, slot_minutes=5)
    assert refs.slot_cost == pytest.approx(12.0 * (5 / 60) / 10.0)  # an idle slot in trips
    tr = C.Transition(state=0, action=1, t0=0.0, value=15.0, busy_slots=4, idle_slots=2,
                      move_minutes=7.5, move_cost=3.0, p_match=0.2, d_rate=0.5, d_busy=-0.25,
                      phi_start=0.2)
    parts = C.reward_parts(tr, duration=8, phi_end=0.5, refs=refs, cfg=cfg)
    assert parts["trip"] == pytest.approx(1.5)
    assert parts["fair"] == pytest.approx(0.5 * 1.5 + (-0.25) * 4 / 8)
    assert parts["idle"] == pytest.approx(2 * refs.slot_cost)
    assert parts["time"] == pytest.approx(7.5 / 5 * refs.slot_cost)
    assert parts["dist"] == pytest.approx(0.3)
    assert parts["opp"] == pytest.approx(0.2 * 7.5 / 5)
    assert parts["shape"] == pytest.approx(cfg.gamma ** 8 * 0.5 - 0.2)
    want = (cfg.w_trip * parts["trip"] + cfg.w_fair * parts["fair"] - cfg.w_idle * parts["idle"]
            - cfg.w_time * parts["time"] - cfg.w_dist * parts["dist"]
            - cfg.w_opp * parts["opp"] + cfg.w_shape * parts["shape"])
    assert parts["total"] == pytest.approx(want)
    # terminal: the potential of the end state is 0
    assert C.reward_parts(tr, duration=8, phi_end=None, refs=refs, cfg=cfg)["shape"] == \
        pytest.approx(-0.2)
    # every weight is configurable: one weight on, the rest off
    only = C.RepositionConfig(w_trip=0, w_fair=0, w_idle=0, w_time=0, w_dist=2.0, w_opp=0,
                              w_shape=0)
    assert C.reward_parts(tr, 8, 0.5, refs, only)["total"] == pytest.approx(-0.6)


# ---------------------------------------------------------------- Q-table
def test_q_learning_update_is_the_standard_rule_with_per_slot_discounting():
    cfg = C.RepositionConfig(gamma=0.9, alpha_omega=0.7, alpha_min=0.05)
    q = C.QTable(n_states=4, n_actions=3)
    q.Q[2] = [1.0, 5.0, 3.0]
    q.N[2] = [1, 0, 4]                                  # action 1 never tried in state 2
    mask = np.array([True, True, True])
    assert q.best_value(2, mask) == pytest.approx(3.0)  # unvisited actions do not count
    assert q.best_value(2, np.array([True, False, False])) == pytest.approx(1.0)
    assert q.best_value(3, mask) == 0.0                 # nothing known yet

    a0 = q.alpha(0, 1, cfg)
    assert a0 == pytest.approx(1.0)                     # (1 + 0) ** -0.7
    td = q.update(0, 1, reward=2.0, s_next=2, mask_next=mask, duration=3, cfg=cfg)
    target = 2.0 + 0.9 ** 3 * 3.0
    assert td == pytest.approx(target)
    assert q.Q[0, 1] == pytest.approx(target) and q.N[0, 1] == 1
    a1 = q.alpha(0, 1, cfg)
    assert a1 == pytest.approx(2.0 ** -0.7)
    q.update(0, 1, reward=0.0, s_next=None, mask_next=None, duration=1, cfg=cfg)  # terminal
    assert q.Q[0, 1] == pytest.approx(target + a1 * (0.0 - target))
    # the learning rate never drops below alpha_min
    q.N[1, 0] = 10 ** 6
    assert q.alpha(1, 0, cfg) == pytest.approx(0.05)


def test_epsilon_greedy_only_picks_feasible_actions_and_is_seeded():
    q = C.QTable(n_states=1, n_actions=5)
    q.Q[0] = [0.0, 2.0, 9.0, 1.0, 0.0]
    mask = np.array([True, True, False, True, False])
    rng = np.random.default_rng(1)
    assert all(q.epsilon_greedy(0, mask, 0.0, rng) == 1 for _ in range(20))
    picks = [q.epsilon_greedy(0, mask, 1.0, np.random.default_rng([3, i])) for i in range(600)]
    assert set(picks) == {0, 1, 3}                     # never an infeasible action
    counts = np.bincount(picks, minlength=5)
    assert counts[[0, 1, 3]].min() > 150               # about uniform
    a = [q.epsilon_greedy(0, mask, 0.5, np.random.default_rng(7)) for _ in range(5)]
    b = [q.epsilon_greedy(0, mask, 0.5, np.random.default_rng(7)) for _ in range(5)]
    assert a == b
    # ties go to the lowest index, so "stay" wins a tie
    q.Q[0] = [2.0, 2.0, 0.0, 2.0, 0.0]
    assert q.epsilon_greedy(0, mask, 0.0, rng) == 0


def test_greedy_inference_trusts_only_actions_seen_often_enough():
    q = C.QTable(n_states=1, n_actions=3)
    q.Q[0] = [0.1, 0.9, 0.5]
    q.N[0] = [50, 2, 40]
    mask = np.ones(3, bool)
    a, info = q.greedy(0, mask, min_visits=5)
    assert a == 2 and info["gated"] == [1]
    q.N[0] = [3, 50, 40]                               # staying itself barely known: stay
    a, info = q.greedy(0, mask, min_visits=5)
    assert a == 0 and info["reason"] == "unfamiliar"
    q.N[0] = [50, 50, 40]
    assert q.greedy(0, np.array([True, False, True]), min_visits=5)[0] == 2


def test_q_table_save_and_load(tmp_path):
    q = C.QTable(n_states=6, n_actions=3)
    q.Q[:] = np.arange(18).reshape(6, 3) / 7.0
    q.N[:] = np.arange(18).reshape(6, 3)
    nb = np.array([[1, 2], [0, 2], [1, 0]], np.int16)
    meta = {"city": "tiny", "episodes": 3}
    q.save(tmp_path / "reposition", neighbours=nb, meta=meta)
    assert (tmp_path / "reposition.npz").exists() and (tmp_path / "reposition.json").exists()
    q2, nb2, meta2 = C.QTable.load(tmp_path / "reposition")
    assert np.array_equal(q2.Q, q.Q) and np.array_equal(q2.N, q.N)
    assert np.array_equal(nb2, nb) and meta2["city"] == "tiny"
    assert json.loads((tmp_path / "reposition.json").read_text())["episodes"] == 3
    with pytest.raises(ValueError):
        C.QTable.load(tmp_path / "reposition", n_states=7, n_actions=3)
    with pytest.raises(FileNotFoundError):
        C.QTable.load(tmp_path / "missing")


# ---------------------------------------------------------------- policies
def _obs(**kw):
    base = dict(state=0, mask=np.array([True, True, True]), dests=np.array([0, 1, 2]),
                km=np.array([0.0, 1.0, 2.0]), minutes=np.array([0.0, 4.0, 8.0]),
                cost=np.array([0.0, 2.0, 4.0]), demand=np.array([5.0, 6.0, 9.0]),
                opp=np.array([0.1, 0.2, 0.4]), p_match=0.1, gap=4.0, zone=0,
                buckets=(0, 0, 2, 1, 1, 2))
    base.update(kw)
    return C.Observation(**base)


def test_features_of_an_observation_by_hand():
    cfg = C.RepositionConfig(max_move_km=4.0, max_move_min=16.0)
    o = _obs(mask=np.array([True, True, False]), opp=np.array([0.1, 0.2, 4.5]),
             profile=24 + 6, d_rate=1.7, d_busy=-0.3, left_slots=90)
    x = C.features(o, cfg)
    assert x.dtype == np.float32 and x.shape == (C.n_features(3),) == (3 * 5 + 8,)
    assert len(C.feature_names(3)) == len(x)
    assert C.feature_names(3)[:5] == ["feasible_0", "km_0", "minutes_0", "log_demand_0",
                                      "opportunity_0"]
    per = x[:15].reshape(3, 5)
    assert per[:, 0].tolist() == [1.0, 1.0, 0.0]                        # feasible
    assert per[:, 1] == pytest.approx([0.0, 0.25, 0.5])                 # km / 4
    assert per[:, 2] == pytest.approx([0.0, 0.25, 0.5])                 # minutes / 16
    assert per[:, 3] == pytest.approx(np.log1p([5.0, 6.0, 9.0]))        # log(1 + demand)
    assert per[:, 4] == pytest.approx([0.1, 0.2, 3.0])                  # opportunity, cap 3
    g = dict(zip(C.GLOBAL_FEATURES, x[15:]))
    assert g["hour_sin"] == pytest.approx(1.0, abs=1e-6)                # 06:00
    assert g["hour_cos"] == pytest.approx(0.0, abs=1e-6)
    assert g["weekend"] == 1.0
    assert g["log_gap"] == pytest.approx(math.log(4.0))
    assert g["rate_deficit"] == 1.0 and g["busy_deficit"] == pytest.approx(-0.3)  # clipped
    assert g["shift_left"] == 1.0                                       # 90 slots, cap 6 h
    assert g["p_match"] == pytest.approx(0.1)
    # computed once per observation
    assert C.features_of(o, cfg) is C.features_of(o, cfg)
    assert np.array_equal(C.features_of(o, cfg), x)


def test_rl_policy_uses_the_table(tmp_path):
    cfg = C.RepositionConfig(min_visits=2)
    q = C.QTable(n_states=1, n_actions=3)
    q.Q[0] = [0.0, 1.0, -1.0]
    q.N[0] = [9, 9, 9]
    pol = C.make_policy("rl", cfg, table=q)
    a, info = pol.choose(_obs(), None)
    assert a == 1 and info["q"] == pytest.approx([0.0, 1.0, -1.0])
    learner = C.make_policy("rl", cfg, table=q, epsilon=1.0)
    assert {learner.choose(_obs(), np.random.default_rng(i))[0] for i in range(40)} == {0, 1, 2}
    with pytest.raises(ValueError):
        C.make_policy("rl", cfg)                        # a learned rule needs its table
    with pytest.raises(ValueError):
        C.make_policy("teleport", cfg)
    assert C.make_policy("off", cfg) is None
    # the heuristics are gone; two learned modes: the Q-table and the Double DQN
    assert C.MODES == C.LIVE_MODES == ("off", "rl", "dqn")
    assert C.LEARNED_MODES == ("rl", "dqn")
    with pytest.raises(ValueError):
        C.make_policy("dqn", cfg)                       # the DQN needs its network
    for gone in ("demand", "random"):
        with pytest.raises(ValueError):
            C.make_policy(gone, cfg)
        assert gone not in C.MODE_NAMES
    assert all(math.isfinite(v) for v in info["q"])
