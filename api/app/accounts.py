"""Accounts: owners sign up / log in with store name + password, CAs log in with email + password, and each
business's own product catalogue. Login returns a signed token (app/auth.py) that every other route checks."""
import hashlib
import hmac
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app import auth
from app.db.models import CA, Business, Invoice, Product
from app.db.session import get_db
from app.rules import composition
from app.rules import gstin as gstin_rule

router = APIRouter(tags=["accounts"])


def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    return salt.hex() + ":" + hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def check_password(pw: str, stored: str | None) -> bool:
    if not stored or ":" not in stored:
        return False
    salt, digest = stored.split(":", 1)
    got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()
    return hmac.compare_digest(got, digest)


class ProductIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    hsn: str | None = Field(None, pattern=r"^\d{4,8}$")
    unit: str | None = Field(None, max_length=10)
    price: float | None = Field(None, ge=0)
    stock: float = Field(0, ge=0)
    low_stock: float = Field(0, ge=0)


class Signup(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=6, max_length=100)
    phone: str = Field(pattern=r"^\+\d{10,15}$")  # WhatsApp number in E.164, e.g. +919812345678
    gstin: str | None = Field(None, max_length=15)  # none when the business is not GST-registered
    state_code: str | None = Field(None, pattern=r"^\d{2}$")  # needed only without a GSTIN
    business_type: str = Field(min_length=2, max_length=40)
    sub_type: str | None = Field(None, max_length=80)
    scheme: str = Field("REGULAR", pattern="^(REGULAR|COMPOSITION|UNREGISTERED)$")
    annual_turnover: float | None = Field(None, ge=0)
    address: str | None = Field(None, max_length=300)
    special_category_state: bool = False  # composition: registered in a State named in 14/2019-CT's first proviso
    products: list[ProductIn] = []
    ca_email: str | None = Field(None, max_length=200)  # links the business to its CA's portal


class Login(BaseModel):
    name: str
    password: str


class CaLogin(BaseModel):
    email: str
    password: str


# CGST Act s.22(1): registration is due once aggregate turnover in a financial year exceeds twenty lakh rupees
# (lower in special category States; goods-only suppliers may have a higher limit by notification, not loaded here).
REGISTRATION_TURNOVER = 2_000_000


def session(b: Business) -> dict:
    return {**b.to_dict(), "token": auth.make_token("b", b.id)}


def _by_name(db, name: str) -> Business | None:
    return db.scalars(select(Business).where(func.lower(Business.name) == name.strip().lower())).first()


@router.post("/auth/signup")
def signup(req: Signup, db=Depends(get_db)):
    notes = []
    if req.scheme == "UNREGISTERED":
        if not req.state_code:
            raise HTTPException(422, "Pick your state: without a GSTIN it can't be worked out.")
        g, state = "", req.state_code  # ponytail: "" keeps gstin NOT NULL; make the column nullable on the next migration
        if (req.annual_turnover or 0) > REGISTRATION_TURNOVER:
            notes.append("Your turnover is above ₹20 lakh, so GST registration may be due (CGST Act section 22(1)). "
                         "Please check with your CA.")
    else:
        g = (req.gstin or "").strip().upper()
        if not gstin_rule.is_valid(g):
            raise HTTPException(422, "GSTIN is not valid (format or checksum).")
        state = g[:2]
    if req.scheme == "COMPOSITION":
        why = composition.eligibility(req.business_type, req.annual_turnover, req.special_category_state,
                                      [p.hsn for p in req.products])
        if why:
            raise HTTPException(422, "Composition scheme not available: " + " ".join(why))
    if _by_name(db, req.name):
        raise HTTPException(409, "A business with this name already exists. Log in instead.")
    if db.scalars(select(Business).where(Business.phone == req.phone)).first():
        raise HTTPException(409, "This WhatsApp number is already linked to another business.")
    ca = req.ca_email and db.scalars(select(CA).where(func.lower(CA.email) == req.ca_email.strip().lower())).first()
    if req.ca_email and not ca:
        raise HTTPException(422, "No CA with that email uses Anuviddhi yet. Leave it empty and add it later.")
    b = Business(name=req.name.strip(), gstin=g, state_code=state, phone=req.phone, ca_id=ca and ca.id, password_hash=hash_password(req.password),
                 business_type=req.business_type, sub_type=req.sub_type, scheme=req.scheme, annual_turnover=req.annual_turnover,
                 address=req.address)
    db.add(b)
    db.flush()
    for p in req.products:
        db.add(Product(business_id=b.id, **p.model_dump()))
    db.commit()
    return {**session(b), "notes": notes}


@router.post("/auth/login")
def login(req: Login, db=Depends(get_db)):
    b = _by_name(db, req.name)
    if not b or not check_password(req.password, b.password_hash):
        raise HTTPException(401, "Wrong store name or password.")
    return session(b)


@router.post("/auth/ca-login")
def ca_login(req: CaLogin, db=Depends(get_db)):
    ca = db.scalars(select(CA).where(func.lower(CA.email) == req.email.strip().lower())).first()
    if not ca or not check_password(req.password, ca.password_hash):
        raise HTTPException(401, "Wrong email or password.")
    first = db.scalars(select(Business).where(Business.ca_id == ca.id).order_by(Business.id)).first()
    return {"ca": {"id": ca.id, "name": ca.name, "email": ca.email}, "token": auth.make_token("ca", ca.id),
            **({"business": first.to_dict()} if first else {})}


@router.get("/businesses/{business_id}/products")
def list_products(business_id: int, db=Depends(get_db)):
    return [p.to_dict() for p in db.scalars(select(Product).where(Product.business_id == business_id).order_by(Product.name))]


@router.post("/businesses/{business_id}/products")
def add_product(business_id: int, req: ProductIn, db=Depends(get_db)):
    if not db.get(Business, business_id):
        raise HTTPException(404, "business not found")
    p = Product(business_id=business_id, **req.model_dump())
    db.add(p)
    db.commit()
    return p.to_dict()


@router.put("/products/{product_id}")
def update_product(product_id: int, req: ProductIn, request: Request, db=Depends(get_db)):
    p = db.get(Product, product_id)
    if not p:
        raise HTTPException(404)
    auth.owns(request, p.business_id)
    for k, v in req.model_dump().items():
        setattr(p, k, v)
    db.commit()
    return p.to_dict()


@router.delete("/products/{product_id}")
def delete_product(product_id: int, request: Request, db=Depends(get_db)):
    p = db.get(Product, product_id)
    if p:
        auth.owns(request, p.business_id)
        for inv in db.scalars(select(Invoice).where(Invoice.product_id == product_id)):
            inv.product_id = None  # past bills keep their text; they just stop pointing at the product
        db.delete(p)
        db.commit()
    return {"deleted": product_id}
