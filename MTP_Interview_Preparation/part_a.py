"""Part A of the guide: what to practise.

Cover, how to use the guide, contents, the 6-7 minute speech, the quick
revision sheet and the numbers card. Every number is taken from `V`
(guide_data.load), never typed by hand.
"""
from __future__ import annotations

import re
import sys

sys.dont_write_bytecode = True

WPM = 130          # comfortable interview speaking pace, words per minute


def f0(x):
    return f"{x:,.0f}"


def f2(x):
    return f"{x:.2f}"


def words(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'.,%\-–]*", text))


# --------------------------------------------------------------------------
def speech_parts(V) -> list[tuple[str, list[str]]]:
    """The spoken script. Short sentences, one idea each, numbers from V."""
    k, o = V.k, V.o
    return [
        ("Part 1 - Introduction", [
            "Good morning. My M.Tech project is about fairness for drivers on "
            "ride-hailing apps like Uber and Ola. Every few seconds, the app decides "
            "which driver gets which ride, and that decides how much each driver earns. "
            "I show that the fairness rule in my base paper ignores how many hours each "
            "driver worked, so it ends up paying part-time drivers more per hour than "
            "full-time drivers. I then fix the method so hourly pay becomes fair, for "
            "under one percent loss of efficiency in my main experiment.",
        ]),
        ("Part 2 - The real-world problem and motivation", [
            "Why does this matter? For a gig driver, what pays the rent is earnings per "
            "hour. On real platforms, some drivers work fifty hours a week and many work "
            "only ten or fifteen. The fairness rule in my base paper is: make every "
            "driver's total weekly earnings as equal as possible. But take two drivers "
            "who both earn six thousand rupees in a week. One worked sixty hours, the "
            "other fifteen. The rule calls them perfectly equal. In reality, one earns "
            "one hundred rupees an hour and the other four hundred. That hidden "
            "four-times gap is the problem I study.",
        ]),
        ("Part 3 - Literature review and the research gap", [
            "My base paper is \"Long-term Fairness in Ride-Hailing Platform\" by Kang "
            "and co-authors, from ECML PKDD 2024. It uses multi-agent "
            "reinforcement learning, where software agents learn from experience which "
            "driver should get which request. It also has a demand forecaster, so the "
            "system can plan ahead. Fairness is the variance of weekly total earnings. "
            "It is compared with Greedy, REASSIGN, LAF and Balance Ride-Pooling, which "
            "also reason about totals. Studying it closely, I found two gaps. Gap 1 has "
            "two parts. First, a ride's value uses only distance, "
            "and travel time is averaged into one number, so traffic is ignored. "
            "Second, fairness ignores hours worked. Gap 2: the paper never checks "
            "whether an available driver actually got work. A driver can sit idle for "
            "six hours, and the paper still calls it fair if the totals match.",
        ]),
        ("Part 4 - Proposed approach", [
            "To address these gaps, I kept the same learning system and changed what it "
            "optimises. First, a ride's value now depends on traffic. For each route and "
            "hour, I measure how much slower it is than normal. A slow paid trip is "
            "worth less, and a slow empty drive to the pickup costs more. With normal "
            "traffic, my formula gives exactly the paper's formula, so the comparison "
            "stays clean. Second, I measure fairness on hourly pay: earnings divided by "
            "hours online. Using the law of total variance, I split pay inequality into "
            "two exact parts: inside each group, full-time or part-time, and between "
            "the groups. Third, I added fair access to work: the share of online time a "
            "driver is actually busy, with each driver kept busy for the real trip "
            "time. I also proved that when hours differ, equal weekly "
            "totals and equal hourly pay cannot both happen.",
        ]),
        ("Part 5 - Technical implementation and pipeline", [
            "I implemented everything in Python. I used the paper's public dataset: "
            "New York yellow taxi trips from March "
            f"2016, about {V.raw_rows/1e6:.1f} million records, and "
            f"{V.kept_rows/1e6:.1f} million after cleaning. I divided Manhattan into "
            f"{V.audit['n_nodes']} locations and built distance and travel-time tables, "
            "with 48 time profiles per route. The data has no driver "
            f"IDs, so I simulated {V.n_drivers} drivers with realistic shifts: "
            f"{V.n_ft} full-time at about {V.h_ft:.0f} hours a week and {V.n_pt} "
            f"part-time at about {V.h_pt:.0f}. The simulator decides every five minutes "
            "over a test week. At each step, every driver and request pair gets a "
            "score: the ride's value, minus fairness penalties, plus the learned value "
            "of where the driver ends up. One problem appeared: the paper's fixed "
            "scaling weight made my access penalty about "
            f"{round(V.omega_bad_util / V.omega_bad_pen, -1):.0f} times too small, so I "
            "calibrated the weights from a measured run.",
        ]),
        ("Part 6 - Experiments and results", [
            "Finally, I evaluated the approach. I compared six methods on exactly the "
            "same drivers, requests and travel times: four earlier baselines, my "
            "reproduction of the base paper, and my method. The clearest result is the "
            "hourly pay ratio. Under the base paper's rule, part-time drivers earned "
            f"{f2(k.rate_group_ratio)} times as much per hour as full-time drivers, and "
            f"all five existing methods landed between {f2(V.prior_ratio_min)} and "
            f"{f2(V.prior_ratio_max)}. With my method, the ratio is "
            f"{f2(o.rate_group_ratio)}, close to equal. The between-group part of pay "
            f"inequality fell by {-V.d_between:.1f} percent, overall hourly-pay "
            f"inequality by {-V.d_rate_var:.0f} percent, and inequality in access to "
            f"work by about {-V.d_util_var:.0f} percent. The cost was "
            f"{abs(V.d_util):.1f} percent of total value. The pattern held on three "
            "random seeds and when value was measured in dollars.",
        ]),
        ("Part 7 - Contribution, limitations and conclusion", [
            "So my contribution has three parts. One, I showed that the totals rule "
            "does not just miss unequal hourly pay, it creates it, and the gap grows "
            "over the week. Two, an hours-aware objective with an exact within-group "
            "and between-group split, plus access fairness and a traffic-aware ride "
            "value. Three, a reproducible pipeline that generates every reported "
            "number. There are limitations. "
            "Drivers are simulated, because public data has no driver IDs. It is one "
            "city and one month. My method looks worse on the old yardstick, the "
            "variance of weekly totals, as the proof says it must. The traffic fix "
            "alone did not improve fairness, and the forecaster gave no clear benefit "
            "in my setup. Next, I want to test a second city, vary the "
            "full-time and part-time mix, and express the results in money. Thank you.",
        ]),
    ]


def speech_word_count(V) -> int:
    return sum(words(p) for _, ps in speech_parts(V) for p in ps)


# --------------------------------------------------------------------------
def build_cover(G, V):
    G.p("", after=60)
    G.p("MTP Research Interview Guide", size=26, bold=True, color=G_NAVY(), align="center",
        after=6)
    G.p("Equal Earnings Are Not Equal Pay:", size=15, color=G_NAVY(), align="center",
        after=0)
    G.p("Making Driver Fairness Hours-Aware in Ride-Hailing", size=15, color=G_NAVY(),
        align="center", after=24)
    G.p("Utkarsh Pandey  |  M.Tech Project", size=12, align="center", after=4)
    G.p("Base paper: Y. Kang, J. Chan, W. Shao, F. D. Salim, C. Leckie, \"Long-term "
        "Fairness in Ride-Hailing Platform\", ECML PKDD 2024, pp. 217-233 "
        "(arXiv:2407.17839)", size=10, italic=True, align="center", after=40)
    G.callout("How to use this guide", [
        "**Part A is for practice.** The 6-7 minute speech (A1), the one-page revision "
        "sheet (A2) and the numbers card (A3). Read the speech aloud three or four "
        "times. Do not memorise it word for word.",
        "**Part B is for understanding.** The problem, the papers, the gaps, the method, "
        f"the code, the experiments, {n_questions(V)} interview questions, the "
        "gap-to-implementation map, and the issues found while checking the work.",
        "**Read Section B10 before the interview.** While preparing this guide I checked "
        "the code and result files against the reports and the short paper, and found "
        "a few claims that need care. B10 lists each one, the evidence, and a safe way "
        "to talk about it.",
        "**Every number comes from the project's result files** (outputs/*.csv, *.json, "
        "logs and terminal transcripts). The script guide_data.py loads them; nothing "
        "is typed by hand. Main-run numbers use the 60-episode experiment "
        "(outputs/table1_methods.csv) unless a section says otherwise.",
        "**Labels used:** [Fact] = stated in the paper or code; [Measured] = a result "
        "file; [Interpretation] = my reading of the evidence; [Future work] = not done "
        "yet; [Unverified] = could not be checked from the available material.",
    ], fill="F3F6FA", size=9.8)
    G.page_break()


def n_questions(V) -> int:
    from part_b8_b11 import questions
    return sum(len(qa) for _, qa in questions(V))


def build_contents(G, V):
    G.h("Contents", 1)
    rows = [
        ["A", "What to practise", ""],
        ["", "A1", "The 6-7 minute interview speech"],
        ["", "A2", "Quick revision sheet"],
        ["", "A3", "Numbers card"],
        ["B", "Detailed technical reference", ""],
        ["", "B1", "The real-world problem and why it matters"],
        ["", "B2", "Literature review and the exact research gaps"],
        ["", "B3", "Baseline method and proposed method"],
        ["", "B4", "The key equations, explained simply"],
        ["", "B5", "The complete research workflow, with a running example"],
        ["", "B6", "The technical implementation pipeline"],
        ["", "B7", "Experiments, metrics, results and comparisons"],
        ["", "B8", f"Interview questions and answers ({n_questions(V)})"],
        ["", "B9", "Research gap-to-implementation mapping"],
        ["", "B10", "Issues and uncertainties to clarify before the interview"],
        ["", "B11", "Sources checked for this guide"],
        ["", "", "Glossary of terms in simple English"],
    ]
    G.table(["Part", "Section", "Title"], rows, widths=[0.6, 0.8, 5.2], size=10,
            zebra=False)
    G.page_break()


# --------------------------------------------------------------------------
def build_speech(G, V):
    G.h("Part A - What to practise", 1)
    G.h("A1. The 6-7 minute interview speech", 2)
    parts = speech_parts(V)
    total = speech_word_count(V)
    mins = total / WPM
    G.callout("Delivery notes", [
        f"Length: **{total} words**, about **{mins:.1f} minutes** at a calm "
        f"{WPM} words per minute. With natural pauses it lands between 6 and 7 minutes.",
        "Say numbers slowly: \"one point six two times\", \"zero point nine seven\".",
        "Stress the words **per hour**. The whole project turns on them.",
        "If the interviewer stops you, jump to Part 6 (results). It carries the evidence.",
        "Keep a pen. If asked \"how\", draw the score formula from Section B4.",
    ], fill="F1F7F4", border="2E7D6B", size=9.6)
    start = 0.0
    for title, paras in parts:
        n = sum(words(p) for p in paras)
        dur = n / WPM
        end = start + dur
        G.h(f"{title}   ({_mmss(start)}-{_mmss(end)}, {n} words)", 3)
        for ptxt in paras:
            G.p(ptxt, size=12, line=1.45, after=6)
        start = end
    G.p(f"**Total: {total} words, about {_mmss(start)} of speaking time.**",
        size=10, color=G_NAVY(), before=4)
    G.page_break()


def _mmss(minutes: float) -> str:
    s = int(round(minutes * 60))
    return f"{s // 60}:{s % 60:02d}"


# --------------------------------------------------------------------------
def build_revision(G, V):
    k, o = V.k, V.o
    G.h("A2. Quick revision sheet", 2)
    rows = [
        ["One line",
         "Equalising drivers' weekly totals (the fairness rule in Kang et al. 2024) "
         "creates an hourly-pay premium for part-time drivers; I fix it with an "
         "hours-aware, group-split fairness objective, plus access-to-work fairness and a "
         "traffic-aware ride value."],
        ["Problem (2 sentences)",
         "Ride-hailing dispatch decides drivers' incomes, and recent methods add fairness "
         "by making weekly total earnings equal. Drivers work very different hours, so "
         "equal totals mean unequal hourly pay; the method also ignores traffic and never "
         "checks whether available drivers get work."],
        ["Objective",
         "Re-target the dispatch objective at hourly pay (inside and between full-time "
         "and part-time groups) and at access to work, and measure the fairness gain and "
         "the efficiency cost against the base method and four baselines under identical "
         "conditions."],
        ["Three related works",
         "1) **Kang et al. 2024** (base): multi-objective multi-agent Q-learning "
         "(MOMAQL) + demand forecaster; fairness = Var(weekly totals).\n"
         "2) **Raman et al. 2021** (Balance Ride-Pooling): RL with fairness on earnings, "
         "no future-demand forecast.\n"
         "3) **Lesmana et al. 2019** (REASSIGN): efficient matching, then reassign to "
         "help the worst-off driver within a bounded efficiency loss. (Also: Shi et al. "
         "2021, LAF.)"],
        ["Exact gaps",
         "**Gap 1a:** ride value = distance only; travel time averaged over the period.\n"
         "**Gap 1b:** fairness = Var(weekly totals), blind to hours worked.\n"
         "**Gap 2:** no check that an available driver actually gets work (access / "
         "utilisation fairness)."],
        ["Baseline",
         "Kang et al. objective reproduced in my simulator: same MOMAQL learner, score = "
         "ride value - weight x change in Var(weekly totals); trained on the real week "
         "18-24 March + a synthetic week from the forecaster."],
        ["My method",
         "Same learner and data. Score = traffic-aware ride value - "
         "ω_ρ[λ_w ΔVar_within(ρ) + λ_b ΔVar_between(ρ)] - ω_ν λ_ν ΔVar(ν) + "
         "0.9^k V[next] - V[now], where ρ = hourly pay and ν = utilisation. Occupancy "
         "model (busy for the real trip time), 5-minute decisions, pay-deficit and "
         "work-deficit in the state, calibrated ω (λ_w = 1, λ_b = 16, λ_ν = 0.5)."],
        ["Key components",
         "prepare.py (clean, 87 nodes) | graph.py (distances) | traveltime.py (48-profile "
         "travel times, congestion c) | drivers.py (200-driver fleet) | requests.py "
         "(calibrated request stream) | env.py (occupancy-aware simulator) | utility.py | "
         "base.py (exact variance marginals, ω calibration) | momaql.py | fairness.py "
         "(metrics) | forecaster.py"],
        ["Pipeline in one line",
         f"Raw NYC trips ({V.raw_rows/1e6:.1f}M) -> clean ({V.kept_rows/1e6:.1f}M) -> "
         f"{V.audit['n_nodes']} nodes, distance + 48-profile travel-time + demand tables "
         f"-> {V.n_drivers} simulated drivers + {V.n_requests:,} test requests -> "
         "forecaster (synthetic training week) -> calibrate ω -> train MOMAQL -> "
         "simulate test week in 5-minute slots -> metrics -> CSV -> tables, figures, paper."],
        ["Metrics",
         "Total utility (higher better) | PT/FT hourly-pay ratio (1.00 = equal) | "
         "Var(hourly pay), within, between (lower fairer) | Gini of hourly pay (lower "
         "fairer) | Var(utilisation), raw and opportunity-normalised (lower fairer) | "
         "idle drivers (lower better) | Var(weekly totals) (the paper's yardstick)."],
        ["Key results (main run)",
         f"PT/FT ratio {f2(k.rate_group_ratio)} -> **{f2(o.rate_group_ratio)}**; "
         f"between-group {k.rate_var_between:.4f} -> {o.rate_var_between:.4f} "
         f"(**{V.d_between:+.1f}%**); Var(hourly pay) {V.d_rate_var:+.1f}%; "
         f"Var(utilisation) {V.d_util_var:+.1f}% (normalised {V.d_util_adj:+.1f}%); "
         f"Gini {V.d_gini:+.1f}%; idle drivers {int(k.n_idle_drivers)} -> "
         f"{int(o.n_idle_drivers)}; total value **{V.d_util:+.1f}%**; Var(weekly totals) "
         f"{f0(k.fairness_total_var)} -> {f0(o.fairness_total_var)} (worse, as expected). "
         f"Seeds: ratio {V.seed_k_min:.2f}-{V.seed_k_max:.2f} -> "
         f"{V.seed_o_min:.2f}-{V.seed_o_max:.2f}."],
        ["Three contributions",
         "1) **Evidence + proof** that totals-based fairness creates an hourly-pay "
         f"premium (all five prior methods {f2(V.prior_ratio_min)}-"
         f"{f2(V.prior_ratio_max)}x; Proposition 1).\n"
         "2) **An hours-aware objective** (exact within/between split, access fairness, "
         "traffic-aware value) that reaches near parity at a small cost in this "
         "simulator.\n"
         "3) **A reproducible harness + reproducibility findings** (the paper's "
         f"unreported fleet size n = {V.paper_n:.0f}; its per-driver workload is "
         f"{V.paper_over}x physical capacity; ω = 0.6 does not transfer)."],
        ["Main limitations",
         "Simulated drivers; one city and one month; Var(weekly totals) gets worse by "
         "construction; traffic fix alone does not help fairness; forecaster gives no "
         "measurable gain; baselines are my re-implementations; dispatch uses month-level "
         "congestion, not the predicted one (B10)."],
        ["Three future directions",
         "1) A second city and other months. 2) Vary the full-time / part-time mix and "
         "the fleet size (100 / 200 / 400). 3) Plug the predicted congestion into "
         "dispatch, re-run the sweep at a matched budget with more seeds, and express "
         "results in money per year."],
    ]
    G.table(["Item", "What to remember"], rows, widths=[1.35, 5.4], size=8.9,
            first_bold=True)
    G.callout("Five points to remember during the interview", [
        "**1. Per hour, not per week.** Equal weekly totals with unequal hours means "
        "unequal hourly pay. This is arithmetic (Proposition 1), not an opinion.",
        f"**2. The headline is the ratio:** part-time / full-time hourly pay "
        f"{f2(k.rate_group_ratio)} -> {f2(o.rate_group_ratio)}, for a "
        f"{abs(V.d_util):.1f}% cost in total value in the main run.",
        "**3. Like-for-like comparison:** same drivers, same requests, same travel "
        "times, same learner. Only the objective changes.",
        "**4. Be honest about the weak parts:** Var(weekly totals) gets worse by "
        "design; traffic-awareness alone hurts fairness; the forecaster gave no gain.",
        "**5. Know the caveats in B10** (matched-budget sweep, predicted congestion not "
        "yet wired in, citation fixes in the short paper). Raise them before the "
        "interviewer does.",
    ], fill="FFF8E8", border="C9A227", size=9.8)
    G.page_break()


def build_numbers(G, V):
    k, o = V.k, V.o
    a = V.audit
    G.h("A3. Numbers card", 2)
    G.p("If you remember only these, you can answer most questions. \"Main run\" = "
        "outputs/table1_methods.csv (60 training episodes, seed 20260812).", size=9.5,
        italic=True)
    rows = [
        ["Raw trips -> cleaned trips", f"{V.raw_rows:,} -> {V.kept_rows:,} "
         f"({V.kept_pct:.2f}%)", "dataset_audit.json"],
        ["Map locations (nodes)", f"{a['n_nodes']} (grid 0.01 deg = {a['grid_km']} km)",
         "dataset_audit.json"],
        ["Same route, peak vs off-peak travel time", f"median {a['ratio_median']:.2f}x, "
         f"max {a['ratio_max']:.2f}x ({a['od_pairs_wellmeasured']} routes)",
         "dataset_audit.json"],
        ["Utility sign wrong under the paper's formula", f"{V.sign_flip:.1f}% of "
         f"{V.n_triples:,} random (driver, request, time) cases", "verify_phase1 transcript"],
        ["Hidden hourly gap if totals are equalised", f"{V.hidden_gap:.1f}x "
         f"({V.hidden_min:.1f} to {V.hidden_max:.1f} per hour)", "verify_phase2 transcript"],
        ["Simulated fleet", f"{V.n_drivers}: {V.n_ft} FT ({V.h_ft:.1f} h/wk), {V.n_pt} PT "
         f"({V.h_pt:.1f} h/wk), {V.h_sep:.2f}x hours", "phase2_driver_fleet.csv"],
        ["Test week / decisions", "25-31 March 2016, 2,016 slots of 5 minutes",
         "config.py, timeline.py"],
        ["Requests in the test week", f"{V.n_requests:,} (offered load {V.offered_load:.3f})",
         "verify_phase2 transcript"],
        ["PT/FT hourly-pay ratio", f"{f2(k.rate_group_ratio)} (base) -> "
         f"{f2(o.rate_group_ratio)} (mine); five prior methods {f2(V.prior_ratio_min)}-"
         f"{f2(V.prior_ratio_max)}", "table1_methods.csv"],
        ["Between-group Var(hourly pay)", f"{k.rate_var_between:.4f} -> "
         f"{o.rate_var_between:.4f} ({V.d_between:+.1f}%)", "table1_methods.csv"],
        ["Var(hourly pay)", f"{k.rate_var:.3f} -> {o.rate_var:.3f} ({V.d_rate_var:+.1f}%)",
         "table1_methods.csv"],
        ["Var(utilisation) raw / normalised", f"{V.d_util_var:+.1f}% / {V.d_util_adj:+.1f}%",
         "table1_methods.csv"],
        ["Total value (utility)", f"{f0(k.total_utility)} -> {f0(o.total_utility)} "
         f"({V.d_util:+.1f}%)", "table1_methods.csv"],
        ["Hourly pay by group (km-equivalent/h)", f"FT {k.rate_full_time:.2f} -> "
         f"{o.rate_full_time:.2f} ({V.d_ft:+.1f}%), PT {k.rate_part_time:.2f} -> "
         f"{o.rate_part_time:.2f} ({V.d_pt:+.1f}%)", "table1_methods.csv"],
        ["Money version ($/h)", f"FT ${V.r_km.rate_full_time:.2f} -> "
         f"${V.r_om.rate_full_time:.2f}; PT ${V.r_km.rate_part_time:.2f} -> "
         f"${V.r_om.rate_part_time:.2f}", "robustness.csv"],
        ["Three seeds, PT/FT ratio", f"base {V.seed_k_mean:.3f} ± {V.seed_k_sd:.3f}; "
         f"mine {V.seed_o_mean:.3f} ± {V.seed_o_sd:.3f}", "robustness.csv"],
        ["Between-group gap over the week (base)", f"day 1 {V.hk.rate_var_between.iloc[0]:.4f}"
         f" -> day 7 {V.hk.rate_var_between.iloc[-1]:.4f} ({V.hz_growth:.1f}x); mine "
         f"{V.ho.rate_var_between.iloc[-1]:.4f} on day 7", "fig4_horizon.csv"],
        ["Uncalibrated access penalty vs ride value", f"{V.omega_bad_pen} vs "
         f"{V.omega_bad_util} (about {V.omega_bad_util / V.omega_bad_pen:.0f}x too small)",
         "methods/base.py"],
        ["Calibrated scale weights", f"ω_total {V.omega_total:.2f}, ω_rate "
         f"{V.omega_rate:,.0f}, ω_util {V.omega_util:,.0f}", "full_run.log"],
        ["Paper's hidden fleet size", f"n = {V.paper_n:.0f} (total / mean on every row "
         "of its Table 1)", "explain_scale transcript"],
        ["Paper's workload vs capacity", f"{V.paper_trips_needed:,} trips needed vs "
         f"{V.paper_trips_possible} possible per driver per week = {V.paper_over}x",
         "explain_scale transcript"],
        ["Forecaster", f"demand MSE {V.fc['demand_mse_counts']:.2f} vs seasonal naive "
         f"{V.fc['baseline_mse_counts']:.2f} "
         f"({100 * (1 - V.fc['demand_mse_counts'] / V.fc['baseline_mse_counts']):.1f}% "
         f"better); congestion MAE {V.fc['congestion_mae']:.4f}", "forecaster_results.json"],
    ]
    G.table(["What", "Value", "Source"], rows, widths=[2.2, 3.15, 1.4], size=8.8,
            first_bold=True)
    G.page_break()


def G_NAVY():
    from guide_docx import NAVY
    return NAVY


def build(G, V):
    build_cover(G, V)
    build_contents(G, V)
    build_speech(G, V)
    build_revision(G, V)
    build_numbers(G, V)
