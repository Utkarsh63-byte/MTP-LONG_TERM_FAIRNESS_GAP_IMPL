"""Draw the end-to-end pipeline figure for the short paper.

Run:  .venv/bin/python -m short_paper.make_flow_figure
Produces: short_paper/figures/fig_pipeline.png
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

HERE = Path(__file__).resolve().parent
FIGDIR = HERE / "figures"

RAW = "#8c6d46"
MID = "#1f4e79"
DER = "#2e7d5b"
SIM = "#7a3b6a"
OUT = "#a03030"


def box(ax, x, y, w, h, title, lines, colour, fs_title=8.6, fs_body=7.2):
    """Draw a titled box; body lines are spaced to fit inside h."""
    ax.add_patch(FancyBboxPatch(
        (x, y), w, h, boxstyle="round,pad=0.008,rounding_size=0.018",
        linewidth=1.5, edgecolor=colour, facecolor=colour + "14"))
    cx = x + w / 2
    top_pad = 0.030
    ax.text(cx, y + h - top_pad, title, ha="center", va="top",
            fontsize=fs_title, fontweight="bold", color=colour)
    # remaining vertical room below the title, split evenly across lines
    body_top = y + h - top_pad - 0.052
    body_room = body_top - y - 0.018
    n = max(len(lines), 1)
    step = body_room / n
    for i, ln in enumerate(lines):
        ax.text(cx, body_top - (i + 0.5) * step, ln, ha="center",
                va="center", fontsize=fs_body, color="#222222")


def arrow(ax, p, q, colour="#4a4a4a", rad=0.0):
    ax.add_patch(FancyArrowPatch(
        p, q, arrowstyle="-|>", mutation_scale=11, linewidth=1.3,
        color=colour, connectionstyle=f"arc3,rad={rad}",
        shrinkA=2, shrinkB=2))


def main() -> int:
    FIGDIR.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(11.6, 6.2))
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")

    # ------------------------------------------------ row 1  (y 0.735-0.985)
    r1y, r1h = 0.735, 0.250
    box(ax, 0.010, r1y, 0.222, r1h, "RAW DATA  (given)",
        ["NYC TLC yellow taxi, March 2016",
         "12,210,952 trips  \u00b7  1.9 GB",
         "19 columns, 9 used",
         "raw lat/lon (no zone IDs)"], RAW)

    box(ax, 0.268, r1y, 0.213, r1h, "CLEAN + SNAP  (built)",
        ["7 sanity / geography filters",
         "10,300,738 trips kept (84.36%)",
         "loss is geographic 10.75%,",
         "quality only 0.21%"], MID)

    box(ax, 0.517, r1y, 0.213, r1h, "GRAPH  (built)",
        ["0.01\u00b0 grid = 1.11 km",
         "87 nodes, 99.98% trip coverage",
         "distance matrix 87\u00d787 (km)",
         "circuity 1.320 \u2713 matches NYC"], DER)

    box(ax, 0.766, r1y, 0.224, r1h, "DEMAND  (built)",
        ["tensor 87\u00d787\u00d7744 (hourly)",
         "reconciles to trip count exactly",
         "25.4% of cells non-zero",
         "feeds forecaster + placement"], DER)

    arrow(ax, (0.232, r1y + r1h / 2), (0.268, r1y + r1h / 2))
    arrow(ax, (0.481, r1y + r1h / 2), (0.517, r1y + r1h / 2))
    arrow(ax, (0.730, r1y + r1h / 2), (0.766, r1y + r1h / 2))

    # ------------------------------------------------ row 2  (y 0.400-0.640)
    r2y, r2h = 0.400, 0.240
    box(ax, 0.028, r2y, 0.290, r2h,
        "TRAVEL-TIME TENSOR  (built)   \u2192 Gap 1a",
        ["87\u00d787\u00d748  (2 daytypes \u00d7 24 hours)",
         "\u03c4(o,d,p) plus period mean \u03c4\u0304(o,d)",
         "congestion  c = \u03c4/\u03c4\u0304,  clipped to [0.5, 3]",
         "peak/off-peak 2.11\u00d7 median, 4.35\u00d7 max"], DER, 8.3, 7.0)

    box(ax, 0.355, r2y, 0.290, r2h,
        "DRIVER FLEET  (built)   \u2192 Gap 1b + 2",
        ["TLC feed has no driver identifier",
         "200 drivers on contiguous shifts",
         "76 full-time @ 46.4 h/week",
         "124 part-time @ 14.0 h/week  (3.32\u00d7)"], SIM, 8.3, 7.0)

    box(ax, 0.682, r2y, 0.290, r2h,
        "FORECASTER  (built)   \u2192 no leakage",
        ["MLP, shared trunk, two heads",
         "predicts demand and congestion",
         "trained on pre-test week only",
         "MSE 6.46 vs 8.86 persistence"], SIM, 8.3, 7.0)

    arrow(ax, (0.600, r1y), (0.230, r2y + r2h), rad=-0.12)
    arrow(ax, (0.860, r1y), (0.540, r2y + r2h), rad=-0.10)
    arrow(ax, (0.900, r1y), (0.840, r2y + r2h), rad=-0.05)

    # ------------------------------------------------ row 3  (y 0.085-0.315)
    r3y, r3h = 0.085, 0.230
    box(ax, 0.105, r3y, 0.385, r3h, "ALLOCATOR   (MOMAQL + our objective)",
        ["state:  node \u00d7 time profile \u00d7 fairness deficit",
         "score = utility \u2212 \u03c9\u03c1 [\u03bbw\u00b7Var_within(\u03c1) + \u03bbb\u00b7Var_between(\u03c1)] "
         "\u2212 \u03c9\u03bd\u00b7\u03bb\u03bd\u00b7Var(\u03bd)",
         "exact incremental variance marginals (error ~7\u00d710\u207b\u00b9\u2075)",
         "occupancy model bounds how many rides overlap"], MID, 8.5, 7.0)

    box(ax, 0.540, r3y, 0.355, r3h, "EVALUATION   (7 days, 200 drivers)",
        ["6 methods, 4 ablations, 3 seeds, 20 weight configs",
         "efficiency:  total utility, service rate",
         "fairness:  Var(\u03c1) split within / between, Var(\u03bd)",
         "every reported number read from a result CSV"], OUT, 8.5, 7.0)

    arrow(ax, (0.170, r2y), (0.250, r3y + r3h))
    arrow(ax, (0.480, r2y), (0.390, r3y + r3h))
    arrow(ax, (0.810, r2y), (0.700, r3y + r3h))
    arrow(ax, (0.490, r3y + r3h / 2), (0.540, r3y + r3h / 2))

    ax.text(0.5, 0.030,
            "Boxes marked (built) are work done here. The raw feed records trips only \u2014 it has no driver, no hours and no "
            "congestion \u2014 so those had to be constructed before any of the three gaps could even be measured.",
            ha="center", va="center", fontsize=7.4, color="#444444",
            style="italic")

    fig.tight_layout(pad=0.3)
    out = FIGDIR / "fig_pipeline.png"
    fig.savefig(out, dpi=170, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"wrote {out}  ({out.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
