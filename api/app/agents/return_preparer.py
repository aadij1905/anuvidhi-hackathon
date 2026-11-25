"""GSTR-1 and GSTR-3B JSON (shape follows the public offline-tool JSON as closely as practical), 1-vs-3B
parity, head-wise ITC set-off, late fee and interest. All deterministic."""
from collections import defaultdict
from datetime import date

from app.rules import arithmetic, deadlines, late_fee
from app.rules.arithmetic import r2

HEADS = ("igst", "cgst", "sgst", "cess")


def _dmy(d) -> str:
    return date.fromisoformat(str(d)[:10]).strftime("%d-%m-%Y")


def ret_period(period: str) -> str:
    y, m = deadlines.quarter_months(period)[-1]
    return f"{m:02d}{y}"


def gstr1(gstin: str, period: str, sales: list[dict], state: str) -> dict:
    b2b, b2cs, hsn = defaultdict(list), defaultdict(lambda: dict.fromkeys(("txval", "iamt", "camt", "samt", "csamt"), 0.0)), {}
    for s in sales:
        amt = {"txval": s["taxable_value"], "iamt": s["igst"], "camt": s["cgst"], "samt": s["sgst"], "csamt": s["cess"] or 0}
        pos = s.get("place_of_supply") or (s.get("party_gstin") or state)[:2]
        if s.get("party_gstin"):
            b2b[s["party_gstin"]].append({"inum": s["invoice_no"], "idt": _dmy(s["invoice_date"]), "val": s["total"],
                                          "pos": pos, "rchrg": "N", "inv_typ": "R",
                                          "itms": [{"num": 1, "itm_det": {"rt": s["rate"], **amt}}]})
        else:
            k = ("INTRA" if pos == state else "INTER", pos, s["rate"])
            for f, v in amt.items():
                b2cs[k][f] = r2(b2cs[k][f] + v)
        h = hsn.setdefault((s["hsn"], s["rate"]), {"hsn_sc": s["hsn"], "desc": s.get("description") or "",
                                                   "uqc": s.get("unit") or "OTH", "qty": 0.0, "rt": s["rate"], "val": 0.0,
                                                   **dict.fromkeys(("txval", "iamt", "camt", "samt", "csamt"), 0.0)})
        h["qty"] += s.get("qty") or 0
        h["val"] = r2(h["val"] + s["total"])
        for f, v in amt.items():
            h[f] = r2(h[f] + v)
    nos = sorted(s["invoice_no"] for s in sales)
    return {
        "gstin": gstin, "fp": ret_period(period),
        "b2b": [{"ctin": c, "inv": invs} for c, invs in sorted(b2b.items())],
        "b2cs": [{"sply_ty": k[0], "pos": k[1], "typ": "OE", "rt": k[2], **v} for k, v in sorted(b2cs.items())],
        "hsn": {"data": [{"num": i, **h} for i, h in enumerate(hsn.values(), 1)]},
        "doc_issue": {"doc_det": [{"doc_num": 1, "docs": [{"num": 1, "from": nos[0] if nos else "", "to": nos[-1] if nos else "",
                                                          "totnum": len(nos), "cancel": 0, "net_issue": len(nos)}]}]},
    }


def gstr1_totals(g1: dict) -> dict:
    t = dict.fromkeys(("txval", "iamt", "camt", "samt", "csamt"), 0.0)
    for party in g1["b2b"]:
        for inv in party["inv"]:
            for f in t:
                t[f] += inv["itms"][0]["itm_det"][f]
    for row in g1["b2cs"]:
        for f in t:
            t[f] += row[f]
    return {k: r2(v) for k, v in t.items()}


def gstr3b(gstin: str, period: str, g1: dict, itc: dict) -> dict:
    out = gstr1_totals(g1)
    liability = {"igst": out["iamt"], "cgst": out["camt"], "sgst": out["samt"]}
    setoff = arithmetic.utilise_itc(liability, itc)
    return {
        "gstin": gstin, "ret_period": ret_period(period),
        "sup_details": {"osup_det": out, **{k: dict.fromkeys(("txval", "iamt", "camt", "samt", "csamt"), 0.0)
                                             for k in ("osup_zero", "osup_nil_exmp", "isup_rev", "osup_nongst")}},
        "itc_elg": {"itc_avl": [{"ty": "OTH", "iamt": itc["igst"], "camt": itc["cgst"], "samt": itc["sgst"], "csamt": 0.0}],
                    "itc_rev": [], "itc_net": {"iamt": itc["igst"], "camt": itc["cgst"], "samt": itc["sgst"], "csamt": 0.0}},
        "tx_pmt": {"liability": liability, "itc_used": {h: r2(liability[h] - setoff["cash"][h]) for h in liability},
                   "cash": setoff["cash"], "carry_forward": setoff["carry_forward"]},
        "net_payable": setoff["net_payable"],
    }


def prepare(business: dict, period: str, sales: list[dict], itc: dict, filing_date: date) -> dict:
    g1 = gstr1(business["gstin"], period, sales, business["state_code"])
    g3 = gstr3b(business["gstin"], period, g1, itc)
    t1, t3 = gstr1_totals(g1), g3["sup_details"]["osup_det"]
    parity = {f: {"gstr1": t1[f], "gstr3b": t3[f], "ok": abs(t1[f] - t3[f]) <= 1} for f in t1}
    due = deadlines.due_dates(period, business["state_code"])["GSTR3B"]
    fee = late_fee.late_fee(due, filing_date, nil=not sales)
    interest = late_fee.interest(g3["net_payable"], due, filing_date)
    return {"gstr1": g1, "gstr3b": g3, "parity": parity, "parity_ok": all(p["ok"] for p in parity.values()),
            "net_payable": g3["net_payable"], "late_fee": fee, "interest": interest, "due_date": due.isoformat(),
            "output_tax": {"igst": t1["iamt"], "cgst": t1["camt"], "sgst": t1["samt"]}, "itc": itc}


def eligible_itc(recon_results: list[dict], lines_by_id: dict[int, dict]) -> dict:
    """ITC only for bills that appear in 2B (Sec 16(2)(aa), Rule 36(4)); for mismatches, the lower of books/2B."""
    itc = dict.fromkeys(("igst", "cgst", "sgst"), 0.0)
    for r in recon_results:
        if r["category"] not in ("MATCHED", "AMOUNT_MISMATCH"):
            continue
        ln = lines_by_id[r["gstr2b_line_id"]]
        scale = min(1.0, r["detail"]["books_tax"] / r["detail"]["gstr2b_tax"]) if r["detail"]["gstr2b_tax"] else 0
        for h in itc:
            itc[h] = r2(itc[h] + float(ln[h]) * scale)
    return itc
