"""WhatsApp via the Twilio Sandbox: no Meta business verification needed, good for demos.
Same normalised inbound contract as whatsapp.py (channel stays "WHATSAPP" so every owner flow works unchanged).
The sandbox has no tap-buttons, so buttons go out as a numbered list and a reply of "1"/"2"/"3" maps back.
Note: new "Twilio Trial" senders reject free-text replies (21654 ContentSid Required); an upgraded account is needed."""
import base64
import hashlib
import hmac
import mimetypes
from urllib.parse import parse_qsl

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from sqlalchemy import select

from app import config
from app.db.models import MessageLog
from app.db.session import SessionLocal

from . import handle_inbound

router = APIRouter(prefix="/webhooks/twilio", tags=["twilio"])
API = "https://api.twilio.com/2010-04-01/Accounts"


def enabled() -> bool:
    return bool(config.TWILIO_ACCOUNT_SID and config.TWILIO_AUTH_TOKEN)


def _auth() -> tuple[str, str]:
    return config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN


def signature(url: str, params: dict, token: str) -> str:
    """Twilio's X-Twilio-Signature: base64(HMAC-SHA1(token, url + k1v1k2v2... sorted by key))."""
    data = url + "".join(k + params[k] for k in sorted(params))
    return base64.b64encode(hmac.new(token.encode(), data.encode(), hashlib.sha1).digest()).decode()


def _download(url: str, mime: str, sid: str) -> str:
    data = httpx.get(url, auth=_auth(), follow_redirects=True, timeout=60).content
    ext = mimetypes.guess_extension(mime.split(";")[0]) or ".bin"
    path = config.MEDIA_DIR / f"tw_{sid}{ext}"
    path.write_bytes(data)
    return "runtime/" + str(path.relative_to(config.RUNTIME_DIR))


def _last_buttons(phone: str) -> list[dict]:
    with SessionLocal() as s:
        row = s.scalars(select(MessageLog).where(MessageLog.direction == "OUT", MessageLog.to_phone == phone,
                                                 MessageLog.buttons.is_not(None)).order_by(MessageLog.id.desc())).first()
        return row.buttons or [] if row else []


def normalize(p: dict) -> dict:
    sid = p.get("MessageSid", "")
    out = {"channel": "WHATSAPP", "from": p.get("From", "").removeprefix("whatsapp:"), "message_id": sid,
           "type": "text", "text": p.get("Body") or None}
    if int(p.get("NumMedia", "0") or 0):
        mime = p.get("MediaContentType0", "")
        kind = "image" if mime.startswith("image/") else "audio" if mime.startswith("audio/") else "document"
        out.update(type=kind, media_url=p["MediaUrl0"], media_type=mime,
                   filename=f"{kind}{mimetypes.guess_extension(mime.split(';')[0]) or ''}")
    elif (out["text"] or "").strip().isdigit():  # "2" -> second button of the last menu we sent this phone
        n, buttons = int(out["text"].strip()), _last_buttons(out["from"])
        if 1 <= n <= len(buttons):
            out.update(type="button", button_id=buttons[n - 1]["id"], button_title=buttons[n - 1]["title"])
    return out


def _process(msg: dict) -> None:
    if msg.get("media_url"):
        msg["media_uri"] = _download(msg.pop("media_url"), msg["media_type"], msg["message_id"])
    handle_inbound(msg)


@router.post("")
async def inbound(request: Request, background: BackgroundTasks):
    params = dict(parse_qsl((await request.body()).decode()))
    # ngrok keeps the public Host header; Twilio signs the public https URL it called
    url = f"https://{request.headers.get('host')}{request.url.path}"
    if not hmac.compare_digest(request.headers.get("X-Twilio-Signature", ""),
                               signature(url, params, config.TWILIO_AUTH_TOKEN)):
        raise HTTPException(401, "bad signature")
    background.add_task(_process, normalize(params))
    return Response("<Response/>", media_type="text/xml")  # empty TwiML: we reply via the REST API


def send(to: str, body: str, buttons: list[dict] | None = None) -> str:
    if buttons:
        body += "\n\n" + "\n".join(f"{i}. {b['title']}" for i, b in enumerate(buttons[:9], 1)) + \
                "\n_Reply with the number / Number bhejiye_"
    r = httpx.post(f"{API}/{config.TWILIO_ACCOUNT_SID}/Messages.json", auth=_auth(), timeout=30,
                   data={"From": f"whatsapp:{config.TWILIO_WHATSAPP_FROM}", "To": f"whatsapp:{to}", "Body": body[:1600]})
    if r.status_code >= 400:
        raise RuntimeError(f"Twilio {r.status_code}: {r.text[:300]}")
    return r.json()["sid"]


if __name__ == "__main__":  # self-check against Twilio's documented example signature
    ex = {"CallSid": "CA1234567890ABCDE", "Caller": "+12349013030", "Digits": "1234", "From": "+12349013030",
          "To": "+18005551212"}
    assert signature("https://mycompany.com/myapp.php?foo=1&bar=2", ex, "12345") == "0/KCTR6DLpKmkAf8muzZqo1nDgQ="
    print("ok")
