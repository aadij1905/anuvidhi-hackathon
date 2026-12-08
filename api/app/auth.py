"""Signed login tokens and the check every API route goes through.

A token says who logged in: an owner ("b", business id) or a CA ("ca", CA id). An owner may touch only their own
business; a CA may touch every business whose ca_id is theirs. Routes that name a business in the path or in
?business_id= are checked here; routes that name an invoice or approval call `owns()` themselves."""
import hashlib
import hmac
import os
import re
import secrets
import time

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app import config
from app.db.models import Business
from app.db.session import SessionLocal

TTL = 7 * 24 * 3600


def _secret() -> bytes:
    """SESSION_SECRET from the environment, else one kept in the runtime dir so logins survive a restart."""
    if os.getenv("SESSION_SECRET"):
        return os.environ["SESSION_SECRET"].encode()
    f = config.RUNTIME_DIR / "session_secret"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(secrets.token_hex(32))
    return f.read_text().strip().encode()


def make_token(kind: str, uid: int) -> str:
    body = f"{kind}.{uid}.{int(time.time()) + TTL}"
    return body + "." + hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()[:32]


def read_token(tok: str | None) -> tuple[str, int] | None:
    try:
        kind, uid, exp, sig = (tok or "").split(".")
        good = hmac.new(_secret(), f"{kind}.{uid}.{exp}".encode(), hashlib.sha256).hexdigest()[:32]
        if hmac.compare_digest(sig, good) and int(exp) > time.time() and kind in ("b", "ca"):
            return kind, int(uid)
    except ValueError:
        pass
    return None


def allowed_ids(kind: str, uid: int) -> set[int]:
    if kind == "b":
        return {uid}
    with SessionLocal() as s:
        return set(s.scalars(select(Business.id).where(Business.ca_id == uid)))


# No login needed: health, sign-up/login, the WhatsApp/Twilio webhooks (signed by the provider),
# the eval report and sample files. Media takes the token as ?t= because <img src> cannot send a header.
PUBLIC = re.compile(r"^/(health|setup/status|auth/|webhooks/|eval/report|simulator/samples|docs|openapi\.json)")
BIZ_IN_PATH = re.compile(r"^/(?:businesses|recon|returns|tds)/(\d+)")


DEMO_BUSINESS = 1  # seed.reset() creates Gupta Hardware & Cement first


def _empty() -> bool:
    """A fresh database may be seeded without a login (there is nobody to log in as yet)."""
    with SessionLocal() as s:
        return s.scalar(select(Business.id).limit(1)) is None


async def middleware(request: Request, call_next):
    path = request.url.path
    if request.method == "OPTIONS" or PUBLIC.match(path) or (path == "/demo/reset" and _empty()):
        return await call_next(request)
    tok = request.headers.get("authorization", "").removeprefix("Bearer ").strip() or request.query_params.get("t")
    who = read_token(tok)
    if not who:
        return JSONResponse({"detail": "Please log in."}, status_code=401)
    allowed = allowed_ids(*who)
    m = BIZ_IN_PATH.match(path)
    asked = m and m.group(1) or request.query_params.get("business_id")
    if path == "/demo/reset" and DEMO_BUSINESS not in allowed:  # only the demo shop or its CA may wipe the demo
        return JSONResponse({"detail": "Only the demo business can reset the demo."}, status_code=403)
    if asked and asked.isdigit() and int(asked) not in allowed:
        return JSONResponse({"detail": "Not your business."}, status_code=403)
    request.state.who, request.state.allowed = who, allowed
    return await call_next(request)


def owns(request: Request, business_id: int | None) -> None:
    """For routes that look a row up by its own id (invoice, approval)."""
    if business_id not in request.state.allowed:
        raise HTTPException(403, "Not your business.")
