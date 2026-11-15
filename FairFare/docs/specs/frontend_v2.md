# Spec: frontend update 2 - real maps, real search, spotlight (agent: frontend)

> Superseded in user test 3: the "spotlight" / "Demo focus" and "Never leave a rider
> waiting" switches, `Session.spotlight` / `guarantee` / `focus_ids`,
> `Ride.searching_among` and `Decision.spotlight` were removed. Every ride competes with
> the whole fleet and the service guarantee is always on. See `docs/CONTRACTS.md` 6.2.


The app in `FairFare/frontend` is built and tested (90 Vitest tests; read
`frontend/README.md`, then the files named below). The backend changed; the
contract is updated: read `docs/CONTRACTS.md` sections 6.2 (rules 9-10), 7 and 9.
You own only `FairFare/frontend/**`. No git. Test first (Vitest), then implement.
Keep the current visual language (Uber-like phone apps, dark control room).

## What the user saw, and why

1. "I requested a ride as a rider and it never came to the Driver tab." With 200
   simulated drivers the dispatcher almost never picked the persona on the Driver
   tab. The backend now has **spotlight** (on by default): a Rider-tab ride is
   matched only among Ramesh, Suresh and Mohan first (the rule still decides which
   of the three), `Session.suggested_pickup` is a place all of them can reach,
   `Decision.spotlight` says it happened, and the Control room can turn it off.
2. "Places I type are not found." Search only knew the bundle's ~20 places and the
   zone names. The backend now has `GET /api/search` (city places and zones first,
   then OpenStreetMap through Photon; results outside the service area come back
   with `in_area: false`) and `GET /api/reverse` (name a tapped point).
3. The user asked about OpenFreeMap. Use it for tiles (no key, no limits).
   OpenFreeMap has no search, which is why search goes through `/api/search`.

## Changes (each with tests first)

1. **Tiles** (`src/map/styles.js`): light = `https://tiles.openfreemap.org/styles/positron`,
   dark = `https://tiles.openfreemap.org/styles/dark`; if a style fails or times
   out try CARTO (current URLs), then the plain fallback. Keep the map's OSM /
   OpenFreeMap attribution visible (compact control) - the OSM licence needs it.
2. **API client** (`src/api/client.js` + mock): `search(q, city, limit)` ->
   `/api/search?q=&city=&limit=`; `reverse(lat, lon, city)` -> `/api/reverse?...`.
3. **Place search** (`src/pages/rider/PlaceSearch.jsx`): show local matches at once
   (as now), then merge `/api/search` results (debounce about 250 ms, at least 2
   characters, ignore stale answers). Rows show name, `label` (second line), a kind
   icon and the zone. Results with `in_area: false` go in a separate "Outside
   FairFare's {city} area" group, greyed out and not selectable. Show a quiet
   "Searching OpenStreetMap..." line while waiting and "Map search is offline -
   showing city places" when `online` is false. Empty result: "No place called X
   in {city}".
4. **Pick on the map**: in the Rider home/search/quote phases a tap (click) on the
   map sets the field being edited (drop-off by default; pickup when editing it):
   drop the pin, call `/api/reverse` for the name, then quote as usual.
5. **Rider defaults**: pickup defaults to `session.suggested_pickup` (fall back to the
   first place). On the home sheet, when `session.spotlight` is on, a small line
   "Demo drivers nearby: Ramesh 0.8 km - Suresh 1.4 km - Mohan 2.1 km" (straight-line
   from the tick's persona cars; skip offline ones). While searching with spotlight on:
   "Offering your ride to Ramesh, Suresh and Mohan".
6. **Decision sheet** (`src/components/DecisionSheet.jsx`): a "Spotlight" badge and
   one line "Only the three demo drivers competed for this ride" when
   `decision.spotlight`.
7. **Driver tab** (`src/pages/Driver.jsx`): when a tick event of kind `assigned` or
   `offer` has `manual: true` and `driver_id` is a *different* driver, show a toast
   "A rider's ride went to Suresh - Why?" (tap opens the Decision sheet by
   `decision_id`); this explains the rule's choice when the offer does not come
   here. Write the event filter as a pure, tested function. Give the incoming offer
   card a short attention animation.
8. **Paused banner** on Rider and Driver when `session.running` is false: "The city
   is paused" with a Play button (`control('play')`).
9. **Control room** (`src/pages/control/TopBar.jsx`): a Spotlight on/off switch
   (`control('spotlight', bool)`); in the event feed, mark rider-tab rides
   (`manual`) with a small badge.
10. **Compare and Results** now have real data for nyc, chicago and bengaluru (12
    rules each). Check both pages against the real shapes, with a city picker; keep
    headline numbers computed from the data.
11. **Mock backend parity**: `search`/`reverse` (mock places plus a few fake
    "osm" hits and one `in_area: false` example), `Session.spotlight` and
    `suggested_pickup`, `Decision.spotlight`, and spotlight dispatch among the
    personas. Update the contract key lists in `src/api/contract.js` and their test.

## Checking with the real backend

Build (`npx vite build`), then start the real server on a spare port as a
background process from `FairFare/backend`:
`../.venv/bin/uvicorn fairfare.api.app:app --port 8765` (it serves `frontend/dist`;
give it about 10 s to warm up). Take headless Chrome screenshots of `/`, `/rider`,
`/driver?id=200`, `/control`, `/compare`, `/learn`, `/results` at 1440x900 (and the
Rider at 430x900), open them and fix what looks wrong. Exercise the flow: book a
ride from the suggested pickup and confirm it reaches a persona (the Driver tab
for that persona shows the offer). Stop the server when done. Port 8000 and 4173
may already be in use by the user: do not stop those processes.

## Done when

`npm test` green, `npm run build` clean, screenshots checked, and a short report:
what changed, test counts, screenshots looked at, anything you had to interpret.
