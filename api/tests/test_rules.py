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
def test_rate_lookup_dated():
    assert hsn_rates.lookup("25232930", "2025-09-01")["rate"] == 28
    assert hsn_rates.lookup("2523", date(2025, 9, 22))["rate"] == 18
    assert hsn_rates.lookup("9999", "2026-01-01") is None
    assert hsn_rates.lookup(None, "2026-01-01") is None


def test_hsn_for_description():
    assert hsn_rates.hsn_for_description("40 bori cement") == "2523"
    assert hsn_rates.hsn_for_description("fly ash bricks") == "6815"
    assert hsn_rates.hsn_for_description("biscuits") is None


def test_obsolete_slab_and_mismatch():
    inv = sale(hsn="6815", rate=12, cgst=600, sgst=600, total=11200)
    [i] = hsn_rates.check(inv, BIZ)
    assert i.code == "OBSOLETE_SLAB" and i.suggested_fix["rate"] == 5 and i.suggested_fix["cgst"] == 250
    [i] = hsn_rates.check(sale(rate=5, cgst=250, sgst=250, total=10500), BIZ)
    assert i.code == "RATE_MISMATCH"
    # 12% before the cut-over date is legitimate for bricks
    assert hsn_rates.check(sale(hsn="6815", rate=12, invoice_date="2025-08-01"), BIZ) == []
    assert hsn_rates.check(sale(), BIZ) == []
    assert hsn_rates.check(sale(rate=None), BIZ) == []
    [i] = hsn_rates.check(sale(hsn="9999"), BIZ)
    assert i.code == "HSN_UNKNOWN" and i.severity == "WARN"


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
    assert eway.required(60000, True, "03") and not eway.required(60000, False, "03")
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
    bad = sale(party_gstin="06AAACK1234B1Z0", hsn="6815", rate=12, cgst=600, sgst=600, total=11200)
    codes = {i.code for i in run_all(bad, BIZ, [sale(id=9, party_gstin="06AAACK1234B1Z0")])}
    assert {"INVALID_GSTIN", "OBSOLETE_SLAB", "POS_TAX_TYPE_MISMATCH", "DUPLICATE_INVOICE"} <= codes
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
