"""Phase 1 - adapter: bundle -> research Scenario, runtime with personas."""
from __future__ import annotations

import numpy as np
import pandas as pd

from fairfare.sim import adapter as A


def test_make_config_applies_overrides(tiny_bundle):
    cfg = A.make_config(tiny_bundle.meta, unit="money")
    assert cfg.utility.unit == "money"
    assert cfg.utility.max_pickup_km == 6.0
    assert cfg.protocol.test_start == tiny_bundle.meta["test_week"][0]
    assert cfg.protocol.sim_train_start == tiny_bundle.meta["train_week"][0]


def test_make_timeline_profiles_and_hours():
    tl = A.make_timeline("2024-01-08", "2024-01-15", epoch="2024-01-01")
    assert tl.n_slots == 2016 and tl.slot_minutes == 5
    i = 8 * 12                                   # Monday 08:00
    assert tl.profile[i] == 8
    j = 5 * 288 + 10 * 12                        # Saturday 10:00
    assert tl.profile[j] == 24 + 10
    assert tl.hour_index[0] == 7 * 24            # one week after the epoch
    assert (tl.phase[:864] == 0).all() and (tl.phase[-864:] == 2).all()


def test_build_scenario_test_and_train_weeks(tiny_bundle):
    cfg = A.make_config(tiny_bundle.meta)
    sc = A.build_scenario(tiny_bundle, cfg, week="test")
    assert sc.drivers.n == tiny_bundle.fleet().n
    assert sc.drivers.online.shape == (sc.drivers.n, 2016)
    assert sc.requests.n > 50
    assert np.all(np.diff(sc.requests.slot) >= 0)
    assert 0.3 < sc.offered_load < 0.9
    tr = A.build_scenario(tiny_bundle, cfg, week="train",
                          sample_rate=sc.requests.sample_rate)
    assert tr.requests.sample_rate == sc.requests.sample_rate
    assert pd.Timestamp(tr.timeline.ts[0]) == pd.Timestamp(
        tiny_bundle.meta["train_week"][0])


def test_seasonal_naive_week_reuses_the_test_timeline(tiny_bundle):
    cfg = A.make_config(tiny_bundle.meta)
    sc = A.build_scenario(tiny_bundle, cfg, week="test")
    syn = A.seasonal_naive_week(cfg, sc, tiny_bundle)
    assert syn.timeline is sc.timeline and syn.drivers is sc.drivers
    assert syn.requests.n > 0


def test_research_environment_runs_on_a_bundle_scenario(tiny_bundle):
    from ltf.methods.greedy import make_efficiency_only
    from ltf.metrics import compute
    from ltf.sim.env import Environment

    cfg = A.make_config(tiny_bundle.meta)
    sc = A.build_scenario(tiny_bundle, cfg, week="test")
    res = Environment(sc).run(make_efficiency_only(cfg), method="smoke")
    m = compute(res, sc.drivers, cfg)
    assert res.n_assigned > 0 and m.total_utility > 0


def test_runtime_appends_three_personas(tiny_bundle_path, tmp_path):
    rt = A.load_runtime("tiny", bundle_path=tiny_bundle_path,
                        models_dir=tmp_path / "models")
    n0 = rt.bundle.fleet().n
    dr = rt.scenario.drivers
    assert dr.n == n0 + 3 and rt.persona_ids == [n0, n0 + 1, n0 + 2]
    names = [rt.driver_names[i] for i in rt.persona_ids]
    assert [n.split()[0] for n in names] == ["Ramesh", "Suresh", "Mohan"]
    h = dr.online_hours[rt.persona_ids]
    assert h[0] >= 40 and h[1] <= 20 and h[2] <= 20
    assert dr.group[rt.persona_ids].tolist() == [0, 1, 1]
    assert rt.demo_start_slot == 4 * 288 + 18 * 12
    # all three start a fresh shift (at home) exactly when the live demo starts
    s = rt.demo_start_slot
    for v in rt.persona_ids:
        assert dr.shift_start[v, s] and not dr.online[v, s - 1]
    # the persona blurbs quote the hours their schedules really give
    for v, name in zip(rt.persona_ids, names):
        assert f"{dr.online_hours[v]:.0f} hours" in A.people.persona_text(v - n0)
    # the three homes are close enough that all three can compete for one ride
    homes = dr.home_node[rt.persona_ids].astype(int)
    reach = 0.8 * rt.cfg.utility.max_pickup_km
    dist = rt.scenario.graph.dist
    assert float(dist[homes[0], homes[2]]) <= reach and float(dist[homes[1], homes[2]]) <= reach
    # dispatcher reads pre-test-week traffic, the world reads the full month
    assert rt.dispatch_utility.tt is not rt.world_utility.tt
    assert rt.cfg.fairness.omega_rate is not None   # calibrated, not the 0.6 default
    assert len(rt.driver_names) == dr.n and len(rt.driver_cars) == dr.n
