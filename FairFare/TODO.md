# FairFare - todo list

Status: `[ ]` to do, `[~]` in progress, `[x]` done, `[!]` blocked or issue.
Contracts every part follows: [docs/CONTRACTS.md](docs/CONTRACTS.md).
Agent specs: [docs/specs/](docs/specs/). How to run: [README.md](README.md).

## Phase 0 - setup (lead) - done
- [x] New git branch `fairfare-app`
- [x] `FairFare/` folder, own venv `FairFare/.venv` (Python 3.14, research-pinned numeric stack)
- [x] Shared contracts (`docs/CONTRACTS.md`) and this todo list
- [x] Test harness: pytest config, conftest, research-folder safety check

## Phase 1 - core (lead, tests first) - done
- [x] `bundle.py`: schema, builder (research builders, cache writes blocked), loader, validator
- [x] Tiny test city (`testing.py`) used by every test suite
- [x] New York bundle from the research cache (read-only), tables byte-identical
- [x] Adapter: bundle -> research Scenario; NYC scenario identical to the research build
- [x] Runtime with personas (Ramesh full-time, Suresh and Mohan part-time)
- [x] Algorithm registry with the research algorithms, resync, explain
- [x] Training: omegas from a training-week warm-up, train brp / kang / ours per city
- [x] Train New York models (60 episodes, 3 min)

## Phase 2 - parallel sub-agents (tests first) - done
- [x] Chicago: Taxi Trips March 2019 (1.37 M rows, 1.14 M kept), 200 real schedules from Taxi ID
- [x] Bengaluru: synthetic city (clearly labelled), 48 zones, about 20k trips/day
- [x] Algorithms: nearest, hungarian, ours_hungarian, nash_hours, maxmin_rate, computed Learn content
- [x] Engine + API: exact replay, live engine, REST + WebSocket
- [x] Frontend: Home, Rider, Driver, Control room, Compare, Learn, Results; mock mode

## Phase 3 - integration (lead) - done
- [x] Train Chicago (4 min) and Bengaluru (1.5 min) models
- [x] `experiments.py` + tests: offline results, 12 rules x 3 cities (`data/results/`)
- [x] User test: a rider-tab ride never reached the Driver tab -> **spotlight** dispatch
      (rider-tab rides go to Ramesh / Suresh / Mohan first, the rule still decides), suggested
      pickup, persona homes within reach of each other, all three start a shift at 18:00,
      zero-length rides refused, a forced pick prefers a trip that pays
- [x] User test: typed places "not found" -> `/api/search` + `/api/reverse` (city places, then
      OpenStreetMap via Photon; out-of-area places labelled), OpenFreeMap tiles
- [x] Frontend v2: live search, tap-to-pick, spotlight UI, Driver-tab "your ride went to X - why?"
      toast, paused banner, offer card shows trip value minus empty drive (181 tests)
- [x] Live PT/FT ratio waits for 3 drivers per group (no Monday-morning spikes)
- [x] Default city New York (the thesis scenario; personas behave as in the story)
- [!] Finding: in Chicago the learned value table keeps Ramesh idle at his valuable home zone
      (1 trip in 54 h); offline, 3 of 164 long-hours drivers earn < 10% of the fleet rate under
      FairFare (Nash: 0). Research-method issue (weak within-group weight); left as is, documented
- [x] Algorithm Handbook, PDF (52 pages) + DOCX, generated with computed numbers
- [x] Three-tab walk-through on the real backend (`scripts/e2e_check.py`), screenshots
      (`scripts/screenshots.mjs` -> `docs/screenshots/`)

## User test 2 - fixes (tests first) - done
- [x] Negative "You earn": it was the thesis's dispatch score. Drivers are now paid
      `driver_share` x fare (75% New York and Chicago, 80% Bengaluru), always positive; the
      score stays in "Why this driver?" as value. Offline results add take-home pay ratios
- [x] Rides never accepted: service guarantee (rider-tab rides never left waiting next to a
      free driver; background rides after 2 min; pickup radius grows for unreachable rides)
- [x] Driver tab can drive any of the 203 drivers (`/api/drivers`, picker sheet); any driver
      open in a Driver tab joins the demo focus
- [x] Search: OpenStreetMap inside the city box and wider, exact names first; drop-offs up to
      30 km outside the area; pickups inside only; every result says which it allows
- [x] Suggestions computed from the trip data (`/api/suggestions`), no hardcoded lists
- [x] Copy audit: "pay" only for take-home money, "value" for the rules' score; vague and
      internal wording removed (frontend 288 tests, backend 279 tests)

## User test 3 - a proper app (tests first)
User asks: keep 10 rules (drop "Batch optimal matching" and "Max-min value per hour"
everywhere), no confusing switches, start each city at its current local time, a
cleaner "Choose the dispatch rule", then test in depth and explain everything.
- [x] A. Ten rules: registry (with `fair_means` / `matching` words), new_policies, Learn
      (matching concept now names the rules that match optimally; max-min concept gone),
      live explanations, handbook (48 pages, 35 drill questions), tests, offline results
      (rerun: the ten rules' numbers are byte-identical; stale frames deleted), frontend
      mocks and fixtures, docs
- [x] B. No switches: "Demo focus" removed (every rider-tab ride competes fleet-wide; the
      suggested pickup sits next to the Driver-tab drivers); the service guarantee is
      always on (app service layer, same for every rule, said in "Why this driver?")
- [x] C. Current local time: each live session starts at the city's local weekday and
      time (meta.timezone) mapped into a 7-day window of real data with 5-6 days of
      history; Restart starts again from the new current time; personas' shifts are
      relative to the start; Session has `timezone`, `local_start`, `data_window`
- [x] D. Frontend: switches and demo-focus copy gone, Home rule chooser redesigned (radio
      list by family + detail card with the city's offline numbers), Control room clock
      says "Replaying <day of data>", Rider shows "N free drivers within 2 km", story
      "Ramesh or Suresh?" (was "Friday 6 pm"), mock parity (Bengaluru time)
- [x] E. Tested: backend 323 passed (2 network skipped), slow NYC identity 3 passed,
      frontend 288 passed; every weekday and edge times of the mapping; e2e 4 rides each
      in New York, Chicago and Bengaluru (all completed; offers reach a Driver tab exactly
      when the rule picks that driver); restart re-maps all three cities; screenshots
- [x] F. Docs (CONTRACTS, README, specs), local commit

## User test 4 - riders count (tests first)
User asks: no rider refused when a driver is in reach, a rider-side algorithm, no long
waits ("waiting not more than 2 min"), remove what was never asked for (highest-demand
and random repositioning), implement what the research lab supports.
- [x] Research lab E8-E10 (docs/RESEARCH_LAB.md): refusal metric, no-refusal floor,
      rider-side learned value (no gain, not taken), wider reach (long pickups, not taken)
- [x] `ours_riders` FairFare + riders: FairFare's fair scores, no learned future value,
      rider term U x 0.5 x (1 + waited / patience), optimal matching, no refusals;
      `rider_term.json` from the training week (`training --rider-term`); the app's
      default rule; offline week equal to the lab's rule array for array
- [x] Live engine: riders wait at most 2 minutes, the service guarantee steps in at a
      background ride's last round, the pickup reach never grows, `Candidate.rider`
- [x] Learn (rule + Gap 3 concept, computed), handbook (ten rules, Gap 3, drill),
      offline results rerun (the nine other rules byte-identical), frontend (rule
      chooser default, rider term in the score bar, mock parity, fixtures)
- [x] Repositioning: random and highest-demand removed from the app and its offline
      comparison (kept as lab baselines only); RL table retrained with FairFare +
      riders; comparison rerun (net value -2.6 / -0.8 / -3.8 %, stays off by default)
- [x] Docs (CONTRACTS, README, specs, REPOSITIONING, RESEARCH_LAB), local commit
## User test 5 - Double DQN repositioning in the app (tests first)
User asks: implement the Double DQN repositioning that was lab-only (add PyTorch if
needed), test it thoroughly.
- [x] PyTorch 2.15.0 (CPU) in the venv and `requirements.txt`
- [x] `reposition/dqn.py`: the lab's network (43-64-64-7), Double DQN targets, Huber
      loss, Adam, replay, target copies, masking; features in `core.py` (the lab's,
      tested equal); one gradient step tested equal to the lab's numpy step
- [x] Same transitions and rewards as the Q-table (`sim.py` learns through either);
      `train.py --model qtable|dqn|both`; the Q-table's training is bit-identical
- [x] Trained for all three cities (2.4 / 4.5 / 4.1 million transitions, deterministic);
      offline comparison with three configurations (the none and Q-table rows are
      unchanged): Double DQN above the Q-table on net value in every city, positive
      against no repositioning only in Chicago; stays off by default
- [x] Live mode `dqn` (settings checked when a session starts, weights loaded with
      PyTorch on first use), reasons with the network's scores, API, Control room
      (Off / Q-table / Double DQN), decision view, mock parity, screenshots 11-13
- [x] Tested: new backend and frontend tests, full suites, live check in three cities,
      e2e rides with the Double DQN on
- [x] Docs (REPOSITIONING, README, CONTRACTS, RESEARCH_LAB), local commit
## Phase 4 - finish
- [x] Full test run: backend 260 passed (2 network tests skipped), frontend 181 passed
- [x] One-command start (`scripts/run.sh`), README with a 5-minute demo script
- [x] Local commit on `fairfare-app` (no push); live server restarted on port 8000 with this code
- [ ] **User testing** of the three-tab demo (next)
- [ ] Public link: **ask the user first** (needs a tunnel tool such as cloudflared)
