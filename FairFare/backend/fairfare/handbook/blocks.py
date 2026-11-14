"""Part 2: the building blocks, each with a small example computed here.

The examples run research code on the Learn page's toy world
(``fairfare.algorithms.learn.toy_world()``): ``UtilityModel``,
``decompose_variance``, ``VarianceTracker``, ``calibrate_omegas``' formula,
the registry's policies, and ``scipy.optimize.linear_sum_assignment``. Where
a number also appears in a rule's own score, it is checked against it.
"""
from __future__ import annotations

import copy
import itertools
import math

import numpy as np

from ..algorithms import registry as R
from .model import Doc, fixed, g, hrs, join_and, km, money, pct, per_hour, short_name, sig

EPS = 1e-12


def _by_id(rows: list) -> dict:
    return {int(r["driver_id"]): r for r in rows}


def _bonus(x: float) -> str:
    return f"a bonus of {money(-x)}" if x < 0 else f"a penalty of {money(x)}"


def _agree(a: float, b: float, what: str, tol: float = 1e-6) -> None:
    if abs(float(a) - float(b)) > tol * max(1.0, abs(float(b))):
        raise RuntimeError(f"handbook: {what} disagree ({a} vs {b})")


# --------------------------------------------------------------------------
# the computations
# --------------------------------------------------------------------------
def compute_examples(S) -> dict:
    """Every building-block number. ``E['meta']`` is what the tests read."""
    from ltf.methods.base import VarianceTracker
    from ltf.metrics.fairness import decompose_variance
    from ltf.sim.env import SlotContext
    from scipy.optimize import linear_sum_assignment

    from ..algorithms import learn as LM
    from ..algorithms import new_policies as NP

    w, L = S.world, S.learn
    sit = L["situation"]
    cand = sit["candidates"]
    key = {c["key"]: c for c in cand}
    names = [c["name"] for c in cand]
    grp = np.array([c["group"] for c in cand])
    E: dict = {"cand": cand, "key": key, "fleet": sit["fleet"]}

    # -- utility: paper vs time-aware ----------------------------------------
    req = sit["request"]
    red = w.utility.assert_reduction(n=20000, seed=0)
    urows = []
    for c in cand:
        urows.append({"name": c["name"], "pickup_km": c["pickup_km"],
                      "ride_paper": req["trip_value_paper"],
                      "empty_paper": req["trip_value_paper"] - c["value_paper"],
                      "value_paper": c["value_paper"], "ride": c["trip_value"],
                      "empty": c["deadhead_cost"], "value": c["value"],
                      "change": c["value"] / c["value_paper"] - 1.0,
                      "pickup_min": c["pickup_min"], "trip_min": c["trip_min"],
                      "occ": c["occupancy_slots"]})
    E["utility"] = {"c": float(req["congestion"]), "f": float(req["fare_per_km"]),
                    "trip_km": float(req["trip_km"]), "trip_min": float(req["trip_min"]),
                    "tau_bar": float(w.utility_paper.travel_min(LM.PICKUP, LM.DROPOFF,
                                                                LM.PROFILE)),
                    "ride_paper": float(req["trip_value_paper"]),
                    "ride": float(req["trip_value"]), "rows": urows, "reduction": red,
                    "slot": int(w.cfg.time.slot_minutes), "n_cases": 20000}

    # -- variance and the law of total variance -----------------------------
    x = np.array([c["rate"] for c in cand], float)
    tot, win, btw = decompose_variance(x, grp)
    tr = VarianceTracker(x, grp)
    mean = float(x.mean())
    groups = []
    for gid in np.unique(grp):
        m = grp == gid
        share, gm, gv = float(m.mean()), float(x[m].mean()), float(x[m].var())
        groups.append({"group": int(gid), "name": LM.GROUP_NAMES[int(gid)],
                       "n": int(m.sum()), "N": len(x), "share": share, "mean": gm, "var": gv,
                       "within": share * gv, "between": share * (gm - mean) ** 2,
                       "members": [n for n, mm in zip(names, m) if mm]})
    E["variance"] = {
        "mean": mean, "total": float(tot), "within": float(win), "between": float(btw),
        "groups": groups,
        "drivers": [{"name": c["name"], "group_name": c["group_name"], "x": c["rate"],
                     "dev": c["rate"] - mean, "sq": (c["rate"] - mean) ** 2} for c in cand],
        "check": max(abs(tot - tr.total()), abs(win - tr.within()), abs(btw - tr.between()))}

    # -- the closed-form change in variance ---------------------------------
    xt = np.array([c["earned_week"] for c in cand], float)
    j = [c["key"] for c in cand].index("suresh")
    dx = float(key["suresh"]["value"])
    n3, s3 = len(xt), float(xt.sum())
    part_a = (2.0 * xt[j] * dx + dx * dx) / n3
    part_b = (2.0 * s3 * dx + dx * dx) / (n3 * n3)
    closed = part_a - part_b
    x2 = xt.copy()
    x2[j] += dx
    before, after = float(np.var(xt)), float(np.var(x2))
    _agree(closed, VarianceTracker(xt, grp).delta_total(j, dx), "closed form and tracker")
    lam, om_t = float(w.cfg.fairness.lambda_fair), float(w.omegas["omega_total"])
    grows = _by_id(LM.run_rule("greedy", w)[1])
    orows = _by_id(LM.run_rule("ours", w)[1])
    f = w.cfg.fairness
    trf = VarianceTracker(w.earned, w.group)
    trr = VarianceTracker(w.earned / w.hours, w.group)
    fleet_rows, rate_rows = [], []
    for col, gid in enumerate(w.candidates):
        gid = int(gid)
        u = float(w.ctx.utility[0, col])
        d = float(trf.delta_total(gid, u))
        fleet_rows.append({"name": w.names[gid], "total": float(w.earned[gid]), "u": u,
                           "dvar": d, "penalty": lam * om_t * d,
                           "policy": float(grows[gid]["pay_penalty"])})
        _agree(lam * om_t * d, grows[gid]["pay_penalty"], f"totals penalty of {w.names[gid]}")
        h = float(w.hours[gid])
        dxr = u / h
        dw = float(trr.delta_within(gid, dxr))
        db = float(trr.delta_total(gid, dxr)) - dw
        pw = float(f.omega_rate) * float(f.lambda_within) * dw
        pb = float(f.omega_rate) * float(f.lambda_between) * db
        _agree(pw, orows[gid]["pay_within"], f"within part of {w.names[gid]}")
        _agree(pb, orows[gid]["pay_between"], f"between part of {w.names[gid]}")
        rate_rows.append({"name": w.names[gid], "hours": h, "u": u, "dx": dxr, "dw": dw,
                          "db": db, "pw": pw, "pb": pb,
                          "pay": float(orows[gid]["pay_penalty"]),
                          "group_name": LM.GROUP_NAMES[int(w.group[gid])]})
    E["delta"] = {"x": xt.tolist(), "j": j, "dx": dx, "n": n3, "S": s3, "xj": float(xt[j]),
                  "A": part_a, "B": part_b, "closed": closed, "before": before,
                  "after": after, "brute": after - before, "mean": float(xt.mean()),
                  "fleet": fleet_rows, "rate": rate_rows, "lam": lam, "omega": om_t,
                  "omega_rate": float(f.omega_rate), "lam_w": float(f.lambda_within),
                  "lam_b": float(f.lambda_between), "n_fleet": int(w.n)}

    # -- omega ----------------------------------------------------------------
    res = w.result
    ua = np.abs(np.asarray(res.assign_utility, float))
    mean_u, n = float(ua.mean()), len(res.cum_utility)
    o = np.asarray(res.cum_utility, float)
    hh = np.maximum(np.asarray(res.online_hours, float), EPS)
    online = np.maximum(np.asarray(res.online_slots, float), 1.0)
    occ = np.asarray(res.assign_occupancy, float)
    nu = np.asarray(res.busy_slots, float) / online
    terms = [("omega_total", float(np.mean(np.abs(o))), mean_u),
             ("omega_rate", float(np.mean(np.abs(o / hh))), mean_u / float(np.mean(hh))),
             ("omega_util", float(np.mean(np.abs(nu))), float(np.mean(occ)) / float(np.mean(online)))]
    orow, by_hand = {}, {}
    for k, mx, d in terms:
        typical = 2.0 * mx * d / n
        by_hand[k] = mean_u / typical
        orow[k] = {"mean_x": mx, "dx": d, "typical": typical, "omega": by_hand[k]}
    E["omega"] = {"mean_u": mean_u, "n": n, "trips": int(len(ua)), "rows": orow,
                  "by_hand": by_hand, "calibrated": {k: float(v) for k, v in w.omegas.items()},
                  "paper": float(S.cfg.fairness.omega), "mean_h": float(np.mean(hh)),
                  "mean_occ": float(np.mean(occ)), "mean_online": float(np.mean(online))}
    for k in by_hand:
        _agree(by_hand[k], w.omegas[k], k, 1e-9)

    # -- MOMAQL table and the TD demo --------------------------------------
    td = L["td_demo"]
    st = {s["id"]: s for s in td["states"]}
    shape = R.new_momaql("ours", w.cfg, 1).V.shape
    E["td"] = {"demo": td, "k1": int(st["s1"]["k"]),
               "d1": float(td["gamma"]) ** max(int(st["s1"]["k"]), 1),
               "profiles": int(shape[0]), "buckets": int(shape[2]),
               "rate_bands": int(w.cfg.rl.n_rate_buckets),
               "util_bands": int(w.cfg.rl.n_util_buckets)}

    # -- greedy vs Hungarian, 3 x 3 --------------------------------------------
    u3 = np.array([[100.0, 90.0, 10.0], [90.0, 10.0, 10.0], [10.0, 10.0, 80.0]])
    ctx = SlotContext(
        t=LM.NOW_SLOT, profile=LM.PROFILE, req_idx=np.arange(3), req_o=np.zeros(3, np.int32),
        req_d=np.ones(3, np.int32), drv_idx=np.arange(3), drv_node=np.zeros(3, np.int32),
        utility=u3, occupancy=np.full((3, 3), 4, np.int32), feasible=np.ones((3, 3), bool),
        cum_utility=w.earned.copy(), busy_slots=np.zeros(w.n, np.int32),
        online_so_far=w.ctx.online_so_far.copy(), n_trips=w.trips.copy(),
        group=w.group.copy(), online_total=w.ctx.online_total.copy())
    pol_pairs = {}
    for algo in ("greedy_eff", "hungarian"):
        pol = R.make_policy(algo, w.cfg, w.scenario)
        pol.reset(w.scenario)
        pol_pairs[algo] = sorted((int(a), int(b)) for a, b in pol.assign(copy.deepcopy(ctx)))
    free_r, free_d, order = set(range(3)), set(range(3)), []
    while free_r and free_d:
        i, jj = max(((i, jj) for i in sorted(free_r) for jj in sorted(free_d)),
                    key=lambda q: u3[q])
        if u3[i, jj] <= 0:
            break
        order.append((i, jj))
        free_r.discard(i)
        free_d.discard(jj)
    ri, ci = linear_sum_assignment(u3, maximize=True)
    scipy_pairs = sorted(zip(ri.tolist(), ci.tolist()))
    perms = [(perm, float(sum(u3[i, perm[i]] for i in range(3))))
             for perm in itertools.permutations(range(3))]
    if sorted(order) != pol_pairs["greedy_eff"] or scipy_pairs != pol_pairs["hungarian"]:
        raise RuntimeError("handbook: matching example disagrees with the registry policies")
    E["matching"] = {"u": u3, "order": order, "greedy_total": float(sum(u3[q] for q in order)),
                     "scipy_pairs": scipy_pairs,
                     "scipy_total": float(u3[ri, ci].sum()), "perms": perms,
                     "policy_pairs": pol_pairs,
                     "requests": ["Request A", "Request B", "Request C"],
                     "drivers": ["Driver 1", "Driver 2", "Driver 3"]}

    # -- Nash -------------------------------------------------------------------
    _, nrows, nchoice = LM.run_rule("nash_hours", w)
    nb = _by_id(nrows)
    kappa = float(nrows[0]["kappa"])
    nash = []
    for c in cand:
        r = nb[c["id"]]
        oo, h, u = float(r["earned_so_far"]), float(r["hours_so_far"]), float(r["utility"])
        nash.append({"name": c["name"], "group_name": c["group_name"], "o": oo, "h": h,
                     "rate": oo / h, "u": u,
                     "d_rates": math.log((oo + u) / h) - math.log(oo / h),
                     "d_totals": math.log(oo + u) - math.log(oo),
                     "gain": float(r["score"]), "gain_no_h": float(r["gain_without_hours"]),
                     "approx": u / (oo / h + kappa), "chosen": c["id"] == nchoice})
    E["nash"] = {"rows": nash, "kappa": kappa, "kappa_share": float(NP.KAPPA_SHARE),
                 "fleet_rate": float(sit["fleet"]["fleet_rate"]),
                 "lhs": float(np.sum(np.log(w.earned / w.hours))),
                 "rhs": float(np.sum(np.log(w.earned)) - np.sum(np.log(w.hours))),
                 "n": int(w.n)}

    # -- max-min ----------------------------------------------------------------
    _, mrows, mchoice = LM.run_rule("maxmin_rate", w)
    mb = _by_id(mrows)
    best = max(float(r["utility"]) for r in mrows)
    mm = []
    for c in cand:
        r = mb[c["id"]]
        mm.append({"name": c["name"], "group_name": c["group_name"], "u": float(r["utility"]),
                   "eligible": bool(r["eligible"]), "rate": float(r["rate_so_far"]),
                   "below": 1.0 - float(r["utility"]) / best, "chosen": c["id"] == mchoice})
    pos = [c for c in cand if c["value"] > 0]
    E["maxmin"] = {"rows": mm, "best": best, "floor": float(mrows[0]["budget_floor"]),
                   "keep": 1.0 - float(NP.VALUE_BUDGET), "budget": float(NP.VALUE_BUDGET),
                   "no_budget": min(pos, key=lambda c: c["rate"]) if pos else None,
                   "best_name": next(m["name"] for m in mm if m["u"] == best)}

    E["meta"] = {
        "matching": {"greedy_total": E["matching"]["greedy_total"],
                     "hungarian_total": float(sum(u3[q] for q in pol_pairs["hungarian"])),
                     "scipy_total": E["matching"]["scipy_total"],
                     "all_totals": [t for _, t in perms]},
        "variance": {"total": float(tot), "within": float(win), "between": float(btw)},
        "delta": {"closed_form": float(closed), "brute_force": float(after - before)},
        "nash": {"sum_log_rates": E["nash"]["lhs"],
                 "sum_log_totals_minus_hours": E["nash"]["rhs"]},
        "omega": {"by_hand": dict(by_hand), "calibrated": dict(E["omega"]["calibrated"])},
    }
    return E


# --------------------------------------------------------------------------
# the section
# --------------------------------------------------------------------------
def _pairs_text(pairs, M) -> str:
    return ", ".join(f"{M['requests'][i][-1]}-{M['drivers'][j][-1]}" for i, j in sorted(pairs))


def write(doc: Doc, S, E: dict) -> None:
    w, L = S.world, S.learn
    concept = {c["id"]: c for c in L["concepts"]}
    fl = E["fleet"]
    key = E["key"]
    ram, sur, moh = key["ramesh"], key["suresh"], key["mohan"]
    f = w.cfg.fairness

    doc.h1("2. Building blocks", "blocks")
    doc.p("Every rule is put together from a few ideas. Each idea below has a small example. "
          "The examples are computed with the research code when this handbook is built, and "
          "where a number also appears in a rule's own score, the two are checked against "
          "each other.")

    # 2.1 utility -------------------------------------------------------------
    U = E["utility"]
    doc.h2("2.1 Utility: what a trip is worth (Gap 1a)", toc=True)
    doc.p(concept["utility"]["text"])
    doc.formula(concept["utility"]["formula"])
    rows = [[r["name"], fixed(r["pickup_km"], 1), money(r["ride_paper"]),
             money(r["empty_paper"]), money(r["value_paper"]), money(r["ride"]),
             money(r["empty"]), money(r["value"]), pct(r["change"])] for r in U["rows"]]
    doc.table(["Driver", "Pickup km", "Paper: ride", "Paper: empty drive", "Paper: value",
               "Traffic: ride", "Traffic: empty drive", "Traffic: value", "Change"], rows,
              widths=[1.3, 1, 1.1, 1.2, 1.1, 1.1, 1.2, 1.1, 0.9],
              caption=f"The example at 18:00, c = {U['c']:.1f} (₹{g(U['f'])} per km)", small=True)
    far = max(U["rows"], key=lambda r: r["pickup_km"])
    near = min(U["rows"], key=lambda r: r["pickup_km"])
    doc.p(f"The ride is {km(U['trip_km'])}: {money(U['ride_paper'])} in the paper's formula and "
          f"{money(U['ride_paper'])} / {U['c']:.1f} = {money(U['ride'])} when the roads are "
          f"{U['c']:.1f}x slower than usual (the ride takes {fixed(U['trip_min'], 1)} minutes "
          f"against {fixed(U['tau_bar'], 1)} on average, and {fixed(U['trip_min'], 1)} / "
          f"{fixed(U['tau_bar'], 1)} = {U['trip_min'] / U['tau_bar']:.2f}). The empty drive costs "
          f"{U['c']:.1f} times more in traffic, so the farther the driver, the more he loses: "
          f"{far['name']} ({km(far['pickup_km'])} away) loses {pct(-far['change'])} of his "
          f"value, {near['name']} ({km(near['pickup_km'])}) only {pct(-near['change'])}.")
    occ = "; ".join(f"{r['name']} {fixed(r['pickup_min'], 1)} + {fixed(r['trip_min'], 1)} = "
                    f"{fixed(r['pickup_min'] + r['trip_min'], 1)} min, {r['occ']} slots"
                    for r in U["rows"])
    doc.p(f"Time also decides how long a driver is busy. Occupancy is k = ceil((pickup minutes "
          f"+ ride minutes) / {U['slot']}) slots, at least 1: {occ}. The paper has no such "
          f"number, because its drivers are never busy.")
    red = U["reduction"]
    diff = red["max_abs_utility_diff"]
    doc.p(f"Check: with c = 1 on every road the two formulas give the same value. The research "
          f"self-check UtilityModel.assert_reduction() draws {U['n_cases']:,} random (driver, "
          f"pickup, drop-off, hour) cases on the toy map: the largest difference is "
          f"{'0' if diff == 0 else f'{diff:.1e}'} in value and {red['max_abs_slot_diff']} in "
          f"slots. With the toy's real traffic the two differ by "
          f"{money(red['mean_abs_diff_vs_real_congestion'])} on average over the same cases.")
    doc.box("Remember", [
        "Paper: value = f x ride km - f x empty km. No time anywhere.",
        "Time-aware: the ride is divided by c and the empty drive multiplied by c, so traffic "
        "always hurts the driver, and hurts a far-away driver most.",
        "c = 1 gives back the paper's value exactly (the reduction check).",
    ])

    # 2.2 variance --------------------------------------------------------------
    V = E["variance"]
    doc.h2("2.2 Variance and the law of total variance", toc=True)
    doc.p(concept["variance"]["text"])
    doc.formula(concept["variance"]["formula"])
    doc.p("A small example to do by hand: the pay per hour of the three free drivers.")
    rows = [[d["name"], d["group_name"], per_hour(d["x"]), fixed(d["dev"], 2),
             fixed(d["sq"], 2)] for d in V["drivers"]]
    rows.append(["Average", "", per_hour(V["mean"]), "0.00", fixed(V["total"], 2)])
    doc.table(["Driver", "Group", "Pay per hour x", "x - mean", "(x - mean)^2"], rows,
              widths=[1.3, 1.2, 1.3, 1.1, 1.3], align="llrrr",
              caption="Step 1: the variance is the average of the last column")
    rows = [[gr["name"], join_and(gr["members"]), f"{gr['n']}/{gr['N']}",
             per_hour(gr["mean"], decimals=2), fixed(gr["var"], 2), fixed(gr["within"], 2),
             fixed(gr["between"], 2)] for gr in V["groups"]]
    rows.append(["Sum", "", "1", "", "", fixed(V["within"], 2), fixed(V["between"], 2)])
    doc.table(["Group", "Drivers", "Share w_g", "Group mean", "Group variance",
               "Within: w_g x group variance", "Between: w_g x (group mean - mean)^2"], rows,
              widths=[1.1, 1.5, 0.9, 1.1, 1.1, 1.5, 1.8], align="llrrrrr",
              caption="Step 2: split it by group")
    tf = fl["rate_var"]
    doc.p(f"Within = {fixed(V['within'], 2)}, between = {fixed(V['between'], 2)}, and "
          f"{fixed(V['within'], 2)} + {fixed(V['between'], 2)} = {fixed(V['total'], 2)}, the "
          f"variance from step 1. In these three drivers the gap between the groups is "
          f"{pct(V['between'] / V['total'])} of the variance; in the whole toy fleet of "
          f"{fl['n_drivers']} it is {pct(fl['rate_between'] / tf)}.")
    doc.p(f"Check: decompose_variance (ltf.metrics.fairness) and VarianceTracker "
          f"(ltf.methods.base) give the same three numbers; the largest difference is "
          f"{V['check']:.1e}.")
    doc.box("Remember", [
        "Var = within + between, exactly (the law of total variance).",
        "Within: how spread out drivers are inside their own group. Between: how far the "
        "group averages are from the overall average.",
        f"FairFare weights the two parts separately: lambda_w = {g(f.lambda_within)}, "
        f"lambda_b = {g(f.lambda_between)}.",
    ])

    # 2.3 closed form -----------------------------------------------------------
    D = E["delta"]
    doc.h2("2.3 The change in variance in closed form", toc=True)
    doc.p("Every fairness penalty asks the same question: by how much would a variance change "
          "if driver j earned dx more? Recomputing the variance over all n drivers for every "
          "candidate pair would be slow. The research class VarianceTracker keeps two running "
          "sums, S = sum of x and Q = sum of x^2 (also per group), and answers in constant "
          "time with VarianceTracker.delta_total.")
    doc.formula(["Var  = Q / n - (S / n)^2",
                 "after x_j -> x_j + dx:   Q' = Q + 2 * x_j * dx + dx^2,   S' = S + dx",
                 "dVar = (2 * x_j * dx + dx^2) / n  -  (2 * S * dx + dx^2) / n^2"])
    tot_txt = join_and([money(v) for v in D["x"]])
    nm = E["cand"][D["j"]]["name"]
    doc.p(f"Example: the three drivers' weekly totals are {tot_txt}, so n = {D['n']} and "
          f"S = {money(D['S'])}. Give {nm} this trip, dx = {money(D['dx'])}:")
    doc.formula([
        f"first part  = (2 x {D['xj']:,.0f} x {D['dx']:.2f} + {D['dx']:.2f}^2) / {D['n']}"
        f"  = {D['A']:,.2f}",
        f"second part = (2 x {D['S']:,.0f} x {D['dx']:.2f} + {D['dx']:.2f}^2) / {D['n'] ** 2}"
        f"  = {D['B']:,.2f}",
        f"dVar        = {D['A']:,.2f} - {D['B']:,.2f}  = {D['closed']:,.2f}"])
    side = "below" if D["xj"] < D["mean"] else "above"
    doc.p(f"Brute force agrees: the variance is {D['before']:,.2f} before and {D['after']:,.2f} "
          f"after, a change of {D['brute']:,.2f}. It {'falls' if D['brute'] < 0 else 'rises'} "
          f"because {nm}'s total is {side} the average ({money(D['mean'])}).")
    doc.p(f"On the whole toy fleet of {D['n_fleet']} the same formula gives the paper's fairness "
          f"penalty, lambda x omega x dVar(weekly totals), with lambda = {g(D['lam'])} and "
          f"omega = {sig(D['omega'])} (section 2.4 explains omega). The last column is what the "
          f"rule itself computes (registry.explain on Greedy with the paper's fairness):")
    doc.table(["Driver", "Weekly total", "Value u", "dVar(totals)", "lambda x omega x dVar",
               "The rule's penalty"],
              [[r["name"], money(r["total"]), money(r["u"]), f"{r['dvar']:,.0f}",
                money(r["penalty"]), money(r["policy"])] for r in D["fleet"]],
              widths=[1.2, 1.2, 1.1, 1.3, 1.6, 1.4])
    doc.p("FairFare (Gap 1b) applies the same machinery to pay per hour. A trip worth u raises "
          "driver j's pay per hour by dx = u / H_j, and the change is split into a within-group "
          "part (delta_within) and a between-group part (delta_total - delta_within):")
    doc.table(["Driver", "Hours H", "dx = u / H", "dVar within", "dVar between",
               f"x omega_rate x lambda_w", f"x omega_rate x lambda_b", "FairFare's pay penalty"],
              [[r["name"], hrs(r["hours"]), "+" + per_hour(r["dx"], decimals=2),
                fixed(r["dw"], 3), fixed(r["db"], 3), money(r["pw"]), money(r["pb"]),
                money(r["pay"])] for r in D["rate"]],
              widths=[1.1, 0.9, 1.1, 1.0, 1.1, 1.4, 1.4, 1.4], small=True,
              note=f"omega_rate = {sig(D['omega_rate'])}, lambda_w = {g(D['lam_w'])}, "
                   f"lambda_b = {g(D['lam_b'])}. The two money columns add up to the last one.")
    rr = {r["name"]: r for r in D["rate"]}
    rs, rm = rr[sur["name"]], rr[ram["name"]]
    doc.p(f"The same trip raises {sur['name']}'s pay per hour by {per_hour(rs['dx'], decimals=2)} "
          f"but {ram['name']}'s by only {per_hour(rm['dx'], decimals=2)}, because it is spread "
          f"over {hrs(rs['hours'])} instead of {hrs(rm['hours'])}. Part-timers already earn more "
          f"per hour ({per_hour(fl['rate_pt'])} against {per_hour(fl['rate_ft'])}), so the "
          f"between-group part is {_bonus(rs['pb'])} for {sur['name']} and {_bonus(rm['pb'])} "
          f"for {ram['name']}.")
    doc.box("Remember", [
        "dVar needs only S, Q, x_j and dx: constant time for each candidate pair.",
        "A driver below the average who gains dx > 0 lowers the variance, so the penalty is "
        "negative: a bonus.",
        "FairFare's dx is u / H, so the same trip moves a part-timer's pay per hour much more.",
    ])

    # 2.4 omega -------------------------------------------------------------------
    O = E["omega"]
    rw = O["rows"]
    doc.h2("2.4 Omega: putting fairness on the money scale", toc=True)
    doc.p(concept["omega"]["text"])
    doc.formula([concept["omega"]["formula"],
                 "typical dVar of one trip ~ 2 * mean|x| * dx / n,   so   omega_x * typical dVar"
                 " ~ mean|u|"])
    doc.p(f"The toy week behind the example has {O['trips']} trips with an average value "
          f"mean|u| = {money(O['mean_u'])}, and n = {O['n']} drivers. The three omegas by hand:")
    t, r_, u_ = rw["omega_total"], rw["omega_rate"], rw["omega_util"]
    doc.table(["", "omega_total", "omega_rate", "omega_util"], [
        ["Fairness quantity x", "weekly total o", "pay per hour o / H", "busy share"],
        ["mean|x|", money(t["mean_x"]), per_hour(r_["mean_x"], decimals=2), pct(u_["mean_x"], 1)],
        ["Typical change dx of one trip", f"{money(t['dx'])} (= mean|u|)",
         f"{per_hour(r_['dx'], decimals=2)} (mean|u| / mean H, mean H = {hrs(O['mean_h'])})",
         f"{fixed(u_['dx'], 4)} (mean slots {O['mean_occ']:.2f} / mean online slots "
         f"{O['mean_online']:.1f})"],
        ["Typical dVar = 2 x mean|x| x dx / n", sig(t["typical"]), sig(r_["typical"]),
         sig(u_["typical"], 3)],
        ["omega = mean|u| / typical dVar", sig(t["omega"]), sig(r_["omega"]), sig(u_["omega"])],
        ["calibrate_omegas (research code)", sig(O["calibrated"]["omega_total"]),
         sig(O["calibrated"]["omega_rate"]), sig(O["calibrated"]["omega_util"])],
    ], widths=[1.9, 1.3, 1.9, 2.0], align="lrrr", small=True)
    doc.p(f"So one typical trip changes Var(weekly totals) by about {sig(t['typical'])} squared "
          f"rupees, and omega_total = {money(O['mean_u'])} / {sig(t['typical'])} = "
          f"{sig(t['omega'])} turns that back into {money(O['mean_u'])}, the size of a typical "
          f"trip's value. lambda then sets the trade-off; lambda = {g(f.lambda_fair)} means "
          f"'as important as value'.")
    rows, ratio = [], []
    for cid in S.city_order:
        c = S.cities[cid]
        if c.omegas is None:
            continue
        rows.append([c.name, sig(c.omegas["omega_total"]), sig(c.omegas["omega_rate"]),
                     sig(c.omegas["omega_util"]), c.omegas.get("calibrated_on", "")])
        ratio.append(f"{O['paper'] / c.omegas['omega_total']:.1f} times {c.name}'s")
    rows.append(["Kang et al. (fixed)", g(O["paper"]), "not used", "not used", "fixed by hand"])
    doc.table(["City", "omega_total", "omega_rate", "omega_util", "Calibrated on"], rows,
              widths=[1.6, 1.1, 1.1, 1.2, 2.4], align="lrrrl",
              caption="The omegas FairFare uses in each city (data/models/<city>/omegas.json)")
    doc.p(f"The paper's fixed omega = {g(O['paper'])} is {join_and(ratio)} calibrated "
          f"omega_total. Fleet size, the length of the week and the currency all change the "
          f"size of a variance, so no single number fits.")
    doc.box("Remember", [
        "A variance is in squared money; omega converts it to money.",
        "omega = mean|u| / (typical dVar of one trip), measured on an efficiency-only warm-up "
        "week.",
        f"A fixed omega (the paper's {g(O['paper'])}) does not carry over between fleets, "
        f"weeks or currencies.",
    ])

    # 2.5 MOMAQL --------------------------------------------------------------------
    T = E["td"]
    td = T["demo"]
    rl = w.cfg.rl
    occs = sorted({c["occupancy_slots"] for c in E["cand"]})
    doc.h2("2.5 The MOMAQL value table and the TD update", toc=True)
    doc.p(concept["value_table"]["text"])
    doc.p(f"The state is s = (time profile p, zone, deficit bucket b). There are {T['profiles']} "
          f"profiles (weekday or weekend, times 24 hours) and {T['buckets']} buckets: the "
          f"driver's pay deficit in {T['rate_bands']} bands times the busy-share deficit in "
          f"{T['util_bands']} bands. A band is a range of the driver's z-score against the "
          f"fleet, from far behind to far ahead. The buckets let the table learn that helping "
          f"a driver who is behind pays off later.")
    doc.formula([
        "score(i, j) = r_ij + gamma^k * V(s') - V(s)",
        "s  = (p, g_j, b): the driver's state now;   s' = (p', d_i, b): after the trip",
        "r_ij = u_ij - penalties      (the rule's fairness terms)",
        "k    = slots the trip takes (empty drive + ride), at least 1",
        f"p'   = the profile when j is free: hour + max(1, floor(k * {w.cfg.time.slot_minutes} / "
        f"60)), same day type",
        "TD update:  V(s) <- V(s) + alpha * (r_ij + gamma^k * V(s') - V(s))"])
    lo, hi = occs[0], occs[-1]
    doc.p(f"alpha = {g(rl.alpha)} and gamma = {g(rl.gamma)}. The discount is gamma^k, not gamma: "
          f"a trip that keeps the driver busy for k slots pushes everything after it k slots "
          f"into the future. In the example a {lo}-slot trip keeps gamma^{lo} = "
          f"{rl.gamma ** lo:.3f} of the next state's value and a {hi}-slot trip "
          f"gamma^{hi} = {rl.gamma ** hi:.3f}.")
    n_ep = max(it["episode"] for it in td["iterations"])
    doc.h3(f"TD demo: {len(td['states'])} states, {n_ep} episodes")
    doc.p(td["text"])
    doc.table(["Episode", "State", "V before", "Reward r", "k", "gamma^k", "V(s')",
               "Target r + gamma^k V(s')", "TD error", "V after"],
              [[str(it["episode"]), it["state"], fixed(it["v_before"]), fixed(it["reward"]),
                str(it["k"]), f"{it['discount']:.3f}", fixed(it["v_next"]), fixed(it["target"]),
                fixed(it["td_error"]), fixed(it["v_after"])] for it in td["iterations"]],
              widths=[0.8, 0.7, 1, 1, 0.5, 0.9, 0.9, 1.4, 1, 1], align="rlrrrrrrrr", small=True,
              caption=f"The real MOMAQL update (agent.assign with learn=True), values in "
                      f"rupees, alpha = {g(td['alpha'])}, gamma = {g(td['gamma'])}")
    st = {s["id"]: s for s in td["states"]}
    fx, fin = td["fixed_point"], td["final"]
    doc.p(f"Where it ends: s2 has no future, so V(s2) tends to its reward, {money(st['s2']['reward'])}. "
          f"s1 is worth its own reward plus the discounted s2: V(s1) = "
          f"{money(st['s1']['reward'])} + {T['d1']:.3f} x {money(fx['s2'])} = {money(fx['s1'])}. "
          f"Each update closes alpha = {pct(td['alpha'])} of the gap, so after {n_ep} episodes "
          f"the values are only {money(fin['s1'])} and {money(fin['s2'])}.")
    doc.h3("The trained tables in the three cities")
    eps = sorted({m["episodes"] for c in S.cities.values() for m in c.models.values()})
    doc.p(f"Each learned rule is trained for {join_and([str(e) for e in eps])} episodes. An "
          f"episode replays the training week (and, for Kang et al. and FairFare, a forecast "
          f"week) with epsilon-greedy exploration: with probability epsilon a random pair is "
          f"taken instead of the best one, and epsilon falls from {g(rl.epsilon_start)} to "
          f"{g(rl.epsilon_end)} over the first {rl.epsilon_decay_episodes} episodes. A state "
          f"that is never visited keeps the value 0.")
    rows = []
    for cid in S.city_order:
        c = S.cities[cid]
        for a in ("brp", "kang", "ours"):
            m = c.models.get(a)
            if m is None:
                continue
            hist = m.get("utility_history") or [float("nan")]
            rows.append([c.name, short_name(S.algo(a)["name"]),
                         str(m["episodes"]), f"{m['states_visited']:,} of {m['states_total']:,}",
                         pct(m["states_visited"] / m["states_total"]),
                         " + ".join("forecast week" if "forecast" in x else x
                                    for x in m["trained_on"]),
                         money(hist[0], c.cur, 0), money(hist[-1], c.cur, 0)])
    doc.table(["City", "Rule", "Episodes", "States with a value", "Share", "Trained on",
               "Value, first episode", "Value, last episode"], rows,
              widths=[1.3, 1.5, 0.95, 1.6, 0.7, 1.85, 1.2, 1.2], align="llrrrlrr", small=True,
              caption="The trained tables (data/models/<city>/<rule>.json)",
              note="Training value is the total value of one episode, summed over the weeks "
                   "the rule trains on, in each city's money.")
    doc.box("Remember", [
        "V[profile, zone, bucket] says what it is worth to be there at that time.",
        "score = value - penalties + gamma^k x V(after) - V(now).",
        "TD: move V(now) a step alpha towards r + gamma^k x V(after).",
    ])

    # 2.6 matching ---------------------------------------------------------------------
    M = E["matching"]
    u3 = M["u"]
    doc.h2("2.6 Greedy vs Hungarian matching", toc=True)
    doc.p(concept["matching"]["text"])
    nr, nd = u3.shape
    doc.p(f"A {nr} x {nd} example where the difference is larger: {nr} requests and {nd} free "
          f"drivers; each cell is the value of that pair:")
    doc.table([""] + M["drivers"],
              [[M["requests"][i]] + [money(u3[i, j_]) for j_ in range(3)] for i in range(3)],
              widths=[1.4, 1, 1, 1], caption="Values u_ij")
    steps = [f"Largest value left: {M['requests'][i]} with {M['drivers'][j_]} "
             f"({money(u3[i, j_])})." for i, j_ in M["order"]]
    steps.append(f"Greedy's total: {money(M['greedy_total'])}.")
    doc.p("Greedy, step by step:")
    doc.numbered(steps)
    best = max(t for _, t in M["perms"])
    rows = []
    for perm, tot_ in M["perms"]:
        pairs = [(i, perm[i]) for i in range(3)]
        note = []
        if sorted(pairs) == sorted(M["order"]):
            note.append("greedy")
        if tot_ == best:
            note.append("best total")
        rows.append([_pairs_text(pairs, M), money(tot_), ", ".join(note)])
    doc.table(["Matching (request-driver)", "Total value", "Note"], rows, widths=[2, 1, 1.4],
              align="lrl", caption=f"All {len(rows)} ways to match {nr} requests with {nd} "
                                   f"drivers")
    hp = M["policy_pairs"]["hungarian"]
    doc.p(f"scipy.optimize.linear_sum_assignment(u, maximize=True) returns "
          f"{_pairs_text(M['scipy_pairs'], M)} with total {money(M['scipy_total'])}, the best of "
          f"the {len(rows)}. The registry's {S.algo('hungarian')['name']} (hungarian) returns the same "
          f"pairs, and {S.algo('greedy_eff')['name']} (greedy_eff) gets greedy's "
          f"{money(M['greedy_total'])}, {pct(1 - M['greedy_total'] / M['scipy_total'])} less.")
    i0, j0 = M["order"][0]
    opt = dict(M["scipy_pairs"])
    inv = {b: a for a, b in M["scipy_pairs"]}
    gre = dict(M["order"])
    i1 = inv[j0]
    if i1 != i0:
        doc.p(f"Why greedy loses: its first pick, {M['requests'][i0]} with {M['drivers'][j0]}, "
              f"takes the driver that {M['requests'][i1]} needs. The best matching gives up "
              f"{money(u3[i0, j0] - u3[i0, opt[i0]])} on {M['requests'][i0]} to gain "
              f"{money(u3[i1, j0] - u3[i1, gre[i1]])} on {M['requests'][i1]}.")
    doc.p("In FairFare's matching code, pairs that may not be matched (infeasible, or worth "
          "nothing) get weight 0 and are dropped after the solve. That gives the best total, "
          "not the largest number of pairs.")
    doc.box("Remember", [
        "Greedy: the best single pair first, then the best of what is left. Fast; can miss "
        "the best total.",
        "Hungarian (Kuhn-Munkres): the best total for the whole batch "
        "(scipy's linear_sum_assignment).",
        "With one request the two always agree.",
    ])

    # 2.7 Nash ------------------------------------------------------------------------
    N = E["nash"]
    doc.h2("2.7 Hours-weighted Nash welfare", toc=True)
    doc.p(concept["nash"]["text"])
    doc.formula(concept["nash"]["formula"])
    doc.p(f"kappa is {pct(N['kappa_share'])} of the fleet's pay per hour so far: "
          f"{g(N['kappa_share'])} x {per_hour(N['fleet_rate'], decimals=2)} = "
          f"{per_hour(N['kappa'], decimals=2)}. The table scores the same trip three ways:")
    doc.table(["Driver", "Hours h", "Earned o", "Pay per hour", "Value u",
               "No weights, on rates", "No weights, on totals", "No weights, with kappa",
               "Hours-weighted gain"],
              [[r["name"], hrs(r["h"]), money(r["o"]), per_hour(r["rate"]), money(r["u"]),
                fixed(r["d_rates"], 4), fixed(r["d_totals"], 4), fixed(r["gain_no_h"], 4),
                fixed(r["gain"], 3)] for r in N["rows"]],
              widths=[1.1, 0.8, 1, 1, 0.9, 1.2, 1.2, 1.2, 1.2],
              highlight=[i for i, r in enumerate(N["rows"]) if r["chosen"]], small=True,
              note="On rates: log((o + u) / h) - log(o / h). On totals: log(o + u) - log(o). With "
                   "kappa: log(1 + u / (o + kappa x h)), the Learn text's unweighted gain. "
                   "Hours-weighted: h times that, the rule's score.")
    unw = max(N["rows"], key=lambda r: r["d_rates"])
    unk = max(N["rows"], key=lambda r: r["gain_no_h"])
    wtd = max(N["rows"], key=lambda r: r["gain"])
    others = [r for r in N["rows"] if r is not wtd]
    second = max(others, key=lambda r: r["gain"])
    doc.p(f"The first two unweighted columns are identical, because log((o + u) / H) - "
          f"log(o / H) = log(1 + u / o) whatever H is. They follow the weekly total and would "
          f"favour {unw['name']}; "
          + ("adding kappa (third column) does not change that. " if unk is unw else
             f"adding kappa (third column) moves it to {unk['name']}. ")
          + f"The "
          f"hours-weighted gain is h times the third column, about u / (pay per hour + kappa), "
          f"and favours {wtd['name']}: {wtd['u']:.2f} / ({wtd['rate']:.0f} + {N['kappa']:.2f}) "
          f"= {wtd['approx']:.3f} against {second['name']}'s {second['u']:.2f} / "
          f"({second['rate']:.0f} + {N['kappa']:.2f}) = {second['approx']:.3f}.")
    doc.p(f"Check on the whole toy fleet of {N['n']}: sum log(o / H) = {N['lhs']:.4f} and "
          f"sum log(o) - sum log(H) = {N['rhs']:.4f}. The hours do not depend on the dispatch, so "
          f"maximising the unweighted sum is the same as maximising sum log(o), Nash welfare on "
          f"weekly totals.")
    doc.box("Remember", [
        "W = sum of h x log(pay per hour + kappa); a trip's gain is about u / (pay per hour + "
        "kappa).",
        "Without the h weights, Nash on pay per hour equals Nash on weekly totals: the old "
        "rule's blind spot.",
        "No weights to tune, but no term for idle drivers and no view of the future.",
    ])

    # 2.8 max-min -----------------------------------------------------------------------
    X = E["maxmin"]
    doc.h2("2.8 Max-min fairness with a value budget", toc=True)
    doc.p(concept["maxmin"]["text"])
    doc.formula(concept["maxmin"]["formula"])
    doc.table(["Driver", "Value u", "Below the best", f"u >= {pct(X['keep'])} of the best?",
               "Pay per hour", "Picked"],
              [[r["name"], money(r["u"]), pct(r["below"]), "yes" if r["eligible"] else "no",
                per_hour(r["rate"]), "yes" if r["chosen"] else ""] for r in X["rows"]],
              widths=[1.2, 1, 1.1, 1.6, 1.1, 0.8], align="lrrlrl",
              highlight=[i for i, r in enumerate(X["rows"]) if r["chosen"]])
    elig = [r["name"] for r in X["rows"] if r["eligible"]]
    out = [f"{r['name']} ({money(r['u'])}, {pct(r['below'])} below)" for r in X["rows"]
           if not r["eligible"]]
    nb = X["no_budget"]
    doc.p(f"The best value on offer is {money(X['best'])} ({X['best_name']}), so the floor is "
          f"{pct(X['keep'])} of it, {money(X['floor'])}. Eligible: {join_and(elig) or 'nobody'}"
          + (f"; out of budget: {join_and(out)}." if out else ".")
          + (f" Without the budget the lowest pay per hour, {nb['name']} at "
             f"{per_hour(nb['rate'])}, would get a trip worth {money(nb['value'])}."
             if nb is not None else ""))
    doc.box("Remember", [
        "Max-min: help the worst-off first (the lowest pay per hour).",
        f"The {pct(X['budget'])} value budget stops it from wasting trips on far-away drivers.",
        "Request by request, no matching, no group structure, no idle-time term.",
    ])
