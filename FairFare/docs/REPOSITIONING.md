# RL-based driver repositioning

FairFare's dispatcher (the app's default rule, FairFare + riders) decides **which
free driver gets a ride**. Repositioning is a second, separate decision layer:
**where a driver who is left free should wait**. It never changes the dispatcher.
With repositioning off, every offline number and every live session is exactly
what it was before (tested array for array).

Two learned models make that decision. They share the formulation (section 1) and
the training experience (section 3); only the value model differs:

* **Q-table** (mode `rl`): tabular Q-learning over a bucketed state.
* **Double DQN** (mode `dqn`): a small neural network over continuous features of the
  state and of every option, trained with Double DQN in PyTorch (section 2).

Code: `backend/fairfare/reposition/` (`core.py` formulation and features, `dqn.py`
the Double DQN, `sim.py` slot environment, `train.py`, `experiments.py`), live
integration in `backend/fairfare/engine/live.py`, API in `backend/fairfare/api/app.py`,
Control room panel in `frontend/src/pages/control/Reposition.jsx`.

## 1. Formulation (both models)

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

**Q-table update.** `Q(s,a) <- Q(s,a) + alpha [r + gamma^d max_a' Q(s',a') - Q(s,a)]`,
the standard Q-learning update with the discount applied once per slot elapsed
(for a one-slot step it is exactly the textbook rule). The max runs over the
next state's feasible actions that have been tried. Terminal (shift end): no
bootstrap.

**Q-table hyperparameters:** `gamma = 0.9` per slot (as the research MOMAQL), `alpha =
max(0.05, (1 + N(s,a))^-0.7)`, epsilon-greedy from 0.4 to 0.05 over the first 80 %
of 40 episodes, seed 20260812, inference only trusts actions tried at least 5
times in that state (otherwise it stays).

## 2. The Double DQN

Same decision, allowed actions, reward and semi-MDP transitions as the Q-table. The
Q-table needs every bucket combination to be visited (a third to a half never were)
and stays put where it was not. The network reads continuous numbers instead, so
what it learns in one situation carries over to similar ones, and it sees the
options themselves (how far, how long, how much demand), not only bucket labels.

**Input: 43 features** (`core.features`), the research lab's design (E6):

| per option: stay and the 6 nearest zones (7 x 5) | global (8) |
|---|---|
| allowed (1 or 0) | sin and cos of the hour |
| km / max move km | weekend (1 or 0) |
| minutes / max move minutes (with traffic) | log of the demand gap |
| log(1 + forecast requests an hour near it) | value-per-hour deficit, clipped to [-1, 1] |
| opportunity (capped at 3) | busy-share deficit, clipped to [-1, 1] |
| | shift slots left / 72 (capped at 6 h) |
| | chance of a match per slot if staying |

**Network:** 43 -> 64 -> 64 -> 7, ReLU, He-normal weights, zero biases: 7,431
weights. One output per option, Q(s, a), in units of a typical trip.

**Double DQN target** (van Hasselt, Guez and Silver, AAAI 2016). The online network
picks the next option and the target network values it:

    y = r + gamma^d * Q_target(s', argmax over allowed a' of Q_online(s', a'))

with `d` the 5-minute slots until the driver's next decision (`gamma = 0.9` per slot,
as the Q-table) and no bootstrap when the shift ends. Plain DQN takes the target
network's own maximum, which overrates options whose values are noisy; picking with
one network and valuing with the other reduces that bias.

**Learning:** Huber loss (delta 1) on `Q_online(s, a) - y`, Adam (learning rate
0.001), experience replay of the last 200,000 transitions, batches of 128, one
gradient step per 16 new transitions once 2,000 are stored, the target network
copied from the online one every 1,000 steps. Options that are not allowed are
masked: never chosen, never bootstrapped from. Exploration is the Q-table's
(epsilon 0.4 to 0.05 over the first 80 % of 40 episodes, with the same random
draws). PyTorch on the CPU, one thread, every random draw seeded: training twice
gives bit-identical weights (tested, and checked on the New York run).

**Inference:** greedy over the allowed options; staying wins a tie. There is no
visit-count gate: that is the Q-table's fallback for states it never saw.

**Equal to the research lab's numpy version** (`lab/learners.py`, E6): the same
settings and features (tested), and one gradient step on the same weights and
batch gives the same gradients to 1e-4 (`tests/test_reposition_dqn.py`). The other
tests check the target on a hand example (the online network's pick valued by the
target network, not the target network's own best), the replay ring and the
target-copy schedule, masking, that both learners get exactly the same transitions
and rewards from the simulator, a contextual bandit, and a two-step chain where
`0.9^d` decides the best option (worth moving after 1 or 3 slots, not after 8),
determinism and leak-freeness.

## 3. Training

Training is offline and leak-free (same protocol as the dispatcher's training), the
same for both models:

* Experience: 3 request samples of the **training week** and 3 Poisson draws of
  a **seasonal-naive forecast week**; each episode runs one of each.
* Travel tables built only from trips before the test week, for what happens as
  well as for what the policy sees; forecast lags of 168 h or more.
* The dispatcher in training is the app's default rule, FairFare + riders
  (`ours_riders`, its `rider_term.json`), unchanged; both models are retrained whenever
  that rule changes (user test 4 moved it from FairFare to FairFare + riders).
* A test proves it for each model: scrambling test-week demand, the all-trips travel
  tables and test-week trips leaves the trained table and the trained network
  bit-for-bit identical.

| city | Q-table: states visited | (state, action) pairs tried | time | Double DQN: transitions | gradient steps | time |
|---|---|---|---|---|---|---|
| New York | 57,010 of 84,564 | 216,721 | 140 s | 2,370,352 | 148,023 | 344 s |
| Chicago | 44,059 of 74,844 | 146,226 | 247 s | 4,488,811 | 280,426 | 534 s |
| Bengaluru | 23,851 of 46,656 | 84,138 | 210 s | 4,103,767 | 256,361 | 470 s |

Mean reward per decision in the last training episode (exploring at epsilon 0.05),
Q-table against Double DQN: -0.048 / -0.011 (New York), -0.033 / -0.025 (Chicago),
-0.018 / -0.014 (Bengaluru). The Double DQN's Huber loss falls from 0.117 to 0.086
(New York), 0.079 to 0.066 (Chicago) and 0.025 to 0.020 (Bengaluru).

Files in `data/models/<city>/`: `reposition.npz` (Q, visit counts, neighbour table)
and `reposition.json` (settings, reward normalisers, training history) for the
Q-table; `reposition_dqn.pt` (the online network's weights) and
`reposition_dqn.json` (settings, feature names, neighbour table, reward normalisers,
training history with the loss per episode) for the Double DQN.

## 4. How it fits with MOMAQL and the live engine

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
  its state, options, Q-values (the table's or the network's), visit counts (the
  Q-table only) and a plain reason, for example: "The Double DQN sent Hassan G. from
  Humboldt Park to West Garfield Park (2.7 km, 6 min): its network scores the move
  3.40 against 2.29 for staying. Forecast 5.2 requests an hour near West Garfield
  Park against 2.4 near Humboldt Park; Hassan is behind the fleet on value per hour."
* **Loading the Double DQN.** When a session starts the engine reads
  `reposition_dqn.json` and checks it against the city (options, features, neighbour
  zones, repositioning settings); no PyTorch is needed for that. The weights load on
  the first switch to the mode (about 1 s, mostly importing PyTorch) and are kept;
  the network's forward pass then takes about 25 microseconds per decision.
* The warm start (the days already played) runs without repositioning; the mode
  acts from the moment it is turned on. Moves under way finish when the mode
  changes.

## 5. Commands

```sh
cd FairFare/backend
../.venv/bin/python -m fairfare.reposition.train all                    # both models, about 33 min
../.venv/bin/python -m fairfare.reposition.train all --model qtable     # the Q-table only, about 11 min
../.venv/bin/python -m fairfare.reposition.train all --model dqn        # the Double DQN only, about 23 min
../.venv/bin/python -m fairfare.reposition.experiments all --seeds 3    # about 3 min
../.venv/bin/uvicorn fairfare.api.app:app --port 8000   # then Control room -> Repositioning: Q-table or Double DQN
node ../scripts/screenshots_reposition.mjs http://127.0.0.1:8000 ../docs/screenshots dqn
```

The Double DQN needs PyTorch (`torch` in `requirements.txt`, CPU only). The app has
three modes, live and offline: Off, Q-table and Double DQN (user test 4 removed the
random and highest-demand modes; user test 5 added the Double DQN).

API: `POST /api/session/control {"action": "reposition", "value": "off|rl|dqn"}`,
`POST /api/session {"reposition": "dqn"}`, `GET /api/repositioning`,
`GET /api/repositioning/decisions/{id}`, `GET /api/repositioning/results/{city}`.

## 6. Offline comparison (test week, 3 seeds, mean +- sd)

Three configurations on the same scenario per seed (same fleet, requests and
dispatcher, FairFare + riders): no repositioning, the Q-table and the Double DQN.
Seed 0 is the offline Results week; seeds 1-2 re-sample its requests (and, in New
York, the simulated fleet). "Wait" is the travel time from the driver to the pickup
at assignment (the research environment serves a request in the 5-minute slot it
arrives in). Repositioning cost = km driven empty to reposition x the city's value
per km; net value = total value - that cost. The "none" run of seed 0 is checked to
equal the offline FairFare + riders replay exactly (`identity_check` in each
`repositioning.json`), and the "none" and Q-table rows are identical to the ones
before the Double DQN was added.

### New York City

| Configuration | Served % | Wait min | Idle h/driver | Pickup km | Repo km | Repo cost $ | Total value $ | Net value $ | PT/FT value/h | Between var | Var(busy share) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| No repositioning | 98.0 ± 0.5 | 6.31 ± 0.15 | 18.0 ± 1.9 | 1.52 ± 0.04 | 0 | 0 | 42,767 ± 391 | 42,767 ± 391 | 0.968 ± 0.012 | 0.0168 ± 0.0126 | 0.0102 ± 0.0012 |
| Q-table | 98.3 ± 0.3 | 6.27 ± 0.13 | 17.8 ± 1.9 | 1.50 ± 0.03 | 418 ± 72 | 1,654 ± 283 | 43,301 ± 190 | 41,647 ± 473 | 0.960 ± 0.008 | 0.0246 ± 0.0089 | 0.0097 ± 0.0016 |
| Double DQN | 98.2 ± 0.5 | 6.25 ± 0.16 | 17.9 ± 1.9 | 1.49 ± 0.04 | 298 ± 56 | 1,177 ± 223 | 43,379 ± 459 | 42,202 ± 238 | 0.965 ± 0.007 | 0.0191 ± 0.0087 | 0.0090 ± 0.0011 |

### Chicago

| Configuration | Served % | Wait min | Idle h/driver | Pickup km | Repo km | Repo cost $ | Total value $ | Net value $ | PT/FT value/h | Between var | Var(busy share) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| No repositioning | 97.0 ± 0.1 | 7.23 ± 0.03 | 26.9 ± 0.0 | 2.19 ± 0.00 | 0 | 0 | 101,727 ± 779 | 101,727 ± 779 | 1.040 ± 0.018 | 0.0413 ± 0.0316 | 0.0053 ± 0.0006 |
| Q-table | 97.5 ± 0.0 | 7.05 ± 0.04 | 26.3 ± 0.1 | 2.11 ± 0.00 | 1,832 ± 29 | 6,568 ± 105 | 107,478 ± 267 | 100,910 ± 197 | 1.028 ± 0.027 | 0.0307 ± 0.0315 | 0.0051 ± 0.0004 |
| Double DQN | 97.3 ± 0.1 | 7.12 ± 0.05 | 26.6 ± 0.0 | 2.13 ± 0.02 | 911 ± 72 | 3,266 ± 257 | 105,729 ± 239 | **102,464 ± 440** | 1.042 ± 0.025 | 0.0522 ± 0.0495 | 0.0049 ± 0.0002 |

### Bengaluru (synthetic city)

| Configuration | Served % | Wait min | Idle h/driver | Pickup km | Repo km | Repo cost ₹ | Total value ₹ | Net value ₹ | PT/FT value/h | Between var | Var(busy share) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| No repositioning | 77.9 ± 0.6 | 14.98 ± 0.29 | 26.0 ± 0.1 | 3.93 ± 0.07 | 0 | 0 | 342,914 ± 14,064 | 342,914 ± 14,064 | 1.119 ± 0.033 | 19.68 ± 8.16 | 0.0149 ± 0.0017 |
| Q-table | 77.8 ± 0.6 | 15.05 ± 0.12 | 25.8 ± 0.1 | 3.94 ± 0.03 | 410 ± 56 | 10,697 ± 1,460 | 340,682 ± 11,501 | 329,985 ± 11,739 | 1.100 ± 0.047 | 16.63 ± 10.82 | 0.0148 ± 0.0031 |
| Double DQN | 77.7 ± 0.3 | 15.01 ± 0.33 | 25.9 ± 0.1 | 3.94 ± 0.09 | 198 ± 18 | 5,180 ± 470 | 342,206 ± 11,897 | 337,026 ± 12,295 | 1.123 ± 0.045 | 24.79 ± 12.11 | 0.0154 ± 0.0022 |

### Seed by seed

Seeds (of 3) on which a configuration is better; PT/FT: closer to 1.00.

| | Served | Idle | Repo cost | Total value | Net value | PT/FT | Between var |
|---|---|---|---|---|---|---|---|
| New York, Q-table vs none | 3 | 3 | 0 | 3 | 0 | 1 | 0 |
| New York, Double DQN vs none | 3 | 3 | 0 | 3 | 0 | 1 | 1 |
| New York, Double DQN vs Q-table | 2 | 0 | 3 | 2 | **3** | 3 | 3 |
| Chicago, Q-table vs none | 3 | 3 | 0 | 3 | 0 | 3 | 3 |
| Chicago, Double DQN vs none | 3 | 3 | 0 | 3 | **3** | 1 | 1 |
| Chicago, Double DQN vs Q-table | 0 | 0 | 3 | 0 | **3** | 0 | 0 |
| Bengaluru, Q-table vs none | 0 | 3 | 0 | 1 | 0 | 2 | 2 |
| Bengaluru, Double DQN vs none | 1 | 3 | 0 | 1 | 0 | 1 | 1 |
| Bengaluru, Double DQN vs Q-table | 1 | 1 | 3 | 2 | **3** | 0 | 1 |

### What the numbers show (and do not show)

* **The Double DQN beats the Q-table on net value in every city, on 3 of 3 seeds:**
  +1.3 % (New York), +1.5 % (Chicago), +2.1 % (Bengaluru). It drives 29 to 52 % fewer
  empty kilometres (298 / 911 / 198 against 418 / 1,832 / 410), and its total value
  is +1.4 / +3.9 / -0.2 % against no repositioning (the Q-table: +1.2 / +5.7 /
  -0.7 %).
* **Against no repositioning, it is the only model with a positive net effect, and
  only in Chicago:** net value +0.7 % (3 of 3 seeds). In New York (-1.3 %) and
  Bengaluru (-1.7 %) the empty kilometres still cost more than they add, less than
  the Q-table's -2.6 % and -3.8 %.
* Both models lower idle time on 3 of 3 seeds in every city; served riders change
  by +0.21 / +0.25 / -0.18 points (Double DQN) and +0.24 / +0.49 / -0.04 points
  (Q-table). Once riders count in dispatch (FairFare + riders serves 98.0 / 97.0 /
  77.9 % without repositioning, FairFare 65.2 / 39.2 / 51.7 % on the same weeks)
  there is little left for repositioning to fix.
* Pay fairness: the Double DQN is closer to PT/FT 1.00 than the Q-table in New York
  (3 of 3 seeds), not in Chicago and Bengaluru, where its between-group variance is
  higher (0.052 and 24.8 against 0.031 and 16.6, both with a large spread over seeds).
* This is the research lab's picture (docs/RESEARCH_LAB.md, section 6: Double DQN
  above the tabular mover on net value in all three cities, positive only in
  Chicago), now with the app's own dispatcher and protocol.
* Repositioning stays **off by default**: no model raises net value in all cities.
* These are three seeds of one test week.

## 7. Known limitations

* The offline comparison uses the research slot environment (5-minute slots,
  a request is served in its slot or lost), not the live engine's continuous
  time; the live engine uses the same rules and models but its service guarantee
  and Rider-tab rides are not part of the offline numbers.
* Three seeds of one test week per city; Bengaluru is synthetic.
* The reward is per driver (a shared model, but each driver's own return); it
  does not value other drivers' trips, so it can still crowd a zone, softened by
  the supply-aware demand gap.
* Weights and thresholds were set from reasoning, not tuned (no tuning on the
  test week). A validation sweep on held-out training-week samples is the honest
  way to tune them.
* The Double DQN uses the lab's settings unchanged: no hyperparameter search
  (network size, learning rate, replay size, target period) and one training seed.
* Tabular state: 4-hour time blocks and 3-level buckets; about a third to a half
  of the states were never visited, and there the table falls back to staying.
* The network has no zone identity among its features (it sees the options' numbers
  and the time), so it cannot learn a preference for one zone beyond what those
  numbers say.
* Moves go to the 6 nearest zones only; Bengaluru's large zones and rush-hour
  travel times leave few feasible moves at peak.
* The warm start of a live session (the days already played) has no
  repositioning.
* Demo mode (the in-browser mock) has no learned model and moves no cars.
