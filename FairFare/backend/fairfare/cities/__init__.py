"""City bundle builders. One module per city, each exposing ``build_<id>_bundle(out_dir)``.

Build from the command line:  ``python -m fairfare.cities build nyc``
"""
from __future__ import annotations

import importlib
import math
from pathlib import Path

from .. import paths

BUILDERS = {"nyc": "build_nyc_bundle", "chicago": "build_chicago_bundle",
            "bengaluru": "build_bengaluru_bundle"}


def build_city(city_id: str, out_dir=None, **kwargs) -> Path:
    """Build one city's bundle into ``data/bundles/<id>`` (or ``out_dir``)."""
    if city_id not in BUILDERS:
        raise KeyError(f"unknown city '{city_id}'")
    mod = importlib.import_module(f"{__name__}.{city_id}")
    fn = getattr(mod, BUILDERS[city_id])
    return fn(Path(out_dir) if out_dir is not None else paths.bundle_dir(city_id), **kwargs)


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(min(1.0, a)))


def nearest_node(lat: float, lon: float, node_lat, node_lon) -> int:
    best, best_d = 0, float("inf")
    for i, (a, b) in enumerate(zip(node_lat, node_lon)):
        d = haversine_km(lat, lon, float(a), float(b))
        if d < best_d:
            best, best_d = i, d
    return best


def unique_names(base: list[str], lat, lon) -> list[str]:
    """Make zone names unique: repeated names get a compass suffix (or a number)."""
    import numpy as np

    lat = np.asarray(lat, float)
    lon = np.asarray(lon, float)
    out = list(base)
    groups: dict[str, list[int]] = {}
    for i, n in enumerate(base):
        groups.setdefault(n, []).append(i)
    for name, idx in groups.items():
        if len(idx) == 1:
            continue
        clat, clon = lat[idx].mean(), lon[idx].mean()
        kx = math.cos(math.radians(clat))
        used: dict[str, int] = {}
        centre = min(idx, key=lambda i: (lat[i] - clat) ** 2 + ((lon[i] - clon) * kx) ** 2)
        for i in idx:
            if len(idx) >= 3 and i == centre:
                tag = "Central"
            else:
                ang = math.degrees(math.atan2(lat[i] - clat, (lon[i] - clon) * kx))
                tag = ["East", "North-East", "North", "North-West", "West",
                       "South-West", "South", "South-East"][int(((ang + 22.5) % 360) // 45)]
            used[tag] = used.get(tag, 0) + 1
            out[i] = f"{name} {tag}" if used[tag] == 1 else f"{name} {tag} {used[tag]}"
    return out
