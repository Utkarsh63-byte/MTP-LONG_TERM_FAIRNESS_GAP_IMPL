"""Chapters 10-11: the live engine and the complete API / WebSocket flow."""
from __future__ import annotations

import diagrams as D
from facts import money, num, pct
from markup import (box, chapter, code, figure, formula, h2, h3, join, kv, ol, p, table, two, ul)

S = D.sequence


# ---------------------------------------------------------------------------
# Chapter 10
# ---------------------------------------------------------------------------
def _dispatch_flow() -> str:
    W = 680
    x, w = 150, 380
    steps = [
        ("rows", "Waiting rides (searching), oldest first", "rows = sorted(_waiting) · cols = drivers with status idle"),
        ("ctx", "Build a research SlotContext", "U, occupancy from the DISPATCHER tables · radius per ride · declined drivers off"),
        ("sync", "registry.resync(policy, fleet state)", "trackers rebuilt from what really happened (cum_utility, busy)"),
        ("expl", "registry.explain(policy, ctx, row) for every ride", "score parts per candidate, best first"),
        ("assign", "policy.assign(ctx) → pairs", "the rule decides (same code as offline)"),
        ("guar", "Service guarantee (app layer)", "rider-tab ride at once, background ride after 120 s → rule's best-ranked driver"),
        ("cf", "Counterfactual: shadow rule on the same state", "kang (or ours when the session runs kang)"),
        ("dec", "Decision record + explanation sentence", "kept for GET /api/decisions/{id} (last 500)"),
        ("act", "Manual driver? → offer (15 real s)  ·  else → start trip", "value u credited now; pay at drop-off"),
    ]
    N, E = [], []
    y = 6
    for i, (sid, title, line) in enumerate(steps):
        kind = "engine" if sid not in ("assign", "expl", "sync") else "rule"
        if sid == "guar":
            kind = "ext"
        N.append(dict(id=sid, x=x, y=y, w=w, h=40, title=title, lines=[line], kind=kind, ts=10.5, ls=8.6))
        if i:
            E.append(dict(a=steps[i - 1][0], sa="s", b=sid, sb="n", colour=D.INK))
        y += 52
    N.append(dict(id="t", x=6, y=6, w=124, h=40, title="every 30 s", lines=["simulated time"], kind="data",
                  ts=10.5, ls=8.6))
    E.append(dict(a="t", sa="e", b="rows", sb="w", colour=D.GREY))
    return D.boxes(N, E, width=W, height=y)


def _status_svg() -> str:
    N = [
        dict(id="search", x=6, y=22, w=92, h=44, title="searching", lines=["waiting list"], kind="browser"),
        dict(id="offered", x=150, y=22, w=92, h=44, title="offered", lines=["manual drivers"], kind="browser"),
        dict(id="arriving", x=294, y=22, w=92, h=44, title="arriving", lines=["to the pickup"], kind="browser"),
        dict(id="ontrip", x=438, y=22, w=92, h=44, title="on_trip", lines=["rider in car"], kind="browser"),
        dict(id="done", x=582, y=22, w=92, h=44, title="completed", lines=["pay credited"], kind="server"),
        dict(id="exp", x=6, y=104, w=92, h=40, title="expired", lines=["15 min, no driver"], kind="ext", ls=8.5),
        dict(id="can", x=294, y=104, w=92, h=40, title="cancelled", lines=["by the rider"], kind="ext"),
        dict(id="d_off", x=6, y=184, w=104, h=40, title="offline (0)", lines=["not on shift"], kind="data"),
        dict(id="d_idle", x=148, y=184, w=104, h=40, title="idle (1)", lines=["free"], kind="server"),
        dict(id="d_off2", x=290, y=184, w=104, h=40, title="offered (4)", lines=["offer open"], kind="browser"),
        dict(id="d_pick", x=432, y=184, w=104, h=40, title="to_pickup (2)", lines=["empty drive"], kind="engine"),
        dict(id="d_trip", x=574, y=184, w=100, h=40, title="on_trip (3)", lines=["paid drive"], kind="engine"),
    ]
    E = [
        dict(a="search", sa="e", b="offered", sb="w", colour=D.INK, label="dispatch"),
        dict(a="offered", sa="e", b="arriving", sb="w", colour=D.INK, label="accept"),
        dict(a="search", sa="n", b="arriving", sb="n", colour=D.INK, label="dispatch, auto driver", my=8,
             af=0.7, bf=0.3),
        dict(a="arriving", sa="e", b="ontrip", sb="w", colour=D.INK, label="pickup"),
        dict(a="ontrip", sa="e", b="done", sb="w", colour=D.INK, label="drop-off"),
        dict(a="offered", sa="s", b="search", sb="s", colour=D.GREY, label="decline / 15 s", dashed=True, my=84),
        dict(a="search", sa="s", b="exp", sb="n", colour=D.GREY, dashed=True, af=0.3, bf=0.3),
        dict(a="arriving", sa="s", b="can", sb="n", colour=D.GREY, dashed=True),
        dict(a="d_off", sa="e", b="d_idle", sb="w", colour=D.INK, label="shift"),
        dict(a="d_idle", sa="e", b="d_off2", sb="w", colour=D.INK, label="offer"),
        dict(a="d_off2", sa="e", b="d_pick", sb="w", colour=D.INK, label="accept"),
        dict(a="d_pick", sa="e", b="d_trip", sb="w", colour=D.INK, label="pickup"),
        dict(a="d_trip", sa="s", b="d_idle", sb="s", colour=D.GREY, dashed=True, my=240, label="drop-off"),
    ]
    return D.boxes(N, E, width=680, height=250)


def ch10(F) -> str:
    e = F.engine
    win_rows = []
    for c in F.cities:
        for w in c.windows:
            win_rows.append([c.name, w.local.strftime("%a %d %b %Y, %H:%M"), f"{w.start} → {w.end}",
                             w.data_time.strftime("%a %d %b %Y, %H:%M"), f"{w.start_t:,.0f} s"])
    t = F.city["nyc"].tariff
    return join(
        chapter("ch10", 10, "Live engine: andar kya chalta hai",
                "`engine/live.py` ka `LiveEngine`: ek city, ek rule, continuous simulated time. Har number "
                "research code se, upar se offers, pay aur explanations."),
        h2("ch10-session", "Session kya hai"),
        kv([
            ("Ek session", "ek city + ek rule + ek `LiveEngine`. Saare browser tabs isi ko share karte hain."),
            ("Clock", "`t` = window ke pehle din 00:00 se seconds. `advance(real_dt)` time ko `real_dt × speed` "
             "badhata hai (default speed 10×, range 0-3600). 7 din ke data ke baad session ruk jaata hai."),
            ("Do utility models", "`self.du` = dispatcher (pre-test-week tables) jispe rule decide karta hai; "
             "`self.world` = sach (saare trips) jisse value, occupancy aur travel minutes aate hain."),
            ("Constants", f"dispatch har {e.dispatch_s} s, offer {e.offer_s} real s, ride patience {e.patience_s // 60} min, "
             f"guarantee {e.guarantee_s} s, history har {e.history_s // 60} min, last {e.decisions_keep} decisions, "
             f"explanation mein top {e.top_candidates} candidates."),
        ]),
        h2("ch10-window", "Live window: city ka local time data pe map"),
        p(f"`adapter.live_window(meta, now)`: city ke timezone mein *abhi* ka weekday aur time lo. Data = "
          f"training week + test week (14 din). Un dinon mein se jo (a) same weekday ho, (b) apne pehle "
          f"{F.history_days} poore din chhode, (c) baad mein window poori ho sake, unme se **sabse late** din chuno. "
          f"Window us din se {F.history_days} din pehle 00:00 se shuru, {F.window_days} din lambi. Start = "
          f"{F.history_days} din + aaj ka time of day."),
        figure(D.window_timeline(["day 1", "day 2", "day 3", "day 4", "day 5", "day 6", "day 7"], 5, 0.75),
               "7-day window: 5-6 din history (warm start mein replay) aur 1-2 din live."),
        table(["City", "Local time (example)", "Data window", "Data moment it maps to", "start_t"], win_rows,
              align="lllll", cls="compact", caption="facts computed with adapter.live_window"),
        p("*Restart live demo* naya local time leta hai. Control room ka clock batata hai kaunsa data din "
          "replay ho raha hai (\"Replaying Fri 25 Mar 2016\"). Offline Compare/Results fixed test week pe hain."),
        h2("ch10-warm", "Warm start: hafta pehle se chala hua"),
        ol([
            "`run_replay(scenario, policy, dispatch_utility, stop_slot=s0, record_hours=True)`: window ke shuru "
            "se start slot tak, **session ke rule** se, research environment line by line.",
            "Fleet state copy: `cum_utility` (value), `busy_slots`, `n_trips`, har driver ka zone, online seconds.",
            "Jo replayed trips start time se pehle khatam ho gayi, unka pay (fare × share) `earned` mein; recent "
            "trips list bhi.",
            "Jo driver start pe busy hai, use trip ke beech mein rakho (`_resume_trip`): pickup se pehle hai toh "
            "*to_pickup* path, warna *on_trip*, sahi pickup/drop-off events ke saath.",
            "Har ghante ke snapshots se history (ratio, between, total value) bhar do, taaki charts poore hafte "
            "ke dikhen.",
            "Phir `step()` se exact second tak (slot ke beech ka time bhi).",
        ]),
        box("idea", "Isliye rule badalne pe *Restart* zaroori hai agar poora hafta naye rule se dekhna ho: "
                    "warm start session ke rule se hi replay hota hai. Control room se mid-week rule badalna "
                    "(`set_algorithm`) ab tak ki earnings rakhta hai aur aage naya rule chalata hai."),
        h2("ch10-events", "Event loop (sab kuch time order mein)"),
        table(["Priority (same time)", "Event", "Kya hota hai"], [
            ["0", "arrival", "background ride ya surge copy waiting list mein (expiry event +15 min)"],
            ["1", "drop-off", "ride completed, pay credit, driver idle (ya offline agar shift khatam)"],
            ["2", "slot boundary (5 min)", "shift changes: online/offline; din badla toh 'today' counters"],
            ["3", "dispatch (30 s)", "ek dispatch round (agla section)"],
            ["4", "pickup", "rider gaadi mein, trip path shuru, drop-off event schedule"],
            ["5", "expiry", "15 min se waiting ride expired"],
            ["6", "history (10 min)", "chart ke liye ek point"],
        ], align="cll", cls="compact"),
        p("`_run_until(target)` hamesha sabse pehla event uthata hai (arrivals ek sorted array se, baaki heap "
          "se, slot/dispatch/history counters se). Har event ka time exact compute hota hai, isliye "
          "`step(3600)` aur 120 × `step(30)` bilkul same city banate hain. Drop-off ki priority dispatch se "
          "pehle hai: boundary pe free hua driver usi round mein mil sakta hai (research environment jaisa)."),
        h2("ch10-bg", "Background rides aur surge"),
        ul([
            "Background rides = window scenario ki thinned **real trips** (Bengaluru: generated). Arrival time = "
            "trip ka minute + random 0-59 s; pickup aur drop-off zone ke andar random points.",
            "Fare city tariff se; ride 15 minute wait karti hai, phir expire.",
            "Surge < 1: har ride probability `surge` se aati hai. Surge > 1: extra copies "
            "(⌊surge − 1⌋ + ek aur fractional probability se), slot mein random time pe. Surge fare ko bhi "
            "`× max(1, surge)` karta hai.",
        ]),
        h2("ch10-dispatch", "Dispatch round, step by step"),
        figure(_dispatch_flow(), "LiveEngine._dispatch_round: orange = rule ka code (registry), purple = "
                                 "engine, red = app ki service guarantee."),
        kv([
            ("Radius", f"Ride feasible tab jab `dist(driver zone, pickup zone) ≤ radius`. Background ride: city "
             f"ka max pickup km. Rider-tab ride: har minute ke wait pe +{pct(e.radius_growth, 0)} (max "
             f"{e.radius_max:g}×). Asar tabhi padta hai jab paas mein koi free driver na ho, warna guarantee "
             f"use turant bhej deta hai."),
            ("Declined", "Jis driver ne is ride ko decline kiya ya offer time out hua, woh is ride ke liye "
             "infeasible."),
            ("Service guarantee", f"Rule \"no action\" le sakta hai (har score ≤ 0). Live service mein rider free "
             f"driver ke paas khada na rahe, isliye: rider-tab ride **turant**, background ride {e.guarantee_s} s "
             f"wait ke baad, rule ke **apne best-ranked** free driver (jiski trip ki value > 0 ho, warna pehla) "
             f"ko. Har rule ke liye same, hamesha on, aur decision ki explanation batati hai. Thesis ka hissa "
             f"nahi, app ki service layer hai."),
            ("Counterfactual", "Shadow rule (kang, ya session kang ho toh ours) ko same state pe resync karke "
             "poocha jaata hai ki woh kise bhejta; *Why this driver?* mein dikhta hai."),
        ]),
        h2("ch10-offers", "Offers (Driver tab wale drivers)"),
        ul([
            "Driver *manual* tab hota hai jab uska Driver tab khula ho (WebSocket hello with `driver_id`).",
            f"Manual driver chuna gaya → `Offer`: pickup km/min, trip km/min, fare, **pay** (You earn), "
            f"dispatch value, trip value, deadhead cost, traffic. Timer **{e.offer_s} real seconds** "
            f"(`expires_real` wall clock pe, simulated speed se nahi).",
            "Accept → trip offer ke hi numbers se shuru. Decline / time out → ride wapas waiting, aur woh driver "
            "us ride ke liye block. Shift khatam ya driver offline → offer *withdrawn*.",
            "Tab band hua (aakhri socket) → driver manual nahi raha; khula offer apne aap accept.",
        ]),
        h2("ch10-states", "Ride aur driver states"),
        figure(_status_svg(), "Upar: ride statuses. Neeche: driver statuses (tick mein code number)."),
        h2("ch10-money", "Paisa: value vs pay, fare, traffic"),
        formula("""
fare = max(min fare, base + per-km × km + per-min × min) × max(1, surge)   ‖ rider ka fare
pay = driver share × fare                                                  ‖ at drop-off → earned
u = world utility(g, s, d, profile)                                        ‖ at assignment → cum_utility
min = τ_p(s, d) × traffic   (+ extra minutes beyond the area)              ‖ traffic slider: minutes only
""", title="Live money"),
        p(f"NYC tariff: {money(t['base'], '$')} + {money(t['per_km'], '$')}/km + {money(t['per_min'], '$')}/min, "
          f"min {money(t['min_fare'], '$')}, share {pct(t['driver_share'], 0)}. Baaki cities Chapter 6 ki tariff "
          f"table mein."),
        ul([
            "Traffic slider (0.25-4) sirf **minutes** badhata hai: ETA, trip time, occupancy, fare ke minutes. "
            "Value (u) ghante ki tables se aati hai, slider se nahi.",
            f"Rider-tab drop-off service area ke bahar {e.max_dropoff_out_km:g} km tak ho sakta hai: extra hissa "
            f"`{e.road_factor} × straight-line km`, us ghante ki city speed pe. Pickup hamesha area ke andar.",
            "Cancel during *arriving*: driver jahan hai wahin ruk jaata hai, value wapas minus, kuch nahi kamata.",
        ]),
        h2("ch10-shifts", "Shifts aur GO button"),
        p("Har slot boundary pe: `desired = override (GO/Offline) ya schedule`. Offline + desired → online (nayi "
          "shift ho toh ghar ke zone mein). Idle/offered + not desired → offline (offer withdraw). Busy driver "
          "trip khatam karke offline hota hai. Driver tab ka GO/Offline button override set karta hai."),
        h2("ch10-decisions", "Decisions aur \"kyun\" ki explanation"),
        ul([
            "Decision record: id, clock, ride, rule, chosen driver, candidates (top 8 + personas + chosen), har "
            "candidate ke `value, pay_penalty, access_penalty, future, score`, pickup km/min, hours, rate, busy "
            "share, counterfactual, aur ek **explanation sentence**.",
            "Sentence ka logic: chosen vs agla best. Sabse bada farq kis tukde mein hai (value, pay, access, "
            "future) woh wajah. Special cases: nearest (distance), Nash (welfare gain), REASSIGN (15% budget), "
            "\"higher scorer same round mein doosri ride ko gaya\", aur guarantee.",
            "Same first names (do Omar) hon toh initials rakhe jaate hain.",
        ]),
        h2("ch10-metrics", "Metrics, history aur tick"),
        ul([
            "Ratios (value aur pay) sirf ≥ 2 h online drivers pe, aur har group mein ≥ "
            f"{e.min_group} drivers hon tab (warna null: shuru mein ek-do drivers se ratio jhool jaata hai).",
            "Live **service rate** = served ÷ (served + expired). Average wait = pichhle ek ghante ke pickups. "
            "Offline served % se alag cheez hai.",
            "`tick` (~5 Hz): online drivers `[id, lat, lon, status, bearing, group, persona]`, rides "
            "`[id, status, plat, plon, dlat, dlon, driver]`, events; `metrics` sirf har 1 s.",
        ]),
        h2("ch10-stories", "Stories (Control room buttons)"),
        table(["Story", "Kya karti hai"], [
            ["`ramesh-or-suresh`", "Ramesh aur Suresh dono ke paas ek place se ~6 km ki ride banati hai; old rule "
             "aur FairFare dono se *usi snapshot* pe poochti hai."],
            ["`rush-hour`", "traffic 1.6 aur surge 1.5 set; do free drivers ke paas se shehar ke paar lambi ride."],
            ["`mohan-waiting`", "Mohan ke zone se ~5 km ki ride; batati hai woh kitni der se wait kar raha hai "
             "(ya abhi shift shuru hui)."],
        ], align="ll", cls="compact"),
        p("Story ek asli rider-tab ride banati hai (\"Story rider\"), jo phir session ke rule se normal dispatch "
          "hoti hai. Story sirf dikhati hai ki dono rules kya karte."),
    )


# ---------------------------------------------------------------------------
# Chapter 11
# ---------------------------------------------------------------------------
def ch11(F) -> str:
    e = F.engine
    rest = [
        ["GET", "`/api/health`", "-", "`{ok, app}`", "App.jsx (backend choice)"],
        ["GET", "`/api/cities`", "-", "cities (name, kind, currency, center, limitations, trained)", "Home, Compare, Results"],
        ["GET", "`/api/city/{id}/geo`", "-", "zones GeoJSON, nodes, places, center, bbox", "map pages"],
        ["GET", "`/api/search`", "`q, city, limit`", "results (in_area, can_pickup, can_dropoff), online", "Rider search"],
        ["GET", "`/api/reverse`", "`lat, lon, city`", "one place", "Rider map tap"],
        ["GET", "`/api/algorithms`", "`city`", "rules (fair_means, matching, gaps, trained)", "Home, Control, Compare"],
        ["GET", "`/api/session`", "-", "Session (or placeholder while loading)", "every page"],
        ["POST", "`/api/session`", "`{city, algorithm, speed}`", "Session (new engine)", "Home: Start / Restart"],
        ["POST", "`/api/session/control`", "`{action, value}`", "Session", "Control room, Paused banner"],
        ["POST", "`/api/quote`", "`{pickup, dropoff}`", "fare, km, min, ETA, driver_pay", "Rider"],
        ["POST", "`/api/rides`", "`{pickup, dropoff, rider_name}`", "Ride (searching)", "Rider"],
        ["GET", "`/api/rides/{id}`", "-", "Ride", "Rider (fallback poll)"],
        ["POST", "`/api/rides/{id}/cancel`", "-", "Ride (cancelled)", "Rider"],
        ["GET", "`/api/drivers`", "-", "every driver, briefly", "Driver picker (All)"],
        ["GET", "`/api/suggestions`", "`lat, lon, limit`", "busiest destinations this hour", "Rider home sheet"],
        ["GET", "`/api/drivers/personas`", "-", "Ramesh, Suresh, Mohan (Persona)", "Driver, Control"],
        ["GET", "`/api/drivers/{id}`", "-", "Persona (week, today, offer, ride, recent)", "Driver"],
        ["POST", "`/api/drivers/{id}/online`", "`{online: bool}`", "Persona", "Driver GO / Offline"],
        ["POST", "`/api/offers/{id}/accept`", "-", "Persona", "Driver offer card"],
        ["POST", "`/api/offers/{id}/decline`", "-", "Persona", "Driver offer card"],
        ["GET", "`/api/decisions/{id}`", "-", "Decision (candidates, counterfactual, explanation)", "Why? sheets"],
        ["GET", "`/api/compare/{city}`", "`a, b`", "hourly frames a vs b, scatter, summary rows", "Compare"],
        ["GET", "`/api/results/{city}`", "-", "methods rows, notes, thesis reference", "Results, Home card"],
        ["GET", "`/api/learn`", "-", "situation, concepts, algorithms, TD demo (cached)", "Learn"],
        ["POST", "`/api/scenario/{name}`", "-", "Story (also broadcast)", "Control stories"],
        ["GET", "`/{path}`", "-", "frontend/dist/index.html or asset", "browser"],
    ]
    ws = [
        ["client → server", "`{type: hello, role, driver_id}`", "ek baar; role rider/driver/control; driver tab us driver ko manual banata hai"],
        ["server → client", "`{type: session, session}`", "hello pe, aur session badle tab (build, control, play/pause)"],
        ["server → client", "`{type: tick, t, clock, speed, running, algorithm, drivers, rides, metrics, events}`", f"~5 per second; metrics max 1 per second"],
        ["server → client", "`{type: ride, ride}`", "rider-tab ride ka har badlaav"],
        ["server → client", "`{type: persona, driver}`", "~2 per second, sirf us driver ke tabs ko"],
        ["server → client", "`{type: story, story}`", "POST /api/scenario ke baad sab ko"],
    ]
    B, A, ST, TH, EN, P, X = "B", "A", "ST", "TH", "EN", "P", "X"
    seq_start = S([("SH", "scripts/run.sh", "data"), (A, "FastAPI\napi/app.py", "server"),
                   (ST, "AppState", "server"), (TH, "worker thread", "engine"), (EN, "LiveEngine", "engine")], [
        ("self", "SH", "build frontend if src changed (vite build)"),
        ("->", "SH", A, "uvicorn fairfare.api.app:app"),
        ("self", A, "create_app(): discover_cities(), routes"),
        ("->", A, ST, "lifespan → begin_default_build()"),
        ("self", ST, "default city: FAIRFARE_CITY, else first trained of nyc, chicago, bengaluru"),
        ("->", ST, TH, "asyncio.to_thread(_make_engine)"),
        ("->", TH, EN, "load_live_runtime(city, now)\nLiveEngine(runtime, 'ours')"),
        ("self", EN, "warm start: run_replay to the start slot, step to the exact second"),
        ("-->", TH, ST, "engine ready → play()"),
        ("->", A, ST, "ticker(): every 0.2 s → pump(dt)"),
        ("note", (ST, EN), "Engine banne tak GET /api/session placeholder deta hai (loading: true), city ke local time ke saath."),
    ])
    seq_load = S([(B, "Browser tab", "browser"), (A, "FastAPI", "server"), ("M", "mock.js\n(in browser)", "browser")], [
        ("->", B, A, "GET /rider  (any non-API path)"),
        ("-->", A, B, "index.html + JS assets (SPA)"),
        ("self", B, "App.jsx → chooseBackend()"),
        ("->", B, A, "GET /api/health  (2.5 s timeout)"),
        ("-->", A, B, "{ok: true, app: 'FairFare'}"),
        ("note", B, "ok → HTTP backend. Fail ya ?mock=1 → mock backend (same makeApi interface)."),
        ("->", B, "M", "createMockBackend()  (only in mock mode)"),
        ("self", B, "BackendProvider(store) → router → lazy page"),
    ])
    seq_home = S([(B, "Home tab", "browser"), (A, "FastAPI", "server"), (ST, "AppState", "server"),
                  (TH, "worker thread", "engine"), (EN, "LiveEngine", "engine")], [
        ("->", B, A, "GET /api/session · GET /api/cities"),
        ("->", B, A, "GET /api/algorithms?city=nyc · GET /api/results/nyc"),
        ("-->", A, B, "rule list (fair_means, matching, gaps) + offline numbers for the card"),
        ("sep", "user picks city + rule, clicks Start"),
        ("->", B, A, "POST /api/session {city, algorithm}"),
        ("->", A, ST, "validate rule → build(cid, algo)"),
        ("ws", ST, B, "ws: session {loading: true} to every tab"),
        ("->", ST, TH, "to_thread(_make_engine)"),
        ("self", TH, "runtime(): live_window(meta, now) → build_window_scenario → personas"),
        ("->", TH, EN, "LiveEngine(runtime, algo) → warm start"),
        ("-->", TH, ST, "new engine; manual drivers re-applied; play()"),
        ("ws", ST, B, "ws: session {loading: false, local_start, data_window}"),
        ("-->", A, B, "200 Session → store.dispatch(session)"),
    ])
    seq_ws = S([("R", "Rider tab", "browser"), ("DR", "Driver tab\n(id 200)", "browser"), ("C", "Control tab", "browser"),
                (A, "FastAPI /ws", "server"), (EN, "LiveEngine", "engine")], [
        ("->", "R", A, "WS /ws  hello {role: rider}"),
        ("ws", A, "R", "session"),
        ("->", "DR", A, "hello {role: driver, driver_id: 200}"),
        ("->", A, EN, "add_manual(200) → set_manual(200, True)"),
        ("ws", A, "DR", "session + persona"),
        ("->", "C", A, "hello {role: control}"),
        ("ws", A, "C", "session"),
        ("sep", "har 0.2 s (ticker)"),
        ("ws", A, "R", "tick (drivers, rides, events, metrics ≤ 1/s)  → all tabs"),
        ("ws", A, "DR", "persona (~2/s) → only driver 200's tabs"),
        ("sep", "tab closed"),
        ("->", "DR", A, "socket closes"),
        ("->", A, EN, "remove_manual(200): last socket → set_manual(False); open offer auto-accepted"),
        ("note", (A, EN), "WebSocket sirf server → browser data ke liye. Actions hamesha REST se jaate hain."),
    ])
    seq_ride = S([("R", "Rider tab", "browser"), (A, "FastAPI", "server"), (EN, "LiveEngine", "engine"),
                  (P, "Rule (policy)", "rule"), (X, "Photon", "ext")], [
        ("->", "R", A, "GET /api/search?q=penn&city=nyc"),
        ("->", A, X, "places first, then 2 Photon searches (box + centre)"),
        ("-->", A, "R", "results: in_area, can_pickup, can_dropoff"),
        ("->", "R", A, "GET /api/suggestions?lat&lon&limit=3"),
        ("->", "R", A, "POST /api/quote {pickup, dropoff}"),
        ("->", A, EN, "quote(): zones, km, minutes × traffic, fare, ETA"),
        ("-->", A, "R", "fare, distance, duration, pickup ETA, driver_pay"),
        ("->", "R", A, "POST /api/rides {pickup, dropoff, rider_name}"),
        ("->", A, EN, "request_ride(): Ride(manual), waiting, expiry +15 min"),
        ("-->", A, "R", "200 Ride {status: searching}"),
        ("ws", A, "R", "ws: ride"),
        ("sep", f"next dispatch round (≤ {e.dispatch_s} s simulated)"),
        ("->", EN, P, "resync(state) · explain(ctx, row) · assign(ctx)"),
        ("-->", P, EN, "pairs (or none → service guarantee)"),
        ("self", EN, "decision + counterfactual; manual driver → offer, else trip"),
        ("ws", A, "R", "ws: ride {offered → arriving, driver card, route, ETA}"),
        ("self", EN, "pickup event → on_trip; drop-off event → completed, pay credited"),
        ("ws", A, "R", "ws: ride {on_trip} … {completed}"),
        ("->", "R", A, "GET /api/decisions/{id}   (Why this driver?)"),
        ("note", ("R", A), "Fallback: 3.5 s tak koi ride update nahi aaya toh har 2.5 s GET /api/rides/{id}. Cancel: POST /api/rides/{id}/cancel."),
    ])
    seq_driver = S([("DR", "Driver tab", "browser"), (A, "FastAPI", "server"), (EN, "LiveEngine", "engine")], [
        ("->", "DR", A, "GET /api/drivers/personas · GET /api/drivers/200"),
        ("ws", A, "DR", "persona {offer: {earn, fare, pickup_km, expires_in_s}}"),
        ("note", "DR", "Offer card: 15-second ring, You earn = share × fare"),
        ("->", "DR", A, "POST /api/offers/{id}/accept"),
        ("->", A, EN, "accept_offer → _start_trip(kind: accepted)"),
        ("-->", A, "DR", "Persona (status to_pickup, ride)"),
        ("sep", "ya decline / time out"),
        ("->", "DR", A, "POST /api/offers/{id}/decline"),
        ("->", A, EN, "_close_offer: ride back to waiting, driver blocked for it"),
        ("self", EN, "no answer in 15 real s → advance() → _expire_offers()"),
        ("sep", "doosre kaam"),
        ("->", "DR", A, "POST /api/drivers/200/online {online: false}"),
        ("ws", A, "DR", "tick events: ride went to another driver → toast"),
        ("->", "DR", A, "GET /api/decisions/{id}  (Why? on the toast)"),
        ("->", "DR", A, "GET /api/drivers  (All picker) → /driver?id=N"),
    ])
    seq_control = S([("C", "Control tab", "browser"), (A, "FastAPI", "server"), (EN, "LiveEngine", "engine"),
                     ("O", "other tabs", "browser")], [
        ("->", "C", A, "POST /api/session/control {action: algorithm, value: kang}"),
        ("->", A, EN, "set_algorithm: new policy resynced; shadow re-made"),
        ("ws", A, "O", "ws: session (all tabs)"),
        ("-->", A, "C", "Session"),
        ("->", "C", A, "POST /api/session/control {action: traffic, value: 1.6}"),
        ("->", "C", A, "POST /api/scenario/ramesh-or-suresh"),
        ("->", A, EN, "story(): story ride + kang and ours on one snapshot"),
        ("ws", A, "O", "ws: story (all tabs) · session · ride"),
        ("-->", A, "C", "Story → overlay"),
        ("ws", A, "C", "tick with metrics → KPI tiles, charts, event feed"),
    ])
    seq_offline = S([(B, "Compare / Results\n/ Learn tab", "browser"), (A, "FastAPI", "server"),
                     ("FS", "data/results", "data"), ("L", "learn.py", "rule")], [
        ("->", B, A, "GET /api/compare/nyc?a=kang&b=ours"),
        ("->", A, "FS", "frames_kang.json + frames_ours.json"),
        ("-->", A, B, "hour-by-hour a vs b, scatter, summary rows"),
        ("->", B, A, "GET /api/results/nyc"),
        ("->", A, "FS", "methods.csv + summary.json"),
        ("-->", A, B, "rows (19 keys), notes, thesis reference"),
        ("->", B, A, "GET /api/learn"),
        ("->", A, "L", "build_learn() once, then cached"),
        ("-->", A, B, "situation, concepts, 10 algorithms, TD demo"),
        ("note", (A, "L"), "Offline pages simulation nahi chalate; sirf files padhte hain (ya learn ek baar compute)."),
    ])
    seq_tick = S([(ST, "AppState.ticker", "server"), (EN, "LiveEngine", "engine"), ("WS", "WebSocket clients", "browser")], [
        ("self", ST, "sleep 0.2 s; dt = min(real elapsed, 1 s)"),
        ("->", ST, EN, "pump → advance(dt): step(dt × speed) if running"),
        ("self", EN, "_run_until: events in order · _expire_offers()"),
        ("->", ST, EN, "tick(include_metrics)"),
        ("ws", ST, "WS", "tick → every client"),
        ("->", ST, EN, "drain_ride_updates()"),
        ("ws", ST, "WS", "ride → every client"),
        ("ws", ST, "WS", "persona → driver sockets (every 0.5 s)"),
        ("self", ST, "running changed? broadcast session"),
    ])
    return join(
        chapter("ch11", 11, "API aur WebSocket: complete call flow",
                "Har endpoint, har WebSocket message, aur har user action ka poora raasta, sequence diagrams "
                "mein. Kaala teer = request, grey dashed = response, hara = WebSocket push."),
        h2("ch11-rest", "REST endpoints (api/app.py)"),
        table(["", "Path", "Input", "Returns", "Kaun bulata hai"], rest, align="lllll", cls="compact long",
              widths=["8%", "25%", "19%", "28%", "20%"]),
        h2("ch11-ws", "WebSocket /ws"),
        table(["Direction", "Message", "Kab"], ws, align="lll", cls="compact", widths=["14%", "46%", "40%"]),
        h2("ch11-a", "Server start"),
        figure(seq_start),
        h2("ch11-b", "App load aur backend choice"),
        figure(seq_load),
        p("**Mock mode:** `?mock=1` ya server na mile toh `createMockBackend()`: wahi `makeApi(request)` routes "
          "aur wahi WebSocket messages, browser ke andar `MockEngine` se (IST live window, 30 s dispatch, 15 s "
          "offers, L-shaped paths). Frontend development, tests aur offline demo ke liye. "
          "`window.__fairfareMock` console se fake city chalane deta hai."),
        h2("ch11-c", "Home: rule chuno, session start"),
        figure(seq_home),
        h2("ch11-d", "Tabs connect (WebSocket)"),
        figure(seq_ws),
        h2("ch11-e", "Rider: search se drop-off tak"),
        figure(seq_ride),
        h2("ch11-f", "Driver tab: offer, accept, decline, GO"),
        figure(seq_driver),
        h2("ch11-g", "Control room: rule, traffic, stories"),
        figure(seq_control),
        h2("ch11-h", "Offline pages: Compare, Results, Learn"),
        figure(seq_offline),
        h2("ch11-i", "Ticker ke andar (5 baar per second)"),
        figure(seq_tick),
        h2("ch11-err", "Errors aur status codes"),
        table(["Code", "Kab", "Example"], [
            ["400", "galat input (`BadRequest`, validation)", "pickup area ke bahar; pickup = drop-off; speed 0-3600 ke bahar; unknown action"],
            ["404", "cheez nahi mili (`NotFound`)", "ride, offer, decision (last 500), city, results files"],
            ["409", "state conflict (`Conflict`)", "ride already completed/on trip; offer no longer open; rule ka trained model nahi"],
            ["503", "server ready nahi", "koi city bundle nahi; session start fail; learn module missing"],
        ], align="lll", cls="compact"),
        p("Har error `{\"detail\": \"plain sentence\"}` hota hai; frontend `ApiError(status, detail)` bana ke "
          "wahi sentence dikhata hai."),
    )


def render(F) -> str:
    return join(ch10(F), ch11(F))
