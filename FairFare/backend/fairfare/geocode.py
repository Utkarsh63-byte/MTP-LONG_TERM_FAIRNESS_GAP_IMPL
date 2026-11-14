"""Place search and reverse geocoding for the Rider tab.

Results come from two sources, in this order:

1. the city's own places and zone names (always available, even offline);
2. OpenStreetMap through Photon (https://photon.komoot.io, no key): first a
   search inside the city's bounding box, then, if that finds little, a wider
   search biased to the city centre. A place outside the service area is
   returned with ``in_area: false`` so the app can say "outside FairFare's
   area" instead of "not found".

Photon's public server asks for reasonable use: queries are cached, short
queries never leave the server, calls are spaced out and carry a User-Agent.
"""
from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

from .engine import geometry as geo

PHOTON = "https://photon.komoot.io"
USER_AGENT = "FairFare/0.1 (ride-hailing fairness demo; M.Tech thesis)"
RESULT_KEYS = {"name", "label", "lat", "lon", "kind", "source", "node_id", "zone", "in_area",
               "outside_km", "can_pickup", "can_dropoff"}
MIN_QUERY = 2              # shorter queries are answered from local places only
DUP_KM = 0.15              # same name this close to a local place is a duplicate


@dataclass
class CitySearch:
    """What search needs to know about one city."""

    id: str
    bbox: tuple                 # (lon_min, lat_min, lon_max, lat_max)
    center: tuple               # (lat, lon)
    zones: geo.ZoneIndex
    places: list
    node_names: list
    node_lat: list
    node_lon: list

    @property
    def n_nodes(self) -> int:
        return len(self.node_names)

    @classmethod
    def from_bundle(cls, bundle) -> "CitySearch":
        m = bundle.meta
        return cls(id=bundle.id, bbox=tuple(float(x) for x in m["bbox"]),
                   center=tuple(float(x) for x in m["center"]),
                   zones=geo.ZoneIndex(bundle.zones), places=list(bundle.places),
                   node_names=[str(x) for x in bundle.nodes.name],
                   node_lat=[float(x) for x in bundle.nodes.lat],
                   node_lon=[float(x) for x in bundle.nodes.lon])

    def locate(self, lat: float, lon: float) -> tuple[int | None, str | None, float]:
        """(zone id, zone name, km outside the service area) for a point.

        Uses the engine's rule (``geometry.ZoneIndex.locate``), so search and the
        live engine agree on what can be a pickup or a drop-off.
        """
        z, out = self.zones.locate(lat, lon)
        if out > 0:
            return None, None, float(out)
        return int(z), self.node_names[z], 0.0


def _result(city: CitySearch, name, lat, lon, kind, source, label="") -> dict:
    z, zname, out = city.locate(float(lat), float(lon))
    return {"name": str(name), "label": str(label or (zname or "")), "lat": round(float(lat), 6),
            "lon": round(float(lon), 6), "kind": kind, "source": source, "node_id": z,
            "zone": zname, "in_area": out == 0, "outside_km": round(out, 1),
            "can_pickup": out == 0, "can_dropoff": out <= geo.MAX_DROPOFF_OUT_KM}


def _match_rank(name: str, q: str) -> int | None:
    n = name.lower()
    if n.startswith(q):
        return 0
    if any(w.startswith(q) for w in n.replace(",", " ").split()):
        return 1
    if q in n:
        return 2
    return None


_KINDS = [
    ("aeroway", None, "airport"),
    ("railway", "station", "station"), ("railway", "halt", "station"),
    ("public_transport", "station", "station"), ("amenity", "bus_station", "station"),
    ("building", "train_station", "station"),
    ("amenity", "university", "university"), ("amenity", "college", "university"),
    ("building", "university", "university"),
    ("amenity", "hospital", "hospital"), ("amenity", "clinic", "hospital"),
    ("healthcare", None, "hospital"),
    ("leisure", "stadium", "stadium"), ("building", "stadium", "stadium"),
    ("leisure", "park", "park"), ("leisure", "garden", "park"), ("landuse", "park", "park"),
    ("shop", None, "shopping"), ("amenity", "marketplace", "shopping"),
    ("building", "retail", "shopping"),
    ("tourism", None, "landmark"), ("historic", None, "landmark"),
    ("office", None, "business"), ("building", "office", "business"),
    ("landuse", "commercial", "business"),
    ("place", None, "area"),
]


def osm_kind(key: str | None, value: str | None) -> str:
    for k, v, kind in _KINDS:
        if key == k and (v is None or value == v):
            return kind
    return "place"


def _label(p: dict, name: str) -> str:
    street = " ".join(x for x in (p.get("housenumber"), p.get("street")) if x)
    parts = []
    for x in (street, p.get("locality") or p.get("district"), p.get("city"),
              p.get("state") if not p.get("city") else None):
        if x and x != name and x not in parts:
            parts.append(x)
    return ", ".join(parts)


def _default_fetch(url, params, headers, timeout):
    import httpx

    r = httpx.get(url, params=params, headers=headers, timeout=timeout)
    r.raise_for_status()
    return r.json()


class Geocoder:
    """Search and reverse geocoding with a shared cache (one per server)."""

    def __init__(self, fetch=None, base: str = PHOTON, timeout: float = 6.0,
                 ttl_s: float = 86400.0, max_entries: int = 1024,
                 min_interval_s: float = 0.2):
        self.fetch = fetch or _default_fetch
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.ttl_s = ttl_s
        self.max_entries = max_entries
        self.min_interval_s = min_interval_s
        self._cache: OrderedDict = OrderedDict()
        self._lock = threading.Lock()
        self._last_call = 0.0

    # -- plumbing -------------------------------------------------------
    def _get(self, path: str, params: dict) -> dict:
        with self._lock:
            wait = self._last_call + self.min_interval_s - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.monotonic()
        return self.fetch(self.base + path, params, {"User-Agent": USER_AGENT,
                                                     "Accept": "application/json"},
                          self.timeout)

    def _cached(self, key):
        hit = self._cache.get(key)
        if hit is None:
            return None
        at, value = hit
        if time.monotonic() - at > self.ttl_s:
            self._cache.pop(key, None)
            return None
        self._cache.move_to_end(key)
        return value

    def _store(self, key, value) -> None:
        self._cache[key] = (time.monotonic(), value)
        self._cache.move_to_end(key)
        while len(self._cache) > self.max_entries:
            self._cache.popitem(last=False)

    # -- local ----------------------------------------------------------
    def _local(self, city: CitySearch, q: str, limit: int) -> list:
        if not q:
            return [_result(city, p["name"], p["lat"], p["lon"], p["kind"], "place")
                    for p in city.places[:limit]]
        ranked = []
        for i, p in enumerate(city.places):
            r = _match_rank(p["name"], q)
            if r is not None:
                ranked.append((r, 0, i, _result(city, p["name"], p["lat"], p["lon"],
                                                 p["kind"], "place")))
        taken = {p["name"].lower() for p in city.places}
        for z, name in enumerate(city.node_names):
            r = _match_rank(name, q)
            if r is not None and name.lower() not in taken:
                ranked.append((r, 1, z, _result(city, name, city.node_lat[z], city.node_lon[z],
                                                 "area", "zone")))
        ranked.sort(key=lambda t: t[:3])
        return [t[3] for t in ranked[:limit]]

    def _features(self, city: CitySearch, data: dict) -> list:
        out = []
        for f in (data or {}).get("features", []):
            p = f.get("properties") or {}
            coords = (f.get("geometry") or {}).get("coordinates") or []
            name = p.get("name") or " ".join(
                x for x in (p.get("housenumber"), p.get("street")) if x)
            if not name or len(coords) < 2:
                continue
            lon, lat = float(coords[0]), float(coords[1])
            out.append(_result(city, name, lat, lon, osm_kind(p.get("osm_key"), p.get("osm_value")),
                               "osm", _label(p, name)))
        return out

    # -- public ---------------------------------------------------------
    def search(self, city: CitySearch, q: str, limit: int = 8) -> dict:
        query = str(q or "")
        norm = " ".join(query.lower().split())
        limit = max(1, min(int(limit), 20))
        key = ("search", city.id, norm, limit)
        hit = self._cached(key)
        if hit is not None:
            return hit
        local = self._local(city, norm, limit if not norm else min(limit, 5))
        online = True
        osm: list = []
        if len(norm) >= MIN_QUERY:
            # Two searches at once: inside the city's box (streets, shops, stops) and
            # a wide one biased to the city centre (boroughs, suburbs, airports), so
            # a place that exists always shows, with where it can be used.
            from concurrent.futures import ThreadPoolExecutor

            x0, y0, x1, y1 = city.bbox
            base = {"q": " ".join(query.split()), "limit": limit, "lang": "en"}
            lat, lon = city.center
            with ThreadPoolExecutor(max_workers=2) as ex:
                jobs = [ex.submit(self._get, "/api/", {**base, "bbox": f"{x0},{y0},{x1},{y1}"}),
                        ex.submit(self._get, "/api/", {**base, "lat": lat, "lon": lon})]
                answered = 0
                for job in jobs:
                    try:
                        osm += self._features(city, job.result())
                        answered += 1
                    except Exception:                  # offline, throttled, bad reply
                        pass
            online = answered > 0
        results = list(local)
        for r in osm:
            dup = any(r["name"].lower() == x["name"].lower()
                      and geo.distance_km((r["lat"], r["lon"]), (x["lat"], x["lon"])) < DUP_KM
                      for x in results)
            same_local = any(r["name"].lower() == p["name"].lower() for p in city.places)
            if not dup and not same_local:
                results.append(r)

        def rank(item):
            k, r = item
            n = r["name"].lower()
            match = 0 if n == norm else (1 if n.startswith(norm) else 2)
            return (match, 0 if r["in_area"] else (1 if r["can_dropoff"] else 2), k)

        results = [r for _, r in sorted(enumerate(results), key=rank)]
        results = results[: limit + len(local)]
        out = {"query": query, "city": city.id, "results": results, "online": online}
        if online and len(norm) >= MIN_QUERY:
            self._store(key, out)
        elif not norm:
            self._store(key, out)
        return out

    def reverse(self, city: CitySearch, lat: float, lon: float) -> dict:
        lat, lon = float(lat), float(lon)
        if not (math.isfinite(lat) and math.isfinite(lon)):
            raise ValueError("lat and lon must be numbers")
        key = ("reverse", city.id, round(lat, 4), round(lon, 4))
        hit = self._cached(key)
        if hit is not None:
            return hit
        try:
            feats = self._features(city, self._get("/reverse", {"lat": lat, "lon": lon,
                                                                "limit": 1, "lang": "en"}))
        except Exception:
            feats = []
        if feats:
            f = feats[0]
            out = _result(city, f["name"], lat, lon, f["kind"], "osm", f["label"])
            self._store(key, out)
            return out
        # offline: the nearest city place (if close), else the zone name
        best = min(city.places, key=lambda p: geo.distance_km((lat, lon), (p["lat"], p["lon"])),
                   default=None)
        if best is not None and geo.distance_km((lat, lon), (best["lat"], best["lon"])) < 0.3:
            return _result(city, best["name"], lat, lon, best["kind"], "place")
        z, zname, _ = city.locate(lat, lon)
        name = zname or city.node_names[city.zones.nearest_centroid(lat, lon)]
        return _result(city, f"Near {name}", lat, lon, "area", "zone")
