# FairFare: a live ride-hailing city with hours-aware fair dispatch

FairFare is the live demo of an M.Tech thesis that extends Kang et al., "Long-term
Fairness in Ride-Hailing Platform" (ECML PKDD 2024). The base paper calls drivers
treated fairly when their weekly totals are equal. The thesis makes it fair per hour
online instead, within and between full-time and part-time drivers, adds access to work
(busy share), and makes a trip's value traffic-aware. The app runs the thesis's own code
in three cities (New York, Chicago and a synthetic Bengaluru) with nine dispatch rules.

## What is in this folder

| folder | what it is |
|---|---|
| `FairFare/` | the app: Python backend (FastAPI), web app (React, already built), city data, trained models and offline results |
| `ltf/` | the thesis's research code; FairFare imports it for every number |
| `cache/` | the thesis's New York data (March 2016 taxi trips, zones, travel times, demand) |
| `outputs/` | two thesis result tables (only used when the offline results are rebuilt) |

Keep the four folders side by side, as they are: `FairFare/` finds `ltf/`, `cache/` and
`outputs/` next to itself.

## Requirements

* **Python 3.12 or newer** (tested with 3.14 and 3.12). Node.js is not needed: the web
  app is already built.
* About 600 MB of disk (this folder and its Python packages) and 1 GB of free memory.
* Internet for the one-time install (pip downloads the packages). While running, the map
  tiles (OpenFreeMap) and place search (Photon) also use the internet; without it the
  app still runs, with a plain map and the cities' own places.

## Install (once)

macOS or Linux, in a terminal inside this folder:

```sh
./install.sh
```

Windows: double-click `install.bat` (or run it from a terminal in this folder).

The script finds Python 3.12+, creates `FairFare/.venv` and installs
`FairFare/requirements.txt`. To use a particular Python:
`PYTHON=/path/to/python3.12 ./install.sh`.

## Run

macOS or Linux:

```sh
./run.sh
```

Windows: double-click `run.bat`.

Then open **http://127.0.0.1:8000**. The first start takes up to a minute (the app
replays the week so far before the live clock starts); the page waits meanwhile. Stop the
server with Ctrl+C.

Options: `PORT=8001 ./run.sh` for another port, `FAIRFARE_CITY=chicago ./run.sh` (or
`bengaluru`) to start in another city; the city can also be changed on the home page.
On Windows: `set PORT=8001` and `set FAIRFARE_CITY=chicago` before `run.bat`.

## A five-minute tour

1. **Home** (`/`): pick a city and a dispatch rule. *FairFare (hours-aware fairness)* is
   the thesis's method; *Old rule: Kang et al. 2024* is the base paper's. Press
   *Start live demo*. Each session starts at the city's local time right now, on the same
   weekday and time in the city's trip data.
2. Open three browser tabs side by side: **Rider** `/rider`, **Driver**
   `/driver?id=200` (Ramesh; `201` Suresh, `202` Mohan, or *All* for any driver) and
   **Control room** `/control`.
3. **Rider**: choose a destination and request a ride. Every 30 seconds of simulated time
   the rule matches all waiting rides with all free drivers.
4. **Driver**: if the rule picks this driver, an offer appears for 15 seconds with the
   driver's pay; accept it. If the ride went to someone else, the tab says so with a
   *Why?* button.
5. **Why this driver?** shows every candidate's score: trip value, pay-fairness penalty
   (within and between groups), access penalty and learned future value, and what the
   other rule would have done.
6. **Control room**: the live fairness numbers (part-time ÷ full-time value per hour,
   1.00 = equal), the rule, traffic and demand controls, and three story buttons that ask
   the old rule and FairFare about the same new ride.
7. **Compare**, **Results** and **Learn** (top menu): the offline test week for every rule
   and city, and a worked example of each rule's decision.

## Cities and data

| city | trips | drivers |
|---|---|---|
| New York City | NYC TLC yellow taxis, March 2016 (the thesis data) | 200, simulated by the thesis's driver model (the data has no driver id) |
| Chicago | City of Chicago Taxi Trips, March 2019 | 200 real taxis, schedules inferred from their own trips |
| Bengaluru | synthetic: no public trip-level data exists for Indian cities | 200 generated |

Each city's limitations are listed under *About this data* on the home page. The
dispatcher only sees travel times from the weeks before the test week; outcomes are
scored with travel times from every trip.

## Project layout

```
FairFare/backend/fairfare/   bundle.py (city data), cities/ (city builders), sim/ (scenarios,
                             live window, demo drivers), algorithms/ (the nine rules, Learn
                             content), engine/ (exact replay, live engine), api/ (FastAPI +
                             WebSocket), training.py, experiments.py, geocode.py
FairFare/backend/tests/      pytest suites
FairFare/frontend/           React app (src/) and its build (dist/)
FairFare/data/               bundles/ (city data), models/ (trained value tables), results/
FairFare/scripts/e2e_check.py   end-to-end check against a running server
```

## Manual commands (instead of the scripts)

macOS or Linux:

```sh
python3.12 -m venv FairFare/.venv          # any Python 3.12 or newer
FairFare/.venv/bin/python -m pip install -r FairFare/requirements.txt
cd FairFare/backend
../.venv/bin/python -m uvicorn fairfare.api.app:app --host 127.0.0.1 --port 8000
```

Windows (PowerShell):

```powershell
py -3.12 -m venv FairFare\.venv
FairFare\.venv\Scripts\python -m pip install -r FairFare\requirements.txt
cd FairFare\backend
$env:PYTHONUTF8 = "1"
..\.venv\Scripts\python -m uvicorn fairfare.api.app:app --host 127.0.0.1 --port 8000
```

## Tests and rebuilding (optional)

From `FairFare/backend` (on Windows use `..\.venv\Scripts\python`):

```sh
../.venv/bin/python -m pytest tests -q                       # backend tests
../.venv/bin/python ../scripts/e2e_check.py --port 8000 --rides 3   # with the server running
../.venv/bin/python -m fairfare.experiments all              # rebuild the offline results
../.venv/bin/python -m fairfare.training nyc                 # retrain a city (minutes)
```

The web app's own tests need Node.js: `cd FairFare/frontend`, `npm install`, `npx vitest run`.

## Troubleshooting

* *"FairFare needs Python 3.12 or newer"*: install it from https://www.python.org/downloads/
  (on Ubuntu or Debian also `sudo apt install python3-venv`).
* *Permission denied* for `./install.sh`: run `bash install.sh` and `bash run.sh` instead.
* *Address already in use*: another program uses port 8000; run with `PORT=8001`.
* *A ride keeps searching*: check that the clock runs (Play in the Control room).
* *The clock stopped*: a session replays seven days of data and ends one to two days after
  it started; *Restart live demo* on the home page starts again at the current local time.
