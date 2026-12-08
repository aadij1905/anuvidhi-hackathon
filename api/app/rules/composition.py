"""Composition levy rules (CGST Act section 10, rules 7 and 49, notification 14/2019-CT as amended).
Values live in data/composition.yaml with their sources."""
from . import Issue, load_yaml


def table() -> dict:
    return load_yaml("composition.yaml")


def eligibility(business_type: str, annual_turnover: float | None, special_state: bool,
                product_hsns: list[str]) -> list[str]:
    """Reasons this business can't opt for composition ([] = no reason found in the loaded rules)."""
    t, why = table(), []
    if business_type == "SERVICES":  # section 10(2A) is the route for service providers
        lim = t["services_turnover_limit"]
    else:
        lim = t["turnover_limit_special_states"] if special_state else t["turnover_limit"]
    if annual_turnover is not None and annual_turnover > lim["value"]:
        why.append(f"Turnover ₹{annual_turnover:,.0f} is above the composition limit of ₹{lim['value']:,.0f} "
                   f"({lim['source'].split(':')[0]}).")
    if business_type == "MANUFACTURER":
        for h in filter(None, product_hsns):
            hit = next((g for g in t["excluded_manufactured_goods"] if h.startswith(g["code"])), None)
            if hit:
                why.append(f"Manufacturers of {hit['desc']} (HSN {h}) can't opt for composition ({hit['source']}).")
    return why


def central_tax_pct(business_type: str) -> dict:
    """Rule 7 central tax rate on turnover for this kind of business."""
    k = {"MANUFACTURER": "manufacturer", "FOOD": "restaurant", "SERVICES": "services_2a"}.get(business_type, "other")
    return table()["rule7_central_tax"][k]


def check(inv: dict, business_state: str) -> list[Issue]:
    """Sales by a composition dealer: no tax collected (s.10(4)) and no inter-State supply (s.10(2)(c))."""
    if inv.get("business_scheme") != "COMPOSITION" or inv.get("direction") != "SALE":
        return []
    out = []
    if any(inv.get(k) for k in ("cgst", "sgst", "igst")):
        out.append(Issue("COMPOSITION_TAX_CHARGED", "BLOCK", "rate",
                         "You're in the composition scheme, so you can't charge GST on a sale: issue a bill of supply "
                         "for the full amount (CGST Act section 10(4), rule 49).",
                         "Composition mein bikri par GST nahi le sakte. Bill of supply banaiye (dhara 10(4)).",
                         {"rate": 0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "taxable_value": inv.get("total")}))
    pos = inv.get("place_of_supply") or (inv.get("party_state") or business_state)
    if pos and pos != business_state:
        out.append(Issue("COMPOSITION_INTERSTATE", "BLOCK", "place_of_supply",
                         f"Composition dealers can't make inter-State sales (CGST Act section 10(2)(c)); this one goes "
                         f"to state {pos}. Check with your CA before dispatch.",
                         "Composition mein doosre rajya ko bikri nahi kar sakte (dhara 10(2)(c)). CA se baat kariye.",
                         None))
    return out
