"""Chapters 12-18: frontend, screens, results and demo, testing, commands,
viva drill and glossary."""
from __future__ import annotations

import diagrams as D
from facts import money, num, pct, sig
from markup import (Raw, box, chapter, code, figure, glossary, h2, h3, image, join, kv, ol, p, qa,
                    table, two, ul)

SHOTS = "../screenshots/"


# ---------------------------------------------------------------------------
# Chapter 12
# ---------------------------------------------------------------------------
def _front_svg() -> str:
    N = [
        dict(id="ws", x=6, y=10, w=118, h=50, title="FastAPI /ws", lines=["session · tick · ride", "persona · story"],
             kind="server", ts=10.5, ls=8.5),
        dict(id="conn", x=146, y=10, w=118, h=50, title="connectWs()", lines=["client.js: hello,", "auto-reconnect"],
             kind="browser", ts=10.5, ls=8.5),
        dict(id="live", x=286, y=10, w=118, h=50, title="useLive(role)", lines=["backend.jsx:", "events → dispatch"],
             kind="browser", ts=10.5, ls=8.5),
        dict(id="store", x=426, y=10, w=118, h=50, title="store.js", lines=["reducer: session, tick,", "rides, personas…"],
             kind="browser", ts=10.5, ls=8.5),
        dict(id="ui", x=566, y=10, w=108, h=50, title="pages", lines=["useLiveState", "(selectors)"],
             kind="browser", ts=10.5, ls=8.5),
        dict(id="rest", x=6, y=100, w=118, h=50, title="FastAPI /api/*", lines=["REST JSON"], kind="server",
             ts=10.5, ls=8.5),
        dict(id="api", x=216, y=100, w=158, h=50, title="makeApi(request)", lines=["client.js: one function", "per endpoint"],
             kind="browser", ts=10.5, ls=8.5),
        dict(id="hooks", x=426, y=100, w=248, h=50, title="useAsync · useSession · handlers",
             lines=["loaders and button clicks (quote, request, accept…)"], kind="browser", ts=10.5, ls=8.5),
        dict(id="mock", x=216, y=176, w=158, h=40, title="mock.js + mockEngine.js",
             lines=["same interface, in the browser"], kind="data", ts=10, ls=8.5, dashed=True),
    ]
    E = [
        dict(a="ws", sa="e", b="conn", sb="w", colour=D.ACCENT),
        dict(a="conn", sa="e", b="live", sb="w", colour=D.ACCENT),
        dict(a="live", sa="e", b="store", sb="w", colour=D.ACCENT),
        dict(a="store", sa="e", b="ui", sb="w", colour=D.ACCENT),
        dict(a="hooks", sa="w", b="api", sb="e", colour=D.INK, label="call"),
        dict(a="api", sa="w", b="rest", sb="e", colour=D.INK, label="fetch", both=True),
        dict(a="hooks", sa="n", b="store", sb="s", colour=D.GREY, label="dispatch result", af=0.4, bf=0.5),
        dict(a="api", sa="s", b="mock", sb="n", colour=D.GREY, dashed=True, label="?mock=1"),
    ]
    return D.boxes(N, E, width=680, height=222)


def ch12(F) -> str:
    return join(
        chapter("ch12", 12, "Frontend architecture",
                "React app ka dhaancha: backend kaise chuna jaata hai, live data store tak kaise aata hai, aur "
                "map pe gaadiyan smooth kaise chalti hain."),
        h2("ch12-flow", "Data flow"),
        figure(_front_svg(), "Upar: live data (WebSocket → store → pages). Neeche: actions aur loaders (REST)."),
        h2("ch12-boot", "Startup"),
        ol([
            "`main.jsx` → `App.jsx`. Splash dikhta hai jab tak `chooseBackend()` decide kare.",
            "`chooseBackend`: `?mock=1` → mock. Warna `GET /api/health` (2.5 s timeout): ok → HTTP backend, "
            "fail → mock (reason *unreachable*).",
            "`BackendProvider` backend aur ek naya store context mein deta hai; `BrowserRouter` routes: `/` "
            "(Home, eager), baaki lazy: `/rider`, `/driver`, `/control`, `/compare`, `/learn`, `/results`.",
        ]),
        h2("ch12-store", "Store aur hooks"),
        kv([
            ("Store state", "`session`, `tick {t, clock, speed, running, algorithm, drivers, rides, at}`, "
             "`metrics` (aakhri non-null), `events` (naye pehle, max 120), `personas {id: Persona}`, "
             "`rides {id: Ride}`, `story`, `connection`."),
            ("tick reducer", "tick ke saath `session.t/clock/speed/running` bhi update, taaki clock har page pe "
             "chale; metrics null ho toh purane rakhe."),
            ("useLive(role, id)", "tab ka WebSocket kholta hai, har message type ko store action banata hai; "
             "unmount pe band."),
            ("useSession()", "REST se ek baar session, phir WebSocket updates; *loading* ho toh har 800 ms poll."),
            ("useLiveState(sel)", "`useSyncExternalStore`: component sirf apne slice ke badalne pe re-render."),
            ("useAsync(fn, deps)", "`{data, error, loading, reload}` loaders ke liye."),
            ("useCityGeo(city)", "zones/places ek baar per city, cache mein."),
        ]),
        h2("ch12-map", "Map aur motion"),
        ul([
            "`CityMap.jsx` (MapLibre GL): zones layer, gaadiyan (status aur group ke rang), pickup/drop-off "
            "pins, routes. Style: OpenFreeMap positron (light) / dark (Control room), fail ho toh CARTO, phir "
            "plain background.",
            "`motion.js`: ticks ~5 per second aate hain; har gaadi apni drawn position se naye position tak "
            "*ek measured tick interval* mein glide karti hai, har animation frame pe sample. Isliye motion "
            "continuous dikhta hai (server se lagbhag ek tick peeche).",
            "Paths L-shaped hain (city ke street grid angle pe, NYC 29°); travel times trip data se.",
        ]),
        h2("ch12-contract", "Contract aur formatting"),
        ul([
            "`api/contract.js` mein har payload ke keys (CONTRACTS section 7). UI sirf inhi keys ko padhta hai. "
            "`scripts/server_keys.py` backend ke apne key sets se `server_keys.json` fixture likhta hai; "
            "`contract.test.jsx` dono ko milata hai, toh frontend aur backend drift nahi kar sakte.",
            "`lib/format.js`: har number ek jagah se format: money session currency mein, hours ek decimal, "
            "ratios do decimal, local clock aur \"Replaying <data day>\".",
            "`pages/driver/elsewhere.js`: kaunse events ka matlab \"rider ki ride kisi aur driver ko gayi\" "
            "(background rides skip). `pages/rider/logic.js`: map tap kis field ko set kare, aur tap ki jagah "
            "pickup/drop-off ho sakti hai ya nahi.",
        ]),
    )


# ---------------------------------------------------------------------------
# Chapter 13
# ---------------------------------------------------------------------------
def ch13(F) -> str:
    nyc = F.city["nyc"]
    o = nyc.res["ours"]
    return join(
        chapter("ch13", 13, "Screens: kaunsa screen kya dikhata hai",
                "Screenshots `docs/screenshots/` se (`scripts/screenshots.mjs`, New York session). Har screen ke "
                "saath: kya dikhta hai, number ka matlab, aur peeche kaunsi API."),
        h2("ch13-home", "Home (/)"),
        image(SHOTS + "01_home.png", "Step 1: city chuno. Real data / Synthetic badge, drivers, zones; "
                                     "\"About this data\" mein limitations."),
        image(SHOTS + "01b_home_rules.png", "Step 2: rule chuno (radiogroup, 4 families). Right card: fair "
                                            "means, matching, gaps, aur us city ke offline week ke numbers. Step 3: "
                                            "Start / Restart live demo."),
        ul([
            f"Card ke numbers `GET /api/results/<city>` se: NYC FairFare {o['rate_ratio']:.2f} (value per hour "
            f"PT ÷ FT), {pct(o['total_value'] / nyc.best_value, 0)} total value of the best rule, "
            f"{pct(o['service_rate'], 0)} requests served.",
            "\"Live now\" line: kaunse local time pe start hua aur kaunsa data din replay ho raha hai.",
            "API: `GET /api/session`, `/api/cities`, `/api/algorithms?city`, `/api/results/{city}`, "
            "`POST /api/session`.",
        ]),
        h2("ch13-rider", "Rider (/rider)"),
        two(image(SHOTS + "02_rider_home.png", "Home sheet: Where to?, popular destinations, pickup."),
            image(SHOTS + "07_rider_searching.png", "Searching: pickup set, free drivers within 2 km."),
            ratio="1fr 1fr"),
        ul([
            "Pickup default: Driver tab mein khule drivers ke paas (session ka `suggested_pickup`). *Change* se "
            "search ya map tap.",
            "\"Popular from here at this hour\": `GET /api/suggestions`, pichhle hafton mein isi weekday aur "
            "ghante pe is zone se trips (rides per hour).",
            "Quote sheet: fare, distance, minutes, pickup ETA. Request ke baad *Searching → Arriving → On trip → "
            "Done*; *Why this driver?* decision sheet.",
        ]),
        h2("ch13-driver", "Driver (/driver?id=200)"),
        two(image(SHOTS + "03_driver_idle.png", "Ramesh ka offer: 15-second ring, You earn = 75% of fare."),
            image(SHOTS + "06_driver_went_elsewhere.png", "Ride kisi aur ko gayi: toast + Why?"),
            ratio="1fr 1fr"),
        ul([
            "Upar persona tabs (Ramesh, Suresh, Mohan) aur *All* (koi bhi driver, `GET /api/drivers`).",
            "Kaala pill: aaj ka pay aur is hafte ka pay per hour (take-home). Calendar button: week/today stats.",
            "Offer card: pickup (unpaid empty drive), trip, **You earn** = share × fare. Accept/Decline "
            "(`POST /api/offers/{id}/accept|decline`).",
            "Toast \"A rider's ride went to X · Why?\": tick events se; Why decision sheet kholta hai.",
        ]),
        image(SHOTS + "05_driver_offer.png", "Mohan ka offer, saath mein ek doosri ride ka toast.", width="48%"),
        h2("ch13-control", "Control room (/control)"),
        image(SHOTS + "04_control.png", "Dark map, rule/traffic/demand selectors, KPI tiles, PT÷FT chart, stories."),
        ul([
            "TopBar: clock (\"Replaying Sun 27 Mar 2016\"), play/pause, speed (1×-60×), rule, traffic, demand.",
            "**Per hour, part-time ÷ full-time**: value (thesis measure) aur take-home pay, dono; 1.00 = barabar.",
            "Between-group variance (value per hour), service rate (served ÷ (served + expired)), average wait "
            "(last hour), total value, online/busy/idle, aur hafte bhar ka ratio chart (history).",
            "Stories: Ramesh or Suresh?, Rush hour, Mohan waiting (`POST /api/scenario/{name}`). Event feed.",
        ]),
        h2("ch13-offline", "Compare, Learn, Results"),
        image(SHOTS + "08_compare.png", "Compare: do rules, same test week; headline ratio, pay ratio, "
                                        "value/between/service chips, hour slider, scatter."),
        image(SHOTS + "09_learn.png", "Learn: ek ride, teen drivers; har rule ke steps, concepts, TD demo."),
        image(SHOTS + "10_results.png", "Results: 10 rules ke bar charts aur poori table, teeno cities."),
    )


# ---------------------------------------------------------------------------
# Chapter 14
# ---------------------------------------------------------------------------
def ch14(F) -> str:
    rows = []
    for c in F.cities:
        k, o = c.res["kang"], c.res["ours"]
        rows.append([c.name, f"{k['rate_ratio']:.2f} → **{o['rate_ratio']:.2f}**",
                     f"{sig(k['rate_between'])} → {sig(o['rate_between'])}",
                     f"{k['pay_ratio']:.2f} → {o['pay_ratio']:.2f}",
                     pct(1 - o["total_value"] / k["total_value"]),
                     f"{pct(k['service_rate'])} → {pct(o['service_rate'])}",
                     f"{sig(k['util_var'])} → {sig(o['util_var'])}"])
    nyc = F.city["nyc"]
    blr = F.city["bengaluru"]
    lost = {c.id: pct(1 - c.res["ours"]["total_value"] / c.res["kang"]["total_value"]) for c in F.cities}
    served_pts = 100 * (nyc.res["ours"]["service_rate"] - nyc.res["kang"]["service_rate"])
    return join(
        chapter("ch14", 14, "Results, demo script aur honest limits",
                "Kya claim karna hai, kya nahi, aur professor ke saamne 5 minute ka demo."),
        h2("ch14-headline", "Headline: old rule → FairFare (offline test week)"),
        table(["City", "Value/h PT÷FT", "Between var", "Pay/h PT÷FT", "Value given up", "Served", "Busy var"],
              rows, align="lrrrrrr", cls="compact"),
        h2("ch14-claim", "Kya claim kar sakte ho"),
        ul([
            "Fairness definition badalne se (totals → per hour + access) PT ÷ FT gap har city mein 1.00 ke paas "
            "aata hai, aur between-group variance bahut neeche.",
            "Paper ka utility aur objective thesis ke special cases hain: utility c ≡ 1 pe (numerically verified, "
            "max |ΔU| = 0), objective target = totals aur λ_b = λ_ν = 0 pe (construction se).",
            "Variance decomposition aur O(1) marginals exact identities hain (machine precision tak verified).",
            "Busy share ka variance bhi kam hota hai (Gap 2), aur ablation mein utilisation term hatane se wapas "
            "badhta hai.",
        ]),
        h2("ch14-limits", "Kya claim NAHI karna (honest limits)"),
        ul([
            f"FairFare **zyada riders serve nahi karta** (NYC {pct(nyc.res['kang']['service_rate'])} → "
            f"{pct(nyc.res['ours']['service_rate'])}); \"koi ride unfulfilled nahi rehti\" sach nahi. Live app ki "
            "service guarantee app layer hai, thesis nahi.",
            f"Fairness ki keemat hai: thodi value (NYC {lost['nyc']}), synthetic {blr.name} mein zyada "
            f"({lost['bengaluru']}).",
            "Bengaluru **synthetic** hai; NYC ke drivers simulated hain; Chicago mein Taxi ID = driver ek "
            "andaaza hai (shared taxi lambi shift lagti hai), locations sirf community area tak.",
            "App ka forecast seasonal-naive hai, thesis ka MLP; app ka `kang` paper ka exact setup nahi, thesis "
            "ka reproduction hai. Thesis ke \"w/o prediction\" ablation mein forecast ka fayda nahi dikha.",
            "Rate tracker driver ke **poore hafte ke scheduled ghante** jaanta hai (research model ki "
            "assumption); real platform ko yeh pehle se nahi pata hota. Nash rule ab-tak ke ghante use karta hai.",
            "Within-group weight kamzor (λ_w = 1): group ratio 1.00 hote hue bhi kuch individual drivers bahut "
            "peeche reh sakte hain (Chicago example, README).",
            "Hours-weighted Nash NYC/Chicago mein kam value cost pe lagbhag barabari deta hai; isse chhupao mat, "
            "future work bolo.",
            "Value ≠ pay: value per hour barabar hone pe bhi pay per hour ratio exactly 1 nahi hota.",
        ]),
        h2("ch14-demo", "5-minute professor demo (bolne ke points ke saath)"),
        ol([
            "**Home**: New York (thesis data) + FairFare. Card dikhao: *fair means*, *matching*, gaps, offline "
            "numbers. \"Start live demo\". Bolo: \"Session city ke abhi ke local time pe start hota hai, pichhle "
            "5 din isi rule se replay ho chuke hain.\"",
            "Teen tabs saath mein: **Rider** `/rider`, **Driver** `/driver?id=200` (Ramesh), **Control** `/control`.",
            "**Rider**: pickup Ramesh ke paas pehle se set hai. Popular destination chuno, Request.",
            "**Driver**: offer aaya toh \"You earn\" dikhao (fare ka 75%) aur Accept. Kisi aur ko gaya toh toast "
            "→ *Why?*. Bolo: \"Har ride poore fleet se compete karti hai, koi favouritism nahi.\"",
            "**Why this driver?**: har candidate ka value, pay penalty (within/between), access penalty, future; "
            "neeche old rule kya karta.",
            "**Control**: *Ramesh or Suresh?* story: dono rules ek hi snapshot pe. Phir rule ko *Old rule* pe "
            "switch karo, ek ride aur book karo, *Per hour PT ÷ FT* tile dekho.",
            f"**Compare**: old rule vs FairFare, poora week: {nyc.res['kang']['rate_ratio']:.2f} → "
            f"{nyc.res['ours']['rate_ratio']:.2f}, value −{lost['nyc']}, served {served_pts:+.1f} points. "
            f"Honest keemat bhi yahin bolo.",
            "**Results**: 10 rules, 3 cities. Agar time ho toh Nash wali finding honestly batao.",
        ]),
        box("remember", ["Ek line jo yaad rakhni hai: *\"Paper ke hisaab se Ramesh aur Suresh barabar hain kyunki "
                         "totals dekhe jaate hain; per hour dekho toh Suresh do guna kama raha hai. FairFare ghanton "
                         "ko ginta hai, isliye ride Ramesh ko jaati hai.\"*"]),
    )


# ---------------------------------------------------------------------------
# Chapter 15
# ---------------------------------------------------------------------------
def ch15(F) -> str:
    back = [[f"`{name}`", str(n), doc] for name, n, doc in F.backend_tests]
    front = [[f"`{name}`", str(n)] for name, n in F.frontend_tests]
    nb = sum(n for _, n, _ in F.backend_tests)
    nf = sum(n for _, n in F.frontend_tests)
    half = (len(front) + 1) // 2
    return join(
        chapter("ch15", 15, "Testing (TDD)",
                "Har phase mein pehle test, phir code. Yeh chapter batata hai kya test hota hai aur kyun."),
        h2("ch15-back", f"Backend: {len(back)} files, {nb} test functions"),
        table(["File", "Tests", "Kya check karta hai"], back, align="lrl", cls="compact",
              widths=["24%", "7%", "69%"]),
        p("Is guide ke saath chalaya gaya run (parametrised cases milake): non-slow suite **323 passed, 2 skipped** "
          "(1 slow test deselected); `tests/test_nyc.py` slow research-identity test samet **3 passed** (app ka "
          "NYC week = thesis scenario)."),
        h2("ch15-front", f"Frontend: {len(front)} files, ~{nf} test cases"),
        two(table(["File", "Cases"], front[:half], align="lr", cls="compact"),
            table(["File", "Cases"], front[half:], align="lr", cls="compact")),
        p("`npx vitest run`: **21 files, 288 passed** (`it.each` aur nested cases milake)."),
        h2("ch15-ideas", "Sabse important test ideas"),
        ul([
            "**Research identity**: `run_replay` without extras = `Environment.run`, array for array "
            "(`test_replay.py`); app ka NYC test week = thesis scenario (`test_nyc.py`).",
            "**Research guard**: conftest fixture research folder ke har file ka size + mtime milata hai.",
            "**Live engine**: `step(3600)` = 120 × `step(30)`; offers, declines, expiry, cancel, guarantee, "
            "pay vs value, shifts (`test_live.py`).",
            "**Live window**: har city local time pe, restart naya time, personas ke shifts (`test_live_window.py`).",
            "**Contract**: frontend keys = backend keys (`server_keys.py` → `contract.test.jsx`).",
            "**Copy**: UI text ke rules (`copy.test.jsx`), real data fixtures (`realdata.test.jsx`).",
            "**End-to-end**: `scripts/e2e_check.py` chalte server pe teen Driver tabs kholta hai, rides book "
            "karta hai, offer accept karta hai, ride complete hone tak follow karta hai; teeno cities pass.",
        ]),
    )


# ---------------------------------------------------------------------------
# Chapter 16
# ---------------------------------------------------------------------------
def ch16(F) -> str:
    return join(
        chapter("ch16", 16, "Commands: chalana, dobara banana, troubleshoot", None),
        h2("ch16-run", "App chalana"),
        code("""cd FairFare
scripts/run.sh                          # http://localhost:8000 (default city: New York)
FAIRFARE_CITY=bengaluru scripts/run.sh  # start in another city (nyc, chicago, bengaluru)
PORT=8001 scripts/run.sh                # another port

# development: API on 8000 + Vite dev server on 5173 (proxies /api and /ws)
cd FairFare/backend && PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/uvicorn fairfare.api.app:app --port 8000
cd FairFare/frontend && npm run dev""", title="Run"),
        p("Tabs: `/rider`, `/driver?id=200` (201 Suresh, 202 Mohan), `/control`. Mock mode: kisi bhi URL pe "
          "`?mock=1`."),
        h2("ch16-build", "Data, models, results dobara banana"),
        code("""cd FairFare/backend
../.venv/bin/python -m fairfare.cities build nyc        # from ../cache (read-only), seconds
../.venv/bin/python -m fairfare.cities build chicago    # downloads ~290 MB once (about 6 min)
../.venv/bin/python -m fairfare.cities build bengaluru  # synthetic, seconds
../.venv/bin/python -m fairfare.training all            # about 8 min for the three cities
../.venv/bin/python -m fairfare.experiments all         # offline results, seconds
../.venv/bin/python -m fairfare.handbook.make           # algorithm handbook PDF + DOCX

cd FairFare
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python docs/study_guide/build.py   # this guide""", title="Rebuild"),
        h2("ch16-tests", "Tests"),
        code("""cd FairFare/backend && PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/python -m pytest tests -q -m "not slow"
cd FairFare/backend && PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/python -m pytest tests/test_nyc.py -q
cd FairFare/frontend && npx vitest run
cd FairFare/backend && ../.venv/bin/python ../scripts/e2e_check.py --port 8000 --rides 3   # server running
node scripts/screenshots.mjs http://127.0.0.1:8000 docs/screenshots""", title="Test commands"),
        h2("ch16-trouble", "Troubleshooting"),
        table(["Problem", "Wajah / fix"], [
            ["Port 8000 busy", "purana server chal raha hai; band karo ya `PORT=8001 scripts/run.sh`"],
            ["Ride \"searching\" pe atki", "Control room mein clock chal raha hai? (Play). Rider-tab ride ka radius "
             "har minute ke wait pe 50% badhta hai (max 2×); phir bhi koi na pahunche toh 15 min pe expire"],
            ["Clock ruk gaya", "session 7 din ka data replay karta hai aur start ke 1-2 din baad khatam; Home pe "
             "*Restart live demo*"],
            ["Map khaali/plain", "internet nahi ya tiles blocked; zones aur cars phir bhi dikhte hain"],
            ["Search sirf city places de", "Photon tak pahunch nahi (offline); local places hamesha milte hain"],
            ["\"needs a trained model\" (409)", "`python -m fairfare.training <city>` chalao"],
        ], align="ll", cls="compact", widths=["28%", "72%"]),
    )


# ---------------------------------------------------------------------------
# Chapter 17: viva drill
# ---------------------------------------------------------------------------
def ch17(F) -> str:
    t1 = {r["method"]: r for r in F.thesis.get("table1", [])}
    k, o = t1["Kang et al. (reproduced)"], t1["Ours (Gap 1+2)"]
    nyc, chi, blr = F.city["nyc"], F.city["chicago"], F.city["bengaluru"]
    cfg = F.cfg
    Q = [
        ("Thesis ka problem ek line mein?",
         "Kang et al. ki long-term fairness weekly **totals** barabar karti hai aur ghante ignore karti hai, "
         "isliye part-time aur full-time ke beech per-hour gap chhup jaata hai. Thesis fairness ko per-hour "
         "value (groups ke andar aur beech) aur kaam ke mauke (busy share) pe le jaati hai, aur trip ki value "
         "ko traffic-aware banati hai."),
        ("Base paper ka method kya hai?",
         "MOMAQL: multi-objective multi-agent Q-learning. Har driver agent; scalarised reward `Σr − λ·ω·Var(r)` "
         "(Eq. 7) se Q-learning; ek MLP forecaster ki predicted requests action space mein. λ = 1, ω = 0.6, "
         "γ = 0.9. NYC taxi data, peak 2 h, sample 0.05, baselines Greedy, REASSIGN, LAF, BRP."),
        ("Gap 1a, 1b aur 2 do lines mein?",
         "1a: paper travel time flat karke utility ko timeless bana deta hai; thesis jam mein paid trip ki value "
         "ghatati hai aur khaali drive ka cost badhati hai. 1b: fairness totals pe hai, ghanton pe nahi; thesis "
         "per-hour value pe, within/between split ke saath. 2: access naapa hi nahi jaata; thesis busy share "
         "ka variance jodti hai."),
        ("Var(totals) mein galat kya hai, example do.",
         "Driver A 6000 in 60 h, B 6000 in 15 h: Var(totals) = 0, paper ke liye perfectly fair, par per hour "
         "100 vs 400. Thesis ke fleet pe totals barabar karne se rates 47.9 se 375.7 (7.8×) tak phail jaate hain."),
        ("Within aur between variance kya hain, alag kyun rakhe?",
         "Law of total variance: `Var(ρ) = Σ w_g Var(ρ|g) + Σ w_g (mean_g − mean)²`. Within = apne group ke "
         "andar spread, between = group averages ka gap (structural). Alag weights (λ_w, λ_b) se structural gap "
         "ko alag price kar sakte hain. Identity hai, toh within + between = total exactly."),
        ("λ_b = 16 itna bada kyun?",
         "ω_ρ poore rate variance pe calibrate hai, aur between uska chhota hissa hai. Between ko hilane ke liye "
         "weight bada chahiye. Coordinate sweep (0.25 → 32) ne 16 chuna, dono gap terms active rakhte hue."),
        ("ω kya hai, paper ka 0.6 kyun nahi?",
         "ω fairness penalty ko value ke scale pe laata hai. Variance squared units mein hai, toh sahi ω fleet "
         "size, horizon aur quantity pe depend karta hai. Thesis `ω_x = mean|u| / (2·mean|x|·dx/n)` se "
         "efficiency-only warm-up week pe calibrate karti hai. Bina iske utilisation penalty ~270× chhota tha."),
        ("Time-aware utility ka formula aur reduction property?",
         "`u = f·Geo(s,d)/c(s,d) − w·f·Geo(g,s)·c(g,s)`, `c = τ_p/τ̄`. c ≡ 1 pe yeh paper ka formula hai, "
         "numerically exact (max |ΔU| = 0)."),
        ("Paid leg ko divide aur deadhead ko multiply kyun?",
         "Jam mein paid trip driver ka zyada waqt khaati hai (per unit time kam keemti), aur khaali drive jam mein "
         "zyada mehngi. Dono driver ke against jaate hain. Aur yeh form c = 1 pe paper ban jaata hai, isliye "
         "ablation saaf hai. Yeh ek modelling choice hai; rate form ya additive time penalty bhi ho sakte the."),
        ("Occupancy kyun zaroori thi?",
         "Paper ek driver ko ek slot mein unlimited requests deta hai (Eq. 6), aur utility mein time nahi. Isse "
         "paper ke numbers ~36× physical capacity ke barabar the. Busy share (Gap 2) naapne ke liye pata hona "
         "chahiye driver kab busy tha: `occ = max(1, ⌈(τ(g,s)+τ(s,d))/5⌉)`."),
        ("Busy share raw aur normalised dono kyun?",
         "Raw ν platform ki galti aur driver ki apni choice (04:00 baje online) ko mila deta hai. Normalised "
         "`ν / (same slots ka fleet busy fraction)` schedule ka asar hata deta hai. Sirf raw = zyada blame, sirf "
         "normalised = asli starvation chhup sakti hai. Dono report."),
        ("MOMAQL state mein fairness bucket kyun?",
         "Policy jo dekh nahi sakti use optimise nahi kar sakti. State `(time profile, zone, bucket)`; bucket = "
         "5 rate-deficit × 5 busy-deficit levels (z-scores). Paper ka state sirf location tha."),
        ("TD update aur γ^k ka matlab?",
         "`V(s) ← V(s) + α(r + γ^k V(s′) − V(s))`, α = 0.1, γ = 0.9, k = trip ke slots. Lambi trip ke baad ki "
         "value zyada discount hoti hai, kyunki driver ka waqt lock hota hai."),
        ("App mein prediction kya hai?",
         "Seasonal-naive forecast week: har ghante ki demand = pichhle hafte ka same ghanta, Poisson draws. Kang "
         "aur FairFare training week + forecast week pe seekhte hain, BRP sirf training week pe. Thesis mein MLP "
         "(24 lags, 256-128). Thesis ablation mein prediction hatane se fairness lagbhag same rahi aur value aur "
         "served thode badhe, yaani is setup mein forecast ka fayda nahi dikha."),
        ("BRP aur Kang ke code mein farq?",
         "Code same (MOMAQL, totals). Farq sirf training data: Kang forecast week pe bhi seekhta hai."),
        ("Greedy vs optimal matching example?",
         "A: ₹100 (D1) / ₹80 (D2), B: ₹70 / ₹10. Greedy A→D1, B→D2 = ₹110. Optimal A→D2, B→D1 = ₹150. Hungarian "
         "(scipy `linear_sum_assignment`) se. REASSIGN, LAF, FairFare + optimal, Nash isse use karte hain."),
        ("REASSIGN ka 15% budget kya hai?",
         "Pehle best matching value pe. Phir trip ko us driver pe move karo jahan weekly-totals variance kam ho, "
         "jab tak total gawai hui value batch value ke 15% ke andar rahe (max 3 passes)."),
        ("Nash welfare mein hours weights kyun?",
         "Bina weights `Σ log(o/H) = Σ log o − Σ log H`, aur second term dispatch pe depend nahi karta: yeh "
         "totals wala Nash ban jaata. Weights se gain ≈ `u / (o/h + κ)`, yaani per hour decide karta hai."),
        ("Nash NYC mein FairFare se better lagta hai. Toh?",
         f"Sach hai: NYC mein Nash ka PT÷FT {nyc.res['nash_hours']['rate_ratio']:.2f} at "
         f"{pct(nyc.res['nash_hours']['total_value'] / nyc.best_value)} of best value, FairFare "
         f"{nyc.res['ours']['rate_ratio']:.2f} at {pct(nyc.res['ours']['total_value'] / nyc.best_value)}. Par Nash "
         f"mein learned future nahi, access term nahi, aur Bengaluru mein between var "
         f"{sig(blr.res['nash_hours']['rate_between'])} (FairFare {sig(blr.res['ours']['rate_between'])}). Yeh app "
         f"mein extension ke roop mein add hua; strong future-work direction."),
        ("Thesis ke main numbers?",
         f"Research protocol, NYC: PT÷FT {k['rate_group_ratio']:.2f} → {o['rate_group_ratio']:.2f}, between var "
         f"{sig(k['rate_var_between'])} → {sig(o['rate_var_between'])}, util var {sig(k['util_var'])} → "
         f"{sig(o['util_var'])}, total utility {num(k['total_utility'], 0)} → {num(o['total_utility'], 0)} "
         f"({pct(1 - o['total_utility'] / k['total_utility'])} kam)."),
        ("App ke numbers?",
         f"Old rule → FairFare PT÷FT: NYC {nyc.res['kang']['rate_ratio']:.2f} → {nyc.res['ours']['rate_ratio']:.2f}, "
         f"Chicago {chi.res['kang']['rate_ratio']:.2f} → {chi.res['ours']['rate_ratio']:.2f}, Bengaluru "
         f"{blr.res['kang']['rate_ratio']:.2f} → {blr.res['ours']['rate_ratio']:.2f}; value given up "
         + ", ".join(pct(1 - c.res["ours"]["total_value"] / c.res["kang"]["total_value"]) for c in F.cities)
         + " (same order)."),
        ("Kya FairFare zyada riders serve karta hai?",
         f"Nahi. NYC served {pct(nyc.res['kang']['service_rate'])} → {pct(nyc.res['ours']['service_rate'])}. "
         "Fairness ke liye kuch jodiyan (score ≤ 0) chhodi jaati hain. Live app ki service guarantee ek app layer "
         "hai jo har rule ke liye same hai."),
        ("Bengaluru mein value cost 19.6% kyun?",
         f"Synthetic city mein part-timers zyada tar evening peak aur weekends pe chalate hain, jab jam mein har "
         f"ghante ki value kam hai. Bina fairness ke bhi wahan part-timers per hour peeche hain (value-only greedy "
         f"{blr.res['greedy_eff']['rate_ratio']:.2f}). Unhe barabar laane ke liye zyada value chhodni padti hai. Yeh "
         f"synthetic model ka behaviour hai, Bengaluru ka evidence nahi."),
        ("Leak-free protocol kya hai?",
         "Dispatcher sirf test week se pehle ke trips se bani tables dekhta hai; credit world tables (saare trips) "
         "se. ω bhi training week pe calibrate. Research run mein policy world tensor dekhti thi; app ne yeh "
         "theek kiya, toh app ke numbers zyada conservative hain."),
        ("App mein old rule bhi traffic-aware value use karta hai?",
         "Haan, jaan-boojh kar. Thesis Table 1 aur app dono mein saare rules ek hi world aur ek hi time-aware "
         "value pe chalte hain, taaki sirf decision rule badle. Gap 1a ka asar alag se ablation (static c = 1) aur "
         "10.2% sign flips se dikhaya gaya."),
        ("Service guarantee kya hai? Thesis ka hissa?",
         f"Nahi. Live mein agar rule har score ≤ 0 pe no-action le, toh rider-tab ride turant aur background "
         f"ride {F.engine.guarantee_s} s baad rule ke apne best-ranked free driver ko jaati hai. Har rule ke liye "
         f"same, hamesha on, aur decision mein likha jaata hai. Offline results mein nahi."),
        ("Control room 100% service dikhata hai, offline 62%. Kaise?",
         "Definitions alag hain. Offline request sirf apne 5-minute slot mein rehti hai; live ride 15 minute wait "
         "karti hai aur guarantee bhi hai. Live = served ÷ (served + expired)."),
        ("Session local time pe kaise start hota hai?",
         "`live_window`: city timezone mein abhi ka weekday + time; training + test weeks mein same weekday ka "
         "sabse late din jiske pehle 5 din hon; window 5 din pehle se 7 din; start = 5 din + time of day. Pehle "
         "ka hissa session ke rule se replay (warm start)."),
        ("Rider tab ki ride Driver tab tak kaise pahunchti hai?",
         "POST /api/rides → engine waiting list → agle 30 s dispatch round mein rule saare free drivers mein se "
         "chunta hai → chuna gaya driver Driver tab mein khula hai toh offer (persona message), warna trip seedha. "
         "Accept → POST /api/offers/{id}/accept."),
        ("Driver tab kholne se kya badalta hai?",
         "WebSocket hello with driver_id → us driver ko `manual` banata hai: uske offers Accept ka wait karte hain "
         "(15 real seconds). Tab band → manual off, khula offer auto-accept."),
        ("*Why this driver?* kaise banta hai?",
         "Dispatch se pehle `registry.explain` har candidate ka score tukdon mein deta hai (value, pay within/"
         "between, access, future). Decision record mein top candidates, shadow rule ka choice aur ek sentence "
         "(sabse bade farq wale tukde se)."),
        ("Value aur pay mein farq?",
         "Value = trip value − khaali drive cost (rules ka score, thesis measure, assignment pe credit). Pay = "
         "driver share × fare (75%, Bengaluru 80%), drop-off pe, Driver tab ka You earn."),
        ("Research code ko bina chhuye kaise reuse kiya?",
         "`fairfare/__init__.py` research root ko sys.path pe daalta hai aur bytecode band; bundle builds cache "
         "writes block; tests ka guard har research file ka size + mtime check karta hai; numeric versions pinned."),
        ("Rate tracker kaunse ghante use karta hai?",
         "Rules ke andar `u / H_v` jahan H_v = driver ke is hafte ke scheduled ghante (research model mein shifts "
         "pata hain). Metrics ab tak ke ghante use karte hain. Yeh ek assumption hai jo real platform pe nahi hoti; "
         "Nash rule ab-tak ke ghante use karta hai."),
        ("Chicago mein Ramesh ko kam trips kyun?",
         "Learned value table (old rule aur FairFare dono ka) Ramesh ke home zone Near North Side ko bahut keemti "
         "maanta hai, toh use wahan se hatana score mein aksar \"pay\" nahi karta. Alag baat: offline Chicago week "
         "mein 20+ ghante wale 164 drivers mein se 3 fleet ke value per hour ka 10% se kam kamate hain (Nash: 0), "
         "jabki group ratio 1.00 hai. Yeh research method ke kamzor within-group weight (λ_w = 1) se hai, app se "
         "nahi (README)."),
        ("Numbers reproducible hain?",
         "Haan: seeds fixed, numeric versions pinned, commands Chapter 16 mein. Offline results files mein hain "
         "aur Results page wahi padhta hai."),
        ("FairFare + optimal matching se kya mila?",
         f"Same scores, poore batch ka optimal matching. NYC mein value "
         f"{pct(nyc.res['ours_hungarian']['total_value'] / nyc.res['ours']['total_value'] - 1)} zyada, ratio "
         f"{nyc.res['ours_hungarian']['rate_ratio']:.2f}. Idea DiDi KDD 2018 se."),
        ("Thesis ki limitations kya hain?",
         "Synthetic Bengaluru, simulated NYC drivers, Chicago ka Taxi ID andaaza, seasonal-naive forecast in app, "
         "scheduled hours assumption, weak within-group weight, value cost aur thoda kam service, N2 ka functional "
         "form ek choice."),
        ("Agar ek cheez yaad rakhni ho?",
         "\"Fair kis cheez ko barabar karta hai\" yahi decide karta hai ride kise milegi. Totals barabar karna "
         "part-timers ko per hour aur aage karta hai; per hour barabar karna ghanton ki izzat karta hai."),
    ]
    return join(
        chapter("ch17", 17, "Viva / interview drill (Hinglish Q&A)",
                f"{len(Q)} sawaal, chhote aur seedhe jawab. Pehle khud jawab socho, phir padho."),
        *[qa(q, a) for q, a in Q],
    )


# ---------------------------------------------------------------------------
# Chapter 18: glossary
# ---------------------------------------------------------------------------
def ch18(F) -> str:
    G = [
        ("Access penalty", "`λ_ν·ω_ν·ΔVar(ν)`: kam busy driver ko kaam dene pe bonus (Gap 2)."),
        ("Archetype", "NYC driver model mein shift ka start window (morning/day/evening/night), poore hafte fixed."),
        ("Batch / round", "ek saath decide hone wali rides aur drivers (offline: ek slot; live: har 30 s)."),
        ("Between-group variance", "group averages ka fleet average se door hona, group shares se weighted."),
        ("Bundle", "ek city ka folder: meta, tables, trips, fleet, zones, places."),
        ("Busy share (ν)", "busy slots ÷ online slots."),
        ("c (congestion multiplier)", "`τ_p/τ̄`, clip [0.5, 3]; 1 = normal, 2 = do guna slow."),
        ("Candidate", "ek ride ke liye feasible driver, explain() mein score ke tukdon ke saath."),
        ("Capacity", "ek driver ek waqt mein ek trip (paper mein unlimited)."),
        ("Counterfactual / shadow", "doosra rule (kang ↔ ours) usi state pe, sirf dikhane ke liye."),
        ("cum_utility (o_v)", "driver ki trips ki values ka jod; fairness ka base."),
        ("Deadhead", "pickup tak khaali drive; unpaid."),
        ("Decision", "ek dispatch ka record: candidates, chosen, counterfactual, explanation."),
        ("Dispatcher tables", "sirf test week se pehle ke trips se bani travel tables (`_train`)."),
        ("Driver share", "fare ka hissa jo driver ko milta hai (75%, Bengaluru 80%)."),
        ("ε-greedy", "training mein probability ε se random jodi (exploration); 0.9 → 0.05."),
        ("Episode", "training mein poore week ka ek run."),
        ("Feasible", "pickup distance ≤ max pickup km (live: radius)."),
        ("Forecast week", "seasonal-naive demand se bana synthetic week (Kang, FairFare training)."),
        ("Full-time / part-time / in-between", "≥ 40 h / ≤ 20 h / beech ke drivers (groups 0/1/2)."),
        ("γ (gamma)", "discount factor 0.9; trip ke slots k pe γ^k."),
        ("Gini", "inequality 0 (barabar) se 1 tak."),
        ("H_v", "driver ke online ghante (idle samet)."),
        ("Hungarian (Kuhn-Munkres)", "optimal matching algorithm (scipy `linear_sum_assignment`)."),
        ("κ (kappa)", "Nash mein 10% of fleet value per hour; log ko stable rakhta hai."),
        ("λ, λ_w, λ_b, λ_ν", "trade-off weights: 1, 1, 16, 0.5."),
        ("Leakage", "test week ka future data decision mein aa jaana; dispatcher tables se roka."),
        ("Live window", "7 din ka data, city ke local weekday/time pe start, 5-6 din history."),
        ("Manual driver", "jiska Driver tab khula hai; offers Accept ka wait karte hain."),
        ("MOMAQL", "multi-objective multi-agent Q-learning (base paper ka method)."),
        ("No-action", "score ≤ 0 pe jodi na banana (paper Sec. 4.3)."),
        ("Occupancy", "trip ke liye driver ke busy slots (pickup + trip)."),
        ("Offer", "manual driver ko ride ka prastaav, 15 real seconds."),
        ("Offered load", "requests ke busy slots ÷ online slots; target 0.60."),
        ("ω (omega)", "fairness ko value scale pe laane wala factor; calibrated per city."),
        ("Pay", "driver share × fare; drop-off pe earned."),
        ("Persona", "Ramesh, Suresh, Mohan: demo ke liye jode gaye teen drivers."),
        ("Profile (p)", "48 time profiles = weekday/weekend × 24 ghante."),
        ("ρ (rate)", "value per hour `o_v / H_v` (H ≥ 2 h)."),
        ("Radius", "rider-tab ride ke liye badhta pickup range (+50%/min, max 2×)."),
        ("Resync", "rule ke trackers ko jo sach mein hua usse dobara banana."),
        ("Sample rate", "real trips ka kitna hissa requests banta hai (load 0.60 ke liye)."),
        ("Scalarisation", "do objectives (value, fairness) ko ek number mein jodna."),
        ("Score", "rule ka kisi jodi ko diya number; sabse bada pehle."),
        ("Service guarantee", "live app layer: rider free driver ke paas khada na rahe."),
        ("Service rate", "offline: slot mein match hui requests; live: served ÷ (served + expired)."),
        ("Slot", "5 minute ka decision epoch; hafte mein 2,016."),
        ("SlotContext", "research ka input object: requests, drivers, U, occupancy, feasible, state."),
        ("State bucket (b)", "5 rate × 5 busy deficit levels = 25."),
        ("Surge", "demand multiplier; > 1 pe extra rides aur fare × surge."),
        ("Story", "Control room ka scripted example: dono rules ek snapshot pe."),
        ("TD learning", "temporal-difference update of V."),
        ("Tick", "~5 Hz WebSocket frame: drivers, rides, events, metrics."),
        ("Tracker (VarianceTracker)", "S, Q (aur groups ke) rakh ke O(1) ΔVar."),
        ("Traffic factor", "Control room slider; sirf minutes ko multiply karta hai."),
        ("Utility / value (u)", "trip value − khaali drive cost, time-aware, money units."),
        ("V table", "learned value `V[profile, zone, bucket]`."),
        ("Warm start", "session start se pehle ke din session ke rule se replay."),
        ("Within-group variance", "apne group ke andar spread."),
        ("World tables", "saare trips se bani tables: jo sach mein hota hai."),
        ("Zone (node)", "city ka hissa: NYC 87 grid cells, Chicago 77 areas, Bengaluru 48."),
    ]
    return join(
        chapter("ch18", 18, "Glossary", "Har term ek line mein."),
        glossary(G),
    )


def render(F) -> str:
    return join(ch12(F), ch13(F), ch14(F), ch15(F), ch16(F), ch17(F), ch18(F))
