"""Dated HSN -> rate lookup (longest prefix + effective window)."""
from . import Issue, as_date, load_yaml


def table() -> dict:
    return load_yaml("rates.yaml")


def lookup(hsn: str | None, on_date) -> dict | None:
    if not hsn:
        return None
    d = as_date(on_date)
    hits = [
        e for e in table()["entries"]
        if str(hsn).startswith(e["hsn_prefix"])
        and as_date(e["effective_from"]) <= d
        and (e["effective_to"] is None or d <= as_date(e["effective_to"]))
    ]
    return max(hits, key=lambda e: len(e["hsn_prefix"]), default=None)


def hsn_for_description(desc: str | None) -> str | None:
    """Keyword match used when the bill/voice note names the goods but not the HSN."""
    text = (desc or "").lower()
    best = None
    for e in table()["entries"]:
        for kw in e.get("keywords", []):
            if kw in text and (best is None or len(kw) > best[0]):
                best = (len(kw), e["hsn_prefix"])
    return best[1] if best else None


def check(inv: dict, business_state: str) -> list[Issue]:
    from .arithmetic import split_tax
    from .pos import is_intra_invoice

    hsn, rate, d = inv.get("hsn"), inv.get("rate"), inv.get("invoice_date")
    entry = lookup(hsn, d) if d else None
    if entry is None:
        return [Issue("HSN_UNKNOWN", "WARN", "hsn", f"HSN {hsn} not in rate table for {d}.",
                      f"HSN {hsn} rate table mein nahi mila.", None)]
    expected = entry["rate"]
    if rate is None or float(rate) == float(expected):
        return []
    fix = {"rate": expected, **split_tax(inv.get("taxable_value") or 0, expected,
                                         is_intra_invoice(inv, business_state), inv.get("cess") or 0)}
    t = table()
    if float(rate) in t["obsolete_slabs"] and as_date(d) >= as_date(t["obsolete_from"]):
        return [Issue("OBSOLETE_SLAB", "BLOCK", "rate",
                      f"{rate:g}% slab no longer exists after {t['obsolete_from']}. {entry['desc']} is {expected}% now.",
                      f"{rate:g}% wala slab ab khatam. {entry['desc']} par ab {expected}% GST hai.", fix)]
    return [Issue("RATE_MISMATCH", "BLOCK", "rate",
                  f"Billed {rate:g}% but HSN {hsn} ({entry['desc']}) is {expected}% on {d}.",
                  f"Bill mein {rate:g}% hai, par {entry['desc']} par {expected}% lagta hai.", fix)]
