"""Synthetic Bengaluru: real neighbourhoods, generated trips, traffic and drivers.

No public trip-level ride-hailing data exists for Indian cities, so this city is
**generated** and labelled as such everywhere (``meta.kind == "synthetic"``, the
description and the limitations). It still goes through the same
``bundle.build_bundle`` path as the real cities: the research builders estimate
the distance and travel-time tables from the generated trips exactly as they
did for New York.

Every modelling choice below is a rough guess from general knowledge of the
city, not a measurement.

Calendar
    Four weeks, Monday 5 February to Sunday 3 March 2024 (no major holiday).
    Training week 19-25 February, test week 26 February - 3 March, so day 4 of
    the test week is Friday 1 March and 18:00 that day is the live-demo moment.

Zones
    48 real neighbourhood centres, each with a type (cbd, transit, nightlife,
    residential, tech, airport, mixed, industrial) and a relative size (how much
    trip activity it has; 1.0 is a typical neighbourhood). Zone polygons are
    Voronoi cells of the centres, computed in a local kilometre frame and
    clipped to the convex hull of the centres grown by 3 km.

Demand (about 20,000 trips a day)
    Trips per hour = daily level x hourly share. The daily level is
    ``trips_per_day`` times a day-of-week factor (Friday busiest, Sunday
    quietest) times a small day-to-day noise; the hourly share has a morning
    and a bigger evening peak on weekdays and a later, flatter shape at
    weekends. Friday and Saturday nights (21:00-01:00) get 30% more trips.
    Origins and destinations follow a gravity model,
    ``P(o -> d) ~ out_o(h) * in_d(h) * exp(-km_od / 7 km)``, where the masses
    are zone size times a multiplier for the zone type and time of day:
    weekday mornings send residential zones to tech parks and the CBD, weekday
    evenings send them back home and out to the nightlife zones, Friday and
    Saturday nights fill and then empty the nightlife zones, and weekends have
    far fewer tech-park trips. Trips inside one zone get half weight (very
    short hops mostly go by auto-rickshaw or on foot). Airport trips are 5% of
    the total, spread over the whole day with an early-morning bump; they use
    the same gravity rule with a 25 km distance scale, because people accept a
    long ride to the airport. The pickup time is uniform within its hour.

Distances
    Road km = great-circle km x circuity + 0.3 km. Circuity is 1.4 times a
    lognormal factor with sigma 0.08, split into a fixed per-route part
    (sigma 0.05, some routes wind more than others) and a per-trip part
    (sigma 0.062). A trip inside one zone is 1.2-4 km.

Speeds
    A weekday hourly profile (about 32 km/h at night, 15 in the morning peak,
    20 at midday, 12 in the evening peak, 22 late in the evening); weekends
    25% faster, capped at the night speed. In the weekday peaks (08-11 and
    17-21) a trip that starts or ends at a traffic hotspot (Silk Board,
    Marathahalli, KR Puram, Hebbal, Bellandur, Electronic City, Whitefield)
    runs at 0.75 of that speed. Airport trips run on the expressway: 40 km/h
    off-peak, 28 km/h in the peaks. Duration = km / speed x a lognormal factor
    (sigma 0.15) + 1 minute.

Fares (Indian app style)
    Rs 50 + Rs 15 per km + Rs 1 per minute, at least Rs 100, rounded to the
    rupee. In the weekday peaks and on Friday and Saturday nights the fare is
    multiplied by a surge of 1.0-1.4 (steps of 0.1). About 3% of riders tip
    Rs 20-50. The stored fare is fare + tip.

Fleet (200 drivers)
    40% full-time (6 days of 9-11 h, starting 07-09 or 09-11), 45% part-time
    (3-5 shifts of 3-4 h on weekday evenings 17-22 and at weekends), 15%
    in-between (4-5 days of 5-7 h starting at dawn 04-06, in the morning,
    at midday, in the evening or at night 20-22, so someone covers the
    early airport runs and the late hours). Schedules sit on a quarter-hour
    grid so weekly hours are exact,
    and the group labels (>= 40 h full-time, <= 20 h part-time) always agree
    with the drawn type. Homes are residential zones, weighted by size. The
    training week is a fresh draw of the same drivers' habits: same type, home
    and start window, new days, start times and shift lengths.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

from .. import paths
from ..bundle import (GROUP_FULL_TIME, GROUP_IN_BETWEEN, GROUP_PART_TIME,
                      SLOT_MINUTES, Fleet, build_bundle, schedule_row)
from ..sim import people
from . import nearest_node

CITY_ID = "bengaluru"
EPOCH = "2024-02-05T00:00:00"
DATA_START, DATA_END = "2024-02-05", "2024-03-04"          # end exclusive
TRAIN_WEEK = ["2024-02-19", "2024-02-26"]
TEST_WEEK = ["2024-02-26", "2024-03-04"]
N_DAYS = 28
TRIPS_PER_DAY = 20_000
N_DRIVERS = 200
SEED = 2024

# --------------------------------------------------------------------------
# geography
# --------------------------------------------------------------------------
ZONE_TYPES = ("cbd", "transit", "nightlife", "residential", "tech", "airport",
              "mixed", "industrial")

# name, lat, lon, type, size (relative trip activity, a rough guess; 1.0 = typical)
ZONES = [
    ("MG Road", 12.9756, 77.6067, "cbd", 1.5),
    ("Majestic", 12.9767, 77.5713, "transit", 1.5),
    ("Koramangala", 12.9352, 77.6245, "nightlife", 1.6),
    ("Indiranagar", 12.9719, 77.6412, "nightlife", 1.4),
    ("HSR Layout", 12.9116, 77.6474, "residential", 1.3),
    ("Whitefield", 12.9698, 77.7500, "tech", 1.4),
    ("Electronic City", 12.8452, 77.6602, "tech", 1.4),
    ("Marathahalli", 12.9569, 77.7011, "tech", 1.2),
    ("Jayanagar", 12.9250, 77.5938, "residential", 1.2),
    ("JP Nagar", 12.9063, 77.5857, "residential", 1.2),
    ("BTM Layout", 12.9166, 77.6101, "residential", 1.2),
    ("Bellandur", 12.9260, 77.6762, "tech", 1.2),
    ("Hebbal", 13.0358, 77.5970, "mixed", 1.0),
    ("Yelahanka", 13.1007, 77.5963, "residential", 0.8),
    ("Kempegowda Airport", 13.1986, 77.7066, "airport", 1.0),
    ("Malleshwaram", 13.0031, 77.5643, "residential", 1.0),
    ("Rajajinagar", 12.9915, 77.5520, "residential", 1.0),
    ("Banashankari", 12.9255, 77.5468, "residential", 1.0),
    ("Basavanagudi", 12.9406, 77.5738, "residential", 0.9),
    ("Yeshwanthpur", 13.0285, 77.5400, "transit", 1.0),
    ("Peenya", 13.0329, 77.5133, "industrial", 0.8),
    ("RT Nagar", 13.0213, 77.5946, "residential", 0.8),
    ("Frazer Town", 12.9970, 77.6140, "residential", 0.8),
    ("Ulsoor", 12.9810, 77.6250, "mixed", 0.9),
    ("Shivajinagar", 12.9857, 77.6057, "cbd", 1.0),
    ("Domlur", 12.9610, 77.6387, "tech", 1.0),
    ("Sarjapur Road", 12.9100, 77.6880, "tech", 1.1),
    ("KR Puram", 13.0075, 77.6959, "transit", 0.9),
    ("Hennur", 13.0350, 77.6400, "residential", 0.8),
    ("Banaswadi", 13.0104, 77.6482, "residential", 0.8),
    ("Jalahalli", 13.0458, 77.5482, "residential", 0.7),
    ("Vijayanagar", 12.9700, 77.5350, "residential", 0.9),
    ("Kengeri", 12.9177, 77.4838, "residential", 0.6),
    ("RR Nagar", 12.9274, 77.5155, "residential", 0.7),
    ("Bannerghatta Road", 12.8890, 77.5970, "residential", 0.9),
    ("Bommanahalli", 12.9081, 77.6235, "residential", 0.8),
    ("Silk Board", 12.9177, 77.6233, "mixed", 0.8),
    ("Mahadevapura", 12.9886, 77.6953, "tech", 1.0),
    ("Brookefield", 12.9655, 77.7185, "tech", 0.9),
    ("ITPL", 12.9850, 77.7360, "tech", 1.1),
    ("Varthur", 12.9400, 77.7470, "residential", 0.6),
    ("Manyata Tech Park", 13.0480, 77.6210, "tech", 1.3),
    ("Sadashivanagar", 13.0068, 77.5813, "residential", 0.7),
    ("Kalyan Nagar", 13.0221, 77.6403, "nightlife", 0.9),
    ("Thanisandra", 13.0560, 77.6330, "residential", 0.7),
    ("Jakkur", 13.0700, 77.6000, "residential", 0.6),
    ("Nagarbhavi", 12.9600, 77.5080, "residential", 0.7),
    ("Begur", 12.8760, 77.6250, "residential", 0.6),
]

# junctions that jam badly in the rush hours
HOTSPOTS = ("Silk Board", "Marathahalli", "KR Puram", "Hebbal", "Bellandur",
            "Electronic City", "Whitefield")

PLACES = [
    ("UB City", 12.9716, 77.5960, "shopping"),
    ("Orion Mall", 13.0110, 77.5550, "shopping"),
    ("Phoenix Marketcity", 12.9975, 77.6965, "shopping"),
    ("IISc", 13.0219, 77.5671, "university"),
    ("Bangalore Palace", 12.9988, 77.5921, "landmark"),
    ("Forum Mall", 12.9346, 77.6113, "shopping"),
    ("Infosys Electronic City", 12.8500, 77.6650, "business"),
    ("Vidhana Soudha", 12.9794, 77.5907, "landmark"),
    ("Lalbagh", 12.9507, 77.5848, "park"),
    ("Cubbon Park", 12.9763, 77.5929, "park"),
    ("KSR Bengaluru City Station", 12.9784, 77.5694, "station"),
    ("Majestic Bus Station", 12.9774, 77.5728, "station"),
    ("Kempegowda International Airport", 13.1986, 77.7066, "airport"),
    ("Manyata Tech Park", 13.0450, 77.6200, "business"),
    ("ITPL", 12.9871, 77.7366, "business"),
    ("M. Chinnaswamy Stadium", 12.9788, 77.5996, "stadium"),
    ("NIMHANS", 12.9430, 77.5960, "hospital"),
    ("Manipal Hospital Old Airport Road", 12.9583, 77.6487, "hospital"),
    ("Christ University", 12.9343, 77.6060, "university"),
    ("Embassy GolfLinks", 12.9550, 77.6410, "business"),
]

BOUNDARY_MARGIN_KM = 3.0
_EARTH_KM = 6371.0088
_KM_PER_DEG_LAT = 110.574
_KM_PER_DEG_LON_EQ = 111.320

# --------------------------------------------------------------------------
# distances
# --------------------------------------------------------------------------
CIRCUITY = 1.4
CIRCUITY_SIGMA = 0.08
CIRCUITY_ROUTE_SIGMA = 0.05                       # fixed per ordered pair
CIRCUITY_TRIP_SIGMA = math.sqrt(CIRCUITY_SIGMA ** 2 - CIRCUITY_ROUTE_SIGMA ** 2)
DETOUR_KM = 0.3
INTRA_KM = (1.2, 4.0)

# --------------------------------------------------------------------------
# traffic
# --------------------------------------------------------------------------
WEEKDAY_SPEED = np.array([30, 32, 33, 33, 32, 30, 26, 20, 16, 15, 16.5, 19,
                          20, 20, 20, 19, 16, 13, 12, 12, 14, 18, 22, 26], float)
WEEKEND_SPEEDUP = 1.25
NIGHT_SPEED_CAP = 33.0
WEEKEND_SPEED = np.minimum(WEEKDAY_SPEED * WEEKEND_SPEEDUP, NIGHT_SPEED_CAP)
PEAK_HOURS = (8, 9, 10, 17, 18, 19, 20)           # weekdays 08-11 and 17-21
HOTSPOT_FACTOR = 0.75
AIRPORT_SPEED, AIRPORT_PEAK_SPEED = 40.0, 28.0
DURATION_SIGMA = 0.15
DURATION_EXTRA_MIN = 1.0

# --------------------------------------------------------------------------
# fares
# --------------------------------------------------------------------------
# drivers keep 80% of the fare (Indian ride apps typically take about 20%)
TARIFF = {"base": 50, "per_km": 15, "per_min": 1, "min_fare": 100, "driver_share": 0.80}
SURGE_STEPS = np.array([1.0, 1.1, 1.2, 1.3, 1.4])
TIP_SHARE = 0.03
TIP_AMOUNTS = np.array([20.0, 30.0, 40.0, 50.0])

# --------------------------------------------------------------------------
# demand
# --------------------------------------------------------------------------
DOW_FACTOR = np.array([0.97, 0.98, 1.00, 1.01, 1.06, 1.02, 0.90])   # Mon .. Sun
DAY_NOISE_SIGMA = 0.03
WEEKDAY_VOLUME = np.array([1.5, 1.0, 0.7, 0.6, 0.7, 1.2, 2.0, 3.6, 5.6, 6.4, 5.2, 4.3,
                           4.1, 4.2, 4.1, 4.4, 5.2, 6.8, 8.0, 8.1, 6.6, 4.9, 3.4, 2.3])
WEEKEND_VOLUME = np.array([2.2, 1.6, 1.1, 0.8, 0.7, 0.8, 1.2, 1.9, 2.8, 3.8, 4.8, 5.5,
                           5.9, 5.9, 5.6, 5.5, 5.8, 6.3, 6.9, 7.2, 6.8, 5.9, 4.8, 3.8])
PARTY_BOOST = 1.3                                  # Friday and Saturday 21:00-01:00
AIRPORT_SHARE = 0.05
AIRPORT_TO = np.array([0.6, 0.5, 0.8, 1.6, 2.2, 2.2, 1.7, 1.3, 1.0, 1.0, 1.0, 1.0,
                       1.0, 1.0, 1.0, 1.1, 1.2, 1.2, 1.2, 1.1, 1.0, 1.0, 0.9, 0.7])
AIRPORT_FROM = np.array([1.1, 0.9, 0.6, 0.5, 0.8, 1.5, 1.9, 1.9, 1.5, 1.2, 1.0, 1.0,
                         1.0, 1.0, 1.0, 1.0, 1.0, 1.1, 1.1, 1.2, 1.2, 1.3, 1.3, 1.2])
BETA_KM, BETA_AIRPORT_KM = 7.0, 25.0
INTRA_ZONE_WEIGHT = 0.5

WEEKDAY_PERIOD = (["night"] * 5 + ["early"] * 2 + ["am_shoulder"] + ["am_peak"] * 3
                  + ["midday"] * 5 + ["pm_shoulder"] + ["pm_peak"] * 4 + ["late"] * 3)
WEEKEND_PERIOD = (["night"] * 6 + ["morning"] * 4 + ["midday"] * 6
                  + ["evening"] * 5 + ["late"] * 3)
_WD = ("night", "early", "am_peak", "midday", "pm_peak", "late")
_WE = ("night", "morning", "midday", "evening", "late")

# (out, in) multipliers per zone type and period; the shoulders (07:00, 16:00)
# are the geometric mean of the periods around them
WEEKDAY_MASS = {
    "residential": {"night": (0.8, 1.3), "early": (1.3, 0.7), "am_peak": (1.6, 0.7),
                    "midday": (0.9, 1.0), "pm_peak": (0.7, 1.6), "late": (0.7, 1.6)},
    "tech": {"night": (0.7, 0.3), "early": (0.5, 0.8), "am_peak": (0.6, 2.0),
             "midday": (1.0, 0.9), "pm_peak": (2.0, 0.6), "late": (1.3, 0.4)},
    "cbd": {"night": (0.8, 0.6), "early": (0.7, 0.9), "am_peak": (0.7, 1.7),
            "midday": (1.3, 1.3), "pm_peak": (1.7, 0.9), "late": (1.2, 0.8)},
    "transit": {"night": (1.5, 0.9), "early": (1.9, 0.9), "am_peak": (1.4, 0.9),
                "midday": (1.1, 1.0), "pm_peak": (0.9, 1.4), "late": (1.0, 1.3)},
    "nightlife": {"night": (1.1, 0.7), "early": (0.8, 0.7), "am_peak": (0.9, 1.1),
                  "midday": (1.1, 1.1), "pm_peak": (0.9, 1.6), "late": (1.5, 1.0)},
    "industrial": {"night": (0.5, 0.5), "early": (0.6, 1.3), "am_peak": (0.5, 1.7),
                   "midday": (0.9, 0.9), "pm_peak": (1.7, 0.5), "late": (0.6, 0.4)},
    "mixed": {p: (1.0, 1.0) for p in _WD},
}
WEEKEND_MASS = {
    "residential": {"night": (0.8, 1.4), "morning": (1.2, 0.8), "midday": (1.1, 0.9),
                    "evening": (0.9, 1.2), "late": (0.7, 1.6)},
    "tech": {"night": (0.35, 0.25), "morning": (0.35, 0.4), "midday": (0.45, 0.45),
             "evening": (0.45, 0.35), "late": (0.35, 0.3)},
    "cbd": {"night": (0.9, 0.6), "morning": (0.8, 1.1), "midday": (1.3, 1.6),
            "evening": (1.6, 1.4), "late": (1.4, 0.8)},
    "transit": {"night": (1.5, 0.9), "morning": (1.4, 1.0), "midday": (1.1, 1.1),
                "evening": (1.0, 1.3), "late": (0.9, 1.4)},
    "nightlife": {"night": (1.4, 0.7), "morning": (0.8, 0.8), "midday": (1.3, 1.5),
                  "evening": (1.2, 1.9), "late": (1.8, 1.4)},
    "industrial": {p: (0.35, 0.35) for p in _WE},
    "mixed": {p: (1.0, 1.0) for p in _WE},
}
# extra multipliers on Friday and Saturday nights: people go out at 21-23,
# and head home from the pubs at 23-01
PARTY_MASS = {"going_out": {"nightlife": (1.5, 2.5)},
              "going_home": {"nightlife": (2.5, 1.5), "residential": (1.0, 1.3)}}

# --------------------------------------------------------------------------
# fleet
# --------------------------------------------------------------------------
FT_SHARE, PT_SHARE = 0.40, 0.45                  # the rest is in-between
FT_WINDOWS = ((7.0, 9.0), (9.0, 11.0))
FT_LATE_START_P = 0.45                           # share starting 09-11
FT_DAYS, FT_LENGTH = 6, (9.0, 11.0)
FT_SUNDAY_OFF_P = 0.4
PT_SHIFTS, PT_LENGTH = (3, 5), (3.0, 4.0)
PT_EVENING, PT_WEEKEND = (17.0, 22.0), (10.0, 22.0)
PT_DAY_WEIGHT = np.array([1, 1, 1, 1, 1, 2, 2], float)   # weekends twice as likely
IB_DAYS, IB_LENGTH = (4, 5), (5.0, 7.0)
# in-between drivers fill the hours the full-timers leave: dawn airport runs,
# middays, evenings and nights
IB_WINDOWS = {"dawn": (4.0, 6.0), "morning": (7.0, 10.0), "midday": (11.0, 14.0),
              "evening": (15.0, 17.0), "night": (20.0, 22.0)}
IB_WINDOW_P = (0.20, 0.15, 0.15, 0.30, 0.20)
STEP_H = 0.25                                    # schedules on a quarter-hour grid
START_JITTER_H = 0.4
FULL_TIME_MIN_H, PART_TIME_MAX_H = 40.0, 20.0


# --------------------------------------------------------------------------
# zones
# --------------------------------------------------------------------------
def zone_table() -> pd.DataFrame:
    """The 48 zones: node_id, name, lat, lon, type, size, hotspot, airport."""
    df = pd.DataFrame(ZONES, columns=["name", "lat", "lon", "type", "size"])
    df.insert(0, "node_id", np.arange(len(df)))
    df["hotspot"] = df.name.isin(HOTSPOTS).to_numpy()
    df["airport"] = (df.type == "airport").to_numpy()
    return df


def _haversine(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dl = np.radians(np.asarray(lon2, float) - np.asarray(lon1, float))
    a = (np.sin((p2 - p1) / 2.0) ** 2
         + np.cos(p1) * np.cos(p2) * np.sin(dl / 2.0) ** 2)
    return 2.0 * _EARTH_KM * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def _clip_convex(subject: np.ndarray, clip: np.ndarray) -> np.ndarray:
    """Sutherland-Hodgman: the part of polygon `subject` inside the convex,
    counter-clockwise polygon `clip`."""
    out = [tuple(p) for p in subject]
    n = len(clip)
    for k in range(n):
        if not out:
            break
        ax, ay = clip[k]
        bx, by = clip[(k + 1) % n]

        def side(p):
            return (bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax)

        inp, out = out, []
        prev = inp[-1]
        s_prev = side(prev)
        for cur in inp:
            s_cur = side(cur)
            if s_cur >= 0:
                if s_prev < 0:
                    t = s_prev / (s_prev - s_cur)
                    out.append((prev[0] + t * (cur[0] - prev[0]),
                                prev[1] + t * (cur[1] - prev[1])))
                out.append(cur)
            elif s_prev >= 0:
                t = s_prev / (s_prev - s_cur)
                out.append((prev[0] + t * (cur[0] - prev[0]),
                            prev[1] + t * (cur[1] - prev[1])))
            prev, s_prev = cur, s_cur
    pts = []
    for p in out:                                  # drop repeated vertices
        if not pts or math.dist(p, pts[-1]) > 1e-9:
            pts.append(p)
    if len(pts) > 1 and math.dist(pts[0], pts[-1]) <= 1e-9:
        pts.pop()
    return np.asarray(pts, float)


def zone_rings(lat, lon, margin_km: float = BOUNDARY_MARGIN_KM) -> list[list[list[float]]]:
    """One closed [lon, lat] ring per centre: its Voronoi cell, clipped.

    Cells are computed in a local kilometre frame so their edges are true
    perpendicular bisectors. Far-away dummy points make every real cell
    bounded; each cell is then clipped (Sutherland-Hodgman) to the outer
    boundary, the convex hull of the centres grown by ``margin_km`` (the hull
    of a disc around every centre, so it is convex). Rings are
    counter-clockwise, as GeoJSON asks for exterior rings.
    """
    from scipy.spatial import ConvexHull, Voronoi

    lat = np.asarray(lat, float)
    lon = np.asarray(lon, float)
    lat0, lon0 = float(lat.mean()), float(lon.mean())
    kx = _KM_PER_DEG_LON_EQ * math.cos(math.radians(lat0))
    ky = _KM_PER_DEG_LAT
    pts = np.c_[(lon - lon0) * kx, (lat - lat0) * ky]

    ang = np.linspace(0.0, 2.0 * math.pi, 48, endpoint=False)
    disc = margin_km * np.c_[np.cos(ang), np.sin(ang)]
    cloud = (pts[:, None, :] + disc[None, :, :]).reshape(-1, 2)
    boundary = cloud[ConvexHull(cloud).vertices]            # counter-clockwise

    far = 20.0 * (float(np.ptp(pts, axis=0).max()) + margin_km)
    dummies = far * np.array([[-1, -1], [1, -1], [1, 1], [-1, 1],
                              [0, -1.5], [1.5, 0], [0, 1.5], [-1.5, 0]], float)
    vor = Voronoi(np.vstack([pts, dummies]))
    rings = []
    for i in range(len(pts)):
        region = vor.regions[vor.point_region[i]]
        if -1 in region or len(region) < 3:
            raise ValueError(f"unbounded Voronoi cell for centre {i}")
        cell = vor.vertices[region]
        order = np.argsort(np.arctan2(cell[:, 1] - pts[i, 1], cell[:, 0] - pts[i, 0]))
        cell = _clip_convex(cell[order], boundary)
        if len(cell) < 3:
            raise ValueError(f"empty zone polygon for centre {i}")
        ring = [[round(lon0 + float(x) / kx, 6), round(lat0 + float(y) / ky, 6)]
                for x, y in cell]
        ring.append(list(ring[0]))
        rings.append(ring)
    return rings


def point_in_ring(lat: float, lon: float, ring) -> bool:
    """Even-odd ray casting for a point against one [lon, lat] ring."""
    a = np.asarray(ring, float)
    if not np.array_equal(a[0], a[-1]):
        a = np.vstack([a, a[:1]])
    x0, y0, x1, y1 = a[:-1, 0], a[:-1, 1], a[1:, 0], a[1:, 1]
    crosses = (y0 > lat) != (y1 > lat)
    with np.errstate(divide="ignore", invalid="ignore"):
        x_at = x0 + (lat - y0) * (x1 - x0) / (y1 - y0)
    return bool(np.count_nonzero(crosses & (lon < x_at)) % 2)


def zone_of(lat: float, lon: float, rings) -> int:
    """Index of the zone whose ring contains the point, or -1 if none does."""
    for i, ring in enumerate(rings):
        if point_in_ring(lat, lon, ring):
            return i
    return -1


def zones_geojson(nodes: pd.DataFrame, rings) -> dict:
    """FeatureCollection with one Polygon per zone (properties node_id, name, ...)."""
    feats = []
    for i, ring in enumerate(rings):
        props = {"node_id": int(i), "name": str(nodes.name.iloc[i])}
        if "type" in nodes:
            props["zone_type"] = str(nodes.type.iloc[i])
        if "hotspot" in nodes:
            props["hotspot"] = bool(nodes.hotspot.iloc[i])
        feats.append({"type": "Feature", "properties": props,
                      "geometry": {"type": "Polygon", "coordinates": [ring]}})
    return {"type": "FeatureCollection", "features": feats}


def build_places(rings, nodes: pd.DataFrame) -> list[dict]:
    """Landmarks with the zone that contains them (nearest centre as a fallback)."""
    out = []
    for name, lat, lon, kind in PLACES:
        node = zone_of(lat, lon, rings)
        if node < 0:
            node = nearest_node(lat, lon, nodes.lat, nodes.lon)
        out.append({"name": name, "lat": lat, "lon": lon, "node_id": int(node),
                    "kind": kind})
    return out


def expected_km(nodes: pd.DataFrame) -> np.ndarray:
    """Typical road km between zone centres (no noise); the diagonal is the
    mean intra-zone trip. Used by the gravity model and the tests."""
    lat = nodes.lat.to_numpy(float)
    lon = nodes.lon.to_numpy(float)
    km = _haversine(lat[:, None], lon[:, None], lat[None, :], lon[None, :]) * CIRCUITY
    km += DETOUR_KM
    np.fill_diagonal(km, float(np.mean(INTRA_KM)))
    return km


# --------------------------------------------------------------------------
# traffic
# --------------------------------------------------------------------------
def is_peak(hour, is_weekend):
    """Weekday rush hours (08-11 and 17-21); weekends have none."""
    return np.isin(np.asarray(hour), PEAK_HOURS) & ~np.asarray(is_weekend, bool)


def is_party(dow: int, hour: int) -> bool:
    """Friday or Saturday night, 21:00-01:00 (dow 0 = Monday)."""
    return (dow in (4, 5) and hour >= 21) or (dow in (5, 6) and hour < 1)


def base_speed_kmh(hour, is_weekend):
    """Citywide speed for an ordinary (non-hotspot, non-airport) trip."""
    h = np.asarray(hour, int)
    return np.where(np.asarray(is_weekend, bool), WEEKEND_SPEED[h], WEEKDAY_SPEED[h])


def trip_speed_kmh(o, d, hour, is_weekend, nodes: pd.DataFrame):
    """Model speed of a trip before noise: hourly profile, airport expressway,
    and the 0.75 rush-hour slowdown at the hotspots."""
    hot = nodes.hotspot.to_numpy(bool)
    air = nodes.airport.to_numpy(bool)
    o = np.asarray(o, int)
    d = np.asarray(d, int)
    peak = is_peak(hour, is_weekend)
    airport = air[o] | air[d]
    v = np.where(airport, np.where(peak, AIRPORT_PEAK_SPEED, AIRPORT_SPEED),
                 base_speed_kmh(hour, is_weekend))
    return np.where(peak & (hot[o] | hot[d]), v * HOTSPOT_FACTOR, v)


# --------------------------------------------------------------------------
# demand
# --------------------------------------------------------------------------
def _period_mult(table: dict, period: str) -> tuple[float, float]:
    if period == "am_shoulder":
        a, b = table["early"], table["am_peak"]
    elif period == "pm_shoulder":
        a, b = table["midday"], table["pm_peak"]
    else:
        return table[period]
    return math.sqrt(a[0] * b[0]), math.sqrt(a[1] * b[1])


def zone_masses(nodes: pd.DataFrame, hour: int, is_weekend: bool,
                party: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Gravity-model (out, in) masses: zone size x type multiplier for the hour.

    The airport has zero city mass; its trips come from the airport block.
    """
    period = (WEEKEND_PERIOD if is_weekend else WEEKDAY_PERIOD)[hour]
    table = WEEKEND_MASS if is_weekend else WEEKDAY_MASS
    phase = "going_out" if hour in (21, 22) else "going_home"     # 23:00-01:00 home
    out = np.zeros(len(nodes))
    inn = np.zeros(len(nodes))
    for i, (kind, size) in enumerate(zip(nodes.type, nodes["size"])):
        if kind == "airport":
            continue
        mo, mi = _period_mult(table[kind], period)
        if party:
            po, pi = PARTY_MASS[phase].get(kind, (1.0, 1.0))
            mo, mi = mo * po, mi * pi
        out[i], inn[i] = size * mo, size * mi
    return out, inn


def _od_tables(nodes, km, air: int, is_weekend: bool, hour: int, party: bool):
    """City OD probabilities (K*K) and airport origin / destination weights."""
    out, inn = zone_masses(nodes, hour, is_weekend, party)
    w = out[:, None] * inn[None, :] * np.exp(-km / BETA_KM)
    w[np.diag_indices_from(w)] *= INTRA_ZONE_WEIGHT
    p_city = (w / w.sum()).ravel()
    to = out * np.exp(-km[:, air] / BETA_AIRPORT_KM)
    frm = inn * np.exp(-km[air, :] / BETA_AIRPORT_KM)
    return p_city, to / to.sum(), frm / frm.sum()


def generate_trips(nodes: pd.DataFrame, start: str = DATA_START, n_days: int = N_DAYS,
                   trips_per_day: float = TRIPS_PER_DAY, seed: int = SEED) -> pd.DataFrame:
    """Generated trip log: pickup_ts, o, d, km, dur_min, fare (+ surge, tip).

    Each calendar day draws from its own random stream (seed, date), so a day
    looks the same whatever window it is generated in. ``surge`` and ``tip``
    are kept for checks and statistics; ``build_bundle`` drops them.
    """
    K = len(nodes)
    lat = nodes.lat.to_numpy(float)
    lon = nodes.lon.to_numpy(float)
    hav = _haversine(lat[:, None], lon[:, None], lat[None, :], lon[None, :])
    km_typ = expected_km(nodes)
    air = int(np.flatnonzero(nodes.airport.to_numpy(bool))[0])
    route = CIRCUITY * np.random.default_rng([seed, 0]).lognormal(
        0.0, CIRCUITY_ROUTE_SIGMA, (K, K))
    share = {False: WEEKDAY_VOLUME / WEEKDAY_VOLUME.sum(),
             True: WEEKEND_VOLUME / WEEKEND_VOLUME.sum()}
    to_share = AIRPORT_TO / AIRPORT_TO.sum()
    from_share = AIRPORT_FROM / AIRPORT_FROM.sum()
    tables: dict = {}

    frames = []
    day0 = pd.Timestamp(start).normalize()
    for k in range(int(n_days)):
        day = day0 + pd.Timedelta(days=k)
        dow = int(day.dayofweek)
        weekend = dow >= 5
        r = np.random.default_rng([seed, 1, day.toordinal()])
        level = trips_per_day * DOW_FACTOR[dow] * r.lognormal(0.0, DAY_NOISE_SIGMA)
        party_h = np.array([is_party(dow, h) for h in range(24)])
        os_, ds_, hs_ = [], [], []
        for h in range(24):
            key = (weekend, h, bool(party_h[h]))
            if key not in tables:
                tables[key] = _od_tables(nodes, km_typ, air, *key)
            p_city, p_to, p_from = tables[key]
            boost = PARTY_BOOST if party_h[h] else 1.0
            n_city = r.poisson(level * (1.0 - AIRPORT_SHARE) * share[weekend][h] * boost)
            n_to = r.poisson(level * AIRPORT_SHARE / 2.0 * to_share[h])
            n_from = r.poisson(level * AIRPORT_SHARE / 2.0 * from_share[h])
            od = r.choice(K * K, size=n_city, p=p_city)
            os_ += [od // K, r.choice(K, size=n_to, p=p_to), np.full(n_from, air)]
            ds_ += [od % K, np.full(n_to, air), r.choice(K, size=n_from, p=p_from)]
            hs_.append(np.full(n_city + n_to + n_from, h))
        o = np.concatenate(os_).astype(np.int64)
        d = np.concatenate(ds_).astype(np.int64)
        hour = np.concatenate(hs_).astype(np.int64)
        n = len(o)

        secs = hour * 3600 + r.integers(0, 3600, n)          # uniform within the hour
        ts = np.datetime64(day.to_datetime64(), "s") + secs.astype("timedelta64[s]")
        intra = o == d
        km = np.where(intra, r.uniform(INTRA_KM[0], INTRA_KM[1], n),
                      hav[o, d] * route[o, d] * r.lognormal(0.0, CIRCUITY_TRIP_SIGMA, n)
                      + DETOUR_KM)
        speed = trip_speed_kmh(o, d, hour, np.full(n, weekend), nodes)
        dur = km / speed * 60.0 * r.lognormal(0.0, DURATION_SIGMA, n) + DURATION_EXTRA_MIN
        surged = is_peak(hour, np.full(n, weekend)) | party_h[hour]
        surge = np.where(surged, r.choice(SURGE_STEPS, size=n), 1.0)
        meter = np.maximum(TARIFF["base"] + TARIFF["per_km"] * km + TARIFF["per_min"] * dur,
                           TARIFF["min_fare"])
        tip = np.where(r.random(n) < TIP_SHARE, r.choice(TIP_AMOUNTS, size=n), 0.0)
        frames.append(pd.DataFrame({
            "pickup_ts": ts.astype("datetime64[ns]"), "o": o.astype(np.int16),
            "d": d.astype(np.int16), "km": km, "dur_min": dur,
            "fare": np.round(meter * surge) + tip, "surge": surge, "tip": tip}))
    trips = pd.concat(frames, ignore_index=True)
    return trips.sort_values("pickup_ts", kind="stable").reset_index(drop=True)


# --------------------------------------------------------------------------
# fleet
# --------------------------------------------------------------------------
def _quarter(x):
    return np.round(np.asarray(x, float) / STEP_H) * STEP_H


def _lengths(r, lo: float, hi: float, n: int) -> np.ndarray:
    return r.choice(np.arange(lo, hi + 1e-9, STEP_H), size=n)


def _draw_habit(kind: int, r) -> dict:
    """What stays the same from week to week: the start window (and base time)."""
    if kind == GROUP_FULL_TIME:
        window = FT_WINDOWS[int(r.random() < FT_LATE_START_P)]
        return {"window": window, "base": float(r.uniform(*window)), "night": False}
    if kind == GROUP_IN_BETWEEN:
        name = list(IB_WINDOWS)[int(r.choice(len(IB_WINDOWS), p=IB_WINDOW_P))]
        window = IB_WINDOWS[name]
        return {"window": window, "base": float(r.uniform(*window)),
                "night": name == "night"}
    return {"window": None, "base": None, "night": False}


def _draw_week(kind: int, habit: dict, r) -> list[tuple[float, float]]:
    """Shifts of one week, as (start, end) hours from Monday 00:00."""
    if kind == GROUP_FULL_TIME:
        off = 6 if r.random() < FT_SUNDAY_OFF_P else int(r.integers(0, 6))
        days = [d for d in range(7) if d != off]
        lens = _lengths(r, *FT_LENGTH, FT_DAYS)
        lo, hi = habit["window"]
        starts = np.clip(_quarter(habit["base"] + r.normal(0.0, START_JITTER_H, FT_DAYS)),
                         lo, hi - STEP_H)
    elif kind == GROUP_PART_TIME:
        k = int(r.integers(PT_SHIFTS[0], PT_SHIFTS[1] + 1))
        days = sorted(r.choice(7, size=k, replace=False,
                               p=PT_DAY_WEIGHT / PT_DAY_WEIGHT.sum()).tolist())
        lens = _lengths(r, *PT_LENGTH, k)
        starts = []
        for d, length in zip(days, lens):
            lo, hi = PT_EVENING if d < 5 else PT_WEEKEND
            starts.append(float(_quarter(r.uniform(lo, hi - length))))
    else:
        lo, hi = habit["window"]
        n_allowed = 6 if habit["night"] else 7      # no night shift runs past the week
        while True:
            k = int(r.integers(IB_DAYS[0], IB_DAYS[1] + 1))
            days = sorted(r.choice(n_allowed, size=k, replace=False).tolist())
            lens = _lengths(r, *IB_LENGTH, k)
            if lens.sum() > PART_TIME_MAX_H:        # 4 x 5 h would read as part-time
                break
        starts = np.clip(_quarter(habit["base"] + r.normal(0.0, START_JITTER_H, k)), lo, hi)
    return [(d * 24.0 + float(s), d * 24.0 + float(s) + float(length))
            for d, s, length in zip(days, starts, lens)]


def group_of_hours(hours) -> np.ndarray:
    """0 full-time (>= 40 h), 1 part-time (<= 20 h), 2 in-between."""
    h = np.asarray(hours, float)
    return np.where(h >= FULL_TIME_MIN_H, GROUP_FULL_TIME,
                    np.where(h <= PART_TIME_MAX_H, GROUP_PART_TIME,
                             GROUP_IN_BETWEEN)).astype(np.int8)


def archetype_of(start_hours) -> int:
    """0 morning (05-09), 1 day (09-15), 2 evening (15-20), 3 night, from the
    median shift start hour."""
    h = float(np.median(np.asarray(start_hours, float) % 24.0))
    if 5.0 <= h < 9.0:
        return 0
    if 9.0 <= h < 15.0:
        return 1
    if 15.0 <= h < 20.0:
        return 2
    return 3


def generate_fleet(nodes: pd.DataFrame, n: int = N_DRIVERS, seed: int = SEED) -> Fleet:
    """Synthetic driver schedules for the test and training weeks."""
    n_ft = int(round(FT_SHARE * n))
    n_pt = int(round(PT_SHARE * n))
    r = np.random.default_rng([seed, 2])
    kinds = r.permutation(np.r_[np.full(n_ft, GROUP_FULL_TIME), np.full(n_pt, GROUP_PART_TIME),
                                np.full(n - n_ft - n_pt, GROUP_IN_BETWEEN)]).astype(np.int8)
    res = np.flatnonzero(nodes.type.to_numpy() == "residential")
    w = nodes["size"].to_numpy(float)[res]
    home = r.choice(res, size=n, p=w / w.sum()).astype(np.int16)

    rows = {"test": [], "train": []}
    arch = np.zeros(n, np.int8)
    for v in range(n):
        habit = _draw_habit(int(kinds[v]), np.random.default_rng([seed, 3, v]))
        for wi, week in enumerate(("test", "train")):
            shifts = _draw_week(int(kinds[v]), habit, np.random.default_rng([seed, 4, v, wi]))
            rows[week].append(schedule_row(shifts))
            if week == "test":
                arch[v] = archetype_of([s for s, _ in shifts])
    online_test, online_train = np.stack(rows["test"]), np.stack(rows["train"])
    hours = online_test.sum(axis=1) * SLOT_MINUTES / 60.0
    for name, online in (("test", online_test), ("train", online_train)):
        h = online.sum(axis=1) * SLOT_MINUTES / 60.0
        if not np.array_equal(group_of_hours(h), kinds):
            raise AssertionError(f"{name}-week hours disagree with the drawn driver types")
    return Fleet(group=kinds, home_node=home, online_test=online_test,
                 online_train=online_train, target_hours=hours.astype(np.float32),
                 archetype=arch, names=people.driver_names(CITY_ID, n, "India"),
                 source="synthetic fleet",
                 notes=(f"Generated: {n_ft} full-time (6 days x 9-11 h), {n_pt} part-time "
                        f"(3-5 evening or weekend shifts of 3-4 h), {n - n_ft - n_pt} "
                        "in-between (4-5 days x 5-7 h). Homes in residential zones. "
                        "The training week is a fresh draw of the same drivers' habits."))


# --------------------------------------------------------------------------
# bundle
# --------------------------------------------------------------------------
def _bbox(rings) -> list[float]:
    a = np.asarray([pt for ring in rings for pt in ring], float)
    return [math.floor(a[:, 0].min() * 1e4) / 1e4, math.floor(a[:, 1].min() * 1e4) / 1e4,
            math.ceil(a[:, 0].max() * 1e4) / 1e4, math.ceil(a[:, 1].max() * 1e4) / 1e4]


def make_meta(nodes: pd.DataFrame, rings, trips: pd.DataFrame, fleet: Fleet,
              seed: int, trips_per_day: float) -> dict:
    zt = zone_table()
    K = len(nodes)
    air = int(np.flatnonzero(zt.airport.to_numpy(bool))[0])
    w = nodes.trips.to_numpy(float)
    n_days = int(trips.pickup_ts.dt.normalize().nunique())
    g = np.asarray(fleet.group)
    stats = {
        "trips_generated": int(len(trips)),
        "days_generated": n_days,
        "trips_per_day_mean": round(len(trips) / max(n_days, 1), 1),
        "airport_trips": int(((trips.o == air) | (trips.d == air)).sum()),
        "intra_zone_trips": int((trips.o == trips.d).sum()),
        "surged_trips": int((trips.surge > 1.0).sum()),
        "tipped_trips": int((trips.tip > 0).sum()),
        "median_km": round(float(trips.km.median()), 2),
        "median_fare": round(float(trips.fare.median()), 1),
        "drivers_full_time": int((g == GROUP_FULL_TIME).sum()),
        "drivers_part_time": int((g == GROUP_PART_TIME).sum()),
        "drivers_in_between": int((g == GROUP_IN_BETWEEN).sum()),
    }
    hot = ", ".join(HOTSPOTS)
    return {
        "id": CITY_ID, "name": "Bengaluru", "country": "India", "kind": "synthetic",
        "pipeline": "bundle",
        "source": ("FairFare synthetic generator (no public trip-level data exists "
                   "for Indian cities)"),
        "source_url": "",
        "description": (f"A synthetic Bengaluru: {K} real neighbourhoods, but every trip, "
                        "traffic jam and driver is generated by FairFare, because no public "
                        "trip-level ride-hailing data exists for Indian cities."),
        "currency": "₹", "currency_code": "INR", "timezone": "Asia/Kolkata",
        "epoch": EPOCH, "data_start": DATA_START, "data_end": DATA_END,
        "train_week": list(TRAIN_WEEK), "test_week": list(TEST_WEEK),
        "slot_minutes": SLOT_MINUTES, "n_nodes": K,
        "center": [round(float(np.average(nodes.lat, weights=w)), 5),
                   round(float(np.average(nodes.lon, weights=w)), 5)],
        "zoom": 11.0,
        "bbox": _bbox(rings),
        "grid_rotation_deg": 0.0,
        "fare_per_km": None,
        "tariff": dict(TARIFF),
        "config_overrides": {"utility.max_pickup_km": 7.0},
        "fleet": {"n_drivers": int(fleet.n), "source": fleet.source},
        "stats": stats,
        "generator": {"seed": int(seed), "trips_per_day": float(trips_per_day),
                      "gravity_beta_km": BETA_KM, "airport_beta_km": BETA_AIRPORT_KM,
                      "circuity": CIRCUITY, "hotspots": list(HOTSPOTS)},
        "limitations": [
            "Every trip and every driver here is generated by FairFare's model; nothing "
            "was observed, because no public trip-level ride-hailing data exists for "
            "Indian cities.",
            f"Zones are Voronoi cells around {K} real neighbourhood centres, not BBMP "
            "ward boundaries.",
            "Demand follows a simple gravity model with rush hours, weekend nightlife and "
            "airport runs; traffic speeds and fares follow simple rules, not measurements.",
            f"Neighbourhood sizes and the {len(HOTSPOTS)} traffic hotspots ({hot}) are "
            "rough guesses from general knowledge of the city.",
            "Use it as a demo of how the dispatch rules behave in an Indian city, not "
            "evidence about Bengaluru.",
        ],
    }


def build_bengaluru_bundle(out_dir=None, seed: int = SEED,
                           trips_per_day: float = TRIPS_PER_DAY) -> Path:
    """Generate the synthetic city and build it with ``bundle.build_bundle``.

    Deterministic for a seed. ``trips_per_day`` is only lowered in tests to
    keep a full build fast.
    """
    out_dir = Path(out_dir) if out_dir is not None else paths.bundle_dir(CITY_ID)
    zt = zone_table()
    rings = zone_rings(zt.lat.to_numpy(), zt.lon.to_numpy())
    trips = generate_trips(zt, DATA_START, N_DAYS, trips_per_day, seed)
    K = len(zt)
    counts = (np.bincount(trips.o, minlength=K) + np.bincount(trips.d, minlength=K))
    nodes = pd.DataFrame({"node_id": zt.node_id, "name": zt.name, "lat": zt.lat,
                          "lon": zt.lon, "trips": counts.astype(np.int64)})
    zones = zones_geojson(zt, rings)
    places = build_places(rings, zt)
    fleet = generate_fleet(zt, N_DRIVERS, seed)
    meta = make_meta(nodes, rings, trips, fleet, seed, trips_per_day)
    return build_bundle(meta, nodes, zones, places, trips, fleet, out_dir)
