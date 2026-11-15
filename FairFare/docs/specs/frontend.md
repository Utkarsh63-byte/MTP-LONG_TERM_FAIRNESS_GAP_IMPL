# Spec: FairFare web app (agent: frontend)

Read first: `docs/CONTRACTS.md` **sections 7 and 9 in full** (every REST/WS shape;
the backend is being built in parallel against the same file), and
`docs/specs/engine_api.md` sections 3-4 for behaviour (offers, statuses, timing).

You own only `FairFare/frontend/**`. Do not touch any other folder, do not run git.
You may `npm install` packages inside `FairFare/frontend` (Node 22, npm 10 are
installed). No API keys anywhere.

## Who it is for

An M.Tech student presents their thesis on **fair ride-hailing dispatch** by screen
sharing a laptop: three browser tabs side by side - **Rider** (a phone ride app),
**Driver** (a phone driver app, playing persona Ramesh, Suresh or Mohan) and the
**Control room** (dark live dashboard). The panel must see a request go from the
Rider tab, the offer pop up on the Driver tab, and the decision and fairness numbers
move in the Control room. It must look like a real, polished product: Uber-like,
clean, bold, calm motion. Simple, not cluttered, but perfect.

Name **FairFare**, tagline **"Every hour counts"**. Colours: full-time blue
`#3B82F6`, part-time orange `#F97316`, in-between violet `#8B5CF6`, accent green
`#10B981`; black/white UI for phone screens; near-black (`#0B0F14`) dashboard.

## Stack

Vite + React 18/19 (JavaScript, no TypeScript) + react-router-dom + maplibre-gl +
Tailwind CSS v4 (`@tailwindcss/vite`) + Vitest + @testing-library/react + jsdom.
Icons: `lucide-react`. Font: Inter via `@fontsource-variable/inter` (bundled, works
offline). Charts: small hand-written SVG components (sparkline, line chart, scatter,
bar) so they look crisp and stay light; no heavy chart library. `vite.config.js`
proxies `/api` and `/ws` (ws: true) to `http://localhost:8000`. `npm run build`
writes `dist/`; `npm test` = `vitest run`.

## Data layer (`src/api/`)

* `client.js`: REST helpers for every endpoint in CONTRACTS 7 and a WebSocket
  client (`connect(role, driverId)`) with auto-reconnect, sending the hello, and an
  event emitter for `session`, `tick`, `ride`, `persona`, `story`.
* `mock.js`: **mock backend** with the same interface, used when `?mock=1` or when
  `/api/health` fails (show a small "Demo mode" pill). It simulates a small city
  (use a fixed Bengaluru-like layout: about 30 zones, 15 places, 60 cars moving on
  L-shaped paths, requests appearing, personas Ramesh/Suresh/Mohan with offers that
  wait 15 s for Accept, rides with the full status flow, metrics that drift, a
  Decision with candidates and counterfactual, Compare frames for 168 hours,
  Results rows, a Learn payload) so every screen is fully demoable offline.
  Shapes must match CONTRACTS 7 exactly (write a test that checks the mock's
  payload keys against a list taken from the contract).
* A small store (React context + `useSyncExternalStore` or a tiny hook) keeps the
  latest session, tick (drivers, rides, metrics), personas and rides.
* Smooth motion: ticks arrive at about 5 Hz; interpolate car positions between ticks
  with `requestAnimationFrame` so cars glide.

## Map (`src/map/`)

A shared `<CityMap>` on maplibre-gl: light style (voyager) for Rider/Driver, dark
(dark-matter) for the Control room (CONTRACTS 9 URLs; if the style fails to load,
fall back to a plain background colour and still draw the layers). Layers from
GeoJSON sources updated per frame: zones (very light fill + thin outline, from
`/api/city/{id}/geo`), cars (symbol layer with a small top-down car icon drawn on a
canvas, rotated by bearing, coloured by group in the Control room; neutral black
cars in the Rider app), personas (larger, with a name label), waiting requests
(pulsing dots), the active route (thick black line on Rider/Driver, coloured on
Control), pickup/drop-off pins. Fit to the city `center`/`zoom`.
In jsdom tests mock maplibre-gl.

## Screens (routes)

* `/` **Home**: hero with the FairFare wordmark and tagline, one sentence on what it
  shows, city picker (cards from `/api/cities`: name, country, real/synthetic badge,
  drivers, zones), algorithm picker (from `/api/algorithms`, grouped by family:
  apps / paper / yours / new), "Start live demo" (POST `/api/session`), then three
  big buttons opening **Rider**, **Driver**, **Control room** in new tabs
  (`target="_blank"`), and links to Compare, Learn, Results. Show the city's
  `limitations` in a small "About this data" disclosure.
* `/rider` **Rider app** in a phone frame (about 390 x 844, rounded, centred on a
  soft background; full screen on narrow windows). Full-bleed light map with nearby
  cars. Bottom sheet: "Where to?" search over places and zone names (pickup defaults
  to a busy place, editable); quote card (fare, pickup ETA, trip minutes, km,
  traffic badge when `traffic_factor` > 1.15); "Request FairFare" button; searching
  state with a radar pulse; driver card when assigned (avatar initials, name, rating,
  car, colour, plate, ETA countdown), live car on the map, "Why this driver?" opens
  the Decision sheet (candidates table: name, group dot, pickup, pay per hour so
  far, hours, score bars split into value / pay penalty / access penalty / future;
  the plain explanation; the counterfactual "The old rule would have chosen X");
  on trip state; completed state with fare and a 5-star rating; cancel button.
  Follows the ride over WS `ride` messages (poll `/api/rides/{id}` as a fallback).
* `/driver` **Driver app** (phone frame, dark map or light, Uber Driver feel):
  persona switcher (Ramesh / Suresh / Mohan, from `/api/drivers/personas`, choice
  kept in the URL `?id=`), big round GO / Offline button, earnings header (today,
  this week, pay per hour versus fleet full-time and part-time averages), map
  with own car and route. Offer card slides up with a sound-free pulse, countdown
  ring (15 s, from `expires_in_s`), pickup and drop-off names, km/min, "You earn",
  Accept / Decline. Then to-pickup and on-trip states with progress, then a trip
  summary toast with the earning. A "My week" sheet: hours, earnings, trips, busy
  share, rate compared with the fleet, recent trips list. Connect WS with
  `role: "driver", driver_id` so offers wait for this tab.
* `/control` **Control room** (dark, full screen, no phone frame): large map with all
  cars coloured by group, personas labelled, waiting requests pulsing, fresh
  assignments drawn as short-lived lines. Top bar: city, simulated clock (big),
  algorithm switcher, play/pause, speed (1x 5x 10x 30x 60x), traffic and surge
  controls, story buttons (Ramesh or Suresh?, Rush hour, Mohan waiting). KPI tiles:
  PT/FT pay-per-hour ratio (1.00 = fair, colour-coded), between-group variance,
  service rate, average wait, total value, online / busy / idle. Charts: ratio over
  time (from `metrics.history`), scatter of hours vs earnings per driver coloured by
  group (personas highlighted). Event feed (newest first) with "why" links opening the
  Decision panel. Story overlay: title, text, the two decisions side by side
  (old rule vs FairFare), and fly the map to the story's centre.
* `/compare` two algorithms side by side (default `kang` vs `ours`, pickers),
  a week timeline slider 0-168 h with play, two animated scatters (hours vs
  earnings per driver, a frame every 6 h), line charts of `rate_ratio` and
  `rate_between` for both over the week, and the summary table. Clear headline:
  "Pay per hour, part-time / full-time: 1.54 -> 0.97" from the data.
* `/learn` algorithm guide for the student: concept cards (from `/api/learn`
  `concepts`), then one card per algorithm with how it works, the formula
  (monospace), strengths/weaknesses, the worked example (`steps` with their
  rows as small tables) and the verdict; the situation summary at the top
  (Ramesh / Suresh / Mohan). Include the TD demo. Make it pleasant to read
  (max-width prose, good typography).
* `/results` per-city table of all algorithms (from `/api/results/{city}`), bar
  charts for rate_ratio (with a line at 1.0), rate_between and total_value,
  family colours, notes and the research reference (NYC) labelled as the thesis's
  numbers in distance units.

Every number shown comes from the API (or the mock); format money with the
session/city currency (`$` or `₹`), hours with one decimal, ratios with two.
Handle loading (skeletons), errors (inline message + retry), and `Session.loading`.

## Tests (`src/**/*.test.jsx`, Vitest)

Formatting helpers; the store reducer; mock backend (ride status flow, offer
timeout, shapes = contract keys); API client (fetch mocked) builds the right URLs
and bodies; each page renders without crashing in mock mode (maplibre mocked) and
shows its key elements (Rider: "Where to?"; Driver: persona names and GO; Control:
KPI labels; Compare/Learn/Results: headings); Decision sheet renders candidates.

## Done when

`npm test` green, `npm run build` succeeds (no warnings that matter), `dist/` exists,
and you report the component list and anything in the contract you had to interpret.
Take care over the visual quality: spacing, type scale, shadows, motion, empty states.
