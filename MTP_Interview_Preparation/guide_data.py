"""Load every number the interview guide quotes, straight from the result files.

Strictly read-only. Nothing under outputs/, cache/, ltf/, scripts/ or
short_paper/ is written. The research package `ltf` is deliberately NOT
imported, so no bytecode caches appear inside the research code either.

Every value is derived from:
  outputs/table1_methods.csv       main comparison, 60 training episodes
  outputs/table2_ablations.csv     component ablations
  outputs/gap_isolation.csv        one gap at a time, 30 episodes
  outputs/fig4_horizon.csv         fairness as the horizon grows
  outputs/robustness.csv           money units, seeds, paper protocol
  outputs/sweep_joint_grid.csv     20 weight settings
  outputs/forecaster_results.json  forecaster scores
  outputs/dataset_audit.json       dataset accounting
  outputs/phase2_driver_fleet.csv  simulated fleet
  outputs/gap1b_blindspot_pairs.csv  equal-total / unequal-hours pairs
  outputs/smoke_greedy_metrics.csv   efficiency-only vs paper greedy
  outputs/terminal/*.txt, outputs/full_run.log   verification transcripts
  cache/distance.npz               circuity is recomputed, not quoted
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "outputs"
CACHE = ROOT / "cache"
TERM = OUT / "terminal"

KANG = "Kang et al. (reproduced)"
OURS = "Ours (Gap 1+2)"
METHODS = ["Greedy", "REASSIGN", "LAF", "Balance Ride-Pooling", KANG, OURS]


# --------------------------------------------------------------------------
def _grab(pattern: str, text: str, cast=float, group: int = 1):
    """Pull one number out of a transcript; fail loudly if it is not there."""
    m = re.search(pattern, text)
    if not m:
        raise RuntimeError(f"pattern not found in transcript: {pattern!r}")
    return cast(m.group(group).replace(",", ""))


def pct(new: float, old: float) -> float:
    """Signed percentage change from old to new."""
    return 100.0 * (new / old - 1.0)


def _circuity() -> float:
    """Median road / straight-line distance over directly observed OD pairs.

    Same definition as short_paper/content.py, recomputed here so the guide
    does not depend on that module.
    """
    z = np.load(CACHE / "distance.npz")
    dist, src = z["dist"], z["source"]
    lat, lon = np.radians(z["lat"]), np.radians(z["lon"])
    dlat = lat[:, None] - lat[None, :]
    dlon = lon[:, None] - lon[None, :]
    h = (np.sin(dlat / 2) ** 2
         + np.cos(lat[:, None]) * np.cos(lat[None, :]) * np.sin(dlon / 2) ** 2)
    gc = 2 * 6371.0 * np.arcsin(np.sqrt(np.clip(h, 0, 1)))
    m = (~np.eye(len(lat), dtype=bool)) & (gc > 0.5) & (src == 0)
    return float(np.median(dist[m] / gc[m]))


def _dominance(sweep: pd.DataFrame, ref: pd.Series) -> dict:
    """Count sweep settings that beat a reference run, metric by metric."""
    lo = ["rate_var", "rate_var_between", "util_var", "util_normalised",
          "n_idle_drivers"]
    all_six = sweep.apply(lambda r: r.total_utility > ref.total_utility
                          and all(r[c] <= ref[c] for c in lo), axis=1)
    five_fair = sweep.apply(lambda r: all(r[c] <= ref[c] for c in lo), axis=1)
    more_util = sweep.total_utility > ref.total_utility
    return {"all_six": int(all_six.sum()), "five_fair": int(five_fair.sum()),
            "more_util": int(more_util.sum()),
            "names": list(sweep.method[all_six])}


def _real_ride_example() -> dict:
    """One real route from the cached tables, valued at 04:00 and at 18:00 (weekday).

    Picks the busiest route whose trip is 3-5 km with a 1.2-2.2 km drive to the
    pickup, where every leg is directly measured (level 0) at both hours, so the
    numbers are measured travel times rather than fallbacks.
    """
    g = np.load(CACHE / "distance.npz")
    tt = np.load(CACHE / "traveltime.npz")
    D, lv, tau, tbar, c, nobs = (g["dist"], tt["level"], tt["tau"], tt["tau_bar"],
                                 tt["c"], tt["n_obs"])
    K = D.shape[0]
    p_off, p_pk = 4, 18                       # weekday 04:00 and weekday 18:00
    best = None
    for s in range(K):
        for d in range(K):
            if s == d or not 3.0 <= D[s, d] <= 5.0:
                continue
            if lv[s, d, p_off] or lv[s, d, p_pk]:
                continue
            for gg in range(K):
                if gg == s or not 1.2 <= D[gg, s] <= 2.2:
                    continue
                if lv[gg, s, p_off] or lv[gg, s, p_pk]:
                    continue
                score = nobs[s, d, p_pk] + nobs[gg, s, p_pk]
                if best is None or score > best[0]:
                    best = (score, s, d, gg)
    _, s, d, gg = best
    out = {"s": s, "d": d, "g": gg, "geo_sd": float(D[s, d]), "geo_gs": float(D[gg, s]),
           "tbar_sd": float(tbar[s, d]), "tbar_gs": float(tbar[gg, s])}
    out["u_paper"] = out["geo_sd"] - out["geo_gs"]
    for p, tag in ((p_off, "off"), (p_pk, "pk")):
        cs, cg = float(c[s, d, p]), float(c[gg, s, p])
        occ = float(tau[gg, s, p] + tau[s, d, p])
        out[f"tau_sd_{tag}"] = float(tau[s, d, p])
        out[f"tau_gs_{tag}"] = float(tau[gg, s, p])
        out[f"c_sd_{tag}"], out[f"c_gs_{tag}"] = cs, cg
        out[f"u_time_{tag}"] = out["geo_sd"] / cs - out["geo_gs"] * cg
        out[f"busy_{tag}"] = occ
        out[f"slots_{tag}"] = max(1, int(np.ceil(occ / 5.0)))
        out[f"nobs_{tag}"] = int(nobs[s, d, p])
    return out


def _illustrative_dispatch() -> dict:
    """A toy dispatch decision computed with the project's exact variance marginal.

    Numbers are invented and round so they are easy to follow. Only the
    arithmetic is real: it is the same closed form as
    ltf/methods/base.py::VarianceTracker.delta_total.
    """
    hours = np.array([40.0, 10.0, 40.0, 10.0])          # A(FT) B(PT) C(FT) D(PT)
    rate = np.array([1.0, 3.0, 2.0, 2.0])               # earnings per hour so far
    total = rate * hours                                # weekly total so far
    u = {"A": 2.0, "B": 2.6}                            # value of the ride to A and B
    idx = {"A": 0, "B": 1}
    n = len(hours)

    def dvar(x: np.ndarray, j: int, dx: float) -> float:
        s = x.sum()
        return (2 * x[j] * dx + dx * dx) / n - (2 * s * dx + dx * dx) / (n * n)

    omega_total, omega_rate = 0.1, 10.0                 # illustrative scale factors
    out = {"hours": hours, "rate": rate, "total": total, "u": u,
           "omega_total": omega_total, "omega_rate": omega_rate,
           "mean_rate": float(rate.mean()), "mean_total": float(total.mean())}
    for k in ("A", "B"):
        j = idx[k]
        d_tot = dvar(total, j, u[k])
        d_rate = dvar(rate, j, u[k] / hours[j])
        out[f"dvar_total_{k}"] = d_tot
        out[f"dvar_rate_{k}"] = d_rate
        out[f"score_old_{k}"] = u[k] - omega_total * d_tot
        out[f"score_new_{k}"] = u[k] - omega_rate * d_rate
    out["winner_old"] = "A" if out["score_old_A"] > out["score_old_B"] else "B"
    out["winner_new"] = "A" if out["score_new_A"] > out["score_new_B"] else "B"
    return out


# --------------------------------------------------------------------------
def load() -> SimpleNamespace:
    V = SimpleNamespace()
    V.OUT = OUT

    # ---- result tables -------------------------------------------------
    V.t1 = pd.read_csv(OUT / "table1_methods.csv").set_index("method")
    V.t2 = pd.read_csv(OUT / "table2_ablations.csv").set_index("method")
    V.iso = pd.read_csv(OUT / "gap_isolation.csv").set_index("method")
    V.hz = pd.read_csv(OUT / "fig4_horizon.csv")
    V.rob = pd.read_csv(OUT / "robustness.csv").set_index("method")
    V.sweep = pd.read_csv(OUT / "sweep_joint_grid.csv")
    V.fc = json.loads((OUT / "forecaster_results.json").read_text())
    V.audit = json.loads((OUT / "dataset_audit.json").read_text())
    V.fleet = pd.read_csv(OUT / "phase2_driver_fleet.csv")
    V.pairs = pd.read_csv(OUT / "gap1b_blindspot_pairs.csv")
    V.smoke = pd.read_csv(OUT / "smoke_greedy_metrics.csv").set_index("method")

    k, o = V.t1.loc[KANG], V.t1.loc[OURS]
    V.k, V.o = k, o

    # ---- main comparison deltas (Kang reproduced -> ours) --------------
    V.d_util = pct(o.total_utility, k.total_utility)
    V.d_rate_var = pct(o.rate_var, k.rate_var)
    V.d_within = pct(o.rate_var_within, k.rate_var_within)
    V.d_between = pct(o.rate_var_between, k.rate_var_between)
    V.d_util_var = pct(o.util_var, k.util_var)
    V.d_util_adj = pct(o.util_adj_var, k.util_adj_var)
    V.d_gini = pct(o.gini_rate, k.gini_rate)
    V.d_ft = pct(o.rate_full_time, k.rate_full_time)
    V.d_pt = pct(o.rate_part_time, k.rate_part_time)
    V.d_totalvar = pct(o.fairness_total_var, k.fairness_total_var)
    V.d_service_pts = 100 * (o.service_rate - k.service_rate)
    prior = V.t1.loc[METHODS[:-1]]
    V.prior_ratio_min = float(prior.rate_group_ratio.min())
    V.prior_ratio_max = float(prior.rate_group_ratio.max())

    # ---- ablations ------------------------------------------------------
    t2 = V.t2
    V.abl_static = t2.loc["Ours, static utility (c=1)"]
    V.abl_nofair = t2.loc["Ours, w/o fairness"]
    V.abl_nopred = t2.loc["Ours, w/o prediction"]
    V.abl_noutil = t2.loc["Ours, w/o utilisation term"]
    V.noutil_worse = pct(V.abl_noutil.util_var, o.util_var)

    # ---- gap isolation ---------------------------------------------------
    iso = V.iso
    V.iso_base = iso.loc["0. Paper baseline"]
    V.iso_1a = iso.loc["1. Paper + Gap 1a only"]
    V.iso_1b = iso.loc["2. Paper + Gap 1b only"]
    V.iso_1 = iso.loc["3. Paper + Gap 1 whole (1a+1b)"]
    V.iso_2 = iso.loc["4. Paper + Gap 2 only"]
    V.iso_all = iso.loc["5. Paper + all gaps"]
    b = V.iso_base
    V.iso_d = {name: pct(iso.loc[name].total_utility, b.total_utility)
               for name in iso.index}
    V.iso_1a_ratevar_x = V.iso_1a.rate_var / b.rate_var
    V.iso_1b_between_cut = -pct(V.iso_1b.rate_var_between, b.rate_var_between)
    V.iso_2_utilvar_cut = -pct(V.iso_2.util_var, b.util_var)
    V.iso_2_utiladj_cut = -pct(V.iso_2.util_adj_var, b.util_adj_var)
    # same-yardstick comparison inside the traffic-aware world
    V.iso_time_all_vs_1a = pct(V.iso_all.total_utility, V.iso_1a.total_utility)
    V.iso_time_1_vs_1a = pct(V.iso_1.total_utility, V.iso_1a.total_utility)

    # ---- horizon ---------------------------------------------------------
    hz = V.hz
    V.hk = hz[hz.method == KANG].sort_values("days").reset_index(drop=True)
    V.ho = hz[hz.method == OURS].sort_values("days").reset_index(drop=True)
    V.hz_growth = V.hk.rate_var_between.iloc[-1] / V.hk.rate_var_between.iloc[0]
    V.hz_day7_ratio = V.hk.rate_var_between.iloc[-1] / V.ho.rate_var_between.iloc[-1]

    # ---- robustness ------------------------------------------------------
    rob = V.rob
    V.r_kd = rob.loc["Kang et al. (totals) [distance]"]
    V.r_od = rob.loc["Ours (Gap 1+2) [distance]"]
    V.r_km = rob.loc["Kang et al. (totals) [money]"]
    V.r_om = rob.loc["Ours (Gap 1+2) [money]"]
    V.r_kp = rob.loc["Kang et al. (paper protocol)"]
    V.r_op = rob.loc["Ours (paper protocol)"]
    V.seeds = []
    for s in (1, 2, 3):
        ks = rob.loc[f"Kang et al. (totals) [seed{s}]"]
        os_ = rob.loc[f"Ours (Gap 1+2) [seed{s}]"]
        V.seeds.append({"seed": s, "k": ks, "o": os_,
                        "d_util": pct(os_.total_utility, ks.total_utility)})
    kr = np.array([s["k"].rate_group_ratio for s in V.seeds])
    orr = np.array([s["o"].rate_group_ratio for s in V.seeds])
    V.seed_k_mean, V.seed_k_sd = float(kr.mean()), float(kr.std(ddof=1))
    V.seed_o_mean, V.seed_o_sd = float(orr.mean()), float(orr.std(ddof=1))
    V.seed_k_min, V.seed_k_max = float(kr.min()), float(kr.max())
    V.seed_o_min, V.seed_o_max = float(orr.min()), float(orr.max())
    du = np.array([s["d_util"] for s in V.seeds])
    V.seed_du_min, V.seed_du_max = float(du.min()), float(du.max())
    V.money_ft_gain = V.r_om.rate_full_time - V.r_km.rate_full_time
    V.money_pt_change = V.r_om.rate_part_time - V.r_km.rate_part_time
    V.money_d_util = pct(V.r_om.total_utility, V.r_km.total_utility)
    V.dist30_d_util = pct(V.r_od.total_utility, V.r_kd.total_utility)

    # ---- sweep -----------------------------------------------------------
    sw = V.sweep
    V.sweep_n = len(sw)
    V.dom_vs_main = _dominance(sw, k)            # what the documents report
    V.dom_vs_matched = _dominance(sw, V.r_kd)    # same bench, same 30 episodes
    V.sweep_best = sw.loc[sw.parity_error.idxmin()]
    V.sweep_best_vs_matched = pct(V.sweep_best.total_utility, V.r_kd.total_utility)
    V.sweep_best_vs_iso = pct(V.sweep_best.total_utility, V.iso_base.total_utility)
    stage_a = sw[sw.method.str.startswith("A:")].sort_values("lambda_between")
    V.dial = stage_a[["lambda_between", "rate_group_ratio", "rate_var_between",
                      "total_utility"]].reset_index(drop=True)
    V.sweep_ratio_min = float(sw.rate_group_ratio.min())
    V.sweep_ratio_max = float(sw.rate_group_ratio.max())
    V.chosen = sw[(sw.lambda_within == 1.0) & (sw.lambda_between == 16.0)
                  & (sw.lambda_util == 0.5)].iloc[0]

    # ---- smoke test behind the "the objective creates the gap" claim ----
    V.sm_eff = V.smoke.loc["Greedy (efficiency only)"]
    V.sm_pap = V.smoke.loc["Greedy"]
    V.sm_factor = V.sm_pap.rate_var_between / V.sm_eff.rate_var_between

    # ---- fleet -----------------------------------------------------------
    fl = V.fleet
    g = fl.groupby("group").agg(n=("driver", "count"), h=("online_hours", "mean"),
                                hmin=("online_hours", "min"),
                                hmax=("online_hours", "max"))
    V.n_ft, V.n_pt = int(g.loc["full-time", "n"]), int(g.loc["part-time", "n"])
    V.h_ft, V.h_pt = float(g.loc["full-time", "h"]), float(g.loc["part-time", "h"])
    V.h_ft_min = float(g.loc["full-time", "hmin"])
    V.h_sep = V.h_ft / V.h_pt
    V.n_shifts = int(fl.n_shifts.sum())
    V.n_drivers = len(fl)
    pr = V.pairs.iloc[0]
    V.pair = {"a": int(pr.driver_A), "ha": float(pr.hours_A),
              "b": int(pr.driver_B), "hb": float(pr.hours_B),
              "total": float(pr.equal_total), "ra": float(pr.rate_A),
              "rb": float(pr.rate_B), "gap": str(pr.hidden_gap)}
    V.pair["group_a"] = fl.loc[fl.driver == V.pair["a"], "group"].iloc[0]
    V.pair["group_b"] = fl.loc[fl.driver == V.pair["b"], "group"].iloc[0]
    V.pair["arch_a"] = fl.loc[fl.driver == V.pair["a"], "archetype"].iloc[0]
    V.pair["arch_b"] = fl.loc[fl.driver == V.pair["b"], "archetype"].iloc[0]

    # ---- transcripts -----------------------------------------------------
    p1 = (TERM / "03_verify_phase1.txt").read_text()
    p2 = (TERM / "04_verify_phase2.txt").read_text()
    sc = (TERM / "02_explain_scale.txt").read_text()
    log = (OUT / "full_run.log").read_text()
    V.sign_flip = _grab(r"sign of utility flips on ([\d.]+)%", p1)
    V.n_triples = _grab(r"on ([\d,]+) well-measured random", p1, int)
    V.mean_abs_shift = _grab(r"mean \|shift\| ([\d.]+) km", p1)
    V.hidden_gap = _grab(r"= ([\d.]+)x hidden gap", p2)
    V.hidden_min = _grab(r"hourly rate spread: min ([\d.]+)", p2)
    V.hidden_max = _grab(r"hourly rate spread: min [\d.]+, max ([\d.]+)", p2)
    V.hidden_ft = _grab(r"by group: full-time ([\d.]+)/h", p2)
    V.hidden_pt = _grab(r"vs part-time ([\d.]+)/h", p2)
    V.hidden_grp = _grab(r"= ([\d.]+)x in favour of part-timers", p2)
    V.zero_slots = _grab(r"zero-supply slots: (\d+) of", p2, int)
    V.zero_reqs = _grab(r"holding (\d+) requests", p2, int)
    V.zero_pct = _grab(r"requests \(([\d.]+)% of demand\)", p2)
    V.conc_med = _grab(r"concurrent online: min \d+, median (\d+)", p2, int)
    V.conc_max = _grab(r"concurrent online: min \d+, median \d+, max (\d+)", p2, int)
    V.online_slots = _grab(r"online driver-slots\s+([\d,]+)", p2, int)
    V.n_requests = _grab(r"-- request stream \(([\d,]+)\)", p2, int)
    V.offered_load = _grab(r"offered load ([\d.]+)\n", p2)
    V.sample_rate = _grab(r"requests: [\d,]+ \(rate ([\d.]+)\)", p2)
    V.peak_hour_req = _grab(r"busiest hour 19:00 \((\d+) req\)", p2, int)
    V.paper_n = _grab(r"Proposed Method\s+[\d,.]+\s+[\d,.]+\s+([\d.]+)", sc)
    V.paper_trips_needed = _grab(r"([\d,]+) trips per driver per week", sc, int)
    V.paper_trips_possible = _grab(r"at most (\d+) trips per driver", sc, int)
    V.paper_over = _grab(r"= (\d+)x over capacity", sc, int)
    V.capacity = _grab(r"fleet capacity this week\s+([\d,]+) trips", sc, int)
    V.omega_total = _grab(r"omega_total=([\d.e+]+)", log)
    V.omega_rate = _grab(r"omega_rate=([\d.e+]+)", log)
    V.omega_util = _grab(r"omega_util=([\d.e+]+)", log)
    V.servable = _grab(r"Greedy: total utility [\d,.]+, [\d,]+/([\d,]+) requests", log, int)
    base_doc = (ROOT / "ltf" / "methods" / "base.py").read_text()
    V.omega_bad_pen = _grab(r"came out around ([\d.]+) against", base_doc)
    V.omega_bad_util = _grab(r"typical trip utility of ([\d.]+)", base_doc)
    eq = (ROOT / "EQUATIONS.md").read_text()
    V.err_decomp = _grab(r"E1 \|.*?max rel\. err `([^`]+)`", eq, str)
    V.err_marg = _grab(r"E3 \|.*?max abs\. err `([^`]+)`", eq, str)

    # ---- dataset ---------------------------------------------------------
    a = V.audit
    V.raw_rows, V.kept_rows = a["raw_rows"], a["kept_rows"]
    V.kept_pct = a["kept_pct"]
    sole = a["sole_cause_removals"]
    V.bbox_only_pct = 100 * (sole["pickup_bbox"] + sole["dropoff_bbox"]) / V.raw_rows
    V.quality_only_pct = 100 * (sole["trip_distance"] + sole["fare"]
                                + sole["duration"] + sole["speed"]) / V.raw_rows
    V.multi_pct = 100 * a["multi_cause_removals"] / V.raw_rows
    V.circuity = _circuity()
    V.n_train_trips = sum(v for d, v in a["per_date"].items() if d < "2016-03-25")
    V.n_test_trips = sum(v for d, v in a["per_date"].items() if d >= "2016-03-25")

    # ---- sweep against the matched (same bench, 30-episode) baseline ---
    km = V.r_kd
    du = 100 * (sw.total_utility / km.total_utility - 1)
    V.sweep_du_min, V.sweep_du_max = float(du.min()), float(du.max())
    V.sweep_pay_fairer = int(((sw.rate_var < km.rate_var)
                              & (sw.rate_var_between < km.rate_var_between)
                              & ((sw.rate_group_ratio - 1).abs()
                                 < abs(km.rate_group_ratio - 1))).sum())
    V.sweep_idle_max = int(sw.n_idle_drivers.max())

    # ---- fleet-wide pay per online hour (who gets the money) -----------
    V.pay_per_hour_k = k.total_utility / k.hours_total
    V.pay_per_hour_o = o.total_utility / o.hours_total
    V.long_paper_factor = 0.24733003728601005 / V.abl_nofair.rate_var_between
    V.ft_ge40 = int((fl[fl.group == "full-time"].online_hours >= 40).sum())

    # ---- worked examples -------------------------------------------------
    V.ride = _real_ride_example()
    V.toy = _illustrative_dispatch()
    return V


if __name__ == "__main__":
    V = load()
    print("loaded; main ratio", round(V.k.rate_group_ratio, 3), "->",
          round(V.o.rate_group_ratio, 3))
    print("dominance vs main Kang:", V.dom_vs_main["all_six"],
          "| vs matched Kang:", V.dom_vs_matched["all_six"],
          "| five fairness metrics vs matched:", V.dom_vs_matched["five_fair"])
    print("toy winners old/new:", V.toy["winner_old"], V.toy["winner_new"],
          {k: round(v, 3) for k, v in V.toy.items() if k.startswith("score")})
    print("pair:", V.pair)
    print("transcript values:", V.sign_flip, V.n_triples, V.hidden_gap,
          V.hidden_min, V.hidden_max, V.paper_n, V.paper_over, V.servable,
          V.omega_total, V.omega_rate, V.omega_util, V.err_decomp, V.err_marg)
    print("circuity", round(V.circuity, 3), "bbox", round(V.bbox_only_pct, 2),
          "quality", round(V.quality_only_pct, 2), "multi", round(V.multi_pct, 2))
