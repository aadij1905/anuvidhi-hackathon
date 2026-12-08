"""Intake: bill photo/PDF -> vision LLM -> strict JSON; voice -> ASR -> LLM -> JSON. Then deterministic
normalisation (direction, party resolution, HSN, rate, amounts). The LLM never computes tax."""
import re
from datetime import date

from pydantic import BaseModel, field_validator
from rapidfuzz import fuzz, process, utils

from app import asr, cache, config, llm
from app.rules import NO_TAX_SCHEMES, arithmetic, gstin, hsn_rates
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

VOICE_PROMPT = """An Indian business owner (any trade: shop, wholesaler, manufacturer, restaurant, service provider)
dictated or typed a sale or purchase in Hindi/Hinglish/English. Extract:
direction (SALE if they sent/sold goods or did a service: "bheja", "becha", "diya", "kiya"; PURCHASE if they bought:
"liya", "kharida", "aaya"), party_name (as spoken, e.g. "Sharma ji"), description of goods or service, qty, unit (BAG/KGS/NOS/LTR/MTR/BOX), and
total in rupees ("18 hazaar" = "atharah hazaar" = 18000, "ek lakh" = 100000, "5k" = 5000; quantities may be words: "chaalis" = 40).
Write party_name and description in English letters even if the transcript is in Devanagari.
Do not compute tax. For anything not said use "" for text and null for numbers.
Add field_confidence (0..1) for every field you filled in.

Transcript: {transcript}"""


def extract_document(media: bytes, media_type: str) -> Extraction:
    return llm.structured("extract_document", Extraction, DOC_PROMPT, media=media, media_type=media_type)


def extract_text(text: str) -> Extraction:
    return llm.structured("extract_voice", Extraction, VOICE_PROMPT.format(transcript=text), key_text=text)


class HsnGuess(BaseModel):
    hsn: str = ""  # 4 to 8 digits, "" if unsure


CLASSIFY_PROMPT = """Classify these goods under the Indian GST / Customs Tariff HSN code (4 to 8 digits, no spaces).
Reply "" if the description is too vague to classify. Do not give any tax rate.

Goods: {description}"""


def suggest_hsn(description: str) -> str | None:
    """LLM classification only (allowed by the design rule); the owner confirms it and the rate comes from the
    official table. Offline without a recording: no suggestion."""
    try:
        g = llm.structured("classify_hsn", HsnGuess, CLASSIFY_PROMPT.format(description=description), fast=True,
                           key_text=description.strip().lower())
    except cache.OfflineMiss:
        return None
    h = re.sub(r"\D", "", g.hsn or "")
    return h if 4 <= len(h) <= 8 else None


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
    said = (name or "").strip().lower()
    by_alias = [p for p in parties if said and said in (a.lower() for a in p.get("aliases") or [])]
    if len(by_alias) == 1:
        return by_alias[0], []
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


def sale_prefix(business_name: str) -> str:
    """Invoice series prefix from the business name: "Gupta Hardware & Cement" -> "GHC" (max 4 letters)."""
    words = [w for w in re.findall(r"[A-Za-z]+", business_name or "") if w.lower() not in ("and", "of", "the")]
    return "".join(w[0].upper() for w in words)[:4] or "INV"


def fy_label(d: date) -> str:
    start = d.year if d.month >= 4 else d.year - 1  # Indian financial year: April to March
    return f"{start % 100:02d}-{(start + 1) % 100:02d}"


def next_sale_no(existing_nos: list[str], fy: str = "26-27", prefix: str = "GHC") -> str:
    """One series per financial year: PREFIX/FY/NNNN (at most 15 characters)."""
    nums = [int(m.group(1)) for n in existing_nos if (m := re.search(rf"^{re.escape(prefix)}/{fy}/(\d+)$", n or ""))]
    return f"{prefix}/{fy}/{max(nums, default=100) + 1:04d}"


def match_product(description: str | None, products: list[dict]) -> dict | None:
    """The owner's own catalogue item this bill line is about ("40 bori cement" -> "Cement OPC 53")."""
    if not description or not products:
        return None
    hit = process.extractOne(description, {i: p["name"] for i, p in enumerate(products)}, scorer=fuzz.WRatio,
                             processor=utils.default_process)
    return products[hit[2]] if hit and hit[1] >= 85 else None


def normalize(ext: Extraction, business: dict, parties: list[dict], existing: list[dict], today: date,
              products: list[dict] | None = None) -> dict:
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
        is_sale = (bool(business["gstin"]) and (e["seller_gstin"] or "").upper() == business["gstin"]) or \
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
        inv["invoice_no"] = next_sale_no([x["invoice_no"] for x in existing if x["direction"] == "SALE"],
                                         fy_label(date.fromisoformat(inv["invoice_date"][:10])), sale_prefix(business["name"]))
    product = match_product(inv["description"], products or [])
    if product:  # the owner's catalogue settles HSN and unit, so the bot need not ask about them
        inv.update(product_id=product["id"], hsn=inv["hsn"] or product["hsn"], unit=inv["unit"] or product["unit"])
    inv["hsn"] = inv["hsn"] or hsn_rates.hsn_for_description(inv["description"])
    if not inv["hsn"] and inv["description"]:  # nothing on the bill, in the catalogue or the keyword list: ask Claude
        inv["hsn"] = suggest_hsn(inv["description"])
        inv["hsn_suggested"] = bool(inv["hsn"])  # the owner confirms before it counts
    entry = hsn_rates.lookup(inv["hsn"], inv["invoice_date"])
    inv["unit"] = inv["unit"] or (entry and entry["uqc"])
    inv["bill_states_taxes"] = any(e[k] for k in ("cgst", "sgst", "igst"))
    inv["rate_stated"] = inv["rate"] is not None  # printed on the bill / said by the owner, vs filled in by us
    inv = refresh(inv, business, parties)
    known = {business["gstin"].upper(), *((p["gstin"] or "").upper() for p in parties)}
    inv["field_confidence"], inv["alternatives"] = settle_confidence(ext, e, known)
    if product:
        inv["confirmed_fields"] = [f for f in ("description", "unit", "hsn") if f in inv["field_confidence"]]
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
    entry = hsn_rates.lookup(inv.get("hsn"), inv["invoice_date"], inv.get("description"))
    # ponytail: 18% when nothing is known yet; the validator then asks (no HSN) or flags (rate depends on the item)
    rate = (entry["rate"] if entry["rate"] is not None else entry["rates"][-1]) if entry else 18
    inv["business_scheme"] = business.get("scheme") or "REGULAR"
    inv["business_turnover"] = business.get("annual_turnover")
    if inv["business_scheme"] in NO_TAX_SCHEMES and inv.get("direction") == "SALE" and not inv.get("bill_states_taxes"):
        rate = 0  # s.10(4) composition / s.32(1) unregistered: no tax collected on the sale
        inv["rate"] = 0
    return arithmetic.complete(inv, rate, is_intra_invoice(inv, business["state_code"]))
