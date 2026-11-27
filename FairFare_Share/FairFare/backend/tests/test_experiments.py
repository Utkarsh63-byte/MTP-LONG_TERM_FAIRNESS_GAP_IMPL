"""Phase 3 - offline experiments: every rule replayed over the full test week.

These files feed the Compare and Results pages (CONTRACTS section 8).
"""
from __future__ import annotations

import csv
import json
import shutil
import warnings

import pytest

from fairfare import experiments as X
from fairfare.algorithms import registry as R

ROW_KEYS = ["algorithm", "name", "family", "total_value", "rate_ratio", "rate_between",
            "rate_var", "gini_rate", "util_var", "util_adj_var", "idle", "service_rate",
            "served", "rate_ft", "rate_pt", "pay_ratio", "pay_ft", "pay_pt", "pay_total"]


@pytest.fixture(scope="module")
def models(tmp_path_factory, tiny_bundle_path):
    from fairfare import training
    out = tmp_path_factory.mktemp("x_models")
    training.train_city(bundle_path=tiny_bundle_path, models_dir=out, episodes=2)
    return out


@pytest.fixture(scope="module")
def run(tiny_bundle_path, models, tmp_path_factory):
    out = tmp_path_factory.mktemp("x_results")
    summary = X.run_city(bundle_path=tiny_bundle_path, models_dir=models, results_dir=out)
    return out, summary


def _rows(results_dir):
    with open(results_dir / "tiny" / "methods.csv", newline="") as f:
        return list(csv.DictReader(f))


def test_every_available_rule_has_a_row(run):
    out, summary = run
    rows = _rows(out)
    expect = [a["id"] for a in R.list_algorithms() if a["available"]]
    assert [r["algorithm"] for r in rows] == expect
    for r in rows:
        for k in ROW_KEYS + ["rate_group_ratio", "fairness_total_var", "util_adj_var"]:
            assert k in r, k
        assert r["name"] == R.algorithm_name(r["algorithm"])
    assert summary["city"] == "tiny" and summary["algorithms"] == expect
    assert summary["skipped"] == {}
    assert all(isinstance(n, str) and n for n in summary["notes"])


def test_a_row_equals_the_research_metrics_of_the_same_replay(run, tiny_bundle_path, models):
    from ltf.metrics import compute

    from fairfare.engine.replay import run_replay
    from fairfare.sim import adapter as A

    rt = A.load_runtime("tiny", bundle_path=tiny_bundle_path, models_dir=models,
                        personas=False)
    pol = R.make_policy("ours", rt.cfg, rt.scenario, models_dir=models)
    res = run_replay(rt.scenario, pol, rt.dispatch_utility, method="ours")
    m = compute(res, rt.scenario.drivers, rt.cfg)
    row = next(r for r in _rows(run[0]) if r["algorithm"] == "ours")
    assert float(row["total_value"]) == pytest.approx(m.total_utility)
    assert float(row["rate_ratio"]) == pytest.approx(m.rate_group_ratio)
    assert float(row["rate_between"]) == pytest.approx(m.rate_var_between)
    assert float(row["util_adj_var"]) == pytest.approx(m.util_adj_var)
    assert int(row["served"]) == m.n_assigned and int(row["idle"]) == m.n_idle_drivers


def test_frames_cover_the_week_and_end_at_the_week_totals(run):
    fr = json.loads((run[0] / "tiny" / "frames_ours.json").read_text())
    assert fr["algorithm"] == "ours" and fr["hours"] == 168
    assert fr["name"] == R.algorithm_name("ours")
    assert [f["h"] for f in fr["frames"]] == list(range(1, 169))
    last = fr["frames"][-1]
    assert last["value"] == pytest.approx(fr["row"]["total_value"])
    assert last["served"] == fr["row"]["served"]
    assert last["rate_ratio"] == pytest.approx(fr["row"]["rate_ratio"])
    assert last["rate_between"] == pytest.approx(fr["row"]["rate_between"])
    served = [f["served"] for f in fr["frames"]]
    assert served == sorted(served)
    assert len(fr["scatter"]) == 28                       # one snapshot every 6 h
    n = len(fr["scatter"][0])
    for snap in fr["scatter"]:
        assert len(snap) == n                             # same drivers in every frame
        for hours, earnings, group in snap:
            assert hours >= 0 and group in (0, 1, 2)
    assert set(fr["row"]) == set(ROW_KEYS)


def test_compare_and_results_endpoints_serve_the_files(run, tiny_bundle_path, models):
    from fairfare.api.app import create_app

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from fastapi.testclient import TestClient
    out, _ = run
    app = create_app(cities={"tiny": {"bundle_path": tiny_bundle_path, "models_dir": models}},
                     results_dir=out, start_engine=False, default_city="tiny")
    with TestClient(app) as c:
        cmp = c.get("/api/compare/tiny", params={"a": "kang", "b": "ours"})
        assert cmp.status_code == 200, cmp.text
        body = cmp.json()
        assert len(body["frames"]) == 168 and body["summary"]["b"]["algorithm"] == "ours"
        assert len(body["scatter"]["a"]) == 28
        res = c.get("/api/results/tiny").json()
        assert [r["algorithm"] for r in res["rows"]] == [r["algorithm"] for r in _rows(out)]
        assert res["notes"] and res["created"]


def test_rules_without_a_model_are_skipped_and_noted(tiny_bundle_path, models, tmp_path):
    bare = tmp_path / "bare"
    bare.mkdir()
    shutil.copy(models / "omegas.json", bare / "omegas.json")
    s = X.run_city(bundle_path=tiny_bundle_path, models_dir=bare, results_dir=tmp_path,
                   algos=["greedy_eff", "ours"])
    assert s["algorithms"] == ["greedy_eff"] and "ours" in s["skipped"]
    assert any("ours" in n for n in s["notes"])
    assert [r["algorithm"] for r in _rows(tmp_path)] == ["greedy_eff"]


def test_research_reference_is_only_for_the_thesis_city():
    assert X.research_reference({"id": "tiny", "pipeline": "bundle"}) is None
    ref = X.research_reference({"id": "nyc", "pipeline": "research"})
    if ref is not None:                                   # the thesis outputs exist
        assert ref["unit"].startswith("distance") and ref["rows"]
        assert {"method", "total_utility", "rate_group_ratio", "rate_var_between"} <= set(
            ref["rows"][0])


def test_early_frames_have_no_ratio_until_both_groups_have_enough_drivers():
    import numpy as np

    cum = np.array([10.0, 20.0, 30.0, 40.0])
    hours = np.array([3.0, 3.0, 3.0, 3.0])
    group = np.array([0, 1, 1, 1])                 # one full-timer only
    assert X.rate_stats(cum, hours, group, 2.0) == (None, None)
    group = np.array([0, 0, 0, 1, 1, 1])
    cum = np.array([10.0, 12.0, 14.0, 20.0, 22.0, 24.0])
    ratio, between = X.rate_stats(cum, np.full(6, 2.0), group, 2.0)
    assert ratio == pytest.approx(22.0 / 12.0) and between > 0


def test_pay_columns_are_the_driver_share_of_tariff_fares(run, tiny_bundle_path, models):
    import numpy as np

    from fairfare.engine.replay import run_replay
    from fairfare.sim import adapter as A

    rt = A.load_runtime("tiny", bundle_path=tiny_bundle_path, models_dir=models,
                        personas=False)
    pol = R.make_policy("greedy_eff", rt.cfg, rt.scenario, models_dir=models)
    res = run_replay(rt.scenario, pol, rt.dispatch_utility, method="greedy_eff")
    pay = X.assignment_pay(res, rt)
    assert (pay > 0).all() and len(pay) == res.n_assigned
    row = next(r for r in _rows(run[0]) if r["algorithm"] == "greedy_eff")
    assert float(row["pay_total"]) == pytest.approx(float(pay.sum()), rel=1e-6)
    fr = json.loads((run[0] / "tiny" / "frames_greedy_eff.json").read_text())
    assert "pay_ratio" in fr["frames"][-1]
    share = rt.meta["tariff"].get("driver_share", 0.75)
    t = rt.meta["tariff"]
    assert pay.min() >= share * t["min_fare"] - 1e-9
