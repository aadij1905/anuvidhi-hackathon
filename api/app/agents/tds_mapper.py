"""Display-only mapping of payments to Income-tax Act 2025 TDS/TCS sections (392 salary, 393 other payments,
394 TCS). VERIFY AGAINST THE ACT BEFORE DEMO. No filing happens here."""

MAP = {  # nature -> (section, old 1961 Act section, threshold note)
    "PURCHASE_OF_GOODS": ("393(1) [Table: purchase of goods]", "194Q",
                          "Only if buyer turnover > ₹10 Cr and purchases from one seller > ₹50 L in the year"),
    "CONTRACTOR": ("393(1) [Table: payment to contractor]", "194C", "Single payment > ₹30,000 or aggregate > ₹1 L"),
    "RENT": ("393(1) [Table: rent]", "194I", "Rent > ₹50,000 per month (individuals/HUF not audited)"),
    "SALARY": ("392", "192", "Salary above basic exemption"),
    "SALE_OF_GOODS": ("394 [TCS table]", "206C", "TCS on specified goods only; not hardware/cement"),
}


def classify(direction: str, description: str | None) -> str:
    d = (description or "").lower()
    if direction == "SALE":
        return "SALE_OF_GOODS"
    if any(w in d for w in ("labour", "contract", "transport", "freight")):
        return "CONTRACTOR"
    if "rent" in d:
        return "RENT"
    return "PURCHASE_OF_GOODS"


def map_invoices(invoices: list[dict], turnover_above_10cr: bool = False) -> list[dict]:
    out = {}
    for inv in invoices:
        nature = classify(inv["direction"], inv.get("description"))
        row = out.setdefault((inv.get("party_name"), nature), {"party": inv.get("party_name"), "nature": nature,
                                                                 "section": MAP[nature][0], "old_section": MAP[nature][1],
                                                                 "note": MAP[nature][2], "amount": 0.0})
        row["amount"] = round(row["amount"] + float(inv.get("taxable_value") or 0), 2)
    for row in out.values():
        row["applicable"] = row["nature"] == "PURCHASE_OF_GOODS" and turnover_above_10cr and row["amount"] > 5_000_000
    return sorted(out.values(), key=lambda r: -r["amount"])
