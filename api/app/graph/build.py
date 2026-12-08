"""LangGraph wiring. One graph; the router fans out to intake/validation, reconciliation + supplier nudges,
returns, e-way, notices and queries. Every external action pauses on interrupt() until an approval resumes it."""
import threading
import time
from datetime import date, datetime

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel
from sqlalchemy import delete, select

from app import cache, channels, config, llm
from app.agents import eway_drafter, intake, itc_reconciler, notice_explainer, return_preparer, supplier_chaser, validator
from app.db import repo
from app.db.models import Approval, EwayBill, Gstr2bLine, Invoice, KbChunk, MessageLog, ReconResult, ReturnDraft
from app.db.session import SessionLocal
from app.integrations.gsp import get_adapter
from app.obs import event, thread_id_var
from app.rules import deadlines, eway as eway_rules
from app.rules.arithmetic import r2

from .state import State

inr = itc_reconciler.inr
MEDIA_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
               ".pdf": "application/pdf"}


def media_path(uri: str):
    """media URIs: "seed/..." (under DATA_DIR) or "runtime/..." (uploads, WhatsApp downloads, under RUNTIME_DIR)."""
    base = config.RUNTIME_DIR if uri.startswith("runtime/") else config.DATA_DIR
    p = (base / uri.removeprefix("runtime/")).resolve()
    if not p.is_relative_to(base.resolve()):
        raise ValueError("media outside data dir")
    return p


def period_label(period: str) -> str:
    (y1, m1), _, (y3, m3) = deadlines.quarter_months(period)
    return f"{date(y1, m1, 1):%b}–{date(y3, m3, 1):%b %Y}"


def say(state: State, body: str, buttons=None, **kw) -> dict:
    return {"outbound_messages": [channels.send(state["business_id"], body, buttons, **kw)]}


def new_approval(state: State, action_type: str, payload: dict) -> int:
    with SessionLocal() as s:
        a = Approval(business_id=state["business_id"], thread_id=thread_id_var.get(), action_type=action_type,
                     payload=payload)
        s.add(a)
        s.commit()
        return a.id


def ask(state: State, action_type: str, question: dict, payload: dict, owner_buttons: bool = True) -> dict:
    """Create the approval row and send the question. The *next* node (await_approval) interrupts, so this
    side effect never repeats on resume."""
    aid = new_approval(state, action_type, {**payload, "question": question})
    buttons = [{"id": f"ap:{aid}:{o['id']}", "title": o["title"]} for o in question["options"]] if owner_buttons else None
    out = say(state, f"{question['text_en']}\n\nHinglish: {question['text_hi']}", buttons, meta={"approval_id": aid})
    return {**out, "pending_approval": {**question, "approval_id": aid, "action_type": action_type}}


# ------------------------------------------------------------------ router
class Route(BaseModel):
    intent: str  # LOG_INVOICE | QUERY | NOTICE | EWAY_REQUEST | SMALLTALK | RECON


KEYWORDS = [("NOTICE", ("notice", "scn", "drc-01", "show cause", "section ", "rule ", "demand")),
            ("RECON", ("digest", "ims", "2b", "reconcil", "itc risk")),
            ("QUERY", ("summary", "kitna", "payable", "due date", "hisab", "tax kitna", "kab tak")),
            ("LOG_INVOICE", ("bheja", "bheje", "bheji", "becha", "liya", "liye", "kharida", "hazaar", "rupaye", "bill"))]


def classify(text: str) -> str:
    try:
        return llm.structured("route", Route, "Classify this WhatsApp message from a shop owner to a GST assistant "
                              "into one intent: LOG_INVOICE (reports a sale/purchase), QUERY (asks about tax/dues), "
                              "NOTICE (pastes or asks about a GST notice/law), RECON (asks for ITC/IMS/2B status), "
                              f"SMALLTALK.\n\nMessage: {text}", fast=True, key_text=text).intent
    except cache.OfflineMiss:
        t = text.lower()
        return next((intent for intent, words in KEYWORDS if any(w in t for w in words)), "SMALLTALK")


def router(state: State) -> dict:
    if state.get("job"):
        return {"intent": state["job"], "history": ["router"]}
    msg = state["inbound"]
    if msg.get("type") in ("image", "document", "audio"):
        intent = "LOG_INVOICE"
    elif eway_drafter.parse_request(msg.get("text") or ""):
        intent = "EWAY_REQUEST"
    else:
        intent = classify(msg.get("text") or "")
    event("routed", intent=intent)
    return {"intent": intent, "history": ["router"]}


# ------------------------------------------------------------------ intake + validation
def intake_node(state: State) -> dict:
    msg, bid = state["inbound"], state["business_id"]
    t0 = time.time()
    try:
        if msg.get("type") == "audio":
            transcript, ext = intake.extract_voice(media_path(msg["media_uri"]).read_bytes(), msg.get("filename") or "note.ogg")
            source = "VOICE"
        elif msg.get("type") in ("image", "document"):
            p = media_path(msg["media_uri"])
            mt = msg.get("media_type") or MEDIA_TYPES.get(p.suffix.lower(), "image/jpeg")
            ext, transcript = intake.extract_document(p.read_bytes(), mt), None
            source = "PDF" if mt == "application/pdf" else "PHOTO"
        else:
            ext, transcript, source = intake.extract_text(msg["text"]), msg["text"], "MANUAL"
    except cache.OfflineMiss:
        return {**say(state, "📴 Offline demo mode: I have no recorded reading for this file/message. Try one of the "
                             "sample bills or voice notes.\nHinglish: Offline mode mein yeh file nahi padh sakta, "
                             "sample bill bhejiye."), "intent": "FAILED", "history": ["intake"]}
    except Exception as e:  # provider error: tell the owner, keep the graph alive
        event("intake_failed", error=str(e))
        return {**say(state, "⚠️ Couldn't read that, please resend a clearer photo.\nHinglish: Saaf photo dobara bhejiye."),
                "intent": "FAILED", "history": ["intake"]}
    with SessionLocal() as s:
        biz = repo.business(s, bid)
        inv = intake.normalize(ext, biz, repo.parties(s, bid), repo.invoices(s, bid), config.today(), repo.products(s, bid))
        if not (inv.get("total") or inv.get("taxable_value")):  # e.g. a voice note saying "hello": nothing to log
            event("intake_empty", transcript=transcript)
            heard = f'I heard: "{transcript}"\n' if transcript else ""
            return {**say(state, f"🤔 {heard}I couldn't find a bill in that. Tell me the party, item, quantity and "
                                 "amount, e.g. *Sharma ji ko 40 bori cement bheja, 18 hazaar ka bill*.\n"
                                 "Hinglish: Isme bill ki details nahi mili. Party, maal, quantity aur amount boliye."),
                    "intent": "FAILED", "history": ["intake"]}
        inv.update(source=source, source_uri=msg.get("media_uri"))
        iid = repo.save_invoice(s, bid, inv, "DRAFT")
    event("extracted", invoice_id=iid, seconds=round(time.time() - t0, 2), transcript=transcript)
    return {"extracted_invoice": {**inv, "transcript": transcript, "t0": t0}, "invoice_id": iid,
            "field_confidence": inv["field_confidence"], "history": ["intake"]}


def card(inv: dict, warnings: list) -> str:
    who = ("Sale to " if inv["direction"] == "SALE" else "Purchase from ") + (inv.get("party_name") or "?")
    taxes = (f"IGST ₹{inv['igst']:,.2f}" if inv.get("igst") else f"CGST ₹{inv['cgst']:,.2f} + SGST ₹{inv['sgst']:,.2f}")
    scheme = inv.get("business_scheme")
    composition = scheme in ("COMPOSITION", "UNREGISTERED")
    why = "not GST-registered, CGST Act section 32(1)" if scheme == "UNREGISTERED" else "composition scheme, CGST Act section 10(4)"
    item = f"{inv.get('description') or ''} × {inv.get('qty') or 0:g} {inv.get('unit') or ''} · HSN {inv.get('hsn') or 'not set'}"
    if composition and inv["direction"] == "SALE":  # section 10(4) / rule 49: bill of supply, no tax
        lines = [f"✅ *Logged: Bill of supply to {inv.get('party_name') or '?'}*",
                 f"Bill {inv['invoice_no']} · {date.fromisoformat(inv['invoice_date']):%d %b %Y}", item,
                 f"*Value ₹{inv['total']:,.2f}* · no GST ({why})"]
    else:
        lines = [f"✅ *Logged: {who}*", f"Bill {inv['invoice_no']} · {date.fromisoformat(inv['invoice_date']):%d %b %Y}",
                 f"{item} @ {inv.get('rate'):g}%", f"Taxable ₹{inv['taxable_value']:,.2f} + {taxes}",
                 f"*Total ₹{inv['total']:,.2f}*"]
        if scheme == "COMPOSITION":
            lines.append("ℹ️ No input tax credit on this purchase in the composition scheme (section 10(4)).")
        elif scheme == "UNREGISTERED":
            lines.append("ℹ️ GST paid on this purchase is a cost for you: input tax credit needs GST registration (section 16(1)).")
    lines += [f"⚠️ {w['message_en']}" for w in warnings]
    verb = "ko bikri" if inv["direction"] == "SALE" else "se khareed"
    lines.append(f"\nHinglish: {inv.get('party_name')} {verb} ₹{inr(inv['total'])} ledger mein darj ho gayi.")
    return "\n".join(lines)


def validate_node(state: State) -> dict:
    bid, iid = state["business_id"], state["invoice_id"]
    with SessionLocal() as s:
        biz = repo.business(s, bid)
        inv = intake.refresh(state["extracted_invoice"], biz, repo.parties(s, bid))
        existing = [x for x in repo.invoices(s, bid) if x["status"] != "REJECTED" and x["id"] != iid]
        issues, q = validator.review(inv, biz["state_code"], existing)
        idicts = [i.to_dict() | {"overridden": i.code in inv.get("overrides", [])} for i in issues]
        repo.save_invoice(s, bid, inv, "NEEDS_CLARIFICATION" if q else "VALIDATED", idicts, iid)
    base = {"extracted_invoice": inv, "issues": idicts, "history": ["validator"]}
    if q:
        return {**base, **ask(state, q["action_type"], q, {"invoice_id": iid, "invoice": {
            k: inv.get(k) for k in ("direction", "invoice_no", "invoice_date", "party_name", "party_gstin", "hsn",
                                    "rate", "taxable_value", "cgst", "sgst", "igst", "total")}})}
    warnings = [i for i in idicts if i["severity"] == "WARN" or i["overridden"]]
    buttons = [{"id": f"eway:{iid}", "title": "Draft e-way bill"}] if any(i["code"] == "EWAY_REQUIRED" for i in idicts) else None
    with SessionLocal() as s:
        stock_line = repo.apply_stock(s, iid)
    body = card(inv, warnings) + (f"\n{stock_line}" if stock_line else "")
    out = say(state, body, buttons, meta={"invoice_id": iid, "kind": "card",
                                                         "seconds_to_log": round(time.time() - inv.get("t0", time.time()), 2)})
    return {**base, **out, "pending_approval": None}


def await_approval(state: State) -> dict:
    decision = interrupt({"approval_id": state["pending_approval"]["approval_id"],
                          "action_type": state["pending_approval"]["action_type"]})
    return {"decision": decision, "history": ["await_approval"]}


def apply_decision(state: State) -> dict:
    d, q = state["decision"], state["pending_approval"]
    choice = "DISCARD" if d["decision"] == "REJECT" and d.get("choice") in (None, "", "REJECT") else d["choice"]
    inv, discarded = validator.apply_choice(state["extracted_invoice"], q, choice)
    if inv.pop("create_party", False):
        with SessionLocal() as s:
            inv.update(repo.add_party(s, state["business_id"], inv))
    if discarded:
        with SessionLocal() as s:
            repo.save_invoice(s, state["business_id"], inv, "REJECTED", invoice_id=state["invoice_id"])
        return {**say(state, f"🗑️ Discarded bill {inv.get('invoice_no')}.\nHinglish: Bill hata diya gaya."),
                "extracted_invoice": inv, "intent": "DONE", "history": ["apply_decision"]}
    return {"extracted_invoice": inv, "intent": "REVALIDATE", "history": ["apply_decision"]}


# ------------------------------------------------------------------ reconciliation, nudges, IMS
def _recon(s, bid: int, period: str) -> tuple[list[dict], list[dict]]:
    books = repo.invoices(s, bid, "PURCHASE", repo.LIVE, period)
    lines = [{**ln, "supplier_name": ln["supplier_name"]} for ln in repo.gstr2b_lines(s, bid, period)]
    return itc_reconciler.reconcile(books, lines, config.today()), lines


def not_registered(state: State, node: str) -> dict | None:
    """GST returns, ITC and IMS exist only for registered persons (CGST Act sections 16(1), 39)."""
    with SessionLocal() as s:
        if repo.business(s, state["business_id"])["scheme"] != "UNREGISTERED":
            return None
    return {**say(state, "ℹ️ Your business is not registered for GST, so there are no GST returns, ITC or IMS to handle. "
                         "I keep your bills and stock, and tell you if registration becomes due.\n"
                         "Hinglish: Aapka GST registration nahi hai, isliye return ya ITC ka kaam nahi hai."),
            "pending_approval": None, "history": [node]}


def reconcile_node(state: State) -> dict:
    if (skip := not_registered(state, "itc_reconciler")):
        return skip
    bid, period = state["business_id"], state["period"]
    with SessionLocal() as s:
        results, _ = _recon(s, bid, period)
        s.execute(delete(ReconResult).where(ReconResult.business_id == bid, ReconResult.period == period))
        s.add_all(ReconResult(business_id=bid, period=period, **r) for r in results)
        s.commit()
        parties = {p["name"]: p for p in repo.parties(s, bid)}
        biz = repo.business(s, bid)
    text = itc_reconciler.digest(results, period_label(period))
    nudges = supplier_chaser.drafts(results, parties, biz["name"])
    base = {"recon_results": results, "history": ["itc_reconciler"]}
    if not nudges:
        return {**base, **say(state, text), "pending_approval": None}
    q = {"action_type": "SUPPLIER_NUDGE", "text_en": text + f"\n\nSend WhatsApp reminders to {len(nudges)} suppliers?",
         "text_hi": "Suppliers ko reminder bhejun?",
         "options": [{"id": "SEND", "title": "Send reminders"}, {"id": "SKIP", "title": "Not now"}]}
    out = ask(state, "SUPPLIER_NUDGE", q, {"nudges": nudges, "summary": itc_reconciler.summary(results)})
    return {**base, **out, "history": ["itc_reconciler", "supplier_chaser"]}


def send_nudges(state: State) -> dict:
    d = state["decision"]
    if d["decision"] != "APPROVE":
        return {**say(state, "👍 Okay, no reminders sent.\nHinglish: Theek hai, reminder nahi bheja."), "history": ["send_nudges"]}
    with SessionLocal() as s:
        nudges = s.get(Approval, d["approval_id"]).payload["nudges"]
        biz_name = repo.business(s, state["business_id"])["name"]
    ids = []
    for n in nudges:
        tpl = config.WA_NUDGE_TEMPLATE and {"name": config.WA_NUDGE_TEMPLATE, "params": [
            n["party"], biz_name, ", ".join(n["invoices"]), f"₹{inr(n['itc'])}"]}
        ids += say(state, n["text"], to=n["phone"], meta={"kind": "supplier_nudge", "party": n["party"]},
                   template=tpl or None)["outbound_messages"]
    with SessionLocal() as s:
        repo.audit(s, state["business_id"], "system", "SUPPLIER_NUDGE_SENT", approval_id=d["approval_id"],
                   parties=[n["party"] for n in nudges], invoices=[i for n in nudges for i in n["invoices"]])
        s.commit()
    names = ", ".join(n["party"] for n in nudges)
    total = sum(n["itc"] for n in nudges)
    out = say(state, f"📤 Reminders sent to {names} for ₹{inr(total)} ITC.\nHinglish: {len(nudges)} suppliers ko reminder chala gaya.")
    return {"outbound_messages": ids + out["outbound_messages"], "history": ["send_nudges"]}


def ims_prepare(state: State) -> dict:
    with SessionLocal() as s:
        lines = {ln.id: ln for ln in s.scalars(select(Gstr2bLine).where(Gstr2bLine.business_id == state["business_id"],
                                                                        Gstr2bLine.period == state["period"]))}
    actions = [{"line_id": r["gstr2b_line_id"], "ctin": lines[r["gstr2b_line_id"]].supplier_gstin,
                "inum": lines[r["gstr2b_line_id"]].invoice_no, "action": "ACCEPT" if r["category"] == "MATCHED" else "PENDING"}
               for r in state.get("recon_results", []) if r["gstr2b_line_id"] and r["category"] in ("MATCHED", "AMOUNT_MISMATCH")
               and lines[r["gstr2b_line_id"]].ims_action in (None, "PENDING")]
    n_acc = sum(a["action"] == "ACCEPT" for a in actions)
    if not n_acc:
        return {"pending_approval": None, "history": ["ims_prepare"]}
    cutoff = deadlines.ims_cutoff(*deadlines.quarter_months(state["period"])[1])
    q = {"action_type": "IMS_PUSH", "text_en": f"🧾 Accept {n_acc} matched bills on IMS? "
                                              f"{len(actions) - n_acc} mismatch kept pending. (Act before {cutoff:%d %b})",
         "text_hi": f"IMS par {n_acc} sahi bills accept kar doon?",
         "options": [{"id": "ACCEPT", "title": "Accept on IMS"}, {"id": "SKIP", "title": "Not now"}]}
    return {**ask(state, "IMS_PUSH", q, {"actions": actions}), "history": ["ims_prepare"]}


def push_ims(state: State) -> dict:
    d = state["decision"]
    if d["decision"] != "APPROVE":
        return {**say(state, "Okay, IMS left as is."), "history": ["push_ims"]}
    with SessionLocal() as s:
        a = s.get(Approval, d["approval_id"])
        biz = repo.business(s, state["business_id"])
        res = get_adapter().push_ims_actions(biz["gstin"], a.payload["actions"])
        for act in a.payload["actions"]:
            s.get(Gstr2bLine, act["line_id"]).ims_action = act["action"]
        repo.audit(s, state["business_id"], "system", "IMS_PUSHED", approval_id=d["approval_id"], result=res)
        s.commit()
    return {**say(state, f"✅ IMS updated (mock portal): {res['accepted']} accepted, {res['pending']} pending."),
            "history": ["push_ims"]}


# ------------------------------------------------------------------ returns
def returns_node(state: State) -> dict:
    if (skip := not_registered(state, "return_preparer")):
        return skip
    bid, period = state["business_id"], state["period"]
    with SessionLocal() as s:
        biz = repo.business(s, bid)
        sales = repo.invoices(s, bid, "SALE", repo.LIVE, period)
        results, lines = _recon(s, bid, period)
        itc = return_preparer.eligible_itc(results, {ln["id"]: ln for ln in lines})
        r = return_preparer.prepare(biz, period, sales, itc, config.today())
        s.execute(delete(ReturnDraft).where(ReturnDraft.business_id == bid, ReturnDraft.period == period,
                                            ReturnDraft.status == "DRAFT"))
        drafts = [ReturnDraft(business_id=bid, period=period, type=t, json=r[k], parity_ok=r["parity_ok"],
                              net_payable=r["net_payable"], late_fee=r["late_fee"], interest=r["interest"])
                  for t, k in (("GSTR1", "gstr1"), ("GSTR3B", "gstr3b"))]
        s.add_all(drafts)
        s.commit()
        ids = [d.id for d in drafts]
    summary = {k: r[k] for k in ("parity_ok", "parity", "net_payable", "late_fee", "interest", "due_date", "output_tax", "itc")}
    q = {"action_type": "RETURN_SUBMIT",
         "text_en": f"📑 GSTR-1 and GSTR-3B for {period_label(period)} are ready for your CA. Output tax "
                    f"₹{inr(sum(r['output_tax'].values()))}, ITC ₹{inr(sum(itc.values()))}, *net payable ₹{inr(r['net_payable'])}*, "
                    f"parity {'✅' if r['parity_ok'] else '❌'}. Due {date.fromisoformat(r['due_date']):%d %b %Y}.",
         "text_hi": f"Return taiyaar hai, CA approve karenge. Net tax ₹{inr(r['net_payable'])}.",
         "options": [{"id": "SUBMIT", "title": "Submit"}, {"id": "REJECT", "title": "Send back"}]}
    out = ask(state, "RETURN_SUBMIT", q, {"draft_ids": ids, "summary": summary}, owner_buttons=False)
    return {**out, "return_drafts": {"ids": ids, **summary}, "history": ["return_preparer"]}


def submit_return(state: State) -> dict:
    d = state["decision"]
    if d["decision"] != "APPROVE":
        return {**say(state, "↩️ Your CA sent the return back for changes.\nHinglish: CA ne return wapas bheja hai."),
                "history": ["submit_return"]}
    adapter, arns = get_adapter(), {}
    with SessionLocal() as s:
        biz = repo.business(s, state["business_id"])
        for did in state["return_drafts"]["ids"]:
            dr = s.get(ReturnDraft, did)
            res = adapter.submit_return(biz["gstin"], dr.type, return_preparer.ret_period(dr.period), dr.json)
            dr.status, dr.arn = "SUBMITTED", res["arn"]
            arns[dr.type] = res["arn"]
        repo.audit(s, state["business_id"], "system", "RETURN_SUBMITTED", approval_id=d["approval_id"], arns=arns)
        s.commit()
    rd = state["return_drafts"]
    return {**say(state, f"✅ *Returns filed (MockPortal)*\nGSTR-1 ARN {arns['GSTR1']}\nGSTR-3B ARN {arns['GSTR3B']}\n"
                         f"Pay ₹{inr(rd['net_payable'])} by {date.fromisoformat(rd['due_date']):%d %b %Y}.\n"
                         f"Hinglish: Return file ho gaya (mock). ₹{inr(rd['net_payable'])} jama karna hai."),
            "history": ["submit_return"]}


# ------------------------------------------------------------------ e-way
def eway_node(state: State) -> dict:
    bid = state["business_id"]
    req = state.get("eway") or {}
    if not req.get("invoice_id"):
        vehicle, pin = eway_drafter.parse_request(state["inbound"]["text"])
        with SessionLocal() as s:
            done = {e.invoice_id for e in s.scalars(select(EwayBill))}
            cands = [i for i in repo.invoices(s, bid, "SALE", repo.LIVE) if i["id"] not in done and
                     any(x["code"] == "EWAY_REQUIRED" for x in i["validation_issues"] or [])]
        if not cands:
            return {**say(state, "No pending sale needs an e-way bill right now."), "history": ["eway_drafter"]}
        req = {"invoice_id": max(cands, key=lambda i: i["id"])["id"], "vehicle_no": vehicle, "to_pin": pin}
    with SessionLocal() as s:
        inv = s.get(Invoice, req["invoice_id"]).to_dict()
    from_pin = "141003"
    try:
        km, how = eway_drafter.distance_km(from_pin, req["to_pin"])
    except ValueError as e:
        return {**say(state, f"⚠️ {e}. Please check the PIN."), "history": ["eway_drafter"]}
    days = eway_rules.validity_days(km)
    draft = {"invoice_id": inv["id"], "invoice_no": inv["invoice_no"], "party": inv["party_name"], "value": inv["total"],
             "vehicle_no": req["vehicle_no"], "from_pin": from_pin, "to_pin": req["to_pin"], "distance_km": km,
             "distance_source": how, "validity_days": days}
    q = {"action_type": "EWAY", "text_en": f"🚚 E-way bill draft for {inv['invoice_no']} ({inv['party_name']}, ₹{inr(inv['total'])}): "
                                          f"{req['vehicle_no']}, {from_pin} → {req['to_pin']}, {km:g} km ({how}), valid {days} day(s). Generate?",
         "text_hi": f"{km:g} km, {days} din ki validity. E-way bill bana doon?",
         "options": [{"id": "GENERATE", "title": "Generate"}, {"id": "SKIP", "title": "Cancel"}]}
    return {**ask(state, "EWAY", q, {"draft": draft}), "eway": draft, "history": ["eway_drafter"]}


def generate_eway(state: State) -> dict:
    d, draft = state["decision"], state["eway"]
    if d["decision"] != "APPROVE":
        return {**say(state, "Okay, e-way bill not generated."), "history": ["generate_eway"]}
    res = get_adapter().generate_ewb(draft)
    until = eway_rules.valid_until(datetime.now(), draft["distance_km"])
    with SessionLocal() as s:
        s.add(EwayBill(invoice_id=draft["invoice_id"], vehicle_no=draft["vehicle_no"], from_pin=draft["from_pin"],
                       to_pin=draft["to_pin"], distance_km=draft["distance_km"], valid_until=until, mock_ewb_no=res["ewb_no"]))
        repo.audit(s, state["business_id"], "system", "EWAY_GENERATED", approval_id=d["approval_id"],
                   invoice_no=draft["invoice_no"], ewb_no=res["ewb_no"])
        s.commit()
    return {**say(state, f"✅ E-way bill {res['ewb_no']} (mock) for {draft['invoice_no']}, valid till {until:%d %b %Y %H:%M}.\n"
                         f"Hinglish: E-way bill ban gaya, {until:%d %b} raat 12 baje tak valid."), "history": ["generate_eway"]}


# ------------------------------------------------------------------ notices, queries, smalltalk
def load_kb_chunks() -> list[dict]:
    with SessionLocal() as s:
        return [c.to_dict() | {"effective_from": c.effective_from, "effective_to": c.effective_to}
                for c in s.scalars(select(KbChunk))]


def notice_node(state: State) -> dict:
    res = notice_explainer.explain(load_kb_chunks(), state["inbound"]["text"], config.today())
    cites = "\n".join(f"📚 {c['source']} {c['section']}" for c in res["citations"])
    return {**say(state, res["answer"] + (f"\n\n{cites}" if cites else ""), meta={"citations": res["citations"]}),
            "history": ["notice_explainer"]}


def tax_summary(bid: int, period: str) -> dict:
    with SessionLocal() as s:
        biz = repo.business(s, bid)
        sales = repo.invoices(s, bid, "SALE", repo.LIVE, period)
        results, lines = _recon(s, bid, period)
    itc = return_preparer.eligible_itc(results, {ln["id"]: ln for ln in lines})
    r = return_preparer.prepare(biz, period, sales, itc, config.today())
    name, due = deadlines.next_due(config.today(), biz["state_code"])
    return {"sales": r2(sum(x["taxable_value"] for x in sales)), "output_tax": r2(sum(r["output_tax"].values())),
            "itc": r2(sum(itc.values())), "net_payable": r["net_payable"], "next_due": name, "next_due_date": due.isoformat(),
            "itc_at_risk": itc_reconciler.summary(results)["itc_at_risk"]}


def query_node(state: State) -> dict:
    period = deadlines.period_of(config.today())
    with SessionLocal() as s:
        biz = repo.business(s, state["business_id"])
        if biz["scheme"] == "UNREGISTERED":
            sales = sum(i["total"] for i in repo.invoices(s, biz["id"], "SALE", repo.LIVE, period))
            buys = sum(i["total"] for i in repo.invoices(s, biz["id"], "PURCHASE", repo.LIVE, period))
            return {**say(state, f"📈 *{period_label(period)} so far*\nSales ₹{inr(sales)} · Purchases ₹{inr(buys)}\n"
                                 f"Not GST-registered: registration is due once turnover in a financial year crosses "
                                 f"₹20 lakh (CGST Act section 22(1)), or before any inter-State sale (section 24(i)).\n\n"
                                 f"Hinglish: Bikri ₹{inr(sales)}, khareed ₹{inr(buys)}."), "history": ["query"]}
    t = tax_summary(state["business_id"], period)
    days = (date.fromisoformat(t["next_due_date"]) - config.today()).days
    body = (f"📈 *{period_label(period)} so far*\nSales ₹{inr(t['sales'])} · Output GST ₹{inr(t['output_tax'])}\n"
            f"ITC in 2B ₹{inr(t['itc'])} · ITC at risk ₹{inr(t['itc_at_risk'])}\n*Estimated GST payable ₹{inr(t['net_payable'])}*\n"
            f"Next due: {t['next_due']} on {date.fromisoformat(t['next_due_date']):%d %b} ({days} days)\n\n"
            f"Hinglish: Abhi tak ₹{inr(t['net_payable'])} GST banta hai. Agli date {date.fromisoformat(t['next_due_date']):%d %b}.")
    return {**say(state, body), "history": ["query"]}


def smalltalk_node(state: State) -> dict:
    return {**say(state, "🙏 Namaste! Send me a bill photo, PDF or a voice note and I'll log it. "
                         "I can also check your ITC and explain GST notices.\n"
                         "Hinglish: Bill ki photo ya voice note bhejiye, main ledger mein daal dunga.",
                  [{"id": "cmd:digest", "title": "IMS digest"}, {"id": "cmd:summary", "title": "Tax summary"}]),
            "history": ["smalltalk"]}


# ------------------------------------------------------------------ wiring
def after_router(state: State) -> str:
    return {"LOG_INVOICE": "intake", "RECON": "itc_reconciler", "RETURNS": "return_preparer", "EWAY_REQUEST": "eway_drafter",
            "EWAY": "eway_drafter", "NOTICE": "notice_explainer", "QUERY": "query"}.get(state["intent"], "smalltalk")


def paused_or(next_node: str):
    return lambda state: "await_approval" if state.get("pending_approval") else next_node


def after_await(state: State) -> str:
    return {"CLARIFY": "apply_decision", "RATE_FIX": "apply_decision", "SUPPLIER_NUDGE": "send_nudges",
            "IMS_PUSH": "push_ims", "RETURN_SUBMIT": "submit_return", "EWAY": "generate_eway"}[state["pending_approval"]["action_type"]]


def build_graph(checkpointer):
    g = StateGraph(State)
    for name, fn in [("router", router), ("intake", intake_node), ("validator", validate_node),
                     ("await_approval", await_approval), ("apply_decision", apply_decision),
                     ("itc_reconciler", reconcile_node), ("send_nudges", send_nudges), ("ims_prepare", ims_prepare),
                     ("push_ims", push_ims), ("return_preparer", returns_node), ("submit_return", submit_return),
                     ("eway_drafter", eway_node), ("generate_eway", generate_eway), ("notice_explainer", notice_node),
                     ("query", query_node), ("smalltalk", smalltalk_node)]:
        g.add_node(name, fn)
    g.add_edge(START, "router")
    g.add_conditional_edges("router", after_router)
    g.add_conditional_edges("intake", lambda s: END if s.get("intent") == "FAILED" else "validator")
    g.add_conditional_edges("validator", paused_or(END))
    g.add_conditional_edges("await_approval", after_await)
    g.add_conditional_edges("apply_decision", lambda s: END if s.get("intent") == "DONE" else "validator")
    g.add_conditional_edges("itc_reconciler", paused_or("ims_prepare"))
    g.add_edge("send_nudges", "ims_prepare")
    g.add_conditional_edges("ims_prepare", paused_or(END))
    g.add_conditional_edges("return_preparer", paused_or(END))
    g.add_conditional_edges("eway_drafter", paused_or(END))
    for n in ("push_ims", "submit_return", "generate_eway", "notice_explainer", "query", "smalltalk"):
        g.add_edge(n, END)
    return g.compile(checkpointer=checkpointer)


def make_checkpointer():
    if config.DATABASE_URL.startswith("sqlite"):
        import sqlite3

        from langgraph.checkpoint.sqlite import SqliteSaver

        saver = SqliteSaver(sqlite3.connect(config.RUNTIME_DIR / "checkpoints.db", check_same_thread=False))
        saver.setup()
        return saver
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg import Connection
    from psycopg.rows import dict_row

    url = config.DATABASE_URL.replace("postgresql+psycopg://", "postgresql://")
    saver = PostgresSaver(Connection.connect(url, autocommit=True, prepare_threshold=0, row_factory=dict_row))
    saver.setup()
    return saver


_lock = threading.Lock()  # ponytail: one graph step at a time; per-thread locks if concurrent owners matter
_graph = None


def graph():
    global _graph
    if _graph is None:
        _graph = build_graph(make_checkpointer())
    return _graph


def reset_checkpoints() -> None:
    global _graph
    with _lock:
        cp = graph().checkpointer
        if hasattr(cp, "conn") and config.DATABASE_URL.startswith("sqlite"):
            for t in ("checkpoints", "writes"):
                cp.conn.execute(f"DELETE FROM {t}")
            cp.conn.commit()
        else:
            with cp.conn.cursor() as cur:
                for t in ("checkpoints", "checkpoint_writes", "checkpoint_blobs"):
                    cur.execute(f"DELETE FROM {t}")


def _invoke(thread_id: str, payload) -> dict:
    token = thread_id_var.set(thread_id)
    try:
        with _lock:
            graph().invoke(payload, {"configurable": {"thread_id": thread_id}})
        return trace(thread_id)
    finally:
        thread_id_var.reset(token)


def start(business_id: int, message_id: str, inbound: dict) -> dict:
    return _invoke(f"{business_id}:{message_id}", {"business_id": business_id, "inbound": inbound, "history": []})


def start_job(business_id: int, job: str, period: str | None = None, **extra) -> dict:
    period = period or deadlines.period_of(config.today())
    tid = f"{business_id}:{period}:{job.lower()}:{int(time.time() * 1000)}"
    return {"thread_id": tid, **_invoke(tid, {"business_id": business_id, "job": job, "period": period, "history": [], **extra})}


def resume(approval_id: int, decision: str, choice: str | None, decided_by: str) -> dict:
    with SessionLocal() as s:
        a = s.get(Approval, approval_id)
        if a is None or a.status != "PENDING":
            return {"ignored": True, "reason": "approval not pending"}
        a.status = "APPROVED" if decision == "APPROVE" else "REJECTED"
        a.decided_by, a.decided_at = decided_by, datetime.now()
        s.add(MessageLog(business_id=a.business_id, direction="IN", channel="PORTAL" if decided_by.startswith("ca") else "SYSTEM",
                         body=f"[{a.status}] {a.action_type} #{a.id} by {decided_by} ({choice})",
                         meta={"approval_id": a.id, "kind": "decision"}))
        repo.audit(s, a.business_id, decided_by, f"{a.action_type}_{a.status}", approval_id=a.id, choice=choice)
        s.commit()
        tid = a.thread_id
    event("resume", approval_id=approval_id, decision=decision, choice=choice, decided_by=decided_by)
    return _invoke(tid, Command(resume={"approval_id": approval_id, "decision": decision, "choice": choice}))


def trace(thread_id: str) -> dict:
    st = graph().get_state({"configurable": {"thread_id": thread_id}})
    interrupts = [i.value for t in st.tasks for i in t.interrupts]
    return {"thread_id": thread_id, "path": st.values.get("history", []), "next": list(st.next),
            "paused": bool(interrupts), "interrupts": interrupts}
