# FairFare - shared contracts

Every part of FairFare (and every sub-agent building it) follows this file.
If a contract must change, change it here first.

App name: **FairFare** - tagline **"Every hour counts"**.

---

## 0. Ground rules (all contributors)

1. **Never modify anything outside `FairFare/`.** The research project (`../ltf`,
   `../cache`, `../outputs`, `../scripts`, documents) is read-only. A pytest
   session fixture fails the run if any research file changes.
2. Use only the FairFare venv: `FairFare/.venv/bin/python`, with
   `PYTHONDONTWRITEBYTECODE=1`. Do not `pip install` anything; the venv already
   has numpy 2.5.2, pandas 3.0.5, pyarrow 25.0.1, scipy 1.18.0, fastapi, uvicorn,
   websockets, httpx, pytest, python-docx, reportlab.
3. **Test-driven:** write the test file first, run it and see it fail, then
   implement until green. Run from `FairFare/backend`:
   `PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/python -m pytest tests/<file> -q`
4. Only edit the files you own (see section 1). Do not run `git` commands.
5. Reuse the research code by importing it (`import fairfare` puts the research
   root on `sys.path`, so `import ltf...` works). Never copy ltf code.
6. Every number shown to users must be computed, never typed by hand.

---

## 1. Layout and ownership

```
FairFare/
  TODO.md, docs/CONTRACTS.md, docs/specs/*.md, requirements.txt, .gitignore   (lead)
  backend/
    pytest.ini, tests/conftest.py                                  (lead)
    fairfare/__init__.py, paths.py, testing.py, bundle.py          (lead)
    fairfare/sim/adapter.py, sim/people.py                         (lead)
    fairfare/training.py                                           (lead)
    fairfare/algorithms/registry.py                                (lead)
    fairfare/cities/__init__.py, cities/__main__.py, cities/nyc.py (lead)
    fairfare/cities/chicago.py    + tests/test_chicago.py           (agent: chicago)
    fairfare/cities/bengaluru.py  + tests/test_bengaluru.py         (agent: bengaluru)
    fairfare/algorithms/new_policies.py, algorithms/learn.py
                                  + tests/test_new_policies.py, tests/test_learn.py   (agent: algorithms)
    fairfare/engine/*.py, fairfare/api/*.py
                                  + tests/test_replay.py, test_live.py, test_api.py   (agent: engine)
    fairfare/experiments.py       + tests/test_experiments.py       (lead, phase 3)
  frontend/**                                                       (agent: frontend)
  data/raw/<city>/             downloads (gitignored)
  data/bundles/<city>/         city bundles (section 2)
  data/models/<city>/          trained value tables (section 5)
  data/results/<city>/         offline experiment results (section 8)
```

Already built and tested (Phase 1): `bundle.py`, `testing.py` (tiny 6-zone city),
`cities/nyc.py` (bundle at `data/bundles/nyc`), `sim/adapter.py`, `sim/people.py`,
`algorithms/registry.py`, `training.py` (NYC models at `data/models/nyc`).
Tests: `cd FairFare/backend && PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/python -m pytest tests -q`.
The `tiny_bundle_path` / `tiny_bundle` fixtures in `tests/conftest.py` give every
suite a 6-zone, 12-driver city that builds in about a second.

---

## 2. City bundle (`data/bundles/<city_id>/`)

Cities: `nyc` (real, research pipeline), `chicago` (real, new), `bengaluru`
(synthetic, made by us and labelled as such).

| File | Content |
|---|---|
| `meta.json` | see 2.1 |
| `nodes.csv` | `node_id` (0..K-1, contiguous), `name` (unique), `lat`, `lon`, `trips` |
| `zones.geojson` | FeatureCollection, exactly K features, `properties.node_id`, `properties.name`; Polygon/MultiPolygon in [lon, lat] |
| `places.json` | list (>= 10) of `{"name","lat","lon","node_id","kind"}`; kind in airport, station, landmark, business, shopping, university, park, hospital, stadium |
| `tables.npz` | travel tables, see 2.2 |
| `demand.npz` | `od` (K,K,H) int32, `org` (K,H) int32, `hours` (H,) int32 hours since `meta.epoch`, `hour_of_day` (H,) int8, `is_weekend` (H,) int8 |
| `trips.parquet` | standard trip log for the train and test weeks (2.3); absent when `pipeline == "research"` |
| `fleet.npz`, `fleet.json` | driver schedules (2.4); absent when `pipeline == "research"` |

### 2.1 `meta.json`

```json
{
  "id": "chicago", "name": "Chicago", "country": "USA",
  "kind": "real",                      // "real" | "synthetic"
  "pipeline": "bundle",                // "research" only for nyc
  "source": "City of Chicago - Taxi Trips 2019 (h4cq-z3dy)",
  "source_url": "https://data.cityofchicago.org/...",
  "description": "one or two plain sentences",
  "currency": "$", "currency_code": "USD", "timezone": "America/Chicago",
  "epoch": "2019-03-01T00:00:00",      // hour 0 of demand.npz
  "data_start": "2019-03-01", "data_end": "2019-04-01",   // end exclusive
  "train_week": ["2019-03-18", "2019-03-25"],             // [start, end)
  "test_week":  ["2019-03-25", "2019-04-01"],
  "slot_minutes": 5, "n_nodes": 77,
  "center": [41.88, -87.68], "zoom": 10.4,
  "bbox": [-87.95, 41.64, -87.52, 42.03],                 // lon/lat min, max
  "grid_rotation_deg": 0.0,           // street-grid angle for the rotated-L1 fallback
  "fare_per_km": 2.9,                 // money-mode utility rate (measured)
  "tariff": {"base": 3.25, "per_km": 1.40, "per_min": 0.20, "min_fare": 5.0},
  "config_overrides": {"utility.max_pickup_km": 8.0},
  "fleet": {"n_drivers": 200, "source": "real taxi schedules from Taxi ID"},
  "stats": {"trips_raw": 0, "trips_kept": 0},
  "limitations": ["plain sentence", "..."]
}
```

### 2.2 `tables.npz`

World tables (what really happens) are built from **all** trips; dispatcher
tables (`*_train`) only from trips **before** `test_week[0]`, so a dispatcher
never sees test-week traffic.

| key | shape | meaning |
|---|---|---|
| `dist` | (K,K) f32 | road distance km (diagonal = intra-zone distance) |
| `dist_source` | (K,K) i8 | 0 observed median, 1 rotated-L1 fallback |
| `dist_n_obs` | (K,K) i32 | trips behind each distance |
| `intra` | (K,) f32 | intra-zone distance km |
| `tau`, `tau_train` | (K,K,48) f32 | travel minutes per profile p = is_weekend*24 + hour |
| `tau_bar`, `tau_bar_train` | (K,K) f32 | period travel minutes (the paper's flattened value) |
| `c`, `c_train` | (K,K,48) f32 | congestion multiplier tau/tau_bar, clipped [0.5, 3] |
| `level`, `level_train` | (K,K,48) i8 | 0 direct, 1 pair-scaled, 2 speed-only |
| `n_obs`, `n_obs_train` | (K,K,48) i32 | trips per cell |
| `city_speed`, `city_speed_train` | (48,) f32 | citywide km/h per profile |
| `city_mult`, `city_mult_train` | (48,) f32 | citywide congestion multiplier |

Built by `fairfare.bundle.build_tables`, which runs the **research builders**
(`ltf.data.graph.build_graph`, `ltf.data.traveltime.build`) with their cache
writes disabled. Same estimation method in every city.

### 2.3 Standard trip log (input to `build_bundle`, stored as `trips.parquet`)

| column | type | meaning |
|---|---|---|
| `pickup_ts` | datetime64[ns], local time | request / pickup time |
| `o`, `d` | int16 | pickup / dropoff node |
| `km` | float32 | trip distance |
| `dur_min` | float32 | trip duration (minutes) |
| `fare` | float32 | fare + tip in local currency (NaN allowed) |
| `hour`, `date`, `is_weekend` | int8, str `YYYY-MM-DD`, bool | added by `standardize_trips` |

### 2.4 Fleet (`fleet.npz` + `fleet.json`)

T = 2016 five-minute slots per week (7 x 288), slot 0 = week start 00:00.

| key | shape | meaning |
|---|---|---|
| `group` | (n,) i8 | 0 full-time (>= 40 h/week), 1 part-time (<= 20 h), 2 in-between |
| `home_node` | (n,) i16 | where the driver starts each shift |
| `online_test`, `online_train` | (n,T) bool | online slots in the test / train week |
| `target_hours` | (n,) f32 | online hours in the test week |
| `archetype` | (n,) i8 | 0 morning, 1 day, 2 evening, 3 night (best effort) |

`fleet.json`: `{"names": [...n names...], "source": "...", "notes": "..."}`.

### 2.5 Python API (`fairfare.bundle`)

```python
standardize_trips(df) -> DataFrame
build_tables(nodes_df, trips_df, test_start: str, rotation_deg: float) -> dict
build_demand(trips_df, K, epoch: Timestamp, n_hours: int) -> dict
schedule_row(shifts: list[tuple[float, float]], T=2016, slot_minutes=5) -> bool[T]
    # shifts in hours from week start, e.g. [(8, 18), (32, 42)]; end may pass 24
shift_starts(online: bool[n,T]) -> bool[n,T]
Fleet(group, home_node, online_test, online_train, target_hours, archetype, names, source)
build_bundle(meta, nodes_df, zones, places, trips_df, fleet, out_dir) -> Path   # validates
validate_bundle(path) -> list[str]           # [] means valid
load_bundle(city_id) / load_bundle_from_path(path) -> CityBundle
CityBundle: .meta .nodes .zones .places .n_nodes .id .epoch
            .road_graph() -> ltf RoadGraph
            .travel_time("world" | "train") -> ltf TravelTime
            .demand() -> ltf Demand
            .trips() -> DataFrame | None
            .fleet() -> Fleet | None
```

---

## 3. Adapter (`fairfare.sim.adapter`) and people (`fairfare.sim.people`)

```python
make_config(meta, unit="money") -> ltf.config.Config   # weeks from meta, config_overrides applied
make_timeline(start, end, slot_minutes=5, epoch=None, n_days=None) -> ltf Timeline
build_scenario(bundle, cfg, week="test"|"train", seed=None, n_days=None,
               sample_rate=None) -> ltf Scenario
    # nyc ("research" pipeline) calls ltf.sim.scenario.build_scenario exactly
seasonal_naive_week(cfg, test_sc, bundle=None, weeks=1) -> ltf Scenario
    # forecast = demand at the same hour one week earlier; shares test_sc.timeline/drivers
dispatch_utility_for(sc, bundle) -> ltf UtilityModel   # same settings, train tables
with_utility(sc, um) -> Scenario                       # same scenario seen through `um`
calibrate_city_omegas(bundle, cfg, test_sc=None) -> dict   # efficiency-only warm-up, train week
append_personas(sc, start_slot) -> Scenario            # Ramesh, Suresh, Mohan appended last,
                                                       # a fresh shift for all three at start_slot
load_runtime(city_id, personas=True, unit="money", bundle_path=None, models_dir=None,
             window=None) -> CityRuntime               # window None: the test week (offline, tests)
live_window(meta, now=None) -> LiveWindow              # the city's local time mapped into the data
build_window_scenario(bundle, cfg, start, end, seed=None) -> ltf Scenario   # sample rate pinned
load_live_runtime(city_id, now=None, unit="money", bundle_path=None, models_dir=None)
    -> CityRuntime                                     # a live session: load_runtime(window=...)
```

**Live sessions start at the city's local time** (user test 3). `live_window(meta, now)`
reads the wall clock `now` (aware; naive = UTC; default the real clock) in
`meta.timezone` and maps its weekday and time of day onto the data: of the days in
the training week + test week with that weekday that leave 5 full days before them
and 2 after, the latest. The window is 7 days from 00:00 five days earlier, so the
start (`LiveWindow.start_t` seconds after `start`) has 5 to 6 days of history and
1 to 2 days after it. `LiveWindow(start, end, start_t, local, timezone)`: `start`,
`end` are data dates (end exclusive), `local` the city's wall clock (ISO with
offset). The window scenario uses the training-week then test-week schedules of the
bundle fleet (New York: the research `build_scenario(cfg, start=, end=)`), the trained
`omegas.json` sample rate, and the same tables. Offline results keep the test week.

`CityRuntime` fields: `city_id, bundle, meta, cfg` (omegas applied), `scenario`
(test week, personas appended last), `world_utility` (= `scenario.utility`, tables
from all trips), `dispatch_utility` (tables from trips before the test week),
`models_dir, omegas, driver_names` (list of n str), `driver_cars` (list of n
`{"car","colour","plate","rating"}`), `persona_ids` (e.g. `[200, 201, 202]`),
`node_lat, node_lon` (arrays), `demo_start_slot` (fixed runtime: 4*288 + 18*12 = 1368,
day 4 at 18:00; live: `int(window.start_t // 300)`), `demo_start_t` (seconds, exact),
`window` (`LiveWindow` or None), `base_drivers`; properties `timeline, drivers,
n_nodes, currency`.

Money utility (what a driver earns from one assignment, net of the empty drive):
`U = fare_per_km * dist(s,d) / c_p(s,d) - fare_per_km * dist(g,s) * c_p(g,s)`,
computed by `utility.utility(g, s, d, p)`; `utility.occupancy_slots(g, s, d, p)`
gives the 5-minute slots the trip takes; `utility.feasible(g, s)` is
`dist(g,s) <= cfg.utility.max_pickup_km`. `utility.tt.tau[a, b, p]` is travel minutes,
`p = is_weekend*24 + hour` (`timeline.profile[slot]`).

Driver groups: 0 full-time (>= 40 h/week), 1 part-time (<= 20 h), 2 in-between.

Personas (`people.PERSONAS`, appended as the last three drivers). Shifts are hours
relative to the session start; all three start a fresh shift then, at home:
**Ramesh** (full-time, 48 h: 10 h on each of the 4 days before, 8 h from the start,
home = busiest pickup zone), **Suresh** (part-time, 14 h: 3 h on 3 of the days
before, 5 h from the start, home = second busiest), **Mohan** (part-time, 16 h: 4 h
three days before, 6 h ending 2 h before the start, 6 h from the start, home = a
quiet zone). Homes are within 0.8 x `max_pickup_km` of each other.
`people.driver_names(city_id, n)`, `people.persona_names(city_id)`,
`people.driver_cars(city_id, n)` generate deterministic names and cars.

---

## 4. Algorithms (`fairfare.algorithms.registry`)

A policy follows the research protocol: `reset(scenario)`,
`assign(ctx: ltf.sim.env.SlotContext) -> int64 array (a, 2)` of (request row,
driver column). Optional hooks: `sync(state: FleetState)` (rebuild internal
state from real outcomes) and `explain_candidates(ctx, row) -> list[dict]`.

```python
list_algorithms(models_dir=None) -> list[dict]  # id, name, family, short, gaps, model, trained,
                                                # available, fair_means, matching (plain words)
make_policy(algo_id, cfg, scenario, models_dir=None, allow_untrained=False) -> policy
    # learned rules raise FileNotFoundError without models_dir/<model>.npz unless allow_untrained
    # every policy gets .algo_id and .algo_name
register(algo_id, factory, **spec)   # factory(cfg, scenario, models_dir=None, allow_untrained=False)
get_spec(algo_id) -> AlgoSpec ; algorithm_name(algo_id) -> str
new_momaql("brp"|"kang"|"ours", cfg, n_nodes) -> ltf MOMAQL (untrained)
FleetState(cum_utility, busy_slots, online_slots_total, online_hours_total, group,
           n_trips=None, online_so_far=None) ; FleetState.from_result(res, drivers)
resync(policy, state)   # calls policy.sync(state) if defined, else rebuilds research trackers
explain(policy, ctx, row) -> list[dict]   # feasible drivers for request `row`, best first:
    # {driver_col, driver_id, value, pay_penalty, pay_within, pay_between,
    #  access_penalty, future, score, occupancy_slots, group}  (+ rider for ours_riders)
    # score = value - pay_penalty - access_penalty + future (+ rider), and equals the
    # policy's own score
```

`registry` imports `fairfare.algorithms.new_policies` at the end if that module
exists, so new rules register themselves.

The app has exactly these ten rules (user test 3 dropped "Batch optimal matching" and
"Max-min value per hour", and "Hours-weighted Nash welfare" was dropped after it; user
test 4 added `ours_riders`; the optimal-matching helper `new_policies._optimal_matching`
is used by `ours_hungarian` and `ours_riders`). `AlgoSpec.required_files()` lists what a
rule needs in the models folder (its `model` table and `needs`); `list_algorithms(models_dir)`
says `trained` when all of them exist:

| id | name | family | model / needs |
|---|---|---|---|
| `nearest` | Nearest driver | apps | |
| `greedy_eff` | Greedy, value only | apps | |
| `greedy` | Greedy with the paper's fairness | paper | |
| `reassign` | REASSIGN (Lesmana et al. 2019) | paper | |
| `laf` | LAF (Shi et al. 2021) | paper | |
| `brp` | Balance Ride-Pooling (Raman et al. 2021) | paper | brp |
| `kang` | Old rule: Kang et al. 2024 (equal weekly totals) | paper | kang |
| `ours` | FairFare (hours-aware fairness) | yours | ours |
| `ours_riders` | FairFare + riders (no refusals) | yours | needs `rider_term.json` |
| `ours_hungarian` | FairFare + optimal matching | new | ours |

`ours_riders` (Gap 3; docs/RESEARCH_LAB.md, the lab's rule B with the no-refusal floor; the
app's default rule): score = u - pay penalty - access penalty + U x beta x (1 + kappa x w),
the penalties being FairFare's own (`ours` trackers), **no learned future value**, beta =
0.5, kappa = 1, w = `new_policies.wait_fraction(ctx)` (live: `ctx.req_wait_frac` = seconds
waited / patience; lab: `req_age / patience`; research replay: 0). One optimal matching per
batch on `no_refusal_weights(score, U)`: a score above `1e-6 x U` is its own weight, a lower
one gets a weight in (0, 1e-6 x U], larger for a less negative score, so a rider and a free
driver of a feasible pair are never both left unmatched. `explain` rows carry `rider` and
`future = 0`. Its offline replay equals the lab's B + floor array for array.

---

## 5. Trained models (`data/models/<city>/`)

`brp.npz`, `kang.npz`, `ours.npz` with key `V` (48, K, 25) float64, plus
`<algo>.json` (`algo, city, episodes, states_visited, states_total, unit, omegas,
fairness, trained_on, sample_rate, utility_history, seconds, created`) and
`omegas.json` (`omega_total, omega_rate, omega_util, sample_rate, unit,
calibrated_on, created`). Built by `fairfare.training.train_city(city_id, episodes=60)`
or `python -m fairfare.training <city>`. `ours_hungarian` reuses `ours.npz`.
`rider_term.json` (`U, beta, kappa, floor, trips, definition, city, unit, sample_rate,
created`): FairFare + riders' trip value U = the mean positive value of the trips `ours`
makes on the training week in the dispatcher's view (`new_policies.rider_reference`),
written by `train_city` after `ours`, or alone from saved models with
`python -m fairfare.training <city> --rider-term`.
In tests use `allow_untrained=True` (zero value table) or train the tiny city with
`train_city(bundle_path=tiny_bundle_path, models_dir=tmp, episodes=2)` (a few seconds).

---

## 6. Engine (`fairfare.engine`)

### 6.1 Replay (`engine/replay.py`)

```python
run_replay(scenario, policy, dispatch_utility=None, method="", stop_slot=None,
           record_hours=False) -> ltf EpisodeResult
```

* Slot by slot, in the same order as `ltf.sim.env.Environment.run`. With
  `dispatch_utility=None` and `stop_slot=None` the result **equals**
  `Environment(scenario).run(policy)` array for array (`np.array_equal`).
* With `dispatch_utility`, the policy's `SlotContext.utility / occupancy /
  feasible` come from `dispatch_utility` (what the dispatcher believes); what
  really happens (utility credited, slots occupied) comes from
  `scenario.utility` (the world).
* `stop_slot=s` stops before slot `s`; `res.meta["state"]` then holds numpy
  arrays `node`, `busy_until`, `online_so_far`, and `last_assign` (per driver:
  index into the `assign_*` arrays of the driver's latest trip, or -1).
* `record_hours=True` puts `res.meta["hourly"]`: one entry per hour
  `{"h", "cum_utility", "busy_slots", "online_so_far", "served", "requests"}`.

### 6.2 Live engine (`engine/live.py`)

Continuous simulated time `t` (seconds since test-week start). It owns the city
state; the API only calls its methods. All methods are synchronous and called
from one thread (the API's event loop); they return contract-shaped dicts.

```python
LiveEngine(runtime, algo_id="ours", speed=10.0, start_t=None, warm_start=True,
           allow_untrained=False, clock=time.monotonic, seed=0)
  # start_t defaults to runtime.demo_start_t (a live session: the city's local time, to
  # the second). Warm start = run_replay of the same algorithm up to that time's slot
  # (dispatch_utility = runtime.dispatch_utility), then continue in continuous time from
  # that state (busy drivers mid-trip) up to start_t.
.t, .speed, .running, .algo_id, .traffic (1.0), .surge (1.0)
.advance(real_dt)          # if running: move t by real_dt*speed; always: offer timeouts (real time)
.step(sim_seconds)         # move t by sim_seconds even when paused (tests, stories)
.play() .pause() .set_speed(x) .set_algorithm(algo_id) .set_traffic(x) .set_surge(x)
.quote(pickup, dropoff) -> Quote
.request_ride(pickup, dropoff, rider_name=None) -> Ride      # a ride from the Rider tab
.ride(ride_id) -> Ride ; .cancel_ride(ride_id) -> Ride
.persona(driver_id) -> Persona   # any driver id works ; .personas() -> [Persona]
.set_online(driver_id, online) -> Persona
.set_manual(driver_id, manual)   # a Driver tab controls this driver: offers wait for Accept
.accept_offer(offer_id) -> Persona ; .decline_offer(offer_id) -> Persona
.session() -> Session ; .tick() -> tick message ; .metrics() -> Metrics
.decision(decision_id) -> Decision
.drain_events() -> [Event]       # events since the last call
.drain_ride_updates() -> [Ride]  # rider-tab rides changed since the last call
.story(name) -> Story            # "ramesh-or-suresh" | "rush-hour" | "mohan-waiting"
```

Rules:

1. **Requests.** Background requests are the scenario's real (thinned) requests
   for the test week, arriving at their recorded minute plus a deterministic
   0-59 s offset. Pickup and drop-off points are deterministic random points
   inside the zone polygons. `surge` adds or drops background requests in
   proportion. Rider-tab rides snap to the zone containing the point (nearest
   zone centroid if outside every zone). A request waits up to `patience_s = 120`
   (2 minutes, user test 4) for a driver, then expires; an offered ride waits for the
   Driver tab and expires only if the offer comes back after that.
2. **Dispatch** every `dispatch_interval_s = 30` simulated seconds: waiting rides
   x available drivers (online, idle, no open offer). The policy gets a
   research `SlotContext` built from `runtime.dispatch_utility` at the current
   profile; pairs a driver declined are made infeasible. Before every dispatch
   `registry.resync(policy, FleetState(...))` with what really happened.
3. **Acceptance.** Simulated drivers accept at once. A driver with
   `manual=True` (a Driver tab is connected for it) gets an `Offer` and must
   accept within `offer_timeout_s = 15` **real** seconds; decline or timeout puts
   the ride back to waiting and that driver is not offered that ride again.
4. **Motion.** Travel minutes come from the world tables
   (`world_utility.tt.tau[a, b, p] * traffic`): to pickup `tau[g, o, p]`, trip
   `tau[o, d, p]`. Cars move along an L-shaped path in the city's street-grid
   frame (`meta.grid_rotation_deg`), positions interpolated by time.
5. **Earnings** = world money utility `world_utility.utility(g, o, d, p)` at
   assignment, credited at drop-off for display ("today", "week") but counted in
   `cum_utility` for fairness at assignment (as the research does). Busy slots
   += `ceil((pickup_min + trip_min) / 5)`.
6. **Shifts** follow `scenario.drivers.online`; at a shift start an idle driver
   starts at the home zone; at a shift end a busy driver finishes the trip, then
   goes offline. `set_online` overrides the schedule for that driver.
7. **Decisions.** Every assignment or offer records a `Decision` with the
   candidates from `registry.explain` (taken after resync, before `assign`), the
   counterfactual of the other rule (`kang` when running anything else, `ours`
   when running `kang`; a shadow policy resynced to the same state) and a plain
   sentence built from the numbers. The last 500 decisions are kept.
8. **Metrics** (live, section 7 `Metrics`): rates use hours online *so far*;
   drivers with under 2 h are left out of rate statistics (as `ltf.metrics`).
   `rate_ratio` and `rate_between` are null until each of the full-time and
   part-time groups has at least 3 such drivers (the offline frames use the same
   rule). `history` gets a point every 10 simulated minutes.

9. **One fleet** (user test 3; replaces the old "spotlight" / "demo focus" switch):
   every waiting ride, rider-tab rides included, meets every free driver in one
   dispatch round; nobody is favoured. `session()["suggested_pickup"]` (the Rider
   tab's default pickup) is next to the drivers open in a Driver tab (free ones first),
   else the place most demo drivers can reach; ties go to the place nearest to all of
   them. It is only a suggestion.
10. A ride whose pickup and drop-off are under 50 m apart is refused (400).
11. **Pay vs value** (user test 2). *Pay* = what a driver takes home = the city's
    `tariff.driver_share` (0.75 New York and Chicago, 0.80 Bengaluru) x the rider's
    fare; always positive; credited at drop-off (`earned`, `Persona.week/today`,
    `recent.earn`, `Offer.earn`, `Metrics.pay_*`). *Value* = the thesis's dispatch
    score of a trip, `trip_value - deadhead_cost` (loaded km at `fare_per_km`, less in
    traffic, minus the empty drive at the same rate); it can be negative; it is what
    the rules rank and balance (`cum_utility`, `Candidate.value/rate`,
    `Metrics.rate_*`, `Offer.dispatch_value`). Never show value as pay.
12. **Service guarantee** (always on, the same for every rule; an app service layer,
    not part of the thesis): if the rule takes no action, a rider-tab ride goes to the
    rule's best-ranked free driver in reach at once, and a background ride at its last
    dispatch round before it expires (`_last_round`: the next round comes after
    `expires_at`) (a trip whose value is positive is preferred); the explanation says so,
    and the counterfactual follows the same rule. `ours_riders` never needs it. The
    pickup reach is the city's `max_pickup_km` for every ride and never grows (user test
    4: no 20-minute pickups).
13. (removed in user test 3: the demo-focus drivers, `Session.focus_ids` and
    `Ride.searching_among`.)
14. **Service area**: pickups must be inside it (a zone polygon, or within 1.5 km of
    a zone centre); drop-offs may be up to 30 km outside it, priced with 1.3 road km
    per straight-line km at the city's speed for that hour (`dropoff_outside_km`).

15. **Repositioning** (`fairfare.reposition`, docs/REPOSITIONING.md). `LiveEngine(...,
    reposition="off")`, `.set_reposition(mode)` with mode `off | rl | dqn` (`rl`, the
    Q-table, needs `models_dir/reposition.npz`; `dqn`, the Double DQN, needs
    `models_dir/reposition_dqn.pt` and `.json`, checked against the city's zones and
    repositioning settings when the session starts and loaded with PyTorch on first
    use; both trained with the app's default rule `ours_riders`; the random and
    highest-demand baselines are gone from the app, user test 4). After each
    dispatch round, drivers left
    idle (online, no offer, not moving, at most once per 5 simulated minutes, 10
    minutes after arriving) choose stay or one of the 6 nearest zones. Status
    `repositioning` (tick code 5); a moving car stays available to the dispatcher (seen
    in its origin zone until half way, then its destination); a ride or an offer
    interrupts the move where the car is; a shift end or going offline stops it.
    `.reposition_info()` (Session.reposition), `.reposition_stats()`
    (Metrics.reposition), `.reposition_view()`, `.reposition_decision(id)`. With
    repositioning off the engine behaves exactly as before.

### 6.3 Geometry (`engine/geometry.py`)

Zone lookup (point in polygon), deterministic random points inside zones,
L-shaped paths rotated by the grid angle, position and bearing along a path.

---

## 7. HTTP API + WebSocket (FastAPI, port 8000)

App factory: `fairfare.api.app.create_app(cities=None, results_dir=None, start_engine=True,
default_city=None, tick_hz=5.0, frontend_dist=None, geocoder=None, now=None) -> FastAPI`
(`now()` = the wall clock live sessions start from; every session start or restart maps the
city's local time again);
module-level `app = create_app()` for `uvicorn fairfare.api.app:app`. One live
session at a time (one city, one engine), shared by every browser tab. Building
a session (warm start) runs in a worker thread; `Session.loading` is true meanwhile.

All JSON. Ids (driver, ride, offer, decision) are **integers**. Times: `t` =
simulated seconds since test-week start; `clock` = display string such as
`"Fri 18:04"`. Money in the city currency (`currency` symbol, e.g. "$" or "₹").
Errors: HTTP 4xx with `{"detail": "plain sentence"}`. Coordinates rounded to 5 decimals.

### REST

| method | path | body / returns |
|---|---|---|
| GET | `/api/health` | `{"ok": true, "app": "FairFare"}` |
| GET | `/api/cities` | `[City]` |
| GET | `/api/city/{id}/geo` | `{"city", "zones": GeoJSON, "nodes": [{node_id,name,lat,lon}], "places": [Place], "center", "zoom", "bbox"}` |
| GET | `/api/algorithms?city=nyc` | `[{id,name,family,short,gaps,model,trained,available,fair_means,matching}]` |
| GET | `/api/session` | `Session` |
| POST | `/api/session` | `{"city","algorithm","speed"}` (all optional) resets; returns `Session` |
| POST | `/api/session/control` | `{"action": "play"\|"pause"\|"speed"\|"algorithm"\|"traffic"\|"surge", "value": ...}` returns `Session` |
| POST | `/api/quote` | `{"pickup": LatLon, "dropoff": LatLon}` returns `Quote` |
| POST | `/api/rides` | `{"pickup": LatLon, "dropoff": LatLon, "rider_name"?}` returns `Ride` |
| GET | `/api/rides/{id}` | `Ride` |
| POST | `/api/rides/{id}/cancel` | `Ride` |
| GET | `/api/drivers/personas` | `[Persona]` |
| GET | `/api/drivers/{id}` | `Persona` (any driver id) |
| POST | `/api/drivers/{id}/online` | `{"online": bool}` returns `Persona` |
| POST | `/api/offers/{id}/accept`, `/api/offers/{id}/decline` | returns `Persona` |
| GET | `/api/decisions/{id}` | `Decision` |
| GET | `/api/compare/{city}?a=kang&b=ours` | `Compare` (from `data/results`, 404 if not computed) |
| GET | `/api/results/{city}` | `Results` (from `data/results`, 404 if not computed) |
| GET | `/api/learn` | `Learn` (from `fairfare.algorithms.learn.build_learn()`) |
| GET | `/api/search?q=&city=&limit=8` | `Search` (city places and zones, plus OpenStreetMap via Photon inside the city box **and** wider; exact names first; `city` defaults to the session city) |
| GET | `/api/drivers` | `[DriverSummary]` for every driver (the Driver tab's picker) |
| GET | `/api/suggestions?lat=&lon=&limit=4` | `[Suggestion]` computed from the trip data |
| GET | `/api/reverse?lat=&lon=&city=` | `SearchResult` naming a tapped point (Photon reverse; offline: nearest place or zone) |
| GET | `/api/repositioning?limit=40` | `RepositionView` |
| GET | `/api/repositioning/decisions/{id}` | `RepositionDecision` |
| GET | `/api/repositioning/results/{city}` | offline comparison (`data/results/<city>/repositioning.json`, 404 if not computed) |
| POST | `/api/scenario/{name}` | `ramesh-or-suresh` \| `rush-hour` \| `mohan-waiting`; returns `Story` |
| GET | `/` and any non-`/api` path | `frontend/dist/index.html` (SPA), static assets from `frontend/dist` |

### Shapes

```jsonc
City     {"id","name","country","kind","description","currency","center":[lat,lon],"zoom",
          "n_nodes","n_drivers","limitations":[str],"source","source_url","trained":bool}
Place    {"name","lat","lon","node_id","kind"}
LatLon   {"lat": 41.88, "lon": -87.63, "name": "Willis Tower"}          // name optional
Session  {"city","city_name","algorithm","algorithm_name","speed","running","loading",
          "t","clock","sim_iso","currency","traffic","surge","persona_ids":[200,201,202],
          "demo_start_t","n_drivers","dispatch_interval_s","offer_timeout_s",
          "suggested_pickup": LatLon|null, // next to the Driver-tab drivers (Rider default)
          "driver_share": 0.75,          // drivers keep this share of the fare
          "timezone": "America/New_York",            // the city's IANA zone
          "local_start": "2026-11-15T11:03:11-05:00"|null,  // its wall clock at the start
          "data_window": ["2016-03-22","2016-03-29"]}       // the days of data replayed
          // t = seconds since data_window[0] 00:00; clock = the simulated weekday and time
DriverSummary {"id","name","group","group_name","status","online","manual","persona",
               "zone","hours_week","pay_week","pay_rate","trips","car","rating"}
Suggestion {"name","lat","lon","kind","zone","rides_per_hour"}   // busiest destinations from
                                         // the pickup's zone at this weekday and hour (trip data)
Search   {"query","city","results":[SearchResult],"online": bool}  // online false = OSM unreachable
SearchResult {"name","label","lat","lon","kind","source":"place"|"zone"|"osm",
              "node_id"|null,"zone"|null,"in_area": bool,   // in_area false = outside the area
              "outside_km": 0.0,             // straight-line km beyond the service area
              "can_pickup": bool, "can_dropoff": bool}   // drop-offs up to 30 km outside
Quote    {"fare","currency","distance_km","duration_min","pickup_eta_min"|null,
          "traffic_factor","pickup":LatLon,"dropoff":LatLon,"pickup_zone","dropoff_zone"}
Ride     {"id","status","manual","rider_name","pickup":LatLon,"dropoff":LatLon,
          "requested_at","assigned_at","picked_at","dropped_at",          // t values or null
          "fare","currency","distance_km","duration_min",
          "eta_min",                 // to pickup while arriving, to drop-off while on_trip
          "driver": DriverCard|null,"decision_id"|null,"route":[[lon,lat],...]}
          // status: searching | offered | arriving | on_trip | completed | cancelled | expired
DriverCard {"id","name","car","colour","plate","rating","lat","lon","bearing","group"}
Persona  {"id","name","persona","group","group_name","online","manual","status",
          "lat","lon","bearing","car":{"car","colour","plate","rating"},
          "week":{"hours","earnings","rate","busy_share","trips","scheduled_hours"},
          "today":{"hours","earnings","trips"},
          "fleet":{"rate_avg","rate_ft","rate_pt"},
          "offer": Offer|null, "ride": Ride|null,
          "recent":[{"t","clock","ride_id","earn","from","to"}]}            // last 10 trips
          // status: offline | idle | offered | to_pickup | on_trip
Offer    {"id","ride_id","driver_id","decision_id","pickup":LatLon,"dropoff":LatLon,
          "pickup_km","pickup_min","trip_km","trip_min","earn","fare",
          "traffic_factor","expires_in_s",
          "driver_share",                 // earn = driver_share x fare: the driver's pay, > 0
          "dispatch_value","trip_value","deadhead_cost"}  // the rule's score: trip_value - deadhead_cost
Quote and Ride also carry "dropoff_outside_km"; Quote "driver_pay","driver_share";
Candidate also "pay_rate" ("rate" = value per hour) and "rider" (FairFare + riders' rider
term, 0 for every other rule; score = value - pay_penalty - access_penalty + future + rider).
Repositioning (rule 15): Session.reposition = RepositionInfo {"mode","modes":[{"id","name","available"}],
"trained","model"} (modes off "Off", rl "RL: Q-table", dqn "RL: Double DQN"; trained = a learned
model exists; model = the model behind the mode, the Q-table when off: {"kind":"qtable","episodes",
"states_visited","states_total","pairs_visited","trained_on","created","dispatcher"} or
{"kind":"dqn","episodes","parameters","transitions","gradient_steps","trained_on","created",
"dispatcher","hidden"}); RepositionOption.visits is null for the Double DQN (a network has no
visit counts); Persona.reposition = {"decision_id","from_name","to_name","to_zone","km",
"minutes","eta_min","reason"}|null; Metrics.reposition = RepositionStats {"mode","moving","started",
"arrived","interrupted","cancelled","decisions","stays","km","minutes","cost","idle_share",
"idle_min_per_hour","coverage_requests","coverage_demand","avg_pickup_km"}; tick "repositions":
[[driver_id, zone, [[lon,lat],...], arrive_t], ...]; Event kinds also "reposition",
"reposition_arrived", "reposition_stopped" (decision_id = a repositioning decision);
RepositionView {"mode","trained","model","stats","decisions"}; RepositionDecision {"id","t","clock",
"driver_id","name","group","mode","action","from_zone","from_name","to_zone","to_name","km",
"minutes","reason","state","options":[RepositionOption],"outcome","ride_id","arrive_t"};
RepositionOption {"action","zone","name","km","minutes","cost","demand","opportunity","q","visits",
"feasible","chosen"}. Control action "reposition" (value = mode); POST /api/session also takes
"reposition".
Metrics also "pay_ratio","pay_ft","pay_pt" (take-home pay per hour; "rate_*" = value).
ResultRow also "pay_ratio","pay_ft","pay_pt","pay_total"; Compare frames also "pay_ratio".
Decision {"id","t","clock","ride_id","algorithm","algorithm_name","chosen_driver_id",
          "chosen_name","candidates":[Candidate],
          "counterfactual":{"algorithm","algorithm_name","chosen_driver_id","chosen_name",
                            "candidates":[Candidate]}|null,
          "explanation":"plain sentence"}
Candidate {"driver_id","name","group","pickup_km","pickup_min","value","pay_penalty",
           "access_penalty","future","score","hours_week","rate","busy_share","chosen"}
Metrics  {"rate_ratio","rate_ft","rate_pt","rate_var","rate_within","rate_between",
          "gini_rate","util_var","idle_now","avg_wait_min","service_rate","total_value",
          "served","expired","waiting","online","busy",
          "scatter":[[hours, earnings, group, driver_id],...],
          "history":[[t, rate_ratio, rate_between, total_value],...]}
Event    {"kind":"requested"|"assigned"|"offer"|"accepted"|"declined"|"picked_up"
          |"completed"|"expired"|"cancelled",
          "ride_id","driver_id","decision_id","manual","t","clock","text"}
Compare  {"city","currency","a","b","a_name","b_name","hours":168,
          "frames":[{"h","a":{"rate_ratio","rate_between","value","served"},"b":{...}}],
          "scatter":{"a":[[[hours,earnings,group],...], ...one list every 6 h],"b":[...]},
          "summary":{"a":ResultRow,"b":ResultRow}}
Results  {"city","currency","created","rows":[ResultRow],"notes":[str],
          "research_reference":{"source","unit","rows":[{"method","total_utility",
             "rate_group_ratio","rate_var_between","rate_var","util_var"}]}|null}
ResultRow {"algorithm","name","family","total_value","rate_ratio","rate_between",
           "rate_var","gini_rate","util_var","util_adj_var","idle","service_rate",
           "served","rate_ft","rate_pt"}
Learn    {"situation":{...},"concepts":[{"id","title","text","formula"}],
          "algorithms":[{"id","name","family","how","formula","strengths","weaknesses",
                         "paper","choice","choice_name","steps":[{"title","text","rows":[{}]}],
                         "verdict"}],
          "td_demo":{...}}
Story    {"name","title","text","center":[lat,lon],"t","clock",
          "drivers":[{"id","name","group","hours","earnings","rate","busy_share","pickup_km"}],
          "rider":{"pickup":LatLon,"dropoff":LatLon},
          "decisions":{"kang":Decision,"ours":Decision},"ride_id":int|null}
```

### WebSocket `/ws`

Client sends once: `{"type":"hello","role":"rider"|"driver"|"control","driver_id":201}`
(`driver_id` only for role driver; that driver becomes `manual` while the socket is open).
Server sends:

```jsonc
{"type":"session","session":Session}           // on hello and whenever the session changes
{"type":"tick","t","clock","speed","running","algorithm",
 "drivers":[[id, lat, lon, status, bearing, group, persona], ...],  // online drivers only
 // status 1 idle, 2 to_pickup, 3 on_trip, 4 offered ; persona 1 or 0
 "rides":[[ride_id, status, plat, plon, dlat, dlon, driver_id], ...], // waiting/active only
 // status 0 waiting, 1 offered, 2 arriving, 3 on_trip ; driver_id -1 if none
 "metrics": Metrics|null,                      // at most once per second, null otherwise
 "events":[Event, ...]}                        // about 5 ticks per second
{"type":"ride","ride":Ride}                    // every change of a rider-tab ride
{"type":"persona","driver":Persona}            // about 2 per second, to that driver's tabs
{"type":"story","story":Story}                 // after POST /api/scenario/{name}
```

---

## 8. Offline results (`data/results/<city>/`)

Built by `fairfare.experiments` (phase 3) from full-week replays of the base
fleet (no personas), dispatcher on train tables, world on all trips.

* `methods.csv`: one row per algorithm, `ResultRow` columns plus every
  `ltf.metrics.Metrics` field.
* `summary.json`: `{"city","created","episodes","unit","notes":[...],
  "research_reference": {...}|null}`.
* `frames_<algo>.json`: `{"algorithm","name","hours":168,
  "frames":[{"h","rate_ratio","rate_between","value","served"}],
  "scatter":[[[hours,earnings,group],...] every 6 h], "row": ResultRow}`.
  `/api/compare` merges two of these into `Compare`.

---

## 9. Frontend

Vite + React (JavaScript) + react-router-dom + maplibre-gl + Tailwind v4,
built to `frontend/dist` and served by FastAPI at `/`. Dev server on 5173
proxies `/api` and `/ws` to 8000. **Mock mode** (`?mock=1`, or automatically
when `/api/health` fails) runs an in-browser fake backend with the same shapes,
so every screen works without the server. Map tiles: **OpenFreeMap** (OpenStreetMap
vector tiles, no key, no usage limits): light
`https://tiles.openfreemap.org/styles/positron` (Rider, Driver), dark
`https://tiles.openfreemap.org/styles/dark` (Control room); CARTO
(`basemaps.cartocdn.com/gl/voyager-gl-style/style.json`, `.../dark-matter-gl-style/style.json`)
as the second choice, then a plain background. OpenFreeMap has no search, so
place search goes through `/api/search` (Photon, OpenStreetMap data).
Routes: `/` home, `/rider`, `/driver`, `/control`, `/compare`, `/learn`, `/results`.
Rider and Driver look like a real ride app on a phone (Uber-like: clean
black/white, bold type, bottom sheets). Control room: dark full-screen
dashboard. Colours: full-time blue `#3B82F6`, part-time orange `#F97316`,
in-between violet `#8B5CF6`, FairFare accent green `#10B981`.

User test 3: Home's *Choose the dispatch rule* is a radio list of the nine rules grouped
by family (`role="radiogroup"`, label "Dispatch rule") beside a detail card
(`data-testid="rule-detail"`): the rule's `short` text, gaps, `fair_means`, `matching`,
and its offline-week numbers in the chosen city from `/api/results` (value-per-hour
PT/FT ratio, total value as a share of the best rule there, service rate), with links
to Learn and Results. The Control room has no switches; its clock
(`data-testid="sim-clock"`) says "Replaying <day of data>" and its title the local time
the session started at. The Rider home sheet shows "N free drivers within 2 km"
(any driver). The mock engine follows the same rules, in Bengaluru time (UTC+5:30);
its `wallClock` option pins the start in tests.
