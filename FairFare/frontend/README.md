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
| `/rider` | Rider app (phone frame): Where to? (city places at once, then OpenStreetMap via `/api/search`), tap the map to drop a pin (`/api/reverse`), quote, request, driver card, "Why this driver?" |
| `/driver?id=…` | Driver app (phone frame) for Ramesh, Suresh or Mohan: GO / Offline, offers with a 15 s ring, a toast when a rider's ride went to another driver |
| `/control` | Control room (dark): live map, KPIs, charts, events (Rider tab / Driver tab badges), stories, Spotlight switch |
| `/compare` | Two rules over the offline week (`?city=&a=&b=`) |
| `/learn` | Algorithm guide from `/api/learn` |
| `/results` | All rules per city from `/api/results/{city}` |

## Demo mode

Add `?mock=1`, or just open the app without the server: when `/api/health`
does not answer, every tab runs an in-browser city (`src/api/mock*.js`) with
the same REST and WebSocket shapes, and shows a "Demo mode" pill. Each tab runs
its own simulated city. In demo mode `window.__fairfareMock` is the mock
backend, e.g. `__fairfareMock.control('speed', 60)`.

## Spotlight, maps and search

- **Spotlight** (on by default, Control room switch): a Rider-tab ride is matched
  among the three demo drivers first, so it reaches a Driver tab. The Rider's
  pickup defaults to `Session.suggested_pickup`; the home sheet lists how far the
  demo drivers are; decisions made this way carry a "Spotlight" badge.
- **Tiles**: OpenFreeMap (positron / dark), then CARTO, then a plain background
  (`src/map/styles.js`). The OpenStreetMap attribution stays visible above the
  bottom sheets.
- **Tests** never download basemaps (`src/test/setup.js`). `src/test/fixtures/`
  holds payloads saved from the real server (`/api/compare`, `/api/results`,
  `/api/cities`) that Compare and Results are tested against.

## Layout

- `src/api/` REST + WebSocket client (`client.js`), contract key lists
  (`contract.js`), store (`store.js`), React hooks (`backend.jsx`), mock backend
- `src/map/` `CityMap` (maplibre), car icons, smooth motion between ticks
- `src/charts/` small SVG charts (line, scatter, bars, sparkline)
- `src/components/` shared UI (phone frame, decision sheet, score bars, …)
- `src/pages/` the seven screens
