"""Diagrams drawn specifically for the interview guide.

Writes only into MTP_Interview_Preparation/figures/. Existing research figures
in outputs/ are embedded in the guide as they are and never modified.

  fig_research_workflow.png   the 12-stage research journey
  fig_execution_pipeline.png  what the code does, file by file, plus one 5-minute decision
  fig_gap_chain.png           gap -> change -> code -> test -> result, per gap
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

sys.dont_write_bytecode = True

FIG = Path(__file__).resolve().parent / "figures"

NAVY = "#1F3B5B"
TEAL = "#2E7D6B"
PLUM = "#7A3E6A"
RUST = "#A63D2F"
SAND = "#8A6D3B"
GREY = "#444444"
FILL = {NAVY: "#EEF2F7", TEAL: "#EEF6F3", PLUM: "#F5EEF3", RUST: "#F8EFEE",
        SAND: "#F6F2EA"}


def _box(ax, x, y, w, h, title, lines, color, title_size=10.5, body_size=8.6):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.012,rounding_size=0.018",
                                linewidth=1.6, edgecolor=color, facecolor=FILL[color]))
    ax.text(x + w / 2, y + h - 0.035, title, ha="center", va="top",
            fontsize=title_size, fontweight="bold", color=color)
    ax.text(x + w / 2, y + h - 0.085, "\n".join(lines), ha="center", va="top",
            fontsize=body_size, color="#222222", linespacing=1.45)


def _arrow(ax, p, q, rad=0.0, color=GREY):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle="-|>", mutation_scale=13,
                                 linewidth=1.5, color=color,
                                 connectionstyle=f"arc3,rad={rad}"))


# --------------------------------------------------------------------------
def research_workflow(V) -> Path:
    stages = [
        ("1  Define the problem", ["Fair pay for drivers when", "they work different hours"], NAVY),
        ("2  Study the base paper", ["Kang et al., ECML PKDD 2024", "+ its 4 baselines"], NAVY),
        ("3  Identify the gaps", ["1a traffic ignored", "1b hours ignored", "2  access to work ignored"], NAVY),
        ("4  Measure the gaps", [f"travel time {V.audit['ratio_median']:.2f}x peak/off-peak",
                                 f"{V.sign_flip:.1f}% utility sign flips",
                                 f"{V.hidden_gap:.1f}x hidden hourly gap"], TEAL),
        ("5  Build data + simulator", [f"{V.kept_rows/1e6:.1f}M trips, {V.audit['n_nodes']} nodes",
                                       f"{V.n_drivers} simulated drivers",
                                       "5-minute decisions"], TEAL),
        ("6  Reproduce the baselines", ["Greedy, REASSIGN, LAF,", "Balance Ride-Pooling,",
                                         "Kang et al. objective"], TEAL),
        ("7  Design + implement fix", ["traffic-aware ride value", "hourly-pay fairness (within",
                                        "+ between), access fairness"], PLUM),
        ("8  Run experiments", ["main comparison, ablations,", "one-gap-at-a-time, horizon,",
                                 "sweep, seeds, money units"], PLUM),
        ("9  Evaluate with metrics", ["pay ratio, Var(hourly pay),", "within / between,",
                                       "Var(utilisation), total value"], PLUM),
        ("10  Compare + analyse", [f"ratio {V.k.rate_group_ratio:.2f} -> {V.o.rate_group_ratio:.2f}",
                                    f"between-group {V.d_between:+.1f}%",
                                    f"total value {V.d_util:+.1f}%"], RUST),
        ("11  Check limits honestly", ["simulated drivers, 1 city,", "traffic fix alone hurts",
                                        "fairness, no forecast gain"], RUST),
        ("12  Write it up", ["short paper (DOCX + LaTeX),", "reports, every number", "read from result files"], RUST),
    ]
    fig, ax = plt.subplots(figsize=(15, 8.2))
    fig.subplots_adjust(left=0.005, right=0.995, bottom=0.005, top=0.995)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    w, h = 0.215, 0.22
    xs = [0.02, 0.27, 0.52, 0.765]
    ys = [0.72, 0.40, 0.08]
    pos = []
    for row in range(3):
        cols = xs if row % 2 == 0 else xs[::-1]
        for c in cols:
            pos.append((c, ys[row]))
    for (title, lines, color), (x, y) in zip(stages, pos):
        _box(ax, x, y, w, h, title, lines, color)
    for i in range(len(pos) - 1):
        (x0, y0), (x1, y1) = pos[i], pos[i + 1]
        if abs(y0 - y1) < 1e-6:
            if x1 > x0:
                _arrow(ax, (x0 + w, y0 + h / 2), (x1, y1 + h / 2))
            else:
                _arrow(ax, (x0, y0 + h / 2), (x1 + w, y1 + h / 2))
        else:
            _arrow(ax, (x0 + w / 2, y0), (x1 + w / 2, y1 + h))
    ax.text(0.5, 0.985, "The research journey: from a real-world question to a measured answer",
            ha="center", va="top", fontsize=13.5, fontweight="bold", color=NAVY)
    ax.text(0.5, 0.025, "Blue = understanding the problem   Green = evidence and setup   "
            "Purple = the new method and its tests   Red = conclusions",
            ha="center", va="bottom", fontsize=9, color=GREY, style="italic")
    out = FIG / "fig_research_workflow.png"
    fig.savefig(out, dpi=170, bbox_inches="tight")
    plt.close(fig)
    return out


# --------------------------------------------------------------------------
def execution_pipeline(V) -> Path:
    fig, ax = plt.subplots(figsize=(15.5, 9.6))
    fig.subplots_adjust(left=0.005, right=0.995, bottom=0.005, top=0.995)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    a = V.audit
    w, h = 0.19, 0.19
    xs = [0.012, 0.262, 0.512, 0.762]      # column origins; boxes leave room for arrows
    pad = 0.012                            # FancyBboxPatch pad, so arrows start outside it
    row1 = 0.755
    _box(ax, xs[0], row1, w, h, "Raw data (given)",
         [f"NYC yellow taxi, March 2016", f"{V.raw_rows:,} rows, 19 columns",
          "trips only: no driver IDs,", "no hours, no busy time"], SAND)
    _box(ax, xs[1], row1, w, h, "ltf/data/prepare.py",
         ["clean (bbox, distance, fare,", "duration, speed filters)",
          f"{V.kept_rows:,} trips kept", f"0.01 deg grid -> {a['n_nodes']} nodes"], NAVY)
    _box(ax, xs[2], row1, w, h, "graph.py + traveltime.py",
         [f"Geo distance {a['n_nodes']}x{a['n_nodes']} (medians)",
          f"travel time {a['n_nodes']}x{a['n_nodes']}x48 profiles",
          "c = tau / tau_bar, clip [0.5, 3]",
          "train / test copies split at 25 Mar"], TEAL)
    _box(ax, xs[3], row1, w, h, "demand.py",
         [f"requests per OD pair per hour", f"{a['n_nodes']}x{a['n_nodes']}x744",
          f"total {a['demand_total']:,}", "feeds forecaster + driver homes"], TEAL)
    row2 = 0.475
    _box(ax, xs[0], row2, w, h, "sim/ scenario",
         ["timeline: 2,016 five-minute slots", "(25-31 Mar 2016)",
          f"drivers: {V.n_ft} FT + {V.n_pt} PT shifts",
          f"requests: {V.n_requests:,} (load {V.offered_load:.2f})"], PLUM)
    _box(ax, xs[1], row2, w, h, "predict/forecaster.py",
         ["MLP, 16 features, 256-128 trunk", "demand head + congestion head",
          f"MSE {V.fc['demand_mse_counts']:.2f} vs naive {V.fc['baseline_mse_counts']:.2f}",
          "-> synthetic training week"], PLUM)
    _box(ax, xs[2], row2, w, h, "methods/base.py",
         ["warm-up run, efficiency only", "calibrate_omegas():",
          f"w_total {V.omega_total:.2f}, w_rate {V.omega_rate:,.0f}",
          f"w_util {V.omega_util:,.0f}"], NAVY)
    _box(ax, xs[3], row2, w, h, "methods/momaql.py",
         ["train value table V[time, node,", "pay-deficit x work-deficit]",
          "on real week 18-24 Mar", "+ synthetic forecast week"], NAVY)
    row3, h3, wenv = 0.155, 0.215, 0.44
    _box(ax, xs[0], row3, wenv, h3, "sim/env.py  -  test week, one 5-minute slot at a time",
         ["1. drivers online and free  x  requests waiting now",
          "2. ride value U and busy time (slots) for every pair (utility.py)",
          "3. drop pairs with pickup > 5 km",
          "4. score = U - fairness penalty + 0.9^k V[next] - V[now]",
          "5. take best pair, update fairness trackers, repeat; stop if score <= 0"],
         RUST, body_size=8.4)
    _box(ax, xs[2], row3, w, h3, "metrics/fairness.py",
         ["total utility, service rate", "Var(total)  [paper Eq. 2]",
          "hourly pay: Var, within, between,", "PT/FT ratio, Gini; Var(util), idle"], RUST)
    _box(ax, xs[3], row3, w, h3, "scripts/ + outputs/",
         ["run_experiments / gap_isolation", "run_sweeps / run_robustness",
          "-> CSV result files", "-> figures, reports, short paper"], RUST)
    # arrows within a row: from the right edge of one box to the left edge of the next
    for row, hh in ((row1, h), (row2, h)):
        for i in range(3):
            _arrow(ax, (xs[i] + w + pad + 0.002, row + hh / 2),
                   (xs[i + 1] - pad - 0.002, row + hh / 2))
    _arrow(ax, (xs[0] + wenv + pad + 0.002, row3 + h3 / 2), (xs[2] - pad - 0.002, row3 + h3 / 2))
    _arrow(ax, (xs[2] + w + pad + 0.002, row3 + h3 / 2), (xs[3] - pad - 0.002, row3 + h3 / 2))
    # arrows between rows, straight through the empty band
    cx = [x + w / 2 for x in xs]
    _arrow(ax, (cx[2], row1 - pad - 0.004), (cx[0], row2 + h + pad + 0.004))
    _arrow(ax, (cx[3], row1 - pad - 0.004), (cx[1], row2 + h + pad + 0.004))
    _arrow(ax, (cx[3], row2 - pad - 0.004), (xs[0] + wenv * 0.6, row3 + h3 + pad + 0.004))
    ax.text(0.5, 0.998, "Technical execution pipeline: what each part of the code produces",
            ha="center", va="top", fontsize=13.5, fontweight="bold", color=NAVY)
    ax.text(0.5, 0.105,
            "Note: the congestion head is trained and scored, but dispatch currently reads the month-level "
            "congestion table (see Section B10, issue 1).",
            ha="center", va="top", fontsize=9.5, color=RUST, style="italic")
    ax.text(0.5, 0.06,
            "Same drivers, same requests, same travel times for every method. Only the objective changes "
            "between the reproduced baseline and the proposed method.",
            ha="center", va="top", fontsize=9.5, color=GREY, style="italic")
    out = FIG / "fig_execution_pipeline.png"
    fig.savefig(out, dpi=170, bbox_inches="tight")
    plt.close(fig)
    return out


# --------------------------------------------------------------------------
def gap_chain(V) -> Path:
    lanes = [
        ("Gap 1a\nride value\nignores traffic", TEAL, [
            ("Change", ["c = slow-down factor", "per route and hour;", "U = Geo/c - Geo*c"]),
            ("Code", ["traveltime.py", "utility.py", "(UtilityModel)"]),
            ("Test", ["reduces to paper at c=1", "one-gap-at-a-time run",
                      "static-utility ablation"]),
            ("Result", [f"{V.audit['ratio_median']:.2f}x travel-time swing;",
                        f"{V.sign_flip:.1f}% sign flips;",
                        f"alone: pay spread x{V.iso_1a_ratevar_x:.2f} worse"]),
        ]),
        ("Gap 1b\nfairness\nignores hours", NAVY, [
            ("Change", ["hourly pay rho = o / H;", "Var split into within",
                        "+ between groups"]),
            ("Code", ["metrics/fairness.py", "methods/base.py", "momaql.py _penalty"]),
            ("Test", ["main comparison,", "seeds, money units,", "horizon, sweep"]),
            ("Result", [f"PT/FT ratio {V.k.rate_group_ratio:.2f} -> {V.o.rate_group_ratio:.2f}",
                        f"between-group {V.d_between:+.1f}%",
                        f"total value {V.d_util:+.1f}%"]),
        ]),
        ("Gap 2\nno check on\naccess to work", PLUM, [
            ("Change", ["busy for real trip time;", "utilisation = busy / online;",
                        "Var(utilisation) penalty"]),
            ("Code", ["sim/env.py", "utility.occupancy_slots", "fairness.py, momaql.py"]),
            ("Test", ["main comparison,", "w/o utilisation ablation,", "one-gap-at-a-time run"]),
            ("Result", [f"Var(util) {V.d_util_var:+.1f}%",
                        f"normalised {V.d_util_adj:+.1f}%",
                        f"term removed: {V.noutil_worse:.0f}% worse"]),
        ]),
    ]
    fig, ax = plt.subplots(figsize=(15.5, 7.8))
    fig.subplots_adjust(left=0.005, right=0.995, bottom=0.005, top=0.995)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    lane_h, top, gap_y = 0.25, 0.915, 0.035
    bw, step = 0.17, 0.215          # box width and pitch -> clear arrows between boxes
    pad = 0.012
    for i, (gap, color, steps) in enumerate(lanes):
        y = top - (i + 1) * lane_h - i * gap_y
        hh = lane_h - 0.02
        ax.add_patch(FancyBboxPatch((0.008, y), 0.115, hh,
                                    boxstyle="round,pad=0.01,rounding_size=0.02",
                                    linewidth=1.8, edgecolor=color, facecolor=color))
        ax.text(0.0655, y + hh / 2, gap, ha="center", va="center",
                fontsize=10.5, fontweight="bold", color="white", linespacing=1.3)
        _arrow(ax, (0.123 + pad, y + hh / 2), (0.165 - pad, y + hh / 2))
        x = 0.165
        for j, (title, lines) in enumerate(steps):
            _box(ax, x, y, bw, hh, title, lines, color, title_size=10, body_size=8.6)
            if j < len(steps) - 1:
                _arrow(ax, (x + bw + pad, y + hh / 2), (x + step - pad, y + hh / 2))
            x += step
    ax.text(0.5, 0.99, "Each gap, followed from the problem to the measured result",
            ha="center", va="top", fontsize=13.5, fontweight="bold", color=NAVY)
    ax.text(0.5, 0.012, "Results from the main run (60 training episodes) except the Gap 1a "
            "'alone' figure, which is from the one-gap-at-a-time runs (30 episodes).",
            ha="center", va="bottom", fontsize=9.5, color=GREY, style="italic")
    out = FIG / "fig_gap_chain.png"
    fig.savefig(out, dpi=170, bbox_inches="tight")
    plt.close(fig)
    return out


def build_all(V) -> dict:
    FIG.mkdir(parents=True, exist_ok=True)
    return {"workflow": research_workflow(V), "pipeline": execution_pipeline(V),
            "chain": gap_chain(V)}


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import guide_data

    paths = build_all(guide_data.load())
    for k, p in paths.items():
        print(k, p)
