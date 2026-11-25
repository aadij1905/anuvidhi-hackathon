"""Place of supply: intra-state => CGST+SGST (equal halves), inter-state => IGST only."""
from . import Issue


def states(inv: dict, business_state: str) -> tuple[str, str]:
    party_state = (inv.get("party_gstin") or "")[:2] or inv.get("party_state")
    if inv.get("direction") == "PURCHASE":
        return party_state or business_state, inv.get("place_of_supply") or business_state
    return business_state, inv.get("place_of_supply") or party_state or business_state


def is_intra_invoice(inv: dict, business_state: str) -> bool:
    supplier, buyer = states(inv, business_state)
    return supplier == buyer


def check(inv: dict, business_state: str) -> list[Issue]:
    from .arithmetic import split_tax

    cgst, sgst, igst = (float(inv.get(k) or 0) for k in ("cgst", "sgst", "igst"))
    if cgst + sgst + igst == 0:
        return []
    supplier, buyer = states(inv, business_state)
    intra = supplier == buyer
    ok = (igst == 0 and abs(cgst - sgst) <= 0.01) if intra else (cgst == 0 and sgst == 0)
    if ok:
        return []
    rate = inv.get("rate") or round((cgst + sgst + igst) * 100 / float(inv.get("taxable_value") or 1))
    fix = split_tax(inv.get("taxable_value") or 0, rate, intra, inv.get("cess") or 0)
    want = "CGST+SGST" if intra else "IGST"
    return [Issue(
        "POS_TAX_TYPE_MISMATCH", "BLOCK", "igst" if not intra else "cgst",
        f"Supplier state {supplier}, place of supply {buyer}: {'intra' if intra else 'inter'}-state, so tax must be {want}.",
        f"Supplier {supplier} aur POS {buyer} — yeh {'same state' if intra else 'inter-state'} sale hai, {want} lagega.",
        fix,
    )]
