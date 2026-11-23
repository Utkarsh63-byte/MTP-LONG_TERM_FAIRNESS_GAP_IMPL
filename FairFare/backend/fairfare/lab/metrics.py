"""Rider and driver metrics for one lab run."""
from __future__ import annotations

import math

import numpy as np


def _f(x):
    x = float(x)
    return x if math.isfinite(x) else None


def zone_service(res, sc, min_requests: int = 10):
    """(zones, requests, served) per pickup zone, servable requests only."""
    lab = res.meta["lab"]
    o = np.asarray(sc.requests.o, np.int64)
    sv = lab["servable"]
    got = lab["asg_slot"] >= 0
    K = int(sc.n_nodes)
    req = np.bincount(o[sv], minlength=K)
    srv = np.bincount(o[sv & got], minlength=K)
    zones = np.flatnonzero(req >= min_requests)
    return zones, req, srv


def row(res, sc, cfg, *, low_zones=None) -> dict:
    """Every metric of one run. `low_zones`: the quietest quarter of zones (by
    training-week demand) for the outer-zone comparison."""
    from ltf.metrics import compute

    m = compute(res, sc.drivers, cfg)
    lab = res.meta["lab"]
    sv = lab["servable"]
    got = lab["asg_slot"] >= 0
    n_sv = max(int(sv.sum()), 1)
    served = int((sv & got).sum())
    lost = sv & ~got
    wait = ((lab["asg_slot"] - sc.requests.slot) * sc.timeline.slot_minutes
            + np.nan_to_num(lab["pick_min"]))[sv & got]
    zones, req, srv = zone_service(res, sc)
    rates = srv[zones] / np.maximum(req[zones], 1)
    w = req[zones] / max(req[zones].sum(), 1)
    zmean = float((w * rates).sum()) if len(zones) else float("nan")
    zstd = float(np.sqrt((w * (rates - zmean) ** 2).sum())) if len(zones) else float("nan")
    low = high = None
    if low_zones is not None and len(zones):
        lz = np.intersect1d(zones, low_zones)
        hz = np.setdiff1d(zones, low_zones)
        if len(lz) and req[lz].sum():
            low = float(srv[lz].sum() / req[lz].sum())
        if len(hz) and req[hz].sum():
            high = float(srv[hz].sum() / req[hz].sum())
    sh = sc.timeline.slot_hours
    pick_km = float(np.nansum(lab["pick_km"]))
    total = float(m.total_utility)
    refused = lab.get("refused", np.zeros_like(sv))
    return {
        "served_pct": 100.0 * served / n_sv,
        "lost_no_reach_pct": 100.0 * float((lost & ~lab["reach"]).sum()) / n_sv,
        "lost_declined_pct": 100.0 * float((lost & lab["reach"]).sum()) / n_sv,
        # refused: left waiting in some round although a driver the dispatcher could
        # have given it stayed free that round (the rule chose not to match them)
        "refused_pct": 100.0 * float((sv & refused).sum()) / n_sv,
        "lost_refused_pct": 100.0 * float((lost & refused).sum()) / n_sv,
        # a driver was in reach, but every such driver went to another rider
        # (or the dispatcher's travel tables ruled the pickup out)
        "lost_competition_pct": 100.0 * float((lost & lab["reach"] & ~refused).sum()) / n_sv,
        "wait_min": _f(np.mean(wait)) if len(wait) else None,
        "wait_p90": _f(np.percentile(wait, 90)) if len(wait) else None,
        "pickup_min": _f(np.nanmean(lab["pick_min"][sv & got])) if served else None,
        "pickup_p90": _f(np.nanpercentile(lab["pick_min"][sv & got], 90)) if served else None,
        "zone_service_sd": _f(zstd),
        "zone_service_min10": _f(np.percentile(rates, 10)) if len(zones) else None,
        "quiet_zone_service": _f(low) if low is not None else None,
        "busy_zone_service": _f(high) if high is not None else None,
        "total_value": total, "net_value": total - lab["repo_cost"],
        "rate_ratio": _f(m.rate_group_ratio), "rate_between": _f(m.rate_var_between),
        "rate_var": _f(m.rate_var), "gini_rate": _f(m.gini_rate), "util_var": _f(m.util_var),
        "util_adj_var": _f(m.util_adj_var), "idle_drivers": int(m.n_idle_drivers),
        "idle_h_per_driver": float(lab["idle_slots"].sum() * sh / sc.drivers.n),
        "busy_share": float(res.busy_slots.sum() / max(res.online_slots.sum(), 1)),
        "empty_km": pick_km + lab["repo_km"], "repo_km": lab["repo_km"],
        "repo_cost": lab["repo_cost"], "moves": int(lab["moves"]), "served": served,
        "servable": int(sv.sum()), "drivers": int(sc.drivers.n),
    }
