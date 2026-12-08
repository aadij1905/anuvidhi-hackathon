"""Owner accounts, per-business data, product catalogue and stock moved by logged bills."""
import time
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from app.agents import intake
from app.main import app
from tests.conftest import login_and_reset
from app.rules import gstin


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as c:
        login_and_reset(c)
        yield c


def wait_reply(c, bid, since, n=1):
    for _ in range(50):
        rows = [r for r in c.get(f"/simulator/outbound?since={since}&business_id={bid}").json() if r["direction"] == "OUT"]
        if len(rows) >= n:
            return "\n".join(r["body"] for r in rows)
        time.sleep(0.05)
    raise AssertionError("no reply")


@contextmanager
def as_owner(c, token):
    """Act as another logged-in business for a block, then go back to Gupta."""
    before = c.headers["Authorization"]
    c.headers["Authorization"] = "Bearer " + token
    try:
        yield
    finally:
        c.headers["Authorization"] = before


def last_id(c):
    rows = c.get("/simulator/outbound?since=0").json()
    return rows[-1]["id"] if rows else 0


def test_demo_owner_can_log_in_and_password_is_checked(c):
    b = c.post("/auth/login", json={"name": "gupta hardware & cement", "password": "gupta123"}).json()
    assert b["name"] == "Gupta Hardware & Cement" and "password_hash" not in b
    assert c.post("/auth/login", json={"name": "Gupta Hardware & Cement", "password": "nope"}).status_code == 401


def test_voice_note_moves_stock_of_matched_product(c):
    since = last_id(c)
    c.post("/simulator/inbound", json={"type": "audio", "media_uri": "seed/voice/sharma_cement.wav",
                                       "filename": "sharma_cement.wav", "business_id": 1})
    out = wait_reply(c, 1, since)
    assert "Logged: Sale to Sharma Traders" in out and "📦 Stock: OPC Cement 53 Grade 500 → 460 BAG" in out


def test_new_business_signs_up_and_keeps_its_own_data(c, monkeypatch):
    g = gstin.make("27", "ABCDE1234F")
    req = {"name": "Sharma Electronics", "password": "secret123", "phone": "+919800000099", "gstin": g,
           "business_type": "RETAIL", "sub_type": "Electronics", "scheme": "REGULAR", "annual_turnover": 4000000,
           "products": [{"name": "Ceiling Fan", "hsn": "8414", "unit": "NOS", "price": 2500, "stock": 3, "low_stock": 1}]}
    b = c.post("/auth/signup", json=req).json()
    assert b["state_code"] == "27" and b["sub_type"] == "Electronics"
    assert c.get(f"/businesses/{b['id']}/products").status_code == 403  # Gupta's login can't see Sharma's shop
    gupta = c.headers["Authorization"]
    c.headers["Authorization"] = "Bearer " + b["token"]
    assert c.post("/auth/signup", json=req).status_code == 409  # same name again
    assert c.post("/auth/signup", json={**req, "name": "X Shop", "phone": "+919800000098",
                                        "gstin": g[:-1] + ("A" if g[-1] != "A" else "B")}).status_code == 422
    assert c.post("/auth/login", json={"name": "Sharma Electronics", "password": "secret123"}).json()["id"] == b["id"]
    assert [p["name"] for p in c.get(f"/businesses/{b['id']}/products").json()] == ["Ceiling Fan"]

    ext = intake.Extraction(direction="SALE", party_name="Verma ji", description="ceiling fan", qty=4, total=10000)
    monkeypatch.setattr(intake, "extract_text", lambda text: ext)
    since = last_id(c)
    c.post("/simulator/inbound", json={"type": "text", "text": "Verma ji ko 4 fan bheje, 10 hazaar", "business_id": b["id"]})
    assert '"Verma ji" is not in your list' in wait_reply(c, b["id"], since)  # Gupta's customers are not visible here
    approval = c.get(f"/approvals?business_id={b['id']}&status=PENDING").json()[0]
    c.post(f"/approvals/{approval['id']}/decide", json={"decision": "APPROVE", "choice": "NEW", "decided_by": "test"})
    out = wait_reply(c, b["id"], since, 2)
    assert "Logged: Sale to Verma" in out and "SE/26-27/0101" in out and "HSN 8414" in out
    assert "📦 Stock: Ceiling Fan 3 → -1 NOS" in out and "Sold 4 but only 3 were in stock" in out
    ledger = c.get(f"/businesses/{b['id']}/ledger").json()["invoices"]
    assert len(ledger) == 1 and all(i["business_id"] == b["id"] for i in ledger)
    c.headers["Authorization"] = gupta


def test_product_edit_and_delete(c):
    p = c.post("/businesses/1/products", json={"name": "Wire Nails", "hsn": "7317", "unit": "KGS", "stock": 40}).json()
    assert c.put(f"/products/{p['id']}", json={"name": "Wire Nails 2 inch", "hsn": "7317", "unit": "KGS",
                                                "stock": 35}).json()["stock"] == 35
    assert c.post("/businesses/1/products", json={"name": "Bad", "hsn": "12"}).status_code == 422
    c.delete(f"/products/{p['id']}")
    assert "Wire Nails 2 inch" not in [x["name"] for x in c.get("/businesses/1/products").json()]


def test_composition_signup_checks_the_limits(c):
    base = {"password": "secret123", "gstin": gstin.make("03", "ABCDE9999F"), "business_type": "RETAIL",
            "scheme": "COMPOSITION"}
    r = c.post("/auth/signup", json={**base, "name": "Big Shop", "phone": "+919800000011", "annual_turnover": 20000000})
    assert r.status_code == 422 and "one crore and fifty lakh" not in r.text and "15,000,000" in r.text
    r = c.post("/auth/signup", json={**base, "name": "Hill Shop", "phone": "+919800000012", "annual_turnover": 9000000,
                                     "special_category_state": True})
    assert r.status_code == 422 and "7,500,000" in r.text
    r = c.post("/auth/signup", json={**base, "name": "Brick Works", "phone": "+919800000013", "annual_turnover": 100000,
                                     "business_type": "MANUFACTURER", "products": [{"name": "Fly ash bricks", "hsn": "6815"}]})
    assert r.status_code == 422 and "04/2022-CT" in r.text


def test_composition_sale_is_a_bill_of_supply(c, monkeypatch):
    b = c.post("/auth/signup", json={"name": "Kiran Kirana", "password": "secret123", "phone": "+919800000014",
                                     "gstin": gstin.make("03", "KIRAN1234K"), "business_type": "RETAIL",
                                     "sub_type": "General store / Kirana", "scheme": "COMPOSITION",
                                     "annual_turnover": 3000000}).json()
    ext = intake.Extraction(direction="SALE", party_name="Bedi ji", description="cement", qty=2, total=900)
    monkeypatch.setattr(intake, "extract_text", lambda text: ext)
    with as_owner(c, b["token"]):
        out = new_customer_sale(c, b["id"], "Bedi ji ko 2 bori cement bheja, 900 ka bill")
        assert "Bill of supply to Bedi" in out and "Value ₹900.00" in out and "section 10(4)" in out
        inv = c.get(f"/businesses/{b['id']}/ledger").json()["invoices"][0]
        assert inv["cgst"] == inv["sgst"] == inv["igst"] == 0 and inv["total"] == 900


def new_customer_sale(c, bid, text):
    """Owner sends a sale to a customer we don't know yet and taps "add as new"; returns the bot's replies."""
    since = last_id(c)
    c.post("/simulator/inbound", json={"type": "text", "text": text, "business_id": bid})
    wait_reply(c, bid, since)
    a = c.get(f"/approvals?business_id={bid}&status=PENDING").json()[0]
    c.post(f"/approvals/{a['id']}/decide", json={"decision": "APPROVE", "choice": "NEW"})
    return wait_reply(c, bid, since, 2)


def test_unregistered_business_signs_up_without_gstin_and_charges_no_gst(c, monkeypatch):
    base = {"password": "secret123", "business_type": "RETAIL", "scheme": "UNREGISTERED"}
    r = c.post("/auth/signup", json={**base, "name": "Chhota Store", "phone": "+919800000015"})
    assert r.status_code == 422 and "state" in r.text  # no GSTIN, so the state must be picked
    b = c.post("/auth/signup", json={**base, "name": "Chhota Store", "phone": "+919800000015", "state_code": "03",
                                     "annual_turnover": 2500000}).json()
    assert b["gstin"] == "" and b["state_code"] == "03" and "section 22(1)" in b["notes"][0]
    ext = intake.Extraction(direction="SALE", party_name="Bedi ji", description="cement", qty=2, total=900)
    monkeypatch.setattr(intake, "extract_text", lambda text: ext)
    with as_owner(c, b["token"]):
        out = new_customer_sale(c, b["id"], "Bedi ji ko 2 bori cement bheja, 900 ka bill")
        assert "Bill of supply to Bedi" in out and "not GST-registered, CGST Act section 32(1)" in out
        d = c.get(f"/businesses/{b['id']}/dashboard").json()
        assert d["sales_total"] == 900 and "itc_available" not in d
        assert c.post(f"/returns/{b['id']}/2026-27-Q3/prepare").json()["drafts"] == {}  # no GST returns


def test_api_needs_login_and_ca_sees_only_its_clients(c):
    assert c.get("/businesses/1/ledger", headers={"Authorization": ""}).status_code == 401
    assert c.post("/demo/reset", headers={"Authorization": ""}).status_code == 401  # nobody wipes the demo anonymously
    assert c.get("/businesses/1/ledger", headers={"Authorization": "Bearer b.1.9999999999.forged"}).status_code == 401
    assert c.post("/auth/ca-login", json={"email": "ritu.malhotra@example.com", "password": "nope"}).status_code == 401
    ca = c.post("/auth/ca-login", json={"email": "Ritu.Malhotra@example.com", "password": "ritu123"}).json()
    assert ca["business"]["name"] == "Gupta Hardware & Cement"
    with as_owner(c, ca["token"]):
        rows = c.get("/ca/clients").json()["clients"]
        assert [r["business"]["name"] for r in rows] == ["Gupta Hardware & Cement"]  # sign-ups without a CA stay private
        assert rows[0]["invoices"] > 0 and "itc_at_risk" in rows[0]
        assert c.get("/businesses/2/ledger").status_code == 403
