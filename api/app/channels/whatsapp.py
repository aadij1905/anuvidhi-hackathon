"""WhatsApp Cloud API: webhook verify, inbound parsing (text, image, document, audio, button replies),
media download, outbound text + interactive reply buttons."""
import hashlib
import hmac
import mimetypes

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, Response

from app import config

from . import handle_inbound

router = APIRouter(prefix="/webhooks/whatsapp", tags=["whatsapp"])


def _auth() -> dict:
    return {"Authorization": f"Bearer {config.WA_TOKEN}"}


@router.get("")
def verify(mode: str = Query(alias="hub.mode", default=""), token: str = Query(alias="hub.verify_token", default=""),
           challenge: str = Query(alias="hub.challenge", default="")):
    if mode == "subscribe" and token == config.WA_VERIFY_TOKEN:
        return Response(challenge, media_type="text/plain")
    raise HTTPException(403, "verification failed")


def download_media(media_id: str) -> tuple[str, str]:
    meta = httpx.get(f"{config.WA_GRAPH_URL}/{media_id}", headers=_auth(), timeout=30).json()
    data = httpx.get(meta["url"], headers=_auth(), timeout=60).content
    ext = mimetypes.guess_extension(meta.get("mime_type", "").split(";")[0]) or ".bin"
    path = config.MEDIA_DIR / f"wa_{media_id}{ext}"
    path.write_bytes(data)
    return "runtime/" + str(path.relative_to(config.RUNTIME_DIR)), meta.get("mime_type", "")


def normalize(m: dict) -> dict:
    out = {"channel": "WHATSAPP", "from": "+" + m["from"].lstrip("+"), "message_id": m["id"], "type": m["type"]}
    t = m["type"]
    if t == "text":
        out["text"] = m["text"]["body"]
    elif t in ("image", "document", "audio"):
        out["media_id"] = m[t]["id"]
        out["filename"] = m[t].get("filename") or f"{t}.{'ogg' if t == 'audio' else 'jpg'}"
        out["text"] = m[t].get("caption")
    elif t == "interactive" and m["interactive"]["type"] == "button_reply":
        br = m["interactive"]["button_reply"]
        out.update(type="button", button_id=br["id"], button_title=br["title"])
    elif t == "button":  # template quick-reply
        out.update(type="button", button_id=m["button"].get("payload"), button_title=m["button"].get("text"))
    return out


def _process(msg: dict) -> None:
    if msg.get("media_id"):
        msg["media_uri"], msg["media_type"] = download_media(msg.pop("media_id"))
    handle_inbound(msg)


@router.post("")
async def inbound(request: Request, background: BackgroundTasks):
    raw = await request.body()
    if config.WA_APP_SECRET:
        sig = request.headers.get("X-Hub-Signature-256", "")
        good = "sha256=" + hmac.new(config.WA_APP_SECRET.encode(), raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, good):
            raise HTTPException(401, "bad signature")
    body = await request.json()
    for entry in body.get("entry", []):
        for change in entry.get("changes", []):
            for s in change.get("value", {}).get("statuses", []):  # delivery receipts; failures carry Meta's reason
                print(f"WA status {s.get('status')} to={s.get('recipient_id')} errors={s.get('errors')}", flush=True)
            for m in change.get("value", {}).get("messages", []):
                background.add_task(_process, normalize(m))  # ack fast; dedupe by message id happens in handle_inbound
    return {"ok": True}


def _post(to: str, payload: dict) -> str:
    r = httpx.post(f"{config.WA_GRAPH_URL}/{config.WA_PHONE_NUMBER_ID}/messages", headers=_auth(), timeout=30,
                   json={"messaging_product": "whatsapp", "to": to.lstrip("+"), **payload})
    if r.status_code >= 400:  # surface Meta's reason (e.g. 131047: outside the 24h window -> needs a template)
        raise RuntimeError(f"WhatsApp {r.status_code}: {r.text[:300]}")
    return r.json()["messages"][0]["id"]


def send(to: str, body: str, buttons: list[dict] | None = None) -> str:
    """Interactive reply buttons: max 3, title <= 20 chars, body <= 1024 chars. A longer body goes out as a
    plain text message first, then the buttons under a short prompt, so nothing is cut off."""
    if not buttons:
        return _post(to, {"type": "text", "text": {"body": body[:4096]}})
    if len(body) > 1024:
        _post(to, {"type": "text", "text": {"body": body[:4096]}})
        body = "👇 Choose one / Ek chuniye"
    return _post(to, {"type": "interactive", "interactive": {
        "type": "button", "body": {"text": body},
        "action": {"buttons": [{"type": "reply", "reply": {"id": b["id"][:256], "title": b["title"][:20]}}
                               for b in buttons[:3]]}}})


def send_template(to: str, name: str, params: list[str]) -> str:
    """Business-initiated message (outside the 24h window) using a template approved in WhatsApp Manager."""
    return _post(to, {"type": "template", "template": {
        "name": name, "language": {"code": config.WA_TEMPLATE_LANG},
        "components": [{"type": "body", "parameters": [{"type": "text", "text": p[:1000]} for p in params]}]}})
