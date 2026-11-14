# Spec: synthetic Bengaluru bundle (agent: bengaluru)

Read first: `docs/CONTRACTS.md` (sections 0, 2, 3), `backend/fairfare/bundle.py`,
`backend/fairfare/testing.py` (a tiny synthetic city built through the same path),
`backend/fairfare/cities/__init__.py` (helpers), `backend/fairfare/sim/people.py`.

You own only: `backend/fairfare/cities/bengaluru.py`, `backend/tests/test_bengaluru.py`,
and `data/bundles/bengaluru/`. Do not edit other files, do not run git, do not
pip install, never write outside `FairFare/`. Use `FairFare/.venv/bin/python` with
`PYTHONDONTWRITEBYTECODE=1`. numpy, pandas, scipy are available (no shapely).

## Goal

`build_bengaluru_bundle(out_dir=None, seed=2024) -> Path` generates a realistic
but **clearly synthetic** Bengaluru (no public trip-level data exists for Indian
cities) and builds it with `bundle.build_bundle` so it passes `validate_bundle`.
`python -m fairfare.cities build bengaluru` must work. Deterministic for a seed.

## Calendar

epoch `2024-02-05T00:00:00` (Monday); data_start `2024-02-05`, data_end
`2024-03-04` (4 weeks); train_week `["2024-02-19","2024-02-26"]`, test_week
`["2024-02-26","2024-03-04"]` (Monday start, so day 4 = Friday 1 March, 18:00 is the
demo moment). No major holiday falls inside.

## Zones (48 neighbourhood centres, name lat lon, with a type)

MG Road 12.9756,77.6067 cbd; Majestic 12.9767,77.5713 transit; Koramangala 12.9352,77.6245 nightlife;
Indiranagar 12.9719,77.6412 nightlife; HSR Layout 12.9116,77.6474 residential;
Whitefield 12.9698,77.7500 tech; Electronic City 12.8452,77.6602 tech;
Marathahalli 12.9569,77.7011 tech; Jayanagar 12.9250,77.5938 residential;
JP Nagar 12.9063,77.5857 residential; BTM Layout 12.9166,77.6101 residential;
Bellandur 12.9260,77.6762 tech; Hebbal 13.0358,77.5970 mixed; Yelahanka 13.1007,77.5963 residential;
Kempegowda Airport 13.1986,77.7066 airport; Malleshwaram 13.0031,77.5643 residential;
Rajajinagar 12.9915,77.5520 residential; Banashankari 12.9255,77.5468 residential;
Basavanagudi 12.9406,77.5738 residential; Yeshwanthpur 13.0285,77.5400 transit;
Peenya 13.0329,77.5133 industrial; RT Nagar 13.0213,77.5946 residential;
Frazer Town 12.9970,77.6140 residential; Ulsoor 12.9810,77.6250 mixed;
Shivajinagar 12.9857,77.6057 cbd; Domlur 12.9610,77.6387 tech;
Sarjapur Road 12.9100,77.6880 tech; KR Puram 13.0075,77.6959 transit;
Hennur 13.0350,77.6400 residential; Banaswadi 13.0104,77.6482 residential;
Jalahalli 13.0458,77.5482 residential; Vijayanagar 12.9700,77.5350 residential;
Kengeri 12.9177,77.4838 residential; RR Nagar 12.9274,77.5155 residential;
Bannerghatta Road 12.8890,77.5970 residential; Bommanahalli 12.9081,77.6235 residential;
Silk Board 12.9177,77.6233 mixed; Mahadevapura 12.9886,77.6953 tech;
Brookefield 12.9655,77.7185 tech; ITPL 12.9850,77.7360 tech; Varthur 12.9400,77.7470 residential;
Manyata Tech Park 13.0480,77.6210 tech; Sadashivanagar 13.0068,77.5813 residential;
Kalyan Nagar 13.0221,77.6403 nightlife; Thanisandra 13.0560,77.6330 residential;
Jakkur 13.0700,77.6000 residential; Nagarbhavi 12.9600,77.5080 residential;
Begur 12.8760,77.6250 residential.

Traffic hotspots (extra peak slowdown): Silk Board, Marathahalli, KR Puram, Hebbal,
Bellandur, Electronic City, Whitefield.

Zone polygons: Voronoi cells (`scipy.spatial.Voronoi`, with far-away dummy points
so every cell is bounded) clipped to an outer boundary polygon (the convex hull of
the centres expanded by about 3 km; Sutherland-Hodgman clipping works because the
boundary is convex). Every centre must lie inside its own polygon. Polygons in
[lon, lat], closed rings. Point-in-polygon helper for places and tests.

## Generator (document every modelling choice in docstrings)

* **Demand** about 20,000 trips/day (the simulator thins it anyway). Gravity model
  `P(o->d) ~ out_o(h) * in_d(h) * exp(-km/beta)`, beta about 7 km (about 25 km for
  airport trips). Zone masses by type and hour: weekday mornings 08-11 residential ->
  tech/cbd; evenings 17-21 tech/cbd -> residential and nightlife; Friday/Saturday
  nights 21-01 to and from nightlife; airport demand spread with an early-morning
  bump; weekends later and flatter, fewer tech trips. Hourly city volume with
  morning and (bigger) evening peaks. Pickup minute uniform in the hour.
* **Distances**: road km = haversine * circuity (about 1.4, lognormal noise sigma
  0.08) + 0.3; trips inside one zone 1.2-4 km.
* **Speeds**: by hour, weekday night about 32 km/h, morning peak about 15, midday about
  20, evening peak about 12, late evening about 22; weekends about 25% faster;
  hotspot origin or destination at peak hours x0.75; airport trips about 40 km/h
  off-peak and 28 at peak. Duration = km / speed, lognormal noise sigma 0.15, plus 1
  minute.
* **Fares** (Indian app style): Rs 50 + Rs 15/km + Rs 1/min, minimum Rs 100, times a
  peak surge 1.0-1.4; a tip of Rs 20-50 on about 3% of trips. `fare` = fare + tip.
* **Fleet**: 200 drivers: about 40% full-time (6 days x 9-11 h, starting 07-09 or
  09-11), 45% part-time (3-5 shifts of 3-4 h on evenings 17-22 and weekends),
  15% in-between (4-5 days x 5-7 h). Groups by test-week hours (>= 40 FT, <= 20 PT,
  else in-between) and those thresholds must agree with the drawn type.
  Homes in residential zones weighted by mass. Train-week schedules: same driver,
  same type and home, re-drawn days and start times. Archetype from the shift start
  hour (0 morning, 1 day, 2 evening, 3 night). `names =
  people.driver_names("bengaluru", 200, "India")`, source "synthetic fleet".
* **Places** (>= 15; node = zone containing the point): UB City 12.9716,77.5960 shopping;
  Orion Mall 13.0110,77.5550 shopping; Phoenix Marketcity 12.9975,77.6965 shopping;
  IISc 13.0219,77.5671 university; Bangalore Palace 12.9988,77.5921 landmark;
  Forum Mall 12.9346,77.6113 shopping; Infosys Electronic City 12.8500,77.6650 business;
  Vidhana Soudha 12.9794,77.5907 landmark; Lalbagh 12.9507,77.5848 park;
  Cubbon Park 12.9763,77.5929 park; KSR Bengaluru City Station 12.9784,77.5694 station;
  Majestic Bus Station 12.9774,77.5728 station; Kempegowda International Airport
  13.1986,77.7066 airport; Manyata Tech Park 13.0450,77.6200 business; ITPL
  12.9871,77.7366 business; M. Chinnaswamy Stadium 12.9788,77.5996 stadium;
  NIMHANS 12.9430,77.5960 hospital; Manipal Hospital Old Airport Road 12.9583,77.6487
  hospital; Christ University 12.9343,77.6060 university; Embassy GolfLinks
  12.9550,77.6410 business.
* **meta**: id "bengaluru", name "Bengaluru", country "India", kind **"synthetic"**,
  pipeline "bundle", source "FairFare synthetic generator (no public trip-level data
  exists for Indian cities)", source_url "", description (plain, says synthetic),
  currency "₹", currency_code "INR", timezone "Asia/Kolkata", the calendar above,
  slot_minutes 5, center (trip-weighted), zoom about 11, bbox from the polygons,
  grid_rotation_deg 0.0, fare_per_km None (measured by `build_bundle`), tariff
  {"base": 50, "per_km": 15, "per_min": 1, "min_fare": 100}, config_overrides
  {"utility.max_pickup_km": 7.0}, fleet {"n_drivers": 200, "source": "synthetic fleet"},
  stats (generated counts), limitations: every trip and driver is generated; zones
  are Voronoi cells around neighbourhood centres, not ward boundaries; traffic,
  demand and fares follow simple models, not measurements; a demo, not evidence.

## Tests first (`tests/test_bengaluru.py`)

Write them, run red, then implement. Generator unit tests on a reduced run (for
example 2 weeks, fewer trips) where possible: determinism for a seed; 48 polygons,
each centre inside its own polygon, rings valid; weekday 18:00 volume > 03:00;
morning residential->tech flow > the reverse; evening flow reverses; weekday 18:00
speed < 03:00 speed; a hotspot pair is slower at peak than a non-hotspot pair of
similar length; fares respect the tariff minimum; fleet hours inside their ranges,
all three groups present, group labels match the thresholds. A `@pytest.mark.data`
test checks the built bundle: `validate_bundle == []`, kind synthetic, 48 nodes,
200 drivers, and `adapter.build_scenario(bundle, make_config(meta), "test")` gives an
offered load between 0.3 and 0.9.

## Done when

* `pytest tests/test_bengaluru.py` green; `data/bundles/bengaluru/` built and valid
  (keep it small: trips.parquet under about 15 MB).
* Whole suite green: `pytest tests -q -m "not slow"`.
* Report: trips/day, peak vs off-peak speed, fare_per_km, group mix, offered load,
  build time.
