# Spec: Chicago city bundle (agent: chicago)

Read first: `docs/CONTRACTS.md` (sections 0, 2, 3), `backend/fairfare/bundle.py`,
`backend/fairfare/testing.py` (how a bundle is assembled), `backend/fairfare/cities/nyc.py`
and `cities/__init__.py` (helpers `nearest_node`, `unique_names`, `haversine_km`),
`backend/fairfare/sim/people.py` (`driver_names`).

You own only: `backend/fairfare/cities/chicago.py`, `backend/tests/test_chicago.py`,
and files under `data/raw/chicago/` and `data/bundles/chicago/`.
Do not edit any other file, do not run git, do not pip install. Never write outside
`FairFare/`. Use `FairFare/.venv/bin/python` with `PYTHONDONTWRITEBYTECODE=1`.

## Goal

`build_chicago_bundle(out_dir=None) -> Path` builds a valid bundle (`validate_bundle == []`)
from real City of Chicago taxi trips, March 2019, with **real driver schedules
inferred from Taxi ID**. `python -m fairfare.cities build chicago` must work.

## Data

* Trips: "Taxi Trips - 2019", Socrata id `h4cq-z3dy`, CSV endpoint
  `https://data.cityofchicago.org/resource/h4cq-z3dy.csv`. Columns used:
  `taxi_id, trip_start_timestamp, trip_end_timestamp, trip_seconds, trip_miles,
  pickup_community_area, dropoff_community_area, fare, tips`.
  Query per day with `$select` (those columns), `$where=trip_start_timestamp >=
  '2019-03-DDT00:00:00' AND trip_start_timestamp < '<next day>T00:00:00' AND
  pickup_community_area IS NOT NULL AND dropoff_community_area IS NOT NULL`,
  `$order=trip_start_timestamp`, `$limit=200000` (page with `$offset` if a day hits
  the limit). Use `httpx` (installed) with a long timeout (600-900 s). **The portal
  is slow**: a 2-row query took 27 s and a count query timed out at 60 s. Download
  March 1-31 with up to 4 days in parallel (threads), 3 retries with backoff, skip
  days already on disk, write `data/raw/chicago/2019-03-DD.csv.part` then rename.
  If `h4cq-z3dy` keeps failing, the combined dataset `wrvz-psew` ("Taxi Trips
  (2013-2023)") has the same columns.
* Zones: "Boundaries - Community Areas (current)", id `igwz-8jzy`:
  `https://data.cityofchicago.org/resource/igwz-8jzy.geojson` (77 areas; the area
  number is in `area_numbe` or `area_num_1`, the name in `community`). Save it to
  `data/raw/chicago/community_areas.geojson`. Simplify rings (Douglas-Peucker,
  about 0.0005 degrees) so `zones.geojson` stays under about 600 KB; keep every
  ring valid (>= 4 points, closed).

## Processing (pure functions, unit-tested without network)

1. **Filter**: both areas in 1..77, `trip_seconds` 60..7200, `trip_miles` 0.1..40,
   speed 1..60 mph, `fare` 2.5..300. `km = miles * 1.60934`,
   `dur_min = trip_seconds / 60`, standard `fare = fare + tips`.
2. **Time jitter**: timestamps are rounded to 15 minutes in this dataset for privacy.
   `pickup_ts = trip_start_timestamp + U(-7.5, +7.5) min`, deterministic (seeded
   by row order / trip), so requests do not all arrive on quarter hours. Keep
   `trip_end` consistent for shift inference (use start + dur).
3. **Nodes**: `node_id = community_area - 1` (0..76), `name` = community name in
   title case (e.g. "Near North Side", "Loop", "O'Hare"), lat/lon = polygon
   centroid (area-weighted; for the largest polygon of a MultiPolygon if needed),
   `trips` = pickups + drop-offs in the month.
4. **Shifts from Taxi ID** (a taxi is treated as one driver, an estimate; say so
   in `limitations`): per taxi, trips sorted by start; a gap of more than 3 h
   between one trip's end and the next start starts a new shift; a shift runs
   from the first pickup minus 10 minutes to the last drop-off; cap a shift at
   14 h (split longer ones). Build `online_test` / `online_train` with
   `bundle.schedule_row` (hours from each week's start) for the test week
   (2019-03-25..04-01) and train week (2019-03-18..03-25). A shift crossing the
   week boundary is clipped.
5. **Groups** by test-week online hours: >= 40 full-time (0), <= 20 part-time (1),
   else in-between (2). `archetype` from the median shift start hour: 0 morning
   (05-09), 1 day (09-15), 2 evening (15-20), 3 night (else).
6. **Fleet sample**: 200 taxis active (>= 2 h) in **both** weeks, stratified by
   group to keep the real group mix (seeded). `home_node` = the most common first
   pickup zone of that taxi's shifts. `target_hours` = test-week online hours.
   `names = people.driver_names("chicago", 200)`, `source` = "real taxi schedules
   inferred from Taxi ID (Chicago Taxi Trips 2019)".
7. **Trips for the bundle**: every filtered trip of March (all taxis, the tables
   need volume); `build_bundle` keeps the train and test weeks in `trips.parquet`.
8. **Places** (>= 10; `node_id` = the zone containing the point, else nearest centroid):
   Willis Tower 41.8789,-87.6359 business; Navy Pier 41.8917,-87.6086 landmark;
   O'Hare Airport 41.9742,-87.9073 airport; Midway Airport 41.7868,-87.7522 airport;
   Millennium Park 41.8827,-87.6233 park; Wrigley Field 41.9484,-87.6553 stadium;
   United Center 41.8807,-87.6742 stadium; University of Chicago 41.7886,-87.5987
   university; Lincoln Park Zoo 41.9211,-87.6340 park; Union Station 41.8786,-87.6403
   station; Water Tower Place 41.8975,-87.6244 shopping; Soldier Field 41.8623,-87.6167
   stadium; Chinatown 41.8520,-87.6320 landmark; Wicker Park 41.9088,-87.6796
   shopping; Northwestern Memorial Hospital 41.8955,-87.6206 hospital; Museum of
   Science and Industry 41.7906,-87.5831 landmark.
9. **meta** (see CONTRACTS 2.1; this is close to the example there):
   id "chicago", name "Chicago", country "USA", kind "real", pipeline "bundle",
   source "City of Chicago - Taxi Trips 2019 (h4cq-z3dy)", source_url the dataset
   page, currency "$", currency_code "USD", timezone "America/Chicago",
   epoch "2019-03-01T00:00:00", data_start "2019-03-01", data_end "2019-04-01",
   train_week ["2019-03-18","2019-03-25"], test_week ["2019-03-25","2019-04-01"]
   (Monday start, so day 4 is Friday 29 March), slot_minutes 5,
   center from the trip-weighted node centroid, zoom about 10.6, bbox from the
   zones, grid_rotation_deg 0.0 (Chicago's grid is north-south), fare_per_km None
   (`build_bundle` measures it), tariff {"base": 3.25, "per_km": 1.40,
   "per_min": 0.33, "min_fare": 5.0}, config_overrides {"utility.max_pickup_km": 8.0},
   fleet {"n_drivers": 200, "source": ...}, stats {"trips_raw", "trips_kept",
   "taxis_seen", "taxis_in_both_weeks"} (all computed), limitations (plain
   sentences: taxi id = driver is an estimate; times rounded to 15 min in the
   source, jittered; community areas are large, so short trips inside one area
   look the same; only taxis, not Uber/Lyft; etc.).

## Tests first (`tests/test_chicago.py`)

Write the tests, run them red, then implement. Unit tests use small hand-made
DataFrames (no network): filters, jitter determinism and range, shift splitting
(3 h gap, 14 h cap, week clipping), group thresholds, archetypes, stratified
sample keeps the mix and is deterministic, node mapping, ring simplification
keeps valid rings, point-in-zone. Mark a download test `@pytest.mark.network`
(skip unless env `FAIRFARE_NETWORK=1`). Add a `@pytest.mark.data` test that, if
`data/bundles/chicago/meta.json` exists, checks `validate_bundle == []`, 77 nodes,
200 drivers, all three groups present, train and test trips non-empty, and that
`fairfare.sim.adapter.build_scenario(bundle, make_config(meta), "test")` runs with
offered load between 0.3 and 0.9.

## Done when

* `pytest tests/test_chicago.py` green (the data test runs against your built bundle).
* `data/bundles/chicago/` built and valid.
* Whole suite still green: `pytest tests -q -m "not slow"`.
* Report: row counts at each filter step, group mix of the 200 drivers (and of all
  taxis), fare_per_km, offered load, download time, anything surprising.
