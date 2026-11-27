"""Part B, sections B5-B7: research workflow, technical pipeline, experiments."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

KANG = "Kang et al. (reproduced)"
OURS = "Ours (Gap 1+2)"


def f0(x):
    return f"{x:,.0f}"


def f2(x):
    return f"{x:.2f}"


def pc(new, old):
    return 100.0 * (new / old - 1.0)


# ==========================================================================
def b5_workflow(G, V, F):
    a = V.audit
    G.h("B5. The complete research workflow, with a running example", 2)
    G.figure(F["workflow"], 6.7, "The research journey in 12 stages (diagram drawn for "
             "this guide).")
    rows = [
        ["1 Define the problem", "Framed fair pay for drivers who work different hours",
         "Dispatch decides income", "Domain reading",
         "Research question", "Stage 2"],
        ["2 Study the base paper", "Read Kang et al. line by line; listed every "
         "equation and setting", "Know exactly what is assumed", "lncs14949217.pdf",
         "Equation list; unreported settings (n, nodes, MLP width)", "Stage 3"],
        ["3 Identify gaps", "Wrote the GAP document: 1a, 1b, 2", "Target the work",
         "Paper equations", "GAP_Research -MTP.pdf", "Stages 4, 7"],
        ["4 Measure the gaps", "Measured them on the paper's own data",
         "Turn arguments into numbers", "Cleaned trips, fleet",
         f"{a['ratio_median']:.2f}x travel-time swing; {V.sign_flip:.1f}% sign flips; "
         f"{V.hidden_gap:.1f}x hidden gap", "Motivation, paper"],
        ["5 Build data + simulator", "Cleaned 12.2M rows, built 87 nodes, distance, "
         "travel-time and demand tables, 200-driver fleet, request stream",
         "The data has no drivers, hours or busy time", "yellow_tripdata_2016-03.csv",
         "cache/*.npz, trips.parquet, scenario", "Stages 6-8"],
        ["6 Reproduce baselines", "Implemented Greedy, REASSIGN, LAF, Balance "
         "Ride-Pooling and the Kang objective in one harness", "Like-for-like comparison",
         "Paper's descriptions", "ltf/methods/*", "Stage 8"],
        ["7 Design + implement fix", "Traffic-aware value, occupancy, hourly-pay "
         "within/between, access term, deficit state, ω calibration",
         "Close each gap", "Gap document, measurements", "utility.py, env.py, "
         "fairness.py, momaql.py", "Stage 8"],
        ["8 Run experiments", "Main comparison, ablations, one gap at a time, "
         "horizon, sweep, seeds, money units, paper protocol", "Test each claim",
         "Bench (setup.py)", "outputs/*.csv, logs", "Stage 9"],
        ["9 Evaluate", "Scored every run on the paper's metrics and the gap metrics",
         "Same yardsticks for all", "Episode results", "Metrics rows", "Stage 10"],
        ["10 Compare + analyse", "Compared against the reproduced base method under "
         "identical conditions", "Attribute effects", "CSV files",
         "Tables and figures", "Stage 11"],
        ["11 Limits", "Recorded what did not work and what is open",
         "Honest claims", "All results", "Limitations lists, B10", "Stage 12"],
        ["12 Write up", "Short paper (DOCX + LaTeX), reports; numbers loaded from CSVs",
         "Communicate", "Results + figures", "short_paper/*", "Interview"],
    ]
    G.table(["Stage", "What I did", "Why", "Input", "Output", "Used by"], rows,
            widths=[1.05, 1.75, 1.0, 1.05, 1.25, 0.7], size=7.9,
            caption="Each stage: what, why, input, output, and where the output goes.")

    p = V.pair
    G.h("Running example: two real drivers from the simulated fleet", 3)
    G.p(f"Follow drivers **#{p['a']}** ({p['group_a']}, {p['arch_a']} shift archetype, "
        f"{p['ha']:.0f} hours in the test week) and **#{p['b']}** ({p['group_b']}, "
        f"{p['arch_b']} archetype, {p['hb']:.0f} hours) through the pipeline. Source: "
        "outputs/gap1b_blindspot_pairs.csv and phase2_driver_fleet.csv.")
    G.bullets([
        "**Data stage.** Neither driver exists in the taxi file. drivers.py creates them "
        "with fixed shift patterns and a home location drawn from where pickups happen.",
        f"**Gap stage (a thought experiment).** If both ended the week with the same "
        f"total, {p['total']:,.0f}, the paper's Var(totals) would be 0. Per hour: "
        f"#{p['a']} earns {p['ra']:.1f}, #{p['b']} earns {p['rb']:.1f} - a {p['gap']} "
        "gap the paper cannot see.",
        "**Dispatch stage.** In a 5-minute slot where both are free near a request, the "
        "old rule gives a bonus to whoever has the lower weekly total - usually the "
        f"part-timer #{p['b']}. My rule gives the bonus to whoever is behind per hour "
        "(see the worked decision in B4.10).",
        f"**Evaluation stage.** fairness.py computes each driver's hourly pay; #{p['b']} "
        "counts in the part-time group mean, which feeds the between-group variance and "
        "the PT/FT ratio.",
        f"**Result stage.** Group means in the main run: base method FT "
        f"{V.k.rate_full_time:.2f} vs PT {V.k.rate_part_time:.2f} per hour; mine FT "
        f"{V.o.rate_full_time:.2f} vs PT {V.o.rate_part_time:.2f}. (Per-driver outcomes "
        "for #21 and #186 are not stored in the result files, so this example does not "
        "quote them.)",
    ], size=9.7)


# ==========================================================================
def b6_pipeline(G, V, F):
    G.h("B6. The technical implementation pipeline", 2)
    G.figure(F["pipeline"], 6.7, "What each part of the code produces, from the raw file "
             "to the result files (diagram drawn for this guide).")

    G.h("B6.1 Tools and libraries", 3)
    G.table(["Tool", "Version", "Used for"], [
        ["Python", "3.14.3", "everything"],
        ["NumPy / pandas / PyArrow", "2.5.2 / 3.0.5 / 25.0.1",
         "arrays, tables, parquet cache"],
        ["SciPy", "1.18.0", "linear_sum_assignment (Hungarian) in REASSIGN and LAF"],
        ["PyTorch", "2.13.0", "forecaster; runs on CUDA, Apple MPS or CPU (MPS was used)"],
        ["Matplotlib", "3.11.1", "figures"],
        ["python-docx / pypdf", "1.2.0 / 6.15.0", "reports; reading the PDFs"],
    ], widths=[1.8, 1.6, 3.4], size=8.8,
        caption="From requirements.txt (pinned). scikit-learn is listed but not imported "
                "by the research code.")

    G.h("B6.2 Every important component", 3)
    comps = [
        ["Config\nltf/config.py",
         "One object holds every setting (grid, filters, fleet, utility, weights, RL). "
         "Config.paper_faithful() switches to the paper's protocol.",
         "Reproducibility; one place to change a setting. Without it, runs drift apart.",
         "Lets every experiment differ in exactly one documented setting."],
        ["Cleaning + nodes\nltf/data/prepare.py\nprepare, build_nodes, build_trips",
         "Two streaming passes over the 1.9 GB CSV in 1.5M-row chunks; Manhattan box "
         "and sanity filters; 0.01 deg grid, cells with ≥ 2,000 endpoints become nodes "
         "at the mean of their points.",
         f"An MDP needs a finite set of places. Without filtering, GPS errors "
         f"({V.audit['anomalies']['dist_gt_1000mi']} trips recorded as longer than 1,000 "
         "miles) would corrupt every average.",
         f"{V.kept_rows:,} trips and {V.audit['n_nodes']} nodes underpin every table."],
        ["Distance graph\nltf/data/graph.py\nbuild_graph, RoadGraph",
         "Median observed trip distance per ordered node pair; rotated-L1 (29 deg) "
         "fallback fitted by weighted least squares for unseen pairs; diagonal = "
         "intra-node distance.",
         f"The paper's Geo(a,b) is never specified. Check: circuity {V.circuity:.3f} vs "
         "about 1.3 for New York. Floyd-Warshall was tested and rejected (it shortened "
         "74% of pairs).",
         "Defines the ride value in both the paper's and my utility."],
        ["Travel time + congestion\nltf/data/traveltime.py\nbuild, TravelTime",
         "87 x 87 x 48 table (weekday/weekend x 24 h). L0 = median of ≥ 30 trips; L1 = "
         "route median x citywide hour factor; L2 = distance / citywide speed. "
         "c = τ/τ̄ clipped to [0.5, 3]. Train and test copies split at 25 March.",
         f"This is Gap 1a. L0 covers {V.audit['tt_L0_cells_pct']:.1f}% of cells but "
         f"{V.audit['tt_L0_trip_pct']:.1f}% of trips. Without it, there is no traffic "
         "signal and no realistic busy time.",
         "Supplies c for the traffic-aware value and τ for occupancy."],
        ["Demand tensor\nltf/data/demand.py",
         "Request counts per origin, destination and hour (87 x 87 x 744); reconciles "
         "exactly with the trip count.",
         "Needed to train the forecaster and to place drivers where demand is.",
         "Feeds the synthetic (forecast) training week."],
        ["Timeline\nltf/sim/timeline.py",
         "2,016 five-minute slots for 25-31 March 2016; each slot mapped to one of 48 "
         "profiles; 3/1/3 day labels (not used by the methods).",
         "Hour-long steps make \"busy in this slot\" meaningless for an 11-minute trip.",
         "Makes utilisation measurable (Gap 2)."],
        ["Driver fleet\nltf/sim/drivers.py\nbuild_drivers",
         "200 drivers, 40% full-time target; weekly hours drawn 40-55 (FT) or 8-20 "
         "(PT); morning/day/evening/night archetypes; contiguous shifts; 75% of homes "
         "drawn from pickup density.",
         "The data has no driver IDs or hours, so Gaps 1b and 2 cannot be measured "
         "without a fleet. A night-shift wrap-around bug was found and fixed here.",
         f"Creates the hours difference ({V.h_sep:.2f}x) that the whole study is about."],
        ["Request stream\nltf/sim/requests.py",
         "Stratified sampling by date x hour; sampling rate solved so offered load = "
         "0.60, then corrected by measurement; synthetic week sampled from forecast "
         "demand.",
         "Using all 2.2M test-week trips would be about 200x more than 200 drivers can "
         "serve; everyone would always be busy and Var(utilisation) would be 0 for every "
         "method.",
         "Keeps fairness contested, so methods can differ."],
        ["Utility model\nltf/utility.py\nUtilityModel",
         "Paper mode (c = 1, τ̄ for time) or traffic-aware mode; distance or money "
         "units; occupancy in slots; 5 km pickup limit; reduction self-test.",
         "Single place where ride value and busy time are defined for all methods.",
         "Gap 1a lives here; the paper is a special case."],
        ["Environment\nltf/sim/env.py\nEnvironment.run",
         "Steps through every slot: free drivers x waiting requests -> value, busy "
         "time, feasibility -> policy picks pairs -> drivers busy until done. Records "
         "earnings, busy and online slots per driver.",
         "Without occupancy a driver could hold many trips at once (the paper's model).",
         "Produces every per-driver quantity the metrics need."],
        ["Variance machinery\nltf/methods/base.py\nVarianceTracker, calibrate_omegas",
         "Keeps sums and sums of squares per group; answers \"how would Var / within / "
         "between change if driver j gained dx?\" in O(1); measures ω from a warm-up run.",
         "Recomputing variances from scratch for every candidate pair every slot would "
         "be too slow; uncalibrated ω left the access term inert.",
         "Makes the fairness objective exact and fast."],
        ["Baselines\nmethods/greedy.py, classical.py",
         "Greedy (max-gain on Eq. 3, stops at gain ≤ 0); REASSIGN (Hungarian, then "
         "reassign within a 15% loss budget); LAF (fairness-weighted Hungarian).",
         "Needed for a fair comparison with the paper's baselines.",
         "Show the premium is systematic across five methods."],
        ["Learner\nltf/methods/momaql.py\nMOMAQL",
         "Value table V[profile, node, deficit bucket]; score = value - penalty + "
         "γ^k V[next] - V[now]; TD learning with ε-greedy exploration.",
         "Same learner for the base method and mine, so only the objective differs.",
         "Implements the proposed objective."],
        ["Forecaster\nltf/predict/forecaster.py\nForecaster.fit, predict_grids",
         "MLP on 16 features (lags 167-170 h, levels, calendar, distance, τ̄), trunk "
         "256-128, a demand head and a congestion head, AdamW, early stopping.",
         "The paper's prediction module; also predicts congestion for Gap 1a.",
         "Generates the synthetic training week. Its predicted congestion is not yet used "
         "by dispatch (B10)."],
        ["Metrics\nltf/metrics/fairness.py\ncompute",
         "Paper's metrics (Eq. 1, 2, 8) and gap metrics: hourly rate stats with the "
         "within/between split, PT/FT ratio, Gini, utilisation raw and normalised, idle "
         "drivers.",
         "One scoring function for every method, so comparisons are like-for-like.",
         "Answers the research question in numbers."],
        ["Runners + reports\nscripts/*.py, ltf/experiments/setup.py",
         "run_experiments, run_gap_isolation, run_sweeps, run_robustness, "
         "run_forecaster; verify_phase1/2; make_figures; report generators.",
         "Repeatable experiments; every report number read from CSV.",
         "Produces all evidence in this guide."],
    ]
    G.table(["Component (file / function)", "What it does and how",
             "Why it is needed / what if missing", "Contribution"], comps,
            widths=[1.45, 2.35, 1.85, 1.15], size=7.9,
            caption="Component by component.")

    G.h("B6.3 Inside one 5-minute decision (sim/env.py + methods/momaql.py)", 3)
    G.bullets([
        "Mark which drivers are online (from their shifts) and free (their last trip "
        "has ended). A driver starting a new shift returns to their home node.",
        "Collect the requests that arrive in this slot. If no driver is online, they "
        f"are unservable ({V.zero_reqs} of {V.n_requests:,} requests fall in such "
        "slots, so service rates use "
        f"{V.servable:,} servable requests).",
        "For every free driver x waiting request: ride value U, busy slots, and whether "
        "the pickup is within 5 km.",
        "The policy scores every feasible pair and picks greedily: best pair, update the "
        "fairness trackers, repeat; stop when the best score ≤ 0.",
        "Apply the assignments: add value to the driver's total, mark busy until the "
        "trip ends, move the driver to the dropoff node, log the assignment.",
    ], numbered=True, size=9.8)

    G.h("B6.4 Reproducibility and safeguards", 3)
    G.bullets([
        "Fixed seeds (20260812 for fleet, RL and forecaster); pinned library versions.",
        "Verification scripts: verify_phase1 (25 checks on data, distances, travel time, "
        "demand and the utility reduction) and verify_phase2 (timeline, fleet, request "
        "stream, supply/demand regime) - all pass in the saved transcripts.",
        f"Mathematical checks: within + between = total (max relative error "
        f"{V.err_decomp}); incremental marginals vs brute force ({V.err_marg}); traffic "
        "utility = paper utility at c = 1 (max |ΔU| = 0).",
        "Leakage controls that are in place: travel-time train table built only from "
        f"trips before 25 March ({V.n_train_trips:,} trips) and test table only from "
        f"25-31 March ({V.n_test_trips:,}); test-week requests are never used for "
        "training. Open leakage issues are listed in B10.",
        "Run times (from README): data preparation ~2 min; forecaster ~3 min; main "
        "experiments ~25 min; sweep ~60 min; robustness ~60 min.",
        "Commands: .venv/bin/python -m scripts.run_experiments (and run_gap_isolation, "
        "run_sweeps, run_robustness); scripts.show_results prints all headline results "
        "from the saved CSVs in seconds.",
    ], size=9.6)


# ==========================================================================
def b7_results(G, V, F):
    k, o, t1 = V.k, V.o, V.t1
    G.h("B7. Experiments, metrics, results and comparisons", 2)

    G.h("B7.1 The experiments and the question each answers", 3)
    G.table(["#", "Experiment", "Question", "Script -> output", "Setup"], [
        ["E1", "Main comparison", "Does the new objective fix the pay gap, and at what "
         "cost, against five methods?", "run_experiments -> table1_methods.csv",
         "60 episodes; same drivers/requests"],
        ["E2", "Ablations", "What happens when one component is removed?",
         "run_experiments -> table2_ablations.csv", "mixed budgets (see E2)"],
        ["E3", "One gap at a time", "What does each gap do alone?",
         "run_gap_isolation -> gap_isolation.csv", "30 episodes; two utility worlds"],
        ["E4", "Horizon", "Does unfairness build up over the week?",
         "run_experiments -> fig4_horizon.csv", "days 1-7"],
        ["E5", "Weight sweep", "Is the result knife-edge? How do the weights act?",
         "run_sweeps -> sweep_joint_grid.csv", "20 settings, 30 episodes"],
        ["E6", "Robustness", "Money units? Other seeds? The paper's own protocol?",
         "run_robustness -> robustness.csv", "30 episodes"],
        ["E7", "Forecaster", "How good is the prediction module?",
         "run_forecaster -> forecaster_results.json", "test week held out"],
        ["E8", "Gap measurements", "Are the gaps real on the paper's data?",
         "verify_phase1/2, traveltime.report", "full month / real fleet"],
        ["E9", "Reproducibility audit", "What did the paper not report?",
         "explain_scale", "arithmetic on its Table 1"],
    ], widths=[0.35, 1.2, 2.15, 1.85, 1.25], size=8.2)

    G.h("B7.2 Metrics: what they measure and which direction is better", 3)
    G.table(["Metric", "What it measures", "How it is computed", "Better when"], [
        ["Total utility (Eq. 1)", "useful driving delivered", "sum of all drivers' "
         "ride values (km-equivalent)", "higher"],
        ["Service rate", "share of requests served", "assigned / servable requests",
         "higher"],
        ["Var(weekly totals) (Eq. 2)", "the paper's fairness", "variance of drivers' "
         "weekly totals", "lower (by the paper's view)"],
        ["Hourly pay ρ, Var(ρ)", "spread of pay per hour", "earnings / online hours "
         "(≥ 2 h); variance over drivers", "lower"],
        ["Within / between Var(ρ)", "inequality among peers / between groups",
         "law of total variance", "lower"],
        ["PT/FT ratio", "group balance in pay per hour", "mean ρ part-time / mean ρ "
         "full-time", "closer to 1.00"],
        ["Gini(ρ), CV(ρ)", "scale-free inequality", "standard formulas", "lower"],
        ["Var(ν)", "spread of access to work", "variance of busy / online slots",
         "lower"],
        ["Var(ν), normalised", "access spread after allowing for quiet hours",
         "ν divided by what peers online at the same times achieved", "lower"],
        ["Idle drivers", "drivers with no trip all week", "count", "lower"],
    ], widths=[1.45, 1.75, 2.45, 1.15], size=8.4)

    # -- E1 --------------------------------------------------------------------
    G.h("B7.3 E1 - Main comparison (all six methods, identical conditions)", 3)
    order = ["Greedy", "REASSIGN", "LAF", "Balance Ride-Pooling", KANG, OURS]
    label = {"Greedy": "Greedy (paper's Eq. 3)", KANG: "Kang et al. (reproduced)",
             OURS: "**Mine (all fixes)**"}
    rows = []
    for m in order:
        r = t1.loc[m]
        rows.append([label.get(m, m), f0(r.total_utility), f"{100 * r.service_rate:.1f}%",
                     f"{r.rate_group_ratio:.2f}", f"{r.rate_var:.3f}",
                     f"{r.rate_var_between:.4f}", f"{r.util_var:.4f}",
                     f"{r.util_adj_var:.3f}", f"{int(r.n_idle_drivers)}"])
    G.table(["Method", "Total value", "Served", "PT/FT ratio", "Var(ρ)", "Between",
             "Var(ν)", "Var(ν) norm.", "Idle"], rows,
            widths=[1.55, 0.72, 0.62, 0.68, 0.6, 0.68, 0.66, 0.72, 0.42], size=8.2,
            caption="Main run, 7 days (25-31 March 2016), 200 drivers, "
                    f"{V.n_requests:,} requests. Source: table1_methods.csv.",
            highlight_rows=(5,))
    G.figure(V.OUT / "fig_gaps_by_method.png", 6.7,
             "Hourly pay by group, between-group inequity and access fairness for all "
             "six methods (outputs/fig_gaps_by_method.png, unchanged). Only the last "
             "method has level bars on the left.")

    cv_rate = pc(o.rate_normalised, k.rate_normalised)
    cv_util = pc(o.util_normalised, k.util_normalised)
    # Var = (CV x mean)^2 exactly, so split the log change into mean and spread parts
    import math
    mean_share = (math.log((o.util_mean / k.util_mean) ** 2)
                  / math.log(o.util_var / k.util_var))
    G.table(["Result (base -> mine)", "Simple meaning", "Technical meaning"], [
        [f"PT/FT ratio {f2(k.rate_group_ratio)} -> {f2(o.rate_group_ratio)}",
         "Part-timers no longer get paid more per hour than full-timers.",
         "The between-group term removes the structural transfer that totals-fairness "
         "creates; slight overshoot below 1.00 is tunable with λ_b."],
        [f"Between-group {k.rate_var_between:.4f} -> {o.rate_var_between:.4f} "
         f"({V.d_between:+.1f}%)", "The gap between the two groups almost disappears.",
         "Almost all remaining inequality is now within groups."],
        [f"Var(ρ) {k.rate_var:.3f} -> {o.rate_var:.3f} ({V.d_rate_var:+.1f}%); "
         f"within {V.d_within:+.1f}%", "Hourly pay is much more even overall.",
         f"Part of this cut comes from a lower mean rate; scale-free measures also "
         f"improve: Gini {V.d_gini:+.1f}%, CV {cv_rate:+.1f}%."],
        [f"FT {k.rate_full_time:.2f} -> {o.rate_full_time:.2f}/h ({V.d_ft:+.1f}%); PT "
         f"{k.rate_part_time:.2f} -> {o.rate_part_time:.2f}/h ({V.d_pt:+.1f}%)",
         "Full-timers gain, part-timers lose per hour.",
         f"Redistribution: fleet-wide value per online hour barely moves "
         f"({V.pay_per_hour_k:.2f} -> {V.pay_per_hour_o:.2f})."],
        [f"Var(ν) {V.d_util_var:+.1f}%; normalised {V.d_util_adj:+.1f}%",
         "Access to work is more even.",
         f"Mean utilisation also fell ({k.util_mean:.3f} -> {o.util_mean:.3f}); the "
         f"scale-free CV of utilisation falls by {-cv_util:.1f}%; on a log scale about "
         f"{100 * mean_share:.0f}% of the variance cut comes from lower average busyness."],
        [f"Idle drivers {int(k.n_idle_drivers)} -> {int(o.n_idle_drivers)}; minimum "
         f"driver value {k.min_utility:.2f} -> {o.min_utility:.2f}",
         "Nobody was left with zero work in this run.",
         "Not guaranteed: other runs leave 2-4 idle (B10, issue 9)."],
        [f"Total value {f0(k.total_utility)} -> {f0(o.total_utility)} ({V.d_util:+.1f}%); "
         f"served {100 * k.service_rate:.1f}% -> {100 * o.service_rate:.1f}%",
         "Fairness costs very little efficiency.",
         "Small cost against the same learner. Note Greedy delivers "
         f"{pc(t1.loc['Greedy'].total_utility, t1.loc['Balance Ride-Pooling'].total_utility):.0f}-"
         f"{pc(t1.loc['Greedy'].total_utility, o.total_utility):.0f}% more value than the "
         "three RL methods here (see Q27)."],
        [f"Var(weekly totals) {f0(k.fairness_total_var)} -> {f0(o.fairness_total_var)}",
         "Looks worse on the old yardstick.",
         "Required by Proposition 1: equal rates across unequal hours imply unequal "
         "totals."],
    ], widths=[2.0, 1.95, 2.85], size=8.2,
        caption="Each main result explained two ways.")

    # -- E2 --------------------------------------------------------------------
    G.h("B7.4 E2 - Ablations (remove one component)", 3)
    ab = [("Ours, static utility (c=1)", "No traffic (c = 1)", "30 ep, real week only, "
           "paper-mode stream"),
          ("Ours, w/o fairness", "No fairness terms", "30 ep, real week only"),
          ("Ours, w/o prediction", "No forecast week", "60 ep, real week only"),
          ("Ours, w/o utilisation term", "No access term", "60 ep, real + forecast"),
          (KANG, "Fairness on totals (= base method)", "60 ep, real + forecast")]
    rows = []
    for name, lab, budget in ab:
        r = V.t2.loc[name]
        rows.append([lab, budget, f0(r.total_utility), f"{r.rate_var:.3f}",
                     f"{r.rate_var_between:.4f}", f"{r.rate_group_ratio:.2f}",
                     f"{r.util_var:.4f}", f"{r.util_adj_var:.3f}",
                     f"{int(r.n_idle_drivers)}"])
    rows.append(["**Full method**", "60 ep, real + forecast", f0(o.total_utility),
                 f"{o.rate_var:.3f}", f"{o.rate_var_between:.4f}",
                 f"{o.rate_group_ratio:.2f}", f"{o.util_var:.4f}", f"{o.util_adj_var:.3f}",
                 f"{int(o.n_idle_drivers)}"])
    G.table(["Removed", "Training budget", "Total value", "Var(ρ)", "Between",
             "Ratio", "Var(ν)", "Var(ν) norm.", "Idle"], rows,
            widths=[1.45, 1.35, 0.68, 0.55, 0.62, 0.48, 0.6, 0.65, 0.4], size=8.0,
            caption="Source: table2_ablations.csv. The training budgets differ between "
                    "rows, read from scripts/run_experiments.py.", highlight_rows=(5,))
    G.bullets([
        f"**Access term does real work:** removing it raises Var(ν) from "
        f"{o.util_var:.4f} to {V.abl_noutil.util_var:.4f} ({V.noutil_worse:+.0f}%) and "
        f"the normalised version from {o.util_adj_var:.3f} to "
        f"{V.abl_noutil.util_adj_var:.3f}. This row has the same budget as the full "
        "method, so it is a clean comparison.",
        f"**Prediction gave no gain:** without the forecast week, total value is "
        f"{f0(V.abl_nopred.total_utility)} (higher) and Var(ρ) {V.abl_nopred.rate_var:.3f} "
        "(lower). The paper's 41% utility collapse without prediction was not reproduced.",
        f"**Fairness off:** value {f0(V.abl_nofair.total_utility)}, Var(ρ) "
        f"{V.abl_nofair.rate_var:.3f}, {int(V.abl_nofair.n_idle_drivers)} idle drivers. "
        "Its ratio is near 1 because without any fairness term there is no push towards "
        "equal totals either.",
        "**Caution:** the static-utility and no-fairness rows were trained with half the "
        "episodes and without the forecast week, and the static row runs on a "
        "differently calibrated request stream, so they are indicative only (B10).",
    ], size=9.6)

    # -- E3 --------------------------------------------------------------------
    G.h("B7.5 E3 - One gap at a time", 3)
    rows = []
    for name in V.iso.index:
        r = V.iso.loc[name]
        world = "traffic-aware" if r.gap1a else "paper"
        rows.append([name.split(". ", 1)[1], world, f0(r.total_utility),
                     f"{r.rate_group_ratio:.2f}", f"{r.rate_var:.3f}",
                     f"{r.rate_var_between:.4f}", f"{r.util_adj_var:.3f}",
                     f"{int(r.n_idle_drivers)}"])
    G.table(["Configuration", "Utility world", "Total value", "Ratio", "Var(ρ)",
             "Between", "Var(ν) norm.", "Idle"], rows,
            widths=[1.85, 0.95, 0.75, 0.55, 0.6, 0.7, 0.75, 0.45], size=8.2,
            caption="Source: gap_isolation.csv (30 episodes, same 6,604-request stream, "
                    "two separately built benches).")
    G.bullets([
        f"**Gap 1b does the heavy lifting.** Alone it moves the ratio "
        f"{V.iso_base.rate_group_ratio:.2f} -> {V.iso_1b.rate_group_ratio:.2f} and cuts "
        f"the between-group gap by {V.iso_1b_between_cut:.1f}%, at a cost of "
        f"{-V.iso_d['2. Paper + Gap 1b only']:.1f}% of total value (same utility world, so "
        "this comparison is clean).",
        f"**Gap 1a alone hurts fairness:** hourly-pay spread x{V.iso_1a_ratevar_x:.2f}. "
        "A better sense of which rides are valuable, with no fairness correction, sends "
        "the good rides to whoever is already doing well.",
        f"**Gap 2 alone halves access inequality:** Var(ν) "
        f"{-V.iso_2_utilvar_cut:+.1f}%, normalised {-V.iso_2_utiladj_cut:+.1f}%, but the "
        f"pay ratio stays {V.iso_2.rate_group_ratio:.2f}.",
        f"**All three together:** ratio {V.iso_all.rate_group_ratio:.2f}, between "
        f"{V.iso_all.rate_var_between:.4f}, normalised Var(ν) "
        f"{V.iso_all.util_adj_var:.3f}.",
        "**Read the value column carefully.** Rows in the traffic-aware world measure "
        "value with a different formula and different travel-time physics, so the +5.3%, "
        "+4.7% and +3.0% shown in the short paper are not efficiency gains. Within the "
        f"traffic-aware world, switching from totals to my objective costs "
        f"{-V.iso_time_all_vs_1a:.1f}% of total value (all gaps vs 1a only).",
    ], size=9.6)

    # -- E4 --------------------------------------------------------------------
    G.h("B7.6 E4 - Does the unfairness build up over the week?", 3)
    rows = []
    for i in range(len(V.hk)):
        rows.append([f"{int(V.hk.days.iloc[i])}", f"{V.hk.rate_var_between.iloc[i]:.4f}",
                     f"{V.ho.rate_var_between.iloc[i]:.4f}",
                     f"{V.hk.fairness_total_var.iloc[i]:,.0f}",
                     f"{V.ho.fairness_total_var.iloc[i]:,.0f}"])
    G.table(["Days", "Between-group (base)", "Between-group (mine)",
             "Var(totals) (base)", "Var(totals) (mine)"], rows,
            widths=[0.6, 1.6, 1.6, 1.5, 1.5], size=8.6, caption="Source: fig4_horizon.csv.")
    G.p(f"The base method's between-group gap ends {V.hz_growth:.1f}x higher than on day "
        f"1, though not smoothly (it dips on days 2 and 5). Mine stays between "
        f"{V.ho.rate_var_between.min():.4f} and {V.ho.rate_var_between.max():.4f}; on day "
        f"7 the base gap is {V.hz_day7_ratio:.0f}x larger. Simple meaning: the "
        "totals rule keeps steering good rides to short-hours drivers, and the effect "
        "piles up. Var(totals) grows for both, faster for mine, as Proposition 1 "
        "predicts.")
    G.figure(V.OUT / "fig4_horizon.png", 6.7, "Fairness as the horizon grows from 1 to 7 "
             "days (outputs/fig4_horizon.png, unchanged).")

    # -- E5 --------------------------------------------------------------------
    G.h("B7.7 E5 - Weight sweep (20 settings, both gap terms always on)", 3)
    rows = [[f"{r.lambda_between:g}", f"{r.rate_group_ratio:.3f}",
             f"{r.rate_var_between:.5f}", f0(r.total_utility)]
            for r in V.dial.itertuples()]
    G.table(["λ_between", "PT/FT ratio", "Between-group Var", "Total value"], rows,
            widths=[1.2, 1.4, 1.8, 1.4], size=8.8,
            caption="Stage A of the coordinate search (λ_within = 1, λ_util = 0.25). "
                    "Source: sweep_joint_grid.csv.")
    dm, dx = V.dom_vs_main, V.dom_vs_matched
    G.bullets([
        f"**The between-group weight is a dial:** ratio {V.dial.rate_group_ratio.iloc[0]:.2f}"
        f" -> {V.dial.rate_group_ratio.iloc[-1]:.2f} as λ_between goes "
        f"{V.dial.lambda_between.iloc[0]:g} -> {V.dial.lambda_between.iloc[-1]:g}. "
        f"Across all 20 settings the ratio stays in {V.sweep_ratio_min:.2f}-"
        f"{V.sweep_ratio_max:.2f}, never above 1.",
        f"**Matched comparison (same bench, 30 episodes, robustness.csv):** all "
        f"{V.sweep_pay_fairer} of {V.sweep_n} settings beat the base method on all three "
        f"pay-fairness measures; {dx['five_fair']} of {V.sweep_n} beat it on all five "
        f"fairness measures; total value ranges {V.sweep_du_min:+.1f}% to "
        f"{V.sweep_du_max:+.1f}%; {dx['more_util']} of {V.sweep_n} have higher value; "
        f"{dx['all_six']} of {V.sweep_n} beats it on all six.",
        f"**The short paper's \"{dm['all_six']} of {V.sweep_n} dominate on all six\"** "
        "compares these 30-episode runs with the 60-episode main-table baseline. Use the "
        "matched numbers above in an interview (B10, issue 2).",
        f"The parity-best setting (λ_w {V.sweep_best.lambda_within:g}, λ_b "
        f"{V.sweep_best.lambda_between:g}, λ_ν {V.sweep_best.lambda_util:g}) reaches ratio "
        f"{V.sweep_best.rate_group_ratio:.2f} at {V.sweep_best_vs_matched:+.1f}% value vs "
        f"the matched baseline, with {int(V.sweep_best.n_idle_drivers)} idle drivers.",
    ], size=9.6)
    G.figure(V.OUT / "fig_sweep_pareto.png", 6.7,
             "Weight sweep (outputs/fig_sweep_pareto.png, unchanged). Caution: the red "
             "cross is the 60-episode main-table baseline, while the dots are 30-episode "
             "runs; the matched 30-episode baseline sits at total value "
             f"{f0(V.r_kd.total_utility)} with between-group Var "
             f"{V.r_kd.rate_var_between:.3f}.")

    # -- E6 --------------------------------------------------------------------
    G.h("B7.8 E6 - Robustness: money units, seeds, and the paper's own protocol", 3)
    km, om = V.r_km, V.r_om
    G.table(["Money units ($3.95/km)", "Base method", "Mine"], [
        ["Full-time pay per hour", f"${km.rate_full_time:.2f}", f"${om.rate_full_time:.2f}"],
        ["Part-time pay per hour", f"${km.rate_part_time:.2f}", f"${om.rate_part_time:.2f}"],
        ["PT/FT ratio", f"{km.rate_group_ratio:.3f}", f"{om.rate_group_ratio:.3f}"],
        ["Between-group Var", f"{km.rate_var_between:.3f}", f"{om.rate_var_between:.4f}"],
        ["Total value", f"${f0(km.total_utility)}", f"${f0(om.total_utility)} "
         f"({V.money_d_util:+.1f}%)"],
    ], widths=[2.4, 2.0, 2.4], size=8.8, caption="Source: robustness.csv.")
    rows = [[f"{s['seed']}", f0(s["k"].total_utility), f0(s["o"].total_utility),
             f"{s['d_util']:+.1f}%", f"{s['k'].rate_group_ratio:.3f}",
             f"{s['o'].rate_group_ratio:.3f}",
             f"{int(s['k'].n_idle_drivers)} / {int(s['o'].n_idle_drivers)}"]
            for s in V.seeds]
    G.table(["Seed", "Value (base)", "Value (mine)", "Change", "Ratio (base)",
             "Ratio (mine)", "Idle base / mine"], rows,
            widths=[0.5, 1.0, 1.0, 0.75, 1.0, 1.0, 1.3], size=8.6,
            caption="Three seeds (fleet, requests and exploration re-drawn). Source: "
                    "robustness.csv.")
    G.p(f"Ratio across seeds: base {V.seed_k_mean:.3f} ± {V.seed_k_sd:.3f}, mine "
        f"{V.seed_o_mean:.3f} ± {V.seed_o_sd:.3f}. The difference (about "
        f"{V.seed_k_mean - V.seed_o_mean:.2f}) is far larger than seed-to-seed "
        "variation, but three seeds are few and no formal significance test was run.")
    G.p(f"**Paper's own protocol** (peak 2 h/day, 1-hour steps, 5% sample, static "
        f"utility): maximum 14 hours a week, so 0 of {V.n_drivers} drivers can be "
        f"full-time; {int(V.r_kp.n_idle_drivers)}-{int(V.r_op.n_idle_drivers)} of "
        f"{V.n_drivers} drivers get no work; {100 * V.r_kp.service_rate:.1f}-"
        f"{100 * V.r_op.service_rate:.1f}% of requests served; the few online drivers "
        "are busy about 99% of the time. The gaps cannot even be measured there, which "
        "is why the main experiments use a full-day timeline.")

    # -- E7-E9 -----------------------------------------------------------------
    G.h("B7.9 E7 - Forecaster", 3)
    fc = V.fc
    G.p(f"Demand error (MSE in counts) {fc['demand_mse_counts']:.3f} against "
        f"{fc['baseline_mse_counts']:.3f} for the seasonal-naive guess \"same hour last "
        f"week\": {100 * (1 - fc['demand_mse_counts'] / fc['baseline_mse_counts']):.1f}% "
        f"better. Congestion head: MSE {fc['congestion_mse']:.5f}, MAE "
        f"{fc['congestion_mae']:.4f} on directly measured test cells. "
        f"{fc['n_train']:,} training and {fc['n_test']:,} test samples, device "
        f"{fc['device'].upper()}, {fc['epochs_run']} epochs. The paper reports MSE 94.69 "
        "on a different scale, so the numbers are not comparable. An early version "
        "diverged (a two-week lag left only 72 training hours, MSE 12,129); it was "
        "fixed by using one-week lags, a 48-hour validation window, a floor on feature "
        "spread and clipping.")
    G.h("B7.10 E8 - The gaps measured on the paper's own data", 3)
    G.figure(V.OUT / "fig_gap1a_congestion.png", 6.2,
             "Left: citywide speed by hour, which the paper collapses to one number. "
             "Right: peak / off-peak travel time on the same route for "
             f"{V.audit['od_pairs_wellmeasured']} well-measured routes, median "
             f"{V.audit['ratio_median']:.2f}x (outputs/fig_gap1a_congestion.png, unchanged).")
    G.bullets([
        f"Citywide speed {V.audit['city_speed_max']:.1f} vs "
        f"{V.audit['city_speed_min']:.1f} km/h across profiles "
        f"({V.audit['city_speed_ratio']:.2f}x).",
        f"Paper-style utility gets the profitable/unprofitable sign wrong on "
        f"{V.sign_flip:.1f}% of {V.n_triples:,} random well-measured (driver, request, "
        "time) cases.",
        f"On the real fleet, equalising totals gives Var(totals) = 0 but hourly rates "
        f"from {V.hidden_min:.1f} to {V.hidden_max:.1f} ({V.hidden_gap:.1f}x), part-time "
        f"{V.hidden_pt:.1f}/h vs full-time {V.hidden_ft:.1f}/h ({V.hidden_grp:.2f}x).",
    ], size=9.6)
    G.h("B7.11 E9 - Reproducibility audit of the base paper", 3)
    G.bullets([
        f"Fleet size is not stated, but total / mean = **{V.paper_n:.3f}** on every row of "
        "its Table 1, so it used 20 drivers.",
        f"Its mean per-driver utility (4,791) needs about {V.paper_trips_needed:,} trips "
        f"per driver per week; its 14 h/week protocol allows at most "
        f"{V.paper_trips_possible} - about **{V.paper_over}x over capacity**, explained by "
        "unlimited concurrent trips.",
        "So absolute utilities are not comparable with the paper; all comparisons are "
        "made inside one harness.",
    ], size=9.6)

    G.h("B7.12 The other key results, explained two ways", 3)
    G.table(["Result", "Simple meaning", "Technical meaning"], [
        [f"Gap 1b alone: ratio {V.iso_base.rate_group_ratio:.2f} -> "
         f"{V.iso_1b.rate_group_ratio:.2f} at a {-V.iso_d['2. Paper + Gap 1b only']:.1f}% "
         "value cost",
         "Measuring fairness per hour is the fix that matters most, and it is cheap.",
         "Re-targeting the variance from totals to rates removes the transfer; same "
         "utility world, so the value change is a fair comparison."],
        [f"Gap 1a alone: pay spread x{V.iso_1a_ratevar_x:.2f}",
         "Knowing which rides are good, without a fairness rule, helps the already "
         "well-placed drivers.",
         "Sharper utility differences amplify the advantage of well-positioned drivers "
         "under a totals objective."],
        [f"Gap 2 alone: normalised Var(ν) {-V.iso_2_utiladj_cut:+.1f}%, ratio "
         f"{V.iso_2.rate_group_ratio:.2f}",
         "Sharing work more evenly does not by itself fix pay per hour.",
         "Utilisation and hourly rate are different quantities; both terms are needed."],
        [f"Access term removed: Var(ν) {V.noutil_worse:.0f}% worse",
         "The access penalty is doing real work.",
         "Same budget and data as the full method, so this is a clean ablation."],
        [f"Forecast week removed: value {f0(V.abl_nopred.total_utility)} vs "
         f"{f0(o.total_utility)}",
         "The paper's prediction module did not help here.",
         "A tabular value over 48 time profiles already sees the weekly pattern in the "
         "real training week [Interpretation]."],
        [f"Horizon: base between-group gap x{V.hz_growth:.1f} over the week",
         "The unfairness piles up day after day.",
         "A totals objective keeps compensating short-hours drivers as totals diverge."],
        [f"Sweep: ratio {V.dial.rate_group_ratio.iloc[0]:.2f} -> "
         f"{V.dial.rate_group_ratio.iloc[-1]:.2f} as λ_between rises",
         "One setting controls the full-time / part-time balance.",
         "The between-group weight prices the structural component directly; the "
         "group balance becomes a policy choice."],
        [f"Seeds: ratio {V.seed_k_min:.2f}-{V.seed_k_max:.2f} vs "
         f"{V.seed_o_min:.2f}-{V.seed_o_max:.2f}",
         "Not a lucky draw.",
         "Seed-to-seed spread (SD ≈ 0.01) is tiny next to the difference (≈ 0.87); "
         "still only 3 seeds."],
        [f"Money units: PT ${V.r_km.rate_part_time:.2f} -> ${V.r_om.rate_part_time:.2f}/h, "
         f"FT ${V.r_km.rate_full_time:.2f} -> ${V.r_om.rate_full_time:.2f}/h",
         "The same gap appears in dollars.",
         "The premium is a property of the allocation, not of distance units."],
        ["Paper protocol: 0 of 200 can be full-time",
         "The original setup cannot even show the problem.",
         "A 2 h/day window caps hours at 14/week, so no hours contrast exists."],
        [f"Forecaster {100 * (1 - V.fc['demand_mse_counts'] / V.fc['baseline_mse_counts']):.1f}% "
         "better than seasonal naive",
         "Predictions are better than \"same as last week\".",
         "Better forecasts did not translate into better dispatch in this harness."],
    ], widths=[2.1, 2.05, 2.55], size=8.2)

    G.h("B7.13 Trade-offs, surprises, and what the evidence supports", 3)
    G.table(["Question", "Answer"], [
        ["Trade-offs",
         f"Efficiency: {V.d_util:+.1f}% value and {V.d_service_pts:+.1f} points service "
         f"(main run), {V.dist30_d_util:+.1f}% in the 30-episode run, "
         f"{V.seed_du_min:+.1f}% to {V.seed_du_max:+.1f}% over seeds. Redistribution: "
         "part-timers lose per hour, full-timers gain. Old yardstick Var(totals) worsens."],
        ["Unexpected findings",
         "Totals-fairness actively creates the group gap (greedy test: "
         f"{V.sm_factor:.0f}x higher between-group variance). Traffic-awareness alone "
         "hurts fairness. The forecaster gave no measurable benefit. One-step matchers "
         "beat all RL methods on total value in this harness."],
        ["Did results support the hypothesis?",
         "Yes for the main hypothesis (hours-aware fairness removes the part-time "
         "premium at small cost; holds over seeds and money units). Partly for access "
         "fairness (variance falls; zero idle not guaranteed). Not for traffic-awareness "
         "as an efficiency gain."],
        ["What can be concluded",
         "Inside this simulator: totals-based fairness systematically pays part-timers "
         "more per hour, and an hours-aware, group-split objective fixes it cheaply. "
         "Proposition 1 holds anywhere hours differ."],
        ["What cannot be concluded",
         "Exact sizes for real platforms (simulated fleet, one city and month); that "
         "the method beats the paper's published numbers (different setting); "
         "statistical significance (3 seeds, no test); an efficiency gain from Gap 1a."],
    ], widths=[1.6, 5.2], size=8.7)
