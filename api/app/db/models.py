from datetime import date, datetime

from sqlalchemy import JSON, event, Date, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

Json = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    def to_dict(self) -> dict:
        out = {}
        for c in self.__table__.columns:
            v = getattr(self, c.name)
            out[c.name] = v.isoformat() if isinstance(v, (date, datetime)) else v
        return out


class CA(Base):
    __tablename__ = "ca"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str | None] = mapped_column(String(200))


class Business(Base):
    __tablename__ = "business"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    gstin: Mapped[str] = mapped_column(String(15))
    state_code: Mapped[str] = mapped_column(String(2))
    filing_frequency: Mapped[str] = mapped_column(String(10), default="QRMP")
    phone: Mapped[str] = mapped_column(String(20), unique=True)
    ca_id: Mapped[int | None] = mapped_column(ForeignKey("ca.id"))
    password_hash: Mapped[str | None] = mapped_column(String(200))  # demo login: store name + password
    business_type: Mapped[str | None] = mapped_column(String(40))  # RETAIL | WHOLESALE | MANUFACTURER | FOOD | SERVICES ...
    sub_type: Mapped[str | None] = mapped_column(String(80))  # e.g. "Electronics", "Salon"
    scheme: Mapped[str] = mapped_column(String(12), default="REGULAR")  # REGULAR | COMPOSITION | UNREGISTERED
    annual_turnover: Mapped[float | None] = mapped_column(Float)
    address: Mapped[str | None] = mapped_column(String(300))  # rule 46(a): supplier's address on every invoice  # owner's estimate in ₹; GST thresholds read it later

    def to_dict(self) -> dict:
        return {k: v for k, v in super().to_dict().items() if k != "password_hash"}


class Product(Base):
    """An owner's catalogue item: gives the bot the right HSN/unit and tracks stock."""
    __tablename__ = "product"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    hsn: Mapped[str | None] = mapped_column(String(10))
    unit: Mapped[str | None] = mapped_column(String(10))
    price: Mapped[float | None] = mapped_column(Float)
    stock: Mapped[float] = mapped_column(Float, default=0)
    low_stock: Mapped[float] = mapped_column(Float, default=0)  # warn when stock falls to this or below


class Party(Base):
    __tablename__ = "party"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    gstin: Mapped[str | None] = mapped_column(String(15))
    state_code: Mapped[str | None] = mapped_column(String(2))
    phone: Mapped[str | None] = mapped_column(String(20))
    is_supplier: Mapped[bool] = mapped_column(default=False)
    is_customer: Mapped[bool] = mapped_column(default=False)
    aliases: Mapped[list | None] = mapped_column(Json)  # what the owner calls them: ["Sharma ji"]


class Invoice(Base):
    __tablename__ = "invoice"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    direction: Mapped[str] = mapped_column(String(10))
    invoice_no: Mapped[str | None] = mapped_column(String(50))
    invoice_date: Mapped[date | None] = mapped_column(Date)
    party_id: Mapped[int | None] = mapped_column(ForeignKey("party.id"))
    party_name: Mapped[str | None] = mapped_column(String(200))  # as printed / spoken
    party_gstin: Mapped[str | None] = mapped_column(String(15))  # as printed on the bill
    place_of_supply: Mapped[str | None] = mapped_column(String(2))
    hsn: Mapped[str | None] = mapped_column(String(10))
    description: Mapped[str | None] = mapped_column(String(300))
    qty: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(10))
    unit_price: Mapped[float | None] = mapped_column(Float)
    taxable_value: Mapped[float | None] = mapped_column(Float)
    rate: Mapped[float | None] = mapped_column(Float)
    cgst: Mapped[float] = mapped_column(Float, default=0)
    sgst: Mapped[float] = mapped_column(Float, default=0)
    igst: Mapped[float] = mapped_column(Float, default=0)
    cess: Mapped[float] = mapped_column(Float, default=0)
    total: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(10), default="MANUAL")
    source_uri: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(25), default="DRAFT")
    field_confidence: Mapped[dict | None] = mapped_column(Json)
    validation_issues: Mapped[list | None] = mapped_column(Json)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("product.id"))
    stock_applied: Mapped[bool] = mapped_column(default=False)  # stock moved once, when the bill was logged
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Gstr2bLine(Base):
    __tablename__ = "gstr2b_line"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    period: Mapped[str] = mapped_column(String(12), index=True)
    supplier_gstin: Mapped[str] = mapped_column(String(15))
    supplier_name: Mapped[str | None] = mapped_column(String(200))
    invoice_no: Mapped[str] = mapped_column(String(50))
    invoice_date: Mapped[date] = mapped_column(Date)
    taxable_value: Mapped[float] = mapped_column(Float)
    igst: Mapped[float] = mapped_column(Float, default=0)
    cgst: Mapped[float] = mapped_column(Float, default=0)
    sgst: Mapped[float] = mapped_column(Float, default=0)
    ims_action: Mapped[str | None] = mapped_column(String(10))


class ReconResult(Base):
    __tablename__ = "recon_result"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    period: Mapped[str] = mapped_column(String(12), index=True)
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoice.id"))
    gstr2b_line_id: Mapped[int | None] = mapped_column(ForeignKey("gstr2b_line.id"))
    category: Mapped[str] = mapped_column(String(20))
    itc_at_risk: Mapped[float] = mapped_column(Float, default=0)
    detail: Mapped[dict | None] = mapped_column(Json)


class Approval(Base):
    __tablename__ = "approval"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    thread_id: Mapped[str] = mapped_column(String(120), index=True)
    action_type: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict] = mapped_column(Json)
    status: Mapped[str] = mapped_column(String(10), default="PENDING", index=True)
    decided_by: Mapped[str | None] = mapped_column(String(50))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ReturnDraft(Base):
    __tablename__ = "return_draft"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    period: Mapped[str] = mapped_column(String(12))
    type: Mapped[str] = mapped_column(String(10))
    json: Mapped[dict] = mapped_column(Json)
    parity_ok: Mapped[bool] = mapped_column(default=False)
    net_payable: Mapped[float] = mapped_column(Float, default=0)
    late_fee: Mapped[float] = mapped_column(Float, default=0)
    interest: Mapped[float] = mapped_column(Float, default=0)
    status: Mapped[str] = mapped_column(String(15), default="DRAFT")  # DRAFT | SUBMITTED
    arn: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class EwayBill(Base):
    __tablename__ = "eway_bill"
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoice.id"))
    vehicle_no: Mapped[str] = mapped_column(String(15))
    from_pin: Mapped[str] = mapped_column(String(6))
    to_pin: Mapped[str] = mapped_column(String(6))
    distance_km: Mapped[float] = mapped_column(Float)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime)
    mock_ewb_no: Mapped[str | None] = mapped_column(String(12))


class MessageLog(Base):
    __tablename__ = "message_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int | None] = mapped_column(ForeignKey("business.id"), index=True)
    direction: Mapped[str] = mapped_column(String(3))  # IN | OUT
    channel: Mapped[str] = mapped_column(String(10))  # WHATSAPP | SIMULATOR | PORTAL
    to_phone: Mapped[str | None] = mapped_column(String(20))
    body: Mapped[str | None] = mapped_column(Text)
    media_uri: Mapped[str | None] = mapped_column(String(500))
    buttons: Mapped[list | None] = mapped_column(Json)
    meta: Mapped[dict | None] = mapped_column(Json)
    wa_message_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AuditLog(Base):
    """Append-only record of every human decision and every external action (portal, supplier message)."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int | None] = mapped_column(ForeignKey("business.id"), index=True)
    actor: Mapped[str] = mapped_column(String(50))  # owner:whatsapp | ca:portal | system
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[dict | None] = mapped_column(Json)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


@event.listens_for(AuditLog, "before_update")
@event.listens_for(AuditLog, "before_delete")
def _immutable(*_):
    raise ValueError("audit_log is append-only")


class KbChunk(Base):
    __tablename__ = "kb_chunk"
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(200))
    section: Mapped[str] = mapped_column(String(100))
    text: Mapped[str] = mapped_column(Text)
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    embedding: Mapped[list] = mapped_column(Json)  # ponytail: JSON + Python cosine; pgvector column when KB > ~10k chunks
