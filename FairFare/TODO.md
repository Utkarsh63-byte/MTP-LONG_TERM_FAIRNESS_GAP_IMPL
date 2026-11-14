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

## Phase 4 - finish
- [x] Full test run: backend 260 passed (2 network tests skipped), frontend 181 passed
- [x] One-command start (`scripts/run.sh`), README with a 5-minute demo script
- [x] Local commit on `fairfare-app` (no push); live server restarted on port 8000 with this code
- [ ] **User testing** of the three-tab demo (next)
- [ ] Public link: **ask the user first** (needs a tunnel tool such as cloudflared)
