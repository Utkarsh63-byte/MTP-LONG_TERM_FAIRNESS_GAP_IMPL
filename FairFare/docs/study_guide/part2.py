"""Chapters 6-7: the data layer and the research math."""
from __future__ import annotations

import diagrams as D
from facts import money, num, pct, sig
from markup import (box, chapter, code, figure, formula, h2, h3, join, kv, p, table, two, ul)


def _leak_text(F) -> str:
    """Hinglish version of the Learn 'leakage' example, numbers from the toy."""
    r = F.toy_cand["ramesh"]
    rq = F.toy["request"]
    a = r["pickup_km"] * rq["fare_per_km"]
    b = rq["trip_km"] * rq["fare_per_km"]
    u = r["value_dispatch"]
    c_d = (-u + (u * u + 4 * a * b) ** 0.5) / (2 * a)      # solve b/c - a*c = u for c
    return (f"Pichhle hafton ke data ke hisaab se 18:00 pe sadak {c_d:.1f}× slow hoti hai, toh dispatcher "
            f"Ramesh ki trip ko {money(u)} ki aankta hai. Asal mein us din sadak {rq['congestion']:.1f}× slow "
            f"hai aur Ramesh ke hisaab mein {money(r['value'])} judte hain. Rule dispatcher ke number pe "
            f"decide karta hai; credit world ka number milta hai.")


# ---------------------------------------------------------------------------
# Chapter 6
# ---------------------------------------------------------------------------
def ch6(F) -> str:
    rows = []
    for c in F.cities:
        m = c.meta
        t = c.tariff
        cur = c.currency
        g = c.groups
        rows.append([
            f"**{c.name}**",
            "real" if m.get("kind") == "real" else "**synthetic**",
            m.get("source", ""),
            f"{c.n_nodes}",
            f"{m['fleet']['n_drivers']} ({g.get('full-time', 0)} FT · {g.get('part-time', 0)} PT"
            + (f" · {g.get('in-between', 0)} mid" if g.get("in-between") else "") + ")",
            f"{m['train_week'][0]} → {m['test_week'][0]} → {m['test_week'][1]}",
            m["timezone"],
        ])
    tariffs = [[c.name, money(c.meta["fare_per_km"], c.currency), money(c.tariff.get("base"), c.currency),
                money(c.tariff.get("per_km"), c.currency), money(c.tariff.get("per_min"), c.currency),
                money(c.tariff.get("min_fare"), c.currency), pct(c.tariff.get("driver_share"), 0),
                f"{c.max_pickup_km:g} km"] for c in F.cities]
    sampling = [[c.name, f"{c.sample_rate:.4f}", f"{c.n_requests:,}", f"{c.offered_load:.2f}",
                 f"{c.speed_slow[0]:02d}:00 · {c.speed_slow[1]:.1f} km/h",
                 f"{c.speed_fast[0]:02d}:00 · {c.speed_fast[1]:.1f} km/h",
                 f"{c.mult18[0]:.2f} / {c.mult18[1]:.2f}", pct(c.l0_cells)] for c in F.cities]
    pers = [[p_.first, {0: "full-time", 1: "part-time"}[p_.group],
             {"busiest": "sabse busy pickup zone", "second": "Ramesh ke paas ka doosra sabse busy zone",
              "quiet": "dono ke paas ka shaant zone (~25th percentile pickups)"}[p_.home],
             ", ".join(f"({a}, {b})" for a, b in p_.shifts), f"{p_.past} h", f"{p_.now} h", f"{p_.total:.0f} h"]
            for p_ in F.personas]
    return join(
        chapter("ch6", 6, "Data layer: cities, tables, requests, fleets",
                "Har city ek *bundle* folder hai. Research code ko sirf yeh chahiye: distance aur travel-time "
                "tables, requests, aur drivers ke schedules."),
        h2("ch6-bundle", "City bundle mein kya hota hai"),
        table(["File", "Andar kya hai"], [
            ["`meta.json`", "naam, real/synthetic, pipeline (`research` sirf NYC), currency, timezone, epoch, "
             "train/test weeks, zones ki sankhya, map center/bbox, `fare_per_km`, tariff, config overrides "
             "(jaise `utility.max_pickup_km`), fleet info, stats, limitations"],
            ["`tables.npz`", "`dist` (K×K road km), `intra` (zone ke andar ki trip), `tau`/`tau_bar`/`c`/`level`/"
             "`n_obs` (K×K×48), `city_speed`, `city_mult` (48); **world** versions aur `_train` (dispatcher) versions"],
            ["`trips.parquet`", "standard trip log: `pickup_ts, o, d, km, dur_min, fare, hour, date, is_weekend` "
             "(NYC ke liye nahi: woh research cache se seedha scenario banata hai)"],
            ["`demand.npz`", "`od` (K×K×hours) aur `org` counts: personas ke ghar, popular destinations, "
             "seasonal-naive forecast"],
            ["`fleet.npz/json`", "har driver: group, home node, `online_train`/`online_test` (n × 2016 slots), "
             "target hours, archetype, naam (NYC mein nahi: research driver model)"],
            ["`nodes.csv`, `zones.geojson`, `places.json`", "zone centres aur naam, polygons, named places "
             "(stations, malls, airport) jinse search aur stories chalti hain"],
        ], align="ll", widths=["24%", "76%"]),
        h2("ch6-cities", "Teen cities"),
        table(["City", "Kind", "Source", "Zones", "Drivers", "Train → test week", "Timezone"], rows,
              align="lllrlll", cls="compact", widths=["10%", "8%", "27%", "6%", "20%", "18%", "11%"]),
        ul([
            "**New York**: thesis ka hi data (TLC yellow taxi, March 2016). Taxi data mein driver id nahi, "
            "isliye drivers research driver model se simulate hote hain. App ka NYC week bilkul thesis ka "
            "scenario hai (`pipeline = research`).",
            "**Chicago**: City of Chicago Taxi Trips (March 2019). Har Taxi ID = ek driver; shifts trips se "
            "nikali gayi: 3 ghante se lamba break = nayi shift; shift pehli pickup se 10 min pehle shuru, "
            "aakhri drop-off pe khatam; 14 h se lambi shift sabse lambe break pe todi. 3,925 taxis "
            "(dono weeks mein ≥ 2 h) mein se 200 sample, group mix same rakh ke. Locations sirf community "
            "area tak pata hain.",
            "**Bengaluru**: **synthetic**. India ka koi public trip-level ride-hailing data nahi hai. 48 asli "
            "neighbourhoods, par trips (gravity model, rush hours, airport runs), traffic (7 hotspots: Silk "
            "Board, Marathahalli, KR Puram, Hebbal, Bellandur, Electronic City, Whitefield) aur drivers "
            "generate kiye gaye. Isse sirf *rules kaise behave karte hain* dikhta hai, Bengaluru ke baare "
            "mein evidence nahi.",
        ]),
        h3("Tariff aur value rate"),
        table(["City", "Value rate f (per km)", "Base", "Per km", "Per min", "Min fare", "Driver share",
               "Max pickup"], tariffs, align="lrrrrrrr", cls="compact"),
        p("`f` (`fare_per_km`) trips ka median fare per km hai; yeh **value** (rules ka score) ke liye hai. "
          "Tariff (base + per km + per min, min fare) se rider ka **fare** banta hai, aur driver ko fare ka "
          "share (**pay**) milta hai. Value aur pay alag numbers hain (Chapter 7.1)."),
        h2("ch6-tt", "Travel-time tables: τ, τ̄ aur c"),
        formula("""
p = 24 · weekend + hour,   p ∈ {0, …, 47}            ‖ 48 time profiles (weekend = 0 or 1)
τ_p(a, b)   = median trip minutes a → b in profile p   ‖ time-dependent travel time (world: all trips)
τ̄(a, b)     = period-level travel time                ‖ the paper's flattened value
c_p(a, b) = τ_p(a, b) / τ̄(a, b),  clip [0.5, 3.0]     ‖ congestion multiplier
""", title="Definitions"),
        ul([
            "**Level L0**: (a, b, p) ke ≥ 30 trips hon toh seedha median. **L1**: pair ka τ̄ × citywide "
            "multiplier of that hour. **L2**: distance ÷ citywide speed. L1/L2 mein c = citywide multiplier, "
            "yaani kam data wala cell \"us ghante ka average jam\" maanta hai, \"koi jam nahi\" nahi.",
            "Distance `dist` (K×K): jin pairs ke kam se kam 5 trips hain unke liye observed trips ka median "
            "km; baaki ke liye rotated-L1 fallback (city ka street-grid angle: NYC 29°, baaki 0°), scale "
            "least squares se fit. Zone ke andar ki trip ke liye `intra` (median), zero nahi.",
        ]),
        table(["City", "Sample rate", "Test-week requests", "Offered load", "Slowest weekday hour",
               "Fastest weekday hour", "c at 18:00 (world / dispatcher)", "Cells at L0"], sampling,
              align="lrrrllrr", cls="compact"),
        h2("ch6-leak", "World tables vs dispatcher tables (leakage se bachao)"),
        two(formula("""
U_world    ← tables from all trips                ‖ jo sach mein hota hai
U_dispatch ← tables from trips before test week   ‖ jo dispatcher jaan sakta hai
""", title="Do utility models"),
            box("example", _leak_text(F), title="Toy example")),
        p("Rule hamesha **dispatcher** ki utility pe decide karta hai (`ctx.utility = U_dispatch`), par "
          "driver ke `cum_utility` mein aur occupancy mein **world** ki value jaati hai. Agar dispatcher ko "
          "test week ka traffic pata hota, result kisi bhi real system se behtar dikhte (future dekh ke)."),
        h2("ch6-requests", "Requests: thinning aur offered load"),
        formula("""
keep a fraction  rate  of the trips in every (date, hour) stratum  ‖ stratified sampling: din aur ghante ka shape bacha rahe
Load = Σ_r occ(r) / Σ_v (online slots of v)  ≈  0.60              ‖ target offered load
rate₀ = 0.60 × (online slots) / (mean occ slots) / (available trips)  ‖ pehla andaaza
rate ← rate × 0.60 / (measured load)   (up to 3 times, until within 2%)  ‖ refine
""", title="Sample rate calibration (ltf/sim/requests.py)"),
        p("Paper ka 0.05 rate full-day pe 200 drivers ko itni demand deta ki har driver hamesha busy "
          "(ν ≈ 0.99) rehta aur Gap 2 ka metric bekaar ho jaata. Isliye rate ko is tarah solve kiya jaata "
          "hai ki fleet pe **~60% load** ho. Training, offline aur live, teeno mein city ka rate "
          "`omegas.json` mein pinned hai."),
        h2("ch6-fleet", "Fleets aur groups"),
        kv([
            ("Groups", f"**full-time** ≥ {F.cfg.driver.full_time_threshold_h:g} h/week (group 0), **part-time** "
             f"≤ {F.cfg.driver.part_time_threshold_h:g} h (group 1), beech wale **in-between** (group 2, sirf "
             f"Chicago aur Bengaluru). PT ÷ FT ratio sirf group 0 aur 1 se; within/between variance saare groups pe."),
            ("NYC driver model", f"{F.cfg.driver.n_drivers} drivers, ~{pct(F.cfg.driver.full_time_share, 0)} "
             f"full-time ({F.cfg.driver.full_time_hours[0]}-{F.cfg.driver.full_time_hours[1]} h), part-time "
             f"{F.cfg.driver.part_time_hours[0]}-{F.cfg.driver.part_time_hours[1]} h; shifts "
             f"{F.cfg.driver.min_shift_hours:g}-{F.cfg.driver.max_shift_hours:g} h; har driver ka archetype "
             "(morning/day/evening/night) poore hafte fixed; ghar demand-weighted (25% uniform)."),
            ("Hours", "`H_v` = online ghante, idle samet. Driver online hai toh platform ki ghadi chal rahi hai."),
        ]),
        h2("ch6-personas", "Ramesh, Suresh aur Mohan (demo personas)"),
        p("Har live session mein teen extra drivers fleet ke aakhir mein jodte hain (ids "
          f"{F.city['nyc'].meta['fleet']['n_drivers']}, {F.city['nyc'].meta['fleet']['n_drivers'] + 1}, "
          f"{F.city['nyc'].meta['fleet']['n_drivers'] + 2}). Unki shifts session start (0) ke relative ghanton "
          "mein likhi hain: minus = is hafte pehle. Teeno *abhi* ek nayi shift shuru karte hain, ghar pe, "
          "ek doosre ke paas, taaki ek hi ride ke liye compete kar sakein."),
        table(["Persona", "Group", "Ghar", "Shifts (hours vs start)", "Pehle", "Abhi", "Hafta"], pers,
              align="llllrrr", cls="compact", widths=["9%", "9%", "26%", "34%", "7%", "7%", "8%"]),
        figure(D.persona_gantt(F.personas), "Shifts: halka rang = pichhle din (warm start mein replay), "
                                            "gaadha = live session. Hari line = session start."),
        p("Ghar chunne ka rule (`persona_homes`): Ramesh = sabse zyada pickups wala zone; Suresh = Ramesh "
          f"se 0.8 × max pickup km ke andar agla sabse busy zone; Mohan = dono ki reach mein shaant zone. "
          f"Personas sirf live session mein hain; offline results (`experiments.py`) base fleet pe chalte hain."),
    )


def _td_text(F) -> str:
    s1, s2 = F.td["states"]
    return (f"Do states. **s1** = {s1['label']}: trip {s1['trip'].replace('->', '→')} se reward "
            f"{money(s1['reward'])}, {s1['k']} slots, phir driver **s2** = {s2['label']} pe pahunchta hai. s2 se "
            f"trip {s2['trip'].replace('->', '→')}: {money(s2['reward'])}, {s2['k']} slots; uske baad kuch "
            f"nahi seekha jaata (next value 0). Ek hi driver hai, toh har fairness penalty 0 aur reward = trip "
            f"ki value. Har episode mein asli MOMAQL update har state pe ek baar chalta hai "
            f"(α = {F.td['alpha']}, γ = {F.td['gamma']}).")


# ---------------------------------------------------------------------------
# Chapter 7
# ---------------------------------------------------------------------------
def ch7(F) -> str:
    c = F.toy_cand
    r, s, m = c["ramesh"], c["suresh"], c["mohan"]
    rq = F.toy["request"]
    fl = F.toy["fleet"]
    w = F.toy["weights"]
    cfg = F.cfg
    om_rows = [[cc.name, sig(cc.omegas["omega_total"]), sig(cc.omegas["omega_rate"]),
                sig(cc.omegas["omega_util"]), f"{cc.omegas['sample_rate']:.4f}"] for cc in F.cities]
    v_rows = []
    for cc in F.cities:
        mo = cc.models
        v_rows.append([cc.name, f"48 × {cc.n_nodes} × 25 = {48 * cc.n_nodes * 25:,}",
                       f"{mo['brp']['states_visited']:,}", f"{mo['kang']['states_visited']:,}",
                       f"{mo['ours']['states_visited']:,}",
                       f"{mo['brp']['seconds']:.0f} / {mo['kang']['seconds']:.0f} / {mo['ours']['seconds']:.0f} s"])
    td = F.td
    td_rows = [[str(it["episode"]), it["state"], f"{it['v_before']:.2f}", f"{it['reward']:.2f}",
                f"{it['discount']:.3f}", f"{it['v_next']:.2f}", f"{it['target']:.2f}",
                f"{it['v_after']:.2f}"] for it in td["iterations"]]
    return join(
        chapter("ch7", 7, "Research math: har formula simple bhasha mein",
                "Yeh chapter thesis ka dil hai. Har formula ke saath matlab, ek chhota example, aur code "
                "mein kahan hai."),
        h2("ch7-value", "7.1 Value (utility): ek trip kitni keemti hai"),
        formula("""
u = f · Geo(s, d) / c_p(s, d)  −  w · f · Geo(g, s) · c_p(g, s)   ‖ time-aware, money units (app)
u_paper = f · Geo(s, d)  −  f · Geo(g, s)                          ‖ paper (c = 1)
""", title="Formula (ltf/utility.py, UtilityModel.utility)"),
        ul([
            "`s` pickup, `d` drop-off, `g` driver ki abhi ki jagah, `f` = city ka value rate per km, `w` = 1.",
            "Pehla term: **paid trip** ki value, jam (c > 1) mein *kam* (divide).",
            "Doosra term: **khaali drive** (deadhead) ka cost, jam mein *zyada* (multiply).",
            "Value negative bhi ho sakti hai: chhoti trip, door ka pickup, bhaari jam.",
        ]),
        table(["Driver", "Pickup", "Trip value", "Khaali drive cost", "Value u", "Paper u", "Dispatcher ka u"],
              [[x["name"], f"{x['pickup_km']:.1f} km", money(x["trip_value"]), money(x["deadhead_cost"]),
                f"**{money(x['value'])}**", money(x["value_paper"]), money(x["value_dispatch"])]
               for x in (r, s, m)], align="lrrrrrr",
              caption=f"Toy: {rq['trip_km']:.0f} km × ₹{rq['fare_per_km']:.0f}/km = "
                      f"{money(rq['trip_value_paper'])}; jam c = {rq['congestion']:.1f} → "
                      f"{money(rq['trip_value'])}"),
        box("idea", [
            f"Mohan ke liye paper {money(m['value_paper'])} kehta hai, time-aware sirf {money(m['value'])}: "
            f"{m['pickup_km']:.1f} km ki khaali drive jam mein lagbhag poori trip kha jaati hai. Yahi Gap 1a hai.",
            "Thesis aur is guide mein driver ki \"kamai\" = uski trips ki values ka jod (trip ki value minus "
            "khaali drive ka cost, dono same rate per km pe). Yeh dispatch score hai, isliye kabhi negative bhi.",
        ]),
        box("warn", [
            "**Value ≠ pay.** Value (u) rules ka score hai aur fairness isi pe hoti hai (thesis ka measure). "
            "Pay = driver share × rider ka fare, jo Driver tab mein \"You earn\" dikhta hai aur hamesha positive "
            "hai. Results mein dono ke PT÷FT ratios alag columns hain.",
        ], title="Do alag numbers"),
        h2("ch7-occ", "7.2 Occupancy aur capacity"),
        formula("""
occ_min = τ_p(g, s) + τ_p(s, d)                       ‖ pickup tak + trip
occ_slots = max(1, ⌈occ_min / 5⌉)                     ‖ itne slots driver busy
feasible  ⇔  Geo(g, s) ≤ max pickup km                 ‖ NYC 5, Chicago 8, Bengaluru 7 km
""", title="N3"),
        p(f"Toy: Ramesh {r['pickup_min']:.1f} + {r['trip_min']:.1f} min → **{r['occupancy_slots']} slots**; "
          f"Suresh {s['pickup_min']:.1f} + {s['trip_min']:.1f} → **{s['occupancy_slots']}**; Mohan "
          f"{m['pickup_min']:.1f} + {m['trip_min']:.1f} → **{m['occupancy_slots']}**. Capacity = 1: ek driver ek "
          f"waqt mein ek hi trip (paper mein ek driver ek slot mein kitni bhi requests le sakta tha)."),
        h2("ch7-quantities", "7.3 Teen fairness quantities"),
        formula("""
o_v = Σ u over v's trips so far                        ‖ value earned (paper's quantity)
ρ_v = o_v / H_v,   H_v ≥ 2 h                          ‖ value per hour (Gap 1b)
ν_v = busy slots_v / online slots_v                    ‖ busy share, access to work (Gap 2)
ν_{adj,v} = ν_v / opportunity_v                        ‖ opportunity: same slots ka fleet busy fraction
""", title="N4, N7, N8"),
        box("warn", [
            "**Tracker kaunse ghante use karta hai?** Rules ke andar (greedy, MOMAQL) rate increment "
            "`u / H_v` hai jahan `H_v` = driver ke **is hafte ke scheduled** online ghante (shifts se pata). "
            "Hafte ke ant mein yeh asli per-hour value ban jaata hai. Beech mein, jis driver ke bahut ghante "
            "abhi baaki hain woh \"peeche\" dikhta hai aur use pehle trips milti hain, yaani value scheduled "
            "ghanton ke anupaat mein phailti hai. Metrics (Results, Control room) hamesha **ab tak** ke ghante "
            "use karte hain. Nash rule bhi ab tak ke ghante (kam se kam 30 min) use karta hai.",
        ], title="Ek subtle baat"),
        h2("ch7-var", "7.4 Variance aur law of total variance"),
        formula("""
Var(x) = (1/n) Σ_v (x_v − x̄)²                                   ‖ sab barabar ⇒ 0
Var(ρ) = Σ_g w_g · Var(ρ | g)  +  Σ_g w_g · (mean(ρ | g) − mean(ρ))²  ‖ within + between, w_g = n_g / n
""", title="N5 (an identity, not a choice)"),
        two(table(["", "ρ values"], [["Full-time", "100, 110"], ["Part-time", "390, 410"]], align="lr"),
            ul(["mean = 252.5",
                "within = 0.5 × 25 + 0.5 × 100 = **62.5**",
                "between = 0.5 × (105 − 252.5)² + 0.5 × (400 − 252.5)² = **21,756.25**",
                "total = 21,818.75 = within + between ✓ (99.7% gap groups ke beech)"]),
            ratio="0.8fr 1.2fr"),
        p(f"Toy fleet: Var(per hour) = {num(fl['rate_var'], 1)} = within {num(fl['rate_within'], 1)} + "
          f"between {num(fl['rate_between'], 1)}. Between part bada hai kyunki full-timers "
          f"({money(fl['rate_ft'], '₹', 0)}/h) aur part-timers ({money(fl['rate_pt'], '₹', 0)}/h) ke averages "
          f"door hain. Paper ka `Var(o)` yeh farq dikha hi nahi sakta. Chicago/Bengaluru mein teen groups "
          f"(in-between bhi) within/between mein gine jaate hain."),
        h2("ch7-delta", "7.5 Ek trip se variance kitna badlega: O(1) formula"),
        formula("""
S = Σ_v x_v,   Q = Σ_v x_v²,   Var = Q/n − (S/n)²                      ‖ sufficient statistics
x_j → x_j + dx:   S′ = S + dx,   Q′ = Q + 2x_j·dx + dx²
ΔVar_total = (2x_j·dx + dx²)/n − (2S·dx + dx²)/n²                       ‖ N11a, exact
ΔVar_within = (n_g/n)·[(Q_g + 2x_j·dx + dx²)/n_g − ((S_g + dx)/n_g)² − (Q_g/n_g − (S_g/n_g)²)]  ‖ N11b
ΔVar_between = ΔVar_total − ΔVar_within                                ‖ N11c
ΔVar_total ≈ 2·dx·(x_j − x̄)/n                                          ‖ first-order intuition
""", title="VarianceTracker (ltf/methods/base.py)"),
        box("idea", [
            "Aakhri line yaad rakho: driver average se **neeche** hai (x_j < x̄) toh use trip dene se variance "
            "**ghatta** hai, ΔVar negative, toh *penalty negative = bonus*. Average se upar driver ko trip dene "
            "pe penalty positive. Isi se fair rules peeche wale drivers ki taraf jhukte hain.",
            "O(1) isliye ki har candidate jodi ke liye poore fleet pe dobara variance nahi nikalna padta; "
            "S, Q (aur har group ke S_g, Q_g) rakhe jaate hain. Thesis ne 2,000 random cases pe brute force "
            "se milaya: max error 7.1×10⁻¹⁵.",
        ]),
        h2("ch7-score", "7.6 Ek jodi ka score (objective ka marginal form)"),
        formula("""
paper / old rule:  pen = λ · ω · ΔVar(o),  dx = u                                   ‖ λ = 1
FairFare pay:      pen_pay = ω_ρ · (λ_w · ΔVar_within(ρ) + λ_b · ΔVar_between(ρ)),  dx = u / H_v
FairFare access:   pen_acc = λ_ν · ω_ν · ΔVar(ν),  dν = occ / (online slots of v)
score = u − pen_pay − pen_acc  [ + γ^k · V(s′) − V(s) for learned rules ]
""", title="N9 per pair"),
        p(f"Thesis weights: λ = {cfg.fairness.lambda_fair:g}, λ_w = {cfg.fairness.lambda_within:g}, "
          f"λ_b = {cfg.fairness.lambda_between:g}, λ_ν = {cfg.fairness.lambda_util:g} (coordinate sweep se "
          f"chune: λ_b 0.25 → 32, λ_ν 0.05 → 2.0). λ_b itna bada isliye ki ω_ρ poore rate variance pe "
          f"calibrate hai aur between uska chhota hissa hai; between ko hilane ke liye weight bada chahiye. "
          f"Paper ka objective special case hai: target totals, λ_b = λ_ν = 0."),
        h2("ch7-omega", "7.7 ω calibration: fairness ko value ke scale pe laana"),
        formula("""
ΔVar per assignment ≈ 2 · mean|x| · dx / n                ‖ first-order size of one trip's effect
ω_x = mean|u| / (2 · mean|x| · dx / n)                     ‖ so a typical penalty ≈ a typical value
ω_total: x = o,  dx = mean|u|
ω_rate:  x = o/H,  dx = mean|u| / mean H
ω_util:  x = busy/online,  dx = mean occ / mean online
""", title="N10 (calibrate_omegas, efficiency-only warm-up week)"),
        table(["City", "ω_total", "ω_rate", "ω_util", "Pinned sample rate"], om_rows, align="lrrrr",
              caption="data/models/<city>/omegas.json, calibrated on the training week"),
        p(f"Toy fleet: ω_total = {w['omega_total']:.5f}, ω_rate = {w['omega_rate']:.3f}, ω_util = "
          f"{num(w['omega_util'], 0)}. Itna farq isliye ki teeno quantities ke units alag hain (rupaye², "
          f"(rupaye/ghanta)², fraction²). Paper ka fixed ω = 0.6 kisi doosre fleet/horizon/unit pe kaam nahi "
          f"karta. Thesis mein bina calibration utilisation penalty ~0.009 vs trip utility ~2.4 tha (~270× "
          f"chhota), toh Gap 2 term ka koi asar hi nahi tha."),
        h2("ch7-momaql", "7.8 MOMAQL: learned value table (BRP, Kang, FairFare)"),
        formula("""
state s = (p, g, b):  p ∈ 0..47 time profile,  g zone,  b ∈ 0..24 fairness bucket      ‖ V has 48 × K × 25 cells
b = 5 · b_rate + b_busy,   b_x = digitize(z_x, [−1, −0.33, 0.33, 1])    ‖ z = driver ka z-score: kitna peeche/aage
score = r + γ^{max(occ,1)} · V[p′, d, b] − V[p, g, b],    r = u − penalties             ‖ N12 advantage form
p′ = 24 · ⌊p/24⌋ + (p + max(1, ⌊occ · 5/60⌋)) mod 24                                   ‖ trip ke baad ka ghanta
V[s] ← V[s] + α · (r + γ^k · V[s′] − V[s]),   α = 0.1,  γ = 0.9                         ‖ TD learning
""", title="ltf/methods/momaql.py"),
        ul([
            "**State mein fairness bucket kyun?** Policy jo dekh nahi sakti use optimise nahi kar sakti. Paper "
            "ka state sirf location tha, toh fairness *naapi* ja sakti thi par seekhi nahi ja sakti thi.",
            "**γ^occ kyun?** Lambi trip driver ka zyada waqt khaati hai, toh uske baad ki value zyada discount "
            "hoti hai. Paper ke timeless reward mein yeh possible nahi.",
            "**Assign loop**: saari free jodiyon ka score, sabse bada uthao, trackers update, phir se; score ≤ 0 "
            "pe ruk jao (paper ka *no-action*).",
            f"**Training**: {cfg.rl.episodes} episodes; ε {cfg.rl.epsilon_start} se {cfg.rl.epsilon_end} tak "
            f"pehle {cfg.rl.epsilon_decay_episodes} episodes mein linearly (random jodi = exploration).",
            "**Prediction (lookahead)**: Kang aur FairFare training week **aur** ek forecast week pe seekhte "
            "hain; BRP sirf training week pe. Code same hai, farq sirf training data ka. App mein forecast "
            "seasonal-naive hai (pichhle hafte ka same ghanta), thesis mein MLP.",
        ]),
        table(["City", "V size", "BRP states visited", "Kang", "FairFare", "Training time (brp/kang/ours)"],
              v_rows, align="lrrrrr", caption="data/models/<city>/<rule>.json"),
        h3("TD learning ka chhota demo (Learn page)"),
        p(_td_text(F)),
        table(["Episode", "State", "V before", "Reward r", "γ^k", "V(s′)", "Target", "V after"], td_rows,
              align="rlrrrrrr", cls="compact"),
        p(f"Fixed point: s1 = {td['fixed_point']['s1']:.2f}, s2 = {td['fixed_point']['s2']:.2f}. s1 ki value = "
          f"apni trip + discounted (γ⁶) s2 ki value. Yahi \"future value\" hai jo learned rules score mein "
          f"jodte hain."),
        h2("ch7-env", "7.9 Simulator loop (offline): Environment.run"),
        code("""for t in slots of the week:                      # 2,016 five-minute slots
    online = drivers online in slot t
    fresh shift? driver starts at home node
    requests = requests that arrive in slot t       # they live ONE slot offline
    if any driver online: servable += len(requests)
    avail = online drivers with busy_until <= t
    ctx = SlotContext(utility U[m,k], occupancy, feasible, cum_utility, busy, ...)
    pairs = policy.assign(ctx)                      # the rule decides
    for (i, j) in pairs:                            # capacity: one trip per driver
        if driver j taken or not feasible: skip
        cum_utility[j] += U_world[i, j]             # value credited at assignment
        busy[j] += occ; busy_until[j] = t + occ; node[j] = dropoff
service_rate = assigned / servable""", title="ltf/sim/env.py (and engine/replay.py, line by line)"),
        box("warn", [
            "Offline simulator mein unassigned request agle slot mein **nahi** jaati, khatam ho jaati hai. Isliye "
            "\"served %\" = apne 5-minute slot mein match hui requests. Live app mein ride 15 minute tak wait "
            "karti hai, isliye Control room ka service rate (served ÷ (served + expired)) bilkul alag cheez hai.",
        ]),
        h2("ch7-metrics", "7.10 Metrics: Results page ke columns"),
        table(["Metric", "Formula", "Matlab"], [
            ["Total value", "`Σ_v o_v`", "efficiency (paper Eq. 1), money units"],
            ["Value/h PT ÷ FT", "`mean ρ(PT) / mean ρ(FT)`", "1.00 = barabar; H ≥ 2 h wale drivers"],
            ["Between-group var", "`Σ_g w_g (mean ρ|g − mean ρ)²`", "groups ke averages kitne door"],
            ["Value/h var", "`Var(ρ)`", "poora per-hour spread"],
            ["Gini (rate)", "`Σ(2i−n−1)x_(i) / (n Σx)`", "0 = barabar, 1 = sab ek ke paas"],
            ["Busy var", "`Var(ν)`", "access fairness (Gap 2)"],
            ["Busy var (adj.)", "`Var(ν_adj)`", "schedule ka asar hata ke"],
            ["Idle drivers", "drivers with 0 trips", "jinhe kuch nahi mila"],
            ["Served %", "`assigned / servable`", "apne slot mein match hui requests"],
            ["Pay/h PT ÷ FT", "same ratio on pay (share × fare)", "take-home pay ka gap"],
        ], align="lll", cls="compact", widths=["20%", "36%", "44%"]),
    )


def render(F) -> str:
    return join(ch6(F), ch7(F))
