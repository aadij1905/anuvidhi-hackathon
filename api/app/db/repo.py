"""Small shared queries returning plain dicts (what the rules and agents consume)."""
from sqlalchemy import select

from app.rules.deadlines import quarter_months

from .models import AuditLog, Business, Gstr2bLine, Invoice, Party, Product

INVOICE_FIELDS = {c.name for c in Invoice.__table__.columns} - {"id", "business_id", "created_at"}
LIVE = ("VALIDATED", "APPROVED")


def business(s, business_id: int) -> dict:
    return s.get(Business, business_id).to_dict()


def parties(s, business_id: int) -> list[dict]:
    return [p.to_dict() for p in s.scalars(select(Party).where(Party.business_id == business_id))]


def audit(s, business_id: int | None, actor: str, action: str, **detail) -> None:
    s.add(AuditLog(business_id=business_id, actor=actor, action=action, detail=detail or None))


def products(s, business_id: int) -> list[dict]:
    return [p.to_dict() for p in s.scalars(select(Product).where(Product.business_id == business_id).order_by(Product.name))]


def apply_stock(s, invoice_id: int) -> str | None:
    """Move stock once for a logged bill: a sale takes it out, a purchase puts it in. Returns a line for the card."""
    inv = s.get(Invoice, invoice_id)
    if not inv or inv.stock_applied or not inv.product_id or not inv.qty:
        return None
    p = s.get(Product, inv.product_id)
    before = p.stock or 0
    after = before - inv.qty if inv.direction == "SALE" else before + inv.qty
    p.stock, inv.stock_applied = after, True
    s.commit()
    unit = p.unit or ""
    line = f"📦 Stock: {p.name} {before:g} → {after:g} {unit}".rstrip()
    if inv.direction == "SALE" and inv.qty > before:
        line += f"\n⚠️ Sold {inv.qty:g} but only {before:g} were in stock. Please check your stock count."
    elif after <= (p.low_stock or 0):
        line += f"\n⚠️ Low stock: only {after:g} {unit} of {p.name} left.".replace("  ", " ")
    return line


def add_party(s, business_id: int, inv: dict) -> dict:
    """New party from an invoice the owner confirmed. Returns the invoice fields that point at it."""
    from app.agents.intake import HONORIFICS

    name = HONORIFICS.sub("", inv["party_name"]).strip() or inv["party_name"]
    gstin = inv.get("party_gstin")
    state = (gstin or "")[:2] or inv.get("place_of_supply") or s.get(Business, business_id).state_code
    spoken = inv["party_name"].strip()
    p = Party(business_id=business_id, name=name, gstin=gstin, state_code=state,
              aliases=[spoken] if spoken.lower() != name.lower() else None,
              is_customer=inv.get("direction") == "SALE", is_supplier=inv.get("direction") != "SALE")
    s.add(p)
    s.commit()
    return {"party_id": p.id, "party_name": name, "party_gstin": gstin, "party_state": state}


def in_period(d, period: str) -> bool:
    return d is not None and (d.year, d.month) in quarter_months(period)


def invoices(s, business_id: int, direction: str | None = None, statuses=None, period: str | None = None) -> list[dict]:
    q = select(Invoice).where(Invoice.business_id == business_id)
    if direction:
        q = q.where(Invoice.direction == direction)
    if statuses:
        q = q.where(Invoice.status.in_(statuses))
    rows = s.scalars(q.order_by(Invoice.invoice_date, Invoice.id)).all()
    return [r.to_dict() for r in rows if period is None or in_period(r.invoice_date, period)]


def gstr2b_lines(s, business_id: int, period: str) -> list[dict]:
    return [ln.to_dict() for ln in s.scalars(select(Gstr2bLine).where(Gstr2bLine.business_id == business_id,
                                                                      Gstr2bLine.period == period))]


def save_invoice(s, business_id: int, inv: dict, status: str, issues: list | None = None, invoice_id: int | None = None) -> int:
    from datetime import date

    row = s.get(Invoice, invoice_id) if invoice_id else Invoice(business_id=business_id)
    for k in INVOICE_FIELDS:
        if k in inv:
            v = inv[k]
            if k == "invoice_date" and isinstance(v, str):
                v = date.fromisoformat(v[:10])
            setattr(row, k, v)
    row.status = status
    if issues is not None:
        row.validation_issues = issues
    for k in ("cgst", "sgst", "igst", "cess"):
        setattr(row, k, getattr(row, k) or 0.0)
    s.add(row)
    s.commit()
    return row.id
