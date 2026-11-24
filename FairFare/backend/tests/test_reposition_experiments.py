"""Offline comparison of the repositioning configurations (none, Q-table, Double DQN)."""
from __future__ import annotations

import json
import shutil

import numpy as np
import pytest

from fairfare.reposition import experiments as X


@pytest.fixture(scope="module")
def trained(tmp_path_factory, tiny_bundle_path):
    from fairfare import training
    from fairfare.reposition import train as T
    out = tmp_path_factory.mktemp("xmodels")
    training.train_city(bundle_path=tiny_bundle_path, models_dir=out, episodes=2)
    T.train_reposition(bundle_path=tiny_bundle_path, models_dir=out, episodes=2, variants=1)
    T.train_dqn(bundle_path=tiny_bundle_path, models_dir=out, episodes=2, variants=1)
    return out


@pytest.fixture(scope="module")
def summary(trained, tiny_bundle_path, tmp_path_factory):
    res = tmp_path_factory.mktemp("xresults")
    s = X.run_city(bundle_path=tiny_bundle_path, models_dir=trained, results_dir=res,
                   seeds=2)
    return s, res


def test_every_configuration_on_every_seed(summary):
    s, res = summary
    rows = s["runs"]
    assert {(r["mode"], r["seed"]) for r in rows} == {(m, k) for m in X.MODES for k in (0, 1)}
    for r in rows:
        assert set(X.RUN_KEYS) <= set(r)
        assert 0 <= r["served_pct"] <= 100 and r["requests"] > 0
        assert r["net_value"] == pytest.approx(r["total_value"] - r["reposition_cost"])
        if r["mode"] == "none":
            assert r["moves"] == 0 and r["reposition_km"] == 0
    # identical scenarios: every configuration of a seed sees the same requests and fleet
    for k in (0, 1):
        same = {(r["requests"], r["servable"], r["driver_hours"]) for r in rows if r["seed"] == k}
        assert len(same) == 1
    out = json.loads((res / "tiny" / "repositioning.json").read_text())
    assert X.MODES == ("none", "rl", "dqn")
    assert out["city"] == "tiny" and len(out["runs"]) == len(X.MODES) * 2
    assert set(out["summary"]) == set(X.MODES) and set(out["paired"]) == {"rl", "dqn"}
    assert (res / "tiny" / "repositioning.csv").exists()
    assert out["identity_check"]["equal"] is True
    assert "test week" in " ".join(out["notes"])
    assert "Double DQN" in " ".join(out["notes"]) and out["skipped"] == {}
    assert out["network"]["parameters"] == 7431 and out["network"]["episodes"] == 2


def test_summary_is_mean_and_spread_over_seeds(summary):
    s, _ = summary
    for mode in X.MODES:
        vals = [r["served_pct"] for r in s["runs"] if r["mode"] == mode]
        got = s["summary"][mode]["served_pct"]
        assert got["mean"] == pytest.approx(np.mean(vals))
        assert got["std"] == pytest.approx(np.std(vals, ddof=1))
    d = s["paired"]["rl"]["served_pct"]
    rl = [r["served_pct"] for r in sorted(s["runs"], key=lambda r: r["seed"]) if r["mode"] == "rl"]
    off = [r["served_pct"] for r in sorted(s["runs"], key=lambda r: r["seed"])
           if r["mode"] == "none"]
    assert d["diffs"] == pytest.approx(list(np.subtract(rl, off)))
    assert d["better_on"] == sum(x > 0 for x in d["diffs"]) or not X.HIGHER_IS_BETTER["served_pct"]
    # the Double DQN seed by seed against the Q-table
    by = {(r["mode"], r["seed"]): r for r in s["runs"]}
    for k in X.METRICS:
        p = s["dqn_vs_rl"][k]
        want = [by[("dqn", seed)][k] - by[("rl", seed)][k] for seed in (0, 1)]
        assert p["diffs"] == pytest.approx(want) and p["seeds"] == 2
    p = s["dqn_vs_rl"]["net_value"]
    assert p["better_on"] == sum(x > 0 for x in p["diffs"])
    p = s["dqn_vs_rl"]["rate_ratio"]
    assert p["better_on"] == sum(abs(by[("dqn", k)]["rate_ratio"] - 1)
                                 < abs(by[("rl", k)]["rate_ratio"] - 1) for k in (0, 1))


def test_seed_zero_none_is_the_offline_result_of_the_dispatcher(summary, trained,
                                                                tiny_bundle_path):
    from ltf.metrics import compute

    from fairfare.algorithms import registry as R
    from fairfare.engine.replay import run_replay
    from fairfare.sim import adapter as A
    s, _ = summary
    rt = A.load_runtime("tiny", bundle_path=tiny_bundle_path, models_dir=trained,
                        personas=False)
    assert X.DISPATCHER == "ours_riders"                   # the app's default rule
    pol = R.make_policy(X.DISPATCHER, rt.cfg, rt.scenario, models_dir=trained)
    m = compute(run_replay(rt.scenario, pol, rt.dispatch_utility), rt.scenario.drivers, rt.cfg)
    row = next(r for r in s["runs"] if r["mode"] == "none" and r["seed"] == 0)
    assert row["total_value"] == pytest.approx(m.total_utility)
    assert row["rate_between"] == pytest.approx(m.rate_var_between)
    assert row["served"] == m.n_assigned


def test_markdown_tables(summary):
    s, _ = summary
    md = X.markdown(s)
    assert "| Served %" in md or "Served %" in md
    for name in X.MODE_LABELS.values():
        assert name in md


def test_learned_modes_are_skipped_without_their_models(tiny_bundle_path, tmp_path, trained):
    from fairfare import training
    training.train_city(bundle_path=tiny_bundle_path, models_dir=tmp_path, episodes=1)
    shutil.rmtree(tmp_path / "res", ignore_errors=True)
    s = X.run_city(bundle_path=tiny_bundle_path, models_dir=tmp_path, results_dir=tmp_path / "res",
                   seeds=1)
    assert {r["mode"] for r in s["runs"]} == {"none"}
    assert set(s["skipped"]) == {"rl", "dqn"} and s["dqn_vs_rl"] is None
    # only the Q-table: the Double DQN is skipped, the rest runs
    for f in ("reposition.npz", "reposition.json"):
        shutil.copy(trained / f, tmp_path / f)
    s = X.run_city(bundle_path=tiny_bundle_path, models_dir=tmp_path, results_dir=tmp_path / "res",
                   seeds=1)
    assert {r["mode"] for r in s["runs"]} == {"none", "rl"} and set(s["skipped"]) == {"dqn"}
    assert "no Double DQN" in s["skipped"]["dqn"]
    assert "Double DQN against" not in X.markdown(s)
