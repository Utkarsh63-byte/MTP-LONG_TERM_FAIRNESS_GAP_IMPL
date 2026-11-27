"""Part B, sections B1-B4: problem, literature and gaps, method, equations."""
from __future__ import annotations

import sys

import numpy as np

sys.dont_write_bytecode = True


def f0(x):
    return f"{x:,.0f}"


def f2(x):
    return f"{x:.2f}"


# ==========================================================================
def b1_problem(G, V):
    k, o = V.k, V.o
    G.page_break()
    G.h("Part B - Detailed technical reference", 1)
    G.h("B1. The real-world problem and why it matters", 2)

    G.h("B1.1 The problem in everyday language", 3)
    G.p("A ride-hailing app (Uber, Ola, Lyft) receives ride requests all the time. For "
        "each request it must pick one driver. That choice decides who earns money. If "
        "the app only chases efficiency, the drivers who happen to be in busy places get "
        "more and more good rides, and others get very few. So researchers add a "
        "fairness rule.")
    G.p("The fairness rule in my base paper is: make every driver's **total earnings for "
        "the week** as equal as possible. The trouble is that drivers do not work the "
        "same hours. If a 15-hour driver must end the week with the same total as a "
        "50-hour driver, the app has to give the short-shift driver much better rides "
        "every hour. Measured **per hour**, the part-timer is now paid more. The rule "
        "creates the unfairness it was supposed to remove.")
    G.callout("The example from my gap document", [
        "Driver A works 60 hours and earns ₹6,000. Driver B works 15 hours and earns "
        "₹6,000. Variance of totals = 0, so the paper calls this perfectly fair.",
        "Per hour: A earns ₹100, B earns ₹400. A hidden 4x gap.",
        "Gap 2 example: X and Y are both online for 8 hours. X gets 2 trips and sits idle "
        "for 6 hours; Y gets 10 trips. If X's two trips were long, the totals can match "
        "and the paper still calls it fair.",
    ], fill="F6F2EA", border="8A6D3B", size=9.8)

    G.h("B1.2 Who faces it, and when", 3)
    G.bullets([
        "**Drivers** whose hours differ: full-time drivers (40+ hours a week) and "
        "part-time drivers (10-20 hours). In my simulated fleet, "
        f"{V.n_pt} of {V.n_drivers} drivers are part-time.",
        "**It happens at every dispatch decision**, many times per minute, and the "
        "effect builds up over the week. In my reproduction the between-group pay gap "
        f"rose from {V.hk.rate_var_between.iloc[0]:.4f} on day 1 to "
        f"{V.hk.rate_var_between.iloc[-1]:.4f} on day 7.",
        "**Platforms and regulators** who must explain and defend how pay is shared.",
    ])

    G.h("B1.3 Why it matters (outside evidence)", 3)
    G.bullets([
        "Pay gaps between groups of gig drivers are real and are measured per hour. A "
        "study of more than a million US Uber drivers (Cook, Diamond, Hall, List and "
        "Oyer, Review of Economic Studies 2021) found about a 7% gap in hourly earnings "
        "between men and women, which the authors attribute to experience on the "
        "platform, where and when people drive, and driving speed. My base paper cites "
        "this study as motivation. Source: "
        "https://www.nber.org/papers/w24732",
        "Regulators think in hours and in utilisation. In 2019 New York City's TLC "
        "introduced minimum pay rules for app drivers, built so that full-time drivers "
        "earn at least the $15 hourly minimum wage after expenses, and the formula uses "
        "a \"utilization rate\" (how much of a driver's available time is spent with "
        "passengers). Sources: https://www.nyc.gov/assets/tlc/downloads/pdf/"
        "2020-tlc-factbook.pdf and https://www.nyc.gov/assets/tlc/downloads/pdf/"
        "FHV_Driver_Pay_Adopted_Rule_11_15_22.pdf",
        "So the two quantities my project adds, **hourly pay** and **utilisation**, are "
        "the same quantities real pay regulation uses. [Interpretation: this is a "
        "strong talking point; content from the sources above was rephrased.]",
    ], size=9.8)

    G.h("B1.4 How it is handled today", 3)
    G.p("Research methods combine two goals in one objective: maximise the total value "
        "of all rides, and penalise unfairness. Unfairness is usually measured as the "
        "**variance of drivers' accumulated earnings** (how spread out the weekly totals "
        "are), or as the earnings of the worst-off driver. My base paper (Kang et al. "
        "2024) uses the variance of weekly totals, learned with multi-agent "
        "reinforcement learning and a demand forecaster.")

    G.h("B1.5 What is wrong with today's approach", 3)
    G.bullets([
        "**Blind to hours.** Variance of totals never looks at hours worked "
        "(Gap 1b). Equal totals with unequal hours means unequal hourly pay.",
        "**Blind to traffic.** A ride's value is distance only, and travel times are "
        "averaged over the whole period (Gap 1a). The same route takes a median "
        f"{V.audit['ratio_median']:.2f}x longer at peak than off-peak.",
        "**Blind to idle time.** It never asks whether an online driver got work "
        "(Gap 2). In fact it allows a driver to hold many trips at once, so \"busy\" is "
        "not even defined.",
    ])

    G.h("B1.6 Why improving it is necessary", 3)
    G.p("A rule that looks fair on paper but systematically pays one group more per hour "
        f"is not neutral. In my experiments all five existing methods paid part-timers "
        f"{f2(V.prior_ratio_min)}-{f2(V.prior_ratio_max)} times the full-time hourly rate. "
        "Because the objective cannot see hours, nobody would notice the transfer "
        "unless they measured per hour.")

    G.h("B1.7 Why I chose this problem (suggested wording - adjust to your own reasons)", 3)
    G.bullets([
        "The base paper is recent (ECML PKDD 2024), uses a public dataset, and states its "
        "formulas clearly, so its assumptions can be tested directly.",
        "The gaps were visible in its own equations (Sec. 3.1, Eq. 2, Sec. 5.1) and could "
        "be measured on its own data.",
        "The topic has direct social impact: it is about how gig workers are paid.",
    ])

    G.h("B1.8 Practical benefit", 3)
    G.bullets([
        "A dispatch objective that a platform could use to keep hourly pay balanced "
        "between full-time and part-time drivers, at a small efficiency cost "
        f"({V.d_util:+.1f}% in the main run).",
        "A single weight (λ_between) that works like a dial for the group balance, so "
        "the balance becomes an explicit policy choice instead of a hidden side effect.",
        "A measurement toolkit (hourly-pay variance split, utilisation fairness) that "
        "can audit any dispatch method.",
    ])

    G.h("B1.9 The technical definition", 3)
    G.p("Time is cut into decision steps (5 minutes here). At each step t there is a set "
        "of free drivers and a set of waiting requests. The platform chooses an "
        "**assignment** M (a matching): each request goes to at most one driver, and each "
        "driver takes at most one trip at a time. Over a week the goal is to maximise "
        "total utility minus a fairness penalty. The base paper treats this as a "
        "**Markov Decision Process (MDP)**: state = where drivers are (plus, in my "
        "version, time of day and how far behind each driver is), action = the "
        "assignment, reward = utility of the assigned rides, solved by multi-objective "
        "multi-agent Q-learning (MOMAQL).")


# ==========================================================================
def b2_literature(G, V):
    k = V.k
    G.h("B2. Literature review and the exact research gaps", 2)
    G.p("**What is verified here.** The base paper was read in full (lncs14949217.pdf, "
        "extracted to paper_text.txt). The four baseline methods were studied through the "
        "base paper's own descriptions; their original PDFs are not in the project "
        "folder, so details below about those papers come from how Kang et al. describe "
        "them. [Unverified beyond that.]", size=9.6, italic=True)

    G.h("B2.1 Summary of the works studied", 3)
    rows = [
        ["Kang et al. 2024, ECML PKDD (base paper)",
         "MDP + centralised multi-objective multi-agent Q-learning; MLP forecaster puts "
         "predicted requests into training",
         "Var(weekly total utility)",
         f"Reproduced: ratio {f2(k.rate_group_ratio)}, between "
         f"{k.rate_var_between:.4f}"],
        ["Raman, Shah, Dickerson 2021 (Balance Ride-Pooling)",
         "MDP / RL, maximise requests served with fair earnings; no future-demand forecast",
         "Earnings variance (same family)",
         f"Ratio {f2(V.t1.loc['Balance Ride-Pooling'].rate_group_ratio)}, between "
         f"{V.t1.loc['Balance Ride-Pooling'].rate_var_between:.4f}"],
        ["Lesmana, Zhang, Bei 2019, NeurIPS (REASSIGN)",
         "Traditional optimisation: efficient matching, then reassignment with bounded "
         "efficiency loss; original goal max-min",
         "Changed to Var(totals) by Kang et al.",
         f"Ratio {f2(V.t1.loc['REASSIGN'].rate_group_ratio)}, between "
         f"{V.t1.loc['REASSIGN'].rate_var_between:.4f}"],
        ["Shi et al. 2021, KDD (LAF)",
         "MDP re-weights each driver-request edge, then the Hungarian algorithm finds "
         "the best matching",
         "Changed to Var(totals) by Kang et al.",
         f"Ratio {f2(V.t1.loc['LAF'].rate_group_ratio)}, between "
         f"{V.t1.loc['LAF'].rate_var_between:.4f}"],
        ["Greedy (as in Kang et al.)",
         "Take the best pair by Eq. 3 one at a time",
         "Var(totals) inside Eq. 3",
         f"Ratio {f2(V.t1.loc['Greedy'].rate_group_ratio)}, between "
         f"{V.t1.loc['Greedy'].rate_var_between:.4f}"],
    ]
    G.table(["Work", "Approach", "Fairness measure", "In my experiments (main run)"],
            rows, widths=[1.65, 2.35, 1.35, 1.45], size=8.5,
            caption="The methods compared. All of them measure fairness on totals.")

    G.h("B2.2 Each work in detail", 3)
    blocks = [
        ("Kang et al. 2024 - \"Long-term Fairness in Ride-Hailing Platform\" (base paper)", [
            "**Problem:** balance efficiency (total driver utility) with fairness of "
            "weekly earnings, and avoid short-sighted decisions that look fair today but "
            "become unfair over the week (their Fig. 1).",
            "**Approach:** MDP solved by centralised MOMAQL; scalarisation SR = Σ r - λω "
            "Var(r) with λ = 1, ω = 0.6, γ = 0.9; a 3-layer MLP predicts hourly requests "
            "per origin-destination pair and the predicted requests enter the action "
            "space; NYC taxi data, Manhattan, March 2016; peak 2 hours per day; 5% "
            "sample; one week split 3 history / 1 current / 3 future days.",
            "**Strengths:** a weekly (long-term) view of fairness; forward-looking via "
            "prediction; beats Greedy, REASSIGN, LAF and Balance Ride-Pooling on its own "
            "metrics (their Table 1: total utility 95,823.79; normalised fairness 0.061).",
            "**Limitations I identified:** utility is distance only and time-flattened "
            "(Sec. 3.1, 5.1); fairness = Var(weekly totals), blind to hours (Eq. 2); no "
            "access fairness; a driver may accept many requests concurrently (Sec. 4.3, "
            "Eq. 6); ω = 0.6 given without its range; driver count not reported; peak "
            "2-hour window caps a driver at 14 h/week.",
            f"**Evidence:** travel time varies {V.audit['ratio_median']:.2f}x on the same "
            f"route; {V.sign_flip:.1f}% of utility signs flip; hidden {V.hidden_gap:.1f}x "
            f"hourly gap; reproduced ratio {f2(k.rate_group_ratio)}; between-group gap "
            f"grows {V.hz_growth:.1f}x over the week; fleet size recovered n = "
            f"{V.paper_n:.0f}; workload {V.paper_over}x physical capacity.",
            "**Link to my work:** I keep its learner, horizon and dataset, and change "
            "what it optimises.",
        ]),
        ("Raman, Shah, Dickerson 2021 - Balance Ride-Pooling", [
            "**Problem:** serve many requests while keeping drivers' earnings fair "
            "(ride-pooling setting).",
            "**Approach (per Kang et al.):** MDP-based, non-myopic; fairness on earnings "
            "variance; no estimate of future request patterns.",
            "**Strength:** looks ahead through learned values, unlike one-shot matching.",
            "**Limitation:** same totals-based fairness, so the same hours blindness; no "
            "forecast (Kang et al.'s criticism).",
            "**In my harness:** MOMAQL with fairness on totals, trained only on the real "
            "training week (no synthetic forecast week).",
            f"**Evidence:** PT/FT ratio "
            f"{f2(V.t1.loc['Balance Ride-Pooling'].rate_group_ratio)}, between-group "
            f"{V.t1.loc['Balance Ride-Pooling'].rate_var_between:.4f} in the main run.",
            "**Link to my work:** shows that the premium is not caused by the forecaster; "
            "an RL method without it has the same problem.",
        ]),
        ("Lesmana, Zhang, Bei 2019 - REASSIGN", [
            "**Problem:** balance efficiency and fairness in on-demand ride-sourcing.",
            "**Approach:** first find the efficient matching, then reassign requests to "
            "help the worst-off driver while giving up only a bounded share of "
            "efficiency. Native objective: maximise the minimum driver utility (max-min).",
            "**Strength:** simple, fast, explicit bound on efficiency loss.",
            "**Limitation:** decides one time step at a time (myopic); Kang et al. call "
            "max-min a restricted view of fairness and swap in Var(totals).",
            "**In my harness:** Hungarian matching, then reassignment within a 15% "
            "utility-loss budget whenever it strictly reduces Var(totals).",
            f"**Evidence:** PT/FT ratio {f2(V.t1.loc['REASSIGN'].rate_group_ratio)}, "
            f"{int(V.t1.loc['REASSIGN'].n_idle_drivers)} idle drivers - the most of any "
            "method in the main run.",
            "**Link to my work:** shows the premium also appears in a non-learning, "
            "optimisation-based method, so it comes from the totals objective itself.",
        ]),
        ("Shi et al. 2021 - LAF (Learning to Assign, Fair)", [
            "**Problem:** fair task assignment in large-scale ride-hailing.",
            "**Approach:** an MDP re-weights each driver-request edge to promote "
            "fairness; the Hungarian algorithm then finds the optimal matching.",
            "**Strength:** the matching inside each step is optimal, not greedy.",
            "**Limitation:** fairness again on totals (as modified by Kang et al.).",
            "**In my harness:** fairness-penalised edge weights + Hungarian matching. "
            "Note: the run did not pass a learned value table, so the MDP re-weighting "
            "term is off (see B10).",
            f"**Evidence:** the highest total value among the baselines "
            f"({f0(V.t1.loc['LAF'].total_utility)}) but the largest pay premium "
            f"({f2(V.t1.loc['LAF'].rate_group_ratio)}) and between-group gap "
            f"({V.t1.loc['LAF'].rate_var_between:.4f}).",
            "**Link to my work:** optimal matching on a totals objective makes the pay "
            "transfer stronger, not weaker.",
        ]),
        ("Background works (cited by the base paper; not reproduced)", [
            "Nanda et al. 2020 (AAAI) and Ma, Xu and Xu 2020: limits on the "
            "profit-fairness trade-off and group-level fairness in online matching.",
            "Sühr et al. 2019 (KDD): two-sided fairness for repeated matchings.",
            "Xu and Xu 2020; Sun et al. 2022 (KDD): income equality and long-term "
            "fairness with repositioning.",
            "Cook et al. 2021: measured hourly earnings gaps among Uber drivers.",
            "I know these only at the level of their one-line idea from the base paper's "
            "related-work section and my paper draft's bibliography.",
        ]),
    ]
    for title, lines in blocks:
        G.p(f"**{title}**", color=None, after=2, before=4)
        G.bullets(lines, size=9.6)

    G.h("B2.3 The exact research gaps (from my GAP document)", 3)
    G.table(["Gap", "What the paper does", "Why it is a problem", "My proposed fix"], [
        ["**Gap 1a** - static utility",
         "U = Geo(dropoff, pickup) - Geo(pickup, driver); Sec. 5.1 replaces travel time "
         "with one period mean per route",
         "A 5 km trip at 2 PM and at 6 PM peak traffic get the same value; real time "
         "cost is ignored",
         "Make utility time and traffic aware, reusing the prediction module"],
        ["**Gap 1b** - group-blind fairness",
         "Fairness = Var(weekly total earnings), Eq. 2",
         "₹6,000 in 60 h and ₹6,000 in 15 h count as perfectly fair, hiding a 4x "
         "hourly gap",
         "Hourly rate; full-time and part-time groups; compare fairness within and "
         "between groups"],
        ["**Gap 2** - access fairness",
         "Checks only final earnings",
         "An online driver can sit idle (2 trips in 8 h) and the paper still calls it "
         "fair if totals match",
         "Utilisation = assigned slots / online slots per driver; its variance across "
         "drivers and groups"],
    ], widths=[1.15, 1.95, 1.95, 1.75], size=8.6,
        caption="The gaps exactly as stated in GAP_Research -MTP.pdf.")

    G.h("B2.4 Four kinds of limitation - keep them separate", 3)
    G.table(["Kind", "Items", "Source"], [
        ["**(a) Acknowledged by the original authors**",
         "Travel time recalculated as the period mean \"for simplicity\" (Sec. 5.1); "
         "drivers always accept, no cancellation \"to simplify the problem\" (Sec. 4.3); "
         "peak 2-hour data \"to reduce the training time\" (Sec. 5.2); fairness and "
         "efficiency conflict (Greedy reaches negative utility, Sec. 5.3); balancing "
         "fairness as variance grows over long horizons \"remains unresolved\" (Sec. 1). "
         "They do not discuss hours, idle time, concurrency limits, ω transfer or "
         "fleet size.",
         "paper_text.txt"],
        ["**(b) Gaps I identified from the literature review**",
         "Gap 1a (static utility), Gap 1b (hours-blind fairness), Gap 2 (no access "
         "fairness). Also: unbounded concurrency in Eq. 6; fixed ω = 0.6 with no range; "
         "unreported driver count; Eq. 4 as printed allows only one assignment in total; "
         "Eq. 3 adds km to km²; normalised fairness (Eq. 8) is negative for Greedy.",
         "GAP_Research -MTP.pdf, EQUATIONS.md Part D"],
        ["**(c) Weaknesses observed in my own experiments**",
         f"About the base method: all five totals-based methods give a "
         f"{f2(V.prior_ratio_min)}-{f2(V.prior_ratio_max)}x part-time premium; switching "
         f"the totals term on in greedy raises between-group variance "
         f"{V.sm_factor:.0f}x ({V.sm_eff.rate_var_between:.4f} -> "
         f"{V.sm_pap.rate_var_between:.4f}); its forecaster gave no measurable gain; "
         f"under its protocol 0 of {V.n_drivers} drivers can be full-time. About my "
         "method: Var(weekly totals) worse by construction; traffic-awareness alone "
         f"makes hourly-pay spread {V.iso_1a_ratevar_x:.2f}x worse; service rate "
         f"{V.d_service_pts:+.1f} points; idle drivers not always zero.",
         "outputs/*.csv, smoke_greedy_metrics.csv"],
        ["**(d) Unresolved in my current implementation**",
         "Predicted congestion is trained but not used in dispatch; the weight-sweep "
         "dominance claim uses a mismatched baseline; some ablations differ in training "
         "budget; minor forecaster leakage; citation and label errors in the short paper. "
         "Full list with evidence in B10.",
         "code review for this guide"],
    ], widths=[1.6, 4.0, 1.2], size=8.5,
        caption="Separating what the authors said, what I found, what I measured, and "
                "what is still open.")

    G.h("B2.5 Existing approach -> limitation -> how my research addresses it", 3)
    G.table(["Existing approach", "Limitation", "How I address it", "Evidence"], [
        ["U = Geo(d,s) - Geo(s,g), period-mean travel time",
         "Ignores traffic and time of day",
         "Congestion multiplier c from a 48-profile travel-time table; "
         "U = Geo(d,s)/c - Geo(s,g)·c; equal to the paper at c = 1",
         f"{V.audit['ratio_median']:.2f}x median swing; {V.sign_flip:.1f}% sign flips"],
        ["Fairness = Var(weekly totals)",
         "Blind to hours; creates a part-time premium",
         "Hourly rate ρ = o/H; Var(ρ) split within/between; separate weights",
         f"Ratio {f2(k.rate_group_ratio)} -> {f2(V.o.rate_group_ratio)}; between "
         f"{V.d_between:+.1f}%"],
        ["No access measure",
         "Idle drivers invisible",
         "Utilisation ν = busy/online; Var(ν) penalty; opportunity-normalised version",
         f"Var(ν) {V.d_util_var:+.1f}%; normalised {V.d_util_adj:+.1f}%"],
        ["Unlimited concurrent trips; 1-hour steps",
         "\"Busy\" undefined; impossible workloads",
         "Occupancy: busy for drive-to-pickup + trip time; 5-minute decisions",
         f"Paper's workload = {V.paper_over}x capacity"],
        ["Location-only state",
         "Policy cannot see who is behind",
         "State adds pay-deficit and work-deficit levels (5 x 5)",
         "Enables learning; not separately ablated"],
        ["Fixed ω = 0.6",
         "Does not transfer; access term inert",
         "ω calibrated from an efficiency-only warm-up run",
         f"Uncalibrated penalty ≈{V.omega_bad_util / V.omega_bad_pen:.0f}x too small"],
        ["Peak 2 h/day; fleet size unreported",
         "Max 14 h/week, no full-timers; not reproducible",
         f"Full-day timeline; {V.n_drivers} simulated drivers with shifts",
         f"Paper protocol: 0 of {V.n_drivers} reach 40 h; n = {V.paper_n:.0f} recovered"],
    ], widths=[1.55, 1.45, 2.2, 1.6], size=8.4,
        caption="How each limitation of existing work is addressed.")


# ==========================================================================
def b3_method(G, V, F):
    k, o = V.k, V.o
    G.h("B3. Baseline method and proposed method", 2)

    G.h("B3.1 The baseline (Kang et al.) in simple words", 3)
    G.p("Think of a central dispatcher. Every time step it looks at waiting requests and "
        "free drivers. For each possible pairing it computes a value: how far the "
        "passenger travels (paid) minus how far the driver must drive empty to reach "
        "them (unpaid). It also adds a penalty if the pairing makes weekly totals more "
        "unequal. A learned table of \"how good is it to be at this place\" helps it "
        "look ahead. A forecaster predicts future requests, and the learner trains on "
        "those predicted requests too.")
    G.table(["Paper's equation", "Formula", "Plain meaning"], [
        ["Utility (Sec. 3.1)", "U(r,v) = Geo(d_r, s_r) - Geo(s_r, g_v)",
         "paid distance minus empty distance to the pickup"],
        ["Efficiency (Eq. 1)", "π(M) = Σ_v o_v", "total utility over all drivers"],
        ["Fairness (Eq. 2)", "F(M) = Var(o_v)", "spread of weekly totals; 0 = all equal"],
        ["Objective (Eq. 3)", "max π(M) - λ F(M)", "value minus a price on unfairness"],
        ["Reward (Eq. 6)", "r = Σ_(a in A_v) [Geo(d_a,s_a) - Geo(s_a,g_v)]",
         "sum over all requests given to v in one step (no limit on how many)"],
        ["Scalarisation (Eq. 7)", "SR = Σ_v r_v - λ ω Var(r_v); λ=1, ω=0.6",
         "the single score the learner maximises"],
        ["Normalised fairness (Eq. 8)", "F̂ = σ(U) / mean(U)", "spread relative to the mean"],
    ], widths=[1.45, 2.6, 2.75], size=8.6,
        caption="The base paper's formulas.")

    G.h("B3.2 My proposed method in one paragraph", 3)
    G.p("I keep the same learner (tabular MOMAQL), the same dataset, the same week-long "
        "horizon and the same idea of training on forecast requests. I change **what "
        "it optimises** and **the world it acts in**: the ride value becomes "
        "traffic-aware, a driver is busy for the real duration of a trip, fairness is "
        "measured on hourly pay split into within-group and between-group parts, a "
        "second penalty evens out access to work, the learner can see how far behind "
        "each driver is, and the scale weights are measured instead of guessed.")

    G.h("B3.3 Change by change", 3)
    changes = [
        ("1. Traffic-aware ride value (Gap 1a)",
         "A slow paid trip is worth less; a slow empty drive costs more.",
         "c_p(a,b) = τ_p(a,b) / τ̄(a,b), clipped to [0.5, 3]; "
         "U_p = Geo(d,s)/c_p(s,d) - w·Geo(s,g)·c_p(g,s), w = 1. Exactly the paper's U "
         "when c = 1 (checked: max |ΔU| = 0).",
         "ltf/data/traveltime.py (build), ltf/utility.py (UtilityModel.c, trip_value, "
         "deadhead_cost, assert_reduction)"),
        ("2. Occupancy and 5-minute decisions (prerequisite for Gap 2)",
         "A driver who takes a ride is busy until it ends.",
         "busy slots = max(1, ceil((τ(g,s) + τ(s,d)) / 5 min)); decisions every 5 "
         "minutes (2,016 per week) instead of every hour.",
         "ltf/utility.py (occupancy_slots), ltf/sim/env.py (busy_until)"),
        ("3. Hourly-pay fairness with a group split (Gap 1b)",
         "Compare pay per hour, inside groups and between groups.",
         "ρ_v = o_v / H_v (H ≥ 2 h); Var(ρ) = within + between (law of total "
         "variance); penalty ω_ρ[λ_w ΔVar_within + λ_b ΔVar_between].",
         "ltf/metrics/fairness.py (decompose_variance), ltf/methods/base.py "
         "(VarianceTracker), ltf/methods/momaql.py (_penalty)"),
        ("4. Access-to-work fairness (Gap 2)",
         "Even out how much of their online time drivers spend working.",
         "ν_v = busy slots / online slots; penalty ω_ν λ_ν ΔVar(ν); report raw and "
         "opportunity-normalised Var(ν).",
         "momaql.py (_penalty), fairness.py (opportunity_normalised_utilisation)"),
        ("5. Fairness-aware state",
         "The learner is told roughly how far behind each driver is.",
         "V[time profile, node, bucket]; bucket = 5 pay-deficit x 5 work-deficit levels "
         "(z-score cut points -1, -0.33, 0.33, 1) -> 48 x 87 x 25 = 104,400 entries.",
         "momaql.py (_bucket)"),
        ("6. Calibrated scale weights",
         "Put penalties and ride value on the same scale.",
         "ω_x = mean|u| / (2·mean|x|·dx/n) from an efficiency-only warm-up: "
         f"ω_total {V.omega_total:.2f}, ω_ρ {V.omega_rate:,.0f}, ω_ν {V.omega_util:,.0f}.",
         "base.py (calibrate_omegas)"),
        ("7. A realistic test setting",
         "Full days, real shifts, contested demand.",
         f"Full-day timeline; {V.n_drivers} drivers ({V.n_ft} FT, {V.n_pt} PT); request "
         f"sampling solved so offered load ≈ 0.60 ({V.n_requests:,} requests).",
         "ltf/sim/timeline.py, drivers.py, requests.py"),
    ]
    G.table(["Change", "Simple idea", "Technical form", "Where in the code"],
            [list(c) for c in changes], widths=[1.4, 1.45, 2.45, 1.5], size=8.4,
            caption="What I changed relative to the base paper.")

    G.h("B3.4 The central chain: gap -> change -> implementation -> test -> result -> meaning", 3)
    G.figure(F["chain"], 6.7, "Each gap followed from the problem to the measured result "
             "(diagram drawn for this guide).")
    G.table(["Gap", "Change", "Implementation", "Evaluation", "Observed result",
             "Practical meaning"], [
        ["1a traffic", "c and U_p", "traveltime.py, utility.py",
         "reduction test; one-gap-at-a-time; ablation",
         f"{V.sign_flip:.1f}% sign flips; alone, pay spread x{V.iso_1a_ratevar_x:.2f} "
         "worse; efficiency effect not cleanly measurable",
         "Better valuation, but it must be paired with fairness"],
        ["1b hours", "ρ, within/between", "fairness.py, base.py, momaql.py",
         "main table; seeds; money; horizon; sweep",
         f"ratio {f2(k.rate_group_ratio)} -> {f2(o.rate_group_ratio)}; between "
         f"{V.d_between:+.1f}%; utility {V.d_util:+.1f}%",
         "Equal pay per hour across groups for a small cost"],
        ["2 access", "occupancy, ν, Var(ν)", "env.py, utility.py, momaql.py",
         "main table; w/o-utilisation ablation; one-gap-at-a-time",
         f"Var(ν) {V.d_util_var:+.1f}%; removing the term makes it {V.noutil_worse:.0f}% "
         "worse",
         "Fewer drivers left waiting with the app open"],
    ], widths=[0.75, 0.95, 1.15, 1.3, 1.6, 1.05], size=8.2,
        caption="The chain for each gap (main run unless stated).")

    G.h("B3.5 Assumptions", 3)
    G.bullets([
        "Drivers always accept the trip they are given (same as the paper).",
        "One passenger trip at a time (capacity 1, ride-hailing not pooling).",
        "Driver hours and shifts are simulated (the data has no driver IDs); groups are "
        f"fixed at creation: full-time drawn from 40-55 h, part-time from 8-20 h "
        f"(realised: {V.ft_ge40} of {V.n_ft} full-timers reach 40 h; minimum "
        f"{V.h_ft_min:.1f} h).",
        "A driver is not sent more than 5 km to a pickup.",
        "Ride value is in km-equivalent units (the paper's convention); a money version "
        "uses $3.95 per km measured from the data.",
        "Hourly rate is computed only for drivers online at least 2 hours.",
        "Travel times and congestion come from the month-level 48-profile table.",
    ], size=9.8)

    G.h("B3.6 Advantages and limitations of the approach", 3)
    G.table(["Advantages", "Limitations"], [
        ["Hours-aware: fixes the part-time premium directly",
         "Redistributive: part-timers' hourly pay falls (money run: PT "
         f"-${abs(V.money_pt_change):.2f}/h, FT +${V.money_ft_gain:.2f}/h)"],
        ["Exact within/between split (an identity, not a heuristic)",
         "Looks worse on the paper's own yardstick, Var(weekly totals)"],
        ["Paper is a special case (c = 1, totals target, λ_b = λ_ν = 0)",
         "Traffic term alone hurts fairness; its efficiency gain is unproven"],
        ["Separate weights make the group balance a visible policy dial",
         "Three weights to set; sweep is a coordinate search, not a global optimum"],
        ["Exact O(1) variance updates keep dispatch fast",
         "Simulated drivers, one city, one month, 200 drivers"],
    ], widths=[3.4, 3.4], size=8.8)

    G.h("B3.7 What is new, and what is not", 3)
    G.table(["Category", "Items"], [
        ["**Reproduced** (existing methods re-implemented)",
         "Kang et al. objective with MOMAQL and forecast-based training; Greedy, "
         "REASSIGN, LAF, Balance Ride-Pooling from the paper's descriptions; the paper's "
         "metrics (Eq. 1, 2, 8)."],
        ["**Adapted** (changes needed to run the study)",
         "Full-day timeline instead of peak 2 h; 5-minute slots; test week shifted to "
         "25-31 March (1 April is in the April file); simulated 200-driver fleet; "
         "request rate solved for offered load 0.60 instead of a 5% sample; 87-node "
         "graph; forecast-in-action-space implemented as an extra synthetic training week."],
        ["**Implementation improvements** (engineering)",
         "Exact O(1) incremental variance marginals (verified to 7.1e-15); measured ω "
         "calibration; 25+ verification assertions; every report number generated from "
         "result files."],
        ["**New research contributions** (supported by evidence here)",
         "1) Proposition 1 plus measurement that totals-fairness creates a part-time "
         "hourly premium across five methods. 2) An hours-aware, group-decomposed "
         "objective with access fairness that reaches near parity at a small cost, "
         "robust over 3 seeds and money units. 3) Measured size of the traffic effect "
         "and a utility that strictly generalises the paper's. 4) Reproducibility "
         "findings (n = 20, 36x capacity, ω not transferable)."],
        ["**Not claimed**",
         "That traffic-awareness improves efficiency; that the forecaster helps; that "
         "12 of 20 weight settings dominate on all six metrics (only against a "
         "mismatched baseline, see B10); novelty outside the papers studied (a wider "
         "search for hours-aware fairness in other fields is still needed)."],
    ], widths=[1.9, 4.9], size=8.7, first_bold=False)


# ==========================================================================
def b4_equations(G, V):
    G.h("B4. The key equations, explained simply", 2)
    G.p("Each equation is explained in words first, then symbol by symbol.")

    # -- utility -----------------------------------------------------------
    G.h("B4.1 Congestion multiplier and traffic-aware ride value (Gap 1a)", 3)
    G.p("**Intuition.** Drivers are paid by distance but spend time. If a route is slower "
        "than normal right now, the paid part gives less value per minute of the "
        "driver's day, and the empty drive to the pickup costs more minutes.")
    G.eq("c_p(a,b) = τ_p(a,b) / τ̄(a,b)          U_p(r,v) = Geo(d,s) / c_p(s,d)  -  "
         "w · Geo(s,g) · c_p(g,s)", "c = 1 normal speed;  c = 2 twice as slow;  c = 0.5 "
         "twice as fast;  clipped to [0.5, 3]")
    G.table(["Symbol", "Meaning"], [
        ["τ_p(a,b)", "travel time from a to b in time profile p (weekday/weekend x hour, "
         "48 profiles)"],
        ["τ̄(a,b)", "the single period travel time the paper uses (median per route here)"],
        ["Geo(d,s)", "road distance of the paid trip, pickup s to dropoff d"],
        ["Geo(s,g)", "road distance the driver drives empty, from g to the pickup s"],
        ["w", "weight of the empty drive (1, as in the paper)"],
    ], widths=[1.2, 5.6], size=8.8)
    r = V.ride
    G.p("**A real example from the data** (busiest well-measured route of this shape, "
        f"read from cache/traveltime.npz). Driver at node {r['g']}, pickup at node "
        f"{r['s']}, dropoff at node {r['d']}: paid distance {r['geo_sd']:.2f} km, empty "
        f"drive {r['geo_gs']:.2f} km.", size=10)
    G.table(["", "Weekday 04:00", "Weekday 18:00"], [
        ["Trip time (pickup -> dropoff)", f"{r['tau_sd_off']:.1f} min",
         f"{r['tau_sd_pk']:.1f} min"],
        ["Drive to pickup", f"{r['tau_gs_off']:.1f} min", f"{r['tau_gs_pk']:.1f} min"],
        ["Congestion c (trip / drive)", f"{r['c_sd_off']:.2f} / {r['c_gs_off']:.2f}",
         f"{r['c_sd_pk']:.2f} / {r['c_gs_pk']:.2f}"],
        ["Paper's value (any time)", f"{r['u_paper']:.2f}", f"{r['u_paper']:.2f}"],
        ["Traffic-aware value", f"**{r['u_time_off']:.2f}**", f"**{r['u_time_pk']:.2f}**"],
        ["Driver busy for", f"{r['busy_off']:.1f} min = {r['slots_off']} slots",
         f"{r['busy_pk']:.1f} min = {r['slots_pk']} slots"],
    ], widths=[2.4, 2.2, 2.2], size=8.8,
        caption="The same ride at two times of day (period travel times "
                f"τ̄ = {r['tbar_sd']:.1f} and {r['tbar_gs']:.1f} min).")
    G.p("The paper gives the same value at both times. The traffic-aware value is "
        f"{r['u_time_off'] / r['u_time_pk']:.1f}x higher at 4 a.m., because the same "
        "driver-minutes buy much more distance. EQUATIONS.md also gives a made-up "
        "example: an 8 km trip with a 2 km empty drive is worth 6.00 in the paper; "
        "12.13 at c = 0.6; 0.00 at c = 2; and with a 5 km empty drive at c = 2 it is "
        "-6.00, a loss the paper scores as +3.00. That sign change is what happens in "
        f"{V.sign_flip:.1f}% of {V.n_triples:,} random well-measured cases.")

    # -- occupancy -----------------------------------------------------------
    G.h("B4.2 Occupancy (makes Gap 2 measurable)", 3)
    G.eq("busy slots = max( 1, ceil( (τ_p(g,s) + τ_p(s,d)) / 5 min ) )",
         "the driver is unavailable until the trip ends")
    G.p("Without this, the paper lets one driver hold many trips at once, so \"was this "
        "driver busy?\" has no answer. Rounding up never releases a driver early.")

    # -- rate + decomposition ---------------------------------------------
    G.h("B4.3 Hourly pay and the within/between split (Gap 1b)", 3)
    G.eq("ρ_v = o_v / H_v          Var(ρ) = E_g[ Var(ρ | g) ]  +  Var_g( E[ρ | g] )",
         "within-group part + between-group part (law of total variance)")
    G.table(["Symbol", "Meaning"], [
        ["o_v", "driver v's total value (earnings) for the week"],
        ["H_v", "hours online, idle time included (drivers under 2 h are skipped)"],
        ["g", "group: full-time or part-time"],
        ["E_g[Var(ρ|g)]", "**within**: average spread inside each group, weighted by "
         "group size"],
        ["Var_g(E[ρ|g])", "**between**: spread of the two group averages around the "
         "overall average"],
    ], widths=[1.4, 5.4], size=8.8)
    ft = np.array([100.0, 110.0])
    pt = np.array([390.0, 410.0])
    allr = np.concatenate([ft, pt])
    within = 0.5 * ft.var() + 0.5 * pt.var()
    between = 0.5 * (ft.mean() - allr.mean()) ** 2 + 0.5 * (pt.mean() - allr.mean()) ** 2
    G.p(f"**Worked example** (EQUATIONS.md). Full-timers earn {ft[0]:.0f} and {ft[1]:.0f} "
        f"per hour, part-timers {pt[0]:.0f} and {pt[1]:.0f}. Within = {within:,.2f}; "
        f"between = {between:,.2f}; total = {allr.var():,.2f} = within + between. "
        f"{100 * between / allr.var():.1f}% of the inequality is between groups: a "
        "structural pay gap, not individual luck. Variance of totals cannot tell these "
        "apart. In code, within + between = total is checked to a relative error of "
        f"{V.err_decomp}.")
    G.eq("PT/FT ratio = mean(ρ | part-time) / mean(ρ | full-time)",
         "1.00 = equal pay per hour;  above 1 = part-timers paid more per hour")

    # -- utilisation -----------------------------------------------------------
    G.h("B4.4 Utilisation and its fair-opportunity version (Gap 2)", 3)
    G.eq("ν_v = busy slots / online slots          ν_adj,v = ν_v / opportunity_v",
         "opportunity_v = average share of drivers busy during the slots v was online")
    G.p("Raw utilisation mixes two things: the platform starving a driver, and a driver "
        "who chose to work at 4 a.m. when there is little demand. The normalised version "
        "compares each driver with peers online at the same times (1.0 = as good as a "
        "typical peer). Both are reported, because raw overstates unfairness and "
        "normalised could hide real starvation. Known weaknesses: a small self-bias "
        f"(about 1/{V.conc_med}, since a median {V.conc_med} drivers are online) and "
        "instability when almost nobody is online.")

    # -- unified score ---------------------------------------------------------
    G.h("B4.5 The unified score (the objective my learner optimises)", 3)
    G.eq("score = Σ_v u_v  -  ω_ρ [ λ_w Var_within(ρ) + λ_b Var_between(ρ) ]  -  "
         "ω_ν λ_ν Var(ν)", "Equation (1) of the short paper")
    G.table(["Symbol", "Meaning in simple words", "Value used"], [
        ["Σ_v u_v", "total value of the rides (efficiency)", "km-equivalent"],
        ["Var_within(ρ)", "unequal hourly pay among peers in the same group", "-"],
        ["Var_between(ρ)", "unequal hourly pay between full-time and part-time", "-"],
        ["Var(ν)", "unequal chances to work (utilisation)", "-"],
        ["λ_w, λ_b, λ_ν", "how much we care about each kind of fairness",
         "1, 16, 0.5 (from the sweep)"],
        ["ω_ρ, ω_ν", "unit converters so penalties and ride value are comparable",
         f"{V.omega_rate:,.0f}, {V.omega_util:,.0f} (calibrated)"],
    ], widths=[1.35, 3.55, 1.9], size=8.8)
    G.p("In practice the dispatcher does not recompute whole variances. For each "
        "candidate pairing it asks: **by how much would this one assignment change each "
        "variance?** That change is the penalty. λ_b = 16 looks large only because ω_ρ "
        "is calibrated on the total rate variance, of which the between part is small.")

    # -- marginal ---------------------------------------------------------------
    G.h("B4.6 How one assignment changes a variance (the key intuition)", 3)
    G.eq("ΔVar = (2·x_j·dx + dx²)/n  -  (2·S·dx + dx²)/n²   ≈   (2·dx / n) · (x_j - mean)",
         "x_j = driver j's current value, dx = what this ride adds, S = sum over drivers")
    G.p("Read the right-hand side: the penalty is roughly proportional to **how far above "
        "average the driver already is**. For a driver below average it is negative, "
        "i.e. a bonus. Under the old rule x is the weekly total, so part-timers (low "
        "totals because they work fewer hours) get bonuses. Under my rule x is hourly "
        "pay, so whoever is behind per hour gets the bonus. The formula is exact "
        f"(checked against brute force to {V.err_marg}) and costs O(1) per candidate.")

    # -- MOMAQL -----------------------------------------------------------------
    G.h("B4.7 The learner: MOMAQL score and learning rule", 3)
    G.eq("score(i, j) = [ U_ij - penalty_ij ]  +  γ^k · V[p', d_i, b]  -  V[p, g_j, b]",
         "k = busy slots of the trip, γ = 0.9, V = learned value table")
    G.bullets([
        "**V[p, node, b]** = how good it is (for future rides) to be at this node, at "
        "this time profile, with this fairness-deficit level. 48 x 87 x 25 entries.",
        "**γ^k** discounts the future by the trip length, so long trips that lock a "
        "driver up are discounted more (the paper's timeless reward cannot do this).",
        "**Dispatch:** take the pair with the highest score, remove that request and "
        "driver, update the fairness trackers, repeat; stop when the best score ≤ 0 "
        "(the paper's no-action option).",
        "**Learning (temporal difference):** V[s] <- V[s] + 0.1 x (reward + γ^k V[s'] - "
        "V[s]); exploration ε from 0.9 down to 0.05 over 40 episodes; 60 episodes in the "
        "main run, over the real week 18-24 March plus a synthetic week of forecast "
        "requests.",
    ], size=9.8)

    # -- omega ---------------------------------------------------------------------
    G.h("B4.8 Calibrating ω instead of guessing it", 3)
    G.eq("ω_x = mean|u| / ( 2 · mean|x| · dx / n )",
         "chosen so a typical assignment's penalty is about as big as a typical ride's value")
    G.p("Variance has squared units, so its size depends on the fleet, the horizon and "
        "the quantity. With an uncalibrated weight, the access penalty was about "
        f"{V.omega_bad_pen} against a typical ride value of {V.omega_bad_util} - "
        f"roughly {V.omega_bad_util / V.omega_bad_pen:.0f}x too small - so removing it "
        "changed nothing and the ablation table came out backwards. Measured from an "
        f"efficiency-only warm-up: ω_total = {V.omega_total:.2f}, ω_ρ = "
        f"{V.omega_rate:,.0f}, ω_ν = {V.omega_util:,.0f}.")

    # -- proposition ---------------------------------------------------------------
    G.h("B4.9 Proposition 1 (why the old rule must create the gap)", 3)
    G.callout("Proposition 1 - equal weekly totals and equal hourly pay cannot both hold", [
        "Two drivers are online for H1 and H2 hours, with H1 ≠ H2.",
        "If both earn the same total o, their rates are o/H1 and o/H2: different.",
        "If both earn the same rate r, their totals are r·H1 and r·H2: different.",
        "So both can be equal only when H1 = H2. Pushing totals together across unequal "
        "hours must push hourly rates apart, and vice versa.",
        "Consequence: my method must look worse on Var(weekly totals) "
        f"({f0(V.k.fairness_total_var)} -> {f0(V.o.fairness_total_var)}). That is "
        "expected, not a failure.",
    ], fill="EEF2F7", size=9.8)

    # -- toy example -------------------------------------------------------------------
    G.h("B4.10 Worked dispatch decision: old rule vs new rule", 3)
    t = V.toy
    G.p("**Illustrative numbers** (invented and rounded so they are easy to follow; the "
        "arithmetic uses the project's exact variance formula). Four drivers; one "
        "request that only A or B can take.", size=10)
    names = ["A", "B", "C", "D"]
    groups = ["full-time", "part-time", "full-time", "part-time"]
    rows = []
    for i, nm in enumerate(names):
        u = t["u"].get(nm, "-")
        rows.append([nm, groups[i], f"{t['hours'][i]:.0f} h", f"{t['rate'][i]:.1f}",
                     f"{t['total'][i]:.0f}", f"{u}" if u != "-" else "-"])
    G.table(["Driver", "Group", "Hours", "Pay per hour so far", "Weekly total so far",
             "Value of this ride"], rows, widths=[0.7, 1.1, 0.8, 1.45, 1.45, 1.3], size=8.8)
    G.table(["", "Driver A (full-time)", "Driver B (part-time)", "Winner"], [
        ["Old rule: change in Var(weekly totals)", f"{t['dvar_total_A']:+.2f}",
         f"{t['dvar_total_B']:+.2f}", ""],
        [f"Old score = value - {t['omega_total']} x change", f"{t['score_old_A']:.2f}",
         f"{t['score_old_B']:.2f}", f"**{t['winner_old']}**"],
        ["New rule: change in Var(hourly pay)", f"{t['dvar_rate_A']:+.4f}",
         f"{t['dvar_rate_B']:+.4f}", ""],
        [f"New score = value - {t['omega_rate']:.0f} x change", f"{t['score_new_A']:.2f}",
         f"{t['score_new_B']:.2f}", f"**{t['winner_new']}**"],
    ], widths=[2.6, 1.45, 1.45, 1.3], size=8.8,
        caption="One decision under the two rules (ω values here are illustrative).")
    G.p(f"The old rule hands the ride to B, whose weekly total ({t['total'][1]:.0f}) is "
        f"below average ({t['mean_total']:.1f}) only because B worked 10 hours. Per hour, "
        f"B is already the best-paid driver ({t['rate'][1]:.1f} vs average "
        f"{t['mean_rate']:.1f}). The new rule sees that and gives the ride to A, who is "
        "behind per hour. Repeat this thousands of times a week and you get the "
        f"{f2(V.k.rate_group_ratio)}x premium. The real method also splits the penalty "
        "into within and between parts, adds the access term, and adds the learned "
        "future value; this example keeps only the core idea.")
