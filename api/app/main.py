import json
import os
from contextlib import asynccontextmanager
from datetime import date

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select

from app import accounts, auth, config
from app.agents import itc_reconciler, notice_explainer, tds_mapper
from app.channels import simulator, twilio, whatsapp
from app.db import repo
from app.db.models import Approval, Business, EwayBill, Invoice, ReconResult, ReturnDraft
from app.db.session import get_db, init_db
from app.graph import build
from app.rules import deadlines


@asynccontextmanager
async def lifespan(_):
    init_db()
    sched = None
    if os.getenv("ENABLE_SCHEDULER", "1") == "1":
        from apscheduler.schedulers.background import BackgroundScheduler

        def weekly_digest():
            from app.db.session import SessionLocal

            with SessionLocal() as s:
                for b in s.scalars(select(Business).where(Business.scheme != "UNREGISTERED")):
                    build.start_job(b.id, "RECON")

        sched = BackgroundScheduler()
        sched.add_job(weekly_digest, "cron", day_of_week="mon", hour=9, minute=0)
        sched.start()
    yield
    if sched:
        sched.shutdown(wait=False)


app = FastAPI(title="Anuviddhi API", lifespan=lifespan)
app.middleware("http")(auth.middleware)  # registered before CORS so CORS wraps it and 401s still carry CORS headers
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])
app.include_router(whatsapp.router)
app.include_router(twilio.router)
app.include_router(simulator.router)
app.include_router(accounts.router)


@app.get("/health")
def health():
    return {"ok": True, "demo_mode": config.DEMO_MODE, "today": config.today().isoformat()}


@app.get("/setup/status")
def setup_status():
    """What is configured for a live end-to-end run (never returns secret values)."""
    import shutil

    c = config
    vision = {"anthropic": bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN")),
              "gemini": bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))}
    text_ok = {**vision, "lyzr": bool(c.LYZR_API_KEY and c.LYZR_AGENT_ID)}
    asr_ok = {"sarvam": bool(c.SARVAM_API_KEY), "whisper": bool(c.OPENAI_API_KEY), "local": True}
    checks = {
        "demo_mode": c.DEMO_MODE,
        "vision_llm": {"provider": c.LLM_PROVIDER, "model": c.LLM_MODEL if c.LLM_PROVIDER == "anthropic" else c.GEMINI_MODEL,
                       "ok": vision.get(c.LLM_PROVIDER, False)},
        "text_llm": {"provider": c.LLM_TEXT_PROVIDER, "ok": text_ok.get(c.LLM_TEXT_PROVIDER, False)},
        "asr": {"provider": c.ASR_PROVIDER, "ok": asr_ok.get(c.ASR_PROVIDER, False), "ffmpeg": bool(shutil.which("ffmpeg"))},
        "whatsapp": {"ok": bool(c.WA_TOKEN and c.WA_PHONE_NUMBER_ID), "signature_check": bool(c.WA_APP_SECRET),
                     "verify_token_set": c.WA_VERIFY_TOKEN != "anuviddhi-verify", "nudge_template": c.WA_NUDGE_TEMPLATE or None,
                     "webhook_path": "/webhooks/whatsapp"},
        "phones": {"owner": c.OWNER_PHONE or "(seeded fake number: set OWNER_PHONE)",
                   "supplier_nudges_to": c.NUDGE_TEST_PHONE or "(seeded fake supplier numbers: set NUDGE_TEST_PHONE)"},
    }
    live = checks["vision_llm"]["ok"] and checks["text_llm"]["ok"] and checks["asr"]["ok"]
    checks["ready"] = {"offline_demo": True, "online_ai": live, "live_whatsapp": live and checks["whatsapp"]["ok"]
                       and bool(c.OWNER_PHONE) and c.DEMO_MODE == "online"}
    return checks


@app.post("/demo/reset")
def demo_reset():
    from app.seed import reset

    return reset()


@app.get("/media/{path:path}")
def media(path: str):
    p = build.media_path(path)
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p)


def _biz(db, business_id: int) -> Business:
    b = db.get(Business, business_id)
    if not b:
        raise HTTPException(404, "business not found")
    return b


@app.get("/businesses")
def businesses(request: Request, db=Depends(get_db)):
    return [b.to_dict() for b in db.scalars(select(Business).where(Business.id.in_(request.state.allowed)))]


@app.get("/ca/clients")
def ca_clients(request: Request, db=Depends(get_db)):
    """The CA's practice view: every client's period at a glance, worst first."""
    period = deadlines.period_of(config.today())
    out = []
    for b in db.scalars(select(Business).where(Business.id.in_(request.state.allowed)).order_by(Business.name)):
        invs = repo.invoices(db, b.id, period=period)
        row = {"business": b.to_dict(), "invoices": len(invs),
               "needs_attention": sum(i["status"] in ("NEEDS_CLARIFICATION", "DRAFT") for i in invs),
               "pending_approvals": len(db.scalars(select(Approval).where(Approval.business_id == b.id,
                                                                          Approval.status == "PENDING")).all())}
        if b.scheme == "REGULAR":
            t = build.tax_summary(b.id, period)
            row.update({k: t[k] for k in ("itc_at_risk", "net_payable", "next_due", "next_due_date")})
            drafts = db.scalars(select(ReturnDraft).where(ReturnDraft.business_id == b.id, ReturnDraft.period == period)).all()
            row["returns"] = "SUBMITTED" if any(d.status == "SUBMITTED" for d in drafts) else "DRAFT" if drafts else "NOT_STARTED"
        out.append(row)
    out.sort(key=lambda r: (-r["pending_approvals"] - r["needs_attention"], -(r.get("itc_at_risk") or 0)))
    return {"period": period, "period_label": build.period_label(period), "clients": out}


@app.get("/businesses/{business_id}/ledger")
def ledger(business_id: int, period: str | None = None, db=Depends(get_db)):
    _biz(db, business_id)
    period = period or deadlines.period_of(config.today())
    return {"period": period, "invoices": repo.invoices(db, business_id, period=period)}


@app.get("/businesses/{business_id}/dashboard")
def dashboard(business_id: int, period: str | None = None, db=Depends(get_db)):
    b = _biz(db, business_id)
    period = period or deadlines.period_of(config.today())
    invs = repo.invoices(db, business_id, period=period)
    if b.scheme == "UNREGISTERED":  # no GST: show trade totals instead of tax
        live = [i for i in invs if i["status"] in repo.LIVE]
        return {"business": b.to_dict(), "period": period, "period_label": build.period_label(period),
                "today": config.today().isoformat(), "invoices": len(invs),
                "needs_attention": sum(i["status"] in ("NEEDS_CLARIFICATION", "DRAFT") for i in invs),
                "sales_total": sum(i["total"] for i in live if i["direction"] == "SALE"),
                "purchases_total": sum(i["total"] for i in live if i["direction"] == "PURCHASE"),
                "annual_turnover": b.annual_turnover, "registration_limit": accounts.REGISTRATION_TURNOVER,
                "due_dates": {}, "pending_approvals": 0}
    t = build.tax_summary(business_id, period)
    return {"business": b.to_dict(), "period": period, "period_label": build.period_label(period), "today": config.today().isoformat(),
            "invoices": len(invs), "needs_attention": sum(i["status"] in ("NEEDS_CLARIFICATION", "DRAFT") for i in invs),
            "itc_available": t["itc"], "itc_at_risk": t["itc_at_risk"], "net_payable": t["net_payable"],
            "output_tax": t["output_tax"], "sales": t["sales"], "next_due": t["next_due"], "next_due_date": t["next_due_date"],
            "due_dates": {k: v.isoformat() for k, v in deadlines.due_dates(period, b.state_code).items()},
            "pending_approvals": len(db.scalars(select(Approval).where(Approval.business_id == business_id,
                                                                       Approval.status == "PENDING")).all())}


@app.get("/invoices/{invoice_id}")
def invoice(invoice_id: int, request: Request, db=Depends(get_db)):
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(404)
    auth.owns(request, inv.business_id)
    ewb = db.scalars(select(EwayBill).where(EwayBill.invoice_id == invoice_id)).first()
    return {**inv.to_dict(), "eway_bill": ewb and ewb.to_dict()}


@app.get("/approvals")
def approvals(request: Request, status: str | None = None, business_id: int | None = None, db=Depends(get_db)):
    q = select(Approval).where(Approval.business_id.in_(request.state.allowed)).order_by(Approval.id.desc())
    if business_id:
        q = q.where(Approval.business_id == business_id)
    if status:
        q = q.where(Approval.status == status)
    return [a.to_dict() for a in db.scalars(q)]


@app.get("/approvals/{approval_id}/trace")
def approval_trace(approval_id: int, request: Request, db=Depends(get_db)):
    a = db.get(Approval, approval_id)
    if not a:
        raise HTTPException(404)
    auth.owns(request, a.business_id)
    return build.trace(a.thread_id)


class Decision(BaseModel):
    decision: str  # APPROVE | REJECT
    choice: str | None = None
    decided_by: str = "ca:portal"


@app.post("/approvals/{approval_id}/decide")
def decide(approval_id: int, d: Decision, request: Request, db=Depends(get_db)):
    if d.decision not in ("APPROVE", "REJECT"):
        raise HTTPException(422, "decision must be APPROVE or REJECT")
    a = db.get(Approval, approval_id)
    if not a:
        raise HTTPException(404)
    auth.owns(request, a.business_id)
    kind, uid = request.state.who  # who decided comes from the login, not from the request body
    return build.resume(approval_id, d.decision, d.choice, f"ca:{uid}" if kind == "ca" else "owner:portal")


@app.post("/recon/{business_id}/{period}/run")
def recon_run(business_id: int, period: str):
    t = build.start_job(business_id, "RECON", period)
    return {**t, **recon_get(business_id, period)}


@app.get("/recon/{business_id}/{period}")
def recon_get(business_id: int, period: str):
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        rows = [r.to_dict() for r in db.scalars(select(ReconResult).where(ReconResult.business_id == business_id,
                                                                          ReconResult.period == period))]
    return {"period": period, "results": rows, "summary": itc_reconciler.summary(rows) if rows else None}


@app.post("/returns/{business_id}/{period}/prepare")
def returns_prepare(business_id: int, period: str):
    t = build.start_job(business_id, "RETURNS", period)
    return {**t, **returns_get(business_id, period)}


@app.get("/returns/{business_id}/{period}")
def returns_get(business_id: int, period: str):
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        rows = db.scalars(select(ReturnDraft).where(ReturnDraft.business_id == business_id, ReturnDraft.period == period)
                          .order_by(ReturnDraft.id.desc())).all()
        latest = {}
        for r in rows:
            latest.setdefault(r.type, r.to_dict())
        pending = db.scalars(select(Approval).where(Approval.business_id == business_id, Approval.action_type == "RETURN_SUBMIT",
                                                    Approval.status == "PENDING").order_by(Approval.id.desc())).first()
    return {"period": period, "drafts": latest, "pending_approval": pending and pending.to_dict(),
            "summary": pending.payload["summary"] if pending else None}


class EwayReq(BaseModel):
    vehicle_no: str
    to_pin: str


@app.post("/eway/{invoice_id}/draft")
def eway_draft(invoice_id: int, req: EwayReq, request: Request, db=Depends(get_db)):
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(404)
    auth.owns(request, inv.business_id)
    return build.start_job(inv.business_id, "EWAY", eway={"invoice_id": invoice_id, "vehicle_no": req.vehicle_no.upper().replace(" ", ""),
                                                          "to_pin": req.to_pin})


@app.get("/eway")
def eway_list(request: Request, business_id: int | None = None, db=Depends(get_db)):
    q = (select(EwayBill).join(Invoice, Invoice.id == EwayBill.invoice_id)
         .where(Invoice.business_id.in_(request.state.allowed)).order_by(EwayBill.id.desc()))
    if business_id:
        q = q.where(Invoice.business_id == business_id)
    return [e.to_dict() for e in db.scalars(q)]


class NoticeReq(BaseModel):
    text: str
    txn_date: date | None = None


@app.post("/notices/explain")
def notices_explain(req: NoticeReq):
    return notice_explainer.explain(build.load_kb_chunks(), req.text, req.txn_date or config.today())


@app.get("/tds/{business_id}")
def tds(business_id: int, period: str | None = None, db=Depends(get_db)):
    period = period or deadlines.period_of(config.today())
    return tds_mapper.map_invoices(repo.invoices(db, business_id, "PURCHASE", repo.LIVE, period))


@app.get("/eval/report")
def eval_report():
    from app.eval.run_eval import OUT as p

    if not p.exists():
        raise HTTPException(404, "Run `make eval` first")
    return json.loads(p.read_text())
