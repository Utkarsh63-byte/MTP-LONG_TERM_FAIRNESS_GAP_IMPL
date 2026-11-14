# FairFare web app

Vite + React + maplibre-gl + Tailwind CSS v4. Built to `dist/`, which the
FastAPI server serves at `/` (see `docs/CONTRACTS.md` section 9).

```sh
npm install
npm test            # vitest run (no watch)
npm run build       # writes dist/
npm run dev         # http://localhost:5173, proxies /api and /ws to :8000
npx vite preview    # serve dist/ on :4173
```

## Pages

| route | what |
|---|---|
| `/` | Home: city and rule pickers, start the live session, open the three tabs |
| `/rider` | Rider app (phone frame): Where to? (city places at once, then one ranked list from `/api/search`; pickups only inside the area, drop-offs also outside it up to the server's limit), tap the map to drop a pin (`/api/reverse`, same rules), popular destinations from the pickup (`/api/suggestions`), quote, request, driver card, "Why this driver?" |
| `/driver?id=…` | Driver app (phone frame) for any driver: `[Ramesh] [Suresh] [Mohan] [All ▾]`, the fourth opens "Choose a driver" (`/api/drivers`, search and filters); GO / Go offline, offers with the session's countdown ring, pay on every screen, a toast when a rider's ride went to another driver |
| `/control` | Control room (dark): live map, KPIs (value and take-home pay per hour, PT ÷ FT), charts, events (Rider tab / Driver tab badges), stories, "Demo focus" and "Never leave a rider waiting" switches |
| `/compare` | Two rules over the offline week (`?city=&a=&b=`) |
| `/learn` | Algorithm guide from `/api/learn` |
| `/results` | All rules per city from `/api/results/{city}` |

## Demo mode

Add `?mock=1`, or just open the app without the server: when `/api/health`
does not answer, every tab runs an in-browser city (`src/api/mock*.js`) with
the same REST and WebSocket shapes, and shows a "Demo mode" pill. Each tab runs
its own simulated city. In demo mode `window.__fairfareMock` is the mock
backend, e.g. `__fairfareMock.control('speed', 60)`.

## Pay and value, demo focus, maps and search

- **Pay vs value** (CONTRACTS 6.2 rule 11): *pay* is what a driver takes home
  (`driver_share` x fare: `Offer.earn`, `Persona.week/today`, `Metrics.pay_*`);
  *value* is the rule's dispatch score (trip worth minus the empty drive:
  `Offer.dispatch_value`, `Candidate.rate`, `Metrics.rate_*`). Driver screens show
  pay only; value is never labelled pay or earnings.
- **Demo focus** (the `spotlight` switch, on by default): a Rider-tab ride is matched
  first among the focus drivers, the three demo drivers plus any driver open in a
  Driver tab (`Session.focus_ids`); `Ride.searching_among` names them while the Rider
  waits. The Rider's pickup defaults to `Session.suggested_pickup`; decisions made
  this way carry a "Demo focus" badge.
- **Never leave a rider waiting** (`guarantee`, on by default): when the rule would
  let a ride wait, it goes to the rule's best-ranked free driver in reach; a Rider-tab
  ride nobody can reach gets a pickup radius that grows each minute.
- **Tiles**: OpenFreeMap (positron / dark), then CARTO, then a plain background
  (`src/map/styles.js`). The OpenStreetMap attribution stays visible above the
  bottom sheets.
- **Tests** never download basemaps (`src/test/setup.js`). `src/test/fixtures/`
  holds payloads saved from the real server (`/api/compare`, `/api/results`,
  `/api/cities`) that Compare and Results are tested against, and
  `server_keys.json`, the server's own key sets, that `src/api/contract.js` is
  checked against.

## Layout

- `src/api/` REST + WebSocket client (`client.js`), contract key lists
  (`contract.js`), store (`store.js`), React hooks (`backend.jsx`), mock backend
- `src/map/` `CityMap` (maplibre), car icons, smooth motion between ticks
- `src/charts/` small SVG charts (line, scatter, bars, sparkline)
- `src/components/` shared UI (phone frame, decision sheet, score bars, …)
- `src/pages/` the seven screens
