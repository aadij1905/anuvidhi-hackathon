"""Duplicate invoice detection: (direction, party GSTIN, normalized invoice no, financial year)."""
import re

from . import Issue, as_date


def normalize_invoice_no(s: str | None) -> str:
    parts = re.findall(r"[A-Z]+|\d+", (s or "").upper())
    return "".join(str(int(p)) if p.isdigit() else p for p in parts)


def financial_year(d) -> int:
    d = as_date(d)
    return d.year if d.month >= 4 else d.year - 1


def key(inv: dict) -> tuple:
    return (inv.get("direction"), (inv.get("party_gstin") or inv.get("party_name") or "").upper(),
            normalize_invoice_no(inv.get("invoice_no")), financial_year(inv["invoice_date"]))


def check(inv: dict, existing: list[dict]) -> list[Issue]:
    if not inv.get("invoice_no") or not inv.get("invoice_date"):
        return []
    k = key(inv)
    for other in existing:
        if other.get("id") != inv.get("id") and other.get("invoice_date") and key(other) == k:
            return [Issue("DUPLICATE_INVOICE", "BLOCK", "invoice_no",
                          f"Invoice {inv['invoice_no']} from this party is already in the books (logged {other['invoice_date']}).",
                          f"Invoice {inv['invoice_no']} pehle se ledger mein hai ({other['invoice_date']}).",
                          {"duplicate_of": other.get("id")})]
    return []
