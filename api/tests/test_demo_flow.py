"""The 7-step demo script, end to end through the simulator endpoint, DEMO_MODE=offline. Covers F1-F6."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import login_and_reset


@pytest.fixture(scope="module")
def chat():
    with TestClient(app) as c:
        assert login_and_reset(c)["invoices"] == 60
        state = {"since": 0}

        def send(**kw):
            c.post("/simulator/inbound", json=kw)
            rows = c.get(f"/simulator/outbound?since={state['since']}").json()
            if rows:
                state["since"] = rows[-1]["id"]
            return [r for r in rows if r["direction"] == "OUT"]

        def tap(rows, title):
            b = next(b for r in rows for b in (r["buttons"] or []) if b["title"] == title)
            return send(type="button", button_id=b["id"], button_title=title)

        yield c, send, tap


def text(rows):
    return "\n".join(r["body"] for r in rows)


def test_1_voice_note_logs_sale(chat):
    c, send, _ = chat
    out = send(type="audio", media_uri="seed/voice/sharma_cement.wav", filename="sharma_cement.wav")
    assert "Logged: Sale to Sharma Traders" in text(out) and "Total ₹18,000.00" in text(out)


def test_2_old_rate_one_tap_fix(chat):
    c, send, tap = chat
    out = send(type="image", media_uri="seed/invoices/demo_f1_old_rate.png")
    assert "Billed 28% but HSN 2523" in text(out) and "9/2025-CT(Rate) Sch II S.No. 9" in text(out)
    out = tap(out, "Fix to 18%")
    assert "Purchase from Punjab Cement Agencies" in text(out) and "@ 18%" in text(out)


def test_3_invalid_gstin_and_duplicate(chat):
    c, send, tap = chat
    out = send(type="image", media_uri="seed/invoices/demo_f2f3_gstin_dup.png")
    t = text(out)
    assert "is invalid (checksum failed)" in t and "already in the books" in t
    assert "Discarded" in text(tap(out, "Discard duplicate"))


def test_4_interstate_corrected_to_igst_then_eway(chat):
    c, send, tap = chat
    out = send(type="image", media_uri="seed/invoices/demo_f4_interstate.png")
    assert "inter-state, so tax must be IGST" in text(out)
    out = tap(out, "Change to IGST")
    assert "IGST ₹10,260.00" in text(out)
    tap(out, "Draft e-way bill")
    out = send(type="text", text="PB10AB1234 132103")
    assert "224 km" in text(out) and "valid 2 day(s)" in text(out)
    assert "E-way bill" in text(tap(out, "Generate"))


def test_5_ims_digest_nudge_approval(chat):
    c, send, tap = chat
    out = send(type="button", button_id="cmd:digest", button_title="IMS digest")
    assert "₹6,840 ITC at risk from 2 suppliers" in text(out)
    approval_id = next(r["meta"]["approval_id"] for r in out if r["buttons"])
    trace = c.get(f"/approvals/{approval_id}/trace").json()
    assert trace["paused"] and trace["next"] == ["await_approval"]  # graph is really waiting
    out = tap(out, "Send reminders")
    nudges = [r for r in out if (r["meta"] or {}).get("kind") == "supplier_nudge"]
    assert {r["to_phone"] for r in nudges} and len(nudges) == 2 and "LPH/1187" in text(nudges)
    t = c.get(f"/approvals/{approval_id}/trace").json()  # resumed, then paused again on the IMS question
    assert t["path"][-2:] == ["send_nudges", "ims_prepare"] and t["paused"]


def test_6_smudged_receipt_clarify(chat):
    c, send, tap = chat
    out = send(type="image", media_uri="seed/invoices/demo_f5_smudged.jpg")
    assert "couldn't read the total amount" in text(out)
    assert len(out[-1]["buttons"]) <= 3
    assert "Total ₹4,720.00" in text(tap(out, "₹4,720.00"))


def test_7_ca_approves_returns(chat):
    c, *_ = chat
    res = c.post("/returns/1/2026-27-Q3/prepare").json()
    assert res["summary"]["parity_ok"] and res["summary"]["net_payable"] > 0
    assert res["drafts"]["GSTR1"]["json"]["b2b"] and res["drafts"]["GSTR3B"]["json"]["sup_details"]
    aid = res["pending_approval"]["id"]
    assert c.get(f"/approvals/{aid}/trace").json()["paused"]
    r = c.post(f"/approvals/{aid}/decide", json={"decision": "APPROVE", "choice": "SUBMIT"}).json()
    assert r["path"][-1] == "submit_return"
    assert c.get("/returns/1/2026-27-Q3").json()["drafts"]["GSTR3B"]["arn"].startswith("AA03")
    # idempotent: a second decision on the same approval is ignored
    assert c.post(f"/approvals/{aid}/decide", json={"decision": "APPROVE"}).json()["ignored"]
    from sqlalchemy import select

    from app.db.models import AuditLog
    from app.db.session import SessionLocal

    with SessionLocal() as s:
        rows = s.scalars(select(AuditLog).where(AuditLog.detail["approval_id"].as_integer() == aid)).all()
        assert [(r.actor, r.action) for r in rows] == [("owner:portal", "RETURN_SUBMIT_APPROVED"), ("system", "RETURN_SUBMITTED")]
        rows[0].action = "edited"
        with pytest.raises(ValueError, match="append-only"):
            s.commit()


def test_webhook_dedupe_and_verify(chat):
    c, *_ = chat
    assert c.get("/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "anuviddhi-verify",
                                               "hub.challenge": "42"}).text == "42"
    body = {"entry": [{"changes": [{"value": {"messages": [{"from": "919876500001", "id": "wamid.X1", "type": "text",
                                                            "text": {"body": "hi"}}]}}]}]}
    before = len(c.get("/simulator/outbound").json())
    c.post("/webhooks/whatsapp", json=body)
    c.post("/webhooks/whatsapp", json=body)
    rows = c.get("/simulator/outbound").json()[before:]
    assert sum(r["wa_message_id"] == "wamid.X1" for r in rows) == 1


def test_notice_explainer_dated_and_fallback(chat):
    c, *_ = chat
    r = c.post("/notices/explain", json={"text": "DRC-01C: ITC claimed in GSTR-3B exceeds ITC in GSTR-2B"}).json()
    assert not r["fallback"] and r["citations"][0]["section"] == "Rule 88D"
    old = c.post("/notices/explain", json={"text": "provisional ITC 5% of eligible credit not uploaded by suppliers",
                                           "txn_date": "2021-06-01"}).json()
    assert any(x["section"] == "Rule 36(4)" for x in old["citations"])
    new = c.post("/notices/explain", json={"text": "provisional ITC 5% of eligible credit not uploaded by suppliers",
                                           "txn_date": "2026-06-01"}).json()
    assert all(x["section"] != "Rule 36(4)" for x in new["citations"])
    assert c.post("/notices/explain", json={"text": "cricket score today"}).json()["fallback"]


def test_voice_note_without_bill_gets_a_reply_not_an_invoice(chat, monkeypatch):
    from app.agents import intake

    c, send, _ = chat
    before = len(c.get("/businesses/1/ledger").json())
    monkeypatch.setattr(intake, "extract_voice", lambda audio, fn: ("Hello, hello, hello.", intake.Extraction()))
    out = send(type="audio", media_uri="seed/voice/sharma_cement.wav", filename="hello.wav")
    assert "couldn't find a bill" in text(out) and "Hello, hello, hello." in text(out)
    assert len(c.get("/businesses/1/ledger").json()) == before


def test_unknown_party_is_added_on_owner_confirmation(chat, monkeypatch):
    from app.agents import intake

    c, send, tap = chat
    ext = intake.Extraction(direction="SALE", party_name="Mehra ji", description="cement", qty=10, unit="BAG",
                            total=5000)
    monkeypatch.setattr(intake, "extract_text", lambda text: ext)
    out = send(type="text", text="Mehra ji ko 10 bori cement bheja, 5 hazaar ka bill")
    assert 'Who is "Mehra ji"? Pick one, or add as new.' in text(out)  # close to "Mehta Constructions"
    assert [b["title"] for b in out[-1]["buttons"]] == ["Mehta Constructions", "➕ New customer"]
    out = tap(out, "➕ New customer")
    assert "Logged: Sale to Mehra" in text(out) and "Total ₹5,000.00" in text(out)
    out = send(type="text", text="Mehra ji ko 10 bori cement bheja, 5 hazaar ka bill")  # now known: no question
    assert "Logged: Sale to Mehra" in text(out)


def test_goods_without_hsn_get_a_suggestion_the_owner_confirms(chat, monkeypatch):
    from app.agents import intake

    c, send, tap = chat
    ext = intake.Extraction(direction="SALE", party_name="Sharma ji", description="foundation blush", qty=9, total=5000)
    monkeypatch.setattr(intake, "extract_text", lambda text: ext)
    monkeypatch.setattr(intake, "suggest_hsn", lambda d: "3304")
    out = send(type="text", text="Sharma ji ko 9 foundation blush bheje, 5k ka bill")
    t = text(out)
    assert "I think foundation blush is HSN 3304" in t and "9/2025-CT(Rate) Sch II S.No. 61" in t
    assert [b["title"] for b in out[-1]["buttons"]] == ["It's 0%", "It's 5%", "It's 18%"]
    out = tap(out, "It's 18%")
    assert "Logged: Sale to Sharma Traders" in text(out) and "HSN 3304 @ 18%" in text(out)
    assert "Total ₹5,000.00" in text(out)
