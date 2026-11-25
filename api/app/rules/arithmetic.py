"""Invoice arithmetic, amount back-calculation and ITC utilisation. All money rounded to paise."""
from . import Issue

TOL = 1.0  # ±₹1 rounding tolerance


def r2(x) -> float:
    return round(float(x) + 0.0, 2)


def split_tax(taxable, rate, intra: bool, cess=0) -> dict:
    taxable = float(taxable)
    if intra:
        half = r2(taxable * float(rate) / 200)
        cgst, sgst, igst = half, half, 0.0
    else:
        cgst, sgst, igst = 0.0, 0.0, r2(taxable * float(rate) / 100)
    return {"taxable_value": r2(taxable), "cgst": cgst, "sgst": sgst, "igst": igst,
            "total": r2(taxable + cgst + sgst + igst + float(cess or 0))}


def complete(inv: dict, rate, intra: bool) -> dict:
    """Fill missing amounts deterministically. If only the bill total is known (voice notes:
    "18 hazaar ka bill"), back-calculate the taxable value at `rate`."""
    out = dict(inv, rate=inv.get("rate") if inv.get("rate") is not None else rate)
    if any(out.get(k) for k in ("cgst", "sgst", "igst")):  # bill states its taxes: never overwrite them
        for k in ("cgst", "sgst", "igst", "cess"):
            out[k] = out.get(k) or 0.0
        return out
    taxable = out.get("taxable_value")
    if not taxable and out.get("qty") and out.get("unit_price"):
        taxable = float(out["qty"]) * float(out["unit_price"])
    if not taxable and out.get("total"):
        taxable = (float(out["total"]) - float(out.get("cess") or 0)) / (1 + float(out["rate"]) / 100)
    if not taxable:
        return out
    bill_total = out.get("total")
    out.update(split_tax(taxable, out["rate"], intra, out.get("cess") or 0))
    if bill_total and abs(float(bill_total) - out["total"]) <= TOL:
        out["total"] = r2(bill_total)  # keep the round figure the owner said
    return out


def check(inv: dict) -> list[Issue]:
    issues = []
    taxable = float(inv.get("taxable_value") or 0)
    rate = inv.get("rate")
    taxes = sum(float(inv.get(k) or 0) for k in ("cgst", "sgst", "igst"))
    cess = float(inv.get("cess") or 0)
    if rate is not None and abs(taxable * float(rate) / 100 - taxes) > TOL:
        issues.append(Issue("TAX_ARITHMETIC", "BLOCK", "cgst",
                            f"Tax ₹{taxes:,.2f} != {rate:g}% of ₹{taxable:,.2f} (₹{taxable * float(rate) / 100:,.2f}).",
                            f"Tax ₹{taxes:,.2f} galat hai, {rate:g}% ke hisaab se ₹{taxable * float(rate) / 100:,.2f} hona chahiye.",
                            None))
    total = inv.get("total")
    if total is not None and abs(taxable + taxes + cess - float(total)) > TOL:
        issues.append(Issue("TOTAL_MISMATCH", "BLOCK", "total",
                            f"Taxable + tax = ₹{taxable + taxes + cess:,.2f} but bill total is ₹{float(total):,.2f}.",
                            f"Taxable + tax ₹{taxable + taxes + cess:,.2f} hai, par total ₹{float(total):,.2f} likha hai.",
                            {"total": r2(taxable + taxes + cess)}))
    qty, price = inv.get("qty"), inv.get("unit_price")
    if qty and price and abs(float(qty) * float(price) - taxable) > TOL:
        issues.append(Issue("QTY_PRICE_MISMATCH", "WARN", "taxable_value",
                            f"Qty {qty} x ₹{price} = ₹{float(qty) * float(price):,.2f}, taxable is ₹{taxable:,.2f}.",
                            f"Qty x rate ₹{float(qty) * float(price):,.2f} hai, taxable ₹{taxable:,.2f}.", None))
    return issues


def utilise_itc(liability: dict, itc: dict) -> dict:
    """Head-wise ITC set-off (Sec 49/49A/49B, Rule 88A):
    IGST credit -> IGST, then CGST, then SGST; CGST credit -> CGST, then IGST; SGST credit -> SGST, then IGST.
    CGST and SGST credits never cross. Returns cash payable and credit carried forward per head."""
    due = {h: float(liability.get(h) or 0) for h in ("igst", "cgst", "sgst")}
    bal = {h: float(itc.get(h) or 0) for h in ("igst", "cgst", "sgst")}
    order = {"igst": ("igst", "cgst", "sgst"), "cgst": ("cgst", "igst"), "sgst": ("sgst", "igst")}
    for credit in ("igst", "cgst", "sgst"):
        for head in order[credit]:
            use = min(bal[credit], due[head])
            bal[credit] -= use
            due[head] -= use
    return {"cash": {h: r2(v) for h, v in due.items()}, "carry_forward": {h: r2(v) for h, v in bal.items()},
            "net_payable": r2(sum(due.values()))}
