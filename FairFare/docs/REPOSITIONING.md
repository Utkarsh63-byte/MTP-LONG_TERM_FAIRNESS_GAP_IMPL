# RL-based driver repositioning

FairFare's dispatcher (the app's default rule, FairFare + riders) decides **which
free driver gets a ride**. Repositioning is a second, separate decision layer:
**where a driver who is left free should wait**. It never changes the dispatcher.
With repositioning off, every offline number and every live session is exactly
what it was before (tested array for array).

Code: `backend/fairfare/reposition/` (`core.py` formulation, `sim.py` slot
environment, `train.py`, `experiments.py`), live integration in
`backend/fairfare/engine/live.py`, API in `backend/fairfare/api/app.py`, Control
room panel in `frontend/src/pages/control/Reposition.jsx`.

## 1. Formulation

**Decision.** After each dispatch round, a driver who is online, idle, not
looking at an offer and not already moving chooses one action: **stay**, or
**move to one of the 6 nearest zones** (by road distance). Action *j* always means
the *j*-th nearest zone of the current zone, so a table row's actions are fixed
destinations. A move is allowed only if it is within the dispatcher's pickup
radius (New York 5 km, Chicago 8 km, Bengaluru 7 km), takes at most 20 minutes
in the dispatcher's travel tables (times the live traffic factor), arrives before
the shift ends, is not straight back to the zone the driver just came from, and
is at most the 3rd move since the driver's last trip.

**State** (one table shared by all drivers of a city):

| feature | values | source |
|---|---|---|
| zone | K (87 / 77 / 48) | driver's zone |
| time block | 12: weekday/weekend x six 4-hour blocks of the 48 time profiles | slot profile |
| demand gap | 3: best feasible move's opportunity / current zone's, `<1.25`, `1.25-2`, `>2` | forecast + live supply |
| value-per-hour deficit | 3: behind / on par / ahead of the fleet mean (+-15 %) | live earnings and hours |
| busy-share deficit | 3: behind / on par / ahead of the fleet mean (+-15 %) | live busy and online slots |
| hours left in shift | 3: `<1 h`, `1-3 h`, `>=3 h` | the driver's schedule |

*Opportunity* of a zone = forecast requests near it per 5 minutes divided by
(other free drivers near it + 1), both weighted by a distance kernel
`exp(-km / l)` with `l` the median nearest-zone distance (1.13 / 2.33 / 3.27 km).
Drivers already moving count at their destination, so a crowd heading to one
zone lowers its pull. The **forecast is seasonal naive**: the mean of the same
hour one and two weeks earlier, so it never reads anything less than 168 hours
old (tested by corrupting the last 167 hours).

States: 84,564 (New York), 74,844 (Chicago), 46,656 (Bengaluru), each with 7
actions.

**Reward** for one decision, measured until the driver's next decision (a
semi-MDP step of `d` five-minute slots). Every part is in units of one typical
trip's value `U` (mean value of a positive trip on the training week), so the
weights are comparable:

| term | definition | weight | why |
|---|---|---|---|
| trip | value of trips the driver got / `U` | `w_trip = 1` | future demand actually captured |
| fair | rate deficit x trip + busy deficit x busy share of the step | `w_fair = 0.5` | first-order change of the fleet's value-per-hour and busy-share variances: work for a driver who is behind counts more, for one ahead less (deficits in [-1, 1], so trips never become negative) |
| idle | idle slots x value of one slot of time (fleet value per hour x 5 min / `U`) | `w_idle = 1` | idle time; Q then measures the expected idle time an action leads to |
| time | minutes driven empty / 5 x value of one slot | `w_time = 1` | travel time of the move |
| dist | km driven x the city's value per km / `U` | `w_dist = 1` | distance cost, at the research utility's price of an empty kilometre |
| opp | chance of a match per slot at the origin x slots spent moving | `w_opp = 0.5` | opportunity cost of leaving the origin; deliberately a safety margin (staying's value is also in Q(stay)), so a move must clearly beat staying; it also damps back-and-forth driving |
| shape | `gamma^d phi(next) - phi(now)`, `phi` = opportunity at the driver's zone | `w_shape = 1` | forecast demand opportunity as potential-based shaping (Ng, Harada and Russell 1999): faster learning, same optimal policy |

All weights are fields of `RepositionConfig` (`core.py`); a city can override
them in `meta.json` under `"reposition"`.

**Update.** `Q(s,a) <- Q(s,a) + alpha [r + gamma^d max_a' Q(s',a') - Q(s,a)]`,
the standard Q-learning update with the discount applied once per slot elapsed
(for a one-slot step it is exactly the textbook rule). The max runs over the
next state's feasible actions that have been tried. Terminal (shift end): no
bootstrap.

**Hyperparameters:** `gamma = 0.9` per slot (as the research MOMAQL), `alpha =
max(0.05, (1 + N(s,a))^-0.7)`, epsilon-greedy from 0.4 to 0.05 over the first 80 %
of 40 episodes, seed 20260812, inference only trusts actions tried at least 5
times in that state (otherwise it stays).

## 2. Training and inference

Training is offline and leak-free (same protocol as the dispatcher's training):

* Experience: 3 request samples of the **training week** and 3 Poisson draws of
  a **seasonal-naive forecast week**; each episode runs one of each.
* Travel tables built only from trips before the test week, for what happens as
  well as for what the policy sees; forecast lags of 168 h or more.
* The dispatcher in training is the app's default rule, FairFare + riders
  (`ours_riders`, its `rider_term.json`), unchanged; the table is retrained whenever
  that rule changes (user test 4 moved it from FairFare to FairFare + riders).
* A test proves it: scrambling test-week demand, the all-trips travel tables and
  test-week trips leaves the trained table bit-for-bit identical.

| city | episodes | states visited | (state, action) pairs tried | training time |
|---|---|---|---|---|
| New York | 40 | 57,010 of 84,564 | 216,721 | 140 s |
| Chicago | 40 | 44,059 of 74,844 | 146,226 | 247 s |
| Bengaluru | 40 | 23,851 of 46,656 | 84,138 | 210 s |

Saved as `data/models/<city>/reposition.npz` (Q, visit counts, neighbour table)
and `reposition.json` (settings, reward normalisers, training history). The live
engine loads it per city; greedy inference, no exploration.

## 3. How it fits with MOMAQL and the live engine

* **Dispatch first.** Every 30 s the dispatcher matches waiting rides to free
  drivers (idle *and* repositioning ones). Only drivers it leaves idle are then
  asked where to wait (at most once per 5 simulated minutes per driver; after
  arriving, a driver waits 10 minutes before moving again).
* **A moving car stays available.** The dispatcher sees it in its origin zone
  until half way, then in its destination zone. A ride given to it
  **interrupts** the move where the car is; the pickup leg starts from there and
  only the part already driven is counted. An offer to a Driver-tab driver stops
  the move the same way. A car is never moving and on a trip at once.
* **Shift end or going offline** stops the move where the car is; the next
  shift starts at home as before.
* **Lifecycle:** ride completed -> idle -> (dispatch round) -> repositioning
  decision -> moving -> arrived -> idle at the destination -> next ride.
* Status `repositioning` (tick code 5), events `reposition`,
  `reposition_arrived`, `reposition_stopped`, and every decision is kept with
  its state, options, Q-values, visit counts and a plain reason.
* The warm start (the days already played) runs without repositioning; the mode
  acts from the moment it is turned on. Moves under way finish when the mode
  changes.

## 4. Commands

```sh
cd FairFare/backend
../.venv/bin/python -m fairfare.reposition.train all             # about 11 min, 3 cities
../.venv/bin/python -m fairfare.reposition.experiments all --seeds 3   # about 1 min
../.venv/bin/uvicorn fairfare.api.app:app --port 8000             # then Control room -> Repositioning: RL
node ../scripts/screenshots_reposition.mjs http://127.0.0.1:8000 ../docs/screenshots rl
```

The app has two modes, Off and RL, live and offline (user test 4 removed the random
and highest-demand modes).

API: `POST /api/session/control {"action": "reposition", "value": "off|rl"}`,
`POST /api/session {"reposition": "rl"}`, `GET /api/repositioning`,
`GET /api/repositioning/decisions/{id}`, `GET /api/repositioning/results/{city}`.

## 5. Offline comparison (test week, 3 seeds, mean +- sd)

Two configurations on the same scenario per seed (same fleet, requests and
dispatcher, FairFare + riders): no repositioning and RL. Seed 0 is the offline
Results week; seeds 1-2 re-sample its requests (and, in New York, the simulated
fleet). "Wait" is the travel time from the driver to the pickup at assignment (the
research environment serves a request in the 5-minute slot it arrives in).
Repositioning cost = km driven empty to reposition x the city's value per km; net
value = total value - that cost. The "none" run of seed 0 is checked to equal the
offline FairFare + riders replay exactly (`identity_check` in each
`repositioning.json`).

### New York City

| Configuration | Served % | Wait min | Idle h/driver | Pickup km | Repo km | Repo cost $ | Total value $ | Net value $ | PT/FT value/h | Between var | Var(busy share) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| No repositioning | 98.0 ± 0.5 | 6.31 ± 0.15 | 18.0 ± 1.9 | 1.52 ± 0.04 | 0 | 0 | 42,767 ± 391 | 42,767 ± 391 | 0.968 ± 0.012 | 0.0168 ± 0.0126 | 0.0102 ± 0.0012 |
| RL | 98.3 ± 0.3 | 6.27 ± 0.13 | 17.8 ± 1.9 | 1.50 ± 0.03 | 418 ± 72 | 1,654 ± 283 | 43,301 ± 190 | 41,647 ± 473 | 0.960 ± 0.008 | 0.0246 ± 0.0089 | 0.0097 ± 0.0016 |

### Chicago

| Configuration | Served % | Wait min | Idle h/driver | Pickup km | Repo km | Repo cost $ | Total value $ | Net value $ | PT/FT value/h | Between var | Var(busy share) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| No repositioning | 97.0 ± 0.1 | 7.23 ± 0.03 | 26.9 ± 0.0 | 2.19 ± 0.00 | 0 | 0 | 101,727 ± 779 | 101,727 ± 779 | 1.040 ± 0.018 | 0.0413 ± 0.0316 | 0.0053 ± 0.0006 |
| RL | 97.5 ± 0.0 | 7.05 ± 0.04 | 26.3 ± 0.1 | 2.11 ± 0.00 | 1,832 ± 29 | 6,568 ± 105 | 107,478 ± 267 | 100,910 ± 197 | 1.028 ± 0.027 | 0.0307 ± 0.0315 | 0.0051 ± 0.0004 |

### Bengaluru (synthetic city)

| Configuration | Served % | Wait min | Idle h/driver | Pickup km | Repo km | Repo cost ₹ | Total value ₹ | Net value ₹ | PT/FT value/h | Between var | Var(busy share) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| No repositioning | 77.9 ± 0.6 | 14.98 ± 0.29 | 26.0 ± 0.1 | 3.93 ± 0.07 | 0 | 0 | 342,914 ± 14,064 | 342,914 ± 14,064 | 1.119 ± 0.033 | 19.68 ± 8.16 | 0.0149 ± 0.0017 |
| RL | 77.8 ± 0.6 | 15.05 ± 0.12 | 25.8 ± 0.1 | 3.94 ± 0.03 | 410 ± 56 | 10,697 ± 1,460 | 340,682 ± 11,501 | 329,985 ± 11,739 | 1.100 ± 0.047 | 16.63 ± 10.82 | 0.0148 ± 0.0031 |

### What the numbers show (and do not show)

* **Once riders count in dispatch there is little left to fix.** FairFare + riders
  already serves 98.0 / 97.0 / 77.9 % without repositioning (FairFare served
  65.2 / 39.2 / 51.7 % on the same weeks, because it declined pairings that scored at
  or below zero).
* **RL against no repositioning:** served +0.2 points in New York and +0.5 in
  Chicago (3 of 3 seeds), -0.04 in Bengaluru; idle time lower on 3 of 3 seeds in
  every city; total value +1.2 % and +5.7 % (3 of 3) in New York and Chicago, -0.7 %
  in Bengaluru. **Net value is lower in every city** (-2.6 %, -0.8 %, -3.8 %, 0 of 3
  seeds better): the empty kilometres cost more than the value they add. In Chicago
  it also brings the PT/FT ratio closer to 1.00 and lowers the between-group
  variance on 3 of 3 seeds.
* This matches the research lab, where repositioning retrained under rule B
  (FairFare + riders without the floor) also cost 1 to 4 % of net value
  (docs/RESEARCH_LAB.md, section 6). RL repositioning stays **off by default**.
* These are three seeds of one test week.

## 6. Known limitations

* The offline comparison uses the research slot environment (5-minute slots,
  a request is served in its slot or lost), not the live engine's continuous
  time; the live engine uses the same rules and table but its service guarantee
  and Rider-tab rides are not part of the offline numbers.
* Three seeds of one test week per city; Bengaluru is synthetic.
* The reward is per driver (a shared table, but each driver's own return); it
  does not value other drivers' trips, so it can still crowd a zone, softened by
  the supply-aware demand gap.
* Weights and thresholds were set from reasoning, not tuned (no tuning on the
  test week). A validation sweep on held-out training-week samples is the honest
  way to tune them.
* Tabular state: 4-hour time blocks and 3-level buckets; about a third to a half
  of the states were never visited, and there the table falls back to staying.
* Moves go to the 6 nearest zones only; Bengaluru's large zones and rush-hour
  travel times leave few feasible moves at peak.
* The warm start of a live session (the days already played) has no
  repositioning.
* Demo mode (the in-browser mock) has no learned table and moves no cars.
