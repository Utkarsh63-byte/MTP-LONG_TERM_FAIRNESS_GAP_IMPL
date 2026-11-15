"""Chapters 1-5: the story, the base paper and its gaps, the big picture,
the tech stack and the code map."""
from __future__ import annotations

import diagrams as D
from facts import big, money, num, pct, sig
from markup import (Raw, box, chapter, code, figure, formula, h2, h3, join, kv, ol, p, table,
                    two, ul)


def _t1(F):
    return {r["method"]: r for r in F.thesis.get("table1", [])}


def _t2(F):
    return {r["method"]: r for r in F.thesis.get("table2", [])}


# ---------------------------------------------------------------------------
# Chapter 1
# ---------------------------------------------------------------------------
def ch1(F) -> str:
    t1 = _t1(F)
    kang, ours = t1["Kang et al. (reproduced)"], t1["Ours (Gap 1+2)"]
    loss = 1 - ours["total_utility"] / kang["total_utility"]
    c = F.toy_cand
    r, s, m = c["ramesh"], c["suresh"], c["mohan"]
    rq = F.toy["request"]
    fl = F.toy["fleet"]
    nyc, chi, blr = F.city["nyc"], F.city["chicago"], F.city["bengaluru"]

    def given_up(city):
        return 1 - city.res["ours"]["total_value"] / city.res["kang"]["total_value"]

    app_rows = []
    for city in (nyc, chi, blr):
        k, o = city.res["kang"], city.res["ours"]
        app_rows.append([city.name + (" (synthetic)" if city.meta.get("kind") == "synthetic" else ""),
                         f"{k['rate_ratio']:.2f}", f"**{o['rate_ratio']:.2f}**",
                         f"{sig(k['rate_between'])} → {sig(o['rate_between'])}",
                         pct(given_up(city)),
                         f"{pct(k['service_rate'])} → {pct(o['service_rate'])}"])
    ours_score = F.learn_alg["ours"]["steps"][3]["rows"]
    sc = {row["name"]: row for row in ours_score}
    g_rows = {row["name"]: row for row in F.learn_alg["greedy"]["steps"][1]["rows"]}

    return join(
        chapter("ch1", 1, "Poori kahani ek nazar mein",
                "Sirf 10 minute hain? Yeh chapter padh lo. Baaki guide isi kahani ko ek-ek "
                "formula aur ek-ek API call tak kholti hai."),
        h2("ch1-pitch", "30-second pitch (bolne layak)"),
        box("remember", [
            "Ride-hailing app mein *dispatcher* har kuch second mein decide karta hai ki kaunsi ride "
            "kis driver ko jaaye. Base paper (Kang et al., ECML PKDD 2024) fairness ko \"hafte ke "
            "**total** earnings barabar hon\" maanta hai. Problem: yeh definition **ghante** nahi "
            "dekhti. Kam ghante chalane wala part-timer per hour zyada kamata hai, aur zyada ghante "
            "chalane wala full-timer per hour peeche reh jaata hai, phir bhi paper ise \"fair\" kehta hai.",
            "Meri thesis teen gap bharti hai: **Gap 1a** trip ki value ko traffic-aware banata hai, "
            "**Gap 1b** fairness ko *value per hour* pe le jaata hai aur full-time/part-time groups ke "
            f"*andar* aur *beech* alag naapta hai, **Gap 2** \"kaam milne ka mauka\" (busy share) bhi "
            f"fairness mein jodta hai. Thesis ke New York run mein part-time ÷ full-time per-hour ratio "
            f"**{kang['rate_group_ratio']:.2f} → {ours['rate_group_ratio']:.2f}** ho gaya (1.00 = "
            f"barabar), sirf **{pct(loss)}** total utility kam karke.",
            "**FairFare** app isi research code ko live chalata hai: rider ride book karta hai, "
            "driver offer accept karta hai, aur control room mein har decision ka \"kyun\" dikhta hai. "
            "Teen cities (New York, Chicago, synthetic Bengaluru) aur 10 dispatch rules.",
        ], title="Pitch"),
        h2("ch1-toy", "Ek ride, teen drivers: poora idea ek example mein"),
        p(f"{F.toy['day']} {F.toy['time']}, {F.toy['city']}. Ek rider **{rq['pickup']}** se "
          f"**{rq['dropoff']}** jaana chahta hai ({rq['trip_km']:.1f} km). Teen drivers free hain. "
          f"Fleet mein {fl['n_drivers']} drivers hain ({fl['n_full_time']} full-time, "
          f"{fl['n_part_time']} part-time); baaki busy hain par fairness ke hisaab mein gine jaate hain."),
        table(["Driver", "Group", "Is hafte ghante", "Value kamayi", "Per hour", "Busy share",
               "Pickup door"],
              [[x["name"], x["group_name"], f"{x['hours_week']:.0f} h", money(x["earned_week"], "₹", 0),
                money(x["rate"], "₹", 0) + "/h", pct(x["busy_share"], 0), f"{x['pickup_km']:.1f} km"]
               for x in (r, s, m)], align="llrrrrr"),
        two(box("paper", [
            f"Paper ka rule **weekly totals** barabar karna chahta hai. Fleet average total "
            f"{money(fl['mean_total'], '₹', 0)} hai. Suresh ka total ({money(s['earned_week'], '₹', 0)}) "
            f"average se kam hai, isliye use **bonus** milta hai; Ramesh ({money(r['earned_week'], '₹', 0)}) "
            f"average se upar hai, use **penalty**.",
            f"Score: Suresh **{money(g_rows['Suresh']['score'], '₹')}**, Ramesh "
            f"{money(g_rows['Ramesh']['score'], '₹')}, Mohan {money(g_rows['Mohan']['score'], '₹')}. "
            f"Ride **Suresh** ko, jabki woh pehle se {money(s['rate'], '₹', 0)}/h kama raha hai, "
            f"Ramesh se do guna.",
        ], title="Old rule (Kang et al.): Suresh"),
            box("idea", [
                f"FairFare **value per hour** dekhta hai. Ramesh {money(r['rate'], '₹', 0)}/h pe fleet "
                f"average ({money(fl['mean_rate'], '₹', 0)}/h) se neeche hai, aur full-timers as a group "
                f"({money(fl['rate_ft'], '₹', 0)}/h) part-timers ({money(fl['rate_pt'], '₹', 0)}/h) se "
                f"peeche hain. Isliye Ramesh ko bada pay **bonus** milta hai.",
                f"Score: Ramesh **{money(sc['Ramesh']['score'], '₹')}**, Mohan "
                f"{money(sc['Mohan']['score'], '₹')} (idle hai, access bonus), Suresh "
                f"{money(sc['Suresh']['score'], '₹')}. Ride **Ramesh** ko.",
            ], title="FairFare (thesis): Ramesh")),
        p("Yahi poori thesis hai: *\"fair\" ka matlab kya hai*, isse decide hota hai ki ride kise "
          "milegi. Paper ka fair = barabar total. Thesis ka fair = barabar **per-hour** value (group "
          "ke andar bhi, groups ke beech bhi) + kaam ka barabar mauka."),
        h2("ch1-gaps", "Thesis ne kya badla: teen gaps ek table mein"),
        table(["Gap", "Paper kya karta hai", "Thesis kya karta hai", "Ek line formula"], [
            ["**1a** traffic", "Travel time ko poore period ke average pe flat kar deta hai; trip ki "
             "value distance hai, waqt nahi dekhti.",
             "Har ghante (48 time profiles) ka travel time; jam mein paid trip ki value kam, khaali "
             "drive ka cost zyada.", "`U = f·Geo(s,d)/c − f·Geo(g,s)·c`"],
            ["**1b** hours", "Fairness = Var(weekly totals). Ghante nahi dekhta.",
             "Fairness = Var(value per hour), within + between groups mein toda (law of total variance).",
             "`ρ = o / H`"],
            ["**2** access", "Sirf earnings dekhta hai; driver kitni der khaali baitha, yeh kahin nahi.",
             "Busy share ν = busy slots / online slots, uske variance pe penalty.", "`ν = busy / online`"],
        ], align="llll", widths=["11%", "30%", "36%", "23%"]),
        h2("ch1-app", "FairFare app kya hai"),
        ul([
            "**Teen live tabs**: *Rider* (ride book karo), *Driver* (Ramesh, Suresh, Mohan ya koi bhi "
            "driver ban ke offer accept karo), *Control room* (map, fairness numbers, rule badlo, stories).",
            "**Chaar offline/explain pages**: *Home* (city + rule chuno), *Compare* (do rules, poora test "
            "week, ghante-ghante), *Learn* (har rule ek worked example se), *Results* (10 rules × 3 cities).",
            "**Har number research code se**: utility, fairness trackers, learned value tables aur "
            "metrics `ltf/` se aate hain (read-only reuse, copy nahi).",
            "**Live clock**: session city ke *abhi ke local time* pe start hota hai, data ke usi weekday "
            "aur time pe, aur pichhle 5-6 din pehle hi replay ho chuke hote hain.",
        ]),
        h2("ch1-results", "Main results ek nazar mein"),
        h3("Thesis (research protocol, distance units, New York)"),
        table(["Method", "PT ÷ FT per hour", "Between-group var", "Util var", "Total utility",
               "Service rate"],
              [[name, f"{t1[name]['rate_group_ratio']:.2f}", sig(t1[name]["rate_var_between"]),
                sig(t1[name]["util_var"]), num(t1[name]["total_utility"], 0),
                pct(t1[name]["service_rate"])]
               for name in ("Greedy", "REASSIGN", "LAF", "Balance Ride-Pooling",
                            "Kang et al. (reproduced)", "Ours (Gap 1+2)")],
              align="lrrrrr", highlight={5}, caption="Source: ../outputs/table1_methods.csv"),
        h3("App (money units, leak-free protocol, full test week)"),
        table(["City", "Old rule PT÷FT", "FairFare PT÷FT", "Between-group var", "Value given up",
               "Served (old → FairFare)"], app_rows, align="lrrrrr",
              caption="Source: data/results/<city>/methods.csv"),
        box("warn", [
            "FairFare **zyada riders serve nahi karta**. Service rate old rule se thoda kam hai "
            f"(New York {pct(nyc.res['kang']['service_rate'])} → {pct(nyc.res['ours']['service_rate'])}). "
            "Fairness ki keemat thodi value aur thoda service hai, aur synthetic Bengaluru mein yeh keemat "
            f"badi hai ({pct(given_up(blr))} value). Ise chhupana nahi, seedha batana hai (Chapter 14).",
        ]),
    )


# ---------------------------------------------------------------------------
# Chapter 2
# ---------------------------------------------------------------------------
def ch2(F) -> str:
    t1 = _t1(F)
    cfg = F.cfg
    return join(
        chapter("ch2", 2, "Problem, base paper aur uske gaps",
                "Pehle samjho problem kya hai, phir paper ne kaise solve kiya, phir kahan kami reh gayi."),
        h2("ch2-problem", "Dispatch problem simple words mein"),
        p(f"Time ko **{cfg.time.slot_minutes}-minute slots** mein baanta jaata hai (ek hafte mein "
          f"7 × 288 = 2,016 slots). Har slot mein:"),
        ul([
            "**Requests** aati hain: request `r = (t, s, d)`, matlab time `t` pe pickup `s` se "
            "drop-off `d`. City ko *zones* (nodes) mein baanta gaya hai: New York 87 grid cells, "
            "Chicago 77 community areas, Bengaluru 48 neighbourhoods.",
            "**Free drivers** hote hain: driver `v` abhi zone `g` mein hai, online hai, aur koi trip "
            "nahi chala raha.",
            "Dispatcher ek **matching** chunta hai: har request ko zyada se zyada ek driver, har driver "
            "ko zyada se zyada ek request. Har (request, driver) jodi ki ek **value** `u` hoti hai.",
            "Driver trip lene ke baad `occupancy` slots tak busy rehta hai (pickup tak jaana + trip).",
        ]),
        p("Do goals ek saath: **efficiency** (total value zyada) aur **fairness** (hafte bhar mein "
          "drivers ke saath barabari). Dono ladte hain: sabse value wali jodi aksar usi driver ko "
          "jaati hai jo pehle se aage hai."),
        h2("ch2-paper", "Base paper: Kang et al., ECML PKDD 2024"),
        p("*\"Long-term Fairness in Ride-Hailing Platform\"* (Y. Kang, J. Chan, W. Shao, F. D. Salim, "
          "C. Leckie; arXiv:2407.17839). Paper ke equations, simple notes ke saath:"),
        formula("""
U(r, v) = Geo(s_r, d_r) − Geo(g_v, s_r)                ‖ A.1 utility: paid km minus empty (deadhead) km
τ(a, b, t) := τ̄(a, b)   for every t                     ‖ A.2 travel time flattened to the period mean
π(M) = Σ_v o_v                                          ‖ Eq. 1 efficiency: total utility of all drivers
F(M) = Var(o_v) = (1/n) Σ_v (o_v − ō)²                 ‖ Eq. 2 long-term fairness: variance of weekly totals
max_M  π(M) − λ · F(M)                                  ‖ Eq. 3 one objective, λ = price of unfairness
r_v^t = Σ_{a ∈ A(v, t)} [ Geo(s_a, d_a) − Geo(g_v, s_a) ]  ‖ Eq. 6 reward: sum over all requests given to v
SR = Σ_v r_v − λ · ω · Var(r_v)                         ‖ Eq. 7 scalarisation used in Q-learning
F̂ = σ(o) / ō                                            ‖ Eq. 8 normalised fairness (coefficient of variation)
""", title="Paper ke equations"),
        kv([
            ("Method", "**MOMAQL**: multi-objective multi-agent Q-learning. Har driver ek agent; state = "
             "drivers aur requests ki locations; action = request assign karna ya *no-action*."),
            ("Prediction", "3-layer MLP lagged hourly request counts se agle ghante ki demand predict karta "
             "hai; predicted requests MDP ke *action space* mein daale jaate hain taaki policy future demand "
             "anticipate kare. Paper ki main novelty yahi hai."),
            ("Weights", f"λ = 1, ω = 0.6, γ = 0.9 (paper ke values)."),
            ("Experiments", "NYC yellow taxi data, peak 2 ghante/din, sampling rate 0.05. Baselines: "
             "Greedy, REASSIGN (Lesmana 2019), LAF (Shi 2021), Balance Ride-Pooling (Raman 2021)."),
            ("Fleet size", "Paper batata nahi. Thesis ne Table 1 se nikala: total ÷ mean = **20 drivers** "
             "har row mein (EQUATIONS.md, N16)."),
        ]),
        h2("ch2-gap1a", "Gap 1a: utility ko traffic nahi dikhta"),
        p("Paper travel time ko period ke average pe flat kar deta hai (A.2), aur utility sirf distance "
          "hai (A.1). Matlab 04:00 ki khaali sadak aur 18:00 ka jam, dono mein trip ki value same. "
          "Driver ka asli kharcha **waqt** hai: jam mein woh kam trips kar paata hai."),
        formula("""
c_p(a, b) = τ_p(a, b) / τ̄(a, b),   clip to [0.5, 3.0]              ‖ N1 congestion multiplier, p = time profile
U_p = Geo(s, d) / c_p(s, d) − w · Geo(g, s) · c_p(g, s)            ‖ N2 time-aware utility, w = 1
c ≡ 1   ⇒   U_p = Geo(s, d) − Geo(g, s)                          ‖ paper ka formula ek special case hai
""", title="Thesis ka fix"),
        table(["Scenario (8 km trip, pickup 2 km door)", "c(trip)", "c(pickup)", "Utility"], [
            ["Paper (koi bhi time)", "-", "-", "8 − 2 = **6.00 km**"],
            ["Thesis, 04:00 khaali sadak", "0.6", "0.6", "8/0.6 − 2×0.6 = **12.13 km**"],
            ["Thesis, 18:00 jam", "2.0", "2.0", "8/2.0 − 2×2.0 = **0.00 km**"],
            ["Thesis, 18:00, pickup 5 km door", "2.0", "2.0", "8/2.0 − 5×2.0 = **−6.00 km**"],
        ], align="lccl", caption="Worked example (EQUATIONS.md, N2)"),
        p("Aakhri row mein paper `8 − 5 = +3` (faydemand) kehta hai, jabki asal mein woh trip ghaate ki "
          "hai. Thesis ne real data pe naapa: **10.2%** (driver, request, time) triples mein sign hi "
          "ulat jaata hai."),
        h2("ch2-gap1b", "Gap 1b: fairness ghante nahi dekhti"),
        p("Paper ka Eq. 2 sirf weekly totals ka variance hai. Do drivers socho:"),
        table(["Driver", "Weekly total o", "Ghante H", "Per hour ρ = o/H"], [
            ["A (full-time)", "6000", "60 h", "**100**"],
            ["B (part-time)", "6000", "15 h", "**400**"],
        ], align="lrrr"),
        p("`Var(o) = 0`, toh paper kehta hai *perfectly fair*. Par per hour 4 guna farq hai "
          "(`Var(ρ) = 22,500`). Thesis ke 200-driver fleet pe totals barabar karne se per-hour rates "
          "**47.9 se 375.7** (7.8×) tak phail jaate hain. Paper ke saare purane methods "
          f"PT÷FT ratio **{min(t1[k]['rate_group_ratio'] for k in t1 if k != 'Ours (Gap 1+2)'):.2f}"
          f"-{max(t1[k]['rate_group_ratio'] for k in t1 if k != 'Ours (Gap 1+2)'):.2f}** pe hain."),
        h2("ch2-gap2", "Gap 2: kaam milne ka mauka (access) naapa hi nahi jaata"),
        p("Ek driver 8 ghante online rahe aur do trips mile, doosre ko das. Agar earnings kisi wajah se "
          "match ho jaayein, toh paper dono ko barabar maanta hai, aur 6 ghante ka zabardasti ka idle "
          "time kahin record nahi hota. Thesis **busy share** `ν = busy slots / online slots` naapta hai "
          "aur `Var(ν)` ko fairness mein jodta hai. Raw ν ke saath *opportunity-normalised* ν bhi report "
          "hota hai, taaki 04:00 baje online driver ki kam demand ko platform ki galti na maana jaaye."),
        h2("ch2-more", "Paper ki do aur dikkatein jo thesis ne theek ki"),
        ul([
            "**Capacity**: paper ka reward (Eq. 6) ek driver ko ek slot mein unlimited requests de sakta "
            "hai, aur utility mein time hai hi nahi. Thesis ne naapa ki paper ke numbers ka matlab "
            "~1,924 trips per driver per week hai jabki physical maximum ~53 hai (36× over capacity). "
            "Thesis mein driver ek waqt mein ek trip chalata hai aur `occupancy` slots tak busy rehta hai.",
            "**ω = 0.6 transfer nahi hota**: variance squared units mein hai, toh fairness penalty ka "
            "size fleet, horizon aur quantity pe depend karta hai. Thesis ω ko data se calibrate karti "
            "hai (Chapter 7.7). Bina calibration utilisation penalty ~270 guna chhota tha, yaani bekaar.",
            "Chhoti baatein: Eq. 4 printed form mein poore system mein sirf ek assignment allow karta hai "
            "(thesis per-request reading lagati hai); Eq. 8 negative mean pe meaningless hai.",
        ]),
        h2("ch2-solution", "Thesis ka solution, equation by equation"),
        table(["#", "Kya", "Formula", "Kyun"], [
            ["N1", "Congestion multiplier", "`c = τ_p/τ̄`, clip [0.5, 3]", "traffic ki jaankari jo paper phenk deta hai"],
            ["N2", "Time-aware utility", "`f·Geo(s,d)/c − w·f·Geo(g,s)·c`", "jam mein trip kam keemti; c=1 pe paper"],
            ["N3", "Occupancy", "`max(1, ⌈(τ(g,s)+τ(s,d))/5⌉)` slots", "\"busy tha ya nahi\" ka jawab, Gap 2 ke liye zaroori"],
            ["N4", "Hourly rate", "`ρ_v = o_v / H_v` (H ≥ 2 h)", "ghante fairness mein aayein"],
            ["N5", "Variance decomposition", "`Var = within + between`", "group gap alag dikhe (law of total variance)"],
            ["N6", "Group ratio", "`mean ρ(PT) / mean ρ(FT)`", "ek number, 1.00 = barabar"],
            ["N7", "Utilisation", "`ν_v = busy / online`", "access fairness"],
            ["N8", "Opportunity-normalised ν", "`ν / (same slots ka busy fraction)`", "driver ke apne schedule ka asar hatao"],
            ["N9", "Extended objective", "`Σu − ω_ρ(λ_w·W + λ_b·B) − ω_ν·λ_ν·Var(ν)`", "jo optimise hota hai"],
            ["N10", "ω calibration", "`ω_x = mean|u| / (2·mean|x|·dx/n)`", "penalty aur value ek scale pe"],
            ["N11", "Exact O(1) variance change", "`ΔVar = (2x_j·dx+dx²)/n − (2S·dx+dx²)/n²`", "har pair ka penalty tez"],
            ["N12", "MOMAQL score", "`r + γ^k·V(s′) − V(s)`, state mein fairness bucket", "policy fairness *dekh* sake"],
        ], align="llll", cls="compact", widths=["6%", "22%", "38%", "34%"]),
    )


# ---------------------------------------------------------------------------
# Chapter 3
# ---------------------------------------------------------------------------
def arch_svg() -> str:
    N = [
        dict(id="browser", x=6, y=6, w=540, h=80, title="Browser: React app (Vite build)", kind="browser",
             valign="top", align="left", lines=[]),
        dict(id="home", x=16, y=34, w=70, h=42, title="Home", lines=["/"], kind="browser", ts=10, ls=8.5),
        dict(id="rider", x=91, y=34, w=70, h=42, title="Rider", lines=["/rider"], kind="browser", ts=10, ls=8.5),
        dict(id="driver", x=166, y=34, w=70, h=42, title="Driver", lines=["/driver"], kind="browser", ts=10, ls=8.5),
        dict(id="control", x=241, y=34, w=70, h=42, title="Control", lines=["/control"], kind="browser", ts=10, ls=8.5),
        dict(id="compare", x=316, y=34, w=70, h=42, title="Compare", lines=["/compare"], kind="browser", ts=10, ls=8.5),
        dict(id="learn", x=391, y=34, w=70, h=42, title="Learn", lines=["/learn"], kind="browser", ts=10, ls=8.5),
        dict(id="results", x=466, y=34, w=70, h=42, title="Results", lines=["/results"], kind="browser", ts=10, ls=8.5),
        dict(id="tiles", x=566, y=18, w=108, h=54, title="Map tiles", lines=["OpenFreeMap", "(CARTO fallback)"],
             kind="ext", ts=10, ls=8.5),
        dict(id="api", x=6, y=132, w=300, h=52, title="FastAPI server (api/app.py)",
             lines=["REST /api/* · WebSocket /ws · serves frontend/dist", "AppState: one live session, ticker 5 Hz"],
             kind="server"),
        dict(id="geo", x=330, y=132, w=150, h=52, title="geocode.py", lines=["city places first,", "then Photon (cached)"],
             kind="server", ts=10.5),
        dict(id="photon", x=504, y=132, w=170, h=52, title="Photon (komoot)", lines=["OpenStreetMap search", "no API key"],
             kind="ext", ts=10.5),
        dict(id="engine", x=6, y=214, w=300, h=54, title="LiveEngine (engine/live.py)",
             lines=["events in time order · dispatch every 30 s", "offers · trips · pay · decisions · stories"],
             kind="engine"),
        dict(id="offline", x=330, y=214, w=344, h=54, title="Offline readers (api/app.py)",
             lines=["results(), compare() read data/results", "learn() → algorithms/learn.py (toy example)"],
             kind="server", ts=10.5),
        dict(id="reg", x=6, y=298, w=300, h=52, title="Rules (algorithms/registry.py)",
             lines=["10 rules: make_policy · resync · explain", "new_policies.py: nearest, ours_hungarian, nash"],
             kind="rule"),
        dict(id="replay", x=330, y=298, w=344, h=52, title="engine/replay.py + sim/adapter.py",
             lines=["run_replay = research Environment.run, line by line", "bundle → research Scenario, live window, personas"],
             kind="engine", ts=10.5),
        dict(id="ltf", x=6, y=380, w=668, h=54, title="Research code ltf/ (read-only, reused as is)",
             lines=["utility.py · methods/base.py (VarianceTracker, omegas) · greedy.py · classical.py · momaql.py",
                    "sim/env.py · sim/requests.py · metrics/fairness.py · data/traveltime.py"],
             kind="rule", fill="#FFF7ED"),
        dict(id="data", x=6, y=464, w=668, h=46, title="FairFare/data",
             lines=["bundles/<city> (tables, trips, fleet, zones, places) · models/<city> (V tables, omegas) · results/<city>"],
             kind="data"),
    ]
    E = [
        dict(a="browser", sa="s", b="api", sb="n", af=0.2, bf=0.36, label="REST (fetch JSON)", colour=INK_),
        dict(a="browser", sa="s", b="api", sb="n", af=0.42, bf=0.8, label="WebSocket /ws", colour=ACC_, both=True),
        dict(a="browser", sa="e", b="tiles", sb="w", af=0.3, bf=0.5, colour=GREY_),
        dict(a="browser", sa="s", b="geo", sb="n", af=0.75, bf=0.5, label="/api/search", colour=GREY_, dashed=True),
        dict(a="geo", sa="e", b="photon", sb="w", colour=GREY_),
        dict(a="api", sa="s", b="engine", sb="n", label="engine methods", colour=INK_),
        dict(a="api", sa="e", b="offline", sb="n", af=0.85, bf=0.3, colour=GREY_,
             via=[(318, 176.2), (318, 200), (433.2, 200)], label="offline pages", lpos=(392, 200)),
        dict(a="engine", sa="s", b="reg", sb="n", label="assign · explain", colour=INK_),
        dict(a="engine", sa="e", b="replay", sb="w", af=0.75, bf=0.3, label="warm start", colour=PUR_),
        dict(a="reg", sa="s", b="ltf", sb="n", af=0.5, bf=0.22, label="policies", colour=INK_),
        dict(a="replay", sa="s", b="ltf", sb="n", af=0.5, bf=0.75, label="Scenario, metrics", colour=INK_),
        dict(a="ltf", sa="s", b="data", sb="n", label="reads", colour=GREY_),
    ]
    return D.boxes(N, E, width=680, height=516)


INK_, ACC_, GREY_, PUR_ = D.INK, D.ACCENT, D.GREY, D.PURPLE


def pipeline_svg() -> str:
    N = [
        dict(id="raw", x=6, y=10, w=200, h=82, title="1. Raw data", kind="ext",
             lines=["NYC: ../cache (research, read-only)", "Chicago: open-data portal CSVs",
                    "Bengaluru: synthetic generator"], ts=10.5, ls=8.8),
        dict(id="bundle", x=240, y=10, w=200, h=82, title="2. City bundle", kind="data",
             lines=["python -m fairfare.cities build <city>", "tables.npz · trips · fleet · zones",
                    "research table builders"], ts=10.5, ls=8.8),
        dict(id="train", x=474, y=10, w=200, h=82, title="3. Training", kind="rule",
             lines=["python -m fairfare.training <city>", "omegas.json (calibrated weights)",
                    "brp / kang / ours .npz (V tables)"], ts=10.5, ls=8.8),
        dict(id="exp", x=474, y=150, w=200, h=82, title="4. Offline experiments", kind="engine",
             lines=["python -m fairfare.experiments <city>", "10 rules × full test week",
                    "methods.csv · frames_*.json"], ts=10.5, ls=8.8),
        dict(id="pages", x=240, y=150, w=200, h=82, title="5a. Offline pages", kind="browser",
             lines=["Results, Compare, Home card", "read data/results", "(no simulation at request time)"],
             ts=10.5, ls=8.8),
        dict(id="live", x=6, y=150, w=200, h=82, title="5b. Live session", kind="server",
             lines=["bundle + models + omegas", "live window at local time", "warm start, then live events"],
             ts=10.5, ls=8.8),
    ]
    E = [
        dict(a="raw", sa="e", b="bundle", sb="w", colour=INK_),
        dict(a="bundle", sa="e", b="train", sb="w", colour=INK_),
        dict(a="train", sa="s", b="exp", sb="n", colour=INK_),
        dict(a="exp", sa="w", b="pages", sb="e", colour=INK_),
        dict(a="bundle", sa="s", b="live", sb="n", af=0.15, bf=0.5, colour=GREY_,
             via=[(270, 112), (106, 112)], label="tables, fleet", lpos=(188, 112)),
        dict(a="train", sa="s", b="live", sb="n", af=0.08, bf=0.8, colour=GREY_,
             via=[(490, 130), (166, 130)], label="V tables, ω", lpos=(380, 130)),
    ]
    return D.boxes(N, E, width=680, height=238)


def ch3(F) -> str:
    e = F.engine
    return join(
        chapter("ch3", 3, "Big picture: architecture aur flow",
                "Do hisse hain: thesis ka research code (`ltf/`) aur uske upar bana app (`FairFare/`). "
                "App research code ko copy nahi karta, seedha import karta hai."),
        h2("ch3-arch", "Architecture diagram"),
        figure(arch_svg(), "Upar se neeche: browser tabs → FastAPI → LiveEngine → rules → research "
                           "code → data files. Hara teer = WebSocket (dono taraf).", cls="w92"),
        box("idea", [
            "Browser sirf dikhata hai. Saara simulation **server pe** ek `LiveEngine` object mein chalta "
            "hai. Saare tabs (Rider, Driver, Control) usi ek session ko dekhte hain, isliye ek tab ki ride "
            "doosre tab mein offer ban ke aati hai.",
            "Rule ka faisla research code (`ltf/methods/*`) karta hai. App ka kaam hai: continuous time, "
            "map pe gaadiyan, offers, pay, aur \"kyun\" ki explanation.",
        ]),
        h2("ch3-journey", "Ek ride ka safar (short version)"),
        ol([
            "Rider tab place search karta hai (`/api/search`) ya map tap karta hai (`/api/reverse`).",
            "`POST /api/quote`: fare, pickup ETA, driver ka pay (fare ka share).",
            "`POST /api/rides`: ride *searching* state mein engine ki waiting list mein.",
            f"Agla dispatch round (har {e.dispatch_s} s simulated): saari waiting rides × saare free "
            "drivers ek research `SlotContext` mein; rule (policy) jodiyan chunta hai.",
            "Agar chuna gaya driver kisi Driver tab mein khula hai (*manual*), use **offer** jaata hai "
            f"({e.offer_s} real seconds); warna trip seedha shuru.",
            "Accept → driver pickup ki taraf (*arriving*) → pickup event → *on trip* → drop-off event.",
            "Value (fairness wala number) assignment pe hi driver ke `cum_utility` mein judta hai; "
            "pay (fare × share) drop-off pe `earned` mein.",
            "Har badlaav WebSocket se tabs tak: `ride`, `persona`, `tick` messages.",
            "*Why this driver?* → `GET /api/decisions/{id}`: har candidate ka score, tukdon mein.",
        ]),
        p("Poora detailed flow, har call ke saath, Chapter 11 mein sequence diagrams se."),
        h2("ch3-pipeline", "Offline pipeline: data se app tak"),
        figure(pipeline_svg(), "Steps 1-4 ek baar chalte hain (ya data badle tab). Step 5 server "
                               "start hone pe aur har naye session pe."),
        h2("ch3-what", "Kya implement kiya, kahan, aur kyun"),
        table(["Feature", "Kahan", "Kyun"], [
            ["City bundles (3 cities)", "`bundle.py`, `cities/*.py`",
             "har city ek hi format mein, research table builders se, taaki NYC jaisa hi estimate ho"],
            ["Leak-free protocol", "`adapter.dispatch_utility_for`, `bundle.travel_time('train')`",
             "dispatcher test week ka traffic nahi jaanta; result honest"],
            ["Training", "`training.py`", "omegas + V tables; test week unseen rehta hai"],
            ["Offline experiments", "`experiments.py`", "10 rules ek hi week pe, research metrics se"],
            ["Exact replay", "`engine/replay.py`", "research Environment ka line-by-line copy + stop_slot"],
            ["Live engine", "`engine/live.py`", "continuous time, offers, pay, explanations"],
            ["3 new rules", "`algorithms/new_policies.py`", "nearest (apps), optimal matching, Nash welfare"],
            ["Explain + resync", "`registry.explain/resync`", "score ke tukde dikhana; jo hua usse trackers"],
            ["Learn content", "`algorithms/learn.py`", "har rule ek computed toy example se"],
            ["Local-time start", "`adapter.live_window`", "demo \"abhi\" ke waqt jaisa lage"],
            ["Service guarantee", "`LiveEngine._dispatch_round`", "live mein rider free driver ke paas na khada rahe (app layer)"],
            ["Place search", "`geocode.py`", "Photon/OSM, bina key, cache ke saath"],
            ["Handbook + this guide", "`handbook/`, `docs/study_guide/`", "padhne aur viva ke liye"],
        ], align="lll", cls="compact", widths=["22%", "36%", "42%"]),
    )


# ---------------------------------------------------------------------------
# Chapter 4
# ---------------------------------------------------------------------------
def ch4(F) -> str:
    inst = F.installed
    why = {
        "numpy": "arrays: tables (K×K×48), fleet schedules, trackers",
        "pandas": "trip logs, CSV/parquet",
        "pyarrow": "parquet trip files",
        "scipy": "`linear_sum_assignment` (Hungarian) for REASSIGN, LAF, optimal matching",
        "fastapi": "REST + WebSocket server, async, validation",
        "uvicorn": "ASGI server that runs FastAPI",
        "websockets": "WebSocket protocol for uvicorn (and this guide's Chrome printer)",
        "httpx": "FastAPI TestClient in tests",
        "pytest": "backend tests",
        "python-docx": "algorithm handbook (.docx)",
        "reportlab": "algorithm handbook (.pdf)",
    }
    back = [[f"`{n}`", f"{v}" + (f" (installed {inst.get(n)})" if v == "latest" and inst.get(n) else ""),
             why.get(n, "")] for n, v in F.requirements]
    fwhy = {
        "react": "UI components, hooks",
        "react-dom": "React for the browser",
        "react-router-dom": "pages: /, /rider, /driver, /control, /compare, /learn, /results",
        "maplibre-gl": "WebGL vector map, no API key (open-source Mapbox GL fork)",
        "lucide-react": "icons",
        "@fontsource-variable/inter": "Inter font, bundled (no Google Fonts call)",
        "vite": "dev server (port 5173, proxy to 8000) and production build",
        "@vitejs/plugin-react": "JSX + fast refresh for Vite",
        "tailwindcss": "utility CSS classes",
        "@tailwindcss/vite": "Tailwind v4 Vite plugin",
        "vitest": "frontend test runner (Vite-native, jsdom)",
        "jsdom": "browser DOM inside tests",
        "@testing-library/react": "render components, query like a user",
        "@testing-library/dom": "DOM queries",
        "@testing-library/jest-dom": "matchers like toBeInTheDocument",
        "@testing-library/user-event": "realistic clicks and typing",
    }
    front = [[f"`{n}`", v, fwhy.get(n, "")] for n, v in {**F.npm_deps, **F.npm_dev}.items()]
    return join(
        chapter("ch4", 4, "Tech stack aur har choice kyun",
                "Har library ka kaam aur use chunne ki wajah. Versions project files se padhe gaye hain."),
        h2("ch4-back", f"Backend (Python {F.python}, apna venv FairFare/.venv)"),
        table(["Package", "Version", "Kaam"], back, align="lll", widths=["22%", "26%", "52%"]),
        box("why", [
            "**Numeric stack research ke versions pe pinned** (numpy, pandas, pyarrow, scipy): app research "
            "code ko import karta hai, toh same versions = bit-identical numbers. `tests/test_nyc.py` "
            "isi ko check karta hai (app ka NYC week = thesis ka scenario).",
            "**Alag venv**: research ka venv chhua hi nahi jaata. App ki dependencies (FastAPI etc.) "
            "research environment mein nahi ghusti.",
            "**FastAPI**: async hai, toh ek hi process mein REST, WebSocket aur background ticker saath "
            "chal jaate hain. Flask mein WebSocket ke liye alag extension chahiye; Django is demo ke liye "
            "bhaari hai.",
        ]),
        h2("ch4-front", "Frontend (Vite + React, JavaScript)"),
        table(["Package", "Version", "Kaam"], front, align="lll", widths=["30%", "14%", "56%"]),
        box("why", [
            "**MapLibre GL**: free, open-source, bina API key ke vector maps. Google Maps/Mapbox ko key "
            "aur billing chahiye. Tiles **OpenFreeMap** (positron/dark styles) se, fail ho toh **CARTO**, "
            "woh bhi na mile toh plain background pe zones aur cars phir bhi dikhte hain.",
            "**Koi Redux nahi**: `api/store.js` ek chhota reducer + subscribe store hai, React "
            "`useSyncExternalStore` se padhta hai. Live data ka ek hi source (WebSocket), toh itna kaafi hai.",
            "**Mock backend** (`api/mock.js`, `mockEngine.js`): wahi API interface browser ke andar. "
            "Frontend bina server ke chalta hai (`?mock=1`, ya server na mile toh), aur tests tez rehte hain.",
            "**Tailwind v4**: classes se styling, alag CSS files kam. **Vitest**: Vite ka hi config use "
            "karta hai.",
        ]),
        h2("ch4-ext", "Bahar ki services (sab bina key ke)"),
        table(["Service", "Kis liye", "Agar na mile"], [
            ["OpenFreeMap tiles", "map background (OpenStreetMap data)", "CARTO styles, phir plain background"],
            ["Photon (photon.komoot.io)", "place search + reverse geocoding", "sirf city ke apne places aur zones"],
            ["City of Chicago data portal", "Chicago trips ek baar download (~290 MB)", "bundle pehle se bana ho toh zaroorat nahi"],
        ], align="lll"),
        h2("ch4-design", "Bade design decisions"),
        table(["Decision", "Kya chuna", "Alternative", "Kyun yeh"], [
            ["State kahan", "memory mein ek `LiveEngine`, files mein data", "database",
             "ek demo session; data read-only; restart = fresh replay"],
            ["Ek session", "ek city, ek rule, saare tabs share", "per-user sessions",
             "rider ki ride driver tab tak pahunche, wahi demo hai"],
            ["Time", "simulated clock × speed (default 10×)", "real time",
             "5 minute ki trip demo mein 30 second"],
            ["Live start", "city ka local weekday + time", "fixed Friday 18:00",
             "\"abhi\" jaisa lage; restart naya local time leta hai"],
            ["Numbers", "research code se import", "app mein dobara likhna",
             "thesis aur app ke numbers kabhi alag na hon"],
            ["Prediction", "seasonal-naive (pichhle hafte same ghanta)", "thesis ka MLP",
             "app ke saath torch nahi; har city ke liye simple aur honest"],
            ["Push vs poll", "WebSocket push (5 Hz)", "REST polling",
             "gaadiyan smooth chalein; polling sirf fallback"],
        ], align="llll", cls="compact"),
    )


# ---------------------------------------------------------------------------
# Chapter 5
# ---------------------------------------------------------------------------
def ch5(F) -> str:
    tree = """FairFare/
├── README.md, TODO.md, requirements.txt, .gitignore
├── backend/
│   ├── fairfare/
│   │   ├── __init__.py        # puts ../ (research root) on sys.path, bytecode off
│   │   ├── paths.py           # where data/, models/, results/ live
│   │   ├── bundle.py          # city bundle: build, validate, load (tables, trips, fleet)
│   │   ├── cities/            # nyc.py, chicago.py, bengaluru.py builders + CLI
│   │   ├── sim/adapter.py     # bundle -> research Config/Scenario; live window; personas; runtime
│   │   ├── sim/people.py      # names, cars, the three personas
│   │   ├── algorithms/        # registry.py, new_policies.py, learn.py
│   │   ├── engine/            # replay.py, live.py, geometry.py
│   │   ├── api/app.py         # FastAPI REST + WebSocket + SPA files
│   │   ├── geocode.py         # place search (city places + Photon)
│   │   ├── training.py        # omegas + MOMAQL value tables
│   │   ├── experiments.py     # offline week for every rule
│   │   ├── handbook/          # algorithm handbook (PDF + DOCX) generator
│   │   └── testing.py         # tiny 6-zone test city
│   └── tests/                 # pytest suites (+ conftest research guard)
├── frontend/
│   └── src/
│       ├── App.jsx, main.jsx, index.css
│       ├── api/               # client.js, store.js, backend.jsx, contract.js, mock*.js
│       ├── pages/             # Home, Rider, Driver, Control, Compare, Learn, Results (+ subfolders)
│       ├── map/               # CityMap.jsx, motion.js, styles.js, carIcon.js
│       ├── charts/, components/, lib/format.js
│       └── test/              # fixtures, maplibre mock, setup
├── data/
│   ├── bundles/<city>/        # meta.json, tables.npz, trips.parquet, fleet.*, nodes, zones, places
│   ├── models/<city>/         # brp|kang|ours .npz + .json, omegas.json
│   └── results/<city>/        # methods.csv, summary.json, frames_<rule>.json
├── docs/                      # CONTRACTS.md, specs/, handbook/, screenshots/, study_guide/
└── scripts/                   # run.sh, e2e_check.py, server_keys.py, screenshots.mjs"""
    return join(
        chapter("ch5", 5, "Folder aur code map",
                "Kaunsi file kya karti hai. Code padhte waqt yeh chapter khula rakho."),
        h2("ch5-tree", "FairFare folder"),
        code(tree, title="Tree", cls="tight"),
        box("warn", [
            "**Research folder read-only hai.** `fairfare/__init__.py` research root ko `sys.path` pe daalta "
            "hai aur bytecode band karta hai (koi `__pycache__` research mein nahi). Bundle builds research "
            "cache writes block karte hain (`research_cache_writes_blocked`). Backend tests ka session "
            "fixture har research file ka size + mtime pehle aur baad mein milata hai; kuch bhi badla toh "
            "test fail.",
        ], title="Ground rule"),
        h2("ch5-backend", "Backend modules, ek-ek line mein"),
        table(["Module", "Kaam"], [
            ["`bundle.py`", "City bundle ka schema; `build_bundle` research builders (`ltf.data.graph`, "
             "`ltf.data.traveltime`) se tables banata hai, cache writes block karke; `load_bundle`, validator."],
            ["`sim/adapter.py`", "`make_config` (city overrides), `build_scenario` (research ya bundle pipeline), "
             "`seasonal_naive_week`, `live_window`, `build_window_scenario`, `calibrate_city_omegas`, "
             "`append_personas`, `load_runtime`, `load_live_runtime`."],
            ["`algorithms/registry.py`", "10 rules ka register: `list_algorithms`, `make_policy`, "
             "`new_momaql`, `resync` (trackers jo hua usse), `explain` (score ke tukde)."],
            ["`algorithms/new_policies.py`", "`NearestPolicy`, `NashHoursPolicy`, `OursHungarian` "
             "(MOMAQL subclass), `_optimal_matching`."],
            ["`algorithms/learn.py`", "Learn page: Bengaluru toy (12 drivers), har rule ke steps, concepts, TD demo."],
            ["`engine/replay.py`", "`run_replay`: research `Environment.run` jaisa, plus dispatcher utility, "
             "`stop_slot`, hourly snapshots."],
            ["`engine/live.py`", "`LiveEngine`: events, dispatch, offers, trips, pay, decisions, metrics, stories."],
            ["`engine/geometry.py`", "zone lookup (point in polygon), zone ke andar random points, L-shaped paths."],
            ["`api/app.py`", "`create_app`, `AppState` (session build in thread, ticker, broadcast), saare endpoints."],
            ["`geocode.py`", "`CitySearch` + `Geocoder`: local places pehle, Photon do searches, cache, rate limit."],
            ["`training.py`", "`train_city`: omegas calibrate, training scenarios, MOMAQL.train, save."],
            ["`experiments.py`", "`run_city`: har rule ka full-week replay, metrics, pay, frames, CSV/JSON."],
            ["`cities/*.py`", "NYC (cache se copy), Chicago (download + shift inference), Bengaluru (generator)."],
            ["`handbook/*`", "Algorithm Handbook ka content model + PDF (reportlab) + DOCX renderers."],
        ], align="ll", cls="compact", widths=["26%", "74%"]),
        h2("ch5-frontend", "Frontend modules"),
        table(["File", "Kaam"], [
            ["`App.jsx`", "routes (lazy pages), `chooseBackend()` se live ya mock, `BackendProvider`."],
            ["`api/client.js`", "har endpoint ka function (`makeApi`), HTTP backend, WebSocket client "
             "(auto-reconnect: 0.5, 1, 2, 4, 5 s), `chooseBackend`."],
            ["`api/store.js`", "reducer: session, tick, metrics, events, personas, rides, story, connection."],
            ["`api/backend.jsx`", "React glue: `useLive`, `useSession`, `useAsync`, `useCityGeo`, `useNow`, `useHref`."],
            ["`api/contract.js`", "payload keys (CONTRACTS 7); tests isse server ke keys se milate hain."],
            ["`api/mock*.js`", "in-browser backend: same routes + WS messages, simple engine."],
            ["`pages/*.jsx`", "Home, Rider (sheets, search, logic), Driver (picker, offer, toast), Control "
             "(TopBar, panels, stories), Compare, Learn, Results."],
            ["`map/*`", "`CityMap` (MapLibre), `motion.js` (gaadiyan ticks ke beech glide), styles fallback."],
            ["`lib/format.js`", "har number ka format (money, hours, ratios, local clock, data day)."],
        ], align="ll", cls="compact", widths=["22%", "78%"]),
        h2("ch5-ltf", "Research code (ltf/) jo reuse hota hai"),
        table(["Module", "Kya deta hai"], [
            ["`ltf/config.py`", "`Config` defaults: slots, fairness weights, RL settings, driver model."],
            ["`ltf/utility.py`", "`UtilityModel`: utility (paper/time-aware), occupancy, feasibility, "
             "`assert_reduction`."],
            ["`ltf/methods/base.py`", "`VarianceTracker` (O(1) variance marginals), `calibrate_omegas`."],
            ["`ltf/methods/greedy.py`", "`ScalarisedGreedy`: paper Greedy, efficiency-only."],
            ["`ltf/methods/classical.py`", "`ReassignPolicy`, `LAFPolicy`, `_hungarian`."],
            ["`ltf/methods/momaql.py`", "`MOMAQL`: value table, buckets, score, TD learning, train."],
            ["`ltf/sim/env.py`", "`SlotContext`, `EpisodeResult`, `Environment.run` (slot-by-slot simulator)."],
            ["`ltf/sim/requests.py`", "stratified thinning, sample-rate calibration, synthetic requests from a forecast."],
            ["`ltf/sim/scenario.py`, `drivers.py`, `timeline.py`", "NYC scenario, driver model, timeline."],
            ["`ltf/metrics/fairness.py`", "`compute`: total value, rate/util variance + decomposition, Gini, ratios."],
            ["`ltf/data/graph.py`, `traveltime.py`", "distance graph, τ / τ̄ / c tensors (L0/L1/L2 levels)."],
        ], align="ll", cls="compact", widths=["34%", "66%"]),
    )


def render(F) -> str:
    return join(ch1(F), ch2(F), ch3(F), ch4(F), ch5(F))
