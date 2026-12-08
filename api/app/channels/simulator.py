"""Web WhatsApp simulator: same normalised inbound contract as the WhatsApp webhook."""
import json
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app import config
from app.db.models import Business, MessageLog
from app.db.session import get_db

from . import handle_inbound

router = APIRouter(prefix="/simulator", tags=["simulator"])
ALLOWED = {".png", ".jpg", ".jpeg", ".webp", ".pdf", ".ogg", ".oga", ".mp3", ".wav", ".m4a", ".webm"}


class Inbound(BaseModel):
    type: str = "text"  # text | image | document | audio | button
    text: str | None = None
    media_uri: str | None = None
    media_type: str | None = None
    filename: str | None = None
    button_id: str | None = None
    button_title: str | None = None
    message_id: str | None = None
    from_: str | None = Field(None, alias="from")
    business_id: int | None = None  # the logged-in owner; the chat talks as that business
    model_config = ConfigDict(populate_by_name=True)


@router.post("/inbound")
def inbound(msg: Inbound, background: BackgroundTasks, request: Request, db=Depends(get_db)):
    bid = msg.business_id or min(request.state.allowed, default=None)
    biz = bid and db.get(Business, bid)
    if not biz:
        raise HTTPException(409, "No business yet: POST /demo/reset first")
    if biz.id not in request.state.allowed:
        raise HTTPException(403, "Not your business.")
    norm = {**msg.model_dump(exclude={"from_", "business_id"}), "channel": "SIMULATOR", "from": msg.from_ or biz.phone,
            "message_id": msg.message_id or f"sim-{uuid.uuid4().hex[:12]}"}
    background.add_task(handle_inbound, norm)
    return {"accepted": True, "message_id": norm["message_id"]}


@router.post("/upload")
async def upload(file: UploadFile):
    ext = "." + (file.filename or "x").rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED:
        raise HTTPException(400, f"unsupported file type {ext}")
    data = await file.read()
    if len(data) > 16 * 1024 * 1024:
        raise HTTPException(413, "file too large")
    path = config.MEDIA_DIR / f"sim_{uuid.uuid4().hex[:10]}{ext}"
    path.write_bytes(data)
    kind = "document" if ext == ".pdf" else "audio" if ext in (".ogg", ".oga", ".mp3", ".wav", ".m4a", ".webm") else "image"
    return {"media_uri": "runtime/" + str(path.relative_to(config.RUNTIME_DIR)), "type": kind, "filename": file.filename}


@router.get("/samples")
def samples():
    ds = json.loads((config.SEED_DIR / "dataset.json").read_text())
    label = {"F1": "Cement billed at 28% after GST 2.0", "F2,F3": "Invalid GSTIN + duplicate", "F4": "Inter-state billed CGST+SGST",
             "F5": "Smudged handwritten receipt"}
    out = [{"label": f"🎤 {v['transcript']}", "media_uri": v["file"], "type": "audio", "filename": v["file"].split("/")[-1],
            "group": "voice"} for v in ds["voice"]]
    out += [{"label": f"🧾 {d['planted']}: {label[d['planted']]}", "media_uri": d["file"],
             "type": "document" if d["file"].endswith(".pdf") else "image", "filename": d["file"].split("/")[-1],
             "group": "demo"} for d in ds["demo"]]
    out += [{"label": f"📄 {i['invoice_no']} ({i['style']})", "media_uri": i["file"],
             "type": "document" if i["file"].endswith(".pdf") else "image", "filename": i["file"].split("/")[-1],
             "group": "ledger"} for i in ds["invoices"][:8]]
    return out


@router.get("/outbound")
def outbound(request: Request, since: int = 0, business_id: int | None = None, db=Depends(get_db)):
    if since and since > (db.scalar(select(func.max(MessageLog.id))) or 0):
        since = 0  # DB was reset under the client: resend everything (client sees ids restart and clears)
    q = select(MessageLog).where(MessageLog.id > since, MessageLog.business_id.in_(request.state.allowed))
    if business_id:
        q = q.where(MessageLog.business_id == business_id)
    rows = db.scalars(q.order_by(MessageLog.id)).all()
    return [r.to_dict() for r in rows]
