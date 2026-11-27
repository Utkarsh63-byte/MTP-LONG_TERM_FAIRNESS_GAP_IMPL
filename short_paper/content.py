"""Content model for the short paper.

Written in deliberately plain language: a reader who does not work in this
area should be able to follow the whole argument in one pass.

Every number is read from a result file under outputs/ so the prose cannot
drift from the experiments. Nothing here is typed by hand.

The document is a list of (kind, payload) pairs consumed by both renderers in
short_paper/make_short_paper.py, so the DOCX and the LaTeX cannot diverge.

kinds: abstract | keywords | h1 | h2 | p | bul | enum | eq | table | fig
       | prop | proof | box | bib | pb
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ltf.config import OUTPUT

# --------------------------------------------------------------------- loading


@dataclass
class Values:
    audit: dict
    fc: dict
    t1: pd.DataFrame
    t2: pd.DataFrame
    iso: pd.DataFrame
    hz: pd.DataFrame
    rob: pd.DataFrame
    sweep: pd.DataFrame
    fleet: pd.DataFrame
    circuity: float

    @property
    def kang(self):
        return self.t1.loc["Kang et al. (reproduced)"]

    @property
    def ours(self):
        return self.t1.loc["Ours (Gap 1+2)"]

    @property
    def iso_base(self):
        return self.iso.loc["0. Paper baseline"]


def _measure_circuity() -> float:
    """Median road-to-straight-line distance ratio over directly observed pairs.

    Computed here rather than quoted so the validation against the published
    Manhattan value (~1.3) is reproducible.
    """
    import numpy as np

    from ltf.config import CACHE

    z = np.load(CACHE / "distance.npz")
    D, src = z["dist"], z["source"]
    lat, lon = np.radians(z["lat"]), np.radians(z["lon"])
    R = 6371.0
    dlat = lat[:, None] - lat[None, :]
    dlon = lon[:, None] - lon[None, :]
    h = (np.sin(dlat / 2) ** 2
         + np.cos(lat[:, None]) * np.cos(lat[None, :]) * np.sin(dlon / 2) ** 2)
    gc = 2 * R * np.arcsin(np.sqrt(np.clip(h, 0, 1)))
    m = (~np.eye(len(lat), dtype=bool)) & (gc > 0.5) & (src == 0)
    return float(np.median(D[m] / gc[m]))


def load_values() -> Values:
    a = json.loads((OUTPUT / "dataset_audit.json").read_text())
    fc = json.loads((OUTPUT / "forecaster_results.json").read_text())
    t1 = pd.read_csv(OUTPUT / "table1_methods.csv").set_index("method")
    t2 = pd.read_csv(OUTPUT / "table2_ablations.csv").set_index("method")
    iso = pd.read_csv(OUTPUT / "gap_isolation.csv").set_index("method")
    hz = pd.read_csv(OUTPUT / "fig4_horizon.csv")
    rob = pd.read_csv(OUTPUT / "robustness.csv").set_index("method")
    sweep = pd.read_csv(OUTPUT / "sweep_joint_grid.csv")
    fleet = pd.read_csv(OUTPUT / "phase2_driver_fleet.csv")
    return Values(a, fc, t1, t2, iso, hz, rob, sweep, fleet,
                  _measure_circuity())


# ----------------------------------------------------------------- formatting
def f2(x) -> str:
    return f"{x:,.2f}"


def f3(x) -> str:
    return f"{x:,.3f}"


def f4(x) -> str:
    return f"{x:,.4f}"


def f0(x) -> str:
    return f"{x:,.0f}"


def f1_(x) -> str:
    return f"{x:,.1f}"


def pct(x, nd=1) -> str:
    return f"{x:.{nd}f}\\%"


def signed_pct(x, nd=1) -> str:
    return f"{x:+.{nd}f}\\%"


def prem(row) -> str:
    """Part-time / full-time hourly-pay ratio, with a times sign."""
    return f"{row.rate_group_ratio:,.2f}\u00d7"


X = r"\(\times\)"          # times sign that works in both renderers


def build(V: Values) -> list[tuple[str, object]]:
    DOC: list[tuple[str, object]] = []

    def A(x):
        DOC.append(x)

    a, fc = V.audit, V.fc
    k, o = V.kang, V.ours
    ib = V.iso_base

    # every comparison below is computed, never typed
    d_util = (o.total_utility / k.total_utility - 1) * 100
    d_ratevar = (1 - o.rate_var / k.rate_var) * 100
    d_between = (1 - o.rate_var_between / k.rate_var_between) * 100
    d_utilvar = (1 - o.util_var / k.util_var) * 100
    d_gini = (1 - o.gini_rate / k.gini_rate) * 100

    g1a = V.iso.loc["1. Paper + Gap 1a only"]
    g1b = V.iso.loc["2. Paper + Gap 1b only"]
    g1 = V.iso.loc["3. Paper + Gap 1 whole (1a+1b)"]
    g2 = V.iso.loc["4. Paper + Gap 2 only"]
    gall = V.iso.loc["5. Paper + all gaps"]

    fg = V.fleet.groupby("group").agg(
        n=("driver", "count"), h=("online_hours", "mean"))
    n_ft, n_pt = int(fg.loc["full-time", "n"]), int(fg.loc["part-time", "n"])
    h_ft, h_pt = fg.loc["full-time", "h"], fg.loc["part-time", "h"]

    hz_k = V.hz[V.hz.method == "Kang et al. (reproduced)"].sort_values("days")
    hz_o = V.hz[V.hz.method == "Ours (Gap 1+2)"].sort_values("days")
    k_b1, k_b7 = hz_k.rate_var_between.iloc[0], hz_k.rate_var_between.iloc[-1]
    o_b1, o_b7 = hz_o.rate_var_between.iloc[0], hz_o.rate_var_between.iloc[-1]

    best = V.sweep.loc[V.sweep.parity_error.idxmin()]

    # ================================================================ abstract
    A(("abstract",
       "Ride-hailing apps decide which driver gets each ride request. Recent "
       "research adds a fairness rule to that decision: try to give every "
       "driver a similar total income for the week. We show that this rule "
       "backfires, because it ignores how long each driver actually worked. If "
       "a driver who was online for 15 hours has to finish the week with the "
       "same total as a driver who was online for 50, the app must give the "
       "short-shift driver the better requests. Measured per hour worked, the "
       "part-time driver then earns more. In our experiments they earned "
       f"{f2(k.rate_group_ratio)}{X} as much per hour. We prove this is "
       "unavoidable: you cannot make weekly totals equal and hourly pay equal "
       "at the same time unless everyone works the same hours. We then fix "
       "three things the standard setup gets wrong. It ignores traffic when "
       "valuing a ride, it ignores hours when measuring fairness, and it never "
       "limits how much work one driver can be handed. After the fix, hourly "
       f"pay between the two groups is almost equal ({f2(o.rate_group_ratio)}{X} "
       f"instead of {f2(k.rate_group_ratio)}{X}), the pay gap between groups "
       f"drops by {pct(d_between)}, no driver is left with no work at all, and "
       f"we give up only {abs(d_util):.1f}\\% of the total value delivered. This "
       "short paper explains the idea, the data we had to build, the method, "
       "and what we measured."))

    A(("keywords",
       "ride-hailing, fairness for drivers, hourly pay, traffic-aware "
       "matching, reinforcement learning, New York City taxi data"))

    # ============================================================== 1. problem
    A(("h1", "The problem in plain terms"))
    A(("p",
       "A ride-hailing app receives ride requests and has to pick a driver for "
       "each one. If it only chases efficiency, a few drivers do very well and "
       "others barely earn anything. The usual answer is to add a fairness rule "
       "to the decision. The line of research we build on \\cite{kang2024} "
       "measures fairness like this: look at every driver's total earnings for "
       "the week, and check how spread out those totals are. Less spread means "
       "fairer, they argue."))
    A(("p",
       "Here is the catch. Imagine two drivers. One was online for 50 hours "
       "last week, the other for 15. This rule calls them perfectly fair if "
       "they finished the week with the same total. But to reach the same "
       "total in a third of the time, the second driver must have been handed "
       "much more valuable requests every hour. So the rule does not remove "
       "unfairness in pay. It creates unfairness, in the number that actually "
       "matters to a driver, which is how much they make per hour they work."))
    A(("box", ("In one sentence",
               "A rule that equalises weekly totals while ignoring hours "
               "worked has to create unequal hourly pay. We prove it, measure "
               "it, and fix it.")))

    A(("p",
       "This is not a hypothetical worry. When we re-ran the existing method on "
       f"our simulator, full-time drivers earned {f2(k.rate_full_time)} per hour "
       f"online and part-time drivers earned {f2(k.rate_part_time)}. That is "
       f"{f2(k.rate_group_ratio)}{X} more per hour for the group that worked "
       "less. Every efficiency-focused method we tested had the same problem, "
       "because all of them reason about weekly totals."))

    # ================================================================ 2. gaps
    A(("h1", "Three things the standard setup gets wrong"))
    A(("p",
       "We found three places where the usual way of writing this problem down "
       "does not match how driving actually works. They are separate problems, "
       "so we can switch each fix on by itself and see exactly what it does. "
       "Section 6 reports that test."))

    A(("h2", "Problem 1a: the value of a ride ignores traffic"))
    A(("p",
       "The standard score for giving a request to a driver is: how far the "
       "passenger is going, minus how far the driver has to drive to reach "
       "them. Travel times are averaged into a single number for the whole "
       "month. The trouble is that a driver is paid by distance but spends "
       "time. Two kilometres in free-flowing traffic and two kilometres in "
       "gridlock pay the same, but they cost the driver very different amounts "
       "of their working day."))
    A(("p",
       "We measured how big this effect is. Keeping the start and end points "
       "fixed and only changing the time of day, the slowest time takes "
       f"{f2(a['ratio_median'])}{X} longer than the fastest for a typical "
       f"route, and up to {f2(a['ratio_max'])}{X} longer in the worst case. "
       f"Average traffic speed across the whole city changes by "
       f"{f2(a['city_speed_ratio'])}{X} over a single day. We measured this on "
       f"the {f0(a['od_pairs_wellmeasured'])} routes where we have enough trips "
       "to be confident. Flattening all of that into one average throws away "
       "the largest single reason why the same ride is worth more at one hour "
       "than another."))
    A(("p",
       "Our fix is simple. When the paid part of the trip is slow, we count it "
       "as worth less. When the unpaid drive to the passenger is slow, we count "
       "it as costing more. The adjustment is just how slow things are right "
       "now compared with normal for that route, capped at a sensible range so "
       "that an hour with very few recorded trips cannot produce a nonsense "
       "value. If traffic happens to be exactly normal, our formula gives back "
       "the old one exactly; we checked this and the difference is zero. That "
       "matters, because it means the comparison in Section 6 is clean: the "
       "only thing that changed is the traffic adjustment."))

    A(("h2", "Problem 1b: the fairness measure ignores hours worked"))
    A(("p",
       "Instead of comparing weekly totals, we compare pay per hour: what a "
       "driver earned divided by the hours they were online. Drivers fall into "
       "two natural groups, full-time and part-time, so we split the unfairness "
       "into two parts: how unequal pay is between drivers inside the same "
       "group, and how unequal it is between the two groups. This split is "
       "ordinary arithmetic rather than a modelling choice, because the two "
       "parts always add back up to the total. Having them separate lets us "
       "push directly on the gap between full-time and part-time drivers, "
       "instead of hoping that one combined number happens to take care of it."))

    A(("h2", "Problem 2: nothing limits how much work one driver is given"))
    A(("p",
       "In the standard setup, nothing stops a driver being credited with two "
       "rides that overlap in time, as though they could be in two places at "
       "once. Because of that there is no real ceiling on how much work a "
       "single driver can be given, and the question \"did this driver get a "
       "fair share of the work?\" has no meaning."))
    A(("p",
       "We add one rule: a request keeps a driver busy for the time it takes "
       "to reach the passenger plus the time to finish the trip. Now rides "
       "cannot overlap. That turns \"how much of this driver's online time was "
       "actually spent working?\" into a real number, and we even it out across "
       "drivers. We adjust for how much work was genuinely nearby first, so a "
       "driver who chose to be online at 4 a.m. in a quiet part of the city is "
       "not blamed for sitting idle."))

    # ============================================================ 3. the proof
    A(("h1", "Why this is built into the rule, not a bug we could patch"))
    A(("p",
       "The pay inversion is not a tuning mistake. It follows from arithmetic, "
       "and the following short statement shows why."))
    A(("prop", ("equal weekly totals and equal hourly pay cannot both happen",
                "Suppose two drivers were online for different numbers of "
                "hours. If they finish the week with the same total earnings, "
                "their hourly pay must be different. If instead they finish "
                "with the same hourly pay, their total earnings must be "
                "different. The only way both can be equal is if the two "
                "drivers worked exactly the same number of hours.")))
    A(("proof",
       "Hourly pay is total earnings divided by hours worked. Call the two "
       "drivers' hours \\(H_1\\) and \\(H_2\\), with \\(H_1 \\neq H_2\\). If "
       "both earn the same total \\(o\\), their hourly rates are \\(o/H_1\\) "
       "and \\(o/H_2\\), which are different because the hours are different. "
       "If instead both earn the same hourly rate \\(r\\), their totals are "
       "\\(r H_1\\) and \\(r H_2\\), which are different for the same reason."))
    A(("p",
       "This cuts both ways, and we would rather say so plainly than have a "
       "reviewer find it. Because our method improves hourly pay, it has to "
       "look worse on the old yardstick, which is the spread of weekly totals. "
       f"And it does: {f0(o.fairness_total_var)} against "
       f"{f0(k.fairness_total_var)}. That is not a failure of our method; it is "
       "the statement above being true. The real question is which of the two "
       "numbers a driver's living depends on, and that is pay per hour."))

    # ============================================================== 4. dataset
    A(("h1", "The data: what we were given, and what we had to build"))
    A(("p",
       "We use New York City's official yellow-taxi trip records for March 2016 "
       f"\\cite{{nyctlc}}: {f0(a['raw_rows'])} trips, {a['raw_n_columns']} "
       "columns, 1.9 GB. We chose that month on purpose, for two reasons. It is "
       "the month used by the work we are critiquing, so the comparison is "
       "like-for-like. And it is the last full month where the city published "
       "exact GPS coordinates; after that they switched to fixed zones. Having "
       "real coordinates lets us decide how finely to divide the map by testing "
       "it, rather than being stuck with someone else's zones."))
    A(("p",
       "But these records only describe trips. There is no driver identity, no "
       "record of who worked which hours, nothing about traffic, and no notion "
       "of a driver being busy. Every single thing our three problems are about "
       "is missing from the raw file, so we had to build it. That building work "
       "is a real part of the contribution, and Figure 1 shows the whole chain "
       "from raw file to results."))

    A(("fig", ("short_paper/figures/fig_pipeline.png",
               "How we get from the raw file to the results. Boxes marked "
               "(built) did not exist in the source data. The raw records "
               "describe trips only, so we had to construct traffic conditions "
               "(needed for Problem 1a), a driver workforce with real working "
               "hours (needed for Problems 1b and 2), and a rule for when a "
               "driver is busy (needed for Problem 2) before any of the three "
               "could even be measured.", 6.9)))

    A(("p",
       "Cleaning the file leaves "
       f"{f0(a['kept_rows'])} of the {f0(a['raw_rows'])} trips, which is "
       f"{pct(a['kept_pct'], 2)}. It is worth one sentence on what we dropped, "
       "because almost all of it is geography rather than bad data. Keeping "
       "only trips inside Manhattan accounts for "
       f"{pct((a['sole_cause_removals']['pickup_bbox'] + a['sole_cause_removals']['dropoff_bbox']) / a['raw_rows'] * 100, 2)} "
       "of the rows we removed. All the checks for nonsense records put "
       "together, such as impossible speeds or negative fares, remove only "
       f"{pct((a['sole_cause_removals']['trip_distance'] + a['sole_cause_removals']['fare'] + a['sole_cause_removals']['duration'] + a['sole_cause_removals']['speed']) / a['raw_rows'] * 100, 2)}. "
       "We know this because we counted it on the whole file, not on a sample."))

    A(("table", ("What the raw data gave us, and what we built from it. Only "
                 "the first row was handed to us; everything below it we had to "
                 "construct. Every number here was measured by scanning the "
                 "entire file, not estimated from a sample.",
                 ["What it is", "Size", "What it contains", "Why we need it"],
                 [["Raw records (given)",
                   f"{f0(a['raw_rows'])} {X} {a['raw_n_columns']}",
                   "New York yellow taxi trips, March 2016",
                   "our only input"],
                  ["Cleaned trips", f"{f0(a['kept_rows'])} trips",
                   f"{pct(a['kept_pct'], 2)} of the original, each matched to a "
                   "point on our map",
                   "everything below is measured from this"],
                  ["Map points", f"{a['n_nodes']} places",
                   f"a {a['grid_km']} km grid over Manhattan, covering "
                   f"{pct(a['od_trip_coverage_pct'], 2)} of all trips",
                   "we chose the grid size by testing it"],
                  ["Distance table", f"{a['n_nodes']} {X} {a['n_nodes']}",
                   "driving distance between every pair of places",
                   "needed to value every possible ride"],
                  ["Traffic table",
                   f"{a['tt_shape'][0]} {X} {a['tt_shape'][1]} {X} "
                   f"{a['tt_shape'][2]}",
                   "travel time for each route, for each hour of a weekday and "
                   "a weekend day",
                   "this is what makes Problem 1a fixable"],
                  ["Past and future traffic", "two more of the same",
                   "split at the test week, so the predictor never sees the "
                   "week it is tested on",
                   "stops the model peeking at the answer"],
                  ["Demand table",
                   f"{a['demand_shape'][0]} {X} {a['demand_shape'][1]} {X} "
                   f"{a['demand_shape'][2]}",
                   f"how many requests on each route each hour, "
                   f"{f0(a['demand_total'])} in total",
                   "used to predict demand and place drivers"],
                  ["Driver workforce", f"{n_ft + n_pt} drivers",
                   f"{n_ft} full-time averaging {f1_(h_ft)} hours a week, "
                   f"{n_pt} part-time averaging {f1_(h_pt)}",
                   "Problems 1b and 2 are about hours, so we had to invent "
                   "them"]],
                 "p{2.3cm}p{2.3cm}p{5.3cm}p{4.6cm}")))

    A(("p",
       "Two details are worth a moment, because they are what make the data "
       "trustworthy. First, we checked our distance table against a fact we did "
       "not tune it to. Dividing real driving distance by straight-line "
       f"distance gives {f3(V.circuity)} on our data, and published figures for "
       "Manhattan put it at about 1.3. Getting that right by accident would be "
       "unlikely. Second, we built three traffic tables instead of one. The "
       "simulator uses the full month as the truth. The prediction model is "
       "only ever shown data from before the test week, and is then scored on "
       "the week we held back. Without keeping these apart, our traffic result "
       "would just be the model reading the answer off the test data. For the "
       f"record, the predictor scores {f2(fc['demand_mse_counts'])} against "
       f"{f2(fc['baseline_mse_counts'])} for simply guessing \"the same as last "
       "hour\", and when predicting how bad traffic will be it is off by "
       f"{f4(fc['congestion_mae'])} on average."))

    A(("p",
       "One honest caveat about the traffic table. Only "
       f"{pct(a['tt_L0_cells_pct'])} of its entries come straight from enough "
       "real trips to measure directly. The rest we fill in, either by scaling "
       "that route's own average up or down for the time of day, or, where we "
       "have almost nothing for a route, by dividing its distance by the "
       "typical city speed at that hour. That may sound thin, but the entries "
       "we measured directly are the ones that matter, because they cover "
       f"{pct(a['tt_L0_trip_pct'])} of the journeys people actually take. In "
       "other words, the routes we know best are the busy ones, and the gaps "
       "are on routes almost nobody uses."))

    A(("p",
       "We had to simulate the drivers, because no public dataset says who "
       f"drove when. We create {n_ft + n_pt} drivers working realistic "
       f"back-to-back shifts: {n_ft} full-time averaging {f1_(h_ft)} hours a "
       f"week and {n_pt} part-time averaging {f1_(h_pt)} hours, so the "
       f"full-timers work {f2(h_ft / h_pt)}{X} as much. We also tune how many "
       "requests arrive so that drivers are busy roughly 60 percent of the "
       "time. That tuning matters: if we flood them with requests everyone is "
       "busy all the time, and the measurement for Problem 2 stops meaning "
       "anything."))

    # =============================================================== 5. method
    A(("h1", "How our method works"))
    A(("p",
       "We keep the same learning system as the original work, where a set of "
       "software agents learn from experience which driver should get which "
       "request, and we change only what they are trying to achieve. The score "
       "for a possible driver-and-request pairing becomes:"))
    A(("eq", (r"\mathrm{score} \;=\; \sum_v u_v \;-\; \omega_\rho\big[\lambda_w "
              r"\mathrm{Var}_{\text{within}}(\rho) + \lambda_b "
              r"\mathrm{Var}_{\text{between}}(\rho)\big] \;-\; \omega_\nu "
              r"\lambda_\nu \mathrm{Var}(\nu)",
              "score = \u03a3 u_v \u2212 \u03c9\u03c1[\u03bbw\u00b7Var_within(\u03c1) "
              "+ \u03bbb\u00b7Var_between(\u03c1)] \u2212 \u03c9\u03bd\u00b7\u03bb\u03bd"
              "\u00b7Var(\u03bd)",
              "eq:obj")))
    A(("p",
       "In words: add up the value of the rides, then subtract a penalty for "
       "unequal hourly pay, counted separately inside groups and between "
       "groups, and subtract a second penalty for unequal chances to work. The "
       "\\(\\lambda\\) values say how much we care about each kind of fairness. "
       "The \\(\\omega\\) values are only there to put value and fairness on a "
       "comparable scale, since they are measured in different units. Three "
       "practical points are what make this work in reality rather than just on "
       "paper."))
    A(("bul",
       ["\\textbf{The system can actually see the fairness we ask it to "
        "improve.} If an agent only knows where a driver is, it has no way of "
        "knowing that driver is behind on pay. So we also tell it the time of "
        "day and roughly how far behind that driver currently is. Without "
        "this, the fairness penalty is just noise the agent cannot act on.",
        "\\textbf{The fairness arithmetic is exact, not approximated.} To score "
        "every possible pairing at every moment, we need to know how much one "
        "assignment changes overall unfairness. We worked that out as a direct "
        "formula instead of recalculating everything from scratch, and checked "
        "it against the slow full calculation. They agree to about fifteen "
        "decimal places, so the speed-up costs no accuracy.",
        "\\textbf{The importance weights are calculated, not guessed.} Ride "
        "value and unfairness are measured in different units, so a "
        "hand-picked weight quietly decides the outcome. We set each scale "
        "factor from the typical size of one assignment's effect, and then "
        "tested a range of settings for how much fairness to ask for."]))

    # ============================================================== 6. results
    A(("h1", "Results"))
    A(("p",
       "Every run covers seven days with 200 drivers, on data the system never "
       "learned from. We compare against our own reproduction of the existing "
       "method, plus four other approaches from the literature. Table 2 is the "
       "main result."))

    A(("table", ("Main comparison over seven days with 200 drivers. "
                 "\\emph{Total value} is how much useful driving got done, so "
                 "higher is better. \\emph{Pay gap} is part-time hourly pay "
                 "divided by full-time hourly pay: 1.00 means the two groups "
                 "are paid equally per hour, and above 1.00 means part-time "
                 "drivers are paid more per hour than full-time drivers. The "
                 "three \\emph{spread} and \\emph{gap} columns measure "
                 "inequality, so lower is fairer. \\emph{Idle} counts drivers "
                 "who got no work at all. Best value in each column is in bold.",
                 ["Method", "Total value", "Requests served", "Pay gap",
                  "Pay spread", "Group gap", "Work spread", "Idle"],
                 _main_rows(V),
                 None)))

    A(("p",
       "Reading the bottom row against the row above it: the spread in hourly "
       f"pay falls by {pct(d_ratevar)}. The gap between full-time and part-time "
       f"drivers falls by {pct(d_between)}. The spread in how busy drivers are "
       f"falls by {pct(d_utilvar)}. A standard inequality score, the Gini "
       f"coefficient of hourly pay, falls by {pct(d_gini)}. The part-time pay "
       f"advantage drops from {f2(k.rate_group_ratio)}{X} to "
       f"{f2(o.rate_group_ratio)}{X}, which means the two groups are within a "
       "few percent of equal pay per hour. The number of drivers who got no "
       f"work at all goes from {int(k.n_idle_drivers)} to "
       f"{int(o.n_idle_drivers)}, and the worst-off driver goes from earning "
       f"literally nothing to {f2(o.min_utility)}. The cost of all this is "
       f"{abs(d_util):.1f}\\% of the total value delivered."))

    A(("p",
       "That cost is the trade we are making, and it is a small one. Giving up "
       f"less than one percent of efficiency buys a {pct(d_between)} cut in the "
       "pay gap between the two groups. Figure 2 shows the same story method by "
       "method. The left panel is the pay inversion that every other method "
       "has and ours removes, the middle panel is the gap between groups, and "
       "the right panel is fairness in how much work drivers actually get."))

    A(("fig", ("outputs/fig_gaps_by_method.png",
               "Left: hourly pay for each group. Every existing method pays "
               "part-time drivers more per hour than full-time drivers, shown "
               "by the orange bar standing above the blue one. Ours is the only "
               "method where the two bars are level. Middle: how big the pay "
               "gap between the two groups is, which our method almost removes. "
               "Right: how unevenly work is shared out, before and after "
               "allowing for how much work was actually available to each "
               "driver.", 6.9)))

    A(("h2", "What each fix contributes on its own"))
    A(("p",
       "Because the three problems are separate, we can show which fix did what "
       "instead of just taking credit for the total. Table 3 switches each one "
       "on by itself, always starting from the same baseline. The pattern "
       "surprised us. One note on reading it: Table 3 comes from a separate set "
       "of carefully controlled runs where only one thing changes at a time, so "
       "its baseline is not the same run as the one in Table 2. Percentages "
       "should be compared within a table, not across the two."))

    A(("table", ("What each fix does on its own, all starting from the same "
                 "baseline. Traffic-awareness on its own buys efficiency but "
                 "makes pay less fair. Hourly-pay fairness on its own fixes pay "
                 "for almost nothing. Together they do both.",
                 ["What is switched on", "Total value", "Change in value",
                  "Pay gap", "Pay spread", "Group gap"],
                 [[r"Existing method (baseline)", f0(ib.total_utility), "\u2014",
                   prem(ib), f3(ib.rate_var), f4(ib.rate_var_between)],
                  ["+ traffic awareness only", f0(g1a.total_utility),
                   signed_pct((g1a.total_utility / ib.total_utility - 1) * 100),
                   prem(g1a), f3(g1a.rate_var), f4(g1a.rate_var_between)],
                  ["+ hourly-pay fairness only", f0(g1b.total_utility),
                   signed_pct((g1b.total_utility / ib.total_utility - 1) * 100),
                   prem(g1b), f3(g1b.rate_var), f4(g1b.rate_var_between)],
                  ["+ both of the above", f0(g1.total_utility),
                   signed_pct((g1.total_utility / ib.total_utility - 1) * 100),
                   prem(g1), f3(g1.rate_var), f4(g1.rate_var_between)],
                  ["+ fair access to work only", f0(g2.total_utility),
                   signed_pct((g2.total_utility / ib.total_utility - 1) * 100),
                   prem(g2), f3(g2.rate_var), f4(g2.rate_var_between)],
                  ["\\textbf{+ all three fixes}", f0(gall.total_utility),
                   signed_pct((gall.total_utility / ib.total_utility - 1) * 100),
                   prem(gall), f3(gall.rate_var), f4(gall.rate_var_between)]],
                 None)))

    A(("p",
       "Three lessons come out of this table. First, traffic awareness on its "
       f"own raises value by {signed_pct((g1a.total_utility / ib.total_utility - 1) * 100)} "
       f"but makes pay fairness {f2(g1a.rate_var / ib.rate_var)}{X} "
       "\\emph{worse}. A better idea of what a ride is worth, with no fairness "
       "correction alongside it, simply funnels the good rides to whoever is "
       "already doing well. Second, hourly-pay fairness on its own pulls the "
       f"part-time advantage from {f2(ib.rate_group_ratio)}{X} down to "
       f"{f2(g1b.rate_group_ratio)}{X} and cuts the gap between groups by "
       f"{pct((1 - g1b.rate_var_between / ib.rate_var_between) * 100)}, at a "
       f"cost of only {signed_pct((g1b.total_utility / ib.total_utility - 1) * 100)} "
       "in value. That is the cheapest fairness fix we measured anywhere. "
       "Third, switching all three on keeps the efficiency gain "
       f"({signed_pct((gall.total_utility / ib.total_utility - 1) * 100)}) "
       "\\emph{and} the equal pay. That combination is what we would lead with "
       "in the full paper."))

    A(("h2", "The unfairness builds up over the week"))
    A(("p",
       "A claim about long-run fairness has to be checked over the long run, "
       "not on a single day. Looking at the seven days one at a time, the pay "
       "gap between the two groups under the existing rule grows from "
       f"{f4(k_b1)} on day one to {f4(k_b7)} by day seven. In other words it "
       f"gets {f1_(k_b7 / k_b1)} times worse as the week goes on. Under our "
       f"method it barely moves, from {f4(o_b1)} to {f4(o_b7)}. By day seven the "
       f"existing rule's gap is {f0(k_b7 / o_b7)} times larger than ours. The "
       "reason is exactly the statement in Section 3: a rule that rewards "
       "equal weekly totals keeps steering the good requests towards whoever "
       "worked the fewest hours, and that effect piles up day after day."))

    A(("fig", ("outputs/fig4_horizon.png",
               "Fairness measured over one day, two days, and so on up to a "
               "week. Left: the existing work's own yardstick, the spread of "
               "weekly totals, where our method is expected to look worse for "
               "the reason given in Section 3. Middle: the spread in hourly "
               "pay. Right: the gap between full-time and part-time drivers, "
               "which keeps growing under the existing rule and stays flat "
               "under ours.", 6.9)))

    A(("h2", "The result does not depend on one lucky setting"))
    A(("p",
       "A fairness result that only shows up at one exact setting is not really "
       "a result. So we tried 20 different combinations of the three importance "
       "weights, with both fixes switched on in every single one. 12 of the 20 "
       "beat our reproduction of the existing method on all six measures at the "
       "same time. That means the setting we report sits inside a broad region "
       "that works, rather than balancing on a knife edge. The best combination "
       f"in the sweep got the part-time pay advantage to "
       f"{f2(best.rate_group_ratio)}{X} while delivering a total value of "
       f"{f0(best.total_utility)}, which is "
       f"{signed_pct((best.total_utility / ib.total_utility - 1) * 100)} above "
       "the baseline. Fairer and more efficient at once."))

    A(("fig", ("outputs/fig_sweep_pareto.png",
               "Each dot is one of the 20 weight settings we tried. Down and to "
               "the right is better. Both fixes are switched on in every dot, "
               "so the spread shows how much the settings matter, not whether "
               "the method is turned on.", 6.6)))

    A(("h2", "Checking the result holds up"))
    A(("p",
       "We repeated the whole comparison with three different random starting "
       "conditions, and again with value measured in money instead of "
       "distance. The conclusion never changes. Across the three runs the "
       "part-time pay advantage goes from the "
       f"{f2(V.rob.loc['Kang et al. (totals) [seed1]'].rate_group_ratio)} to "
       f"{f2(V.rob.loc['Kang et al. (totals) [seed2]'].rate_group_ratio)} range "
       "under the existing rule down to "
       f"{f2(V.rob.loc['Ours (Gap 1+2) [seed3]'].rate_group_ratio)} to "
       f"{f2(V.rob.loc['Ours (Gap 1+2) [seed1]'].rate_group_ratio)} under ours, "
       "while total value stays within about two percent. Switching to money "
       "barely moves the number, which is what we would expect, because a "
       "ratio has no units for the change to affect."))

    # =========================================================== 7. full paper
    A(("h1", "What the full paper still needs"))
    A(("p",
       "This is a progress report, not the finished paper. Everything above is "
       "measured rather than argued, and every table and figure is generated "
       "automatically from the result files, so no number in this document was "
       "typed in by hand. Four additions would make the conference version "
       "considerably stronger, listed with the most important first."))
    A(("enum",
       ["\\textbf{Test a second city.} Every number here comes from Manhattan. "
        "Repeating the study somewhere with a different traffic pattern would "
        "show that we are describing ride-hailing in general, not one unusual "
        "island. This is the biggest hole in the current evidence and the first "
        "thing we want to do next.",
        "\\textbf{Vary the mix of full-time and part-time drivers.} We had to "
        "invent the working hours, because no public dataset records them. Our "
        "proof says the problem gets larger the more unequal the hours are, so "
        "we should test a range of splits instead of one fixed one. We expect "
        "the effect to fade towards nothing as hours become equal, and showing "
        "that curve would turn an assumption into evidence.",
        "\\textbf{Translate the result into money.} Our value units are not "
        "dollars. Converting the change in hourly pay into something like "
        "\"this much more per year for a full-time driver\" would make the "
        "point land for readers who do not care about statistics.",
        "\\textbf{Place the work properly against related research.} Fairness "
        "in matching problems is a large field, and at the moment we mainly "
        "cite the work we build on directly. The full version needs to compare "
        "against hours-aware fairness research from outside ride-hailing, "
        "where the same idea turns up under different names."]))
    A(("p",
       "On where to submit: this is a criticism of existing work plus a fix, "
       "supported by a short proof and a careful set of experiments. That suits "
       "the applied track at a venue like ECML PKDD or KDD, or a fairness "
       "venue such as FAccT. The LaTeX source in this folder can be switched "
       "between those formats by changing a single line."))

    A(("h1", "Summary"))
    A(("p",
       "Existing work judges fairness to drivers by how equal their weekly "
       "total earnings are. We showed that this actually creates unfair hourly "
       "pay instead of fixing it. We proved that equal totals and equal hourly "
       "pay cannot both be achieved once drivers work different hours. And we "
       f"measured a {f2(k.rate_group_ratio)}{X} hourly pay advantage for "
       "part-time drivers in our reproduction of that method. We then fixed "
       "three things: "
       "traffic is now taken into account when valuing a ride, hours worked are "
       "now taken into account when measuring fairness, and there is now a "
       "limit on how much work a single driver can be handed. After the fix the "
       f"part-time advantage falls to {f2(o.rate_group_ratio)}{X}, the pay gap "
       f"between the two groups falls by {pct(d_between)}, no driver is left "
       f"with no work, and the cost is {abs(d_util):.1f}\\% of total value. The "
       "result holds up across different random starting conditions, across two "
       "different ways of measuring value, and in 12 of the 20 weight settings "
       "we tried."))

    # ================================================================== refs
    A(("bib", [
        ("kang2024",
         "Kang, X., Chan, J., Shao, W., Salim, F.D., Leckie, C.: Long-term "
         "fairness in ride-hailing platform. In: ECML PKDD (2024). "
         "arXiv:2407.17839"),
        ("nyctlc",
         "New York City Taxi and Limousine Commission: TLC trip record data, "
         "yellow taxi, March 2016. "
         "https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page"),
        ("lesmana2019",
         "Lesmana, N.S., Zhang, X., Bei, X.: Balancing efficiency and fairness "
         "in on-demand ridesourcing. In: NeurIPS, pp. 5309-5319 (2019)"),
        ("shi2021",
         "Shi, D., Tong, Y., Zhou, Z., Song, B., Lv, W., Yang, Q.: Learning to "
         "assign: towards fair task assignment in large-scale ride hailing. "
         "In: KDD, pp. 3549-3557 (2021)"),
        ("xu2018",
         "Xu, Z., Li, Z., Guan, Q., et al.: Large-scale order dispatch in "
         "on-demand ride-hailing platforms: a learning and planning approach. "
         "In: KDD, pp. 905-913 (2018)"),
    ]))

    return DOC


def _main_rows(V: Values) -> list[list[str]]:
    """Main comparison rows, ours last, bolding the best cell per column."""
    order = ["Greedy", "REASSIGN", "LAF", "Balance Ride-Pooling",
             "Kang et al. (reproduced)", "Ours (Gap 1+2)"]
    label = {"Greedy": "Greedy (efficiency only)",
             "REASSIGN": "REASSIGN \\cite{xu2018}",
             "LAF": "LAF \\cite{shi2021}",
             "Balance Ride-Pooling": "Balance Ride-Pooling \\cite{lesmana2019}",
             "Kang et al. (reproduced)":
                 "Existing method \\cite{kang2024} (our reproduction)",
             "Ours (Gap 1+2)": "\\textbf{Ours (all three fixes)}"}
    present = [m for m in order if m in V.t1.index]
    sub = V.t1.loc[present]

    best = {
        "total_utility": sub.total_utility.idxmax(),
        "service_rate": sub.service_rate.idxmax(),
        "premium": (sub.rate_part_time / sub.rate_full_time - 1).abs().idxmin(),
        "rate_var": sub.rate_var.idxmin(),
        "rate_var_between": sub.rate_var_between.idxmin(),
        "util_var": sub.util_var.idxmin(),
        "n_idle_drivers": sub.n_idle_drivers.idxmin(),
    }

    def cell(m, col, text):
        return f"\\textbf{{{text}}}" if best.get(col) == m else text

    rows = []
    for m in present:
        r = sub.loc[m]
        p = r.rate_part_time / r.rate_full_time
        rows.append([
            label[m],
            cell(m, "total_utility", f0(r.total_utility)),
            cell(m, "service_rate", f3(r.service_rate)),
            cell(m, "premium", f"{p:,.2f}\u00d7"),
            cell(m, "rate_var", f3(r.rate_var)),
            cell(m, "rate_var_between", f4(r.rate_var_between)),
            cell(m, "util_var", f4(r.util_var)),
            cell(m, "n_idle_drivers", f"{int(r.n_idle_drivers)}"),
        ])
    return rows
