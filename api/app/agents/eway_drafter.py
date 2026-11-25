"""E-way draft: owner gives only vehicle no + destination PIN; distance from the seed lookup, else haversine."""
import csv
import math
import re
from functools import lru_cache

from app.rules import DATA

VEHICLE = re.compile(r"\b([A-Z]{2}[ -]?\d{1,2}[ -]?[A-Z]{0,3}[ -]?\d{4})\b")
PIN = re.compile(r"\b([1-9]\d{5})\b")
ROAD_FACTOR = 1.25  # straight line -> road km


@lru_cache(maxsize=1)
def _pins() -> dict[str, tuple[str, float, float]]:
    with open(DATA / "pins.csv") as f:
        return {r["pin"]: (r["city"], float(r["lat"]), float(r["lon"])) for r in csv.DictReader(f)}


@lru_cache(maxsize=1)
def _road() -> dict[tuple[str, str], float]:
    with open(DATA / "pin_distances.csv") as f:
        rows = list(csv.DictReader(f))
    return {**{(r["from_pin"], r["to_pin"]): float(r["km"]) for r in rows},
            **{(r["to_pin"], r["from_pin"]): float(r["km"]) for r in rows}}


def _nearest(pin: str) -> tuple[str, float, float] | None:
    """Unknown PIN: use the known PIN with the closest numeric value in the same 3-digit sorting district."""
    same = [p for p in _pins() if p[:3] == pin[:3]] or [p for p in _pins() if p[:2] == pin[:2]]
    return _pins()[min(same, key=lambda p: abs(int(p) - int(pin)))] if same else None


def distance_km(from_pin: str, to_pin: str) -> tuple[float, str]:
    if (from_pin, to_pin) in _road():
        return _road()[(from_pin, to_pin)], "lookup"
    a, b = _pins().get(from_pin) or _nearest(from_pin), _pins().get(to_pin) or _nearest(to_pin)
    if not a or not b:
        raise ValueError(f"Unknown PIN {to_pin if not b else from_pin}")
    la1, lo1, la2, lo2 = map(math.radians, (a[1], a[2], b[1], b[2]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return round(2 * 6371 * math.asin(math.sqrt(h)) * ROAD_FACTOR), "haversine"


def parse_request(text: str) -> tuple[str, str] | None:
    t = text.upper()
    v, p = VEHICLE.search(t), PIN.search(t)
    return (re.sub(r"[ -]", "", v.group(1)), p.group(1)) if v and p else None
