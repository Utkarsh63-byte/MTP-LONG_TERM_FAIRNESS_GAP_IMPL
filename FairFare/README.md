# FairFare - *Every hour counts*

A live ride-hailing city built on the MTP thesis (an extension of Kang et al.,
"Long-term Fairness in Ride-Hailing Platform", ECML PKDD 2024). The dispatcher is
fair to **pay per hour**, not just weekly totals. You book a ride as a rider, drive
as Ramesh, Suresh or Mohan, and watch every decision and fairness number move in
the control room.

It reuses the research code (`../ltf`, read-only) for every number: utility,
fairness trackers, the learned MOMAQL value tables and the metrics.

## Start

```sh
cd FairFare
scripts/run.sh                       # http://localhost:8000
FAIRFARE_CITY=bengaluru scripts/run.sh   # start in another city (nyc, chicago, bengaluru)
```

Open three tabs side by side: **Rider** `/rider`, **Driver** `/driver?id=200`
(201 Suresh, 202 Mohan), **Control room** `/control`. The home page `/` has the
city and rule pickers; **Compare**, **Learn** and **Results** are in the top menu.

## The three-tab demo (about 5 minutes)

1. **Home**: keep New York City (the thesis scenario; its test week starts on a
   Friday, so the demo evening is a Tuesday 18:00) or pick Chicago / Bengaluru
   (Friday 18:00), choose the rule *FairFare*, then *Start live demo*.
2. **Rider tab**: the pickup is already set to a place all three demo drivers can
   reach. Search any place (city places first, then OpenStreetMap), or tap the map.
   Request the ride.
3. **Driver tab**: the offer pops up with a 15-second ring and "You earn" (trip
   value minus the empty drive). Accept it. If the rule chose another demo driver,
   this tab says so: "A rider's ride went to Suresh · Why?".
4. **Rider tab**: *Why this driver?* shows every candidate's score, split into
   value, pay penalty, access penalty and future value, plus what the old rule
   would have done.
5. **Control room**: switch the rule to *Old rule: Kang et al.* and book again:
   the ride goes to a different driver. Watch the *PT / FT pay per hour* tile
   (1.00 = fair). The story buttons (*Friday 6 pm*, *Rush hour*, *Mohan waiting*)
   set up the thesis's examples on the live state.
6. **Compare**: the whole offline week, old rule vs FairFare, hour by hour.

**Spotlight** (on by default, switch in the Control room): rides from the Rider
tab are matched among the three demo drivers first, so a Driver tab can receive
them; the rule still decides which of the three. Without it, 200 simulated drivers
compete and a Driver tab rarely gets the presenter's ride. Background rides always
use the whole fleet.

## Cities

| city | data | drivers | notes |
|---|---|---|---|
| New York City | NYC TLC yellow taxis, March 2016 (the thesis data) | 200 simulated (no driver id in the data) | runs exactly the research scenario; day 4 is a Tuesday |
| Chicago | City of Chicago Taxi Trips, March 2019 | 200 real schedules inferred from Taxi ID | a taxi is treated as one driver |
| Bengaluru | **synthetic** (no public trip-level data exists for Indian cities) | 200 generated | 48 real neighbourhoods; demand, traffic and fares are modelled |

Each city's limitations are listed under *About this data* on the home page.

Two things worth knowing before presenting outside New York:

* **Chicago**: the learned value table (both the old rule and FairFare use one)
  rates Ramesh's home zone, Near North Side, so highly that moving him almost never
  pays off ("future value" about -19). He gets 1 trip in his first 54 hours. Offline, 3 of
  the 164 drivers with 20+ hours earn under 10% of the fleet's pay per hour under
  FairFare (hours-weighted Nash: 0). The group ratio is still 1.00. This comes from the
  research method's weak within-group weight, not from the app.
* **Bengaluru** (synthetic): evening jams make evening hours worth less, so
  part-timers start the week behind (PT/FT 0.71 under FairFare at the demo hour) and
  catch up by Sunday (1.03).

## Results (offline week, 12 rules, `data/results/`)

PT / FT pay per hour at the end of the test week (1.00 = equal pay per hour):

| | Old rule (Kang et al.) | FairFare | value given up |
|---|---|---|---|
| New York City | 1.58 | 0.97 | 2.5% |
| Chicago | 2.31 | 1.00 | 4.6% |
| Bengaluru (synthetic) | 1.25 | 1.03 | 19.6% |

The dispatcher only sees travel tables built from trips before the test week;
outcomes use tables from every trip. All 12 rules, with between-group variance,
service rate and more, are on the **Results** page and in the handbook.

## Algorithm handbook

`docs/handbook/FairFare_Algorithm_Handbook.pdf` (and `.docx`): every rule with
intuition, formula, pseudo-code, a computed worked example (Ramesh, Suresh and
Mohan), results per city, limitations and a 36-question drill. Rebuild with
`cd backend && ../.venv/bin/python -m fairfare.handbook.make`.

## Maps and search

Map tiles come from [OpenFreeMap](https://openfreemap.org) (OpenStreetMap vector
tiles, no key, no usage limits), with CARTO as a fallback. OpenFreeMap has no
search, so place search uses [Photon](https://photon.komoot.io) (OpenStreetMap
data) through `/api/search`, inside the city's box first; places outside the
service area are shown as such instead of "not found". Search results are cached
and short queries never leave the server. Without internet the map falls back to a
plain background and search to the city's own places.

## Build the data from scratch

```sh
cd FairFare/backend
../.venv/bin/python -m fairfare.cities build nyc        # from ../cache (read-only), seconds
../.venv/bin/python -m fairfare.cities build chicago    # downloads ~290 MB once (about 6 min)
../.venv/bin/python -m fairfare.cities build bengaluru  # synthetic, seconds
../.venv/bin/python -m fairfare.training all            # about 8 min for the three cities
../.venv/bin/python -m fairfare.experiments all         # offline results, seconds
```

## Tests

```sh
cd FairFare/backend && PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/python -m pytest tests -q -m "not slow"
cd FairFare/frontend && npm test
../.venv/bin/python ../scripts/e2e_check.py --port 8000     # against a running server
node scripts/screenshots.mjs http://127.0.0.1:8000 docs/screenshots
```

A session fixture fails the backend run if any file in the research folder changes.

## Layout

```
backend/fairfare/   bundle.py (city bundles), cities/, sim/ (adapter, personas),
                    algorithms/ (registry, new rules, Learn content), engine/ (replay, live),
                    api/ (FastAPI + WebSocket), geocode.py, training.py, experiments.py, handbook/
frontend/           Vite + React + maplibre-gl + Tailwind (mock mode: add ?mock=1)
data/               bundles/, models/, results/ (raw downloads are git-ignored)
docs/               CONTRACTS.md (every shape), specs/, handbook/, screenshots/
```

## Troubleshooting

* *Port 8000 is busy*: an older server is running; stop it or use `PORT=8001 scripts/run.sh`.
* *A ride stays "searching"*: check the clock is running (Play in the Control room)
  and that a demo driver is online; after 60 s the whole fleet competes for it.
* *The week ended*: the live week stops on Sunday 24:00; *Start live demo* on the
  home page resets the city to Friday 18:00.
