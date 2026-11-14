"""Part 3: one section per rule, in ``registry.list_algorithms()`` order.

Each section: what the rule is (the Learn page's text), its formula, pseudo-code
written from the policy classes (constants read from the code), the worked
example's steps and tables from ``build_learn()``, strengths, weaknesses,
origin, and the offline results in each city from ``methods.csv``.
"""
from __future__ import annotations

from itertools import zip_longest

from .model import (Doc, choice_sentence, fixed, fmt_metric, g, hrs, money, pct, per_hour,
                    RESULT_KEYS)

FAMILY = {
    "apps": "What ride apps do",
    "paper": "From the research literature",
    "yours": "The thesis's method",
    "new": "New in FairFare",
}
FAIR_MEANS = {
    "nearest": "nothing (distance only)",
    "greedy_eff": "nothing (value only)",
    "hungarian": "nothing (value only)",
    "greedy": "equal weekly totals",
    "reassign": "equal weekly totals",
    "laf": "equal weekly totals",
    "brp": "equal weekly totals",
    "kang": "equal weekly totals",
    "ours": "equal pay per hour (within and between groups) and equal busy share",
    "ours_hungarian": "equal pay per hour (within and between groups) and equal busy share",
    "nash_hours": "hours-weighted Nash welfare on pay per hour",
    "maxmin_rate": "lowest pay per hour first, within a value budget",
}
MATCHING = {
    "nearest": "request by request",
    "greedy_eff": "greedy, best pair first",
    "hungarian": "optimal matching per batch",
    "greedy": "greedy, best pair first",
    "reassign": "optimal matching, then bounded moves",
    "laf": "optimal matching on re-weighted pairs",
    "brp": "greedy, best pair first",
    "kang": "greedy, best pair first",
    "ours": "greedy, best pair first",
    "ours_hungarian": "optimal matching per batch",
    "nash_hours": "optimal matching per batch",
    "maxmin_rate": "request by request",
}


# --------------------------------------------------------------------------
# pseudo-code (constants read from the code)
# --------------------------------------------------------------------------
def constants(S) -> dict:
    from ltf.methods.classical import ReassignPolicy

    from ..algorithms import new_policies as NP

    cfg = S.world.cfg
    f, r = cfg.fairness, cfg.rl
    rp = ReassignPolicy(cfg)
    return {"budget": rp.budget, "passes": rp.max_passes, "keep": 1.0 - NP.VALUE_BUDGET,
            "nash_h": NP.MIN_HOURS_NASH, "mm_h": NP.MIN_HOURS_RATE, "kappa": NP.KAPPA_SHARE,
            "lam": f.lambda_fair, "lam_w": f.lambda_within, "lam_b": f.lambda_between,
            "lam_nu": f.lambda_util, "gamma": r.gamma, "alpha": r.alpha,
            "eps0": r.epsilon_start, "eps1": r.epsilon_end, "eps_n": r.epsilon_decay_episodes,
            "episodes": r.episodes}


def _momaql(K: dict, rate: bool, forecast: bool) -> list[str]:
    G = {k: g(v) for k, v in K.items()}
    out = ["while some free feasible pair (i, j) is left:", "    for each such pair:"]
    if rate:
        out += ["        d_rho  = u_ij / H_j                  (change in j's pay per hour)",
                "        pay    = omega_rate * (lambda_w * dVar_within(rho) + lambda_b * "
                "dVar_between(rho))",
                "        d_nu   = k / online slots of j       (change in j's busy share)",
                "        access = lambda_nu * omega_util * dVar(nu)",
                "        r_ij   = u_ij - pay - access"]
    else:
        out += ["        r_ij   = u_ij - lambda * omega * dVar(weekly totals | j earns u_ij)"]
    out += ["        b = deficit bucket of j;  k = slots the trip takes;  p' = profile when j "
            "is free",
            "        score_ij = r_ij + gamma^k * V[p', d_i, b] - V[p, g_j, b]",
            "    take the pair with the largest score;  stop if it is <= 0",
            "    match it;  update the trackers (" + ("pay per hour and busy share)"
                                                    if rate else "weekly totals)")]
    out.append(f"lambda_w = {G['lam_w']}, lambda_b = {G['lam_b']}, lambda_nu = {G['lam_nu']}"
               if rate else f"lambda = {G['lam']}")
    out += ["training (offline, before the test week):",
            "    replay the training week" + (" and a forecast week" if forecast else
                                              " only (no forecast)")
            + f", {G['episodes']} episodes, epsilon-greedy",
            f"    (epsilon {G['eps0']} -> {G['eps1']} over {G['eps_n']} episodes); after each "
            "pick:",
            "    V[p, g_j, b] += alpha * (r_ij + gamma^k * V[p', d_i, b] - V[p, g_j, b])",
            f"    alpha = {G['alpha']}, gamma = {G['gamma']}"]
    return out


def pseudo_code(algo: str, K: dict) -> list[str]:
    G = {k: g(v) for k, v in K.items()}
    P = {
        "nearest": [
            "for each request i, in arrival order:",
            "    C = free drivers j with dist(g_j, s_i) <= max pickup km",
            "    if C is empty: leave i unmatched",
            "    j* = the driver in C with the smallest dist(g_j, s_i)   (tie: larger u_ij)",
            "    match i with j*;  j* is no longer free",
            "(the value u_ij is never checked: a loss-making trip is still sent)"],
        "greedy_eff": [
            "P = all feasible (request i, free driver j) pairs",
            "while P is not empty:",
            "    (i, j) = the pair in P with the largest value u_ij",
            "    if u_ij <= 0: stop                    (nothing left is worth taking)",
            "    match i with j;  remove every pair that uses i or j from P"],
        "hungarian": [
            "W[i, j] = u_ij  if (i, j) is feasible and u_ij > 0,  else 0",
            "X = linear_sum_assignment(W, maximize=True)        (Kuhn-Munkres)",
            "return the pairs (i, j) of X with W[i, j] > 0"],
        "greedy": [
            "T = VarianceTracker(weekly totals o, groups)",
            "P = all feasible (request i, free driver j) pairs",
            "while P is not empty:",
            "    score_ij = u_ij - lambda * omega * T.delta_total(j, u_ij)   for every (i, j) in P",
            "    (i, j) = the pair with the largest score",
            "    if score_ij <= 0: stop",
            "    match i with j;  T.apply(j, u_ij)     (the penalties change after every pick)",
            "    remove every pair that uses i or j from P",
            f"lambda = {G['lam']};  omega from calibrate_omegas"],
        "reassign": [
            "base = Hungarian matching on u (feasible pairs with u > 0)",
            f"budget = {G['budget']} * (total value of base);  spent = 0",
            f"repeat up to {G['passes']} passes, while a pass moves something:",
            "    for each matched pair (i, j):",
            "        for each unused feasible driver j2 with u_ij2 > 0:",
            "            loss = max(u_ij - u_ij2, 0)",
            "            if spent + loss <= budget and",
            "               T.delta_total(j2, u_ij2) < T.delta_total(j, u_ij):",
            "                move i from j to j2;  spent += loss;  go to the next pair",
            "T.apply(j, u_ij) for every final pair      (T tracks weekly totals)"],
        "laf": [
            "w_ij = u_ij - lambda * omega * T.delta_total(j, u_ij)     for every pair at once",
            "       (+ V(d_i), a learned value of the drop-off zone, when a table is given;",
            "        FairFare trains none for LAF)",
            "X = Hungarian matching on w (feasible pairs with w > 0)",
            "keep the pairs of X with u_ij > 0;  T.apply(j, u_ij) for each",
            f"lambda = {G['lam']}"],
        "brp": _momaql(K, rate=False, forecast=False),
        "kang": _momaql(K, rate=False, forecast=True),
        "ours": _momaql(K, rate=True, forecast=True),
        "ours_hungarian": [
            "S[i, j] = FairFare's score of every feasible pair, computed once at the start",
            "          of the batch: u_ij - pay - access + gamma^k * V[p', d_i, b] - V[p, g_j, b]",
            "X = Hungarian matching on S over the feasible pairs (pairs with S <= 0 dropped)",
            "for each pair of X: update the pay-per-hour and busy-share trackers",
            "uses FairFare's trained table (ours.npz); no training of its own"],
        "nash_hours": [
            f"h_j = max(hours online so far, {G['nash_h']} h);  o_j = max(earned so far, 0)",
            f"kappa = {G['kappa']} * (all earnings / all hours of the drivers online so far)",
            "gain_ij = h_j * log(1 + u_ij / (o_j + kappa * h_j))",
            "X = Hungarian matching on gain over the feasible pairs with u_ij > 0",
            "return the pairs of X"],
        "maxmin_rate": [
            "for each request i, in arrival order:",
            "    C = free feasible drivers;  best = the largest u_ij over C",
            f"    E = the drivers j in C with u_ij > 0 and u_ij >= {G['keep']} * best",
            "    if E is empty: leave i unmatched",
            f"    j* = the driver in E with the lowest o_j / max(h_j, {G['mm_h']} h)   (tie: "
            "larger u)",
            "    match i with j*;  o_j* += u_ij*      (the next request in the batch sees it)"],
    }
    return P[algo]


# --------------------------------------------------------------------------
# worked-example tables (rows from build_learn)
# --------------------------------------------------------------------------
META = {"driver_id", "group", "chosen", "name", "group_name", "driver_col", "score_label"}
COLS = {
    "name": ("Driver", "text"), "group_name": ("Group", "text"), "place": ("Waiting at", "text"),
    "pickup_km": ("Pickup km", "km"), "pickup_min": ("Pickup min", "min"),
    "ride": ("Ride part", "money"), "deadhead_cost": ("Empty drive", "money"),
    "u": ("Value u", "money"), "value": ("Value u", "money"),
    "value_paper": ("Paper's value", "money"), "earned_week": ("Earned", "money"),
    "hours_week": ("Hours", "hours"), "rate": ("Pay per hour", "rate"),
    "vs_average_total": ("Total vs average", "money"), "busy_share": ("Busy share", "share"),
    "group_rate": ("Group pay per hour", "rate"), "rate_increase": ("Pay per hour +", "rate_plus"),
    "pay_within": ("Pay: within", "money"), "pay_between": ("Pay: between", "money"),
    "pay_penalty": ("Pay penalty", "money"), "access_penalty": ("Access penalty", "money"),
    "future": ("Future", "money"), "score": ("Score", "money"),
    "occupancy_slots": ("Slots k", "int"), "discount": ("gamma^k", "dec3"),
    "value_given_up": ("Value given up", "money"), "budget": ("Budget", "money"),
    "within_budget": ("Within budget", "bool"), "var_change_totals": ("dVar(totals)", "int_sep"),
    "lowers_variance": ("Lowers Var", "bool"), "hours_so_far": ("Hours h", "hours"),
    "earned_so_far": ("Earned o", "money"), "rate_so_far": ("Pay per hour", "rate"),
    "kappa": ("kappa", "rate2"), "gain_without_hours": ("Gain without h", "dec3"),
    "eligible": ("Eligible", "bool"), "budget_floor": ("Floor", "money"),
    "idle_hours": ("Idle hours", "hours"), "trip_value": ("Value u", "money"),
}
SCORE_EXTRAS = ("rate", "earned_so_far", "hours_so_far", "rate_so_far", "gain_without_hours",
                "eligible")


def _fmt(kind: str, v) -> str:
    if v is None:
        return ""
    if kind == "text":
        return str(v)
    if kind == "bool":
        return "yes" if v else "no"
    v = float(v)
    return {"money": lambda: money(v), "rate": lambda: per_hour(v),
            "rate2": lambda: per_hour(v, decimals=2),
            "rate_plus": lambda: "+" + per_hour(v, decimals=2),
            "km": lambda: fixed(v, 1), "min": lambda: fixed(v, 1), "hours": lambda: hrs(v),
            "share": lambda: pct(v), "int": lambda: str(int(round(v))),
            "int_sep": lambda: f"{v:,.0f}", "dec3": lambda: f"{v:.3f}",
            "num1": lambda: fixed(v, 1)}[kind]()


def step_table(algo: str, rows: list[dict]) -> dict | None:
    """Header, rows and highlights for one worked-example step."""
    if not rows:
        return None
    present = set().union(*[set(r) for r in rows])
    if "score" in present:                       # registry.explain rows
        cols = ["name", "group_name"] + (["pickup_km"] if algo == "nearest" else []) + ["u"]
        if algo in ("ours", "ours_hungarian"):
            cols += ["pay_within", "pay_between"]
        for k in ("pay_penalty", "access_penalty", "future"):
            if any(abs(float(r.get(k, 0.0))) > 1e-12 for r in rows):
                cols.append(k)
        cols += [k for k in SCORE_EXTRAS if k in present]
        if algo != "maxmin_rate":
            cols.append("score")
        get = {"u": lambda r: r.get("trip_value")}
    else:                                         # candidate rows
        # learn.py's value step puts the ride part in trip_value (next to the empty-drive
        # cost); elsewhere trip_value is the pair's value u
        tv = "ride" if "deadhead_cost" in present else "u"
        cols = ["name", "group_name"] + [tv if k == "trip_value" else k
                                         for k in rows[0] if k not in META]
        get = {tv: lambda r: r.get("trip_value")}
    kinds = {k: COLS[k][1] for k in cols}
    labels = {k: COLS[k][0] for k in cols}
    if algo == "nearest":
        kinds["score"], labels["score"] = "num1", "Score (minus km)"
    if algo == "nash_hours":
        kinds["score"], labels["score"] = "dec3", "Score (welfare gain)"
    if algo == "maxmin_rate" and "value_given_up" in cols:
        kinds["value_given_up"], labels["value_given_up"] = "share", "Below the best"
    out = []
    for r in rows:
        out.append([_fmt(kinds[k], get[k](r) if k in get else r.get(k)) for k in cols]
                   + ["yes" if r.get("chosen") else ""])
    header = [labels[k] for k in cols] + ["Picked"]
    widths = [1.25 if k == "name" else 1.15 if k in ("group_name", "place") else 1.0
              for k in cols] + [0.75]
    align = "".join("l" if kinds[k] in ("text", "bool") else "r" for k in cols) + "l"
    return {"header": header, "rows": out, "widths": widths, "align": align,
            "highlight": [i for i, r in enumerate(rows) if r.get("chosen")]}


# --------------------------------------------------------------------------
# offline results of one rule
# --------------------------------------------------------------------------
def _ranks(c, algo: str) -> tuple[int, int, int]:
    def rank(vals: dict, reverse: bool) -> int:
        order = sorted(vals, key=lambda a: vals[a], reverse=reverse)
        return order.index(algo) + 1

    ratio = {a: abs(c.value(a, "rate_ratio") - 1.0) for a in c.order}
    btw = {a: c.value(a, "rate_between") for a in c.order}
    val = {a: c.value(a, "total_value") for a in c.order}
    return rank(ratio, False), rank(btw, False), rank(val, True)


def results_table(S, algo: str) -> tuple[list[list[str]], str]:
    rows, ratios, shares = [], [], []
    for cid in S.city_order:
        c = S.cities[cid]
        if algo not in c.rows:
            continue
        nums = [fmt_metric(k, c.value(algo, k), c.cur) for k in RESULT_KEYS]
        share = c.value(algo, "total_value") / c.best("total_value")
        r1, r2, r3 = _ranks(c, algo)
        rows.append([c.name] + nums + [pct(share), f"{r1} / {r2} / {r3}"])
        ratios.append(c.value(algo, "rate_ratio"))
        shares.append(share)
    n = len(S.cities[S.city_order[0]].order)
    lo, hi = min(ratios), max(ratios)
    rng = f"{lo:.2f}" if f"{lo:.2f}" == f"{hi:.2f}" else f"{lo:.2f} to {hi:.2f}"
    srng = (pct(min(shares)) if pct(min(shares)) == pct(max(shares))
            else f"{pct(min(shares))} to {pct(max(shares))}")
    words = {1: "one", 2: "two", 3: "three", 4: "four"}
    text = (f"Across the {words.get(len(rows), str(len(rows)))} cities its PT/FT ratio is {rng} "
            f"and it keeps {srng} of the "
            f"highest total value any of the {n} rules reaches in that city. Ranks are out of "
            f"{n} (1 = best): ratio closest to 1.00, smallest between-group variance, highest "
            f"total value.")
    return rows, text


# --------------------------------------------------------------------------
# the part
# --------------------------------------------------------------------------
def write(doc: Doc, S, E: dict) -> list[dict]:
    K = constants(S)
    n = len(S.algos)
    words = {10: "ten", 11: "eleven", 12: "twelve", 13: "thirteen", 14: "fourteen"}
    doc.h1(f"3. The {words.get(n, str(n))} rules", "rules")
    doc.p(f"FairFare has {n} dispatch rules. They fall into four families: what ride apps do, "
          f"rules from the research literature (including the base paper), the thesis's "
          f"method, and rules new in FairFare. Each section below has the same parts: the "
          f"idea, the formula, pseudo-code, the worked example step by step, strengths and "
          f"weaknesses, where the rule comes from, and what it did in the three cities.")
    rows = []
    for a in S.algos:
        rows.append([a["name"], FAMILY.get(a["family"], a["family"]), FAIR_MEANS[a["id"]],
                     MATCHING[a["id"]], a["model"] or "no", ", ".join(a["gaps"]) or "none"])
    doc.table(["Rule", "Family", "Fair means", "Matching", "Learned table", "Gaps"], rows,
              widths=[2.3, 1.6, 2.4, 1.7, 0.9, 0.8], align="llllll", small=True,
              caption="The twelve rules at a glance")
    out = []
    for i, a in enumerate(S.algos, 1):
        la = S.learn_algo(a["id"])
        doc.h2(f"3.{i} {a['name']}", anchor=f"rule-{a['id']}", new_page=True, toc=True)
        doc.p(f"**{FAMILY.get(a['family'], a['family'])}** | code id `{a['id']}` | fair means: "
              f"{FAIR_MEANS[a['id']]} | matching: {MATCHING[a['id']]} | learned table: "
              f"{a['model'] or 'none'} | gaps: {', '.join(a['gaps']) or 'none'}", style="tag")
        doc.p(f"**In one line.** {a['short']}")
        doc.h3("Intuition")
        doc.p(la["how"])
        doc.h3("Formula")
        doc.formula([la["formula"]])
        doc.h3("Pseudo-code")
        pc = pseudo_code(a["id"], K)
        doc.code(pc)
        doc.h3("In the example: Friday 18:00, MG Road to Koramangala")
        doc.p(f"**{choice_sentence(a['name'], la['choice_name'])}**")
        for k, step in enumerate(la["steps"], 1):
            title = step["title"] if step["title"][-1:] in ".?!:" else step["title"] + "."
            doc.p(f"**Step {k}: {title}** {step['text']}")
            t = step_table(a["id"], step["rows"])
            if t is not None:
                doc.table(t["header"], t["rows"], widths=t["widths"], align=t["align"],
                          highlight=t["highlight"], small=True)
        if la.get("learned"):
            doc.p("The toy uses an untrained (zero) value table, so the future term is 0 here; "
                  "in the app the trained table adds it.", style="note")
        doc.p(f"**Verdict.** {la['verdict']}")
        pairs = list(zip_longest(la["strengths"], la["weaknesses"], fillvalue=""))
        doc.table(["Strengths", "Weaknesses"], [[s, w] for s, w in pairs], widths=[1, 1],
                  align="ll")
        doc.p(f"**Where it comes from.** {la['paper']}")
        doc.h3("Offline results")
        rows, text = results_table(S, a["id"])
        doc.table(["City", "PT/FT ratio", "Between-group var.", "Total value", "Service rate",
                   "Value vs best rule", "Ranks: ratio / between / value"], rows,
                  widths=[1.6, 1, 1.2, 1.2, 1, 1.1, 1.5], align="lrrrrrr", small=True)
        doc.p(text, style="note")
        out.append({"id": a["id"], "name": a["name"], "pseudo_code": pc,
                    "steps": len(la["steps"]), "choice": la["choice_name"]})
    return out
