# RL-based driver repositioning

FairFare's dispatcher (the thesis rule, MOMAQL with hours-aware fairness) decides
**which free driver gets a ride**. Repositioning is a second, separate decision
layer: **where a driver who is left free should wait**. It never changes the
dispatcher. With repositioning off, every offline number and every live session
is exactly what it was before (tested array for array).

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
* The dispatcher in training is the trained FairFare rule (`ours.npz`), unchanged.
* A test proves it: scrambling test-week demand, the all-trips travel tables and
  test-week trips leaves the trained table bit-for-bit identical.

| city | episodes | states visited | (state, action) pairs tried | training time |
|---|---|---|---|---|
| New York | 40 | 55,148 of 84,564 | 212,549 | 173 s |
| Chicago | 40 | 38,829 of 74,844 | 125,770 | 277 s |
| Bengaluru | 40 | 24,388 of 46,656 | 84,854 | 211 s |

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

The live app offers two modes, Off and RL. The random and highest-demand rules
exist only as baselines in the offline comparison below (the brief asked for that
four-way comparison).

API: `POST /api/session/control {"action": "reposition", "value": "off|rl"}`,
`POST /api/session {"reposition": "rl"}`, `GET /api/repositioning`,
`GET /api/repositioning/decisions/{id}`, `GET /api/repositioning/results/{city}`.

## 5. Offline comparison (test week, 3 seeds, mean +- sd)

Same scenario per seed for all four configurations (same fleet, requests,
dispatcher). Seed 0 is the offline Results week; seeds 1-2 re-sample its
requests (and, in New York, the simulated fleet). "Wait" is the travel time from
the driver to the pickup at assignment (the research environment serves a
request in the 5-minute slot it arrives in). Repositioning cost = km driven
empty to reposition x the city's value per km; net value = total value - that
cost. The "none" run of seed 0 is checked to equal the offline FairFare replay
exactly (`identity_check` in each `repositioning.json`).

### New York City

| Configuration | Served % | Wait min | Idle h/driver | Pickup km | Repo km | Repo cost $ | Total value $ | Net value $ | PT/FT value/h | Between var | Var(busy share) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| No repositioning | 65.2 ± 2.6 | 6.45 ± 0.04 | 20.9 ± 1.6 | 1.63 ± 0.02 | 0 | 0 | 39,525 ± 334 | 39,525 ± 334 | 0.978 ± 0.006 | 0.0064 ± 0.0033 | 0.0074 ± 0.0003 |
| Random | 76.5 ± 1.7 | 6.91 ± 0.07 | 13.9 ± 1.4 | 1.74 ± 0.02 | 12,422 ± 711 | 49,119 ± 2,811 | 38,563 ± 423 | -10,557 ± 3,057 | 0.977 ± 0.007 | 0.0063 ± 0.0033 | 0.0057 ± 0.0007 |
| Highest demand | 67.3 ± 1.7 | 6.55 ± 0.05 | 18.3 ± 1.7 | 1.60 ± 0.00 | 5,231 ± 213 | 20,682 ± 843 | 39,280 ± 464 | 18,597 ± 947 | 0.973 ± 0.008 | 0.0090 ± 0.0049 | 0.0101 ± 0.0006 |
| RL | 70.0 ± 1.2 | 6.78 ± 0.12 | 19.8 ± 1.9 | 1.71 ± 0.04 | 1,247 ± 118 | 4,932 ± 466 | 39,254 ± 294 | 34,322 ± 319 | 0.979 ± 0.008 | 0.0062 ± 0.0053 | 0.0058 ± 0.0004 |

### Chicago

| Configuration | Served % | Wait min | Idle h/driver | Pickup km | Repo km | Repo cost $ | Total value $ | Net value $ | PT/FT value/h | Between var | Var(busy share) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| No repositioning | 39.2 ± 0.8 | 7.87 ± 0.04 | 33.3 ± 0.1 | 2.69 ± 0.04 | 0 | 0 | 82,866 ± 1,167 | 82,866 ± 1,167 | 1.001 ± 0.005 | 0.0087 ± 0.0057 | 0.0069 ± 0.0004 |
| Random | 57.2 ± 0.5 | 9.45 ± 0.01 | 23.8 ± 0.1 | 3.39 ± 0.01 | 24,324 ± 431 | 87,196 ± 1,546 | 74,895 ± 2,040 | -12,301 ± 2,906 | 0.996 ± 0.006 | 0.0036 ± 0.0033 | 0.0081 ± 0.0004 |
| Highest demand | 42.9 ± 1.7 | 7.56 ± 0.08 | 31.3 ± 0.2 | 2.49 ± 0.05 | 5,691 ± 63 | 20,400 ± 226 | 83,262 ± 1,308 | 62,862 ± 1,403 | 0.997 ± 0.010 | 0.0059 ± 0.0038 | 0.0084 ± 0.0003 |
| RL | 44.4 ± 1.0 | 8.10 ± 0.08 | 32.2 ± 0.1 | 2.81 ± 0.02 | 1,798 ± 121 | 6,447 ± 434 | 83,222 ± 319 | 76,775 ± 748 | 0.998 ± 0.010 | 0.0131 ± 0.0116 | 0.0058 ± 0.0003 |

### Bengaluru (synthetic city)

| Configuration | Served % | Wait min | Idle h/driver | Pickup km | Repo km | Repo cost ₹ | Total value ₹ | Net value ₹ | PT/FT value/h | Between var | Var(busy share) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| No repositioning | 51.7 ± 1.0 | 14.51 ± 0.33 | 28.5 ± 0.2 | 3.97 ± 0.08 | 0 | 0 | 268,354 ± 11,591 | 268,354 ± 11,591 | 1.034 ± 0.011 | 0.519 ± 0.316 | 0.0104 ± 0.0003 |
| Random | 59.4 ± 0.8 | 14.70 ± 0.18 | 21.7 ± 0.3 | 3.95 ± 0.02 | 18,506 ± 497 | 483,154 ± 12,989 | 286,505 ± 10,800 | -196,649 ± 21,385 | 1.034 ± 0.004 | 0.559 ± 0.185 | 0.0085 ± 0.0008 |
| Highest demand | 55.9 ± 1.1 | 14.53 ± 0.06 | 25.2 ± 0.3 | 3.87 ± 0.02 | 9,887 ± 204 | 258,145 ± 5,338 | 264,645 ± 12,104 | 6,500 ± 6,852 | 1.052 ± 0.011 | 1.446 ± 0.197 | 0.0081 ± 0.0008 |
| RL | 54.3 ± 0.9 | 14.54 ± 0.21 | 28.0 ± 0.2 | 3.95 ± 0.05 | 759 ± 27 | 19,829 ± 707 | 272,197 ± 13,906 | 252,367 ± 13,243 | 1.032 ± 0.021 | 0.625 ± 0.385 | 0.0092 ± 0.0006 |

### What the numbers show (and do not show)

* **Every repositioning mode serves more riders** than none, on every seed in
  every city. The FairFare dispatcher declines pairings whose score is at or
  below zero; moving free drivers changes their pickup distances and future
  values, so more pairings score positive. Random serves the most, but drives
  10 to 24 times as far as RL and loses more than all the value it gains.
* **RL against no repositioning:** served +4.8 points (New York), +5.2
  (Chicago), +2.6 (Bengaluru), on 3 of 3 seeds; idle time lower and busy-share
  variance lower on 3 of 3 seeds in all three cities; total value about equal
  (-0.7 %, +0.4 %, +1.4 %). **Net value is lower** (-13 %, -7 %, -6 %), because
  under the research price of an empty kilometre the cost of repositioning is
  larger than the value it adds. Pickup wait is slightly longer in New York and
  Chicago (+0.3 and +0.2 min). The PT/FT value-per-hour ratio does not change
  beyond seed noise, and the between-group variance moves both ways across seeds.
* **RL against the highest-demand heuristic:** RL drives about a quarter as far
  (New York 1,247 km against 5,231 km), keeps much more net value in all three
  cities, and has lower busy-share variance in New York and Chicago (there the
  heuristic sends drivers to the same busy zones and raises it above "none"); in
  Bengaluru the heuristic's busy-share variance is lower than RL's. The
  heuristic has shorter pickups in all three and, in Chicago, slightly more
  value; it serves more riders in Bengaluru and fewer in New York and Chicago.
* So: of the three repositioning modes RL has the lowest cost and the highest
  net value in every city, and it raises service and lowers idle time against
  no repositioning, but it does **not** beat "no repositioning" on net value, it
  is not the best mode on busy-share variance everywhere (random in New York and
  the heuristic in Bengaluru are lower), and it does not improve the thesis's
  value-per-hour fairness. These are three seeds of one test week.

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
