# Spec: frontend update 3 - user test 2 (agent: frontend)

> Superseded in user test 3: the "spotlight" / "Demo focus" and "Never leave a rider
> waiting" switches, `Session.spotlight` / `guarantee` / `focus_ids`,
> `Ride.searching_among` and `Decision.spotlight` were removed. Every ride competes with
> the whole fleet and the service guarantee is always on. See `docs/CONTRACTS.md` 6.2.


The app in `FairFare/frontend` works (181 Vitest tests, mock mode; read
`frontend/README.md`). The user tested it again. The backend is already fixed and
tested; read `docs/CONTRACTS.md` sections 6.2 (rules 9-14) and 7 for every new field.
You own only `FairFare/frontend/**`. No git. Test first (Vitest), then implement.
Keep the visual language: Uber-like phone apps, a dark control room.

## What the user asked, and what the backend now gives

1. **"You earn -$0.61, why would a driver accept that?"** The card showed the
   thesis's *dispatch score* (trip value minus the empty drive at the same per-km
   rate). Now `Offer.earn` is the driver's **pay** = `driver_share` x `fare`, always
   positive. The score is `Offer.dispatch_value` (= `trip_value - deadhead_cost`).
   Rule for the whole app: **pay** = take-home money; **value** = the rule's score.
   Never label value as pay or earnings.
2. **"I need to choose any of the 200 drivers, see their full info and accept or
   reject rides. Placement must be perfect."** `GET /api/drivers` lists every driver
   (`DriverSummary`); `/api/drivers/{id}` and the Driver tab already work for any id;
   any driver open in a Driver tab joins the demo focus (`Session.focus_ids`), so
   rider-tab rides can reach them.
3. **"Search barely shows places that exist. Hardcoded?"** Search is live
   OpenStreetMap (Photon), now inside the city box *and* wider, exact names first.
   Each result has `can_pickup`, `can_dropoff`, `outside_km`. Drop-offs up to 30 km
   outside the area are allowed (priced to the point); pickups must be inside.
4. **"A ride from a map-picked point never gets accepted."** Backend service
   guarantee: a rider-tab ride is never left waiting while a driver is free within
   reach; nobody in reach -> the pickup radius grows each minute (removed in user
   test 4: the reach never grows and a ride waits at most 2 minutes). `Session.guarantee`.
5. **Ambiguous text** ("Drivers are matched every 30 seconds, fairly to pay per hour",
   "Offering your ride to Ramesh, Suresh and Mohan"), and anything hardcoded.

## Changes (each with tests first)

1. **Offer card** (`pages/driver/DriverPanels.jsx`): "You earn" = `offer.earn` (pay),
   under it "75% of the $7.02 fare" from `driver_share` and `fare`. Pickup line:
   "1.7 km · 6 min away · unpaid". Remove the "trip - empty drive" line from the card
   (the score belongs to "Why this driver?"). No negative numbers on driver screens.
2. **Driver picker** (`pages/Driver.jsx` + a new `pages/driver/DriverPicker.jsx`):
   the top segmented control becomes `[Ramesh] [Suresh] [Mohan] [All drivers ▾]`, the
   fourth segment showing a users icon and "All" (or the chosen driver's first name
   when a non-persona is selected, with the segment active). Same height, same
   radius, equal segment widths, no overflow at 360 px. Tapping it opens a
   full-height sheet "Choose a driver": a search box (name, zone, car), filter chips
   (All · Online · Full-time · Part-time · In-between), the three demo drivers pinned
   on top with a "Demo" badge, then every driver: avatar initials with a group-colour
   ring, name, status pill (Offline / Idle / Offered / To pickup / On trip), zone, hours
   this week, pay per hour, trips; a "Driving now" marker on drivers open in a Driver
   tab (`manual`). Sorted: online first, then by name. Selecting sets `?id=` and closes
   the sheet; the persona tabs stay one tap away. Refresh the list while open (every
   ~3 s). Test: opening, filtering, searching, selecting a fleet driver changes `?id`
   and the header; the segment labels.
3. **Driver "My week" / headers**: earnings and pay per hour are pay (`week.earnings`,
   `week.rate`, `fleet.*`), labelled "pay".
4. **Rider search** (`pages/rider/PlaceSearch.jsx`): one ranked list, as the server
   orders it. Pickup field: rows with `can_pickup` are selectable; the rest greyed
   with "Pickups only inside FairFare's {city} area". Drop-off field: `can_dropoff`
   rows selectable; those with `outside_km > 0` get a small badge "6.2 km outside the
   area"; rows with `can_dropoff` false greyed "Too far: 312 km away". Keep the
   searching / offline / empty states. Map taps follow the same rules.
5. **Suggestions** (rider home sheet): replace the hardcoded "Popular this evening"
   rows with `GET /api/suggestions?lat&lon&limit=3` for the current pickup:
   heading "Popular from here at this hour", each row "about 23 rides an hour"
   (`rides_per_hour`, rounded). If the call fails or is empty, hide the block.
6. **Rider copy**: searching state title "Finding your driver"; if
   `ride.searching_among` is a list: "FairFare is choosing between Ramesh K., Suresh P.
   and Mohan S. (demo focus: the drivers you can watch)"; if null: "FairFare is
   choosing the driver nearby who keeps pay per hour fair". Use
   `session.algorithm_name` instead of "FairFare" when another rule runs. Remove "every
   30 seconds" and similar internal details anywhere. Quote sheet: "Your driver is
   chosen by {algorithm_name}" with an info button linking to `/learn`.
7. **Control room**: KPI tile "Per hour, part-time ÷ full-time" with two clearly
   labelled numbers: **Value** (`rate_ratio`, the thesis measure the rule balances,
   tone from it) and **Take-home pay** (`pay_ratio`); sub line "1.00 = equal".
   Between-group tile: "Between-group variance of value per hour (thesis measure)".
   Top bar switches, each with a one-line tooltip: "Demo focus" (`spotlight`: "Rides
   you book in the Rider tab go first to the demo drivers and drivers open in a Driver
   tab") and "Never leave a rider waiting" (`guarantee`). The event feed and story
   overlay use "pay" for money paid and "value" for scores.
8. **Decision sheet** (`components/DecisionSheet.jsx`): one line under the title:
   "Score = value − pay penalty − access penalty + future value. Value is the trip's
   worth minus the empty drive to the pickup; it is a dispatch score, not the driver's
   pay." Candidate columns: pickup, value per hour (`rate`), pay per hour
   (`pay_rate`), hours, score bars. Keep the demo-focus badge, reworded "Demo focus".
9. **Compare / Results**: label the existing ratio "value per hour, PT ÷ FT (thesis
   measure)" and add the take-home pay ratio (`pay_ratio`) next to it (Results table
   column; Compare headline line "Take-home pay: 1.27 → 1.03").
10. **Copy audit**: search every user-facing string in `src/` (grep for quotes in JSX
    and template strings). Remove internal jargon (spotlight, round, slot, omega,
    MOMAQL without a plain explanation), anything vague ("fairly"), and any number
    that is not computed from the API. Make each sentence say exactly what happens.
    List every string you changed in your report.
11. **Mock parity**: the mock backend implements `/api/drivers`, `/api/suggestions`,
    pay fields (`earn` = share x fare), `dispatch_value`, `guarantee` (+ control
    action), `focus_ids`, `searching_among`, `can_pickup`/`can_dropoff`/`outside_km`,
    `pay_ratio` in metrics, compare frames and results rows. Update
    `src/api/contract.js` key lists and their test.

## Check with the real backend

`npx vite build`, then the real server on a spare port as a background process from
`FairFare/backend`: `../.venv/bin/uvicorn fairfare.api.app:app --port 8765` (about 10 s
to warm up). Screenshots: `node ../scripts/screenshots.mjs http://127.0.0.1:8765
/tmp/ff_shots` from `FairFare/frontend` (it uses mobile emulation and WebGL). Open
them and fix what looks wrong; also capture the driver picker open (add a step or a
small extra script under `/tmp`). Book a ride from the suggested pickup and from a
map-picked point: both must be accepted within a minute. Stop the server. Never stop
processes on ports 8000 or 4173.

## Done when

`npm test` green, `npm run build` clean, screenshots checked, and a short report:
what changed, every user-facing string changed, test counts, what the screenshots
showed, and anything you had to interpret.
