# Spec: replay, live engine and the FastAPI server (agent: engine)

Read first: `docs/CONTRACTS.md` **sections 0, 3, 4, 6, 7 in full** (the engine and API
must return exactly those shapes, the frontend is being built against them in
parallel), `backend/fairfare/sim/adapter.py` (`load_runtime`, `CityRuntime`),
`backend/fairfare/algorithms/registry.py` (`make_policy`, `resync`, `explain`,
`FleetState`), `backend/fairfare/bundle.py` (`CityBundle`: zones, places, nodes,
meta), research code (read-only): `../ltf/sim/env.py` (**the reference for replay**),
`../ltf/utility.py`, `../ltf/metrics/fairness.py`, `../ltf/sim/timeline.py`.

You own only: `backend/fairfare/engine/*.py` (replay.py, geometry.py, live.py and
any helpers), `backend/fairfare/api/*.py` (app.py and helpers), and the tests
`backend/tests/test_replay.py`, `test_geometry.py`, `test_live.py`, `test_api.py`.
Do not edit other files (describe needed changes in your report), do not run git,
do not pip install (fastapi, uvicorn, websockets, httpx, pytest are installed).
Tests first: write each test file, run it red, then implement until green.
Tests use the tiny city: fixtures `tiny_bundle_path` / `tiny_bundle` in
`tests/conftest.py`; a runtime is
`load_runtime("tiny", bundle_path=tiny_bundle_path, models_dir=tmp, personas=True)`;
learned rules need `allow_untrained=True` or a quick
`training.train_city(bundle_path=..., models_dir=tmp, episodes=2)`. Mark tests that
take over about 20 s `@pytest.mark.slow`. The real NYC bundle and models exist
(`data/bundles/nyc`, `data/models/nyc`) for a final manual check.

## 1. `engine/replay.py`

`run_replay(scenario, policy, dispatch_utility=None, method="", stop_slot=None,
record_hours=False) -> EpisodeResult` exactly as CONTRACTS 6.1. Mirror
`Environment.run` line by line (same RNG-free order of operations, same capacity
rule, same `n_servable`, same `observe` hook). Test: for greedy_eff, greedy, laf,
reassign and an untrained `ours`, `run_replay(sc, p)` equals
`Environment(sc).run(p2)` (fresh policy objects) on every EpisodeResult array;
with a `dispatch_utility` built on different tables the credited utilities equal the
world utility of the chosen pairs; `stop_slot` state is consistent (node of a
driver = dropoff of `last_assign`, `busy_until` matches); `record_hours` gives 168
entries for a full week.

## 2. `engine/geometry.py`

Point-in-polygon (ray casting; Polygon and MultiPolygon with holes), zone lookup
for a lat/lon (polygon containing it, else nearest centroid), deterministic random
point inside a zone (rejection sampling in the polygon's bbox, seeded, fall back to
the centroid), L-shaped path between two points in the street-grid frame rotated by
`grid_rotation_deg` (two legs; straight line if the points are very close), length,
position and bearing at a fraction of the path. Tests for each.

## 3. `engine/live.py` - `LiveEngine`

Interface and rules: CONTRACTS 6.2 (read it twice). Additional detail:

* **Start.** `start_t = runtime.demo_start_t` by default (user test 3: a live session's
  runtime starts at the city's local time, `adapter.load_live_runtime`; tests use the
  fixed day 4 at 18:00). Warm start:
  `run_replay(runtime.scenario, policy, runtime.dispatch_utility, stop_slot=slot)`
  with the session's algorithm, then convert to continuous state: per driver
  `cum_utility`, `busy_slots`, `n_trips`, node; drivers still busy are placed
  mid-trip on their last assignment (pickup done or not, from `assign_slot` and
  travel times), with drop-off at `busy_until * 300`. Earnings so far (for display)
  = `cum_utility` from the replay. Requests before `start_t` are history; requests
  from `start_t` on are queued.
* **State per driver** (numpy arrays over all n drivers incl. personas): online flag,
  status, node, position (lat, lon, bearing), current path and its start/end times,
  busy-until time, `cum_utility` (fairness, at assignment), `earned` (display, at
  drop-off; seeded from the warm start), `busy_slots`, `online_seconds` so far,
  `n_trips`, offer id, ride id, manual flag, online override (None / True / False).
  Persona "today" = since 00:00 of the current simulated day.
* **Time step.** `step(sim_seconds)` processes, in time order: arrivals, shift
  changes (slot boundaries), dispatch rounds (every 30 s boundary), pickups,
  drop-offs, expiries. `advance(real_dt)` = `step(real_dt * speed)` when running,
  plus offer timeouts measured with the injected `clock` (real seconds). Make sure a
  large step (speed 60, 0.2 s real = 12 s sim; tests may step an hour) processes
  every event exactly once and in order.
* **Dispatch round.** Build `ltf.sim.env.SlotContext` with `t` = current slot,
  `profile = timeline.profile[slot]`, waiting rides as rows (req_o/req_d = zone ids),
  available drivers as columns (`drv_idx` = global driver ids, `drv_node`), `utility`,
  `occupancy`, `feasible` from `runtime.dispatch_utility` (declined pairs and
  pickups beyond `max_pickup_km` infeasible), `cum_utility` (fairness),
  `busy_slots`, `online_so_far` (slots), `n_trips`, `group`, `online_total`
  (scheduled week slots). `registry.resync(policy, FleetState(...))`, take
  `registry.explain` for each row, then `policy.assign(ctx)`; apply valid pairs
  (feasible, one per row and column). Also resync and explain with the shadow
  counterfactual policy (`kang`, or `ours` when the session runs `kang`; if its
  model is missing, counterfactual = null).
* **Policies** come from `registry.make_policy(algo_id, runtime.cfg,
  runtime.scenario, models_dir=runtime.models_dir, allow_untrained=...)` and are
  `reset(runtime.scenario)` once; `set_algorithm` builds the new policy, resets it,
  and resyncs it to the current state (history is kept).
* **Rider-tab rides** (`request_ride`): `manual=True`, fare from the tariff
  (`max(min_fare, base + per_km*km + per_min*min) * surge_factor`), km =
  `dist[o, d]` (for o == d use max(intra[o], 1.3 * straight-line km)), minutes =
  `tau[o, d, p] * traffic`. Status flow searching -> (offered) -> arriving -> on_trip
  -> completed; or cancelled / expired. `route` = the current leg's path.
  `eta_min` while arriving = minutes until pickup; while on_trip = until drop-off.
* **Decisions**: `Candidate` rows from the explain output plus names, group,
  pickup km/min, `hours_week` (online hours so far), `rate` (fairness earnings per
  hour so far), `busy_share`, `chosen`. Keep the top 8 by score, always keep the
  chosen driver and any persona. `explanation` is one plain sentence built from the
  numbers (who was chosen, their pay per hour so far, and the main reason versus
  the runner-up: value, pay penalty, access penalty or future value).
* **Events**: `text` short and human, e.g. "Ramesh K. picked up ride #812 at
  Times Square".
* **Metrics**: CONTRACTS 7 `Metrics`. Use `ltf.metrics.decompose_variance` and
  `gini` for rate statistics over drivers with >= 2 h online so far; `rate_ratio` =
  mean rate of part-time / full-time. `scatter` = online-ever drivers
  `[hours, earnings, group, id]`. `history` point every 10 simulated minutes (keep
  the last 1,000).
* **Stories** (`story(name)`), computed from live state, never scripted numbers:
  `ramesh-or-suresh` (was `friday-6pm`): rider request at the place nearest to Ramesh
  and Suresh (both start a fresh shift at the session start); compute what `kang` and
  `ours` would choose on
  the same snapshot (resynced shadow policies) and create the real ride; text built
  from their hours, earnings and rates. `rush-hour`: `traffic` 1.6 and `surge` 1.5,
  a long cross-town request, decisions for both rules. `mohan-waiting`: a request
  near Mohan (idle in a quiet zone), decisions for both rules, text says how long he
  has been idle. If a needed policy model is missing, use `allow_untrained` and say
  so in the text.

Tests (`tests/test_live.py`, tiny city): warm start state equals the replay up
to `start_t`; arrivals queue and dispatch only on 30 s boundaries; a request expires
after 900 s with no driver (120 s since user test 4, CONTRACTS 6.2 rule 1); a rider ride goes searching -> arriving -> on_trip ->
completed with consistent times and its fare follows the tariff; cancel works; a
driver is never on two trips; `earned` increases at drop-off and `cum_utility` at
assignment; manual persona: offer appears, accept starts the trip, decline returns
the ride to waiting and excludes that driver, timeout (fake clock +16 s) declines;
`set_online(False)` while busy finishes the trip then goes offline; shift start puts
an idle driver at home; `set_algorithm` keeps cum earnings and decisions; every
Decision's candidate scores match `registry.explain`; tick/metrics/session/persona
shapes have every contract key; large `step(3600)` equals 120 steps of 30 s
(same served count and earnings); stories return two decisions.

## 4. `api/app.py` - FastAPI

`create_app(cities=None, results_dir=None, start_engine=True, default_city=None,
tick_hz=5.0) -> FastAPI`; module-level `app = create_app()` (must not crash when no
bundle exists: then `/api/cities` is `[]` and session endpoints return 503).
`cities` maps city id -> `{"bundle_path", "models_dir"}`; default = every
`paths.CITY_IDS` entry whose `data/bundles/<id>/meta.json` exists. Default city:
env `FAIRFARE_CITY`, else the first available of bengaluru, chicago, nyc that has
trained models, else the first available. Runtimes are cached per city.

* REST endpoints and shapes: CONTRACTS 7, every row of the table. `/api/learn`
  imports `fairfare.algorithms.learn` lazily (503 with a plain message if it does
  not exist yet). `/api/compare` and `/api/results` read
  `results_dir/<city>/frames_<algo>.json`, `methods.csv`, `summary.json`
  (CONTRACTS 8; 404 with a message if missing).
* Session building (warm start) runs in a worker thread (`asyncio.to_thread`) with
  `Session.loading = true` meanwhile; the previous engine keeps serving until the new
  one is ready.
* A background task (when `start_engine`) calls `engine.advance(real_dt)` about
  `tick_hz` times per second and broadcasts over `/ws`: `tick` (metrics at most once
  per second), `ride` for each changed rider-tab ride, `persona` to driver clients
  (about 2 per second), `session` on changes, `story` after a story POST.
* WebSocket hello per CONTRACTS 7; a driver client makes that driver `manual` until
  its last socket closes. Send a `session` message right after hello.
* Static: serve `paths.FRONTEND_DIST` (assets + SPA fallback to index.html for
  non-`/api`, non-`/ws` paths) when it exists; otherwise `/` returns a small HTML page
  saying the frontend is not built (with the build command). CORS open for
  `http://localhost:5173` (Vite dev).
* Run command for the README: `cd FairFare/backend && ../.venv/bin/uvicorn
  fairfare.api.app:app --port 8000`.

Tests (`tests/test_api.py`, `fastapi.testclient.TestClient`, tiny city,
`start_engine=False` and driving time through the engine): every endpoint returns
the contract keys; session reset and every control action; quote -> ride ->
completes after stepping time; offers accept/decline over REST; decisions endpoint;
compare/results 404 then 200 with small fixture files you write in tmp; WebSocket:
hello -> session message, then a tick after you trigger a broadcast; driver hello
marks manual and closing clears it; SPA fallback serves index.html from a temporary
dist folder.

## Done when

All four test files green, whole suite green (`pytest tests -q -m "not slow"`), and
a manual check on NYC: `load_runtime("nyc")` + `LiveEngine(rt, "ours")` warm start time,
then step 1 simulated hour at speed 10 and report rides served, expiries, the
PT/FT rate ratio, and the time per `tick()` call (should be well under 50 ms).
Report anything in the contract you had to interpret.
