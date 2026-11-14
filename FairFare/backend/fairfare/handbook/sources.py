"""Everything the handbook reads, loaded once (all read-only).

* the Learn content and its toy world (``fairfare.algorithms.learn``);
* the rule list (``fairfare.algorithms.registry``);
* per city: ``data/bundles/<city>/meta.json`` (and ``fleet.npz`` when the city
  has its own fleet), ``data/results/<city>/methods.csv`` and ``summary.json``,
  ``data/models/<city>/omegas.json`` and ``<algo>.json``.
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .. import paths, quiet_research_logs
from ..algorithms import registry as R

CITIES = ("nyc", "chicago", "bengaluru")
LEARNED_MODELS = ("brp", "kang", "ours")


@dataclass
class City:
    id: str
    meta: dict
    rows: dict                     # algo -> {column: float | str}, methods.csv
    order: list                    # algo ids in methods.csv order
    summary: dict
    omegas: dict | None
    models: dict                   # algo -> trained-model json
    groups: dict | None            # group -> drivers in the city's own fleet
    groups_trusted: dict | None    # group -> drivers with enough hours for a rate

    @property
    def name(self) -> str:
        return self.meta["name"]

    @property
    def cur(self) -> str:
        return self.meta.get("currency", "$")

    @property
    def code(self) -> str:
        return self.meta.get("currency_code", "")

    def value(self, algo: str, key: str) -> float:
        return float(self.rows[algo][key])

    def best(self, key: str) -> float:
        return max(self.value(a, key) for a in self.order)

    def note_number(self, pattern: str) -> str | None:
        """A number from the summary notes written by fairfare.experiments."""
        for n in self.summary.get("notes", []):
            m = re.search(pattern, n)
            if m:
                return m.group(1)
        return None


@dataclass
class Sources:
    learn: dict
    world: object                  # learn.ToyWorld (research objects)
    algos: list                    # registry.list_algorithms()
    cities: dict                   # id -> City
    cfg: object                    # research Config() with default settings
    city_order: list = field(default_factory=lambda: list(CITIES))

    def algo(self, algo_id: str) -> dict:
        return next(a for a in self.algos if a["id"] == algo_id)

    def learn_algo(self, algo_id: str) -> dict:
        return next(a for a in self.learn["algorithms"] if a["id"] == algo_id)


def _num(v: str):
    try:
        return float(v)
    except (TypeError, ValueError):
        return v


def load_city(city_id: str, results_root: Path, models_root: Path, bundles_root: Path,
              min_hours: float) -> City:
    bdir, rdir, mdir = bundles_root / city_id, results_root / city_id, models_root / city_id
    meta = json.loads((bdir / "meta.json").read_text())
    with open(rdir / "methods.csv", newline="") as fh:
        raw = list(csv.DictReader(fh))
    rows = {r["algorithm"]: {k: _num(v) if k not in ("algorithm", "name", "family", "method")
                             else v for k, v in r.items()} for r in raw}
    summary = json.loads((rdir / "summary.json").read_text())
    om = mdir / "omegas.json"
    omegas = json.loads(om.read_text()) if om.exists() else None
    models = {}
    for a in LEARNED_MODELS:
        f = mdir / f"{a}.json"
        if f.exists():
            models[a] = json.loads(f.read_text())
    groups = trusted = None
    fl = bdir / "fleet.npz"
    if fl.exists():
        z = np.load(fl)
        grp = np.asarray(z["group"])
        hours = np.asarray(z["online_test"]).sum(axis=1) * meta.get("slot_minutes", 5) / 60.0
        groups = {int(k): int((grp == k).sum()) for k in np.unique(grp)}
        trusted = {int(k): int(((grp == k) & (hours >= min_hours)).sum()) for k in np.unique(grp)}
    return City(id=city_id, meta=meta, rows=rows, order=[r["algorithm"] for r in raw],
                summary=summary, omegas=omegas, models=models, groups=groups,
                groups_trusted=trusted)


def load_sources(results_root=None, models_root=None, bundles_root=None,
                 cities=CITIES) -> Sources:
    quiet_research_logs()
    from ltf.config import Config

    from ..algorithms import learn as LM

    cfg = Config()
    learn = LM.build_learn()
    world = LM.toy_world()
    rr = Path(results_root) if results_root else paths.RESULTS
    mr = Path(models_root) if models_root else paths.MODELS
    br = Path(bundles_root) if bundles_root else paths.BUNDLES
    loaded = {c: load_city(c, rr, mr, br, cfg.fairness.min_hours_for_rate) for c in cities}
    return Sources(learn=learn, world=world, algos=R.list_algorithms(), cities=loaded,
                   cfg=cfg, city_order=list(cities))
