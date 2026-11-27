"""Place search for the Rider tab: city places first, then OpenStreetMap (Photon)."""
from __future__ import annotations

import os

import pytest

from fairfare import geocode as G


def _feature(name, lat, lon, **props):
    p = {"name": name, "osm_key": "amenity", "osm_value": "cafe", "city": "Tiny Town"}
    p.update(props)
    return {"type": "Feature", "properties": p,
            "geometry": {"type": "Point", "coordinates": [lon, lat]}}


class FakePhoton:
    """Records calls; answers search and reverse from canned features."""

    def __init__(self, features=(), reverse=(), fail=False):
        self.features = list(features)
        self.rev = list(reverse)
        self.fail = fail
        self.calls = []

    def __call__(self, url, params, headers, timeout):
        self.calls.append((url, dict(params), dict(headers)))
        if self.fail:
            raise OSError("network down")
        if url.endswith("/reverse"):
            return {"type": "FeatureCollection", "features": self.rev}
        feats = self.features if "bbox" in params else [
            f for f in self.features if f["properties"].get("outside")]
        return {"type": "FeatureCollection", "features": feats[: int(params.get("limit", 8))]}


@pytest.fixture
def city(tiny_bundle):
    return G.CitySearch.from_bundle(tiny_bundle)


def _inside(city):
    lat, lon = city.node_lat[0], city.node_lon[0]
    return float(lat) + 0.001, float(lon) + 0.001


def test_local_places_and_zones_come_first(city):
    geo = G.Geocoder(fetch=FakePhoton())
    out = geo.search(city, "Central", limit=5)
    assert out["query"] == "Central" and out["city"] == "tiny"
    names = [r["name"] for r in out["results"]]
    assert names[0].startswith("Central")
    assert all(r["source"] in ("place", "zone") for r in out["results"])
    for r in out["results"]:
        assert set(r) == G.RESULT_KEYS and r["in_area"] is True
        assert 0 <= r["node_id"] < city.n_nodes and r["zone"]


def test_osm_results_are_parsed_deduplicated_and_tagged(city):
    lat, lon = _inside(city)
    fake = FakePhoton([
        _feature("Central Landmark", lat, lon, osm_key="tourism", osm_value="attraction"),
        _feature("Blue Door Cafe", lat, lon, street="Main St", housenumber="12",
                 district="Old Quarter"),
        _feature("City Hospital", lat, lon, osm_key="amenity", osm_value="hospital"),
    ])
    geo = G.Geocoder(fetch=fake)
    out = geo.search(city, "ce", limit=8)
    osm = [r for r in out["results"] if r["source"] == "osm"]
    names = [r["name"] for r in osm]
    assert "Central Landmark" not in names                 # same name as a city place
    cafe = next(r for r in osm if r["name"] == "Blue Door Cafe")
    assert cafe["lat"] == pytest.approx(lat) and cafe["lon"] == pytest.approx(lon)
    assert "Old Quarter" in cafe["label"] and cafe["in_area"] is True
    assert next(r for r in osm if r["name"] == "City Hospital")["kind"] == "hospital"
    assert out["online"] is True


def test_photon_is_asked_politely_inside_the_city_box(city):
    fake = FakePhoton([_feature("Blue Door Cafe", *_inside(city))])
    G.Geocoder(fetch=fake).search(city, "blue door", limit=4)
    url, params, headers = next(c for c in fake.calls if "bbox" in c[1])
    assert url == G.PHOTON + "/api/"
    x0, y0, x1, y1 = city.bbox
    assert params["bbox"] == f"{x0},{y0},{x1},{y1}"
    assert params["q"] == "blue door" and params["lang"] == "en"
    assert "FairFare" in headers["User-Agent"]


def test_places_outside_the_service_area_are_flagged_not_hidden(city):
    far = _feature("Faraway Airport", 50.0, 8.0, osm_key="aeroway", osm_value="aerodrome",
                   outside=True)
    geo = G.Geocoder(fetch=FakePhoton([far]))
    out = geo.search(city, "faraway", limit=6)
    hit = next(r for r in out["results"] if r["name"] == "Faraway Airport")
    assert hit["in_area"] is False and hit["kind"] == "airport"
    assert hit["node_id"] is None and hit["zone"] is None


def test_results_are_cached(city):
    fake = FakePhoton([_feature("Blue Door Cafe", *_inside(city))])
    geo = G.Geocoder(fetch=fake)
    a = geo.search(city, "Blue door", limit=4)
    n = len(fake.calls)
    b = geo.search(city, "  blue DOOR ", limit=4)
    assert len(fake.calls) == n and a["results"] == b["results"]


def test_network_failure_falls_back_to_local_places(city):
    geo = G.Geocoder(fetch=FakePhoton(fail=True))
    out = geo.search(city, "Market", limit=5)
    assert out["online"] is False and out["results"]
    assert all(r["source"] in ("place", "zone") for r in out["results"])


def test_short_queries_suggest_places_without_the_network(city):
    fake = FakePhoton()
    out = G.Geocoder(fetch=fake).search(city, "", limit=4)
    assert len(out["results"]) == 4 and not fake.calls
    assert all(r["source"] == "place" for r in out["results"])


def test_reverse_names_a_tapped_point(city):
    lat, lon = _inside(city)
    fake = FakePhoton(reverse=[_feature("Blue Door Cafe", lat, lon, street="Main St")])
    out = G.Geocoder(fetch=fake).reverse(city, lat, lon)
    assert out["name"] == "Blue Door Cafe" and out["in_area"] is True
    assert out["lat"] == pytest.approx(lat) and out["source"] == "osm"
    assert set(out) == G.RESULT_KEYS


def test_reverse_without_network_uses_the_nearest_place_or_zone(city):
    lat, lon = _inside(city)
    out = G.Geocoder(fetch=FakePhoton(fail=True)).reverse(city, lat, lon)
    assert out["source"] in ("place", "zone") and out["name"]
    assert out["lat"] == pytest.approx(lat) and out["lon"] == pytest.approx(lon)
    assert out["node_id"] == 0


@pytest.mark.network
@pytest.mark.skipif(os.environ.get("FAIRFARE_NETWORK") != "1",
                    reason="set FAIRFARE_NETWORK=1 to call photon.komoot.io")
def test_photon_finds_a_real_place_in_new_york():
    from fairfare.bundle import load_bundle

    city = G.CitySearch.from_bundle(load_bundle("nyc"))
    out = G.Geocoder().search(city, "Empire State Building", limit=5)
    hit = next(r for r in out["results"] if "Empire State" in r["name"])
    assert hit["in_area"] is True and abs(hit["lat"] - 40.748) < 0.01


# ---------------------------------------------------------------- user test 2
class TwoBoxPhoton(FakePhoton):
    """Box search answers with in-city places; the wide search with everything."""

    def __init__(self, box, wide):
        super().__init__()
        self.box, self.wide = list(box), list(wide)

    def __call__(self, url, params, headers, timeout):
        self.calls.append((url, dict(params), dict(headers)))
        feats = self.box if "bbox" in params else self.wide
        return {"type": "FeatureCollection", "features": feats[: int(params.get("limit", 8))]}


def test_the_wide_search_always_runs_and_exact_names_come_first(city):
    lat, lon = _inside(city)
    box = [_feature(f"Harbour Bridge {k}", lat, lon) for k in range(6)]
    wide = [_feature("Harbour", lat + 0.25, lon, osm_key="place", osm_value="suburb")]
    geo = G.Geocoder(fetch=TwoBoxPhoton(box, wide), min_interval_s=0)
    out = geo.search(city, "harbour", limit=8)
    names = [r["name"] for r in out["results"]]
    assert "Harbour" in names                         # found although the box had plenty
    assert names[0] == "Harbour" or names[0].lower() == "harbour"


def test_results_say_where_they_can_be_used(city):
    lat, lon = _inside(city)
    near_out = _feature("Lighthouse Point", lat + 0.12, lon, osm_key="tourism",
                        osm_value="attraction")           # about 13 km outside
    far = _feature("Faraway Airport", 50.0, 8.0, osm_key="aeroway", osm_value="aerodrome")
    inside = _feature("Blue Door Cafe", lat, lon)
    geo = G.Geocoder(fetch=TwoBoxPhoton([inside], [near_out, far]), min_interval_s=0)
    out = {r["name"]: r for r in geo.search(city, "point", limit=8)["results"]}
    cafe = geo.search(city, "blue door", limit=8)["results"]
    cafe = next(r for r in cafe if r["name"] == "Blue Door Cafe")
    assert cafe["can_pickup"] and cafe["can_dropoff"] and cafe["outside_km"] == 0
    lp = out["Lighthouse Point"]
    assert not lp["can_pickup"] and lp["can_dropoff"] and 5 < lp["outside_km"] < 30
    fa = next(r for r in geo.search(city, "faraway", limit=8)["results"]
              if r["name"] == "Faraway Airport")
    assert not fa["can_pickup"] and not fa["can_dropoff"] and fa["outside_km"] > 100
