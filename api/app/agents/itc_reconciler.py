"""Purchase register vs GSTR-2B/IMS. Deterministic: exact (GSTIN + normalised invoice no), then fuzzy
(same GSTIN, rapidfuzz on invoice no >= 85, date within ±3 days, taxable within 1%)."""
from datetime import date

from rapidfuzz import fuzz

from app.rules.deadlines import supplier_filing_due
from app.rules.duplicates import normalize_invoice_no


def _tax(x: dict) -> float:
    return round(sum(float(x.get(k) or 0) for k in ("igst", "cgst", "sgst")), 2)


def _d(x) -> date:
    return x if isinstance(x, date) else date.fromisoformat(str(x)[:10])


def reconcile(books: list[dict], lines: list[dict], today: date | None = None) -> list[dict]:
    """books: purchase invoices {id, party_gstin, party_name, invoice_no, invoice_date, taxable_value, igst, cgst, sgst}
    lines: 2B lines {id, supplier_gstin, supplier_name, invoice_no, invoice_date, taxable_value, igst, cgst, sgst}"""
    free = {ln["id"]: ln for ln in lines}
    pairs, unmatched = [], []
    for b in books:
        k = ((b["party_gstin"] or "").upper(), normalize_invoice_no(b["invoice_no"]))
        hit = next((ln for ln in free.values()
                    if (ln["supplier_gstin"].upper(), normalize_invoice_no(ln["invoice_no"])) == k), None)
        if hit:
            pairs.append((b, free.pop(hit["id"]), "exact"))
        else:
            unmatched.append(b)
    for b in unmatched[:]:
        best = max(
            (ln for ln in free.values()
             if ln["supplier_gstin"].upper() == (b["party_gstin"] or "").upper()
             and abs((_d(ln["invoice_date"]) - _d(b["invoice_date"])).days) <= 3
             and abs(float(ln["taxable_value"]) - float(b["taxable_value"])) <= 0.01 * float(b["taxable_value"])),
            key=lambda ln: fuzz.ratio(normalize_invoice_no(ln["invoice_no"]), normalize_invoice_no(b["invoice_no"])),
            default=None)
        if best and fuzz.ratio(normalize_invoice_no(best["invoice_no"]), normalize_invoice_no(b["invoice_no"])) >= 85:
            pairs.append((b, free.pop(best["id"]), "fuzzy"))
            unmatched.remove(b)

    out = []
    for b, ln, how in pairs:
        diff = round(_tax(b) - _tax(ln), 2)
        same = abs(float(b["taxable_value"]) - float(ln["taxable_value"])) <= 0.01 * float(b["taxable_value"]) and abs(diff) <= 1
        out.append({"invoice_id": b["id"], "gstr2b_line_id": ln["id"], "category": "MATCHED" if same else "AMOUNT_MISMATCH",
                    "itc_at_risk": 0.0 if same else max(diff, 0.0),
                    "detail": {"party": b["party_name"], "invoice_no": b["invoice_no"], "match": how,
                               "books_tax": _tax(b), "gstr2b_tax": _tax(ln), "eligible_itc": min(_tax(b), _tax(ln)),
                               "books_taxable": b["taxable_value"], "gstr2b_taxable": ln["taxable_value"]}})
    for b in unmatched:  # at risk only once the supplier's filing date has passed; before that it is just "awaiting"
        due = supplier_filing_due(b["invoice_date"])
        late = today is None or today > due
        out.append({"invoice_id": b["id"], "gstr2b_line_id": None, "category": "MISSING_IN_2B",
                    "itc_at_risk": _tax(b) if late else 0.0,
                    "detail": {"party": b["party_name"], "party_id": b.get("party_id"), "invoice_no": b["invoice_no"],
                               "invoice_date": str(b["invoice_date"]), "books_tax": _tax(b), "supplier_due": due.isoformat(),
                               "awaiting": not late, "books_taxable": b["taxable_value"], "eligible_itc": 0.0}})
    for ln in free.values():
        out.append({"invoice_id": None, "gstr2b_line_id": ln["id"], "category": "MISSING_IN_BOOKS", "itc_at_risk": 0.0,
                    "detail": {"party": ln["supplier_name"], "invoice_no": ln["invoice_no"],
                               "invoice_date": str(ln["invoice_date"]), "gstr2b_tax": _tax(ln), "eligible_itc": 0.0}})
    return out


def summary(results: list[dict]) -> dict:
    by = {c: [r for r in results if r["category"] == c] for c in ("MATCHED", "AMOUNT_MISMATCH", "MISSING_IN_2B", "MISSING_IN_BOOKS")}
    missing = [r for r in by["MISSING_IN_2B"] if not r["detail"].get("awaiting")]
    return {"counts": {c: len(v) for c, v in by.items()},
            "itc_at_risk": round(sum(r["itc_at_risk"] for r in missing), 2),
            "suppliers_at_risk": sorted({r["detail"]["party"] for r in missing}),
            "mismatch_at_risk": round(sum(r["itc_at_risk"] for r in by["AMOUNT_MISMATCH"]), 2),
            "unclaimed_in_2b": round(sum(r["detail"]["gstr2b_tax"] for r in by["MISSING_IN_BOOKS"]), 2),
            "awaiting_supplier": len(by["MISSING_IN_2B"]) - len(missing),
            "eligible_itc": round(sum(r["detail"]["eligible_itc"] for r in results), 2)}


def inr(x: float) -> str:
    """Indian digit grouping: 123456.0 -> 1,23,456"""
    s = f"{round(x):d}"
    head, tail = s[:-3], s[-3:]
    while len(head) > 2:
        tail, head = head[-2:] + "," + tail, head[:-2]
    return (head + "," + tail) if head else tail


def digest(results: list[dict], period_label: str) -> str:
    s = summary(results)
    c = s["counts"]
    lines = [f"📊 *IMS digest, {period_label}*", f"✅ {c['MATCHED']} purchase bills matched in GSTR-2B"]
    if s["itc_at_risk"]:
        per = {}
        for r in results:
            if r["category"] == "MISSING_IN_2B" and r["itc_at_risk"]:
                per[r["detail"]["party"]] = per.get(r["detail"]["party"], 0) + r["itc_at_risk"]
        lines.append(f"⚠️ *₹{inr(s['itc_at_risk'])} ITC at risk from {len(per)} suppliers* who have not filed:")
        lines += [f"   • {p}: ₹{inr(v)}" for p, v in per.items()]
    if c["AMOUNT_MISMATCH"]:
        lines.append(f"🔶 {c['AMOUNT_MISMATCH']} amount mismatch (₹{inr(s['mismatch_at_risk'])} less ITC in 2B)")
    if s["awaiting_supplier"]:
        lines.append(f"⏳ {s['awaiting_supplier']} recent bill(s) awaiting supplier filing (not late yet)")
    if c["MISSING_IN_BOOKS"]:
        lines.append(f"➕ {c['MISSING_IN_BOOKS']} bill(s) in 2B not in your books (₹{inr(s['unclaimed_in_2b'])} ITC you can add)")
    lines.append("")
    lines.append(f"Hinglish: {len(s['suppliers_at_risk'])} suppliers ne GSTR-1 file nahi kiya, ₹{inr(s['itc_at_risk'])} ka "
                 "ITC atak sakta hai. Unhe reminder bhejein?" if s["itc_at_risk"] else "Hinglish: Sab theek hai, koi ITC risk nahi.")
    return "\n".join(lines)
