"""Phase 1 - training: calibrate omegas, train MOMAQL agents, reload them."""
from __future__ import annotations

import json

import numpy as np

from fairfare import training
from fairfare.algorithms import registry as R
from fairfare.sim import adapter as A


def test_train_city_saves_loadable_models(tiny_bundle_path, tmp_path):
    out = training.train_city(bundle_path=tiny_bundle_path, models_dir=tmp_path,
                              episodes=2)
    for algo in ("brp", "kang", "ours"):
        z = np.load(tmp_path / f"{algo}.npz")
        assert z["V"].shape == (48, 6, 25)
        meta = json.loads((tmp_path / f"{algo}.json").read_text())
        assert meta["episodes"] == 2 and meta["algo"] == algo
    om = json.loads((tmp_path / "omegas.json").read_text())
    assert {"omega_total", "omega_rate", "omega_util", "sample_rate"} <= set(om)
    assert out["city"] == "tiny"

    rt = A.load_runtime("tiny", bundle_path=tiny_bundle_path, models_dir=tmp_path,
                        personas=False)
    assert rt.cfg.fairness.omega_rate == om["omega_rate"]
    pol = R.make_policy("ours", rt.cfg, rt.scenario, models_dir=tmp_path)
    assert np.array_equal(pol.V, np.load(tmp_path / "ours.npz")["V"])

    # the rider term of FairFare + riders: FairFare's typical trip on the training week
    from fairfare.algorithms import new_policies as NP
    from fairfare.engine.replay import run_replay
    ref = json.loads((tmp_path / NP.RIDER_FILE).read_text())
    assert ref["beta"] == NP.RIDER_BETA and ref["kappa"] == NP.RIDER_KAPPA
    assert out["rider_term"]["U"] == ref["U"]
    real, _ = training.training_scenarios(rt.bundle, rt.cfg, rt.scenario, om["sample_rate"])
    res = run_replay(real, R.make_policy("ours", rt.cfg, real, models_dir=tmp_path), None)
    u = res.assign_utility[res.assign_utility > 0]
    assert ref["U"] == float(u.mean()) and ref["trips"] == len(u)
    riders = R.make_policy("ours_riders", rt.cfg, rt.scenario, models_dir=tmp_path)
    assert riders.U == ref["U"]
    # recomputing only the rider term from the saved models gives the same number
    (tmp_path / NP.RIDER_FILE).unlink()
    again = training.train_rider_term(bundle_path=tiny_bundle_path, models_dir=tmp_path)
    assert again["U"] == ref["U"]
    assert json.loads((tmp_path / NP.RIDER_FILE).read_text())["U"] == ref["U"]
