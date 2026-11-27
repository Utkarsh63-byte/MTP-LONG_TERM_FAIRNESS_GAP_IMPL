"""Part B, sections B8-B11 and the glossary: Q&A, mapping, issues, sources."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True


def f0(x):
    return f"{x:,.0f}"


def f2(x):
    return f"{x:.2f}"


def pc(new, old):
    return 100.0 * (new / old - 1.0)


# ==========================================================================
def questions(V) -> list[tuple[str, list[tuple[str, str]]]]:
    k, o, t1 = V.k, V.o, V.t1
    g, laf = t1.loc["Greedy"], t1.loc["LAF"]
    return [
        ("Problem and motivation", [
            ("Q1. Explain your project in one minute.",
             "Ride-hailing apps decide which driver gets each ride, and that decides "
             "income. My base paper (Kang et al., ECML PKDD 2024) adds fairness by making "
             "drivers' weekly total earnings equal. Drivers work very different hours, so "
             "equal totals mean unequal hourly pay: in my reproduction part-timers earned "
             f"{f2(k.rate_group_ratio)}x the full-time hourly rate. I changed the objective "
             "to hourly pay, split into within-group and between-group parts, and added "
             "fair access to work and a traffic-aware ride value. The ratio became "
             f"{f2(o.rate_group_ratio)} and the between-group gap fell "
             f"{-V.d_between:.1f}%, at a cost of {abs(V.d_util):.1f}% of total value."),
            ("Q2. Why is hourly pay the right measure, and not weekly totals?",
             "**Simple:** a driver sells time. Two drivers with the same weekly total but "
             "different hours are not paid equally; one gets far more for each hour. "
             "**Technical:** total = rate x hours. By Proposition 1, equal totals across "
             "unequal hours force unequal rates. Labour studies and New York's driver pay "
             "rules measure pay per hour. My framework still contains the paper's "
             "objective as a special case (set the target back to totals), so weekly "
             "income can be added back if a platform wants both."),
            ("Q3. Who gains and who loses with your method?",
             "It is a redistribution, not a free gain. In the dollar version, full-timers "
             f"go from ${V.r_km.rate_full_time:.2f} to ${V.r_om.rate_full_time:.2f} per hour "
             f"and part-timers from ${V.r_km.rate_part_time:.2f} to "
             f"${V.r_om.rate_part_time:.2f}. Fleet-wide value per online hour hardly moves "
             f"({V.pay_per_hour_k:.2f} -> {V.pay_per_hour_o:.2f} km-equivalent per hour). "
             "The old rule made the opposite transfer without showing it; mine makes the "
             "balance visible and adjustable through λ_between."),
            ("Q4. Why does this matter outside research?",
             "Gig-driver pay is a live policy issue. New York's TLC sets minimum pay so "
             "full-time app drivers reach the hourly minimum wage, and its formula uses a "
             "utilisation rate. A study of more than a million Uber drivers measured a "
             "roughly 7% hourly earnings gap by gender. An allocation rule that silently "
             "creates a group pay gap is a practical and ethical risk for a platform."),
        ]),
        ("Literature and gaps", [
            ("Q5. What does your base paper do?",
             "It models dispatch as a Markov Decision Process solved by centralised "
             "multi-objective multi-agent Q-learning. Its score is total utility minus "
             "λω x variance of drivers' utility (λ = 1, ω = 0.6, γ = 0.9). A three-layer "
             "MLP forecasts hourly requests per origin-destination pair, and predicted "
             "requests enter training so the policy anticipates demand. Setting: NYC "
             "taxi, Manhattan, March 2016, peak 2 hours per day, 5% sample, one week "
             "split 3 / 1 / 3 days. It reports better utility and fairness than Greedy, "
             "REASSIGN, LAF and Balance Ride-Pooling."),
            ("Q6. What exactly are your research gaps?",
             "**Gap 1a:** ride value uses distance only and travel time is one period "
             "average, so traffic is ignored. **Gap 1b:** fairness is the variance of "
             "weekly totals, blind to hours worked. **Gap 2:** the paper never checks "
             "whether an available driver got work. Each comes from a specific place in "
             "the paper: Sec. 3.1 and 5.1, Eq. 2, and the absence of any time or idle "
             "measure (plus Sec. 4.3, which allows concurrent trips)."),
            ("Q7. Which limitations did the original authors acknowledge themselves?",
             "They describe the averaged travel time as a simplification, assume drivers "
             "always accept, use a peak 2-hour window to save training time, note that "
             "fairness and efficiency conflict (Greedy goes negative), and say that "
             "balancing fairness as variance grows over long horizons is unresolved. They "
             "do not discuss hours worked, idle time, concurrency, the transfer of ω, or "
             "their fleet size. Those are my findings."),
            ("Q8. How did you show the gaps are real and not just arguments?",
             f"I measured them on the paper's own data. Same route at peak vs off-peak: "
             f"median {V.audit['ratio_median']:.2f}x longer ({V.audit['od_pairs_wellmeasured']} "
             f"routes). Utility sign wrong on {V.sign_flip:.1f}% of {V.n_triples:,} random "
             f"cases. Equal totals on my fleet hide a {V.hidden_gap:.1f}x hourly gap. All "
             f"five totals-based methods give a {f2(V.prior_ratio_min)}-"
             f"{f2(V.prior_ratio_max)}x part-time premium. Switching the totals term on in "
             f"greedy raises between-group variance about {V.sm_factor:.0f}x "
             f"({V.sm_eff.rate_var_between:.4f} -> {V.sm_pap.rate_var_between:.4f})."),
            ("Q9. What are your baselines and how did you implement them?",
             "Greedy: best pair by Eq. 3 one at a time, stopping when gain ≤ 0 (so it "
             "does not reproduce the paper's negative-utility collapse). REASSIGN: "
             "Hungarian matching, then reassignment within a 15% utility-loss budget when "
             "Var(totals) strictly falls. LAF: fairness-weighted Hungarian matching (the "
             "learned re-weighting table was not used in the run). Balance Ride-Pooling: "
             "my learner with totals fairness, no forecast week. Kang et al.: my learner "
             "with totals fairness plus the forecast week. All are my re-implementations "
             "from the base paper's descriptions, not the authors' code."),
        ]),
        ("Method", [
            ("Q10. Walk me through your scoring formula.",
             "For each driver-request pair: ride value (traffic-aware), minus "
             "ω_ρ[λ_w x change in within-group pay variance + λ_b x change in "
             "between-group pay variance], minus ω_ν λ_ν x change in utilisation "
             "variance, plus 0.9^k x learned value of the dropoff place minus the value "
             "of the current place (k = trip length in slots). The dispatcher takes the "
             "best pair, updates the trackers, and repeats until no pair scores above 0. "
             f"Weights: λ_w = 1, λ_b = 16, λ_ν = 0.5; ω calibrated ({V.omega_rate:,.0f}, "
             f"{V.omega_util:,.0f})."),
            ("Q11. Why split the variance into within-group and between-group parts?",
             "By the law of total variance, total = within + between exactly, so nothing "
             "is double-counted. The between part is the structural gap between "
             "full-timers and part-timers; the within part is individual variation. "
             "Pricing them separately gives a dial for the group balance: in the sweep, "
             f"λ_b from {V.dial.lambda_between.iloc[0]:g} to {V.dial.lambda_between.iloc[-1]:g} "
             f"moves the ratio from {V.dial.rate_group_ratio.iloc[0]:.2f} to "
             f"{V.dial.rate_group_ratio.iloc[-1]:.2f}."),
            ("Q12. Why divide the trip value by c and multiply the empty drive by c?",
             "Drivers are paid by distance but pay with time. Slow traffic on the paid "
             "leg means less value per minute; slow traffic on the empty leg means more "
             "unpaid minutes. Both adjustments move against the driver. The main reason "
             "for this form: at c = 1 it equals the paper's formula exactly, so the "
             "comparison isolates traffic. It is a modelling choice; a pay-per-hour form "
             "or an additive time penalty are alternatives I did not test."),
            ("Q13. Why did you need the occupancy rule and 5-minute decisions?",
             "The paper lets a driver accept many requests at once and its utility has no "
             "time, so \"busy\" is undefined and workloads can be impossible (its own "
             f"numbers imply {V.paper_over}x physical capacity). A mean Manhattan trip is "
             "about 11 minutes, so 1-hour steps cannot say whether a driver was busy. I "
             "keep a driver busy for drive-to-pickup + trip time, rounded up to 5-minute "
             "slots. This is what makes utilisation, and so Gap 2, measurable."),
            ("Q14. What is opportunity-normalised utilisation, and why report both?",
             "Raw utilisation is busy time / online time. A driver who works at 4 a.m. "
             "will look under-served even if nobody could have done better. The "
             "normalised version divides by the share of drivers busy during the same "
             "slots, so 1.0 means \"as good as a typical peer at those hours\". Raw "
             "overstates unfairness; normalised could hide real starvation; so both are "
             "reported. It has a small self-bias and breaks down when almost nobody is "
             "online (it gave nonsense values under the paper's sparse protocol)."),
            ("Q15. What is ω and why did you calibrate it?",
             "ω converts a change in variance into the same scale as a ride's value. "
             "Variance has squared units, so its size depends on fleet, horizon and "
             f"quantity. Uncalibrated, my access penalty was {V.omega_bad_pen} against a "
             f"typical ride value of {V.omega_bad_util}, about "
             f"{V.omega_bad_util / V.omega_bad_pen:.0f}x too small, and the ablation "
             "showed no effect. I measure each ω from an efficiency-only warm-up so a "
             "typical penalty is about as big as a typical ride value; then λ alone sets "
             "the trade-off."),
            ("Q16. Why add fairness information to the state?",
             "A learner cannot optimise what it cannot see. The paper's state is location "
             "only. I add a pay-deficit level and a work-deficit level (5 x 5), giving "
             "48 x 87 x 25 = 104,400 table entries. Important for fairness of comparison: "
             "in my harness the reproduced base method uses the same enlarged state, so "
             "the measured gains come from the objective, not the state. The state's own "
             "effect was not ablated."),
            ("Q17. What is Proposition 1 and why does it matter?",
             "If two drivers work different hours, equal totals imply different hourly "
             "rates, and equal rates imply different totals. It is simple arithmetic, but "
             "it explains two results: why every totals-based method pays part-timers "
             "more per hour, and why my method must look worse on Var(weekly totals) "
             f"({f0(k.fairness_total_var)} -> {f0(o.fairness_total_var)})."),
            ("Q18. Why tabular Q-learning and not deep reinforcement learning?",
             "The base paper uses tabular MOMAQL, so keeping it makes the comparison "
             "like-for-like: only the objective changes. The table is small (104,400 "
             "entries), fast and inspectable. Deep RL is a reasonable future step but "
             "would add a second change at the same time."),
        ]),
        ("Data and implementation", [
            ("Q19. Why New York, Manhattan, March 2016?",
             "It is the base paper's dataset and area, so the comparison is like-for-like. "
             "Records from this period still have raw GPS coordinates (the TLC moved to "
             "zone IDs from July 2016), so I could choose my own map resolution. Note: "
             "the short paper calls March 2016 the last full month with coordinates; "
             "that is not correct (April-June 2016 also have them)."),
            ("Q20. How did you choose 87 locations?",
             "I tested grid sizes. 0.83 km gave 143 nodes but only 80.7% of trips in "
             "well-measured time buckets; 1.0 km gave 108 (88.2%); 1.5 km gave 57 "
             "(95.9%); 2.0 km gave 32 (98.3%). Finer grids make the travel-time table too "
             "sparse for Gap 1a; coarser grids blur the geography. A 0.01 degree grid "
             "(1.11 km) keeps cells with at least 2,000 trip endpoints: 87 nodes."),
            ("Q21. How did you build distances and travel times?",
             f"Distance: median observed trip distance per node pair "
             f"({V.audit['od_observed_pct']:.1f}% of pairs observed, covering "
             f"{V.audit['od_trip_coverage_pct']:.2f}% of trips), with a rotated city-block "
             f"fallback for the rest. Check: road / straight-line ratio {V.circuity:.3f}, "
             "close to the known 1.3 for New York. Travel time: 48 profiles per route; "
             f"direct medians where there are at least 30 trips "
             f"({V.audit['tt_L0_cells_pct']:.1f}% of cells, "
             f"{V.audit['tt_L0_trip_pct']:.1f}% of trips), otherwise scaled route medians "
             f"or citywide speed. c is clipped to [0.5, 3] (binds on "
             f"{V.audit['c_clip_pct']:.2f}% of cells)."),
            ("Q22. The data has no drivers. How can you study driver fairness?",
             f"I simulate {V.n_drivers} drivers: {V.n_ft} full-time ({V.h_ft:.1f} h/week) "
             f"and {V.n_pt} part-time ({V.h_pt:.1f} h/week), with fixed shift patterns, "
             "contiguous shifts and homes drawn mostly from pickup density. Every paper in "
             "this line simulates drivers; the base paper does not even report its driver "
             "model. My conclusions are about the objective, and Proposition 1 holds "
             "whenever hours differ. Varying the mix is planned future work."),
            ("Q23. Why only 6,604 requests out of 2.2 million?",
             f"The fleet can complete about {V.capacity:,} trips in the week. Using all "
             "2,231,191 test-week trips would be about 200 times too many: every driver "
             "would always be busy and utilisation variance would be zero for every "
             "method. I solve for the sampling rate that makes offered load 0.60, and "
             "sample by date and hour to keep the daily shape. The paper also samples "
             "(5%)."),
            ("Q24. How does the forecaster work, and did it help?",
             "A neural network (MLP) with 16 inputs: request counts one week earlier "
             "(lags 167-170 h), route and node volumes, calendar features, distance and "
             f"period travel time. Two heads: demand and congestion. Demand error "
             f"{V.fc['demand_mse_counts']:.2f} vs {V.fc['baseline_mse_counts']:.2f} for "
             "\"same hour last week\". It generates a synthetic training week. Honest "
             f"result: without it, total value was {f0(V.abl_nopred.total_utility)} "
             f"(higher than {f0(o.total_utility)}) and pay variance slightly lower, so no "
             "measurable benefit. The predicted congestion is not yet used by dispatch."),
            ("Q25. How did you check the code is correct?",
             "Verification scripts with 25+ checks on the data pipeline, fleet and request "
             "stream; the traffic utility equals the paper's at c = 1 exactly; within + "
             f"between = total to {V.err_decomp}; incremental variance changes match brute "
             f"force to {V.err_marg}; and the short paper's 52 numbers are re-derived from "
             "the CSVs by verify_numbers.py. The ablation that came out backwards is how "
             "the ω problem was found."),
        ]),
        ("Experiments and results", [
            ("Q26. What exactly did you compare, and is the comparison fair?",
             "Six methods on the same 200 drivers, the same requests, the same travel "
             "times, the same utility model and the same calibrated ω. The three RL "
             "methods use the same learner, state and 60 training episodes; Balance "
             "Ride-Pooling has no forecast week by definition. Between the reproduced base "
             "method and mine, only the objective differs. Limitation: the baselines are "
             "my re-implementations."),
            ("Q27. Greedy and LAF deliver more total value than your method. Why not use "
             "them?",
             f"True: Greedy {f0(g.total_utility)} and LAF {f0(laf.total_utility)} vs mine "
             f"{f0(o.total_utility)} ({pc(o.total_utility, g.total_utility):+.0f}%). But "
             f"they have the worst pay gaps (ratios {f2(g.rate_group_ratio)} and "
             f"{f2(laf.rate_group_ratio)}, between-group {g.rate_var_between:.2f} and "
             f"{laf.rate_var_between:.2f}). In this harness all RL methods, including the "
             f"paper's, serve fewer requests ({100 * o.service_rate:.0f}-"
             f"{100 * t1.loc['Balance Ride-Pooling'].service_rate:.0f}% vs "
             f"{100 * g.service_rate:.0f}-{100 * t1.loc['REASSIGN'].service_rate:.0f}%), "
             "so the paper's claim that its RL method has the highest utility did not "
             "reproduce. [Interpretation: the learned look-ahead makes the dispatcher hold "
             "back on some pairs.] Against the same learner my cost is 0.7%. Using my "
             "objective inside a Hungarian matcher is future work."),
            ("Q28. Your variance of weekly totals is much worse. Isn't that a failure?",
             f"It goes {f0(k.fairness_total_var)} -> {f0(o.fairness_total_var)}, and the "
             f"paper's normalised fairness {k.fairness_normalised:.2f} -> "
             f"{o.fairness_normalised:.2f}. Proposition 1 says this must happen once hourly "
             "pay is equalised across unequal hours. The real question is which number a "
             "driver's living depends on: pay per hour."),
            ("Q29. What did each gap contribute on its own?",
             f"In the one-gap-at-a-time runs: Gap 1b alone moved the ratio "
             f"{V.iso_base.rate_group_ratio:.2f} -> {V.iso_1b.rate_group_ratio:.2f} and cut "
             f"the between-group gap {V.iso_1b_between_cut:.1f}% at a cost of "
             f"{-V.iso_d['2. Paper + Gap 1b only']:.1f}% of value. Gap 1a alone made pay "
             f"spread {V.iso_1a_ratevar_x:.2f}x worse. Gap 2 alone halved access "
             f"inequality (normalised {-V.iso_2_utiladj_cut:+.1f}%) without fixing pay. "
             "The value changes of the traffic-aware rows use a different yardstick, so I "
             "do not claim them as efficiency gains."),
            ("Q30. Does the unfairness really grow over time?",
             f"For the base method the between-group gap is "
             f"{V.hk.rate_var_between.iloc[0]:.4f} after day 1 and "
             f"{V.hk.rate_var_between.iloc[-1]:.4f} after day 7 ({V.hz_growth:.1f}x), "
             "with dips on days 2 and 5, so it is a rising trend, not a smooth line. Mine "
             f"stays between {V.ho.rate_var_between.min():.4f} and "
             f"{V.ho.rate_var_between.max():.4f}. The paper claims long-term fairness; on "
             "the group measure it accumulates long-term unfairness."),
            ("Q31. Are the results statistically significant?",
             "I did not run formal tests. Over three seeds the ratio was "
             f"{V.seed_k_mean:.3f} ± {V.seed_k_sd:.3f} (base) vs {V.seed_o_mean:.3f} ± "
             f"{V.seed_o_sd:.3f} (mine), a difference of about "
             f"{V.seed_k_mean - V.seed_o_mean:.2f}, far larger than the spread. Three "
             "seeds are few; more seeds with confidence intervals are planned."),
        ]),
        ("Tough follow-ups", [
            ("Q32. Didn't you just tune three weights until it looked good?",
             f"I swept 20 settings with both gap terms always on. Against the matched "
             f"baseline (same bench, same 30 episodes), all {V.sweep_pay_fairer} settings "
             "were fairer on all three pay measures, and total value ranged from "
             f"{V.sweep_du_min:+.1f}% to {V.sweep_du_max:+.1f}%. To be precise: the "
             f"documents say {V.dom_vs_main['all_six']} of 20 settings dominate on all six "
             "measures, but that compares with the 60-episode main-run baseline; against "
             f"the matched baseline only {V.dom_vs_matched['all_six']} does. The pay result "
             "is robust; the 'free efficiency' claim is not."),
            ("Q33. Is there any data leakage?",
             "Test-week requests are never used in training, and the forecaster's targets "
             f"come only from trips before 25 March ({V.n_train_trips:,} trips, checked). "
             "Three open points: the dispatch utility uses month-level congestion "
             "profiles that include the test week (the predicted congestion is not yet "
             "wired in); some forecaster level features use full-month totals; and driver "
             "home locations are drawn from test-week pickup density. These are averages "
             "by hour of day, not live test traffic, so I expect a small effect, but they "
             "should be fixed before claiming no leakage."),
            ("Q34. Your drivers are simulated. Why should I believe the 1.62?",
             "The exact size depends on the hours mix; the direction does not. Proposition "
             "1 guarantees that equalising totals across unequal hours creates unequal "
             f"rates. It held on every seed ({V.seed_k_min:.2f}-{V.seed_k_max:.2f} in the "
             "30-episode runs) and in dollar units. The paper's own protocol cannot "
             "represent full-time drivers at all (maximum 14 h/week)."),
            ("Q35. Why are your utilities so much smaller than the paper's 95,824?",
             f"The paper used {V.paper_n:.0f} drivers (total / mean = {V.paper_n:.3f} on "
             "every row of its Table 1) and allowed unlimited concurrent trips: its "
             f"per-driver utility needs about {V.paper_trips_needed:,} trips a week against "
             f"a possible {V.paper_trips_possible}, about {V.paper_over}x capacity. I use "
             "200 drivers, one trip at a time, and a different node count. Absolute "
             "numbers are not comparable; all comparisons are inside one harness."),
            ("Q36. Is your 'Kang et al.' row really their method?",
             "It is their objective (variance of totals) and their training idea "
             "(forecast requests) inside my harness: my traffic-aware utility, occupancy, "
             "5-minute slots, calibrated ω and enlarged state. It is not their code. I "
             "also ran their protocol (peak 2 h, 1-hour steps, 5% sample) to show that "
             "neither gap can be measured there."),
            ("Q37. Why does traffic-awareness not help fairness?",
             "Valuing rides more accurately without a fairness correction sends the "
             "best rides to whoever already does well: pay spread rose "
             f"{V.iso_1a_ratevar_x:.2f}x. Its value is measurement correctness "
             f"({V.sign_flip:.1f}% sign flips) and realistic busy times. Its efficiency "
             "effect cannot be read cleanly, because changing the utility also changes "
             "the yardstick."),
            ("Q38. What was the hardest technical problem?",
             "Real ones from the project log: (1) the ablation table came out backwards "
             "until I found ω made the access term about 270x too small; (2) the "
             "forecaster diverged (a two-week lag left 72 training hours, MSE 12,129) "
             "until I used one-week lags, a 48-hour validation window and feature "
             "clipping; (3) night shifts wrapped into the same day's early hours, fixed by "
             "placing shifts on the absolute time axis; (4) the analytic sampling rate "
             "overshot (load 0.855 vs 0.60), fixed with a measured correction (0.602); "
             "(5) a shortest-path closure shortened 74% of measured distances, so I "
             "rejected it."),
        ]),
        ("Contribution, short paper and future work", [
            ("Q39. What is genuinely new in your work?",
             "Reproduced: the base method and four baselines. Adapted: the full-day "
             "timeline, simulated fleet and 5-minute decisions. New, with evidence: (1) "
             "the proof and measurement that totals-based fairness creates a part-time "
             "hourly premium; (2) an hours-aware, group-split objective with access "
             "fairness that reaches near parity cheaply; (3) the measured traffic effect "
             "and a utility that generalises the paper's; (4) reproducibility findings. "
             "I only claim novelty relative to the papers I studied."),
            ("Q40. What would you do next, or change?",
             "Test a second city and month; vary the full-time / part-time mix and fleet "
             "size; feed the predicted congestion into dispatch and remove the remaining "
             "leakage; re-run the sweep at a matched budget with more seeds and confidence "
             "intervals; add a minimum-work floor so no driver is idle; express results "
             "in money per year; and compare with hours-aware fairness work outside "
             "ride-hailing."),
            ("Q41. What does your short paper say?",
             "\"Equal Earnings Are Not Equal Pay: Making Driver Fairness Hours-Aware in "
             "Ride-Hailing\": 8 sections, 3 tables, 4 figures, about 2,860 words, Word and "
             "LaTeX generated from one content file that reads every number from the "
             "result files. It argues the totals rule creates unfair hourly pay, proves "
             "it, fixes three modelling problems, and reports the ratio "
             f"{f2(k.rate_group_ratio)} -> {f2(o.rate_group_ratio)} at a cost of "
             f"{abs(V.d_util):.1f}% of total value. Before submission it needs the fixes "
             "in B10 (citations, the Greedy "
             "label, the sweep and +6.7% claims, the GPS sentence)."),
        ]),
    ]


def b8_qa(G, V):
    G.h("B8. Interview questions and answers", 2)
    G.p("Answer in two layers when you can: a one-sentence simple answer, then the "
        "technical detail if the interviewer wants more. The tough follow-ups are the "
        "ones most likely to separate a good answer from a weak one.", size=9.8,
        italic=True)
    n = 0
    for section, qa in questions(V):
        G.h(section, 3)
        for q, a in qa:
            n += 1
            G.p(f"**{q}**", after=1, before=3, size=10)
            G.p(a, size=9.7, after=4)
    return n


# ==========================================================================
def b9_mapping(G, V):
    k, o = V.k, V.o
    G.landscape()
    G.h("B9. Research gap-to-implementation mapping", 2)
    rows = [
        ["**Gap 1a** - ride value ignores traffic",
         f"Paper Sec. 3.1, 5.1 (period mean). Measured {V.audit['ratio_median']:.2f}x "
         f"median peak/off-peak ({V.audit['od_pairs_wellmeasured']} routes); city speed "
         f"{V.audit['city_speed_ratio']:.2f}x; {V.sign_flip:.1f}% sign flips.",
         "c = τ_p/τ̄ (clip 0.5-3); U = Geo(d,s)/c - Geo(s,g)·c; congestion head on the "
         "forecaster.",
         "ltf/data/traveltime.py (build); ltf/utility.py (UtilityModel.c, trip_value, "
         "deadhead_cost, assert_reduction); ltf/predict/forecaster.py (congestion head)",
         "Reduction test; one-gap-at-a-time run 1; ablation 'static utility'.",
         f"Reduction exact (max |ΔU| = 0). Alone: pay spread x{V.iso_1a_ratevar_x:.2f} "
         "worse. Efficiency effect not cleanly measurable. **[Unverified]** that "
         "prediction helps: predicted congestion is not used by dispatch."],
        ["**Gap 1b** - fairness ignores hours",
         f"Paper Eq. 2. ₹6,000/60 h vs ₹6,000/15 h. Real fleet: equal totals hide "
         f"{V.hidden_gap:.1f}x. Proposition 1. Greedy test: totals term raises "
         f"between-group variance {V.sm_factor:.0f}x.",
         "ρ = o/H (H ≥ 2 h); Var(ρ) = within + between; weights λ_w, λ_b; FT/PT groups.",
         "ltf/metrics/fairness.py (decompose_variance, compute); ltf/methods/base.py "
         "(VarianceTracker); ltf/methods/momaql.py (_penalty, target rate_grouped)",
         "Main comparison; one-gap-at-a-time run 2; horizon; 3 seeds; money units; sweep.",
         f"Ratio {f2(k.rate_group_ratio)} -> {f2(o.rate_group_ratio)}; between "
         f"{V.d_between:+.1f}%; Var(ρ) {V.d_rate_var:+.1f}%; value {V.d_util:+.1f}%. Alone: "
         f"ratio {V.iso_base.rate_group_ratio:.2f} -> {V.iso_1b.rate_group_ratio:.2f} at a "
         f"{-V.iso_d['2. Paper + Gap 1b only']:.1f}% value cost. Seeds {V.seed_o_min:.2f}-"
         f"{V.seed_o_max:.2f}."],
        ["**Gap 2** - no access-to-work fairness",
         "Paper checks only totals; 8 h online with 2 trips vs 10 trips; Sec. 4.3 allows "
         "concurrent trips so \"busy\" is undefined.",
         "Occupancy (busy for pickup + trip time); 5-minute slots; ν = busy/online; "
         "Var(ν) penalty λ_ν; opportunity-normalised ν; work-deficit state.",
         "ltf/sim/env.py (busy_until, busy_slots); ltf/utility.py (occupancy_slots); "
         "ltf/metrics/fairness.py (opportunity_normalised_utilisation); momaql.py "
         "(_penalty, _bucket)",
         "Main comparison; ablation 'w/o utilisation term'; one-gap-at-a-time run 4.",
         f"Var(ν) {V.d_util_var:+.1f}%, normalised {V.d_util_adj:+.1f}%; removing the "
         f"term: {V.noutil_worse:.0f}% worse. Alone: normalised "
         f"{-V.iso_2_utiladj_cut:+.1f}%. Idle 1 -> 0 in the main run, but 2-4 idle in "
         "other runs."],
        ["Supporting - fixed ω = 0.6 does not transfer",
         f"Paper Sec. 4.4 / 5.2 gives 0.6 with no range. First ablation: access penalty "
         f"{V.omega_bad_pen} vs ride value {V.omega_bad_util}.",
         "Measure ω from an efficiency-only warm-up run.",
         "ltf/methods/base.py (calibrate_omegas); scripts/run_experiments.py; "
         "ltf/experiments/setup.py",
         "Re-ran the ablations.",
         f"ω_total {V.omega_total:.2f}, ω_ρ {V.omega_rate:,.0f}, ω_ν {V.omega_util:,.0f}; "
         "ablations then behave as expected."],
        ["Supporting - learner cannot see fairness",
         "Paper's state is location only (Sec. 4.3).",
         "Add 5 pay-deficit x 5 work-deficit levels to the state.",
         "ltf/methods/momaql.py (_bucket, V of 48 x 87 x 25)",
         "None separately (all RL methods share the enlarged state).",
         "**[Unverified]** as a separate effect; no ablation isolates it."],
        ["Supporting - protocol cannot express hours",
         "Peak 2 h/day caps a driver at 14 h/week.",
         "Full-day timeline; 200 drivers with shifts; offered load 0.60.",
         "ltf/sim/timeline.py, drivers.py, requests.py; Config.paper_faithful()",
         "Paper-protocol robustness run.",
         f"0 of {V.n_drivers} can be full-time; {int(V.r_kp.n_idle_drivers)}-"
         f"{int(V.r_op.n_idle_drivers)} idle; {100 * V.r_kp.service_rate:.1f}-"
         f"{100 * V.r_op.service_rate:.1f}% served."],
        ["Reproducibility - unreported settings",
         "Paper never states its driver count; Eq. 6 allows unlimited concurrency.",
         "Recover n = total / mean; compare workload with capacity.",
         "scripts/explain_scale.py",
         "Arithmetic on the paper's Table 1.",
         f"n = {V.paper_n:.0f} on every row; {V.paper_trips_needed:,} trips needed vs "
         f"{V.paper_trips_possible} possible ({V.paper_over}x)."],
    ]
    G.table(["Research gap", "Evidence for the gap", "Proposed change",
             "Implementation location", "Evaluation method", "Actual finding"], rows,
            widths=[1.35, 1.85, 1.65, 1.95, 1.3, 1.9], size=8.0, first_bold=False,
            caption="From the problem to the code to the result. Main-run numbers unless "
                    "stated.")


# ==========================================================================
def b10_issues(G, V):
    dm, dx = V.dom_vs_main, V.dom_vs_matched
    G.h("B10. Issues and uncertainties to clarify before the interview", 2)
    G.p("Found while checking the code and result files against README.md, REPORT.md, "
        "EQUATIONS.md and the short paper. None of the research files were changed. "
        "\"Safe wording\" is how to say it honestly if asked; \"Fix\" is what to change "
        "before submitting the paper.", size=9.6, italic=True)
    high = [
        ["1", "Predicted congestion is trained but not used in dispatch",
         "run_experiments.py:55/116 computes and unpacks con_grid but never reads it; "
         "ltf/experiments/setup.py:83 discards it; scenario.py:76 + utility.py:71 read c "
         "from the full-month "
         "traveltime.npz. REPORT.md §3.5 and §8 item 4 and the pipeline figure say the "
         "policy reads a prediction.",
         "\"Dispatch uses month-level congestion by hour of day. I trained a prediction "
         f"head (MAE {V.fc['congestion_mae']:.3f}) but have not connected it yet.\"",
         "Pass the predicted grid into UtilityModel for the test week; re-run."],
        ["2", f"\"{dm['all_six']} of 20 weight settings dominate on all six metrics\"",
         "verify_numbers.py:50-53 and the paper compare 30-episode sweep runs "
         "(run_sweeps.py) with the 60-episode Table 1 baseline. Matched baseline "
         "(robustness.csv, same bench, 30 episodes): "
         f"{dx['all_six']} of 20 on all six; {dx['five_fair']} of 20 on all five "
         f"fairness metrics; {dx['more_util']} of 20 with more value.",
         f"\"All 20 settings are fairer on pay than the matched baseline; value ranges "
         f"{V.sweep_du_min:+.1f}% to {V.sweep_du_max:+.1f}%.\"",
         "Run the Kang baseline inside run_sweeps at 30 episodes (or the sweep at 60)."],
        ["3", "Short paper: best sweep point is \"+6.7% above the baseline\"",
         "content.py:619-620 divides by the one-gap-at-a-time baseline (paper-utility "
         "world, different run).",
         f"\"Against the matched baseline it is {V.sweep_best_vs_matched:+.1f}%, with "
         f"{int(V.sweep_best.n_idle_drivers)} idle drivers.\"",
         "Use the matched baseline."],
        ["4", "Short paper Table 3 value changes (+5.3%, +4.7%, +3.0%)",
         "run_gap_isolation.py builds a paper-utility bench and a traffic-aware bench; "
         "env.py totals each run's own utility, and paper mode also uses τ̄ for busy "
         "time. Different yardsticks.",
         f"\"Only same-world rows compare: Gap 1b alone costs "
         f"{-V.iso_d['2. Paper + Gap 1b only']:.1f}%; in the traffic world my objective "
         f"costs {-V.iso_time_all_vs_1a:.1f}%.\"",
         "Re-score all runs with one fixed yardstick."],
        ["5", "Citation errors in the short paper's Table 2",
         "content.py:729-731: REASSIGN cites xu2018 (Xu et al. KDD 2018, a different "
         "paper); Balance Ride-Pooling cites lesmana2019. references.bib lists \"Kang, "
         "X.\" (first author is Yufan Kang).",
         "\"REASSIGN is Lesmana et al. 2019; Balance Ride-Pooling is Raman et al. 2021.\"",
         "Copy the correct entries from outputs/paper/references.bib."],
        ["6", "Short paper labels Greedy \"efficiency only\"",
         "content.py:728; but run_experiments.py:128 uses make_paper_greedy (Eq. 3 with "
         "fairness on totals).",
         "\"Greedy uses the paper's Eq. 3, fairness on totals.\"",
         "Rename the row."],
        ["7", "Forecaster baseline described as \"same as last hour\"",
         "content.py:411-413; forecaster.py:245 uses \"last week's same hour\" (seasonal "
         "naive).",
         "\"27% better than repeating last week's count for the same hour.\"",
         "Fix the sentence."],
        ["8", "\"March 2016 is the last full month with GPS coordinates\"",
         "content.py:323-325. REPORT.md says coordinates were dropped from July 2016; "
         "github.com/AhmedRiyad/nyc-taxi-data (fork of toddwschneider/nyc-taxi-data) "
         "says the same.",
         "\"Same month as the base paper, and before the TLC switched to zone IDs.\"",
         "Fix the sentence."],
        ["9", "\"No driver is left with no work\"",
         f"True in the main run (1 -> 0). Not in others: all-gaps isolation run "
         f"{int(V.iso_all.n_idle_drivers)} idle (baseline 0); seed 3: "
         f"{int(V.seeds[2]['k'].n_idle_drivers)} vs {int(V.seeds[2]['o'].n_idle_drivers)}; "
         f"parity-best sweep point {int(V.sweep_best.n_idle_drivers)}.",
         "\"In the main run idle drivers went from 1 to 0; it is not guaranteed.\"",
         "Add a minimum-work floor; qualify the claim."],
        ["10", "Ablations with different training budgets; \"lookahead\" flag unused",
         "run_experiments.py:193 and :201 train the static-utility and no-fairness "
         "ablations for half the episodes on the real week only; momaql.py:62 stores "
         "use_lookahead but never reads it; config lookahead_slots unused.",
         "\"Those two ablations are indicative; 'with prediction' means training also "
         "on the forecast week.\"",
         "Give every ablation the same budget and data."],
        ["11", "State size in the docs (20,880) vs the code (104,400)",
         "momaql.py:77 n_buckets = 5 x 5; full_run.log '…/104400 states'. README.md, "
         "REPORT.md, EQUATIONS.md and the momaql.py docstring say 48 x 87 x 5. The base-method "
         "reproduction also uses the enlarged state.",
         "\"48 profiles x 87 nodes x 25 deficit levels, shared by all RL methods.\"",
         "Update the docs."],
        ["12", "\"90x worse\" (README, REPORT) and \"roughly ninety\" (paper draft)",
         f"smoke_greedy_metrics.csv: {V.sm_eff.rate_var_between:.4f} -> "
         f"{V.sm_pap.rate_var_between:.4f} = {V.sm_factor:.0f}x (90x came from rounding "
         f"to 0.004). main.tex:62 uses 0.0062 -> 0.2473, which is "
         f"{V.long_paper_factor:.0f}x.",
         f"\"About {V.sm_factor:.0f} times.\"",
         "Recompute from the CSV."],
    ]
    G.table(["#", "Issue", "Evidence", "Safe wording", "Fix"], high,
            widths=[0.3, 1.6, 3.3, 2.5, 2.3], size=7.8,
            caption="Fix before submission or be ready to explain.")
    low = [
        ["13", "Short paper: \"87 places ... covering 99.98% of all trips\"",
         "99.98% = share of trips on node pairs with a directly measured distance "
         "(dataset_audit.json od_trip_coverage_pct). Endpoint coverage is 99.94% "
         "(REPORT.md only)."],
        ["14", "Short paper: Manhattan filter is \"10.75% of the rows we removed\"",
         f"It is {V.bbox_only_pct:.2f}% of all raw rows; another {V.multi_pct:.2f}% fail "
         f"several filters at once; quality-only checks {V.quality_only_pct:.2f}%."],
        ["15", "Forecaster minor leakage and stale notes",
         "forecaster.py:156-159 use full-month totals for pair selection and level "
         "features; lag 167 reaches the first test hour once; docstring mentions a "
         "dropped two-week lag; batch size 256 overridden to 4,096; n_lags unused."],
        ["16", "3/1/3 day split defined but unused",
         "timeline.py labels phases; no method or metric reads them. All 7 days are "
         "simulated and scored the same way."],
        ["17", "τ̄ is a median", "traveltime.py uses the median per route; the paper "
         "says mean. Harmless but say \"period travel time\"."],
        ["18", "Group labels set at creation", f"{V.ft_ge40} of {V.n_ft} full-timers reach "
         f"40 h (minimum {V.h_ft_min:.1f} h); realised_group() is never called."],
        ["19", "LAF without its learned re-weighting",
         "run_experiments.py:129 builds LAFPolicy(cfg) with no value table."],
        ["20", "Stale config comment",
         "config.py UtilityConfig docstring quotes 2.42x / 4.60x from early profiling; "
         f"final values are {V.audit['ratio_median']:.2f}x / {V.audit['ratio_max']:.2f}x."],
        ["21", "\"Utilisation pinned at 0.99\" under the paper protocol",
         "That is the fleet-level busy share from the log; the per-driver mean in "
         f"robustness.csv is {V.r_kp.util_mean:.2f} because about half the drivers are idle."],
    ]
    G.table(["#", "Issue", "Detail"], low, widths=[0.3, 3.0, 6.7], size=7.9,
            caption="Minor inconsistencies (good to know, low risk).")
    G.portrait()


# ==========================================================================
def b11_sources(G, V):
    G.h("B11. Sources checked for this guide", 2)
    G.table(["Material", "What was checked"], [
        ["Base paper", "lncs14949217.pdf via paper_text.txt: all equations, settings, "
         "Tables 1-2, Figs. 4-5, related work"],
        ["Gap document", "GAP_Research -MTP.pdf via gap_text.txt"],
        ["Progress update", "MTP_Progress_Update.pdf (text extracted)"],
        ["Project notes", "README.md, REPORT.md, EQUATIONS.md, conversation.md"],
        ["Code", "ltf/config.py, utility.py, sim/env.py, metrics/fairness.py, "
         "methods/base.py, greedy.py, classical.py, momaql.py, predict/forecaster.py, "
         "data/traveltime.py, experiments/setup.py; data/prepare.py, graph.py, demand.py, "
         "sim/timeline.py, drivers.py, requests.py, scenario.py (via a code-reading pass); "
         "scripts/run_experiments.py, run_gap_isolation.py, run_sweeps.py, "
         "run_robustness.py"],
        ["Results", "outputs/table1_methods.csv, table2_ablations.csv, gap_isolation.csv, "
         "fig4_horizon.csv, robustness.csv, sweep_*.csv, forecaster_results.json, "
         "dataset_audit.json, phase2_driver_fleet.csv, gap1b_blindspot_pairs.csv, "
         "smoke_greedy_metrics.csv, full_run.log, gap_isolation_run.log, sweep_run.log, "
         "robustness_run.log, outputs/terminal/*.txt"],
        ["Caches (read-only)", "cache/distance.npz (circuity), cache/traveltime*.npz "
         "(train/test split checked by trip counts; worked example in B4.1)"],
        ["Short paper", "short_paper/short_paper.tex, content.py, references.bib, "
         "verify_numbers.py, README.md; long draft outputs/paper/main.tex"],
        ["Outside sources", "nber.org/papers/w24732 (Cook et al.); nyc.gov TLC 2020 "
         "factbook and FHV driver pay rule; github.com/AhmedRiyad/nyc-taxi-data (coordinate "
         "format change). Content from these was rephrased."],
    ], widths=[1.5, 5.3], size=8.6)
    G.h("What could not be verified", 3)
    G.bullets([
        "The original PDFs of Raman et al., Lesmana et al. and Shi et al. are not in the "
        "project; their descriptions come from the base paper.",
        "Experiments were not re-run for this guide (about 2-3 hours); every number is "
        "read from the saved outputs.",
        "The 99.94% endpoint coverage and some early profiling numbers appear only in "
        "REPORT.md, not in a result file.",
        "Per-driver outcomes (for example for drivers #21 and #186) are not stored in "
        "the result files.",
        "Whether hours-aware fairness is new outside the papers studied needs a wider "
        "literature search.",
        "dataset/CHECKSUMS.txt was not re-checked against the files.",
    ], size=9.6)


def glossary(G):
    G.h("Glossary of terms in simple English", 2)
    G.table(["Term", "Meaning"], [
        ["Ablation", "Remove one part of a method to see what that part does."],
        ["Assignment / matching", "Which driver gets which request in one decision step."],
        ["Between-group variance", "How far the group averages (full-time vs part-time) "
         "are from the overall average."],
        ["Coefficient of variation (CV)", "Standard deviation divided by the mean; a "
         "spread measure without units (the paper's Eq. 8)."],
        ["Congestion multiplier c", "How much slower a route is now than its usual time "
         "(1 = normal)."],
        ["Deadhead", "Driving empty to reach the passenger; unpaid."],
        ["Episode", "One full simulated week used for training."],
        ["Gini coefficient", "Inequality score from 0 (all equal) to 1 (one person has "
         "everything)."],
        ["Hungarian algorithm", "Finds the best possible one-to-one matching in a step."],
        ["Law of total variance", "Total variance = within-group part + between-group "
         "part, exactly."],
        ["Leakage", "When a model accidentally uses information from the test period."],
        ["MDP", "Markov Decision Process: states, actions, rewards, step by step."],
        ["MOMAQL", "Multi-objective multi-agent Q-learning: one shared learned value table "
         "that scores driver-request pairs with several goals combined into one score."],
        ["Node / OD pair", "A map location / an origin-destination pair of locations."],
        ["Occupancy", "How many 5-minute slots a trip keeps a driver busy."],
        ["Offered load", "Driver time the requests would need / driver time available."],
        ["Opportunity-normalised utilisation", "Utilisation compared with peers online "
         "at the same times."],
        ["Scalarisation", "Combining several goals into one number to optimise."],
        ["Seasonal naive", "Forecast = the value at the same hour one week earlier."],
        ["Seed", "The starting number for random choices; a different seed gives a "
         "different random draw."],
        ["Service rate", "Share of servable requests that got a driver."],
        ["TD learning", "Temporal-difference learning: nudge a value estimate towards "
         "reward + discounted next value."],
        ["Utilisation", "Share of a driver's online time spent working."],
        ["Utility", "Value of a ride in the paper's units (km-equivalent)."],
        ["Variance", "Average squared distance from the mean; 0 means everyone is equal."],
        ["Within-group variance", "How unequal drivers are compared with peers in their "
         "own group."],
    ], widths=[2.0, 4.8], size=8.8)
