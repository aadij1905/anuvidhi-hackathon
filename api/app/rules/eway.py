"""E-way bill requirement and validity (Rule 138)."""
import math
from datetime import datetime, time, timedelta

from . import Issue, load_yaml


def cfg() -> dict:
    return load_yaml("thresholds.yaml")["eway"]


def threshold(inter_state: bool, state_code: str) -> float:
    c = cfg()
    if inter_state:
        return c["inter_state_threshold"]
    return c["intra_state_threshold"].get(state_code, c["inter_state_threshold"])


def required(value: float, inter_state: bool, state_code: str) -> bool:
    return float(value) > threshold(inter_state, state_code)


def validity_days(distance_km: float, odc: bool = False) -> int:
    per = cfg()["km_per_day_odc" if odc else "km_per_day_regular"]
    return max(1, math.ceil(float(distance_km) / per))


def valid_until(generated_at: datetime, distance_km: float, odc: bool = False) -> datetime:
    """Each day expires at midnight of the day following generation (Rule 138(10))."""
    return datetime.combine(generated_at.date() + timedelta(days=validity_days(distance_km, odc)), time(23, 59, 59))


def check(inv: dict, business_state: str) -> list[Issue]:
    from .pos import is_intra_invoice

    if inv.get("direction") != "SALE" or not inv.get("total"):
        return []
    inter = not is_intra_invoice(inv, business_state)
    if not required(inv["total"], inter, business_state):
        return []
    return [Issue("EWAY_REQUIRED", "WARN", "total",
                  f"Consignment ₹{float(inv['total']):,.0f} > ₹{threshold(inter, business_state):,.0f}: e-way bill needed before dispatch.",
                  f"₹{float(inv['total']):,.0f} ka maal hai, dispatch se pehle e-way bill banana padega.", None)]
