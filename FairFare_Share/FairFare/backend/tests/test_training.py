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
