"""Late fee and interest."""
from . import as_date, load_yaml


def days_late(due, filed) -> int:
    return max(0, (as_date(filed) - as_date(due)).days)


def late_fee(due, filed, nil: bool = False) -> float:
    c = load_yaml("thresholds.yaml")["late_fee"]
    per, cap = (c["per_day_nil"], c["cap_nil"]) if nil else (c["per_day_normal"], c["cap_normal"])
    return float(min(days_late(due, filed) * per, cap))


def interest(tax_unpaid: float, due, paid) -> float:
    rate = load_yaml("thresholds.yaml")["interest"]["rate_pct_pa"]
    return round(float(tax_unpaid) * rate / 100 * days_late(due, paid) / 365, 2)
