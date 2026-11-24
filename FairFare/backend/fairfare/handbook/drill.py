"""Part 6 (question drill) and Part 7 (glossary). Numbers come from the sources."""
from __future__ import annotations

from ..algorithms.new_policies import RIDER_BETA as NP_BETA
from ..algorithms.new_policies import RIDER_KAPPA as NP_KAPPA
from .model import (Doc, fmt_metric, g, hrs, join_and, km, money, pct, pct_sig, per_hour,
                    short_name, sig)


def _city_list(S, fn) -> str:
    return join_and([f"{fn(S.cities[c])} in {S.cities[c].name}" for c in S.city_order])


def questions(S, E: dict) -> list[tuple[str, str]]:
    L, w, cfg = S.learn, S.world, S.cfg
    sit = L["situation"]
    fl = sit["fleet"]
    key = E["key"]
    ram, sur, moh = key["ramesh"], key["suresh"], key["mohan"]
    wt = sit["weights"]
    f, rl = cfg.fairness, cfg.rl
    ch = {a["id"]: a for a in L["algorithms"]}
    ours_rows = {r["driver_id"]: r for st in ch["ours"]["steps"] for r in st["rows"]
                 if "score" in r}
    o_ram, o_sur, o_moh = ours_rows[ram["id"]], ours_rows[sur["id"]], ours_rows[moh["id"]]
    D, M, U, T = E["delta"], E["matching"], E["utility"], E["td"]
    name = lambda a: S.algo(a)["name"]  # noqa: E731
    cities = [S.cities[c] for c in S.city_order]
    nyc = cities[0]
    m_ours = nyc.models.get("ours", {})
    slot = cfg.time.slot_minutes
    occs = sorted({c["occupancy_slots"] for c in sit["candidates"]})

    by: dict = {}
    for a in L["algorithms"]:
        by.setdefault(a["choice_name"], []).append(short_name(a["name"]))
    groups = sorted(by.items(), key=lambda kv: -len(kv[1]))
    who = " ".join(f"{k} under {len(v)} {'rule' if len(v) == 1 else 'rules'}: {'; '.join(v)}."
                   for k, v in groups)
    nobody = [c["name"] for c in sit["candidates"] if c["name"] not in by]

    def ratio(c, a):
        return fmt_metric("rate_ratio", c.value(a, "rate_ratio"), c.cur)

    def btw(c, a):
        return fmt_metric("rate_between", c.value(a, "rate_between"), c.cur)

    qa = [
        ("What does a dispatch rule decide?",
         f"Which waiting requests go to which free drivers, every {slot} minutes. Each pair has "
         f"a value u (what the ride pays minus the empty drive to the pickup). A rule picks "
         f"pairs, at most one per request and one per driver, and may leave a request "
         f"unmatched."),
        ("What is the base paper's idea of fairness?",
         "Equal weekly totals: a small variance of what drivers earned over the week. It is "
         "combined with value as value - lambda x omega x change in Var(totals). Hours online "
         "never appear."),
        ("Why are equal weekly totals not fair?",
         f"Drivers sell time. {money(ram['earned_week'])} in {hrs(ram['hours_week'])} is "
         f"{per_hour(ram['rate'])}; the same {money(ram['earned_week'])} in "
         f"{hrs(sur['hours_week'])} would be {per_hour(ram['earned_week'] / sur['hours_week'])}. "
         f"Var(totals) = 0 calls that perfectly fair. When hours differ, equal totals force "
         f"unequal pay per hour."),
        ("What is Gap 1a?",
         f"The paper's value ignores traffic. The time-aware value divides the ride part by the "
         f"congestion multiplier c and multiplies the empty drive by c. In the example c = "
         f"{U['c']:.1f} and {ram['name']}'s value falls from {money(ram['value_paper'])} to "
         f"{money(ram['value'])}. With c = 1 it is exactly the paper's value."),
        ("What is Gap 1b?",
         "Fairness on pay per hour, rho = o / H, instead of weekly totals, with its variance "
         "split into a within-group and a between-group part that get separate weights."),
        ("What is Gap 2?",
         f"A fair share of work. Busy share nu = busy slots / online slots, and FairFare "
         f"penalises the variance of nu. {moh['name']} was busy {pct(moh['busy_share'])} of "
         f"{hrs(moh['hours_week'])}; the access term gives him a bonus of "
         f"{money(-o_moh['access_penalty'])} in the example."),
        ("Why split the variance into within and between?",
         f"The law of total variance makes the split exact: Var = within + between. The "
         f"between part is the full-time vs part-time gap that Gap 1b is about, so it gets its "
         f"own weight (lambda_b = {g(f.lambda_between)}, lambda_w = {g(f.lambda_within)}). In "
         f"the toy fleet {pct(fl['rate_between'] / fl['rate_var'])} of the pay-per-hour "
         f"variance is between the groups."),
        ("Why is lambda_b so much larger than lambda_w?",
         f"omega_rate is calibrated on the whole pay-per-hour variance, and the between-group "
         f"part is only a share of it. In the test-week results of {name('greedy_eff')} (the "
         f"efficiency-only rule the calibration runs on the training week) the between-group "
         f"part is "
         + _city_list(S, lambda c: pct_sig(c.value("greedy_eff", "rate_between")
                                           / c.value("greedy_eff", "rate_var")))
         + f". So the between term needs a larger weight to matter; lambda_b = "
           f"{g(f.lambda_between)} is the operating point the thesis chose (ltf.config)."),
        ("What is omega and how is it set?",
         "A scale factor that puts a variance (squared money) on the money scale, so that a "
         "typical trip's penalty is about a typical trip's value. FairFare measures it from an "
         "efficiency-only warm-up on the training week: omega = mean|u| / (2 x mean|x| x dx / "
         "n)."),
        (f"Why not the paper's fixed omega = {g(E['omega']['paper'])}?",
         f"A variance grows with the fleet size, the length of the week and the money unit, "
         f"so one fixed number does not carry over. The calibrated omega_total is "
         + _city_list(S, lambda c: sig(c.omegas["omega_total"]) if c.omegas else "n/a")
         + "."),
        ("How is the change in variance computed so quickly?",
         "From running sums S = sum of x and Q = sum of x^2: dVar = (2 x_j dx + dx^2) / n - "
         "(2 S dx + dx^2) / n^2. That is constant time per candidate pair, instead of a pass "
         "over all n drivers."),
        ("What is the MOMAQL state, and how big is the table?",
         f"(time profile, zone, deficit bucket): {T['profiles']} profiles x zones x "
         f"{T['buckets']} buckets. In {nyc.name} that is {m_ours.get('states_total', 0):,} "
         f"values; training visited {m_ours.get('states_visited', 0):,} of them "
         f"({pct(m_ours.get('states_visited', 0) / max(m_ours.get('states_total', 1), 1))})."),
        ("Write the TD update.",
         f"V(s) <- V(s) + alpha x (r + gamma^k x V(s') - V(s)), with alpha = {g(rl.alpha)}, "
         f"gamma = {g(rl.gamma)}, r = value minus penalties, and k the slots the trip takes."),
        ("Why gamma^k and not gamma?",
         f"A trip that keeps the driver busy for k slots delays everything after it. A "
         f"{occs[-1]}-slot trip keeps gamma^{occs[-1]} = {rl.gamma ** occs[-1]:.3f} of the next "
         f"state's value; a 1-slot trip keeps {g(rl.gamma)}."),
        (f"What is the difference between {short_name(name('brp'))} and Kang et al.?",
         "Same score, same fairness on weekly totals. Kang et al. also train on a forecast "
         "week, so the table anticipates demand; Balance Ride-Pooling trains on the training "
         "week only."),
        ("Which forecast does FairFare use?",
         "A seasonal-naive forecast: the demand at the same hour one week earlier. The thesis "
         "used a learned MLP forecaster, so the forecast part is simpler here."),
        ("What is the difference between greedy and optimal (Hungarian) matching?",
         f"Greedy takes the best single pair, then the best of what is left. The Hungarian "
         f"method maximises the total of the whole batch. In the 3 x 3 example greedy gets "
         f"{money(M['greedy_total'])} and the Hungarian method {money(M['scipy_total'])}. With "
         f"one request they agree. "
         + join_and([short_name(name(a)) for a in ("reassign", "laf", "ours_riders",
                                                    "ours_hungarian")])
         + " match each batch optimally; the rest pick greedily or request by request."),
        (f"Why is there a '{name('ours_hungarian')}'?",
         "FairFare picks pairs greedily inside a batch. Solving one optimal matching on "
         "FairFare's scores finds the best total score for the batch. The scores are fixed at "
         "the start of the batch, so it does not see two trips to the same group adding up."),
        ("Who gets the ride in the worked example?",
         who + (f" No rule sends {join_and(nobody)}." if nobody else "")),
        ("Why does the old rule send Suresh?" if ch["kang"]["choice_name"] == sur["name"] else
         f"Why does the old rule send {ch['kang']['choice_name']}?",
         ch["kang"]["verdict"]),
        (f"Why does FairFare send {ch['ours']['choice_name']}?",
         f"Pay per hour: part-timers already average {per_hour(fl['rate_pt'])} against "
         f"full-timers' {per_hour(fl['rate_ft'])}. The trip would raise {sur['name']}'s pay per "
         f"hour by {per_hour(sur['value'] / sur['hours_week'], decimals=2)} and widen that gap: "
         f"a pay penalty of {money(o_sur['pay_penalty'])}. For {ram['name']} it narrows the gap:"
         f" {('a bonus of ' + money(-o_ram['pay_penalty'])) if o_ram['pay_penalty'] < 0 else ('a penalty of ' + money(o_ram['pay_penalty']))}. "
         f"Scores: {ram['name']} {money(o_ram['score'])}, {moh['name']} {money(o_moh['score'])}, "
         f"{sur['name']} {money(o_sur['score'])}."),
        (f"Why not {moh['name']}, who is the most idle?",
         f"His value is only {money(moh['value'])}: he is {km(moh['pickup_km'])} away in heavy "
         f"traffic, so the empty drive eats the fare. FairFare's access term gives him a bonus "
         f"of {money(-o_moh['access_penalty'])}, which makes his score {money(o_moh['score'])}, "
         f"but {ram['name']}'s score is higher ({money(o_ram['score'])}), mostly from his pay "
         f"term ({money(-o_ram['pay_penalty'])} in his favour)."),
        ("What does 'leak-free' mean?",
         f"The dispatcher decides with travel tables built only from trips before the test "
         f"week; what really happens comes from tables built from every trip. A dispatcher that "
         f"saw test-week traffic would know the future. In the toy the dispatcher thinks "
         f"{ram['name']}'s trip is worth {money(ram['value_dispatch'])}; he really earns "
         f"{money(ram['value'])}."),
        ("What do the offline results show?",
         " ".join(f"{c.name}: PT/FT ratio {ratio(c, 'kang')} under the old rule and "
                  f"{ratio(c, 'ours')} under FairFare; between-group variance {btw(c, 'kang')} "
                  f"vs {btw(c, 'ours')}." for c in cities)),
        ("What does fairness cost?",
         "FairFare's total value is "
         + join_and([pct(1 - c.value('ours', 'total_value') / c.value('kang', 'total_value'), 1)
                     for c in cities])
         + " below the old rule's ("
         + join_and([c.name for c in cities]) + "), and "
         + join_and([pct(1 - c.value('ours', 'total_value') / c.best('total_value'))
                     for c in cities])
         + " below the highest-value rule. Its service rate is "
         + join_and([fmt_metric('service_rate', c.value('ours', 'service_rate'), c.cur)
                     for c in cities]) + "."),
        ("Why are the learned rules' service rates lower?",
         f"They only make a pair when its score is positive. Penalties and the learned future "
         f"value can make every score for a request zero or less, and in the simulator an "
         f"unmatched request is lost. FairFare serves "
         f"{fmt_metric('service_rate', nyc.value('ours', 'service_rate'), nyc.cur)} of servable "
         f"requests in {nyc.name}, against "
         f"{fmt_metric('service_rate', nyc.value('nearest', 'service_rate'), nyc.cur)} for "
         f"{name('nearest')}, which never refuses a pair."),
    ]
    if "ours_riders" in ch and all("ours_riders" in c.rows for c in cities):
        rid = ch["ours_riders"]
        r_rows = [r for st in rid["steps"] for r in st["rows"] if "rider" in r and "score" in r]
        bonus = r_rows[0]["rider"] if r_rows else 0.0
        qa += [
            ("What is Gap 3?",
             "Riders were missing from the objective. Every rule's score counts drivers only, "
             "so a rider nobody serves costs nothing and a rule may leave riders waiting next "
             "to free drivers. FairFare + riders adds a rider term, U x beta x (1 + kappa x w), "
             "and never leaves a rider next to a free driver."),
            (f"Why does {name('ours_riders')} drop the learned future value?",
             "In the research lab the learned table was what made FairFare turn riders down: "
             "MOMAQL updates a value only when a driver gets a trip, never while a driver "
             "waits, so it overrates staying put and pushes many scores below zero. Without "
             "it, and with the rider term, the rule serves more riders and earns more."),
            ("What is the rider term, and what is U?",
             f"U x beta x (1 + kappa x w): beta = {g(NP_BETA)}, kappa = {g(NP_KAPPA)}, w = the "
             f"share of the 2-minute wait that has passed (0 in the offline replay, where a "
             f"request lives one slot). U is the value of a typical trip: the mean positive "
             f"value of FairFare's trips on the city's training week, so the test week is never "
             f"used. In the worked example U x beta = {money(bonus)}."),
            ("How can a rule never refuse a rider and still be optimal?",
             "Every feasible pair keeps a positive weight: its score if that is above a tiny "
             "floor (10^-6 x U), else a weight below the floor that is larger for a less "
             "negative score. In an optimal matching with positive weights a rider and a "
             "driver of a feasible pair are never both unmatched (adding the pair would raise "
             "the total), and the floor is so small that such pairs only fill drivers nothing "
             "better wants."),
            (f"What did {name('ours_riders')} do in the offline weeks?",
             " ".join(f"{c.name}: service rate "
                      f"{fmt_metric('service_rate', c.value('ours_riders', 'service_rate'), c.cur)}"
                      f" against "
                      f"{fmt_metric('service_rate', c.value('ours', 'service_rate'), c.cur)} for "
                      f"FairFare, total value "
                      f"{pct(c.value('ours_riders', 'total_value') / c.value('ours', 'total_value') - 1, 1)}"
                      f" higher, PT/FT ratio {ratio(c, 'ours_riders')} (FairFare "
                      f"{ratio(c, 'ours')})." for c in cities)),
        ]
    ref_city = next((c for c in cities if c.summary.get("research_reference")), None)
    if ref_city is not None:
        rr = ref_city.summary["research_reference"]["rows"]
        kang = next((r for r in rr if r["method"].startswith("Kang")), None)
        ours = next((r for r in rr if r["method"].startswith("Ours")), None)
        if kang and ours:
            qa.append((
                "How do FairFare's numbers compare with the thesis?",
                f"The thesis (research protocol, distance units, {ref_city.name}) reports a PT/FT "
                f"ratio of {ours['rate_group_ratio']:.3f} for its method against "
                f"{kang['rate_group_ratio']:.3f} for Kang et al., at "
                f"{pct(1 - ours['total_utility'] / kang['total_utility'], 2)} lower total utility. "
                f"FairFare's runs use money, the leak-free protocol and a seasonal-naive forecast; "
                f"the ratio pattern is the same ({ratio(ref_city, 'ours')} vs "
                f"{ratio(ref_city, 'kang')}), but the value cost is larger "
                f"({pct(1 - ref_city.value('ours', 'total_value') / ref_city.value('kang', 'total_value'), 1)})."))
    synth = [c for c in cities if c.meta.get("kind") == "synthetic"]
    for c in synth:
        qa.append((f"Is {c.name} real data?",
                   f"No. {c.meta.get('description', '')} Use it to see how the rules behave, "
                   f"not as evidence about {c.name}."))
    for c in cities:
        lim = c.meta.get("limitations", [])
        if c.meta.get("kind") != "synthetic" and c.meta.get("pipeline") != "research" and lim:
            qa.append((f"What is the main weakness of the {c.name} drivers?", lim[0]))
    qa.append(("Why are drivers with few hours left out of the pay-per-hour statistics?",
               f"One lucky trip in a very short session would give a huge pay per hour and "
               f"dominate the variance. Drivers need at least "
               f"{g(cfg.fairness.min_hours_for_rate)} hours online "
               f"(fairness.min_hours_for_rate)."))
    qa.append(("What does the value of a trip mean in each city?",
               "Money: " + _city_list(S, lambda c: money(float(c.meta["fare_per_km"]), c.cur, 2)
                                      + " per loaded km")
               + ", adjusted for traffic, minus the same rate for the empty kilometres. The "
                 "thesis used distance (km) instead."))
    return qa


def write_drill(doc: Doc, S, E: dict) -> list[tuple[str, str]]:
    qa = questions(S, E)
    doc.h1("6. Question drill", "drill")
    doc.p(f"{len(qa)} questions a professor is likely to ask, with short answers. Cover the "
          f"answer, say yours out loud, then check.")
    for i, (q, a) in enumerate(qa, 1):
        doc.qa(f"Q{i}. {q}", a)
    return qa


def glossary(S, E: dict) -> list[tuple[str, str]]:
    cfg = S.cfg
    f, rl = cfg.fairness, cfg.rl
    slot = cfg.time.slot_minutes
    T = E["td"]
    terms = [
        ("Access penalty", "FairFare's Gap 2 term: lambda_nu x omega_util x the change in the "
                           f"variance of busy shares (lambda_nu = {g(f.lambda_util)})."),
        ("alpha", f"The TD learning rate: how far one update moves a value ({g(rl.alpha)})."),
        ("Batch, slot", f"The requests and free drivers of one {slot}-minute decision step."),
        ("Between-group variance", "The part of a variance that comes from group averages "
                                   "differing: sum of w_g x (group mean - overall mean)^2."),
        ("Busy share (nu)", "Busy slots / online slots: the share of online time spent on "
                            "trips, empty drives included."),
        ("Congestion multiplier (c)", "Travel time at this hour / average travel time for "
                                      "the same pair of zones. Above 1 means traffic."),
        ("Deadhead, empty drive", "Driving with no rider, from the driver's position to the "
                                  "pickup."),
        ("Deficit bucket", f"Part of the MOMAQL state: how far behind or ahead of the fleet a "
                           f"driver is, on pay and on busy share ({T['buckets']} buckets)."),
        ("Dispatcher tables, world tables", "Travel tables from trips before the test week "
                                            "(what the dispatcher may know) and from all trips "
                                            "(what really happens)."),
        ("Episode", "One pass of training over a week of requests."),
        ("Epsilon-greedy", f"During training, take a random pair with probability epsilon "
                           f"({g(rl.epsilon_start)} falling to {g(rl.epsilon_end)}), else the "
                           f"best one."),
        ("Feasible pair", f"A driver within the city's maximum pickup distance of the request "
                          f"({g(cfg.utility.max_pickup_km)} km by default)."),
        ("Full-time, part-time, in-between", f"At least {g(cfg.driver.full_time_threshold_h)} "
                                             f"hours a week; at most "
                                             f"{g(cfg.driver.part_time_threshold_h)}; anything "
                                             f"between."),
        ("gamma, gamma^k", f"The discount factor ({g(rl.gamma)}), raised to the number of slots "
                           f"k the trip takes."),
        ("Gini coefficient", "0 when everyone has the same pay per hour, near 1 when one "
                             "driver has it all."),
        ("Greedy matching", "Take the best single pair, remove its request and driver, "
                            "repeat."),
        ("Hungarian method (Kuhn-Munkres)", "Exact solver for the assignment problem: the "
                                            "matching with the largest total."),
        ("lambda, lambda_w, lambda_b, lambda_nu", f"Weights of the fairness terms: totals "
                                                  f"{g(f.lambda_fair)}, within "
                                                  f"{g(f.lambda_within)}, between "
                                                  f"{g(f.lambda_between)}, access "
                                                  f"{g(f.lambda_util)}."),
        ("Law of total variance", "Var = within-group part + between-group part, exactly."),
        ("Leak-free protocol", "The dispatcher never sees test-week traffic; results are "
                               "credited with the real (world) tables."),
        ("MOMAQL", "Multi-objective multi-agent Q-learning: the base paper's learned "
                   "dispatcher, a value table updated by TD learning."),
        ("Occupancy (k)", f"Slots a trip keeps the driver busy: ceil((pickup minutes + ride "
                          f"minutes) / {slot}), at least 1."),
        ("Offered load", "How busy the fleet would be if every request were served; the "
                         "request sample is sized for it."),
        ("omega, omega_rate, omega_util", "Scale factors that put each variance on the money "
                                          "scale, calibrated on a warm-up week."),
        ("Pay per hour (rho)", "Earned this week / hours online (o / H)."),
        ("Personas", "Ramesh, Suresh and Mohan, the three demo drivers of the live app and "
                     "the worked example."),
        ("No refusal", "A rider and a free driver who can reach each other are never both "
                       "left unmatched (FairFare + riders: every feasible pair keeps a "
                       "positive matching weight)."),
        ("Profile (p)", f"Weekday or weekend times hour of day: {T['profiles']} travel-time "
                        f"profiles."),
        ("Rider term", f"FairFare + riders' U x beta x (1 + kappa x w): what serving a rider "
                       f"adds to every pair of that rider (beta = {g(NP_BETA)}, kappa = "
                       f"{g(NP_KAPPA)}, w = share of the 2-minute wait passed)."),
        ("PT/FT ratio", "Part-timers' average pay per hour / full-timers'. 1.00 is equal."),
        ("Seasonal-naive forecast", "Predict each hour's demand as the same hour one week "
                                    "earlier."),
        ("Service rate", "Requests served / requests that arrived while some driver was "
                         "online."),
        ("TD learning, TD error", "Temporal-difference learning: move V(s) towards r + "
                                  "gamma^k x V(s'); the gap is the TD error."),
        ("Thinning, sample rate", "Keeping a random share of the real trips as requests so "
                                  "the fleet faces a realistic load."),
        ("Total value", "The sum of every driver's value over the week (the paper's "
                        "efficiency, Eq. 1)."),
        ("Utility, value (u)", "What a trip earns the driver minus the cost of the empty "
                               "drive; time-aware in FairFare."),
        ("Value table (V)", "V[profile, zone, bucket]: what it is worth for a driver to be "
                            "there at that time."),
        ("Variance", "The average squared distance from the mean; 0 when everyone is equal."),
        ("Weekly total (o)", "What a driver earned over the whole week."),
        ("Within-group variance", "The part of a variance from drivers differing inside "
                                  "their own group: sum of w_g x Var(x | g)."),
    ]
    return sorted(terms, key=lambda t: t[0].lower())


def write_glossary(doc: Doc, S, E: dict) -> list[tuple[str, str]]:
    terms = glossary(S, E)
    doc.h1("7. Glossary", "glossary")
    doc.table(["Term", "Meaning"], [[a, b] for a, b in terms], widths=[1.6, 4.4], align="ll",
              small=True)
    return terms
