"""Businesses not registered for GST (below the CGST Act section 22(1) turnover limit).
Sources: data/legal/cgst_act_2017_cbic_updated_30092020.txt, sections 24(i) and 32(1)."""
from . import Issue


def check(inv: dict, business_state: str) -> list[Issue]:
    """Sales by an unregistered business: no tax collected (s.32(1)); inter-State sales need registration (s.24(i))."""
    if inv.get("business_scheme") != "UNREGISTERED" or inv.get("direction") != "SALE":
        return []
    out = []
    if any(inv.get(k) for k in ("cgst", "sgst", "igst")):
        out.append(Issue("UNREGISTERED_TAX_CHARGED", "BLOCK", "rate",
                         "You're not registered for GST, so you can't charge GST on a sale (CGST Act section 32(1)). "
                         "Bill the full amount with no tax.",
                         "GST registration nahi hai, isliye bikri par GST nahi le sakte (dhara 32(1)).",
                         {"rate": 0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "taxable_value": inv.get("total")}))
    pos = inv.get("place_of_supply") or (inv.get("party_state") or business_state)
    if pos and pos != business_state:
        out.append(Issue("UNREGISTERED_INTERSTATE", "WARN", "place_of_supply",
                         f"This sale goes to state {pos}. Inter-State taxable supplies need GST registration whatever "
                         f"the turnover (CGST Act section 24(i)). Check with your CA before dispatch.",
                         "Doosre rajya ko bikri ke liye GST registration zaroori ho sakta hai (dhara 24(i)). CA se poochiye.",
                         None))
    return out
