"""Engine - geometry: zones, random points in zones, L-shaped street paths."""
from __future__ import annotations

import math

import numpy as np
import pytest

from fairfare.engine import geometry as G

SQUARE = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0], [0.0, 0.0]]          # [lon, lat]
HOLE = [[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.6], [0.4, 0.4]]
U_SHAPE = [[0, 0], [3, 0], [3, 3], [2, 3], [2, 1], [1, 1], [1, 3], [0, 3], [0, 0]]


def _feature(node_id, name, geometry):
    return {"type": "Feature", "properties": {"node_id": node_id, "name": name},
            "geometry": geometry}


def test_point_in_polygon_with_holes_and_concave_rings():
    poly = {"type": "Polygon", "coordinates": [SQUARE, HOLE]}
    assert G.point_in_geometry(0.2, 0.2, poly)            # (lat, lon)
    assert not G.point_in_geometry(0.5, 0.5, poly)        # inside the hole
    assert not G.point_in_geometry(1.5, 0.5, poly)
    assert not G.point_in_geometry(0.5, -0.1, poly)
    u = {"type": "Polygon", "coordinates": [U_SHAPE]}
    assert G.point_in_geometry(2.0, 0.5, u)               # left arm
    assert G.point_in_geometry(2.0, 2.5, u)               # right arm
    assert not G.point_in_geometry(2.0, 1.5, u)           # the notch, inside the bbox


def test_point_in_multipolygon():
    far = [[[5.0, 5.0], [6.0, 5.0], [6.0, 6.0], [5.0, 6.0], [5.0, 5.0]]]
    multi = {"type": "MultiPolygon", "coordinates": [[SQUARE, HOLE], far]}
    assert G.point_in_geometry(0.1, 0.1, multi)
    assert G.point_in_geometry(5.5, 5.5, multi)
    assert not G.point_in_geometry(0.5, 0.5, multi)
    assert not G.point_in_geometry(3.0, 3.0, multi)


def test_zone_lookup_on_the_tiny_city(tiny_bundle):
    zi = G.ZoneIndex(tiny_bundle.zones)
    assert zi.n == tiny_bundle.n_nodes
    assert zi.names[0] == tiny_bundle.node_name(0)
    for row in tiny_bundle.nodes.itertuples():
        assert zi.zone_of(row.lat, row.lon) == row.node_id
        clat, clon = zi.centroid(row.node_id)
        assert clat == pytest.approx(row.lat, abs=1e-6)
        assert clon == pytest.approx(row.lon, abs=1e-6)
    # outside every zone: nearest centroid
    n0 = tiny_bundle.nodes.iloc[0]
    assert zi.zone_of(n0.lat - 0.5, n0.lon - 0.5) == 0
    last = tiny_bundle.nodes.iloc[-1]
    assert zi.zone_of(last.lat + 0.3, last.lon + 0.3) == int(last.node_id)


def test_zone_index_uses_node_id_not_feature_order():
    a = _feature(1, "B", {"type": "Polygon", "coordinates": [SQUARE]})
    far = [[[5.0, 5.0], [6.0, 5.0], [6.0, 6.0], [5.0, 6.0], [5.0, 5.0]]]
    b = _feature(0, "A", {"type": "Polygon", "coordinates": far})
    zi = G.ZoneIndex({"type": "FeatureCollection", "features": [a, b]})
    assert zi.names == ["A", "B"]
    assert zi.zone_of(0.5, 0.5) == 1 and zi.zone_of(5.5, 5.5) == 0


def test_random_points_are_deterministic_and_inside(tiny_bundle):
    zi = G.ZoneIndex(tiny_bundle.zones)
    for z in range(zi.n):
        pts = [zi.random_point(z, seed=(7, k)) for k in range(30)]
        assert all(zi.zone_of(lat, lon) == z for lat, lon in pts)
        assert all(zi.contains(z, lat, lon) for lat, lon in pts)
        assert len({p for p in pts}) == 30                     # all different
        assert zi.random_point(z, seed=(7, 3)) == pts[3]       # same seed, same point
    u = G.ZoneIndex({"type": "FeatureCollection", "features": [
        _feature(0, "U", {"type": "Polygon", "coordinates": [U_SHAPE]})]})
    for k in range(50):
        lat, lon = u.random_point(0, seed=k)
        assert G.point_in_geometry(lat, lon, {"type": "Polygon", "coordinates": [U_SHAPE]})


def test_random_point_falls_back_to_the_centroid():
    flat = [[0.0, 0.0], [1.0, 0.0], [2.0, 0.0], [0.0, 0.0]]          # zero area
    zi = G.ZoneIndex({"type": "FeatureCollection", "features": [
        _feature(0, "Flat", {"type": "Polygon", "coordinates": [flat]})]})
    assert zi.random_point(0, seed=1) == zi.centroid(0)


def _km(a, b):
    return G.distance_km(a, b)


def test_l_path_on_an_unrotated_grid():
    a, b = (40.70, -74.00), (40.72, -73.97)
    path = G.l_path(a, b, rotation_deg=0.0)
    assert len(path.points) == 3
    (lat0, lon0), (lat1, lon1), (lat2, lon2) = path.points
    assert (lat0, lon0) == a and (lat2, lon2) == b
    # the corner shares one coordinate with each end
    assert (lat1 == pytest.approx(lat0) and lon1 == pytest.approx(lon2)) or \
           (lon1 == pytest.approx(lon0) and lat1 == pytest.approx(lat2))
    ns = abs(b[0] - a[0]) * G.KM_PER_DEG_LAT
    ew = abs(b[1] - a[1]) * G.km_per_deg_lon((a[0] + b[0]) / 2)
    assert path.length_km == pytest.approx(ns + ew, rel=1e-6)
    assert path.length_km > _km(a, b)
    lat, lon, brg = path.position(0.0)
    assert (lat, lon) == pytest.approx(a)
    lat, lon, brg = path.position(1.0)
    assert (lat, lon) == pytest.approx(b)
    for f in (0.1, 0.4, 0.6, 0.9):
        assert path.position(f)[2] % 90 == pytest.approx(0.0, abs=1e-6) or \
               path.position(f)[2] % 90 == pytest.approx(90.0, abs=1e-6)
    # distance travelled is proportional to the fraction
    lat, lon, _ = path.position(0.25)
    first_leg = path.cum_km[1]
    if 0.25 * path.length_km <= first_leg:
        assert _km(a, (lat, lon)) == pytest.approx(0.25 * path.length_km, rel=1e-3)
    assert path.position(-1.0)[:2] == pytest.approx(a)
    assert path.position(2.0)[:2] == pytest.approx(b)


def test_l_path_follows_a_rotated_grid():
    a, b = (40.75, -73.99), (40.78, -73.95)
    path = G.l_path(a, b, rotation_deg=29.0)
    assert len(path.points) == 3
    b1 = G.bearing_deg(path.points[0], path.points[1])
    b2 = G.bearing_deg(path.points[1], path.points[2])
    for brg in (b1, b2):
        r = (brg - 29.0) % 90.0
        assert min(r, 90.0 - r) == pytest.approx(0.0, abs=0.05)
    turn = (b2 - b1) % 180.0
    assert turn == pytest.approx(90.0, abs=0.05)                  # perpendicular legs
    legs = _km(path.points[0], path.points[1]) + _km(path.points[1], path.points[2])
    assert path.length_km == pytest.approx(legs, rel=1e-3)
    assert path.position(0.01)[2] == pytest.approx(b1, abs=1e-6)
    assert path.position(0.99)[2] == pytest.approx(b2, abs=1e-6)
    coords = path.coords()
    assert coords[0] == [round(a[1], 5), round(a[0], 5)]          # GeoJSON order
    assert coords[-1] == [round(b[1], 5), round(b[0], 5)]


def test_close_points_give_a_straight_line():
    a = (40.75, -73.99)
    b = (40.75 + 0.0001, -73.99 + 0.0001)                          # about 14 m
    path = G.l_path(a, b, rotation_deg=29.0)
    assert len(path.points) == 2
    assert path.length_km == pytest.approx(_km(a, b), rel=1e-6)
    assert path.position(0.5)[2] == pytest.approx(G.bearing_deg(a, b), abs=1e-6)
    same = G.l_path(a, a)
    assert same.length_km == 0.0
    assert same.position(0.5)[:2] == pytest.approx(a)


def test_bearing_and_distance_helpers():
    a = (10.0, 20.0)
    assert G.bearing_deg(a, (10.1, 20.0)) == pytest.approx(0.0, abs=1e-9)
    assert G.bearing_deg(a, (10.0, 20.1)) == pytest.approx(90.0, abs=1e-9)
    assert G.bearing_deg(a, (9.9, 20.0)) == pytest.approx(180.0, abs=1e-9)
    assert G.bearing_deg(a, (10.0, 19.9)) == pytest.approx(270.0, abs=1e-9)
    assert G.distance_km(a, (10.1, 20.0)) == pytest.approx(11.0574, rel=1e-3)
    assert G.distance_km(a, (10.0, 20.1)) == pytest.approx(
        11.132 * math.cos(math.radians(10.0)), rel=1e-3)
    assert np.isfinite(G.distance_km(a, a)) and G.distance_km(a, a) == 0.0
