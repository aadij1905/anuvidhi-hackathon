"""Small shared queries returning plain dicts (what the rules and agents consume)."""
from sqlalchemy import select

from app.rules.deadlines import quarter_months

from .models import Business, Gstr2bLine, Invoice, Party

INVOICE_FIELDS = {c.name for c in Invoice.__table__.columns} - {"id", "business_id", "created_at"}
LIVE = ("VALIDATED", "APPROVED")


def business(s, business_id: int) -> dict:
    return s.get(Business, business_id).to_dict()


def parties(s, business_id: int) -> list[dict]:
    return [p.to_dict() for p in s.scalars(select(Party).where(Party.business_id == business_id))]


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
