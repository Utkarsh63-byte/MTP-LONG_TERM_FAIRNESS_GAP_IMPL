"""Map geometry for the live engine (CONTRACTS 6.3).

* zone lookup: which zone polygon holds a point (ray casting, Polygon and
  MultiPolygon with holes), else the nearest zone centroid;
* deterministic random points inside a zone (seeded rejection sampling);
* L-shaped paths in the city's street-grid frame (``meta.grid_rotation_deg``),
  with position and bearing at any fraction of the path.

Coordinates are ``(lat, lon)`` tuples in this module's API; GeoJSON rings are
``[lon, lat]`` as the format requires. Distances use a local equirectangular
projection, which is accurate to well under 1% at city scale.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

KM_PER_DEG_LAT = 110.574
_SMALL_RING = 64            # rings up to this size are tested in plain Python

# Service area (shared by the live engine and place search)
SNAP_KM = 1.5               # this close to a zone centre counts as inside the area
MAX_DROPOFF_OUT_KM = 30.0   # drop-offs may lie up to this far beyond the area
ROAD_FACTOR = 1.3           # road km per straight-line km beyond the area


def km_per_deg_lon(lat: float) -> float:
    return 111.320 * math.cos(math.radians(lat))


def distance_km(a, b) -> float:
    """Straight-line distance between two (lat, lon) points."""
    dy = (b[0] - a[0]) * KM_PER_DEG_LAT
    dx = (b[1] - a[1]) * km_per_deg_lon((a[0] + b[0]) / 2.0)
    return math.hypot(dx, dy)


def bearing_deg(a, b) -> float:
    """Compass bearing from a to b: 0 north, 90 east (local projection)."""
    dy = (b[0] - a[0]) * KM_PER_DEG_LAT
    dx = (b[1] - a[1]) * km_per_deg_lon((a[0] + b[0]) / 2.0)
    if dx == 0.0 and dy == 0.0:
        return 0.0
    return math.degrees(math.atan2(dx, dy)) % 360.0


# --------------------------------------------------------------------------
# point in polygon
# --------------------------------------------------------------------------
def _in_ring_py(lon: float, lat: float, ring) -> bool:
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat):
            if lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
                inside = not inside
        j = i
    return inside


def _in_ring_np(lon: float, lat: float, ring: np.ndarray) -> bool:
    x, y = ring[:, 0], ring[:, 1]
    xj, yj = np.roll(x, 1), np.roll(y, 1)
    cross = (y > lat) != (yj > lat)
    if not cross.any():
        return False
    xi, yi, xj, yj = x[cross], y[cross], xj[cross], yj[cross]
    x_int = (xj - xi) * (lat - yi) / (yj - yi) + xi
    return bool(np.count_nonzero(lon < x_int) % 2)


def point_in_ring(lon: float, lat: float, ring) -> bool:
    """Even-odd ray casting on one ring of [lon, lat] vertices."""
    if isinstance(ring, np.ndarray) and len(ring) > _SMALL_RING:
        return _in_ring_np(lon, lat, ring)
    return _in_ring_py(lon, lat, ring)


def point_in_polygon(lat: float, lon: float, rings) -> bool:
    """Inside the outer ring and outside every hole."""
    if not rings or not point_in_ring(lon, lat, rings[0]):
        return False
    return not any(point_in_ring(lon, lat, h) for h in rings[1:])


def point_in_geometry(lat: float, lon: float, geometry: dict) -> bool:
    """GeoJSON Polygon or MultiPolygon."""
    kind = geometry.get("type")
    if kind == "Polygon":
        return point_in_polygon(lat, lon, geometry["coordinates"])
    if kind == "MultiPolygon":
        return any(point_in_polygon(lat, lon, poly) for poly in geometry["coordinates"])
    raise ValueError(f"unsupported geometry type {kind!r}")


def _ring_area_centroid(r: np.ndarray) -> tuple[float, float, float]:
    """|area| and centroid (lon, lat) of one ring by the shoelace formula."""
    x, y = r[:, 0], r[:, 1]
    x1, y1 = np.roll(x, -1), np.roll(y, -1)
    cross = x * y1 - x1 * y
    a = float(cross.sum()) / 2.0
    if abs(a) < 1e-15:
        return 0.0, float(x.mean()), float(y.mean())
    cx = float(((x + x1) * cross).sum()) / (6.0 * a)
    cy = float(((y + y1) * cross).sum()) / (6.0 * a)
    return abs(a), cx, cy


# --------------------------------------------------------------------------
# zones
# --------------------------------------------------------------------------
class ZoneIndex:
    """Zone polygons of a city bundle, indexed by ``properties.node_id``."""

    def __init__(self, zones: dict, centroids=None):
        feats = zones.get("features", [])
        ids = [int(f["properties"]["node_id"]) for f in feats]
        self.n = (max(ids) + 1) if ids else 0
        self.names = [str(z) for z in range(self.n)]
        self._polys: list[list[list]] = [[] for _ in range(self.n)]
        bbox = np.zeros((self.n, 4))
        clat = np.zeros(self.n)
        clon = np.zeros(self.n)
        for f, z in zip(feats, ids):
            self.names[z] = str(f["properties"].get("name", z))
            g = f["geometry"]
            polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
            rings_of = []
            for poly in polys:
                rings = [np.asarray(r, float)[:, :2] for r in poly]
                rings_of.append([r if len(r) > _SMALL_RING else r.tolist() for r in rings])
            self._polys[z] = rings_of
            allv = np.vstack([np.asarray(r, float) for poly in rings_of for r in poly])
            bbox[z] = [allv[:, 0].min(), allv[:, 1].min(), allv[:, 0].max(), allv[:, 1].max()]
            clon[z], clat[z] = self._centroid_of(rings_of, allv)
        if centroids is not None:
            c = np.asarray(centroids, float)
            clat, clon = c[:, 0].copy(), c[:, 1].copy()
        self._bbox = bbox
        self._clat, self._clon = clat, clon
        lat0 = float(clat.mean()) if self.n else 0.0
        self._kx = km_per_deg_lon(lat0)

    @staticmethod
    def _centroid_of(rings_of, allv) -> tuple[float, float]:
        tot, sx, sy = 0.0, 0.0, 0.0
        for poly in rings_of:
            a0, cx0, cy0 = _ring_area_centroid(np.asarray(poly[0], float))
            a, mx, my = a0, a0 * cx0, a0 * cy0
            for h in poly[1:]:
                ah, cxh, cyh = _ring_area_centroid(np.asarray(h, float))
                a -= ah
                mx -= ah * cxh
                my -= ah * cyh
            if a > 1e-15:
                tot += a
                sx += mx
                sy += my
        if tot > 1e-15:
            return sx / tot, sy / tot
        return float(allv[:, 0].mean()), float(allv[:, 1].mean())

    # ------------------------------------------------------------------
    def centroid(self, z: int) -> tuple[float, float]:
        return float(self._clat[z]), float(self._clon[z])

    def bbox(self, z: int) -> tuple[float, float, float, float]:
        """(min_lon, min_lat, max_lon, max_lat)."""
        return tuple(float(v) for v in self._bbox[z])

    def contains(self, z: int, lat: float, lon: float) -> bool:
        x0, y0, x1, y1 = self._bbox[z]
        if not (x0 <= lon <= x1 and y0 <= lat <= y1):
            return False
        return any(point_in_polygon(lat, lon, poly) for poly in self._polys[z])

    def nearest_centroid(self, lat: float, lon: float) -> int:
        dx = (self._clon - lon) * self._kx
        dy = (self._clat - lat) * KM_PER_DEG_LAT
        return int(np.argmin(dx * dx + dy * dy))

    def locate(self, lat: float, lon: float) -> tuple[int, float]:
        """(zone, km outside the service area); 0 km when the point is served.

        A point is served when it lies in a zone polygon or within `SNAP_KM` of a
        zone centre (gaps between zones, river banks). Otherwise the distance is
        the straight line to the nearest zone centre.
        """
        z = self.zone_of(lat, lon)
        if self.contains(z, lat, lon):
            return z, 0.0
        far = distance_km((lat, lon), self.centroid(z))
        return z, (0.0 if far <= SNAP_KM else far)

    def zone_of(self, lat: float, lon: float) -> int:
        """The zone whose polygon holds the point, else the nearest centroid."""
        b = self._bbox
        cand = np.flatnonzero((b[:, 0] <= lon) & (lon <= b[:, 2])
                              & (b[:, 1] <= lat) & (lat <= b[:, 3]))
        for z in cand:
            if any(point_in_polygon(lat, lon, poly) for poly in self._polys[int(z)]):
                return int(z)
        return self.nearest_centroid(lat, lon)

    def random_point(self, z: int, seed=0, max_tries: int = 64) -> tuple[float, float]:
        """A deterministic random point inside zone z (centroid if none is found)."""
        rng = np.random.default_rng(seed)
        x0, y0, x1, y1 = self._bbox[z]
        for _ in range(max_tries):
            lon = x0 + (x1 - x0) * rng.random()
            lat = y0 + (y1 - y0) * rng.random()
            if self.contains(z, lat, lon):
                return float(lat), float(lon)
        return self.centroid(z)


# --------------------------------------------------------------------------
# paths
# --------------------------------------------------------------------------
@dataclass
class Path:
    """A polyline of (lat, lon) points with cumulative lengths in km."""

    points: list
    cum_km: list
    bearings: list = field(default_factory=list)

    @staticmethod
    def through(points, length_km: float | None = None) -> "Path":
        pts = [(float(a), float(b)) for a, b in points]
        cum = [0.0]
        for p, q in zip(pts[:-1], pts[1:]):
            cum.append(cum[-1] + distance_km(p, q))
        if length_km is not None and len(pts) == 2:
            cum[-1] = float(length_km)
        brg = [bearing_deg(p, q) for p, q in zip(pts[:-1], pts[1:])]
        return Path(points=pts, cum_km=cum, bearings=brg)

    @property
    def length_km(self) -> float:
        return self.cum_km[-1]

    @property
    def start(self):
        return self.points[0]

    @property
    def end(self):
        return self.points[-1]

    def position(self, frac: float) -> tuple[float, float, float]:
        """(lat, lon, bearing) after `frac` of the path (clipped to 0..1)."""
        f = 0.0 if frac != frac else min(max(float(frac), 0.0), 1.0)
        pts = self.points
        if len(pts) == 1 or self.length_km <= 0.0:
            return pts[0][0], pts[0][1], (self.bearings[0] if self.bearings else 0.0)
        s = f * self.length_km
        last = len(pts) - 1
        for i in range(1, len(pts)):
            if s <= self.cum_km[i] or i == last:
                seg = self.cum_km[i] - self.cum_km[i - 1]
                g = (s - self.cum_km[i - 1]) / seg if seg > 0 else 1.0
                g = min(max(g, 0.0), 1.0)
                (a0, b0), (a1, b1) = pts[i - 1], pts[i]
                return a0 + g * (a1 - a0), b0 + g * (b1 - b0), self.bearings[i - 1]
        return pts[-1][0], pts[-1][1], self.bearings[-1]

    def coords(self, ndigits: int = 5) -> list:
        """GeoJSON-order [[lon, lat], ...], rounded."""
        return [[round(lon, ndigits), round(lat, ndigits)] for lat, lon in self.points]


def l_path(a, b, rotation_deg: float = 0.0, min_km: float = 0.05) -> Path:
    """Two legs along the street grid rotated `rotation_deg` east of north.

    The longer leg comes first. Points closer than `min_km` (or already on one
    grid axis) are joined by a straight line.
    """
    a = (float(a[0]), float(a[1]))
    b = (float(b[0]), float(b[1]))
    straight = distance_km(a, b)
    if straight < min_km:
        return Path.through([a, b], length_km=straight)
    kx = km_per_deg_lon((a[0] + b[0]) / 2.0)
    ky = KM_PER_DEG_LAT
    dx = (b[1] - a[1]) * kx                 # east, km
    dy = (b[0] - a[0]) * ky                 # north, km
    th = math.radians(rotation_deg)
    ux, uy = math.sin(th), math.cos(th)     # along the avenues
    wx, wy = math.cos(th), -math.sin(th)    # along the cross streets
    du = dx * ux + dy * uy
    dw = dx * wx + dy * wy
    if min(abs(du), abs(dw)) < 1e-3:        # already on one axis (1 m)
        return Path.through([a, b], length_km=straight)
    if abs(du) >= abs(dw):
        ex, ey = du * ux, du * uy
    else:
        ex, ey = dw * wx, dw * wy
    corner = (a[0] + ey / ky, a[1] + ex / kx)
    path = Path.through([a, corner, b])
    # leg lengths in the grid frame (exact L1), so speed along the path is uniform
    first = abs(du) if abs(du) >= abs(dw) else abs(dw)
    path.cum_km = [0.0, first, abs(du) + abs(dw)]
    return path
