"""Names, cars and the three demo personas.

Everything here is presentation: the research simulator only knows driver
numbers. Names and cars are generated deterministically per city so the same
driver keeps the same name and car across restarts.
"""
from __future__ import annotations

import zlib

import numpy as np

# ---------------------------------------------------------------- personas
# Shifts are hours relative to the moment the live session starts (0 = now, minus
# = the past days of the week). A live session starts at the city's current local
# time with 5 to 6 days of history, so every past shift fits. All three start a
# fresh shift exactly now, so they begin the session idle, at home and close
# together; their past shifts give them a week's history:
# Ramesh 10 h on each of the last 4 days, Suresh 3 h on 3 of the last 4 days,
# Mohan 4 h three days ago and 6 h earlier today (a 2-hour break before now).
PERSONAS = [
    {"key": "ramesh", "first": "Ramesh", "group": 0, "archetype": 1, "home": "busiest",
     "shifts": [(-106, -96), (-82, -72), (-58, -48), (-34, -24), (0, 8)],
     "persona": "Full-time. Drives about {hours} hours a week to support his family."},
    {"key": "suresh", "first": "Suresh", "group": 1, "archetype": 2, "home": "second",
     "shifts": [(-99, -96), (-51, -48), (-27, -24), (0, 5)],
     "persona": "Part-time. Drives a few hours on some days, after his day job; about "
                "{hours} hours a week."},
    {"key": "mohan", "first": "Mohan", "group": 1, "archetype": 1, "home": "quiet",
     "shifts": [(-76, -72), (-8, -2), (0, 6)],
     "persona": "Part-time, about {hours} hours a week. Often online for hours in a "
                "quiet area, waiting for a ride."},
]


def persona_hours(k: int) -> float:
    """Weekly hours that persona `k`'s schedule gives."""
    return float(sum(b - a for a, b in PERSONAS[k]["shifts"]))


def persona_text(k: int) -> str:
    """One-line description of persona `k`, with the hours computed from the shifts."""
    return PERSONAS[k]["persona"].format(hours=f"{persona_hours(k):.0f}")
PERSONA_SURNAMES = {"india": ["Kumar", "Gowda", "Rao"],
                    "usa": ["Kumar", "Patel", "Singh"]}

# ---------------------------------------------------------------- name pools
_FIRST = {
    "usa": ["Carlos", "Mamadou", "Wei", "Abdul", "Jose", "Mohammed", "Kwame", "Dmitri",
            "Luis", "Ana", "Michael", "Jean", "Rafael", "Hassan", "Tenzin", "Ibrahim",
            "Juan", "Kofi", "Sergei", "Maria", "David", "Omar", "Yusuf", "Pedro",
            "Samuel", "Ali", "Vikram", "Arjun", "Gurpreet", "Jamal", "Andre", "Victor",
            "Alejandro", "Haruto", "Minh", "Patrick", "Joseph", "Daniel", "Grace",
            "Fatima", "Elena", "Malik", "Ahmed", "Raj", "Ming", "Chen", "Anthony",
            "Marcus", "Terrence", "Edwin", "Nadia", "Diego", "Ricardo", "Bashir",
            "Kevin", "Brian", "Darnell", "Sophia", "Olga", "Ivan"],
    "india": ["Manjunath", "Venkatesh", "Prakash", "Ravi", "Shivakumar", "Nagaraj",
              "Basavaraj", "Lokesh", "Imran", "Syed", "Joseph", "Arun", "Kiran",
              "Mahesh", "Naveen", "Raghu", "Santosh", "Srinivas", "Umesh", "Vijay",
              "Anand", "Chandra", "Darshan", "Girish", "Harish", "Jagadish",
              "Karthik", "Lingaraju", "Madhu", "Nandish", "Pradeep", "Rajesh",
              "Sandeep", "Sunil", "Thimmaiah", "Yogesh", "Abdul", "Farooq",
              "Raju", "Shankar", "Siddappa", "Somashekar", "Puneeth", "Deepak",
              "Gopal", "Hanumantha", "Krishna", "Manoj", "Nitin", "Rakesh"],
}
_LAST_INITIALS = "ABCDEGHJKLMNOPRSTVWY"

# ---------------------------------------------------------------- cars
_CARS = {
    "usa": [("Toyota Camry Hybrid", 18), ("Toyota Prius", 14), ("Honda Accord", 10),
            ("Toyota RAV4 Hybrid", 10), ("Nissan Altima", 8), ("Hyundai Sonata", 7),
            ("Kia K5", 5), ("Toyota Highlander", 6), ("Honda CR-V", 6),
            ("Ford Explorer", 4), ("Tesla Model 3", 5), ("Chevrolet Malibu", 4),
            ("Toyota Sienna", 3)],
    "india": [("Maruti Suzuki Dzire", 26), ("Toyota Etios", 14), ("Hyundai Aura", 10),
              ("Honda Amaze", 9), ("Maruti Suzuki Ertiga", 10), ("Tata Tigor EV", 9),
              ("Toyota Innova Crysta", 6), ("Hyundai Xcent", 8), ("Maruti Suzuki WagonR", 5),
              ("Kia Carens", 3)],
}
_COLOURS = {"usa": ["Black", "Silver", "White", "Grey", "Blue", "Black", "Silver"],
            "india": ["White", "White", "Silver", "White", "Grey", "Blue"]}

COUNTRY_OF_CITY = {"nyc": "usa", "chicago": "usa", "bengaluru": "india"}


def _seed(city_id: str, salt: str) -> int:
    return zlib.crc32(f"{city_id}:{salt}".encode())


def country_of(city_id: str, country: str | None = None) -> str:
    if country and country.strip().lower() in ("india", "in"):
        return "india"
    return COUNTRY_OF_CITY.get(city_id, "usa")


def driver_names(city_id: str, n: int, country: str | None = None) -> list[str]:
    """`n` distinct display names such as "Carlos M." (first name + initial)."""
    pool = _FIRST[country_of(city_id, country)]
    r = np.random.default_rng(_seed(city_id, "names"))
    out, seen = [], set()
    while len(out) < n:
        name = f"{pool[r.integers(len(pool))]} {_LAST_INITIALS[r.integers(len(_LAST_INITIALS))]}."
        if name in seen:
            if len(seen) >= len(pool) * len(_LAST_INITIALS):
                name = f"{name} {len(out)}"
            else:
                continue
        seen.add(name)
        out.append(name)
    return out


def persona_names(city_id: str, country: str | None = None) -> list[str]:
    sur = PERSONA_SURNAMES[country_of(city_id, country)]
    return [f"{p['first']} {s}" for p, s in zip(PERSONAS, sur)]


def _plate(city_id: str, country: str, r: np.random.Generator) -> str:
    if country == "india":
        letters = "ABCDEFGHJKMNPRSTUVWXYZ"
        return (f"KA {r.integers(1, 6):02d} {letters[r.integers(len(letters))]}"
                f"{letters[r.integers(len(letters))]} {r.integers(1000, 10000)}")
    if city_id == "nyc":
        return f"T{r.integers(100000, 1000000)}C"
    if city_id == "chicago":
        return f"TX {r.integers(10000, 100000)}"
    return f"FF {r.integers(1000, 10000)}"


def driver_cars(city_id: str, n: int, country: str | None = None) -> list[dict]:
    """One car per driver: model, colour, plate and a rider rating."""
    c = country_of(city_id, country)
    models = [m for m, _ in _CARS[c]]
    w = np.array([wt for _, wt in _CARS[c]], float)
    w /= w.sum()
    r = np.random.default_rng(_seed(city_id, "cars"))
    out = []
    for _ in range(n):
        out.append({"car": str(models[r.choice(len(models), p=w)]),
                    "colour": str(_COLOURS[c][r.integers(len(_COLOURS[c]))]),
                    "plate": _plate(city_id, c, r),
                    "rating": round(float(r.uniform(4.62, 4.99)), 2)})
    return out
