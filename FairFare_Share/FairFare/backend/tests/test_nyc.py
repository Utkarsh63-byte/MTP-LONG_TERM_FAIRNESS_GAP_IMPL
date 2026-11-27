"""Phase 1 - New York bundle and the research-identity check.

The app must run *exactly* the research pipeline for New York: same scenario,
same requests, same drivers, same tables.
"""
from __future__ import annotations

import numpy as np
import pytest

from fairfare.paths import RESEARCH_ROOT

pytestmark = pytest.mark.data

if not (RESEARCH_ROOT / "cache" / "trips.parquet").exists():
    pytest.skip("research cache not available", allow_module_level=True)


@pytest.fixture(scope="module")
def nyc_bundle(tmp_path_factory):
    from fairfare.bundle import load_bundle_from_path
    from fairfare.cities.nyc import build_nyc_bundle
    path = build_nyc_bundle(tmp_path_factory.mktemp("nyc") / "nyc")
    return load_bundle_from_path(path)


def test_nyc_bundle_is_valid(nyc_bundle):
    from fairfare.bundle import validate_bundle
    assert validate_bundle(nyc_bundle.path) == []
    assert nyc_bundle.n_nodes == 87 and nyc_bundle.meta["pipeline"] == "research"
    assert len(nyc_bundle.zones["features"]) == 87
    assert len(nyc_bundle.places) >= 10
    assert nyc_bundle.meta["fare_per_km"] == pytest.approx(3.954, abs=0.01)


def test_nyc_tables_are_the_research_tables(nyc_bundle):
    cache = RESEARCH_ROOT / "cache"
    dist = np.load(cache / "distance.npz")
    world = np.load(cache / "traveltime.npz")
    train = np.load(cache / "traveltime_train.npz")
    g = nyc_bundle.road_graph()
    assert np.array_equal(g.dist, dist["dist"])
    tw, tr = nyc_bundle.travel_time("world"), nyc_bundle.travel_time("train")
    for k in ("tau", "tau_bar", "c", "level", "n_obs"):
        assert np.array_equal(getattr(tw, k), world[k])
        assert np.array_equal(getattr(tr, k), train[k])


@pytest.mark.slow
def test_nyc_scenario_is_identical_to_the_research_build(nyc_bundle):
    from ltf.config import Config
    from ltf.sim.scenario import build_scenario as research_build

    from fairfare.sim import adapter as A

    cfg = A.make_config(nyc_bundle.meta, unit="distance")
    ours = A.build_scenario(nyc_bundle, cfg, week="test")
    ref = research_build(Config())
    assert ours.requests.sample_rate == ref.requests.sample_rate
    for k in ("slot", "o", "d"):
        assert np.array_equal(getattr(ours.requests, k), getattr(ref.requests, k))
    assert np.array_equal(ours.drivers.online, ref.drivers.online)
    assert np.array_equal(ours.drivers.group, ref.drivers.group)
