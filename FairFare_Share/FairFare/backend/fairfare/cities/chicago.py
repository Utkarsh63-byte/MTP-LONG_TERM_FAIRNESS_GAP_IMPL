"""Chicago bundle: real City of Chicago taxi trips (March 2019) on the 77
community areas, with real driver schedules inferred from Taxi ID.

Spec: docs/specs/chicago.md. Pipeline:

1. download one CSV per day from the city's open-data portal (slow, so days
   run in parallel, retry with backoff and resume from what is on disk);
2. filter, jitter the 15-minute-rounded start times, map areas to nodes;
3. infer every taxi's shifts from its own trips, sample 200 taxis that
   drove in both the training and the test week, keeping the group mix;
4. hand the standard trip log, zones, places and fleet to `build_bundle`,
   which runs the research table builders and validates the result.

Every step after the download is a pure function of the downloaded data.
Command line: ``python -m fairfare.cities build chicago`` (download + build)
or ``python -m fairfare.cities.chicago download|build``.
"""
from __future__ import annotations

import json
import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

from .. import paths
from ..bundle import SLOT_MINUTES, WEEK_SLOTS, Fleet, build_bundle, schedule_row
from ..sim import people
from . import nearest_node, unique_names

LOG = logging.getLogger("fairfare.chicago")

CITY = "chicago"

# ---------------------------------------------------------------- portal
PORTAL = "https://data.cityofchicago.org"
DATASET = "h4cq-z3dy"                 # "Taxi Trips - 2019"
FALLBACK_DATASET = "wrvz-psew"        # "Taxi Trips (2013-2023)", same columns
AREAS_DATASET = "igwz-8jzy"           # "Boundaries - Community Areas (current)"
DATASET_TITLES = {DATASET: "Taxi Trips 2019", FALLBACK_DATASET: "Taxi Trips (2013-2023)"}
COLUMNS = ["taxi_id", "trip_start_timestamp", "trip_end_timestamp", "trip_seconds",
           "trip_miles", "pickup_community_area", "dropoff_community_area", "fare", "tips"]
NUMERIC = ["trip_seconds", "trip_miles", "pickup_community_area",
           "dropoff_community_area", "fare", "tips"]
PAGE_LIMIT = 200_000
TIMEOUT_S = 900.0
RETRIES = 3
BACKOFF_S = 30.0
WORKERS = 4
AREAS_FILE = "community_areas.geojson"
MANIFEST_FILE = "download.json"

# ---------------------------------------------------------------- calendar
DATA_START, DATA_END = "2019-03-01", "2019-04-01"          # end exclusive
TRAIN_WEEK = ["2019-03-18", "2019-03-25"]                  # Monday to Monday
TEST_WEEK = ["2019-03-25", "2019-04-01"]
MONTH_DAYS = [d.strftime("%Y-%m-%d")
              for d in pd.date_range(DATA_START, pd.Timestamp(DATA_END) - pd.Timedelta(days=1))]
SEED = 20190325

# ---------------------------------------------------------------- processing
N_AREAS = 77
OHARE_AREA = 76                        # community area 76 is the airport
MIN_SECONDS, MAX_SECONDS = 60, 7200
MIN_MILES, MAX_MILES = 0.1, 40.0
MIN_MPH, MAX_MPH = 1.0, 60.0
MIN_FARE, MAX_FARE = 2.5, 300.0
KM_PER_MILE = 1.60934
JITTER_MIN = 7.5                       # source times are rounded to 15 minutes
JITTER_KEYS = ["taxi_id", "trip_start_timestamp", "trip_seconds", "trip_miles"]

SHIFT_GAP_H = 3.0                      # a longer pause starts a new shift
SHIFT_LEAD_MIN = 10.0                  # a shift starts this long before its first pickup
SHIFT_CAP_H = 14.0                     # longer shifts are split at their longest pause
MIN_ACTIVE_H = 2.0                     # "active in a week"
FULL_TIME_H, PART_TIME_H = 40.0, 20.0
N_DRIVERS = 200

SIMPLIFY_TOL = 0.0005                  # degrees, Douglas-Peucker
ZONES_MAX_BYTES = 600_000

# ---------------------------------------------------------------- display and tariff
# Set by the spec, not measured: the map's opening zoom, the official 2019
# Chicago taxi meter rates and the pickup radius the dispatcher may use.
ZOOM = 10.6
# drivers keep 75% of the fare (a typical ride-app commission of 25%)
TARIFF = {"base": 3.25, "per_km": 1.40, "per_min": 0.33, "min_fare": 5.0, "driver_share": 0.75}
CONFIG_OVERRIDES = {"utility.max_pickup_km": 8.0}
FLEET_SOURCE = "real taxi schedules inferred from Taxi ID (Chicago Taxi Trips 2019)"

PLACES = [
    ("Willis Tower", 41.8789, -87.6359, "business"),
    ("Navy Pier", 41.8917, -87.6086, "landmark"),
    ("O'Hare Airport", 41.9742, -87.9073, "airport"),
    ("Midway Airport", 41.7868, -87.7522, "airport"),
    ("Millennium Park", 41.8827, -87.6233, "park"),
    ("Wrigley Field", 41.9484, -87.6553, "stadium"),
    ("United Center", 41.8807, -87.6742, "stadium"),
    ("University of Chicago", 41.7886, -87.5987, "university"),
    ("Lincoln Park Zoo", 41.9211, -87.6340, "park"),
    ("Union Station", 41.8786, -87.6403, "station"),
    ("Water Tower Place", 41.8975, -87.6244, "shopping"),
    ("Soldier Field", 41.8623, -87.6167, "stadium"),
    ("Chinatown", 41.8520, -87.6320, "landmark"),
    ("Wicker Park", 41.9088, -87.6796, "shopping"),
    ("Northwestern Memorial Hospital", 41.8955, -87.6206, "hospital"),
    ("Museum of Science and Industry", 41.7906, -87.5831, "landmark"),
]

_H = pd.Timedelta(hours=1)
_NS_PER_MIN = 60_000_000_000


# ==========================================================================
# download
# ==========================================================================
def trips_url(dataset: str = DATASET) -> str:
    return f"{PORTAL}/resource/{dataset}.csv"


def areas_url() -> str:
    return f"{PORTAL}/resource/{AREAS_DATASET}.geojson"


def window_query(start: str, end: str, limit: int = PAGE_LIMIT, offset: int = 0) -> dict:
    """Socrata query for trips starting in [start, end) with both areas known."""
    where = (f"trip_start_timestamp >= '{start}' AND trip_start_timestamp < '{end}' "
             "AND pickup_community_area IS NOT NULL AND dropoff_community_area IS NOT NULL")
    # `:id` breaks ties between equal (15-minute-rounded) start times, so
    # paging with $offset can neither repeat nor skip a row.
    return {"$select": ",".join(COLUMNS), "$where": where,
            "$order": "trip_start_timestamp,:id", "$limit": int(limit),
            "$offset": int(offset)}


def day_query(day: str, limit: int = PAGE_LIMIT, offset: int = 0) -> dict:
    d0 = pd.Timestamp(day)
    d1 = d0 + pd.Timedelta(days=1)
    fmt = "%Y-%m-%dT%H:%M:%S"
    return window_query(d0.strftime(fmt), d1.strftime(fmt), limit, offset)


def fetch_text(url: str, params: dict | None = None, timeout: float = TIMEOUT_S) -> str:
    """GET `url` and return the body; raises on HTTP errors and timeouts."""
    import httpx

    t = httpx.Timeout(timeout, connect=60.0)
    with httpx.Client(timeout=t, follow_redirects=True,
                      headers={"User-Agent": "FairFare/0.1 (research demo)"}) as client:
        r = client.get(url, params=params)
        r.raise_for_status()
        return r.text


def _header_columns(line: str) -> list[str]:
    return [c.strip().strip('"') for c in line.split(",")]


def _fetch_day_to(part: Path, day: str, dataset: str, fetch, limit: int) -> tuple[int, int]:
    """Write one day (every page) to `part`; returns (rows, pages)."""
    url = trips_url(dataset)
    rows = pages = offset = 0
    with open(part, "w", encoding="utf-8", newline="") as fh:
        while True:
            text = fetch(url, day_query(day, limit=limit, offset=offset))
            pages += 1
            lines = text.splitlines()
            if not lines or _header_columns(lines[0]) != COLUMNS:
                raise ValueError(f"unexpected response for {day}: {text[:200]!r}")
            body = [ln for ln in lines[1:] if ln.strip()]
            if pages == 1:
                fh.write(lines[0] + "\n")
            if body:
                fh.write("\n".join(body) + "\n")
            rows += len(body)
            if len(body) < limit:
                return rows, pages
            offset += limit


def _download_day(day, raw_dir: Path, fetch, limit, datasets, retries, backoff_s,
                  sleep) -> dict:
    out = raw_dir / f"{day}.csv"
    part = raw_dir / f"{day}.csv.part"
    t0 = time.monotonic()
    tries, error = 0, ""
    for dataset in datasets:
        for attempt in range(retries + 1):
            tries += 1
            try:
                rows, pages = _fetch_day_to(part, day, dataset, fetch, limit)
                part.replace(out)
                return {"status": "downloaded", "rows": rows, "pages": pages,
                        "dataset": dataset, "attempts": tries,
                        "seconds": round(time.monotonic() - t0, 1),
                        "finished": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S")}
            except Exception as exc:          # network, HTTP or format problem
                error = f"{type(exc).__name__}: {exc}"[:300]
                part.unlink(missing_ok=True)
                LOG.warning("%s from %s, attempt %d failed: %s", day, dataset,
                            attempt + 1, error)
                if attempt < retries:
                    sleep(backoff_s * 2 ** attempt)
    return {"status": "failed", "error": error, "attempts": tries,
            "seconds": round(time.monotonic() - t0, 1)}


def _update_manifest(raw_dir: Path, result: dict) -> None:
    f = raw_dir / MANIFEST_FILE
    man = json.loads(f.read_text()) if f.exists() else {}
    days = man.setdefault("days", {})
    for day, info in result["days"].items():
        if info.get("status") == "downloaded" or day not in days:
            days[day] = info
    man.setdefault("runs", []).append({
        "finished": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
        "seconds": result["seconds"],
        "downloaded": sorted(d for d, i in result["days"].items()
                             if i.get("status") == "downloaded"),
        "failed": result["failed"]})
    man["download_seconds_total"] = round(sum(r["seconds"] for r in man["runs"]), 1)
    f.write_text(json.dumps(man, indent=1, sort_keys=True))


def download_trips(raw_dir=None, days=None, workers: int = WORKERS, retries: int = RETRIES,
                   fetch=None, sleep=time.sleep, backoff_s: float = BACKOFF_S,
                   limit: int = PAGE_LIMIT,
                   datasets=(DATASET, FALLBACK_DATASET)) -> dict:
    """Download every day not yet on disk, `workers` days at a time.

    Each day goes to ``<day>.csv.part`` first and is renamed when complete, so
    an interrupted run resumes cleanly. A day that keeps failing on the main
    dataset is tried on the combined 2013-2023 dataset.
    """
    raw_dir = Path(raw_dir) if raw_dir is not None else paths.raw_dir(CITY)
    raw_dir.mkdir(parents=True, exist_ok=True)
    days = list(days) if days is not None else list(MONTH_DAYS)
    fetch = fetch or fetch_text
    t0 = time.monotonic()
    result: dict = {"days": {}, "failed": []}
    todo = []
    for day in days:
        if (raw_dir / f"{day}.csv").exists():
            result["days"][day] = {"status": "on disk"}
        else:
            todo.append(day)
    LOG.info("trips: %d days on disk, %d to download", len(days) - len(todo), len(todo))
    if todo:
        with ThreadPoolExecutor(max_workers=max(1, int(workers))) as ex:
            futures = {ex.submit(_download_day, day, raw_dir, fetch, limit, datasets,
                                 retries, backoff_s, sleep): day for day in todo}
            for fut in as_completed(futures):
                day = futures[fut]
                info = fut.result()
                result["days"][day] = info
                if info["status"] == "failed":
                    result["failed"].append(day)
                    LOG.warning("%s failed: %s", day, info["error"])
                else:
                    LOG.info("%s: %d rows, %d page(s), %.0f s (%d/%d done, %.0f s so far)",
                             day, info["rows"], info["pages"], info["seconds"],
                             sum(1 for i in result["days"].values()
                                 if i["status"] != "failed") - (len(days) - len(todo)),
                             len(todo), time.monotonic() - t0)
    result["failed"].sort()
    result["seconds"] = round(time.monotonic() - t0, 1)
    _update_manifest(raw_dir, result)
    return result


def download_areas(raw_dir=None, fetch=None, retries: int = RETRIES, sleep=time.sleep,
                   backoff_s: float = BACKOFF_S) -> Path:
    """Community-area boundaries (GeoJSON), saved once."""
    raw_dir = Path(raw_dir) if raw_dir is not None else paths.raw_dir(CITY)
    raw_dir.mkdir(parents=True, exist_ok=True)
    out = raw_dir / AREAS_FILE
    if out.exists():
        return out
    fetch = fetch or fetch_text
    error = ""
    for attempt in range(retries + 1):
        try:
            text = fetch(areas_url(), {"$limit": 1000})
            gj = json.loads(text)
            n = len(gj.get("features", []))
            if n != N_AREAS:
                raise ValueError(f"expected {N_AREAS} community areas, got {n}")
            part = out.with_suffix(".geojson.part")
            part.write_text(text)
            part.replace(out)
            return out
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"[:300]
            LOG.warning("community areas, attempt %d failed: %s", attempt + 1, error)
            if attempt < retries:
                sleep(backoff_s * 2 ** attempt)
    raise RuntimeError(f"could not download the community areas: {error}")


def load_raw_trips(raw_dir=None, days=None) -> pd.DataFrame:
    """All downloaded day files as one typed frame (taxi_id as a sorted category)."""
    from pandas.api.types import union_categoricals

    raw_dir = Path(raw_dir) if raw_dir is not None else paths.raw_dir(CITY)
    days = list(days) if days is not None else list(MONTH_DAYS)
    files = [raw_dir / f"{d}.csv" for d in days if (raw_dir / f"{d}.csv").exists()]
    if not files:
        raise FileNotFoundError(f"no Chicago trip files in {raw_dir}")
    frames = [pd.read_csv(f, usecols=COLUMNS, dtype={"taxi_id": "category"}) for f in files]
    taxi = union_categoricals([f["taxi_id"] for f in frames], sort_categories=True)
    out = pd.concat([f.drop(columns="taxi_id") for f in frames], ignore_index=True)
    out.insert(0, "taxi_id", pd.Series(taxi, index=out.index))
    for c in ("trip_start_timestamp", "trip_end_timestamp"):
        out[c] = pd.to_datetime(out[c], format="ISO8601").astype("datetime64[ns]")
    for c in NUMERIC:
        out[c] = pd.to_numeric(out[c], errors="coerce").astype(float)
    return out[COLUMNS]


def _sources(raw_dir: Path) -> dict:
    """Which dataset served how many days, and the recorded download time."""
    f = raw_dir / MANIFEST_FILE
    if not f.exists():
        return {"datasets": {DATASET: len(MONTH_DAYS)}, "download_seconds": None}
    man = json.loads(f.read_text())
    counts: dict[str, int] = {}
    for day in MONTH_DAYS:
        ds = man.get("days", {}).get(day, {}).get("dataset", DATASET)
        counts[ds] = counts.get(ds, 0) + 1
    return {"datasets": counts, "download_seconds": man.get("download_seconds_total")}


# ==========================================================================
# trips
# ==========================================================================
def filter_trips(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Sanity filters (spec step 1); returns kept rows and rows left after each step.

    Adds the standard columns: ``o``/``d`` (area - 1), ``km``, ``dur_min`` and
    ``fare`` (= metered fare + tip; a missing tip counts as 0).
    """
    steps = {"raw": int(len(raw))}
    pa = pd.to_numeric(raw["pickup_community_area"], errors="coerce")
    da = pd.to_numeric(raw["dropoff_community_area"], errors="coerce")
    sec = pd.to_numeric(raw["trip_seconds"], errors="coerce").astype(float)
    mi = pd.to_numeric(raw["trip_miles"], errors="coerce").astype(float)
    fare = pd.to_numeric(raw["fare"], errors="coerce").astype(float)
    tips = pd.to_numeric(raw["tips"], errors="coerce").astype(float).fillna(0.0)

    ok = pa.between(1, N_AREAS) & da.between(1, N_AREAS) & (pa % 1 == 0) & (da % 1 == 0)
    steps["areas"] = int(ok.sum())
    ok &= sec.between(MIN_SECONDS, MAX_SECONDS)
    steps["duration"] = int(ok.sum())
    ok &= mi.between(MIN_MILES, MAX_MILES)
    steps["distance"] = int(ok.sum())
    mph = mi / (sec.where(sec > 0) / 3600.0)
    ok &= mph.between(MIN_MPH, MAX_MPH)
    steps["speed"] = int(ok.sum())
    ok &= fare.between(MIN_FARE, MAX_FARE)
    steps["fare"] = int(ok.sum())

    m = ok.to_numpy()
    out = raw.loc[m].reset_index(drop=True)
    out["o"] = (pa[m].to_numpy() - 1).astype(np.int16)
    out["d"] = (da[m].to_numpy() - 1).astype(np.int16)
    out["km"] = mi[m].to_numpy() * KM_PER_MILE
    out["dur_min"] = sec[m].to_numpy() / 60.0
    out["fare"] = fare[m].to_numpy() + tips[m].to_numpy()
    return out, steps


def jitter_minutes(df: pd.DataFrame, seed: int = SEED) -> np.ndarray:
    """A fixed pseudo-random offset in [-7.5, +7.5) minutes for every trip.

    The offset is a hash of the trip itself (taxi, start, seconds, miles) so
    it does not depend on row order or on which other trips were loaded.
    """
    ts = pd.to_datetime(df["trip_start_timestamp"]).astype("datetime64[ns]")
    keys = pd.DataFrame({
        # a categorical hashes like its text values, so no string copy is needed
        "taxi": df["taxi_id"].array,
        "ts": ts.to_numpy().astype(np.int64),
        "sec": pd.to_numeric(df["trip_seconds"], errors="coerce").to_numpy(float),
        "mi": pd.to_numeric(df["trip_miles"], errors="coerce").to_numpy(float)})
    key = f"{int(seed) % 10 ** 16:016d}"
    h = pd.util.hash_pandas_object(keys, index=False, hash_key=key).to_numpy(np.uint64)
    u = (h >> np.uint64(11)).astype(np.float64) / float(2 ** 53)
    return (2.0 * u - 1.0) * JITTER_MIN


def add_pickup_times(df: pd.DataFrame, seed: int = SEED) -> pd.DataFrame:
    """``pickup_ts`` = start + jitter (whole seconds); ``end_ts`` = pickup + duration."""
    j = jitter_minutes(df, seed)
    start = pd.to_datetime(df["trip_start_timestamp"]).astype("datetime64[ns]").to_numpy()
    offset = np.round(j * 60.0).astype(np.int64).astype("timedelta64[s]")
    secs = pd.to_numeric(df["trip_seconds"]).to_numpy(float)
    out = df.copy()
    pickup = (start + offset).astype("datetime64[ns]")
    out["pickup_ts"] = pickup
    out["end_ts"] = pickup + np.round(secs * 1e9).astype(np.int64).astype("timedelta64[ns]")
    return out


# ==========================================================================
# shifts and fleet
# ==========================================================================
def _split_points(s, e, a: int, b: int, lead: int, cap: int) -> list[int]:
    """Cut indices that split trips [a, b) into pieces no longer than `cap`.

    Each cut goes at the longest pause (gap from the latest drop-off so far to
    the next pickup); equal pauses go to the one nearest the middle.
    """
    cuts, stack = [], [(a, b)]
    while stack:
        lo, hi = stack.pop()
        if hi - lo < 2:
            continue
        run = np.maximum.accumulate(e[lo:hi])
        start, end = s[lo] - lead, run[-1]
        if end - start <= cap:
            continue
        gaps = s[lo + 1:hi] - run[:-1]
        cand = np.flatnonzero(gaps == gaps.max())
        if len(cand) > 1:
            mid = (float(start) + float(end)) / 2.0
            at = (run[cand].astype(float) + s[lo + 1 + cand].astype(float)) / 2.0
            c = int(cand[np.argmin(np.abs(at - mid))])
        else:
            c = int(cand[0])
        cut = lo + 1 + c
        cuts.append(cut)
        stack.append((lo, cut))
        stack.append((cut, hi))
    return cuts


SHIFT_COLUMNS = ["taxi_id", "start", "end", "first_node", "n_trips", "split"]


def infer_shifts(trips: pd.DataFrame, gap_h: float = SHIFT_GAP_H,
                 lead_min: float = SHIFT_LEAD_MIN, cap_h: float = SHIFT_CAP_H) -> pd.DataFrame:
    """Shifts per taxi from its trips (spec step 4).

    Trips are sorted by pickup; a pause of more than `gap_h` between the latest
    drop-off so far and the next pickup starts a new shift. A shift runs from
    its first pickup minus `lead_min` to its last drop-off; one longer than
    `cap_h` is split at its longest pause until every piece fits.
    Needs columns ``taxi_id``, ``pickup_ts``, ``end_ts``, ``o``.
    """
    codes, uniques = pd.factorize(trips["taxi_id"], sort=True)
    has = codes >= 0
    codes = codes[has]
    s = trips["pickup_ts"].to_numpy().astype("datetime64[ns]")[has].astype(np.int64)
    e = trips["end_ts"].to_numpy().astype("datetime64[ns]")[has].astype(np.int64)
    o = trips["o"].to_numpy()[has].astype(np.int64)
    if len(s) == 0:
        return pd.DataFrame({c: [] for c in SHIFT_COLUMNS})
    order = np.lexsort((e, s, codes))
    codes, s, e, o = codes[order], s[order], np.maximum(e[order], s[order]), o[order]
    n = len(s)

    new_taxi = np.r_[True, codes[1:] != codes[:-1]]
    run = pd.Series(e).groupby(codes).cummax().to_numpy()
    gap = np.zeros(n, np.int64)
    gap[1:] = s[1:] - run[:-1]
    new_shift = new_taxi | (gap > int(round(gap_h * 60 * _NS_PER_MIN)))
    first = np.flatnonzero(new_shift)
    last = np.r_[first[1:], n]
    lead = int(round(lead_min * _NS_PER_MIN))
    cap = int(round(cap_h * 60 * _NS_PER_MIN))
    too_long = np.flatnonzero(np.maximum.reduceat(e, first) - (s[first] - lead) > cap)

    piece = new_shift.copy()
    for k in too_long:
        piece[_split_points(s, e, int(first[k]), int(last[k]), lead, cap)] = True
    lo = np.flatnonzero(piece)
    was_split = np.zeros(len(first), bool)
    was_split[too_long] = True
    shift_of_trip = np.cumsum(new_shift) - 1
    names = np.asarray(pd.Index(uniques).astype(str))
    return pd.DataFrame({
        "taxi_id": names[codes[lo]],
        "start": (s[lo] - lead).astype("datetime64[ns]"),
        "end": np.maximum.reduceat(e, lo).astype("datetime64[ns]"),
        "first_node": o[lo].astype(np.int16),
        "n_trips": np.diff(np.r_[lo, n]).astype(np.int32),
        "split": was_split[shift_of_trip[lo]]})


def week_hours(starts, ends, week_start) -> list[tuple[float, float]]:
    """Shifts as (start, end) hours from `week_start`, clipped to the week."""
    w0 = pd.Timestamp(week_start)
    a = np.asarray((pd.DatetimeIndex(starts) - w0) / _H, float)
    b = np.asarray((pd.DatetimeIndex(ends) - w0) / _H, float)
    out = []
    for x, y in zip(np.clip(a, 0.0, 168.0), np.clip(b, 0.0, 168.0)):
        if y > x:
            out.append((float(x), float(y)))
    return out


def week_schedules(shifts: pd.DataFrame, week_start, taxis) -> np.ndarray:
    """(len(taxis), 2016) online slots for one week, shifts clipped to the week."""
    w0 = pd.Timestamp(week_start)
    w1 = w0 + pd.Timedelta(days=7)
    rows = np.zeros((len(taxis), WEEK_SLOTS), bool)
    m = ((shifts["end"] > w0) & (shifts["start"] < w1)).to_numpy()
    if not m.any():
        return rows
    sub = shifts.loc[m]
    idx = pd.Index(taxis).get_indexer(sub["taxi_id"].astype(str))
    a = np.clip(np.asarray((sub["start"] - w0) / _H, float), 0.0, 168.0)
    b = np.clip(np.asarray((sub["end"] - w0) / _H, float), 0.0, 168.0)
    order = np.argsort(idx, kind="stable")
    idx, a, b = idx[order], a[order], b[order]
    bounds = np.flatnonzero(np.r_[True, idx[1:] != idx[:-1], True])
    for i0, i1 in zip(bounds[:-1], bounds[1:]):
        if idx[i0] >= 0:
            rows[idx[i0]] = schedule_row(list(zip(a[i0:i1], b[i0:i1])))
    return rows


def group_of_hours(hours) -> np.ndarray:
    """0 full-time (>= 40 h), 1 part-time (<= 20 h), 2 in-between."""
    h = np.asarray(hours, float)
    g = np.full(h.shape, 2, np.int8)
    g[h >= FULL_TIME_H] = 0
    g[h <= PART_TIME_H] = 1
    return g


def archetype_of(start_hours) -> int:
    """0 morning (05-09), 1 day (09-15), 2 evening (15-20), 3 night (else).

    The median is taken on a clock that starts at 05:00, so shifts starting
    at 23:00 and 01:00 average to midnight rather than to noon.
    """
    h = np.asarray(start_hours, float) % 24.0
    med = (float(np.median((h - 5.0) % 24.0)) + 5.0) % 24.0
    if 5.0 <= med < 9.0:
        return 0
    if 9.0 <= med < 15.0:
        return 1
    if 15.0 <= med < 20.0:
        return 2
    return 3


def stratified_sample(groups, n: int, seed: int = SEED) -> np.ndarray:
    """Sorted indices of `n` items whose group mix matches `groups` (largest remainder)."""
    g = np.asarray(groups)
    if n > len(g):
        raise ValueError(f"cannot sample {n} from {len(g)}")
    labels, counts = np.unique(g, return_counts=True)
    num = n * counts
    quota = num // len(g)
    rem = num % len(g)
    extra = n - int(quota.sum())
    order = np.lexsort((labels, -rem))
    quota[order[:extra]] += 1
    r = np.random.default_rng(seed)
    pick = [r.choice(np.flatnonzero(g == lab), size=int(q), replace=False)
            for lab, q in zip(labels, quota) if q > 0]
    return np.sort(np.concatenate(pick)) if pick else np.zeros(0, np.int64)


def _homes_and_archetypes(shifts, taxis, lo, hi):
    m = ((shifts["end"] > lo) & (shifts["start"] < hi)).to_numpy()
    sub = shifts.loc[m]
    idx = pd.Index(taxis).get_indexer(sub["taxi_id"].astype(str))
    st = sub["start"]
    hours = (st.dt.hour + st.dt.minute / 60.0 + st.dt.second / 3600.0).to_numpy(float)
    nodes = sub["first_node"].to_numpy(np.int64)
    home = np.zeros(len(taxis), np.int16)
    arch = np.full(len(taxis), 3, np.int8)
    for i in range(len(taxis)):
        mm = idx == i
        if mm.any():
            home[i] = int(np.bincount(nodes[mm]).argmax())    # ties: lowest node
            arch[i] = archetype_of(hours[mm])
    return home, arch


def build_fleet(shifts: pd.DataFrame, n_drivers: int = N_DRIVERS, seed: int = SEED,
                train_week=TRAIN_WEEK, test_week=TEST_WEEK) -> tuple[Fleet, dict]:
    """Sample `n_drivers` taxis active in both weeks, keeping the group mix.

    Groups come from test-week online hours; homes and archetypes from the
    taxi's shifts in the two weeks.
    """
    taxis = np.array(sorted(pd.unique(shifts["taxi_id"].astype(str))))
    on_test = week_schedules(shifts, test_week[0], taxis)
    on_train = week_schedules(shifts, train_week[0], taxis)
    h_test = on_test.sum(axis=1) * SLOT_MINUTES / 60.0
    h_train = on_train.sum(axis=1) * SLOT_MINUTES / 60.0
    group = group_of_hours(h_test)
    active = h_test >= MIN_ACTIVE_H
    pool = np.flatnonzero(active & (h_train >= MIN_ACTIVE_H))
    if len(pool) < n_drivers:
        raise ValueError(f"only {len(pool)} taxis drove >= {MIN_ACTIVE_H:g} h in both "
                         f"weeks, need {n_drivers}")
    pick = pool[stratified_sample(group[pool], n_drivers, seed)]
    home, arch = _homes_and_archetypes(shifts, taxis[pick], pd.Timestamp(train_week[0]),
                                       pd.Timestamp(test_week[1]))
    online_test = on_test[pick]
    fleet = Fleet(
        group=group[pick].astype(np.int8), home_node=home,
        online_test=online_test, online_train=on_train[pick],
        target_hours=(online_test.sum(axis=1) * SLOT_MINUTES / 60.0).astype(np.float32),
        archetype=arch, names=people.driver_names(CITY, n_drivers),
        source=FLEET_SOURCE,
        notes=(f"Each Taxi ID is one driver. A pause of more than {SHIFT_GAP_H:g} h starts "
               f"a new shift; a shift starts {SHIFT_LEAD_MIN:g} min before its first pickup "
               f"and ends at its last drop-off; shifts over {SHIFT_CAP_H:g} h are split at "
               f"their longest pause. {n_drivers} of the {len(pool)} taxis online at least "
               f"{MIN_ACTIVE_H:g} h in both weeks, sampled by group (seed {seed})."))
    info = {
        "taxis": taxis[pick].tolist(),
        "taxis_seen": int(len(taxis)),
        "taxis_active_test_week": int(active.sum()),
        "taxis_in_both_weeks": int(len(pool)),
        "all_group_counts": np.bincount(group[active], minlength=3).tolist(),
        "pool_group_counts": np.bincount(group[pool], minlength=3).tolist(),
        "fleet_group_counts": np.bincount(group[pick], minlength=3).tolist(),
        "all_hours_median": float(np.median(h_test[active])) if active.any() else 0.0,
        "fleet_hours_median": float(np.median(h_test[pick])),
        "fleet_archetype_counts": np.bincount(arch, minlength=4).tolist(),
    }
    return fleet, info


# ==========================================================================
# zones, nodes, places
# ==========================================================================
_NAME_FIXES = {"OHARE": "O'Hare", "O'HARE": "O'Hare"}


def area_name(raw: str) -> str:
    """Portal names are upper case: "NEAR NORTH SIDE" -> "Near North Side"."""
    s = " ".join(str(raw).split()).upper()
    if s in _NAME_FIXES:
        return _NAME_FIXES[s]
    words = []
    for w in s.split(" "):
        t = w.capitalize()
        if t.startswith("Mc") and len(t) > 2:
            t = "Mc" + t[2:].capitalize()
        words.append(t)
    return " ".join(words)


def _area_number(props: dict) -> int:
    for key in ("area_numbe", "area_num_1", "area_number"):
        v = props.get(key)
        if v not in (None, ""):
            return int(float(v))
    raise KeyError(f"no area number in {sorted(props)}")


def _polygons(geom: dict) -> list:
    if geom["type"] == "Polygon":
        return [geom["coordinates"]]
    if geom["type"] == "MultiPolygon":
        return list(geom["coordinates"])
    raise ValueError(f"unsupported geometry {geom['type']}")


def _ring_area_centroid(ring) -> tuple[float, float, float]:
    """(|area|, x, y) of one ring (planar, in degrees)."""
    a = np.asarray(ring, float)
    if not np.array_equal(a[0], a[-1]):
        a = np.vstack([a, a[:1]])
    x0, y0 = a[:, 0].mean(), a[:, 1].mean()
    x, y = a[:, 0] - x0, a[:, 1] - y0
    cross = x[:-1] * y[1:] - x[1:] * y[:-1]
    area = cross.sum() / 2.0
    if abs(area) < 1e-15:
        return 0.0, float(x0), float(y0)
    cx = ((x[:-1] + x[1:]) * cross).sum() / (6.0 * area) + x0
    cy = ((y[:-1] + y[1:]) * cross).sum() / (6.0 * area) + y0
    return abs(float(area)), float(cx), float(cy)


def _polygon_area_centroid(poly) -> tuple[float, float, float]:
    a0, x0, y0 = _ring_area_centroid(poly[0])
    area, sx, sy = a0, a0 * x0, a0 * y0
    for hole in poly[1:]:
        ah, xh, yh = _ring_area_centroid(hole)
        area, sx, sy = area - ah, sx - ah * xh, sy - ah * yh
    if area <= 0:
        return a0, x0, y0
    return area, sx / area, sy / area


def geometry_centroid(geom: dict) -> tuple[float, float]:
    """(lat, lon) area-weighted centroid; a MultiPolygon uses its largest polygon."""
    area, x, y = max((_polygon_area_centroid(p) for p in _polygons(geom)),
                     key=lambda t: t[0])
    return y, x


def _dp_keep(pts: np.ndarray, tol: float) -> np.ndarray:
    """Douglas-Peucker on an open polyline (distance to the segment)."""
    n = len(pts)
    keep = np.zeros(n, bool)
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        i, j = stack.pop()
        if j - i < 2:
            continue
        a, b = pts[i], pts[j]
        seg = pts[i + 1:j]
        ab = b - a
        l2 = float(ab @ ab)
        t = np.clip(((seg - a) @ ab) / l2, 0.0, 1.0) if l2 > 0 else np.zeros(len(seg))
        d = np.hypot(*(seg - (a + t[:, None] * ab)).T)
        k = int(np.argmax(d))
        if d[k] > tol:
            keep[i + 1 + k] = True
            stack.append((i, i + 1 + k))
            stack.append((i + 1 + k, j))
    return keep


def simplify_ring(ring, tol: float = SIMPLIFY_TOL) -> list:
    """Douglas-Peucker for a closed ring; always closed with at least 4 points.

    Every dropped point lies within `tol` of the simplified outline. A ring
    too small for `tol` is retried with a finer tolerance.
    """
    pts = np.asarray(ring, float)
    body = pts[:-1] if np.array_equal(pts[0], pts[-1]) else pts
    if len(body) < 4:
        return np.vstack([body, body[:1]]).tolist()
    f = int(np.argmax(np.hypot(*(body - body[0]).T)))
    if f == 0:
        return np.vstack([body, body[:1]]).tolist()
    k1 = _dp_keep(body[:f + 1], tol)
    k2 = _dp_keep(np.vstack([body[f:], body[:1]]), tol)
    idx = np.unique(np.r_[np.flatnonzero(k1), f + np.flatnonzero(k2[:-1])])
    if len(idx) < 3:
        if tol > 1e-9:
            return simplify_ring(ring, tol / 4.0)
        return np.vstack([body, body[:1]]).tolist()
    out = body[idx]
    return np.vstack([out, out[:1]]).tolist()


def _extent(ring) -> float:
    a = np.asarray(ring, float)
    return float(max(np.ptp(a[:, 0]), np.ptp(a[:, 1])))


def _rounded(ring, digits: int) -> list:
    return [[round(float(x), digits), round(float(y), digits)] for x, y in ring]


def simplify_geometry(geom: dict, tol: float = SIMPLIFY_TOL, digits: int = 6) -> dict:
    """Simplify every ring; holes and extra polygons smaller than `tol` are dropped."""
    polys = _polygons(geom)
    big = int(np.argmax([_polygon_area_centroid(p)[0] for p in polys]))
    out = []
    for pi, poly in enumerate(polys):
        if pi != big and _extent(poly[0]) < tol:
            continue
        rings = [_rounded(simplify_ring(poly[0], tol), digits)]
        rings += [_rounded(simplify_ring(h, tol), digits) for h in poly[1:]
                  if _extent(h) >= tol]
        out.append(rings)
    if geom["type"] == "Polygon":
        return {"type": "Polygon", "coordinates": out[0]}
    return {"type": "MultiPolygon", "coordinates": out}


def _in_ring(x: float, y: float, ring) -> bool:
    a = np.asarray(ring, float)
    x1, y1, x2, y2 = a[:-1, 0], a[:-1, 1], a[1:, 0], a[1:, 1]
    cross = (y1 > y) != (y2 > y)
    with np.errstate(divide="ignore", invalid="ignore"):
        xi = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
    return bool(np.count_nonzero(cross & (x < xi)) % 2)


def point_in_geometry(lat: float, lon: float, geom: dict) -> bool:
    for poly in _polygons(geom):
        if _in_ring(lon, lat, poly[0]) and not any(_in_ring(lon, lat, h) for h in poly[1:]):
            return True
    return False


def zone_of_point(lat: float, lon: float, zones: dict, node_lat, node_lon) -> int:
    """Node of the zone containing the point, else the nearest zone centroid."""
    for f in zones["features"]:
        if point_in_geometry(lat, lon, f["geometry"]):
            return int(f["properties"]["node_id"])
    return int(nearest_node(lat, lon, node_lat, node_lon))


def nodes_and_zones(areas: dict, trips: pd.DataFrame | None = None, n_areas: int = N_AREAS,
                    tol: float = SIMPLIFY_TOL, max_bytes: int = ZONES_MAX_BYTES,
                    info: dict | None = None) -> tuple[pd.DataFrame, dict, list]:
    """Nodes (node_id = area - 1, centroid, trips), simplified zones and the bbox."""
    feats = sorted(areas["features"], key=lambda f: _area_number(f["properties"]))
    numbers = [_area_number(f["properties"]) for f in feats]
    if numbers != list(range(1, n_areas + 1)):
        raise ValueError(f"expected community areas 1..{n_areas}, got {len(numbers)} "
                         f"({sorted(set(range(1, n_areas + 1)) - set(numbers))[:5]} missing)")
    cents = [geometry_centroid(f["geometry"]) for f in feats]
    lat = np.array([c[0] for c in cents])
    lon = np.array([c[1] for c in cents])
    names = unique_names([area_name(f["properties"].get("community", f"Area {a}"))
                          for f, a in zip(feats, numbers)], lat, lon)
    K = len(feats)
    count = np.zeros(K, np.int64)
    if trips is not None and len(trips):
        count += np.bincount(trips["o"].to_numpy(np.int64), minlength=K)[:K]
        count += np.bincount(trips["d"].to_numpy(np.int64), minlength=K)[:K]
    nodes = pd.DataFrame({"node_id": np.arange(K), "name": names, "lat": lat.round(6),
                          "lon": lon.round(6), "trips": count})

    allpts = np.concatenate([np.asarray(r, float) for f in feats
                             for poly in _polygons(f["geometry"]) for r in poly])
    bbox = [round(float(allpts[:, 0].min()), 5), round(float(allpts[:, 1].min()), 5),
            round(float(allpts[:, 0].max()), 5), round(float(allpts[:, 1].max()), 5)]
    t = float(tol)
    while True:
        zones = {"type": "FeatureCollection", "features": [
            {"type": "Feature",
             "properties": {"node_id": i, "name": names[i], "area_number": numbers[i]},
             "geometry": simplify_geometry(f["geometry"], t)}
            for i, f in enumerate(feats)]}
        size = len(json.dumps(zones))
        if size <= max_bytes or t > 0.01:
            break
        t *= 1.5
    if info is not None:
        info.update({"tolerance_deg": t, "zones_bytes": size,
                     "points_in": int(len(allpts)),
                     "points_out": int(sum(len(r) for f in zones["features"]
                                           for poly in _polygons(f["geometry"])
                                           for r in poly))})
    return nodes, zones, bbox


def make_places(zones: dict, nodes: pd.DataFrame) -> list[dict]:
    lat, lon = nodes.lat.to_numpy(float), nodes.lon.to_numpy(float)
    return [{"name": name, "lat": la, "lon": lo, "kind": kind,
             "node_id": zone_of_point(la, lo, zones, lat, lon)}
            for name, la, lo, kind in PLACES]


# ==========================================================================
# bundle
# ==========================================================================
def _airport_stats(kept: pd.DataFrame, shifts: pd.DataFrame, fleet: Fleet) -> dict:
    """How much O'Hare dominates shift starts compared with its share of pickups."""
    node = OHARE_AREA - 1
    week = ((kept.pickup_ts >= pd.Timestamp(TEST_WEEK[0]))
            & (kept.pickup_ts < pd.Timestamp(TEST_WEEK[1]))).to_numpy()
    pick = float((kept.o.to_numpy()[week] == node).mean()) if week.any() else 0.0
    start = float((shifts.first_node.to_numpy() == node).mean()) if len(shifts) else 0.0
    return {"fleet_homes_ohare": int((np.asarray(fleet.home_node) == node).sum()),
            "ohare_pickup_share_test_week_pct": round(100.0 * pick, 1),
            "ohare_shift_start_share_pct": round(100.0 * start, 1)}


def _meta(nodes, bbox, steps, shifts, finfo, sources, n_drivers, airport) -> dict:
    from ltf.config import Config

    datasets = (sources or {}).get("datasets") or {DATASET: len(MONTH_DAYS)}
    main = max(datasets, key=datasets.get)
    source = f"City of Chicago - {DATASET_TITLES.get(main, main)} ({main})"
    others = [d for d in datasets if d != main]
    if others:
        source += "; some days from " + ", ".join(
            f"{DATASET_TITLES.get(d, d)} ({d})" for d in others)
    w = nodes.trips.to_numpy(float)
    if w.sum() <= 0:
        w = np.ones(len(nodes))
    K = len(nodes)
    load = Config().protocol.target_offered_load
    mix = finfo["pool_group_counts"]
    stats = {"trips_raw": steps["raw"], "trips_after_areas": steps["areas"],
             "trips_after_duration": steps["duration"],
             "trips_after_distance": steps["distance"],
             "trips_after_speed": steps["speed"], "trips_after_fare": steps["fare"],
             "trips_kept": steps["in_month"],
             "taxis_seen": finfo["taxis_seen"],
             "taxis_active_test_week": finfo["taxis_active_test_week"],
             "taxis_in_both_weeks": finfo["taxis_in_both_weeks"],
             "shifts_inferred": int(len(shifts)),
             "shifts_split_over_cap": int(shifts["split"].sum()),
             "taxis_full_time": finfo["all_group_counts"][0],
             "taxis_part_time": finfo["all_group_counts"][1],
             "taxis_in_between": finfo["all_group_counts"][2],
             "fleet_full_time": finfo["fleet_group_counts"][0],
             "fleet_part_time": finfo["fleet_group_counts"][1],
             "fleet_in_between": finfo["fleet_group_counts"][2],
             "taxi_hours_test_week_median": round(finfo["all_hours_median"], 2),
             "fleet_hours_test_week_median": round(finfo["fleet_hours_median"], 2),
             **airport}
    return {
        "id": CITY, "name": "Chicago", "country": "USA", "kind": "real",
        "pipeline": "bundle", "source": source, "source_url": f"{PORTAL}/d/{main}",
        "description": (f"Real City of Chicago taxi trips from March 2019 on the city's {K} "
                        f"community areas. The {n_drivers} drivers are real taxis whose "
                        "weekly schedules come from their own trips."),
        "currency": "$", "currency_code": "USD", "timezone": "America/Chicago",
        "epoch": f"{DATA_START}T00:00:00", "data_start": DATA_START, "data_end": DATA_END,
        "train_week": list(TRAIN_WEEK), "test_week": list(TEST_WEEK),
        "slot_minutes": SLOT_MINUTES, "n_nodes": K,
        "center": [round(float(np.average(nodes.lat, weights=w)), 5),
                   round(float(np.average(nodes.lon, weights=w)), 5)],
        "zoom": ZOOM, "bbox": bbox, "grid_rotation_deg": 0.0, "fare_per_km": None,
        "tariff": dict(TARIFF), "config_overrides": dict(CONFIG_OVERRIDES),
        "fleet": {"n_drivers": n_drivers, "source": FLEET_SOURCE},
        "stats": stats,
        "limitations": [
            "Each Taxi ID is treated as one driver, so the schedules are an estimate: a "
            "taxi shared by two drivers looks like one person working very long hours.",
            f"Shifts are inferred from trips alone: a pause of more than {SHIFT_GAP_H:g} hours "
            f"starts a new shift, a shift starts {SHIFT_LEAD_MIN:g} minutes before its first "
            f"pickup and ends at its last drop-off, and a shift over {SHIFT_CAP_H:g} hours is "
            "split at its longest pause. Time spent waiting before the first fare is not seen.",
            f"The source rounds trip times to 15 minutes for privacy; every pickup time is "
            f"moved by a fixed pseudo-random offset of up to {JITTER_MIN:g} minutes so "
            "requests do not all arrive on the quarter hour.",
            f"Locations are known only to the community area ({K} areas, some several "
            "kilometres across), so short trips inside one area all look the same and "
            "pickup points on the map are random points inside the area.",
            "Only licensed taxis are included. Uber, Lyft and other ride-hail trips, most "
            "of Chicago's rides in 2019, are not in this data.",
            "Trips that start or end outside Chicago's community areas are not included.",
            f"The {n_drivers} drivers are a random sample, kept to the real group mix "
            f"({mix[0]} full-time, {mix[1]} part-time, {mix[2]} in-between), of the "
            f"{finfo['taxis_in_both_weeks']} taxis online at least {MIN_ACTIVE_H:g} hours "
            "in both the training and the test week.",
            f"O'Hare has {airport['ohare_pickup_share_test_week_pct']:g}% of test-week pickups "
            f"but is the first pickup of {airport['ohare_shift_start_share_pct']:g}% of the "
            "inferred shifts: many drivers start at the airport, and a wait of more than "
            f"{SHIFT_GAP_H:g} hours in the airport taxi queue also ends a shift under this "
            f"rule. {airport['fleet_homes_ohare']} of the {n_drivers} drivers start their "
            "shifts there.",
            f"Requests are a thinned sample of the real trips, sized so the {n_drivers} "
            f"drivers face about {100 * load:.0f}% load.",
        ],
    }


def build_from_frames(raw: pd.DataFrame, areas: dict, out_dir, n_drivers: int = N_DRIVERS,
                      seed: int = SEED, sources: dict | None = None) -> Path:
    """Build and validate the bundle from loaded trips and area boundaries."""
    kept, steps = filter_trips(raw)
    kept = add_pickup_times(kept, seed)
    lo, hi = pd.Timestamp(DATA_START), pd.Timestamp(DATA_END)
    kept = kept.loc[((kept.pickup_ts >= lo) & (kept.pickup_ts < hi)).to_numpy()]
    kept = kept.reset_index(drop=True)
    steps["in_month"] = int(len(kept))
    LOG.info("filters: %s", steps)

    zinfo: dict = {}
    nodes, zones, bbox = nodes_and_zones(areas, kept, info=zinfo)
    LOG.info("zones: %s", zinfo)
    shifts = infer_shifts(kept)
    fleet, finfo = build_fleet(shifts, n_drivers=n_drivers, seed=seed)
    LOG.info("fleet: %s", {k: v for k, v in finfo.items() if k != "taxis"})
    places = make_places(zones, nodes)
    meta = _meta(nodes, bbox, steps, shifts, finfo, sources, n_drivers,
                 _airport_stats(kept, shifts, fleet))
    trips = kept[["pickup_ts", "o", "d", "km", "dur_min", "fare"]]
    return build_bundle(meta, nodes, zones, places, trips, fleet, out_dir)


def build_chicago_bundle(out_dir=None, raw_dir=None, download: bool = True,
                         n_drivers: int = N_DRIVERS, workers: int = WORKERS,
                         seed: int = SEED) -> Path:
    """Download what is missing, then build ``data/bundles/chicago``."""
    raw_dir = Path(raw_dir) if raw_dir is not None else paths.raw_dir(CITY)
    out_dir = Path(out_dir) if out_dir is not None else paths.bundle_dir(CITY)
    if download:
        download_areas(raw_dir)
        res = download_trips(raw_dir, workers=workers)
        if res["failed"]:
            raise RuntimeError(f"could not download {res['failed']}; run again to resume")
    missing = [d for d in MONTH_DAYS if not (raw_dir / f"{d}.csv").exists()]
    if missing or not (raw_dir / AREAS_FILE).exists():
        raise FileNotFoundError(f"Chicago raw data incomplete in {raw_dir}: "
                                f"{len(missing)} days missing")
    areas = json.loads((raw_dir / AREAS_FILE).read_text())
    raw = load_raw_trips(raw_dir)
    return build_from_frames(raw, areas, out_dir, n_drivers=n_drivers, seed=seed,
                             sources=_sources(raw_dir))


# ==========================================================================
# command line
# ==========================================================================
def _log_to_stdout() -> None:
    if not LOG.handlers:
        h = logging.StreamHandler(sys.stdout)
        h.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
        LOG.addHandler(h)
    LOG.setLevel(logging.INFO)


def main(argv=None) -> int:
    import argparse

    from .. import quiet_research_logs

    ap = argparse.ArgumentParser(prog="python -m fairfare.cities.chicago")
    ap.add_argument("cmd", choices=["download", "build"])
    ap.add_argument("--workers", type=int, default=WORKERS)
    args = ap.parse_args(argv)
    _log_to_stdout()
    quiet_research_logs()
    if args.cmd == "download":
        download_areas()
        res = download_trips(workers=args.workers)
        print(f"download finished in {res['seconds']:.0f} s; failed: {res['failed'] or 'none'}",
              flush=True)
        return 1 if res["failed"] else 0
    path = build_chicago_bundle(workers=args.workers)
    print(f"built chicago: {path}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
