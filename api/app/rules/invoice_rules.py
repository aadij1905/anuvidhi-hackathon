"""What an invoice the owner issues must contain (CGST rules 46 and 49, notification 78/2020-CT).
Only sales are checked: purchase bills are the supplier's document."""
import re

from . import Issue, load_yaml


def table() -> dict:
    return load_yaml("invoice_rules.yaml")


def hsn_digits_required(turnover: float | None, b2c: bool) -> int:
    """0 = not required. Unknown turnover: not checked."""
    if turnover is None:
        return 0
    for row in table()["hsn_digits"]:
        if row["turnover_up_to"] is None or turnover <= row["turnover_up_to"]:
            return 0 if (b2c and row["b2c_optional"]) else row["digits"]
    raise ValueError("invoice_rules.yaml: the last hsn_digits row must have turnover_up_to: null")  # pragma: no cover


def check(inv: dict) -> list[Issue]:
    if inv.get("direction") != "SALE":
        return []
    t, out = table(), []
    no = inv.get("invoice_no") or ""
    if no and (len(no) > t["invoice_no"]["max_len"] or not re.fullmatch(r"[A-Za-z0-9/-]+", no)):
        out.append(Issue("INVOICE_NO_FORMAT", "WARN", "invoice_no",
                         f"Invoice number {no} must be at most 16 characters of letters, digits, '-' and '/' (rule 46(b)).",
                         "Bill number 16 akshar tak, sirf akshar, ank, '-' aur '/' (niyam 46(b)).", None))
    b2c = not inv.get("party_gstin")
    e = t["e_invoice"]
    turnover = inv.get("business_turnover")
    if not b2c and turnover is not None and turnover > e["turnover_exceeds"] and \
            str(inv.get("invoice_date") or "") >= str(e["from"]):
        out.append(Issue("E_INVOICE_REQUIRED", "WARN", "invoice_no",
                         "Your turnover is above ₹5 crore, so a sale to a registered buyer needs an e-invoice (IRN) "
                         "from the e-invoice system (rule 48(4); 13/2020-CT as amended by 10/2023-CT).",
                         "₹5 crore se zyada turnover: registered grahak ko bikri ka e-invoice (IRN) banana zaroori.",
                         None))
    need = hsn_digits_required(inv.get("business_turnover"), b2c)
    if need and len(re.sub(r"\D", "", inv.get("hsn") or "")) < need:
        out.append(Issue("HSN_DIGITS", "WARN", "hsn",
                         f"Your invoices need at least {need} HSN digits (78/2020-Central Tax); this one has "
                         f"{inv.get('hsn') or 'none'}.", f"Bill par kam se kam {need} ank ka HSN chahiye.", None))
    if b2c and (inv.get("taxable_value") or 0) >= t["b2c_details_threshold"]["value"]:
        out.append(Issue("B2C_DETAILS_NEEDED", "WARN", "party_name",
                         "Unregistered buyer and value ₹50,000 or more: the invoice must show the buyer's name and "
                         "address and the delivery address with State name and code (rule 46(e)).",
                         "₹50,000 se zyada, bina GSTIN wale grahak: naam, pata aur delivery ka pata likhna zaroori "
                         "(niyam 46(e)).", None))
    return out
