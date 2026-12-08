"""Channel-agnostic messaging. WhatsApp and the web simulator both normalise inbound messages to:
{channel, from, message_id, type: text|image|document|audio|button, text, media_uri, media_type, filename, button_id}
and replies go out through send(), which logs every message and delivers to WhatsApp when configured."""
from sqlalchemy import select

from app import config
from app.db.models import Business, MessageLog
from app.db.session import SessionLocal
from app.obs import event


def owner_channel(s, business_id: int) -> str:
    last = s.scalars(select(MessageLog).where(MessageLog.business_id == business_id, MessageLog.direction == "IN",
                                              MessageLog.channel.in_(("WHATSAPP", "SIMULATOR"))).order_by(MessageLog.id.desc())).first()
    return last.channel if last else "SIMULATOR"


def send(business_id: int, body: str, buttons: list[dict] | None = None, to: str | None = None,
         meta: dict | None = None, channel: str | None = None, template: dict | None = None) -> int:
    """template={"name", "params"}: on WhatsApp, deliver as that approved template (needed to message a supplier
    who hasn't written to us in the last 24 hours); the log and simulator still show the full `body`."""
    with SessionLocal() as s:
        biz = s.get(Business, business_id)
        channel = channel or owner_channel(s, business_id)
        to = to or biz.phone
        wa_id = None
        if channel == "WHATSAPP" and (config.WA_TOKEN or config.TWILIO_ACCOUNT_SID):
            from . import twilio, whatsapp

            try:
                if twilio.enabled():  # Twilio sandbox wins when configured (no Meta verification needed)
                    wa_id = twilio.send(to, body, buttons)
                else:
                    wa_id = whatsapp.send_template(to, template["name"], template["params"]) if template \
                        else whatsapp.send(to, body, buttons)
            except Exception as e:  # delivery failure must not lose the log line
                event("wa_send_failed", error=str(e))
                meta = {**(meta or {}), "delivery_error": str(e)}
        row = MessageLog(business_id=business_id, direction="OUT", channel=channel, to_phone=to, body=body,
                         buttons=buttons, meta=meta, wa_message_id=wa_id)
        s.add(row)
        s.commit()
        return row.id


def log_inbound(s, business_id: int | None, msg: dict) -> bool:
    """Returns False if this message id was already seen (idempotent webhook handling)."""
    if msg.get("message_id") and s.scalars(select(MessageLog).where(MessageLog.wa_message_id == msg["message_id"])).first():
        return False
    body = msg.get("text") or (f"[button] {msg.get('button_title') or msg.get('button_id')}" if msg.get("button_id") else None)
    s.add(MessageLog(business_id=business_id, direction="IN", channel=msg["channel"], to_phone=msg.get("from"),
                     body=body, media_uri=msg.get("media_uri"), wa_message_id=msg.get("message_id"),
                     meta={"type": msg.get("type"), "filename": msg.get("filename")}))
    s.commit()
    return True


def handle_inbound(msg: dict) -> None:
    """Entry point for both channels (runs in a background task)."""
    from app.graph import build

    with SessionLocal() as s:
        biz = s.scalars(select(Business).where(Business.phone == msg.get("from"))).first()
        if biz is None and msg["channel"] != "WHATSAPP":  # ponytail: simulator talks as the single demo tenant
            biz = s.scalars(select(Business).order_by(Business.id)).first()
        if biz is None:  # a supplier or stranger writing to the bot: acknowledge, never run owner flows
            first = s.scalars(select(Business).order_by(Business.id)).first()
            if first and log_inbound(s, None, msg):
                send(first.id, "🙏 Thanks, message received. This number is the GST assistant for registered shop "
                               "owners.\nHinglish: Dhanyavaad, aapka message mil gaya.", to=msg["from"], channel=msg["channel"],
                     meta={"kind": "stranger_ack"})
            return
        if not log_inbound(s, biz.id, msg):
            return
        business_id = biz.id
    bid = msg.get("button_id") or ""
    if bid.startswith("ap:"):
        _, approval_id, choice = bid.split(":", 2)
        build.resume(int(approval_id), "REJECT" if choice in ("SKIP", "NO") else "APPROVE", choice,
                     decided_by=f"owner:{msg.get('from')}")
    elif bid.startswith("eway:"):
        send(business_id, "🚚 Send the vehicle number and destination PIN, e.g. *PB10AB1234 132103*\n"
                          "Hinglish: Gaadi number aur jahan maal ja raha hai uska PIN bhejiye.")
    elif bid == "cmd:digest":
        build.start_job(business_id, "RECON")
    elif bid == "cmd:summary":
        build.start(business_id, msg["message_id"], {**msg, "type": "text", "text": "tax summary"})
    else:
        build.start(business_id, msg["message_id"], msg)
