"""Intake: bill photo/PDF -> vision LLM -> strict JSON; voice -> ASR -> LLM -> JSON. Then deterministic
normalisation (direction, party resolution, HSN, rate, amounts). The LLM never computes tax."""
import re
from datetime import date

from pydantic import BaseModel, field_validator
from rapidfuzz import fuzz, process

from app import asr, config, llm
from app.rules import arithmetic, gstin, hsn_rates
from app.obs import event
from app.rules.pos import is_intra_invoice


class FieldConfidence(BaseModel):
    field: str
    confidence: float
    alternatives: list[str] = []


TEXT_FIELDS = ("direction", "party_name", "seller_name", "seller_gstin", "buyer_name", "buyer_gstin", "invoice_no",
               "invoice_date", "place_of_supply", "hsn", "description", "unit")


class Extraction(BaseModel):
    """Text fields use "" for "not on the bill" instead of null: Claude's structured output allows at most 16
    nullable fields, and only the 9 amounts need null (0 is a real value for a tax). normalize() maps "" back to None."""
    direction: str = ""  # voice/text only: SALE | PURCHASE
    party_name: str = ""  # voice/text only: the other party as spoken
    seller_name: str = ""
    seller_gstin: str = ""
    buyer_name: str = ""
    buyer_gstin: str = ""
    invoice_no: str = ""
    invoice_date: str = ""  # YYYY-MM-DD
    place_of_supply: str = ""  # 2-digit state code
    hsn: str = ""
    description: str = ""
    qty: float | None = None
    unit: str = ""
    unit_price: float | None = None
    taxable_value: float | None = None
    rate: float | None = None
    cgst: float | None = None
    sgst: float | None = None
    igst: float | None = None
    cess: float | None = None
    total: float | None = None
    field_confidence: list[FieldConfidence] = []

    @field_validator(*TEXT_FIELDS, mode="before")
    @classmethod
    def _none_is_empty(cls, v):  # older cache entries stored null for missing text
        return "" if v is None else v


DOC_PROMPT = """You are reading an Indian GST invoice/bill image or PDF (printed, thermal or handwritten).
Copy values exactly as printed; do not calculate or correct anything. For anything not visible use "" for text
fields and null for numbers.
Dates as YYYY-MM-DD. GSTINs exactly as printed (15 chars). place_of_supply = 2-digit state code if printed.
Amounts as plain numbers (no commas). rate = GST % printed (total of CGST+SGST, or IGST).
For EVERY field you filled in, add a field_confidence entry (0..1) reflecting legibility. If a value is hard to read,
give confidence < 0.85 and list up to 3 plausible readings in `alternatives` (most likely first)."""

VOICE_PROMPT = """A hardware shop owner in Punjab dictated a sale or purchase in Hindi/Hinglish. Extract:
direction (SALE if he sent/sold goods: "bheja", "becha", "diya"; PURCHASE if he bought: "liya", "kharida", "aaya"),
party_name (as spoken, e.g. "Sharma ji"), description of goods, qty, unit (BAG/KGS/NOS/LTR/MTR/BOX), and
total in rupees ("18 hazaar" = "atharah hazaar" = 18000, "ek lakh" = 100000; quantities may be words: "chaalis" = 40).
Write party_name and description in English letters even if the transcript is in Devanagari.
Do not compute tax. For anything not said use "" for text and null for numbers.
Add field_confidence (0..1) for every field you filled in.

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
    first = q.split()[0].lower()  # "Kapoor Billdar" (ASR) -> the only party whose name starts with "Kapoor"
    same_first = [p for p in parties if p["name"].split()[0].lower() == first]
    if len(same_first) == 1:
        return same_first[0], []
    return None, same_first[:3] or [p for p, _ in hits]


def next_sale_no(existing_nos: list[str], fy_label: str = "26-27") -> str:
    nums = [int(m.group(1)) for n in existing_nos if (m := re.search(r"/(\d+)$", n or ""))]
    return f"GHC/{fy_label}/{max(nums, default=100) + 1:04d}"


def normalize(ext: Extraction, business: dict, parties: list[dict], existing: list[dict], today: date) -> dict:
    """Extraction -> canonical invoice dict. Deterministic."""
    e = {k: (None if v == "" else v) for k, v in ext.model_dump().items()}
    for k in ("seller_gstin", "buyer_gstin"):  # deterministic O/0, I/1... repair, proven by the checksum
        fixed = gstin.repair(e[k])
        if e[k] and fixed and fixed != e[k]:
            event("gstin_repaired", field=k, read=e[k], repaired=fixed)
            e[k] = fixed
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
    known = {business["gstin"].upper(), *((p["gstin"] or "").upper() for p in parties)}
    inv["field_confidence"], inv["alternatives"] = settle_confidence(ext, e, known)
    return inv


NUMERIC = {"qty", "unit_price", "taxable_value", "rate", "cgst", "sgst", "igst", "cess", "total"}


def _as_number(s: str) -> float | None:
    try:
        return float(s.replace(",", "").replace("₹", "").replace("/-", "").strip())
    except ValueError:
        return None


def settle_confidence(ext: Extraction, e: dict, known_gstins: set[str]) -> tuple[dict, dict]:
    """Deterministic second opinion on the model's per-field confidence, so the owner is only asked when there is
    a real choice: a GSTIN that passes the checksum (or is ours / a known party's) is settled, only checksum-valid
    GSTIN readings are offered, and a field whose readings are all the same value is settled."""
    conf, alts = {}, {}
    for fc in ext.field_confidence:
        value, c = e.get(fc.field), fc.confidence
        readings, seen = [], set()
        for r in ([str(value)] if value not in (None, "") else []) + [a.strip() for a in fc.alternatives]:
            k = _as_number(r) if fc.field in NUMERIC else r.upper()
            if r and k is not None and k not in seen:
                seen.add(k)
                readings.append(r)
        if fc.field.endswith("gstin"):
            if value and (gstin.is_valid(value) or value.upper() in known_gstins):
                c = max(c, 0.99)
            readings = [r for r in readings if gstin.is_valid(r)]
        if len(readings) <= 1:
            c = max(c, config.CONFIDENCE_THRESHOLD)  # nothing to choose between
        conf[fc.field] = c
        if c < config.CONFIDENCE_THRESHOLD:
            alts[fc.field] = readings
    return conf, alts


def refresh(inv: dict, business: dict, parties: list[dict]) -> dict:
    """Re-resolve a party chosen by name and fill any amounts that are missing. Idempotent."""
    inv = dict(inv)
    if not inv.get("party_id"):
        p = next((p for p in parties if p["name"] == inv.get("party_name")), None)
        if p:
            inv.update(party_id=p["id"], party_gstin=inv.get("party_gstin") or p["gstin"], party_state=p["state_code"])
    entry = hsn_rates.lookup(inv.get("hsn"), inv["invoice_date"])
    return arithmetic.complete(inv, entry["rate"] if entry else 18, is_intra_invoice(inv, business["state_code"]))
