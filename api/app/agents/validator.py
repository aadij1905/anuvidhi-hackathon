"""Validator agent: runs the deterministic rules and turns the result into ONE question with <=3 buttons."""
from app import config
from app.rules import Issue, arithmetic, run_all
from app.rules.pos import is_intra_invoice

LABELS = {"total": "total amount", "invoice_no": "bill number", "invoice_date": "bill date", "taxable_value": "taxable value",
          "party_gstin": "GSTIN", "rate": "GST rate", "qty": "quantity", "seller_gstin": "supplier GSTIN"}


ASK_ORDER = ["total", "taxable_value", "igst", "cgst", "sgst", "rate", "invoice_no", "invoice_date", "seller_gstin",
             "buyer_gstin", "qty"]  # money first: it is what the return is built from


def low_confidence(inv: dict) -> list[str]:
    low = [f for f, c in (inv.get("field_confidence") or {}).items()
           if c < config.CONFIDENCE_THRESHOLD and f not in inv.get("confirmed_fields", [])]
    return sorted(low, key=lambda f: ASK_ORDER.index(f) if f in ASK_ORDER else len(ASK_ORDER))


def _title(field: str, reading: str) -> str:
    try:
        n = float(reading.replace(",", "").replace("₹", ""))
        return f"₹{n:,.2f}" if field in ("total", "taxable_value", "igst", "cgst", "sgst") else f"{n:g}"
    except ValueError:
        return reading[:20]


def options_for(issue: Issue, inv: dict) -> list[dict]:
    fix = issue.suggested_fix or {}
    if issue.code in ("OBSOLETE_SLAB", "RATE_MISMATCH"):
        return [{"id": "FIX", "title": f"Fix to {fix['rate']:g}%"}, {"id": "KEEP", "title": f"Keep {inv['rate']:g}%"},
                {"id": "DISCARD", "title": "Discard bill"}]
    if issue.code == "POS_TAX_TYPE_MISMATCH":
        return [{"id": "FIX", "title": "Change to IGST" if fix.get("igst") else "Change to CGST+SGST"},
                {"id": "KEEP", "title": "Keep as billed"}, {"id": "DISCARD", "title": "Discard bill"}]
    if issue.code == "DUPLICATE_INVOICE":
        return [{"id": "DISCARD", "title": "Discard duplicate"}, {"id": "KEEP", "title": "It's a new bill"}]
    if issue.code == "INVALID_GSTIN":
        return [{"id": "KEEP", "title": "Keep, flag for CA"}, {"id": "DISCARD", "title": "Discard bill"}]
    return [{"id": "FIX", "title": "Recalculate"}, {"id": "KEEP", "title": "Keep as billed"},
            {"id": "DISCARD", "title": "Discard bill"}]


def fix_for(issue: Issue, inv: dict, business_state: str) -> dict:
    if issue.suggested_fix and "duplicate_of" not in issue.suggested_fix:
        return issue.suggested_fix
    # arithmetic issues: recompute deterministically from taxable value + rate
    return arithmetic.split_tax(inv.get("taxable_value") or 0, inv.get("rate") or 0,
                                is_intra_invoice(inv, business_state), inv.get("cess") or 0)


def review(inv: dict, business_state: str, existing: list[dict]) -> tuple[list[Issue], dict | None]:
    """Returns (all issues, question or None). Question order: party -> low confidence -> first BLOCK issue."""
    issues = run_all(inv, business_state, existing)
    overrides = set(inv.get("overrides", []))
    first_ask = ["DUPLICATE_INVOICE"]  # discarding a duplicate settles everything else on it
    blocking = sorted((i for i in issues if i.severity == "BLOCK" and i.code not in overrides),
                      key=lambda i: i.code not in first_ask)
    if inv.get("party_candidates") and not inv.get("party_id"):
        names = inv["party_candidates"][:3]
        return issues, {"action_type": "CLARIFY", "kind": "party", "field": "party_name",
                        "text_en": f"Who is \"{inv['party_name']}\"?", "text_hi": f"\"{inv['party_name']}\" kaun hai?",
                        "options": [{"id": f"SET:{n}", "title": n[:20]} for n in names]}
    low = low_confidence(inv)
    if low:
        f = low[0]
        alts = (inv.get("alternatives") or {}).get(f, [])[:3]
        label = LABELS.get(f, f)
        opts = [{"id": f"SET:{a}", "title": _title(f, a)} for a in alts]
        if not opts:
            opts = [{"id": f"SET:{inv.get(f)}", "title": f"{inv.get(f)}"[:20]}]
        opts.append({"id": "DISCARD", "title": "Discard bill"})
        return issues, {"action_type": "CLARIFY", "kind": "field", "field": f,
                        "text_en": f"I couldn't read the {label} clearly on this bill. Which is it?",
                        "text_hi": f"Bill par {label} saaf nahi dikh raha. Kaunsa sahi hai?", "options": opts[:3]}
    if blocking:
        first = blocking[0]
        listing_en = "\n".join(f"• {i.message_en}" for i in blocking)
        listing_hi = "\n".join(f"• {i.message_hi}" for i in blocking)
        return issues, {"action_type": "RATE_FIX" if first.code in ("OBSOLETE_SLAB", "RATE_MISMATCH") else "CLARIFY",
                        "kind": "issue", "issue_code": first.code, "field": first.field,
                        "fix": fix_for(first, inv, business_state),
                        "text_en": f"Found {len(blocking)} problem(s):\n{listing_en}",
                        "text_hi": listing_hi, "options": options_for(first, inv)}
    return issues, None


def apply_choice(inv: dict, question: dict, choice: str) -> tuple[dict, bool]:
    """Apply the owner's button choice. Returns (invoice, discarded)."""
    inv = dict(inv)
    if choice == "DISCARD":
        return inv, True
    if choice.startswith("SET:"):
        value = choice[4:]
        if question["kind"] == "party":
            inv["party_name"], inv["party_candidates"] = value, []  # party_id resolved by intake.refresh
        else:
            f = question["field"]
            num = value.replace(",", "").replace("₹", "")
            try:
                inv[f] = float(num)
            except ValueError:
                inv[f] = value
            inv["confirmed_fields"] = [*inv.get("confirmed_fields", []), f]
            if f == "total" and not inv.get("bill_states_taxes"):
                for k in ("taxable_value", "cgst", "sgst", "igst"):
                    inv[k] = None  # re-derive from the confirmed total
    elif choice == "FIX":
        inv.update(question.get("fix") or {})
    elif choice == "KEEP":
        inv["overrides"] = [*inv.get("overrides", []), question["issue_code"]]
    return inv, False
