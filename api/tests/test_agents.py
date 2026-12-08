from datetime import date

from app.agents import eway_drafter, intake, itc_reconciler, return_preparer, tds_mapper
from app.rules import gstin

G1 = gstin.make("03", "AAACV1234A")


def book(i, no, taxable, tax, d="2026-10-05", g=G1):
    return {"id": i, "party_gstin": g, "party_name": "Verma", "invoice_no": no, "invoice_date": d,
            "taxable_value": taxable, "igst": 0, "cgst": tax / 2, "sgst": tax / 2}


def line(i, no, taxable, tax, d="2026-10-05", g=G1):
    return {"id": i, "supplier_gstin": g, "supplier_name": "Verma", "invoice_no": no, "invoice_date": d,
            "taxable_value": taxable, "igst": 0, "cgst": tax / 2, "sgst": tax / 2}


def test_reconcile_categories():
    books = [book(1, "V/1", 1000, 180), book(2, "V-0002", 1000, 180), book(3, "V/3", 1000, 180),
             book(4, "V/77", 5000, 900, "2026-10-10"), book(5, "V/9", 500, 90, "2026-11-20")]
    lines = [line(10, "V-01", 1000, 180), line(11, "V/2", 900, 162), line(12, "X/5", 100, 18),
             line(13, "V/77A", 5000, 900, "2026-10-12")]
    res = itc_reconciler.reconcile(books, lines, date(2026, 11, 25))
    cat = {r["invoice_id"] or f"L{r['gstr2b_line_id']}": r["category"] for r in res}
    assert cat == {1: "MATCHED", 2: "AMOUNT_MISMATCH", 3: "MISSING_IN_2B", 4: "MATCHED", 5: "MISSING_IN_2B",
                   "L12": "MISSING_IN_BOOKS"}
    s = itc_reconciler.summary(res)
    assert s["itc_at_risk"] == 180 and s["awaiting_supplier"] == 1 and s["mismatch_at_risk"] == 18
    assert "₹180 ITC at risk from 1 suppliers" in itc_reconciler.digest(res, "Oct–Dec 2026")
    assert itc_reconciler.inr(1234567) == "12,34,567" and itc_reconciler.inr(999) == "999"


def test_eligible_itc_and_returns():
    res = itc_reconciler.reconcile([book(1, "V/1", 1000, 180), book(2, "V/2", 1000, 180)],
                                   [line(10, "V/1", 1000, 180), line(11, "V/2", 1000, 200)])
    itc = return_preparer.eligible_itc(res, {10: line(10, "V/1", 1000, 180), 11: line(11, "V/2", 1000, 200)})
    assert itc == {"igst": 0, "cgst": 180, "sgst": 180}  # mismatch capped at books (lower) amount
    sales = [{"invoice_no": "S/1", "invoice_date": "2026-10-02", "party_gstin": gstin.make("06", "AAACH1234B"),
              "place_of_supply": "06", "taxable_value": 10000, "igst": 1800, "cgst": 0, "sgst": 0, "cess": 0, "total": 11800,
              "rate": 18, "hsn": "2523", "qty": 10, "unit": "BAG"},
             {"invoice_no": "S/2", "invoice_date": "2026-10-03", "party_gstin": None, "place_of_supply": "03",
              "taxable_value": 1000, "igst": 0, "cgst": 90, "sgst": 90, "cess": 0, "total": 1180, "rate": 18, "hsn": "2523",
              "qty": 1, "unit": "BAG"}]
    biz = {"gstin": gstin.make("03", "AAAPG1234G"), "state_code": "03"}
    r = return_preparer.prepare(biz, "2026-27-Q3", sales, itc, date(2027, 1, 30))
    assert r["parity_ok"] and r["gstr1"]["fp"] == "122026" and len(r["gstr1"]["b2cs"]) == 1
    # liability igst 1800, cgst 90, sgst 90; itc cgst 180 -> cgst 90 + igst 90; sgst 180 -> sgst 90 + igst 90
    assert r["net_payable"] == 1620
    assert r["late_fee"] == 300 and r["interest"] > 0


def test_eway_distance_and_parse():
    assert eway_drafter.distance_km("141003", "110001") == (312, "lookup")
    km, how = eway_drafter.distance_km("141003", "302001")
    assert how == "haversine" and 450 < km < 700
    assert eway_drafter.distance_km("141003", "141012")[1] == "haversine"  # unknown PIN -> nearest known
    assert eway_drafter.parse_request("pb 10 ab 1234 jana hai 132103") == ("PB10AB1234", "132103")
    assert eway_drafter.parse_request("hello") is None


def test_party_resolution():
    parties = [{"id": 1, "name": "Sharma Traders", "gstin": G1, "state_code": "03"},
               {"id": 2, "name": "Sharma Hardware", "gstin": None, "state_code": "03"},
               {"id": 3, "name": "Kapoor Builders", "gstin": None, "state_code": "03"}]
    assert intake.resolve_party("Kapoor ji", None, parties)[0]["id"] == 3
    assert intake.resolve_party("x", G1, parties)[0]["id"] == 1
    p, cands = intake.resolve_party("Sharma ji", None, parties)
    assert p is None and len(cands) == 2  # ambiguous -> ask
    parties[0]["aliases"] = ["Sharma ji"]  # what the owner calls them settles it
    assert intake.resolve_party("sharma ji", None, parties)[0]["id"] == 1
    assert intake.next_sale_no(["GHC/26-27/0139", "GHC/26-27/0101"]) == "GHC/26-27/0140"


def test_tds_mapping():
    rows = tds_mapper.map_invoices([{"direction": "PURCHASE", "party_name": "A", "description": "cement", "taxable_value": 10}])
    assert rows[0]["section"].startswith("393") and rows[0]["applicable"] is False


def test_settle_confidence_on_real_smudged_output():
    """Shape of Claude's actual reading of demo_f5_smudged.jpg: only the total is a real question."""
    seller, ours = gstin.make("03", "BVHCA5741C"), gstin.make("03", "UDAPG5506H")
    ext = intake.Extraction(seller_gstin=seller, buyer_gstin=ours, qty=50, total=4720, field_confidence=[
        {"field": "seller_gstin", "confidence": 0.75, "alternatives": [seller, seller + " ", "0" + seller[1:]]},
        {"field": "buyer_gstin", "confidence": 0.7, "alternatives": [ours, ours[:-1] + "N"]},
        {"field": "qty", "confidence": 0.8, "alternatives": ["50"]},
        {"field": "total", "confidence": 0.55, "alternatives": ["4720.00", "4120.00", "4730.00"]}])
    conf, alts = intake.settle_confidence(ext, ext.model_dump(), {ours})
    assert conf["seller_gstin"] >= 0.99 and conf["buyer_gstin"] >= 0.99 and conf["qty"] >= 0.85
    assert alts == {"total": ["4720.0", "4120.00", "4730.00"]}
    from app.agents import validator
    assert validator.low_confidence({"field_confidence": {"qty": 0.5, "total": 0.5}}) == ["total", "qty"]
    assert validator._title("total", "4720.0") == "₹4,720.00" and validator._title("invoice_no", "AHM/791") == "AHM/791"
