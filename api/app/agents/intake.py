"""Intake: bill photo/PDF -> vision LLM -> strict JSON; voice -> ASR -> LLM -> JSON. Then deterministic
normalisation (direction, party resolution, HSN, rate, amounts). The LLM never computes tax."""
import re
from datetime import date

from pydantic import BaseModel
from rapidfuzz import fuzz, process

from app import asr, llm
from app.rules import arithmetic, hsn_rates
from app.rules.pos import is_intra_invoice


class FieldConfidence(BaseModel):
    field: str
    confidence: float
    alternatives: list[str] = []


class Extraction(BaseModel):
    direction: str | None = None  # voice/text only: SALE | PURCHASE
    party_name: str | None = None  # voice/text only: the other party as spoken
    seller_name: str | None = None
    seller_gstin: str | None = None
    buyer_name: str | None = None
    buyer_gstin: str | None = None
    invoice_no: str | None = None
    invoice_date: str | None = None  # YYYY-MM-DD
    place_of_supply: str | None = None  # 2-digit state code
    hsn: str | None = None
    description: str | None = None
    qty: float | None = None
    unit: str | None = None
    unit_price: float | None = None
    taxable_value: float | None = None
    rate: float | None = None
    cgst: float | None = None
    sgst: float | None = None
    igst: float | None = None
    cess: float | None = None
    total: float | None = None
    field_confidence: list[FieldConfidence] = []


DOC_PROMPT = """You are reading an Indian GST invoice/bill image or PDF (printed, thermal or handwritten).
Copy values exactly as printed; do not calculate or correct anything. Use null for anything not visible.
Dates as YYYY-MM-DD. GSTINs exactly as printed (15 chars). place_of_supply = 2-digit state code if printed.
Amounts as plain numbers (no commas). rate = GST % printed (total of CGST+SGST, or IGST).
For EVERY non-null field add a field_confidence entry (0..1) reflecting legibility. If a value is hard to read,
give confidence < 0.85 and list up to 3 plausible readings in `alternatives` (most likely first)."""

VOICE_PROMPT = """A hardware shop owner in Punjab dictated a sale or purchase in Hindi/Hinglish. Extract:
direction (SALE if he sent/sold goods: "bheja", "becha", "diya"; PURCHASE if he bought: "liya", "kharida", "aaya"),
party_name (as spoken, e.g. "Sharma ji"), description of goods, qty, unit (BAG/KGS/NOS/LTR/MTR/BOX), and
total in rupees ("18 hazaar" = "atharah hazaar" = 18000, "ek lakh" = 100000; quantities may be words: "chaalis" = 40).
Write party_name and description in English letters even if the transcript is in Devanagari.
Do not compute tax. Null for anything not said.
Add field_confidence (0..1) for every non-null field.

Transcript: {transcript}"""


def extract_document(media: bytes, media_type: str) -> Extraction:
    return llm.structured("extract_document", Extraction, DOC_PROMPT, media=media, media_type=media_type)


def extract_text(text: str) -> Extraction:
    return llm.structured("extract_voice", Extraction, VOICE_PROMPT.format(transcript=text), key_text=text)


def extract_voice(audio: bytes, filename: str) -> tuple[str, Extraction]:
    transcript = asr.transcribe(audio, filename)
    return transcript, extract_text(transcript)


HONORIFICS = re.compile(r"\b(ji|jee|bhai|bhaiya|sahab|saab|sir|uncle|paaji|m/s)\b", re.I)


def resolve_party(name: str | None, gstin: str | None, parties: list[dict]) -> tuple[dict | None, list[dict]]:
    """Exact GSTIN, else fuzzy name ("Sharma ji" -> "Sharma Traders"). Returns (match, candidates if ambiguous)."""
    if gstin:
        for p in parties:
            if p["gstin"] and p["gstin"].upper() == gstin.upper():
                return p, []
    q = HONORIFICS.sub("", name or "").strip()
    if not q:
        return None, []
    hits = process.extract(q, {i: p["name"] for i, p in enumerate(parties)}, scorer=fuzz.WRatio, limit=3)
    hits = [(parties[i], s) for _, s, i in hits if s >= 70]
    if hits and hits[0][1] >= 85 and (len(hits) == 1 or hits[0][1] - hits[1][1] >= 8):
        return hits[0][0], []
    return None, [p for p, _ in hits]


def next_sale_no(existing_nos: list[str], fy_label: str = "26-27") -> str:
    nums = [int(m.group(1)) for n in existing_nos if (m := re.search(r"/(\d+)$", n or ""))]
    return f"GHC/{fy_label}/{max(nums, default=100) + 1:04d}"


def normalize(ext: Extraction, business: dict, parties: list[dict], existing: list[dict], today: date) -> dict:
    """Extraction -> canonical invoice dict. Deterministic."""
    e = ext.model_dump()
    if e["direction"]:
        direction, other_name, other_gstin = e["direction"], e["party_name"], None
    else:
        is_sale = (e["seller_gstin"] or "").upper() == business["gstin"] or \
            fuzz.WRatio(e["seller_name"] or "", business["name"]) >= 90
        direction = "SALE" if is_sale else "PURCHASE"
        other_name, other_gstin = (e["buyer_name"], e["buyer_gstin"]) if is_sale else (e["seller_name"], e["seller_gstin"])
    party, candidates = resolve_party(other_name, other_gstin, parties)
    inv = {k: e[k] for k in ("invoice_no", "invoice_date", "place_of_supply", "hsn", "description", "qty", "unit",
                             "unit_price", "taxable_value", "rate", "cgst", "sgst", "igst", "cess", "total")}
    inv.update(direction=direction, party_id=party and party["id"],
               party_name=party["name"] if party else other_name,
               party_gstin=other_gstin or (party and party["gstin"]),
               party_state=party and party["state_code"], party_candidates=[p["name"] for p in candidates])
    inv["invoice_date"] = inv["invoice_date"] or today.isoformat()
    if not inv["invoice_no"] and direction == "SALE":
        inv["invoice_no"] = next_sale_no([x["invoice_no"] for x in existing if x["direction"] == "SALE"])
    inv["hsn"] = inv["hsn"] or hsn_rates.hsn_for_description(inv["description"])
    entry = hsn_rates.lookup(inv["hsn"], inv["invoice_date"])
    inv["unit"] = inv["unit"] or (entry and entry["uqc"])
    inv["bill_states_taxes"] = any(e[k] for k in ("cgst", "sgst", "igst"))
    inv = refresh(inv, business, parties)
    inv["field_confidence"] = {f.field: f.confidence for f in ext.field_confidence}
    inv["alternatives"] = {f.field: f.alternatives for f in ext.field_confidence if f.alternatives}
    return inv


def refresh(inv: dict, business: dict, parties: list[dict]) -> dict:
    """Re-resolve a party chosen by name and fill any amounts that are missing. Idempotent."""
    inv = dict(inv)
    if not inv.get("party_id"):
        p = next((p for p in parties if p["name"] == inv.get("party_name")), None)
        if p:
            inv.update(party_id=p["id"], party_gstin=inv.get("party_gstin") or p["gstin"], party_state=p["state_code"])
    entry = hsn_rates.lookup(inv.get("hsn"), inv["invoice_date"])
    return arithmetic.complete(inv, entry["rate"] if entry else 18, is_intra_invoice(inv, business["state_code"]))
