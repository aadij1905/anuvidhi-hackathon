from datetime import date, datetime

import pytest

from app.rules import Issue, arithmetic, deadlines, duplicates, eway, gstin, hsn_rates, late_fee, pos, run_all

BIZ = "03"


def sale(**kw):
    base = dict(direction="SALE", invoice_no="GHC/26-27/001", invoice_date="2026-10-15", party_name="Sharma Traders",
                party_gstin=gstin.make("03", "AAAPS1234A"), hsn="2523", rate=18, taxable_value=10000,
                cgst=900, sgst=900, igst=0, cess=0, total=11800)
    return {**base, **kw}


# ---------- GSTIN ----------
def test_gstin_valid_and_mutations():
    g = gstin.make("03", "ABCDE1234F")
    assert gstin.is_valid(g) and gstin.validate(g) == []
    for i in range(15):
        c = g[i]
        repl = "1" if c != "1" else "2"
        if i in (2, 3, 4, 5, 6, 11, 13):  # letter positions keep format valid when swapped to a letter
            repl = "B" if c != "B" else "C"
        mutated = g[:i] + repl + g[i + 1:]
        assert not gstin.is_valid(mutated), (i, mutated)


def test_gstin_messages():
    [i] = gstin.validate("03ABCDE1234F1Z0" if gstin.make("03", "ABCDE1234F")[-1] != "0" else "03ABCDE1234F1Z1")
    assert i.code == "INVALID_GSTIN" and "checksum" in i.message_en and i.severity == "BLOCK"
    [i] = gstin.validate("bad")
    assert "format" in i.message_en
    assert not gstin.is_valid(None)
    assert i.to_dict()["code"] == "INVALID_GSTIN"


# ---------- HSN rates ----------
def test_rate_lookup_comes_from_official_notifications():
    c = hsn_rates.lookup("25232930", date(2025, 9, 22))  # Portland cement: 9/2025 Sch II S.No. 9 (9% CGST)
    assert c["rate"] == 18 and c["ref"] == "9/2025-CT(Rate) Sch II S.No. 9"
    assert hsn_rates.lookup("6815", "2026-01-01")["rates"] == [12, 18]  # bricks (14/2025) vs other stone articles
    b = hsn_rates.lookup("6815", "2026-01-01", "Fly Ash Bricks")  # the description settles it
    assert b["rate"] == 12 and b["ref"].startswith("14/2025-CT(Rate)")
    s = hsn_rates.lookup("6815", "2026-01-01", "stone articles")
    assert s["rate"] == 18 and s["ref"] == "9/2025-CT(Rate) Sch II S.No. 231"
    assert hsn_rates.lookup("3304", "2026-01-01")["rates"] == [0, 5, 18]  # kajal/kumkum nil, face powder 5%, make-up 18%
    assert hsn_rates.lookup("3304", "2026-01-01", "face powder")["rate"] == 5
    assert hsn_rates.lookup("3304", "2026-01-01", "foundation blush")["rate"] is None  # named by none: ask
    assert hsn_rates.lookup("9999", "2026-01-01")["ref"] == "9/2025-CT(Rate) Sch II S.No. 639"  # residual entry
    assert hsn_rates.lookup("0101", "2026-01-01")["rate"] == 0  # live asses etc: nil under 10/2025
    assert hsn_rates.lookup("2523", "2025-09-01") is None  # before GST 2.0: not loaded
    assert hsn_rates.lookup(None, "2026-01-01") is None


def test_amendments_apply_from_their_dates():
    assert hsn_rates.lookup("4012", "2026-10-31")["rates"] != [5]  # retreaded tractor tyres before 02/2026
    assert hsn_rates.lookup("40129090", "2026-11-01")["rates"][0] == 5  # 02/2026 inserted Sch I S.No. 272A
    assert hsn_rates.lookup("12119013", "2026-11-01")["rates"] == [0]  # psyllium seeds: 03/2026 nil entry 87A
    assert hsn_rates.lookup("24031921", "2026-02-01")["rate"] == 18  # biris: 19/2025 Sch II S.No. 4A


def test_hsn_for_description():
    assert hsn_rates.hsn_for_description("40 bori cement") == "2523"
    assert hsn_rates.hsn_for_description("fly ash bricks") == "6815"
    assert hsn_rates.hsn_for_description("biscuits") is None


def test_rate_mismatch_cites_the_notification():
    inv = sale(hsn="2523", rate=28, cgst=1400, sgst=1400, total=12800)  # 28% on cement after 22-09-2025
    [i] = hsn_rates.check(inv, BIZ)
    assert i.code == "RATE_MISMATCH" and i.suggested_fix["rate"] == 18 and i.suggested_fix["cgst"] == 900
    assert "9/2025-CT(Rate) Sch II S.No. 9" in i.message_en
    assert hsn_rates.check(sale(hsn="6815", rate=12, cgst=600, sgst=600, total=11200), BIZ) == []  # bricks: 12% is right
    assert hsn_rates.check(sale(), BIZ) == []
    assert hsn_rates.check(sale(rate=None), BIZ) == []
    [old] = hsn_rates.check(sale(hsn="2523", invoice_date="2025-08-01"), BIZ)
    assert old.code == "RATE_NOT_CHECKED" and old.severity == "WARN"


def test_rate_depending_on_the_item_is_asked_not_guessed():
    [i] = hsn_rates.check(sale(hsn="3304", rate=18, rate_stated=False), BIZ)
    assert i.code == "RATE_CHOICE" and [c["rate"] for c in i.suggested_fix["choices"]] == [0, 5, 18]
    assert hsn_rates.check(sale(hsn="3304", rate=18, rate_stated=False, rate_confirmed=True), BIZ) == []
    assert hsn_rates.check(sale(hsn="3304", rate=18), BIZ) == []  # printed on the bill and allowed
    [m] = hsn_rates.check(sale(hsn="3304", rate=12), BIZ)
    assert m.code == "RATE_MISMATCH" and len(m.suggested_fix["choices"]) == 3


# ---------- POS ----------
def test_pos_intra_inter():
    assert pos.check(sale(), BIZ) == []
    hr = gstin.make("06", "AAACK1234B")
    [i] = pos.check(sale(party_gstin=hr), BIZ)
    assert i.code == "POS_TAX_TYPE_MISMATCH" and i.suggested_fix["igst"] == 1800 and i.suggested_fix["cgst"] == 0
    assert pos.check(sale(party_gstin=hr, cgst=0, sgst=0, igst=1800), BIZ) == []
    [i] = pos.check(sale(cgst=0, sgst=0, igst=1800), BIZ)  # intra billed as IGST
    assert i.suggested_fix["cgst"] == 900
    assert pos.check(sale(cgst=0, sgst=0, igst=0), BIZ) == []
    # explicit place of supply wins over party GSTIN; rate inferred when absent
    [i] = pos.check(sale(place_of_supply="07", rate=None), BIZ)
    assert i.suggested_fix["igst"] == 1800


def test_pos_purchase():
    p = sale(direction="PURCHASE", party_gstin=gstin.make("07", "AAACD1234C"), cgst=0, sgst=0, igst=1800)
    assert pos.check(p, BIZ) == []
    assert pos.states({"direction": "PURCHASE"}, BIZ) == (BIZ, BIZ)
    assert pos.states({"direction": "SALE", "party_state": "06"}, BIZ) == (BIZ, "06")


# ---------- arithmetic ----------
def test_split_and_check():
    assert arithmetic.split_tax(100, 18, True) == {"taxable_value": 100, "cgst": 9, "sgst": 9, "igst": 0, "total": 118}
    assert arithmetic.check(sale()) == []
    codes = {i.code for i in arithmetic.check(sale(cgst=500, total=99999))}
    assert codes == {"TAX_ARITHMETIC", "TOTAL_MISMATCH"}
    [i] = arithmetic.check(sale(qty=10, unit_price=500))
    assert i.code == "QTY_PRICE_MISMATCH"
    assert arithmetic.check(sale(qty=10, unit_price=1000)) == []


def test_complete_back_calculates_voice_total():
    inv = arithmetic.complete({"total": 18000, "qty": 40}, 18, True)
    assert inv["taxable_value"] == 15254.24 and inv["cgst"] == 1372.88 and inv["total"] == 18000
    assert arithmetic.complete({"qty": 2, "unit_price": 50}, 18, False)["igst"] == 18
    assert arithmetic.complete({"taxable_value": 100}, 5, False)["total"] == 105
    kept = arithmetic.complete({"taxable_value": 100, "cgst": 9, "sgst": 9, "rate": 18}, 5, True)
    assert kept["rate"] == 18 and kept["igst"] == 0
    assert arithmetic.complete({}, 18, True) == {"rate": 18}


def test_itc_utilisation_order():
    r = arithmetic.utilise_itc({"igst": 1000, "cgst": 500, "sgst": 500}, {"igst": 1200, "cgst": 100, "sgst": 600})
    # IGST credit: 1000 to IGST, 200 to CGST. CGST credit 100 to CGST. SGST credit 500 to SGST, 100 left.
    assert r["cash"] == {"igst": 0, "cgst": 200, "sgst": 0}
    assert r["carry_forward"] == {"igst": 0, "cgst": 0, "sgst": 100}
    assert r["net_payable"] == 200
    r = arithmetic.utilise_itc({"igst": 300}, {"cgst": 100, "sgst": 100})
    assert r["cash"]["igst"] == 100


# ---------- duplicates ----------
def test_duplicates():
    assert duplicates.normalize_invoice_no("INV/0123") == duplicates.normalize_invoice_no("inv-123") == "INV123"
    assert duplicates.financial_year("2026-03-31") == 2025 and duplicates.financial_year("2026-04-01") == 2026
    old = sale(id=1, invoice_no="GHC-26-27-1")
    [i] = duplicates.check(sale(), [old])
    assert i.code == "DUPLICATE_INVOICE" and i.suggested_fix == {"duplicate_of": 1}
    assert duplicates.check(sale(), [sale(id=2, invoice_date="2025-10-15")]) == []  # other FY
    assert duplicates.check(sale(id=1), [old]) == []  # itself
    assert duplicates.check(sale(invoice_no=None), [old]) == []


# ---------- e-way ----------
def test_eway():
    assert eway.required(60000, True, "03") and eway.required(60000, False, "03")  # no current Punjab ₹1 lakh notification
    assert not eway.required(50000, False, "03")  # Rule 138(1): "exceeding" fifty thousand
    assert eway.threshold(False, "27") == 50000
    assert eway.validity_days(200) == 1 and eway.validity_days(201) == 2 and eway.validity_days(0) == 1
    assert eway.validity_days(25, odc=True) == 2
    assert eway.valid_until(datetime(2026, 11, 25, 10, 0), 310) == datetime(2026, 11, 27, 23, 59, 59)
    [i] = eway.check(sale(taxable_value=100000, cgst=9000, sgst=9000, total=118000), BIZ)
    assert i.code == "EWAY_REQUIRED"
    assert eway.check(sale(), BIZ) == []
    assert eway.check(sale(direction="PURCHASE", total=10 ** 6), BIZ) == []


# ---------- late fee / interest ----------
def test_late_fee_interest():
    assert late_fee.late_fee("2027-01-24", "2027-01-24") == 0
    assert late_fee.late_fee("2027-01-24", "2027-01-30") == 300
    assert late_fee.late_fee("2027-01-24", "2027-06-30") == 2000
    assert late_fee.late_fee("2027-01-24", "2027-01-30", nil=True) == 120
    assert late_fee.interest(10000, "2027-01-24", "2027-02-23") == round(10000 * 0.18 * 30 / 365, 2)


# ---------- deadlines ----------
def test_periods_and_due_dates():
    assert deadlines.period_of("2026-11-25") == "2026-27-Q3"
    assert deadlines.period_of("2027-02-01") == "2026-27-Q4"
    assert deadlines.period_of("2026-04-01") == "2026-27-Q1"
    assert deadlines.quarter_months("2026-27-Q3") == [(2026, 10), (2026, 11), (2026, 12)]
    assert deadlines.quarter_months("2026-27-Q4") == [(2027, 1), (2027, 2), (2027, 3)]
    d = deadlines.due_dates("2026-27-Q3", "03")
    assert d["GSTR3B"] == date(2027, 1, 24) and d["GSTR1"] == date(2027, 1, 13)
    assert d["IFF_M2"] == date(2026, 12, 13) and d["PMT06_M1"] == date(2026, 11, 25)
    assert deadlines.due_dates("2026-27-Q3", "27")["GSTR3B"] == date(2027, 1, 22)
    assert deadlines.next_due("2026-11-25", "03") == ("PMT06_M1", date(2026, 11, 25))
    assert deadlines.next_due("2027-01-15", "03") == ("GSTR3B", date(2027, 1, 24))
    assert deadlines.next_due("2027-02-01", "03")[0] == "IFF_M1"


def test_time_bar_and_ims():
    assert not deadlines.time_barred("2024-01-20", "2026-11-25")
    assert deadlines.time_barred("2023-10-20", "2026-11-25")
    assert not deadlines.time_barred("2024-02-29", "2027-02-28")
    assert deadlines.ims_cutoff(2026, 12) == date(2027, 1, 13)
    assert deadlines.supplier_filing_due("2026-11-20") == date(2026, 12, 13)


# ---------- orchestration ----------
def test_run_all_collects_everything():
    bad = sale(party_gstin="06AAACK1234B1Z0", hsn="2523", rate=28, cgst=1400, sgst=1400, total=12800)
    codes = {i.code for i in run_all(bad, BIZ, [sale(id=9, party_gstin="06AAACK1234B1Z0")])}
    assert {"INVALID_GSTIN", "RATE_MISMATCH", "POS_TAX_TYPE_MISMATCH", "DUPLICATE_INVOICE"} <= codes
    assert run_all(sale(party_gstin=None), BIZ) == []
    assert isinstance(Issue("X", "WARN", "f", "e", "h"), Issue)


def test_gstin_repair_lookalikes():
    good = gstin.make("04", "RXHCC3677O")  # 04RXHCC3677O1Z?: letter O is the PAN's last char (index 11)
    assert gstin.repair(good) == good
    assert gstin.repair(good[:11] + "0" + good[12:]) == good  # real P_10 misread: letter O read as zero
    assert gstin.repair(good[:8] + "G" + good[9:]) == good  # digit 6 read as letter G
    assert gstin.repair(" " + good.lower()) == good
    assert gstin.repair(good[:13] + "2" + good[14]) == good  # 'Z' read as '2'
    assert gstin.repair(good[:7] + "X" + good[8:]) is None  # X has no look-alike digit
    assert gstin.repair(good[:14] + ("A" if good[14] != "A" else "B")) is None  # wrong check char isn't a look-alike
    assert gstin.repair("short") is None and gstin.repair(None) is None


def test_unknown_party_with_no_close_match_offers_add_or_discard():
    from app.agents import validator

    inv = {"direction": "PURCHASE", "party_name": "Zorawar Traders", "party_id": None, "party_candidates": []}
    _, q = validator.review(inv, "03", [])
    assert q["kind"] == "party" and "is not in your list" in q["text_en"]
    assert [o["id"] for o in q["options"]] == ["NEW", "DISCARD"] and q["options"][0]["title"] == "➕ New supplier"
    assert validator.apply_choice(inv, q, "NEW") == ({**inv, "create_party": True}, False)


def test_composition_rules():
    from app.rules import composition

    [tax] = composition.check(sale(business_scheme="COMPOSITION"), BIZ)
    assert tax.code == "COMPOSITION_TAX_CHARGED" and tax.suggested_fix["taxable_value"] == 11800
    out = composition.check(sale(business_scheme="COMPOSITION", cgst=0, sgst=0, place_of_supply="06"), BIZ)
    assert [i.code for i in out] == ["COMPOSITION_INTERSTATE"]
    assert composition.check(sale(), BIZ) == []  # regular scheme
    assert composition.eligibility("SERVICES", 6000000, False, []) and not composition.eligibility("RETAIL", 6000000, False, [])
    assert composition.central_tax_pct("FOOD")["pct"] == 2.5


def test_suggested_hsn_with_one_rate_asks_to_confirm():
    [q] = hsn_rates.check(sale(hsn_suggested=True, description="cement"), BIZ)
    assert q.code == "HSN_SUGGESTED" and q.suggested_fix["hsn_confirmed"] and "HSN 2523" in q.message_en


def test_unregistered_rules():
    from app.rules import unregistered

    [tax] = unregistered.check(sale(business_scheme="UNREGISTERED"), BIZ)
    assert tax.code == "UNREGISTERED_TAX_CHARGED" and tax.severity == "BLOCK" and "32(1)" in tax.message_en
    out = unregistered.check(sale(business_scheme="UNREGISTERED", cgst=0, sgst=0, place_of_supply="06"), BIZ)
    assert [(i.code, i.severity) for i in out] == [("UNREGISTERED_INTERSTATE", "WARN")]
    assert unregistered.check(sale(), BIZ) == [] and unregistered.check(sale(business_scheme="COMPOSITION"), BIZ) == []
    codes = [i.code for i in run_all(sale(business_scheme="UNREGISTERED"), BIZ)]
    assert "UNREGISTERED_TAX_CHARGED" in codes and "RATE_MISMATCH" not in codes


def test_invoice_rules_rule46_and_hsn_digits():
    from app.rules import invoice_rules

    assert invoice_rules.check(sale()) == []
    [i] = invoice_rules.check(sale(invoice_no="GHC/2026-2027/000123"))
    assert i.code == "INVOICE_NO_FORMAT" and "rule 46(b)" in i.message_en
    assert invoice_rules.hsn_digits_required(4e7, b2c=False) == 4 and invoice_rules.hsn_digits_required(4e7, True) == 0
    assert invoice_rules.hsn_digits_required(6e7, b2c=True) == 6 and invoice_rules.hsn_digits_required(None, False) == 0
    [d] = [i for i in invoice_rules.check(sale(hsn="2523", business_turnover=6e7)) if i.code == "HSN_DIGITS"]
    assert "78/2020" in d.message_en
    [b] = invoice_rules.check(sale(party_gstin=None, taxable_value=60000))
    assert b.code == "B2C_DETAILS_NEEDED" and "rule 46(e)" in b.message_en
    assert invoice_rules.check(sale(direction="PURCHASE", invoice_no="X" * 30)) == []


def test_e_invoice_threshold():
    from app.rules import invoice_rules

    codes = lambda **kw: [i.code for i in invoice_rules.check(sale(**kw))]  # noqa: E731
    assert "E_INVOICE_REQUIRED" in codes(business_turnover=6e7, hsn="252329")  # B2B, above ₹5 crore
    assert "E_INVOICE_REQUIRED" not in codes(business_turnover=5e7)  # "exceeds": exactly ₹5 crore is not above
    assert "E_INVOICE_REQUIRED" not in codes(business_turnover=6e7, hsn="252329", party_gstin=None)  # B2C
