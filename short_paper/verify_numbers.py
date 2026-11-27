"""Independently re-derive every headline number quoted in the short paper.

This does not import content.py. It recomputes each claim straight from the
result files and compares against the string that actually appears in the
generated DOCX, so a drift between prose and data is caught.

Run:  .venv/bin/python -m short_paper.verify_numbers
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from docx import Document

from ltf.config import OUTPUT

HERE = Path(__file__).resolve().parent


def docx_text() -> str:
    d = Document(HERE / "MTP_Short_Paper.docx")
    parts = [p.text for p in d.paragraphs]
    parts += [c.text for t in d.tables for r in t.rows for c in r.cells]
    return "\n".join(parts)


def main() -> int:
    a = json.loads((OUTPUT / "dataset_audit.json").read_text())
    fc = json.loads((OUTPUT / "forecaster_results.json").read_text())
    t1 = pd.read_csv(OUTPUT / "table1_methods.csv").set_index("method")
    iso = pd.read_csv(OUTPUT / "gap_isolation.csv").set_index("method")
    hz = pd.read_csv(OUTPUT / "fig4_horizon.csv")
    sw = pd.read_csv(OUTPUT / "sweep_joint_grid.csv")
    fl = pd.read_csv(OUTPUT / "phase2_driver_fleet.csv")

    k = t1.loc["Kang et al. (reproduced)"]
    o = t1.loc["Ours (Gap 1+2)"]
    ib = iso.loc["0. Paper baseline"]
    g1a = iso.loc["1. Paper + Gap 1a only"]
    g1b = iso.loc["2. Paper + Gap 1b only"]
    gall = iso.loc["5. Paper + all gaps"]
    hk = hz[hz.method == "Kang et al. (reproduced)"].sort_values("days")
    ho = hz[hz.method == "Ours (Gap 1+2)"].sort_values("days")
    g = fl.groupby("group").agg(n=("driver", "count"), h=("online_hours", "mean"))

    # six-metric dominance count, recomputed
    hi, lo = ["total_utility"], ["rate_var", "rate_var_between", "util_var",
                                 "util_normalised", "n_idle_drivers"]
    ndom = int(sw.apply(lambda r: all(r[c] > k[c] for c in hi)
                        and all(r[c] <= k[c] for c in lo), axis=1).sum())

    checks: list[tuple[str, str]] = [
        # (what it is, string that must appear in the document)
        ("raw rows", f"{a['raw_rows']:,}"),
        ("kept rows", f"{a['kept_rows']:,}"),
        ("kept pct", f"{a['kept_pct']:.2f}"),
        ("n nodes", f"{a['n_nodes']}"),
        ("grid km", f"{a['grid_km']}"),
        ("trip coverage", f"{a['od_trip_coverage_pct']:.2f}"),
        ("wellmeasured pairs", f"{a['od_pairs_wellmeasured']:,}"),
        ("tt ratio median", f"{a['ratio_median']:.2f}"),
        ("tt ratio max", f"{a['ratio_max']:.2f}"),
        ("city speed ratio", f"{a['city_speed_ratio']:.2f}"),
        ("tt L0 cells", f"{a['tt_L0_cells_pct']:.1f}"),
        ("tt L0 trips", f"{a['tt_L0_trip_pct']:.1f}"),
        ("demand total", f"{a['demand_total']:,}"),
        ("forecaster mse", f"{fc['demand_mse_counts']:.2f}"),
        ("baseline mse", f"{fc['baseline_mse_counts']:.2f}"),
        ("congestion mae", f"{fc['congestion_mae']:.4f}"),
        ("n full-time", f"{int(g.loc['full-time','n'])}"),
        ("n part-time", f"{int(g.loc['part-time','n'])}"),
        ("h full-time", f"{g.loc['full-time','h']:.1f}"),
        ("h part-time", f"{g.loc['part-time','h']:.1f}"),
        ("hours separation", f"{g.loc['full-time','h']/g.loc['part-time','h']:.2f}"),

        ("kang utility", f"{k.total_utility:,.0f}"),
        ("ours utility", f"{o.total_utility:,.0f}"),
        ("kang premium", f"{k.rate_group_ratio:.2f}"),
        ("ours premium", f"{o.rate_group_ratio:.2f}"),
        ("kang rate_var", f"{k.rate_var:.3f}"),
        ("ours rate_var", f"{o.rate_var:.3f}"),
        ("kang between", f"{k.rate_var_between:.4f}"),
        ("ours between", f"{o.rate_var_between:.4f}"),
        ("kang total-var", f"{k.fairness_total_var:,.0f}"),
        ("ours total-var", f"{o.fairness_total_var:,.0f}"),
        ("ours min utility", f"{o.min_utility:.2f}"),
        ("rate_var reduction", f"{(1-o.rate_var/k.rate_var)*100:.1f}"),
        ("between reduction", f"{(1-o.rate_var_between/k.rate_var_between)*100:.1f}"),
        ("util_var reduction", f"{(1-o.util_var/k.util_var)*100:.1f}"),
        ("gini reduction", f"{(1-o.gini_rate/k.gini_rate)*100:.1f}"),
        ("utility cost", f"{abs((o.total_utility/k.total_utility-1)*100):.1f}"),

        ("iso baseline utility", f"{ib.total_utility:,.0f}"),
        ("gap1a delta", f"{(g1a.total_utility/ib.total_utility-1)*100:+.1f}"),
        ("gap1b delta", f"{(g1b.total_utility/ib.total_utility-1)*100:+.1f}"),
        ("all-gaps delta", f"{(gall.total_utility/ib.total_utility-1)*100:+.1f}"),
        ("gap1a var worsening", f"{g1a.rate_var/ib.rate_var:.2f}"),
        ("gap1b between cut", f"{(1-g1b.rate_var_between/ib.rate_var_between)*100:.1f}"),

        ("horizon kang day1", f"{hk.rate_var_between.iloc[0]:.4f}"),
        ("horizon kang day7", f"{hk.rate_var_between.iloc[-1]:.4f}"),
        ("horizon ours day7", f"{ho.rate_var_between.iloc[-1]:.4f}"),
        ("horizon growth", f"{hk.rate_var_between.iloc[-1]/hk.rate_var_between.iloc[0]:.1f}"),
        ("horizon day7 gap", f"{hk.rate_var_between.iloc[-1]/ho.rate_var_between.iloc[-1]:,.0f}"),

        ("sweep size", f"{len(sw)}"),
        ("sweep dominating", f"{ndom}"),
        ("sweep best premium", f"{sw.loc[sw.parity_error.idxmin()].rate_group_ratio:.2f}"),
        ("sweep best utility", f"{sw.loc[sw.parity_error.idxmin()].total_utility:,.0f}"),
    ]

    txt = docx_text()
    bad = [(name, want) for name, want in checks if want not in txt]

    for name, want in checks:
        mark = "ok  " if want in txt else "FAIL"
        print(f"  {mark}  {name:24s} expects '{want}'")

    print()
    if bad:
        print(f"{len(bad)} of {len(checks)} numbers not found in the document:")
        for name, want in bad:
            print(f"  - {name}: '{want}'")
        return 1
    print(f"all {len(checks)} headline numbers trace back to a result file")
    return 0


if __name__ == "__main__":
    sys.exit(main())
