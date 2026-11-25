"""Return periods and due dates. Period id = "<FY start>-<FY end 2 digits>-Q<n>", e.g. "2026-27-Q3" = Oct-Dec 2026."""
from datetime import date

from . import as_date, load_yaml


def cfg() -> dict:
    return load_yaml("thresholds.yaml")["deadlines"]


def period_of(d) -> str:
    d = as_date(d)
    fy = d.year if d.month >= 4 else d.year - 1
    q = ((d.month - 4) % 12) // 3 + 1
    return f"{fy}-{str(fy + 1)[2:]}-Q{q}"


def quarter_months(period: str) -> list[tuple[int, int]]:
    fy, _, q = period.split("-")
    start = 4 + (int(q[1]) - 1) * 3
    return [(int(fy) + (m > 12), (m - 1) % 12 + 1) for m in range(start, start + 3)]


def _next_month(y: int, m: int) -> tuple[int, int]:
    return (y + 1, 1) if m == 12 else (y, m + 1)


def due_dates(period: str, state_code: str) -> dict[str, date]:
    c = cfg()
    months = quarter_months(period)
    out = {}
    for i, (y, m) in enumerate(months[:2], 1):
        ny, nm = _next_month(y, m)
        out[f"IFF_M{i}"] = date(ny, nm, c["iff_day"])
        out[f"PMT06_M{i}"] = date(ny, nm, c["pmt06_day"])
    ny, nm = _next_month(*months[2])
    out["GSTR1"] = date(ny, nm, c["gstr1_quarterly_day"])
    day3b = 22 if state_code in c["gstr3b_qrmp_day"]["22"] else c["gstr3b_qrmp_day"]["default"]
    out["GSTR3B"] = date(ny, nm, day3b)
    return out


def next_due(today, state_code: str) -> tuple[str, date]:
    today = as_date(today)
    three_months_ago = date(today.year - (today.month <= 3), (today.month - 4) % 12 + 1, 1)
    upcoming = []
    for p in (period_of(three_months_ago), period_of(today)):  # last quarter's returns may still be due
        upcoming += [(d, name) for name, d in due_dates(p, state_code).items() if d >= today]
    d, name = min(upcoming)
    return name, d


def time_barred(due, today) -> bool:
    due, today = as_date(due), as_date(today)
    try:
        bar = due.replace(year=due.year + cfg()["time_bar_years"])
    except ValueError:  # 29 Feb
        bar = due.replace(year=due.year + cfg()["time_bar_years"], day=28)
    return today > bar


def ims_cutoff(year: int, month: int) -> date:
    """Last day to act on IMS for a tax month: before the 14th of the next month."""
    ny, nm = _next_month(year, month)
    return date(ny, nm, cfg()["ims_cutoff_day"])


def supplier_filing_due(invoice_date) -> date:
    """Last day a supplier can report this invoice (GSTR-1 / IFF) before the buyer should treat ITC as at risk."""
    d = as_date(invoice_date)
    ny, nm = _next_month(d.year, d.month)
    return date(ny, nm, cfg()["iff_day"])
