# FairFare - *Every hour counts*

A live ride-hailing city built on the MTP thesis (an extension of Kang et al.,
"Long-term Fairness in Ride-Hailing Platform", ECML PKDD 2024). The dispatcher is
fair to **value per hour**, not just weekly totals. You book a ride as a rider, drive
as Ramesh, Suresh, Mohan or any other driver, and watch every decision and fairness
number move in the control room.

It reuses the research code (`../ltf`, read-only) for every number: utility,
fairness trackers, the learned MOMAQL value tables and the metrics.

## Start

```sh
cd FairFare
scripts/run.sh                       # http://localhost:8000
FAIRFARE_CITY=bengaluru scripts/run.sh   # start in another city (nyc, chicago, bengaluru)
```

Open three tabs side by side: **Rider** `/rider`, **Driver** `/driver?id=200`
(201 Suresh, 202 Mohan, or *All* to pick any driver), **Control room** `/control`.
The home page `/` has the city and rule pickers; **Compare**, **Learn** and
**Results** are in the top menu.

## The clock: the city's local time, on real trip data

Every session starts at the city's **local time right now** (New York, Chicago or
Bengaluru time). It is mapped onto the same weekday and time of day in the city's
two weeks of trip data, inside a 7-day window that already holds the 5 to 6 days
before it: the week so far is replayed with the chosen rule before the session
opens, so every driver starts with real hours, trips, value and pay. *Restart live
demo* starts again from the new local time. The Control room clock says which day
of data it is replaying ("Replaying Sun 27 Mar 2016"). The offline Compare and
Results pages keep the fixed test week.

Ramesh, Suresh and Mohan start a fresh shift at that moment, at home and close
together. Ramesh has 40 hours behind him (full-time, about 48 a week), Suresh 9
(part-time, about 14), Mohan 10 (part-time, about 16, including a 6-hour shift that
ended 2 hours before the start).

## The three-tab demo (about 5 minutes)

1. **Home**: keep New York City (the thesis data) or pick Chicago / Bengaluru. In
   *Choose the dispatch rule*, the card on the right says what the selected rule
   calls fair, how it matches, which thesis gaps it closes and what it did in the
   city's offline week. Keep *FairFare*, then *Start live demo*.
2. **Rider tab**: the pickup is set next to the drivers open in a Driver tab. Search
   any place (city places first, then OpenStreetMap), or tap the map. Request.
3. **Driver tab**: if the rule picks this driver, the offer pops up with a 15-second
   ring and "You earn": the driver's pay, 75% of the fare (80% in Bengaluru). Accept
   it. If the rule picked someone else, this tab says so: "A rider's ride went to
   Suresh · Why?". Every ride competes with the whole fleet, so this happens often.
4. **Rider tab**: *Why this driver?* shows every candidate's score, split into
   value, pay penalty, access penalty and future value, plus what the old rule
   would have done.
5. **Control room**: switch the rule to *Old rule: Kang et al.* and book again.
   Watch *Per hour, part-time ÷ full-time*: value (the thesis measure) and
   take-home pay, 1.00 = equal. The story buttons (*Ramesh or Suresh?*, *Rush hour*,
   *Mohan waiting*) ask both rules about one new ride on the live state.
6. **Compare**: the whole offline week, old rule vs FairFare, hour by hour.

**How rides are matched.** Every 30 seconds the rule sees every waiting ride and
every free driver within reach, Rider-tab rides included; nobody is favoured. A
rule may decline every pairing (every score at or below zero, the research model's
"no action"). A live service cannot leave a rider standing next to a free driver,
so the app's **service guarantee** then sends the rule's own best-ranked driver
(one whose trip pays first): at once for a Rider-tab ride, after 2 minutes for a
background ride. It is the same for every rule, it is always on, and *Why this
driver?* says when it happened. It is an app service layer, not part of the thesis.

## Cities

| city | data | drivers | notes |
|---|---|---|---|
| New York City | NYC TLC yellow taxis, March 2016 (the thesis data) | 200 simulated (no driver id in the data) | the offline week is exactly the research scenario |
| Chicago | City of Chicago Taxi Trips, March 2019 | 200 real schedules inferred from Taxi ID | a taxi is treated as one driver |
| Bengaluru | **synthetic** (no public trip-level data exists for Indian cities) | 200 generated | 48 real neighbourhoods; demand, traffic and fares are modelled |

Each city's limitations are listed under *About this data* on the home page.

Two things worth knowing before presenting outside New York:

* **Chicago**: the learned value table (both the old rule and FairFare use one)
  rates Ramesh's home zone, Near North Side, very highly, so moving him often does
  not pay off. In three test starts (Sunday 11:00, Wednesday 08:30, Friday 18:00) he
  had 7 to 22 trips in his first 40 hours, against 20 to 36 in New York. Offline, 3 of the 164 drivers with
  20+ hours earn under 10% of the fleet's value per hour under FairFare; the group
  ratio is still 1.00. This comes from the
  research method's weak within-group weight, not from the app.
* **Bengaluru** (synthetic): evening jams make evening hours worth less, so
  part-timers can be behind early in the week (PT/FT 0.71 under FairFare on the
  offline week's Friday evening, 0.82 to 1.07 at the same three test starts) and
  catch up by Sunday (1.03).

## Results (offline week, 9 rules, `data/results/`)

PT / FT value per hour at the end of the test week (1.00 = equal):

| | Old rule (Kang et al.) | FairFare | value given up |
|---|---|---|---|
| New York City | 1.58 | 0.97 | 2.5% |
| Chicago | 2.31 | 1.00 | 4.6% |
| Bengaluru (synthetic) | 1.25 | 1.03 | 19.6% |

The dispatcher only sees travel tables built from trips before the test week;
outcomes use tables from every trip. All 9 rules, with between-group variance,
take-home pay ratios, service rate and more, are on the **Results** page and in the
handbook. FairFare does not serve more riders: its service rate is a little below
the old rule's (New York 62.5% against 65.0%).

The nine rules: *used by apps* (Nearest driver, Greedy value only), *from papers*
(Greedy with the paper's fairness, REASSIGN, LAF, Balance Ride-Pooling, Kang et al.),
*the thesis* (FairFare), *new extension* (FairFare + optimal matching).

## Repositioning (a second RL layer)

The dispatcher decides who gets a ride; **repositioning** decides where a driver
left free should wait: stay, or drive to one of the 6 nearest zones. A tabular
Q-learning policy, one table per city, is trained offline on the training week
and a forecast week only, then used live. In the **Control room**, *Repositioning*
switches between Off (the default, the thesis setting), RL, Highest demand and
Random; moving cars get a ring and a dashed path to their outlined destination
zone, every move has a *why*, and the panel shows distance, cost, idle time and
demand coverage. A ride given to a moving car interrupts the move. The dispatcher
is unchanged.

```sh
cd FairFare/backend
../.venv/bin/python -m fairfare.reposition.train all                  # about 11 min
../.venv/bin/python -m fairfare.reposition.experiments all --seeds 3  # about 1 min
```

Offline (test week, 3 seeds), RL against no repositioning: served +4.8 / +5.2 /
+2.6 points (New York / Chicago / Bengaluru), less idle time and lower busy-share
variance on every seed, total value about equal, but **net value lower** (-13 % /
-7 % / -6 %) once the empty kilometres are paid for, and no change in the PT/FT
value-per-hour ratio. Formulation, all tables and limitations:
[docs/REPOSITIONING.md](docs/REPOSITIONING.md).

## Algorithm handbook

`docs/handbook/FairFare_Algorithm_Handbook.pdf` (and `.docx`): every rule with
intuition, formula, pseudo-code, a computed worked example (Ramesh, Suresh and
Mohan), results per city, limitations and a 35-question drill. Rebuild with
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
cd FairFare/backend && PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/python -m pytest tests/test_nyc.py -q   # slow
cd FairFare/frontend && npx vitest run
../.venv/bin/python ../scripts/e2e_check.py --port 8000 --rides 3   # against a running server
../.venv/bin/python ../scripts/server_keys.py                       # refresh the frontend's key fixture
node scripts/screenshots.mjs http://127.0.0.1:8000 docs/screenshots
```

A session fixture fails the backend run if any file in the research folder changes.

## Layout

```
backend/fairfare/   bundle.py (city bundles), cities/, sim/ (adapter, live window, personas),
                    algorithms/ (registry, new rules, Learn content), engine/ (replay, live),
                    api/ (FastAPI + WebSocket), geocode.py, training.py, experiments.py, handbook/
frontend/           Vite + React + maplibre-gl + Tailwind (mock mode: add ?mock=1)
data/               bundles/, models/, results/ (raw downloads are git-ignored)
docs/               CONTRACTS.md (every shape), specs/, handbook/, screenshots/
```

## Troubleshooting

* *Port 8000 is busy*: an older server is running; stop it or use `PORT=8001 scripts/run.sh`.
* *A ride stays "searching"*: check the clock is running (Play in the Control room).
  With nobody in reach, a Rider-tab ride's pickup radius grows 50% a minute, up to
  twice the city's; a ride nobody can reach expires after 15 minutes.
* *The clock stopped*: a session replays 7 days of data and ends 1 to 2 days after it
  started; *Restart live demo* on the home page starts again at the current local time.
