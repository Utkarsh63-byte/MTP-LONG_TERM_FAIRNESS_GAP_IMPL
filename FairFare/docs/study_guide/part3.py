"""Chapters 8-9: the ten dispatch rules in depth, training and offline experiments."""
from __future__ import annotations

import diagrams as D
from facts import big, money, num, pct, sig
from markup import (Raw, box, chapter, code, figure, formula, h2, h3, h4, join, kv, ol, p, table,
                    tag, two, ul)

FAMILY = {"apps": "used by apps", "paper": "from papers", "yours": "the thesis", "new": "new extension"}
FAMILY_TAG = {"apps": "", "paper": "b", "yours": "g", "new": "o"}


def _rows(F, aid, step):
    return F.learn_alg[aid]["steps"][step]["rows"]


def _by_name(rows):
    return {r["name"]: r for r in rows}


def _results(F, aid) -> Raw:
    rows = []
    for c in F.cities:
        r = c.res[aid]
        rows.append([c.name, f"{r['rate_ratio']:.2f}", sig(r["rate_between"]),
                     pct(r["total_value"] / c.best_value), pct(r["service_rate"]),
                     f"{r['pay_ratio']:.2f}", sig(r["util_var"]), f"{int(r['idle'])}"])
    return table(["City", "Value/h PT÷FT", "Between var", "Value (% of best)", "Served", "Pay/h PT÷FT",
                  "Busy var", "Idle"], rows, align="lrrrrrrr", cls="compact",
                 caption="Offline test week (data/results/<city>/methods.csv)")


def _head(F, aid) -> Raw:
    a = F.algo[aid]
    tags = [tag(FAMILY[a["family"]], FAMILY_TAG[a["family"]])]
    for g in a["gaps"]:
        tags.append(tag(f"Gap {g}", "g"))
    if a["model"]:
        tags.append(tag(f"learned table: {a['model']}.npz"))
    return Raw(f'<p class="rule-head">{"".join(tags)}<span class="muted">registry id '
               f'<code>{aid}</code> · fair means: {a["fair_means"]} · matching: {a["matching"]}</span></p>')


def _score_table(rows, cols, chosen_bold=True) -> Raw:
    """cols: [(header, key, fmt)]."""
    hl = {i for i, r in enumerate(rows) if r.get("chosen")}
    body = []
    for r in rows:
        body.append([fmt(r.get(key)) if key else fmt(r) for _, key, fmt in cols])
    return table([h for h, _, _ in cols], body, align="l" + "r" * (len(cols) - 1), highlight=hl,
                 cls="compact")


def M(x):
    return money(x) if x is not None else "-"


def MS(x):
    """Signed penalty: negative = bonus."""
    if x is None:
        return "-"
    return ("bonus " + money(-x)) if x < 0 else money(x)


# ---------------------------------------------------------------------------
def rule_nearest(F):
    rows = _rows(F, "nearest", 0)
    return join(
        h2("r-nearest", "8.2 Nearest driver"), _head(F, "nearest"),
        p("**Ek line mein:** request aane ke order mein, har request ko abhi bacha **sabse paas** ka free "
          "driver. Value, earnings, ghante, kuch nahi dekhta."),
        formula("j* = argmin_j Geo(g_j, s_i)     (tie: higher u_ij, then lower column)", title="Formula"),
        code("""for i in requests (arrival order):
    C = free drivers j with Geo(g_j, s_i) <= max_pickup_km
    if C is empty: continue
    j* = closest in C            # ties: higher value, then lower index
    assign (i, j*); mark j* taken
# no "score <= 0" stop: it assigns even a trip with negative value""",
             title="Algorithm (new_policies.NearestPolicy)"),
        _score_table(rows, [("Driver", "name", str), ("Pickup", "pickup_km", lambda v: f"{v:.1f} km"),
                            ("Value u", "trip_value", M), ("Score (−km)", "score", lambda v: f"{v:.1f}")]),
        p(f"Toy mein **{F.learn_alg['nearest']['choice_name']}** sabse paas ({_by_name(rows)['Suresh']['pickup_km']:.1f} "
          f"km) hai, toh ride usko."),
        box("paper", "Paper mein yeh rule nahi hai. Yeh industry ka shuruaati tareeka hai, aur baseline ki "
                     "tarah dikhata hai ki bina kisi optimisation ke kya hota hai."),
        _results(F, "nearest"),
        two(box("idea", ["**Achha:** pickup chhota, service sabse zyada (har jodi assign karta hai, "
                         "negative value wali bhi)."], title="Strength"),
            box("warn", ["**Kami:** trip ki value nahi dekhta; fairness design se nahi aati. Per-hour ratio "
                         "city pe depend karta hai (NYC mein lagbhag barabar, Chicago mein door, Bengaluru "
                         "mein ulta)."], title="Weakness")),
    )


def rule_greedy_eff(F):
    rows = _rows(F, "greedy_eff", 1)
    return join(
        h2("r-greedy_eff", "8.3 Greedy, value only"), _head(F, "greedy_eff"),
        p("**Ek line mein:** har free (request, driver) jodi ki value nikalo, sabse badi jodi uthao, phir "
          "bachi hui mein se sabse badi. Koi fairness term nahi."),
        formula("""
repeat:  (i*, j*) = argmax_{free (i, j)} u_ij
stop when max u_ij ≤ 0                          ‖ no-action
""", title="Formula"),
        code("""repeat:
    pairs = free feasible (i, j)
    (i*, j*) = pair with the highest u
    if u[i*, j*] <= 0: stop
    assign; mark i* and j* taken""", title="Algorithm (ScalarisedGreedy with λ = 0)"),
        _score_table(rows, [("Driver", "name", str), ("Pickup", "pickup_km", lambda v: f"{v:.1f} km"),
                            ("Score = value u", "score", M)]),
        box("paper", "Paper ke Table 2 ka **\"w/o fairness\"** ablation (λ = 0). Efficiency ka upper "
                     "bound jaisa: is week mein har city mein sabse zyada total value isi ki hai (100%)."),
        _results(F, "greedy_eff"),
        p("Kami: *rich get richer*. Jo driver achhi jagah pe hai use baar baar achhi trips milti hain; kuch "
          "drivers ko poore hafte ek bhi trip nahi milti (Idle column)."),
    )


def rule_greedy(F):
    tot = _by_name(_rows(F, "greedy", 0))
    sc = _by_name(_rows(F, "greedy", 1))
    fl = F.toy["fleet"]
    w = F.toy["weights"]
    return join(
        h2("r-greedy", "8.4 Greedy with the paper's fairness"), _head(F, "greedy"),
        p("**Ek line mein:** score = value minus \"weekly totals ko unequal karne\" ki penalty; phir greedy. "
          "Average se kam total wale driver ko bonus, zyada wale ko penalty."),
        formula("""
gain_ij = u_ij − λ · ω · ΔVar(o | j earns u_ij)        ‖ λ = 1, ω = ω_total (calibrated; paper 0.6)
repeat: take argmax gain; stop when gain ≤ 0; update the tracker after every pick
""", title="Formula (paper Eq. 3)"),
        code("""tracker over weekly totals o_v
repeat:
    for each free feasible (i, j):
        gain = u_ij - lam * omega * tracker.delta_total(j, u_ij)
    take the best pair; if gain <= 0: stop
    assign; tracker.apply(j, u_ij)      # next penalties see the new totals""",
             title="Algorithm (greedy.make_paper_greedy)"),
        table(["Driver", "Weekly total", "vs average", "Value u", "Penalty", "Score"],
              [[n, money(tot[n]["earned_week"], "₹", 0), money(tot[n]["vs_average_total"], "₹", 0),
                M(sc[n]["value"]), MS(sc[n]["pay_penalty"]), M(sc[n]["score"])]
               for n in ("Suresh", "Ramesh", "Mohan")], align="lrrrrr", highlight={0}, cls="compact"),
        p(f"Fleet average total {money(fl['mean_total'], '₹', 0)}, ω = {w['omega_total']:.5f}. Suresh ka total "
          f"kam hai, toh {MS(sc['Suresh']['pay_penalty'])}; Ramesh ka zyada, toh penalty "
          f"{money(sc['Ramesh']['pay_penalty'])}. Ride **Suresh** ko, jo already "
          f"{money(tot['Suresh']['rate'], '₹', 0)}/h pe hai (Ramesh {money(tot['Ramesh']['rate'], '₹', 0)}/h)."),
        box("paper", "Paper ke Table 1 ka **Greedy** baseline (Eq. 3, λ = 1). Farq: yahan ω data se "
                     "calibrate hota hai, paper mein 0.6 tha."),
        _results(F, "greedy"),
        box("idea", [f"Dekho: NYC mein value-only greedy ka PT÷FT {F.city['nyc'].res['greedy_eff']['rate_ratio']:.2f} "
                     f"tha, paper ki fairness lagate hi {F.city['nyc'].res['greedy']['rate_ratio']:.2f} ho gaya. "
                     "Totals barabar karne ke liye trips part-timers (kam total) ko jaati hain, aur unka per-hour "
                     "aur badh jaata hai. **Gap 1b ka sabse saaf saboot yahi hai.**"], title="Sabse important observation"),
    )


def rule_reassign(F):
    st2 = _rows(F, "reassign", 1)
    base = _by_name(_rows(F, "reassign", 0))
    b = st2[0]["budget"]
    return join(
        h2("r-reassign", "8.5 REASSIGN (Lesmana et al. 2019)"), _head(F, "reassign"),
        p("**Ek line mein:** pehle sirf value pe **best matching**, phir trips ko \"gareeb\" drivers ki taraf "
          "move karo, jab tak gawai hui value batch ki value ke 15% se kam ho aur weekly-totals ka variance "
          "ghate."),
        formula("""
stage 1:  max Σ u_ij x_ij        (Hungarian, feasible, u > 0)
budget = 0.15 · Σ u over stage 1
stage 2:  move i: j → j′  if  ΔVar(o | j′) < ΔVar(o | j)  and  spent + max(0, u_ij − u_ij′) ≤ budget
""", title="Formula"),
        code("""base = hungarian(u, feasible)            # stage 1
budget = 0.15 * sum(u over base); spent = 0
repeat up to 3 passes:
    for each assigned (i -> j):
        for each unused feasible j2 with u[i, j2] > 0:
            loss = max(0, u[i, j] - u[i, j2])
            if spent + loss <= budget and dVar(j2, u[i, j2]) < dVar(j, u[i, j]):
                move i to j2; spent += loss; break
    stop if a pass moved nothing
update the totals tracker for the final pairs""", title="Algorithm (classical.ReassignPolicy)"),
        table(["Driver", "Value u", "Value given up", "Within budget?", "Variance lower than Suresh?"],
              [[r["name"], M(r["value"]), M(r["value_given_up"]), "yes" if r["within_budget"] else "no",
                "base pick" if r["chosen"] else ("yes" if r["lowers_variance"] else "no")] for r in st2],
              align="lrrcc", highlight={i for i, r in enumerate(st2) if r["chosen"]}, cls="compact"),
        p(f"Stage 1 ne Suresh ({M(base['Suresh']['value'])}) chuna. Budget = 15% × {M(base['Suresh']['value'])} "
          f"= {M(b)}. Ramesh pe move karne se {M(_by_name(st2)['Ramesh']['value_given_up'])} jaata (budget se "
          f"zyada), Mohan pe {M(_by_name(st2)['Mohan']['value_given_up'])}. Ride **Suresh** ke paas rehti hai."),
        box("paper", "Paper ka REASSIGN baseline (Lesmana, Zhang, Bei, NeurIPS 2019). Original method "
                     "*min-max* hai (sabse kam income ko upar uthao); paper (Sec. 5.2) aur yahan fairness "
                     "definition Eq. 2 (Var of totals) pe badli gayi, bounded-loss mechanism wahi."),
        _results(F, "reassign"),
    )


def rule_laf(F):
    sc = _by_name(_rows(F, "laf", 1))
    return join(
        h2("r-laf", "8.6 LAF (Shi et al. 2021)"), _head(F, "laf"),
        p("**Ek line mein:** har jodi ka weight = value minus fairness effect (weekly totals pe), phir poore "
          "batch ka **optimal matching**. Fairness weights mein ghusti hai, matching exact hai."),
        formula("""
w_ij = u_ij − λ · ω · ΔVar(o | j earns u_ij)  [ + V(d_i) ]      ‖ V: learned node value (none trained here)
pairs = argmax Σ w_ij x_ij  (Hungarian),  keep u_ij > 0
""", title="Formula"),
        code("""w = u - lam * omega * tracker.delta_total(each pair)   # once for the whole batch
if a node-value table V exists: w += V[profile, dropoff]   # FairFare trains none
pairs = hungarian(w, feasible)
drop pairs with u <= 0; update the totals tracker""", title="Algorithm (classical.LAFPolicy)"),
        _score_table(_rows(F, "laf", 1), [("Driver", "name", str), ("Value u", "value", M),
                                          ("Penalty", "pay_penalty", MS), ("Weight w", "score", M)]),
        p(f"Weights greedy wale scores jaise hi hain; ek request hai toh optimal matching sabse bada weight "
          f"leta hai: **Suresh** ({M(sc['Suresh']['score'])})."),
        box("paper", ["Paper ka LAF baseline (Shi, Tong, Zhou, Song, Lv, Yang, KDD 2021). Original mein ek "
                      "MDP *re-weighting module* hai (learned node values) aur phir Kuhn-Munkres matching.",
                      "Greedy se do farq: (1) penalties poore batch ke liye ek baar (har pick ke baad update "
                      "nahi), (2) matching optimal, greedy nahi."]),
        _results(F, "laf"),
    )


def rule_brp(F):
    fut = _rows(F, "brp", 2)
    return join(
        h2("r-brp", "8.7 Balance Ride-Pooling (Raman et al. 2021)"), _head(F, "brp"),
        p("**Ek line mein:** learned value table (MOMAQL) + weekly-totals fairness, par training **sirf "
          "asli training week** pe, future demand ka koi forecast nahi."),
        formula("score = u − λ · ω · ΔVar(o) + γ^{max(occ,1)} · V(s′) − V(s)", title="Formula"),
        code("""score every free feasible pair:
    r = u - lam * omega * dVar_totals(j, u)
    score = r + gamma**max(occ, 1) * V[p_next, dropoff, bucket_j] - V[p, zone_j, bucket_j]
repeat: take the best; stop if <= 0; update trackers
training: 60 episodes on the real training week only""", title="Algorithm (MOMAQL, target = total)"),
        _score_table(fut, [("Driver", "name", str), ("Trip slots k", "occupancy_slots", lambda v: f"{v}"),
                           ("γ^k", "discount", lambda v: f"{v:.3f}"), ("Future (toy)", "future", M)]),
        p("Toy mein table untrained hai (future = 0), isliye score greedy jaisa: **Suresh**. Asli city mein "
          "future value badi hoti hai: jo trip driver ko busy zone mein chhodti hai uska score zyada."),
        box("paper", "Paper ka Balance Ride-Pooling baseline (Raman, Shah, Dickerson, IJCAI 2021). Paper "
                     "isse yun rakhta hai: RL with fairness, par *\"does not consider the patterns of requests "
                     "in the future\"*. Code mein BRP aur Kang same class hain; farq sirf training data ka hai."),
        _results(F, "brp"),
    )


def rule_kang(F):
    return join(
        h2("r-kang", "8.8 Old rule: Kang et al. 2024 (base paper)"), _head(F, "kang"),
        p("**Ek line mein:** base paper ka method. Learned value table, weekly-totals fairness, aur training "
          "mein **forecast week** bhi, taaki table future demand anticipate kare."),
        formula("""
score = u − λ · ω · ΔVar(o) + γ^{max(occ,1)} · V(s′) − V(s)      ‖ same as BRP
V trained on: real training week + forecast week                    ‖ prediction in the action space
""", title="Formula"),
        code("""training (fairfare.training):
    real  = training week, dispatcher tables
    synth = seasonal-naive forecast week (same hour one week earlier, Poisson draws)
    for episode in 1..60:  eps = 0.9 -> 0.05 over 40 episodes
        for sc in [real, synth]: run the week with learn=True (TD update after every pick)
acting: same greedy loop as BRP""", title="Algorithm (MOMAQL, use_lookahead=True, target = total)"),
        p(f"Toy mein bhi **{F.learn_alg['kang']['choice_name']}**: weekly total kam hai, toh totals-fairness "
          f"usko favour karti hai."),
        box("paper", ["App ka `kang` thesis ka \"Kang et al. (reproduced)\" hai, paper ka exact setup nahi: "
                      "capacity 1 aur occupancy, 200 drivers full day, calibrated ω, money units, aur app mein "
                      "seasonal-naive forecast (thesis: MLP). Fairness definition aur learning wahi hai.",
                      "Saare rules (old rule bhi) ek hi time-aware value aur ek hi world pe chalte hain, taaki "
                      "comparison mein sirf decision rule badle."], title="Paper vs is reproduction"),
        _results(F, "kang"),
    )


def rule_ours(F):
    r0 = _by_name(_rows(F, "ours", 0))
    sc = _by_name(_rows(F, "ours", 3))
    acc = _by_name(_rows(F, "ours", 2))
    fl = F.toy["fleet"]
    w = F.toy["weights"]
    nyc = F.city["nyc"]
    return join(
        h2("r-ours", "8.9 FairFare (thesis method, hours-aware fairness)"), _head(F, "ours"),
        p("**Ek line mein:** Kang wali learned machinery, par fair ka matlab **value per hour** (full-time vs "
          "part-time groups ke andar aur beech alag weight) + **kaam ka barabar mauka** (busy share). Value "
          "traffic-aware."),
        formula("""
dx_j = u_ij / H_j                                                   ‖ rate increment, H_j = scheduled hours
pen_pay = ω_ρ · (λ_w · ΔVar_within(ρ) + λ_b · ΔVar_between(ρ))       ‖ λ_w = 1, λ_b = 16
pen_acc = λ_ν · ω_ν · ΔVar(ν | j gets occ_ij / online_j)             ‖ λ_ν = 0.5
score = u − pen_pay − pen_acc + γ^{max(occ,1)} · V(s′) − V(s)
""", title="Formula (MOMAQL, target = rate_grouped, use_utilisation = True)"),
        code("""for each free feasible (i, j):
    dx   = u[i, j] / hours[j]
    pay  = omega_rate * (lam_w * dWithin(j, dx) + lam_b * (dTotal(j, dx) - dWithin(j, dx)))
    acc  = lam_u * omega_util * dVar_util(j, occ[i, j] / online[j])
    score = u[i, j] - pay - acc + gamma**max(occ, 1) * V[p_next, d_i, b_j] - V[p, g_j, b_j]
repeat: take the best; stop if <= 0
        tracker_rate.apply(j, dx); tracker_util.apply(j, occ / online[j])""",
             title="Algorithm (momaql.MOMAQL._score / assign)"),
        h4("Toy, step by step"),
        table(["Driver", "Per hour", "Group avg", "+ per hour from trip", "Busy share"],
              [[n, money(r0[n]["rate"], "₹", 0) + "/h", money(r0[n]["group_rate"], "₹", 0) + "/h",
                f"+{money(r0[n]['rate_increase'])}/h", pct(r0[n]["busy_share"], 0)]
               for n in ("Ramesh", "Suresh", "Mohan")], align="lrrrr", cls="compact"),
        table(["Driver", "Value u", "Pay within", "Pay between", "Access", "Score"],
              [[n, M(sc[n]["value"]), MS(sc[n]["pay_within"]), MS(sc[n]["pay_between"]),
                MS(sc[n]["access_penalty"]), f"**{M(sc[n]['score'])}**"] for n in ("Ramesh", "Mohan", "Suresh")],
              align="lrrrrr", highlight={0}, cls="compact",
              caption=f"ω_rate = {w['omega_rate']:.3f}, ω_util = {num(w['omega_util'], 0)}; future = 0 (toy table untrained)"),
        ul([
            f"**Ramesh**: full-time group ({money(fl['rate_ft'], '₹', 0)}/h) part-time group "
            f"({money(fl['rate_pt'], '₹', 0)}/h) se peeche hai, toh between part ka bada bonus "
            f"({MS(sc['Ramesh']['pay_between'])}). Score sabse upar.",
            f"**Mohan**: busy share sirf {pct(acc['Mohan']['busy_share'], 0)}, toh access ka sabse bada bonus "
            f"({MS(acc['Mohan']['access_penalty'])}). Par woh part-time group mein hai, jo pehle se aage hai, "
            f"isliye between part penalty ({money(sc['Mohan']['pay_between'])}); aur trip ki value hi "
            f"{M(sc['Mohan']['value'])} hai. Doosre number pe.",
            f"**Suresh**: {money(r0['Suresh']['rate'], '₹', 0)}/h, group bhi aage, busy {pct(acc['Suresh']['busy_share'], 0)}: "
            f"penalty {money(sc['Suresh']['pay_penalty'])}, score negative.",
            f"**Score paisa nahi hai.** {M(sc['Suresh']['score'])} ka matlab ghaata nahi; yeh decision number hai "
            f"(value minus fairness penalties). Jise trip milti hai uske hisaab mein sirf trip ki value "
            f"({M(sc['Ramesh']['value'])} for Ramesh) judti hai, aur pay fare ka share hota hai.",
        ]),
        box("paper", ["Kang se teen badlaav: (1) fairness quantity totals se **per hour** (Gap 1b), (2) "
                      "within/between ka split alag weights ke saath (Gap 1b), (3) busy-share term (Gap 2). "
                      "Baaki sab (state, TD learning, forecast week, greedy loop) same. Isliye improvement "
                      "fairness definition se aata hai, machinery se nahi.",
                      "Paper special case hai: target = totals, λ_b = λ_ν = 0 → Kang ka score."]),
        _results(F, "ours"),
        box("warn", [f"Keemat: NYC mein old rule se {pct(1 - nyc.res['ours']['total_value'] / nyc.res['kang']['total_value'])} "
                     f"kam value, served {pct(nyc.res['kang']['service_rate'])} → {pct(nyc.res['ours']['service_rate'])}. "
                     "Within-group weight (λ_w = 1) kamzor hai: Chicago ke offline week mein 20+ ghante wale 164 "
                     "drivers mein se 3 fleet ke value per hour ka 10% se kam kamate hain, jabki group ratio 1.00 "
                     "hai (README)."], title="Honest note"),
    )


def rule_ours_hungarian(F):
    nyc = F.city["nyc"]
    gain = nyc.res["ours_hungarian"]["total_value"] / nyc.res["ours"]["total_value"] - 1
    return join(
        h2("r-ours_hungarian", "8.10 FairFare + optimal matching"), _head(F, "ours_hungarian"),
        p("**Ek line mein:** FairFare ke hi scores, par ek-ek jodi greedy uthane ke bajaye poore batch ka "
          "**ek optimal matching** (Hungarian / Kuhn-Munkres)."),
        formula("""
S_ij = FairFare score of (i, j) at the start of the batch
pairs = argmax Σ S_ij x_ij  over allowed pairs,  drop S_ij ≤ 0
""", title="Formula"),
        code("""ri, ci = all feasible pairs
S = zeros(m, k); S[ri, ci] = MOMAQL._score(ctx, ri, ci)   # once, at batch start
pairs = optimal_matching(S, feasible)    # weight 0 for pairs that are not allowed
for (i, j) in pairs: update both trackers exactly as MOMAQL.assign does
training: same table as ours (ours.npz); learn=True keeps the research update""",
             title="Algorithm (new_policies.OursHungarian, a MOMAQL subclass)"),
        box("idea", ["**Weight 0 kyun, infeasible kyun nahi?** Agar not-allowed pairs ko infeasible mark "
                     "karo toh Hungarian *zyada pairs* ko prefer karne lagta hai, *zyada total* ko nahi. Weight 0 "
                     "wali jodi = request aur driver dono unmatched, isliye result sach mein maximum-weight "
                     "matching hai."], title="Ek technical baat"),
        p(f"Toy mein ek hi request, toh greedy aur optimal same: **Ramesh**. Matching ka farq kai requests pe "
          f"dikhta hai (8.1 ka 2×2 example). NYC week mein value {pct(gain)} badhi (FairFare ke muqable)."),
        box("paper", "Paper mein nahi. Idea DiDi ka hai: learned values + KM matching (Xu et al., *Large-Scale "
                     "Order Dispatch in On-Demand Ride-Hailing Platforms: A Learning and Planning Approach*, "
                     "KDD 2018)."),
        _results(F, "ours_hungarian"),
    )


def rule_nash(F):
    inp = _by_name(_rows(F, "nash_hours", 0))
    g = _by_name(_rows(F, "nash_hours", 1))
    kappa = inp["Ramesh"]["kappa"]
    blr = F.city["bengaluru"]
    return join(
        h2("r-nash_hours", "8.11 Hours-weighted Nash welfare"), _head(F, "nash_hours"),
        p("**Ek line mein:** har driver ke per-hour value ka **log**, ghanton se weighted, sabka jod maximise "
          "karo. Log ki wajah se same trip kam kamaane wale ko zyada \"welfare\" deti hai."),
        formula("""
W = Σ_j h_j · log(o_j / h_j + κ)                                ‖ h = hours so far (≥ 0.5 h), o = value so far (≥ 0)
gain_ij = h_j · log(1 + u_ij / (o_j + κ · h_j))                 ‖ exact increase of W
gain_ij ≈ u_ij / (o_j / h_j + κ)                                 ‖ small trip: per hour decides
κ = 0.10 × fleet value per hour so far
""", title="Formula"),
        code("""h = max(hours online so far, 0.5); o = max(value so far, 0)
kappa = 0.10 * (total value / total hours)    # or mean positive u if nobody earned yet
gain[i, j] = h[j] * log(1 + u[i, j] / (o[j] + kappa * h[j]))
pairs = optimal_matching(gain, feasible and u > 0)""", title="Algorithm (new_policies.NashHoursPolicy)"),
        table(["Driver", "Hours h", "Value o", "Per hour", "Gain (weighted)", "Gain without h"],
              [[n, f"{g[n]['hours_so_far']:.0f}", money(g[n]["earned_so_far"], "₹", 0),
                money(g[n]["rate_so_far"], "₹", 0) + "/h", f"{g[n]['score']:.3f}", f"{g[n]['gain_without_hours']:.3f}"]
               for n in ("Ramesh", "Suresh", "Mohan")], align="lrrrrr", highlight={0}, cls="compact",
              caption=f"κ = 0.1 × fleet value per hour = {money(kappa)}/h"),
        box("idea", ["**Hours weights kyun?** Bina weights: `Σ log(o/H) = Σ log o − Σ log H`, aur `Σ log H` "
                     "dispatch pe depend hi nahi karta. Matlab unweighted Nash on rates = Nash on totals, "
                     f"jo Suresh ko chunega (gain {g['Suresh']['gain_without_hours']:.3f} vs Ramesh "
                     f"{g['Ramesh']['gain_without_hours']:.3f}). Weights lagane se gain per-hour pe chalta hai: "
                     f"**Ramesh** ({g['Ramesh']['score']:.3f} vs {g['Suresh']['score']:.3f})."]),
        box("paper", "Paper mein nahi. Nash social welfare: Kaneko & Nakamura, *Econometrica* 1979. Hours "
                     "weights FairFare ka variant hai."),
        _results(F, "nash_hours"),
        box("warn", [f"NYC aur Chicago mein yeh rule lagbhag barabari ({F.city['nyc'].res['nash_hours']['rate_ratio']:.2f}, "
                     f"{F.city['chicago'].res['nash_hours']['rate_ratio']:.2f}) bahut kam value kho ke deta hai "
                     f"({pct(F.city['nyc'].res['nash_hours']['total_value'] / F.city['nyc'].best_value)} aur "
                     f"{pct(F.city['chicago'].res['nash_hours']['total_value'] / F.city['chicago'].best_value)} of best). "
                     f"Yeh ek asli finding hai, chhupani nahi. Par: learned future value nahi, access term nahi, aur "
                     f"Bengaluru mein between-group variance bada ({sig(blr.res['nash_hours']['rate_between'])} vs "
                     f"FairFare {sig(blr.res['ours']['rate_between'])}). Thesis method FairFare hi hai; yeh "
                     f"future work ke liye strong candidate hai."], title="Honest note"),
    )


def ch8(F) -> str:
    rows = []
    learned = {"brp": "yes (training week)", "kang": "yes (+ forecast week)", "ours": "yes (+ forecast week)",
               "ours_hungarian": "yes (ours.npz)"}
    stop = {"nearest": "no: assigns any feasible pair", "reassign": "Hungarian keeps u > 0",
            "laf": "keeps u > 0", "nash_hours": "only u > 0", "ours_hungarian": "drops score ≤ 0"}
    for a in F.algos:
        rows.append([f"**{a['name']}**", FAMILY[a["family"]], a["fair_means"], a["matching"],
                     learned.get(a["id"], "no"), stop.get(a["id"], "stops at score ≤ 0"),
                     " ".join(a["gaps"]) or "-"])
    vs = [
        ["Value of a trip", "distance, timeless (A.1)", "same time-aware value for every rule; money in the app",
         "same"],
        ["Travel time", "flattened period mean (A.2)", "48 profiles; app dispatcher sees pre-test-week tables",
         "same"],
        ["Capacity", "unlimited concurrent requests", "1 trip at a time, busy for occ slots", "same"],
        ["Fairness quantity", "Var(weekly totals)", "Var(weekly totals)",
         "Var(value per hour), within + between groups"],
        ["Access to work", "not measured", "not used (λ_ν = 0)", "Var(busy share), λ_ν = 0.5"],
        ["Scale factor ω", "0.6, fixed", "calibrated ω_total", "calibrated ω_rate and ω_util"],
        ["State", "locations", "(profile, zone, 25 fairness buckets)", "same"],
        ["Score", "Eq. 6/7", "u − λωΔVar(o) + γ^k V(s′) − V(s)", "u − pay − access + γ^k V(s′) − V(s)"],
        ["Forecast", "3-layer MLP, predicted requests in the action space",
         "thesis: MLP forecast week; app: seasonal-naive forecast week", "same as Kang"],
        ["Training", "not fully reported", "60 episodes, ε 0.9 → 0.05, α 0.1, γ 0.9", "same"],
        ["Protocol", "20 drivers, peak 2 h/day, sample 0.05", "200 drivers, full day, offered load 0.60", "same"],
        ["Matching in a slot", "assign or no-action", "greedy best pair first, stop at ≤ 0", "same"],
    ]
    mm = F.concepts["matching"]
    return join(
        chapter("ch8", 8, "Dus dispatch rules: har ek detail mein",
                "Har rule ke liye: ek line ka idea, formula, code jaisa algorithm, wahi Bengaluru toy example "
                "(Ramesh, Suresh, Mohan), paper se rishta, aur teeno cities ke offline numbers."),
        h2("r-common", "8.1 Sab rules ka common dhaancha"),
        kv([
            ("Interface", "`reset(scenario)` aur `assign(ctx) → [(request row, driver column)]` (research "
             "protocol). App ke liye do hooks: `resync(state)` (trackers ko jo *sach mein* hua usse dobara "
             "banana, kyunki driver offer decline kar sakta hai) aur `explain(ctx, row)` (har candidate ka "
             "score tukdon mein: value, pay penalty within/between, access penalty, future)."),
            ("Families", "**used by apps** (nearest, greedy value-only), **from papers** (paper Greedy, "
             "REASSIGN, LAF, BRP, Kang), **the thesis** (FairFare), **new extensions** (FairFare + optimal "
             "matching, hours-weighted Nash)."),
            ("Toy", f"{F.toy['title']}: {F.toy['city']}, {F.toy['day']} {F.toy['time']}, 12-driver fleet. "
             "Learned rules ka toy table untrained hai (future = 0); asli cities mein trained tables hain."),
        ]),
        h3("Greedy vs optimal matching"),
        two(table(["", "Driver 1", "Driver 2"], [["Request A", "₹100", "₹80"], ["Request B", "₹70", "₹10"]],
                  align="lrr"),
            ul(["**Greedy**: sabse badi jodi pehle: A→1 (₹100), phir bacha B→2 (₹10) = **₹110**.",
                "**Optimal**: A→2 (₹80) + B→1 (₹70) = **₹150**.",
                "Ek hi request ho toh dono same. REASSIGN, LAF, FairFare + optimal, Nash optimal matching "
                "use karte hain; baaki greedy ya request-by-request."]), ratio="0.8fr 1.2fr"),
        formula("max Σ_ij w_ij x_ij,   each request and each driver used at most once   ‖ "
                "scipy.optimize.linear_sum_assignment", title="Optimal matching"),
        p("Hungarian (Kuhn-Munkres) algorithm `m × k` weight matrix pe O(n³) mein exact best matching deta "
          "hai. Code mein `ltf.methods.classical._hungarian` (scipy) reuse hota hai."),
        rule_nearest(F), rule_greedy_eff(F), rule_greedy(F), rule_reassign(F), rule_laf(F), rule_brp(F),
        rule_kang(F), rule_ours(F), rule_ours_hungarian(F), rule_nash(F),
        h2("r-summary", "8.12 Saare rules ek table mein"),
        table(["Rule", "Family", "Fair means", "Matching", "Learned table", "Stop rule", "Gaps"], rows,
              align="lllllll", cls="compact", widths=["17%", "10%", "22%", "17%", "13%", "14%", "7%"]),
        table(["Choice in the toy"] + [F.algo[a]["name"].split(" (")[0] for a in ("kang", "ours", "nash_hours")],
              [["Driver"] + [F.toy_choice[a]["choice_name"] for a in ("kang", "ours", "nash_hours")]],
              align="lccc", cls="compact"),
        p("Toy mein pehle saat rules (nearest se Kang tak) **Suresh** ko bhejte hain; FairFare, FairFare + "
          "optimal aur Nash **Ramesh** ko. Farq sirf is baat ka hai ki \"fair\" kis cheez ko barabar karta hai."),
        h2("r-vs", "8.13 Kang (paper) vs Kang (thesis/app) vs FairFare"),
        table(["Pehlu", "Kang et al. (paper)", "Old rule in thesis + app", "FairFare"], vs, align="llll",
              cls="compact", widths=["16%", "26%", "32%", "26%"]),
        box("remember", ["Old rule aur FairFare ka code, state, training aur world same hai. Farq sirf "
                         "**fairness quantity** (totals → per hour, within/between) aur **access term** ka hai. "
                         "Isliye comparison saaf hai: jo bhi badla, fairness definition ki wajah se badla."]),
    )


# ---------------------------------------------------------------------------
# Chapter 9
# ---------------------------------------------------------------------------
def _pt_ft_chart(F) -> str:
    labels = [F.algo[a]["name"].replace("Old rule: ", "").split(" (")[0] for a in F.algo_ids]
    series = [(c.name, col, [c.res[a]["rate_ratio"] for a in F.algo_ids])
              for c, col in zip(F.cities, (D.BLUE, D.ORANGE, D.PURPLE))]
    hl = {F.algo_ids.index("ours")}
    return D.hbars(labels, series, ref=1.0, vmax=3.2, highlight=hl, ref_label="1.00 = equal per hour")


def _full_results(F, c) -> Raw:
    rows, hl = [], set()
    for i, a in enumerate(F.algo_ids):
        r = c.res[a]
        if a == "ours":
            hl.add(i)
        rows.append([F.algo[a]["name"].replace("Old rule: ", "").split(" (")[0],
                     big(r["total_value"], c.currency), pct(r["total_value"] / c.best_value),
                     f"{r['rate_ratio']:.2f}", sig(r["rate_between"]), f"{r['pay_ratio']:.2f}",
                     sig(r["util_var"]), f"{int(r['idle'])}", pct(r["service_rate"]), f"{int(r['served']):,}"])
    return table(["Rule", "Total value", "% best", "Value/h PT÷FT", "Between var", "Pay/h PT÷FT",
                  "Busy var", "Idle", "Served", "Rides"], rows, align="lrrrrrrrrr", cls="compact",
                 highlight=hl, caption=f"{c.name}: {c.n_requests:,} requests, 200 drivers, offered load "
                                       f"{c.offered_load:.2f}")


def ch9(F) -> str:
    t2 = {r["method"]: r for r in F.thesis.get("table2", [])}
    abl = []
    for name in ("Ours (Gap 1+2)", "Ours, static utility (c=1)", "Ours, w/o fairness", "Ours, w/o prediction",
                 "Ours, w/o utilisation term", "Kang et al. (reproduced)"):
        r = t2[name]
        abl.append([name, f"{r['rate_group_ratio']:.2f}", sig(r["rate_var_between"]), sig(r["util_var"]),
                    num(r["total_utility"], 0), pct(r["service_rate"])])
    nyc = F.city["nyc"]
    return join(
        chapter("ch9", 9, "Training aur offline experiments",
                "Learned rules ke tables kaise bante hain, aur Results/Compare ke numbers kahan se aate hain."),
        h2("ch9-train", "Training (fairfare/training.py)"),
        ol([
            "`make_config(meta, unit='money')`: city ke weeks aur overrides ke saath research Config.",
            "`build_scenario(bundle, cfg, 'test')`: test week (sirf sample rate aur offered load ke liye).",
            "`calibrate_city_omegas`: **training week** pe efficiency-only greedy (λ = 0) chalao, dispatcher "
            "ki nazar se; uske assignments se ω_total, ω_rate, ω_util (N10). `omegas.json` mein pinned sample "
            "rate ke saath. (Research code yeh test week pe karta tha; app test week ko unseen rakhta hai.)",
            "Training scenarios: **real** = training week, **synth** = seasonal-naive forecast week (har ghante "
            "ki demand = ek hafte pehle ka same ghanta, Poisson draws, test timeline aur test fleet pe). Dono "
            "dispatcher tables ke saath.",
            "Har learned rule ke liye `registry.new_momaql(algo)`; BRP `[real]` pe, Kang aur FairFare "
            "`[real, synth]` pe, 60 episodes.",
            "Save: `<algo>.npz` (key `V`, shape 48 × K × 25) aur `<algo>.json` (episodes, states visited, "
            "omegas, fairness weights, trained_on, utility history, seconds).",
        ]),
        code("cd FairFare/backend\n../.venv/bin/python -m fairfare.training nyc --episodes 60   # or chicago, "
             "bengaluru, all", title="Command"),
        h2("ch9-exp", "Offline experiments (fairfare/experiments.py)"),
        ol([
            "`load_runtime(city, personas=False)`: test week, base fleet (demo personas nahi).",
            "Har available rule: `make_policy` → `run_replay(scenario, policy, dispatch_utility, "
            "record_hours=True)`: research environment line by line; decide on dispatcher tables, credit "
            "world tables.",
            "`ltf.metrics.compute(res, drivers, cfg)`: thesis ke metrics, bina badlaav.",
            "Pay: har assigned trip ka fare city tariff se (zone-to-zone km, us ghante ke minutes), × driver "
            "share; per driver jod ke pay ratio.",
            "`week_frames`: har ghante ka snapshot (ratio, between, value, served, pay ratio) aur har 6 ghante "
            "driver scatter; `frames_<rule>.json` (Compare page).",
            "`methods.csv` (ek row per rule, 52 columns) aur `summary.json` (notes, thesis reference).",
        ]),
        h2("ch9-results", "Poore results (10 rules × 3 cities)"),
        figure(_pt_ft_chart(F), "Value per hour, part-time ÷ full-time, test week ke ant mein. Dashed line = "
                                "barabar. Hari row = FairFare."),
        *[_full_results(F, c) for c in F.cities],
        h2("ch9-thesis", "Thesis ke ablations (Table 2, research protocol)"),
        table(["Variant", "PT÷FT", "Between var", "Util var", "Total utility", "Served"], abl,
              align="lrrrrr", highlight={0}, cls="compact", caption="../outputs/table2_ablations.csv"),
        ul([
            f"**w/o fairness**: ratio {t2['Ours, w/o fairness']['rate_group_ratio']:.2f} pe wapas, util var "
            f"{sig(t2['Ours (Gap 1+2)']['util_var'])} se {sig(t2['Ours, w/o fairness']['util_var'])}. Fairness "
            f"terms hi kaam kar rahe hain.",
            f"**w/o utilisation term**: ratio theek ({t2['Ours, w/o utilisation term']['rate_group_ratio']:.2f}), "
            f"par util var {sig(t2['Ours, w/o utilisation term']['util_var'])}, Kang "
            f"({sig(t2['Kang et al. (reproduced)']['util_var'])}) jitna. Gap 2 ka term hi access ko barabar "
            f"karta hai.",
            f"**w/o prediction**: fairness lagbhag same (ratio {t2['Ours, w/o prediction']['rate_group_ratio']:.2f}), "
            f"aur value ({num(t2['Ours, w/o prediction']['total_utility'], 0)} vs "
            f"{num(t2['Ours (Gap 1+2)']['total_utility'], 0)}) aur served "
            f"({pct(t2['Ours, w/o prediction']['service_rate'])} vs {pct(t2['Ours (Gap 1+2)']['service_rate'])}) "
            f"thode zyada. Matlab is setup mein forecast (paper ki main novelty) ka fayda nahi dikhta; yeh "
            f"honestly bolna hai.",
            "**static utility (c = 1)**: yeh alag (static) world hai, isliye total utility seedha comparable "
            "nahi. Thesis Gap 1a ko efficiency gain nahi, **measurement correctness** ki tarah report karti hai "
            "(10.2% triples mein value ka sign ulta).",
        ]),
        h2("ch9-read", "Results ko honestly kaise padhein"),
        ul([
            f"FairFare har city mein PT÷FT ko 1.00 ke paas laata hai (NYC {nyc.res['ours']['rate_ratio']:.2f}), aur "
            "between-group variance ko kaafi neeche.",
            "Keemat value aur served % mein: FairFare greedy rules se kam value deta hai, aur old rule se thoda kam.",
            "Pay ratio (take-home) value ratio se alag hai: fare ka formula (base + per km + per min) value ke "
            "formula jaisa nahi, toh barabar value per hour ka matlab barabar pay per hour nahi.",
            "Bengaluru synthetic hai: numbers rules ka behaviour dikhate hain, city ka sach nahi.",
            "Thesis numbers (distance units, research protocol) aur app numbers (money, leak-free) ka *pattern* "
            "milao, size nahi.",
        ]),
    )


def render(F) -> str:
    return join(ch8(F), ch9(F))
