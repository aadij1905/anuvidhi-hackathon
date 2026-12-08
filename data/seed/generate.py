"""Deterministic synthetic dataset for Gupta Hardware & Cement (Ludhiana, 03), quarter 2026-27-Q3 (Oct-Dec 2026).

Writes (all committed, so hashes stay stable for the replay cache):
  dataset.json       business, CA, parties, 60 ledger invoices (ground truth), demo bills, voice clips, recon labels
  gstr2b.json        2B/IMS supply lines for the quarter     ims.json   IMS actions (all PENDING)
  invoices/*.png|pdf rendered bills (printed, thermal, handwritten, smudged, PDF)
  voice/*.wav        Hinglish voice notes (macOS `say -v Lekha` if available, else a tone placeholder)
  ../llm_cache.json  "fixture" entries = ground-truth extractions keyed by file hash (never overwrites "recorded")

Run:  python data/seed/generate.py
"""
import json
import math
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))

from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

from app import cache  # noqa: E402
from app.rules import arithmetic, gstin, hsn_rates  # noqa: E402

SEED = ROOT / "data" / "seed"
rng = random.Random(42)
BIZ_STATE = "03"
STATE_NAMES = {"01": "Jammu & Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
               "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh",
               "24": "Gujarat"}

CATALOGUE = {  # hsn: (description, unit, price excl. tax)
    "2523": ("OPC Cement 53 Grade (50kg)", "BAG", 380), "7214": ("TMT Bar Fe500", "KGS", 62.5),
    "3917": ("PVC Pipe 4 inch", "NOS", 450), "3209": ("Exterior Emulsion Paint", "LTR", 220),
    "6907": ("Ceramic Floor Tiles", "BOX", 520), "6910": ("Wash Basin", "NOS", 1400),
    "8205": ("Hand Tool Kit", "NOS", 800), "8544": ("Copper Wire 1.5 sq mm", "MTR", 18),
    "7317": ("Wire Nails", "KGS", 80), "8301": ("Door Lock", "NOS", 350), "4412": ("Plywood 18mm", "NOS", 2200),
    "6815": ("Fly Ash Bricks", "NOS", 7), "2517": ("Stone Aggregate 20mm", "KGS", 1.2),
}


def pan(kind: str, initial: str) -> str:
    L = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return "".join(rng.choice(L) for _ in range(3)) + kind + initial + f"{rng.randint(1000, 9999)}" + rng.choice(L)


def phone() -> str:
    return f"+9198{rng.randint(10000000, 99999999)}"


BUSINESS = {"name": "Gupta Hardware & Cement", "gstin": gstin.make("03", pan("P", "G")), "state_code": "03",
            "filing_frequency": "QRMP", "phone": "+919876500001", "address": "Shop 14, Gill Road, Ludhiana 141003"}
CA = {"name": "CA Ritu Malhotra", "email": "ritu.malhotra@example.com"}

SUPPLIERS = [  # name, state, hsn
    ("Punjab Cement Agencies", "03", "2523"), ("Verma Steel Traders", "03", "7214"),
    ("Bansal Pipes & Fittings", "03", "3917"), ("Ludhiana Paint House", "03", "3209"),
    ("Morbi Ceramics Pvt Ltd", "24", "6907"), ("Singh Sanitary Store", "03", "6910"),
    ("Jalandhar Hand Tools Co", "03", "8205"), ("Delhi Wire Industries", "07", "8544"),
    ("Amritsar Hardware Mart", "03", "7317"), ("Haryana Brick Udyog", "06", "6815"),
    ("Rajasthan Stone Crushers", "08", "2517"), ("Chandigarh Plywood House", "04", "4412"),
]
CUSTOMERS = [
    ("Sharma Traders", "03"), ("Kapoor Builders", "03"), ("Mehta Constructions", "03"), ("Gill Builders", "03"),
    ("Dhillon Contractors", "03"), ("Sandhu Homes", "03"), ("Arora Interiors", "03"), ("Malhotra Estates", "03"),
    ("Bedi Hardware", "03"), ("Grewal Farms & Sheds", "03"), ("Sidhu Infra", "03"), ("Chawla Constructions", "03"),
    ("Khanna Developers", "03"), ("Bajwa Builders", "03"), ("Sekhon Contractors", "03"),
    ("Haryana Infra Projects", "06"), ("Panipat Builders", "06"), ("Delhi Homes Pvt Ltd", "07"),
    ("Tricity Constructions", "04"), ("Himachal Hill Builders", "02"), ("Jammu Construction Co", "01"),
    ("Ganganagar Builders", "08"), ("Saharanpur Traders", "09"), ("Doon Builders", "05"), ("Surat Interiors", "24"),
]


def make_parties():
    parties = []
    for name, st, hsn in SUPPLIERS:
        g = gstin.make(st, pan(rng.choice("CF"), name[0]))
        parties.append({"name": name, "gstin": g, "state_code": st, "phone": phone(), "is_supplier": True,
                        "is_customer": False, "hsn": hsn})
    # F2: Bansal's GSTIN was keyed in wrong at onboarding (checksum char flipped)
    b = parties[2]
    b["true_gstin"] = b["gstin"]
    b["gstin"] = b["gstin"][:14] + ("0" if b["gstin"][14] != "0" else "1")
    assert not gstin.is_valid(b["gstin"])
    for name, st in CUSTOMERS:
        parties.append({"name": name, "gstin": gstin.make(st, pan(rng.choice("CFP"), name[0])), "state_code": st,
                        "phone": phone(), "is_supplier": False, "is_customer": True})
    next(p for p in parties if p["name"] == "Sharma Traders")["aliases"] = ["Sharma ji"]  # what the owner calls them
    return parties


CHOSEN_ENTRY = {"7317": "9/2025-CT(Rate) Sch II S.No. 295"}  # where an HSN has entries at different rates


def amounts(hsn, qty, d, intra, price=None):
    desc, unit, p = CATALOGUE[hsn]
    price = price or p
    found = hsn_rates.lookup(hsn, d, desc)  # official table (data/legal); the description settles 6815
    # 7317: "Wire Nails" are "Nails, tacks ... of iron or steel" (9/2025 Sch II S.No. 295), not "Animal shoe nails" (Sch I 412)
    rate = found["rate"] if found["rate"] is not None else next(
        e["rate"] for e in found["entries"] if e["ref"] == CHOSEN_ENTRY[hsn])
    return {"hsn": hsn, "description": desc, "qty": qty, "unit": unit, "unit_price": price, "rate": rate,
            "cess": 0.0, **arithmetic.split_tax(qty * price, rate, intra)}


def rand_date(start=date(2026, 10, 1), end=date(2026, 11, 24)):
    return start + timedelta(days=rng.randint(0, (end - start).days))


def build_invoices(parties):
    by = {p["name"]: p for p in parties}
    invs = []

    def purchase(key, supplier, inv_no, d, hsn, qty, **extra):
        s = by[supplier]
        invs.append({"key": key, "direction": "PURCHASE", "invoice_no": inv_no, "invoice_date": d.isoformat(),
                     "party_name": supplier, "party_gstin": s["gstin"], "place_of_supply": BIZ_STATE,
                     **amounts(hsn, qty, d, s["state_code"] == BIZ_STATE), **extra})

    # planted purchases
    purchase("P_PAINT_MISSING", "Ludhiana Paint House", "LPH/1187", date(2026, 10, 18), "3209", 100, recon="MISSING_IN_2B")
    purchase("P_TOOLS_MISSING", "Jalandhar Hand Tools Co", "JHT-2231", date(2026, 10, 28), "8205", 20, recon="MISSING_IN_2B")
    purchase("P_STEEL_MISMATCH", "Verma Steel Traders", "VST/26/0456", date(2026, 10, 9), "7214", 800, recon="AMOUNT_MISMATCH")
    purchase("P_BANSAL_ORIG", "Bansal Pipes & Fittings", "BPF/2026/118", date(2026, 10, 22), "3917", 60, recon="EXCLUDED")
    # 17 ordinary purchases (2 of them match only fuzzily in 2B)
    ordinary = [s for s in SUPPLIERS if s[0] != "Bansal Pipes & Fittings"]
    for i in range(17):
        name, _, hsn = ordinary[i % len(ordinary)]
        price = CATALOGUE[hsn][2]
        qty = max(1, round(rng.uniform(8000, 70000) / price))
        prefix = "".join(w[0] for w in name.split()[:3]).upper()
        purchase(f"P_{i:02d}", name, f"{prefix}/{rng.randint(100, 999)}", rand_date(end=date(2026, 11, 20)), hsn, qty,
                 recon="MATCHED", fuzzy=("INVNO" if i == 3 else "DATE" if i == 7 else None))
    # sales: 34 B2B + 5 B2C
    custs = [p for p in parties if p["is_customer"]]
    sales = []
    for i in range(39):
        hsn = rng.choice(list(CATALOGUE))
        price = CATALOGUE[hsn][2]
        d = rand_date()
        if i < 34:
            c = custs[i % len(custs)]
            qty = max(1, round(rng.uniform(5000, 90000) / price))
            sales.append({"direction": "SALE", "invoice_date": d.isoformat(), "party_name": c["name"],
                          "party_gstin": c["gstin"], "place_of_supply": c["state_code"],
                          **amounts(hsn, qty, d, c["state_code"] == BIZ_STATE)})
        else:
            qty = max(1, round(rng.uniform(800, 9000) / price))
            sales.append({"direction": "SALE", "invoice_date": d.isoformat(), "party_name": "Cash Sale",
                          "party_gstin": None, "place_of_supply": BIZ_STATE, **amounts(hsn, qty, d, True)})
    sales.sort(key=lambda s: s["invoice_date"])
    for n, s in enumerate(sales, 101):
        s.update(key=f"S_{n}", invoice_no=f"GHC/26-27/{n:04d}")
    return invs + sales


DEMO = [  # bills sent during the live demo (not pre-loaded in the ledger)
    # F1: cement billed at 28% after GST 2.0; 9/2025-CT(Rate) Sch II S.No. 9 puts Portland cement at 9% CGST (18%)
    {"key": "DEMO_F1_OLD_RATE", "planted": "F1", "style": "printed", "direction": "PURCHASE",
     "supplier": "Punjab Cement Agencies", "invoice_no": "PCA/1042", "invoice_date": "2026-11-20", "hsn": "2523",
     "qty": 200, "billed_rate": 28, "expect": ["RATE_MISMATCH"]},
    {"key": "DEMO_F2F3_GSTIN_DUP", "planted": "F2,F3", "style": "printed", "direction": "PURCHASE",
     "supplier": "Bansal Pipes & Fittings", "copy_of": "P_BANSAL_ORIG", "expect": ["INVALID_GSTIN", "DUPLICATE_INVOICE"]},
    {"key": "DEMO_F4_INTERSTATE", "planted": "F4", "style": "printed", "direction": "SALE",
     "customer": "Haryana Infra Projects", "invoice_no": "GHC/26-27/0175", "invoice_date": "2026-11-24", "hsn": "2523",
     "qty": 150, "wrong_split": True, "expect": ["POS_TAX_TYPE_MISMATCH"]},
    {"key": "DEMO_F5_SMUDGED", "planted": "F5", "style": "smudged", "direction": "PURCHASE",
     "supplier": "Amritsar Hardware Mart", "invoice_no": "AHM/791", "invoice_date": "2026-11-23", "hsn": "7317",
     "qty": 50, "total_only": True, "smudge_alt": 4270, "expect": ["LOW_CONFIDENCE"]},
]

VOICE = [
    ("sharma_cement", "Sharma ji ko 40 bori cement bheja, 18 hazaar ka bill",
     "शर्मा जी को चालीस बोरी सीमेंट भेजा, अठारह हज़ार का बिल", "Sharma Traders", "cement", 40, "BAG", 18000),
    ("kapoor_paint", "Kapoor Builders ko 30 dabbe paint bheje, 26 hazaar ka bill",
     "कपूर बिल्डर्स को तीस डब्बे पेंट भेजे, छब्बीस हज़ार का बिल", "Kapoor Builders", "paint", 30, "LTR", 26000),
    ("mehta_pipe", "Mehta Constructions ko 100 pipe bheje, 53 hazaar ka bill",
     "मेहता कंस्ट्रक्शंस को सौ पाइप भेजे, तिरेपन हज़ार का बिल", "Mehta Constructions", "pvc pipe", 100, "NOS", 53000),
    ("gill_bricks", "Gill Builders ko 500 fly ash eent bheji, 3700 rupaye",
     "गिल बिल्डर्स को पाँच सौ फ्लाई ऐश ईंट भेजी, सैंतीस सौ रुपये", "Gill Builders", "fly ash bricks", 500, "NOS", 3700),
    ("dhillon_tmt", "Dhillon Contractors ko 500 kilo sariya bheja, 37 hazaar ka bill",
     "ढिल्लों कॉन्ट्रैक्टर्स को पाँच सौ किलो सरिया भेजा, सैंतीस हज़ार का बिल", "Dhillon Contractors", "sariya", 500, "KGS", 37000),
]

# ---------------------------------------------------------------- rendering
FONT_DIRS = [Path("/System/Library/Fonts/Supplemental"), Path("/System/Library/Fonts"), Path("/Library/Fonts"),
             Path("/usr/share/fonts/truetype/dejavu")]


def font(names, size):
    for n in names:
        for d in FONT_DIRS:
            if (d / n).exists():
                return ImageFont.truetype(str(d / n), size)
    return ImageFont.load_default(size)


F = {
    "sans": lambda s: font(["Arial.ttf", "Helvetica.ttc", "DejaVuSans.ttf"], s),
    "bold": lambda s: font(["Arial Bold.ttf", "DejaVuSans-Bold.ttf"], s),
    "mono": lambda s: font(["Courier New.ttf", "Menlo.ttc", "DejaVuSansMono.ttf"], s),
    "hand": lambda s: font(["Bradley Hand Bold.ttf", "Chalkboard.ttc", "DejaVuSans-Oblique.ttf"], s),
}


def dmy(iso):
    y, m, d = iso.split("-")
    return f"{d}-{m}-{y}"


def money(x):
    return f"{x:,.2f}"


def render_printed(inv, seller, buyer):
    W, H = 1000, 1150
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    d.text((40, 30), seller["name"], font=F["bold"](40), fill="black")
    d.text((40, 85), seller.get("address", f"{STATE_NAMES[seller['state_code']]}, India"), font=F["sans"](22), fill="#333")
    d.text((40, 115), f"GSTIN: {seller['gstin']}", font=F["sans"](24), fill="black")
    d.text((W // 2 - 90, 165), "TAX INVOICE", font=F["bold"](32), fill="black")
    d.line((40, 215, W - 40, 215), fill="black", width=2)
    d.text((40, 235), f"Invoice No: {inv['invoice_no']}", font=F["sans"](26), fill="black")
    d.text((640, 235), f"Date: {dmy(inv['invoice_date'])}", font=F["sans"](26), fill="black")
    d.text((40, 285), f"Bill To: {buyer['name']}", font=F["sans"](26), fill="black")
    d.text((40, 320), f"GSTIN: {buyer['gstin']}" if buyer.get("gstin") else "Unregistered (B2C)", font=F["sans"](24), fill="black")
    pos = inv["place_of_supply"]
    d.text((40, 355), f"Place of Supply: {pos}-{STATE_NAMES.get(pos, '')}", font=F["sans"](24), fill="black")
    y = 420
    d.rectangle((40, y, W - 40, y + 45), outline="black", width=2, fill="#eeeeee")
    cols = [(50, "Description"), (430, "HSN"), (540, "Qty"), (650, "Rate"), (800, "Amount")]
    for x, t in cols:
        d.text((x, y + 10), t, font=F["bold"](22), fill="black")
    y += 55
    for x, t in zip([c[0] for c in cols], [inv["description"], inv["hsn"], f"{inv['qty']:g} {inv['unit']}",
                                          money(inv["unit_price"]), money(inv["taxable_value"])]):
        d.text((x, y), str(t), font=F["sans"](22), fill="black")
    y += 70
    d.line((40, y, W - 40, y), fill="black", width=1)
    lines = [("Taxable Value", inv["taxable_value"])]
    if inv["igst"]:
        lines.append((f"IGST @ {inv['rate']:g}%", inv["igst"]))
    else:
        lines += [(f"CGST @ {inv['rate'] / 2:g}%", inv["cgst"]), (f"SGST @ {inv['rate'] / 2:g}%", inv["sgst"])]
    for label, v in lines:
        y += 45
        d.text((560, y), label, font=F["sans"](24), fill="black")
        d.text((800, y), money(v), font=F["sans"](24), fill="black")
    y += 60
    d.text((560, y), "TOTAL (Rs)", font=F["bold"](28), fill="black")
    d.text((800, y), money(inv["total"]), font=F["bold"](28), fill="black")
    d.text((680, H - 80), "Authorised Signatory", font=F["sans"](22), fill="#444")
    return im, y


def render_thermal(inv, seller, buyer):
    W, H = 460, 760
    im = Image.new("RGB", (W, H), "#fbfbf8")
    d = ImageDraw.Draw(im)
    m = F["mono"](20)
    y = 20
    rows = [seller["name"][:30], f"GSTIN {seller['gstin']}", "-" * 34, f"Bill: {inv['invoice_no']}",
            f"Date: {dmy(inv['invoice_date'])}", f"To: {buyer['name'][:28]}",
            f"GSTIN {buyer['gstin']}" if buyer.get("gstin") else "B2C", "-" * 34, inv["description"][:30],
            f"HSN {inv['hsn']}  {inv['qty']:g} {inv['unit']} x {inv['unit_price']:g}", f"Taxable    {money(inv['taxable_value'])}"]
    if inv["igst"]:
        rows.append(f"IGST {inv['rate']:g}%   {money(inv['igst'])}")
    else:
        rows += [f"CGST {inv['rate'] / 2:g}%   {money(inv['cgst'])}", f"SGST {inv['rate'] / 2:g}%   {money(inv['sgst'])}"]
    rows += ["-" * 34, f"TOTAL Rs   {money(inv['total'])}", "-" * 34, "  Thank you, visit again"]
    total_y = 0
    for r in rows:
        if r.startswith("TOTAL"):
            total_y = y
        d.text((16, y), r, font=m, fill="#222")
        y += 32
    return im, total_y


def render_hand(inv, seller, buyer, total_only=False):
    W, H = 900, 1000
    im = Image.new("RGB", (W, H), (250, 246, 228))
    d = ImageDraw.Draw(im)
    for yy in range(140, H, 56):
        d.line((30, yy, W - 30, yy), fill=(190, 205, 230), width=1)
    h, ink = F["hand"](34), (20, 30, 110)
    d.text((40, 30), seller["name"], font=F["hand"](46), fill=ink)
    rows = [f"GSTIN {seller['gstin']}", f"Bill No. {inv['invoice_no']}      Date {dmy(inv['invoice_date'])}",
            f"M/s {buyer['name']}", f"GSTIN {buyer['gstin']}" if buyer.get("gstin") else "",
            f"{inv['description']}  ({inv['qty']:g} {inv['unit']})" + ("" if total_only else f"  HSN {inv['hsn']}")]
    if not total_only:
        rows += [f"Amount  {money(inv['taxable_value'])}",
                 f"IGST {inv['rate']:g}%  {money(inv['igst'])}" if inv["igst"] else
                 f"CGST+SGST {inv['rate']:g}%  {money(inv['cgst'] + inv['sgst'])}"]
    else:
        rows.append(f"GST {inv['rate']:g}% included")
    y = 100
    for r in rows:
        d.text((50, y), r, font=h, fill=ink)
        y += 56
    total_y = y
    d.text((50, y), f"Total Rs {money(inv['total'])}/-", font=F["hand"](40), fill=ink)
    return im.rotate(1.2, expand=False, fillcolor=(250, 246, 228)), total_y


def smudge(im, total_y):
    r = random.Random(7)
    im = im.filter(ImageFilter.GaussianBlur(1.6))
    px = im.load()
    for _ in range(im.width * im.height // 25):
        x, y = r.randrange(im.width), r.randrange(im.height)
        g = r.randint(90, 200)
        px[x, y] = (g, g, g)
    d = ImageDraw.Draw(im, "RGBA")
    d.ellipse((190, total_y - 10, 470, total_y + 55), fill=(120, 100, 60, 205))
    return im.filter(ImageFilter.GaussianBlur(0.8))


def render(inv, parties_by, style, total_only=False):
    biz = dict(BUSINESS)
    other = parties_by.get(inv["party_name"]) or {"name": inv["party_name"], "gstin": None, "state_code": "03"}
    other = dict(other, gstin=inv.get("party_gstin"))
    seller, buyer = (other, biz) if inv["direction"] == "PURCHASE" else (biz, other)
    if style in ("printed", "pdf"):
        return render_printed(inv, seller, buyer)[0]
    if style == "thermal":
        return render_thermal(inv, seller, buyer)[0]
    im, ty = render_hand(inv, seller, buyer, total_only)
    return smudge(im, ty) if style == "smudged" else im


def save(im, name, style):
    ext = {"pdf": ".pdf", "printed": ".png"}.get(style, ".jpg")  # phone photos of paper bills are JPEGs
    path = SEED / "invoices" / (name + ext)
    if style == "pdf":
        im.save(path, "PDF", resolution=150)
    elif ext == ".jpg":
        im.save(path, quality=82)
    else:
        im.save(path, optimize=True)
    return path


# ---------------------------------------------------------------- voice
def make_voice(name, tts_text):
    path = SEED / "voice" / f"{name}.wav"
    if shutil.which("say") and shutil.which("afconvert"):
        with tempfile.TemporaryDirectory() as t:
            aiff = Path(t) / "v.aiff"
            subprocess.run(["say", "-v", "Lekha", "-o", str(aiff), tts_text], check=True)
            subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", str(aiff), str(path)], check=True)
        return path, "tts"
    with wave.open(str(path), "w") as w:  # placeholder tone (real ASR needs a real recording)
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        freq = 300 + 20 * len(name)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * freq * i / 16000)))
                               for i in range(16000 * 2)))
    return path, "tone"


# ---------------------------------------------------------------- fixtures
def extraction(inv, parties_by, conf, total_only=False, alt=None):
    biz = {"name": BUSINESS["name"], "gstin": BUSINESS["gstin"]}
    other = {"name": inv["party_name"], "gstin": inv.get("party_gstin")}
    seller, buyer = (other, biz) if inv["direction"] == "PURCHASE" else (biz, other)
    e = {"direction": None, "party_name": None, "seller_name": seller["name"], "seller_gstin": seller["gstin"],
         "buyer_name": buyer["name"], "buyer_gstin": buyer["gstin"], "invoice_no": inv["invoice_no"],
         "invoice_date": inv["invoice_date"], "place_of_supply": inv["place_of_supply"],
         "hsn": None if total_only else inv["hsn"], "description": inv["description"], "qty": inv["qty"],
         "unit": inv["unit"], "unit_price": None if total_only else inv["unit_price"],
         "taxable_value": None if total_only else inv["taxable_value"], "rate": inv["rate"],
         "cgst": None if total_only else inv["cgst"], "sgst": None if total_only else inv["sgst"],
         "igst": None if total_only else inv["igst"], "cess": None, "total": inv["total"]}
    fc = [{"field": k, "confidence": conf, "alternatives": []} for k, v in e.items() if v is not None]
    if alt is not None:
        fc = [f for f in fc if f["field"] != "total"] + [
            {"field": "total", "confidence": 0.62, "alternatives": [money(inv["total"]), money(alt)]}]
    e["field_confidence"] = fc
    return e


def main():
    for sub in ("invoices", "voice"):
        shutil.rmtree(SEED / sub, ignore_errors=True)
        (SEED / sub).mkdir(parents=True)
    parties = make_parties()
    by = {p["name"]: p for p in parties}
    invoices = build_invoices(parties)
    assert len(invoices) == 60, len(invoices)

    styles = ["printed"] * 30 + ["thermal"] * 12 + ["handwritten"] * 11 + ["smudged"] * 2 + ["pdf"] * 5
    rng.shuffle(styles)
    fixtures = []
    for inv, style in zip(invoices, styles):
        inv["style"] = style
        im = render(inv, by, style)
        path = save(im, inv["key"].lower(), style)
        inv["file"] = str(path.relative_to(ROOT / "data"))
        inv["source"] = "PDF" if style == "pdf" else "PHOTO"
        conf = {"printed": 0.97, "pdf": 0.98, "thermal": 0.93, "handwritten": 0.9, "smudged": 0.9}[style]
        fixtures.append((path, extraction(inv, by, conf, alt=round(inv["total"] * 0.9) if style == "smudged" else None)))

    demo = []
    for spec in DEMO:
        if spec.get("copy_of"):
            orig = next(i for i in invoices if i["key"] == spec["copy_of"])
            inv = {k: v for k, v in orig.items() if k not in ("key", "recon", "style", "file", "source", "fuzzy")}
        elif spec["direction"] == "PURCHASE":
            s = by[spec["supplier"]]
            d = date.fromisoformat(spec["invoice_date"])
            inv = {"direction": "PURCHASE", "invoice_no": spec["invoice_no"], "invoice_date": spec["invoice_date"],
                   "party_name": s["name"], "party_gstin": s["gstin"], "place_of_supply": BIZ_STATE,
                   **amounts(spec["hsn"], spec["qty"], d, s["state_code"] == BIZ_STATE)}
            if spec.get("billed_rate"):  # F1: printed on a stale pre-GST 2.0 template
                inv.update(rate=spec["billed_rate"], **arithmetic.split_tax(inv["taxable_value"], spec["billed_rate"],
                                                                            s["state_code"] == BIZ_STATE))
        else:
            c = by[spec["customer"]]
            d = date.fromisoformat(spec["invoice_date"])
            inv = {"direction": "SALE", "invoice_no": spec["invoice_no"], "invoice_date": spec["invoice_date"],
                   "party_name": c["name"], "party_gstin": c["gstin"], "place_of_supply": c["state_code"],
                   **amounts(spec["hsn"], spec["qty"], d, True)}  # F4: billed CGST+SGST although inter-state
        inv.update(key=spec["key"], planted=spec["planted"], expect=spec["expect"], style=spec["style"])
        im = render(inv, by, spec["style"], total_only=spec.get("total_only", False))
        path = save(im, spec["key"].lower(), spec["style"])
        inv["file"] = str(path.relative_to(ROOT / "data"))
        fixtures.append((path, extraction(inv, by, 0.96, total_only=spec.get("total_only", False),
                                          alt=spec.get("smudge_alt"))))
        demo.append(inv)

    voice = []
    for name, transcript, tts, party, desc, qty, unit, total in VOICE:
        path, kind = make_voice(name, tts)
        voice.append({"key": f"V_{name}", "file": str(path.relative_to(ROOT / "data")), "transcript": transcript,
                      "audio": kind, "party_name": party, "description": desc, "qty": qty, "unit": unit, "total": total})
        audio = path.read_bytes()
        cache.put(cache.key("asr", audio), transcript, "asr", source="fixture")
        ext = {"direction": "SALE", "party_name": party.split()[0] + (" ji" if name == "sharma_cement" else ""),
               "description": desc, "qty": qty, "unit": unit, "total": total}
        if name != "sharma_cement":
            ext["party_name"] = party
        ext["field_confidence"] = [{"field": k, "confidence": 0.92, "alternatives": []} for k in ext]
        cache.put(cache.key("extract_voice", None, transcript), ext, "extract_voice", source="fixture")

    for path, ext in fixtures:
        cache.put(cache.key("extract_document", path.read_bytes()), ext, "extract_document", source="fixture")

    # ---- GSTR-2B / IMS for the quarter: everything the suppliers actually filed
    lines = []
    for inv in invoices:  # demo bills (Nov 20/23) are not filed yet: their suppliers' IFF is due 13 Dec
        if inv["direction"] != "PURCHASE" or inv.get("recon") in ("MISSING_IN_2B", "EXCLUDED"):
            continue
        s = by[inv["party_name"]]
        line = {"ctin": s.get("true_gstin", s["gstin"]), "trdnm": s["name"], "inum": inv["invoice_no"],
                "dt": dmy(inv["invoice_date"]), "txval": inv["taxable_value"], "igst": inv["igst"],
                "cgst": inv["cgst"], "sgst": inv["sgst"], "cess": 0.0}
        if inv.get("recon") == "AMOUNT_MISMATCH":
            line.update(txval=48000.0, cgst=4320.0, sgst=4320.0)
        if inv.get("fuzzy") == "INVNO":
            line["inum"] = inv["invoice_no"] + "A"  # supplier keyed a stray suffix: only fuzzy matching pairs it
        if inv.get("fuzzy") == "DATE":
            line["dt"] = dmy((date.fromisoformat(inv["invoice_date"]) + timedelta(days=2)).isoformat())
        lines.append(line)
    amr = by["Amritsar Hardware Mart"]  # supplier filed it, we never booked it
    lines.append({"ctin": amr["gstin"], "trdnm": amr["name"], "inum": "AHM/778", "dt": "12-11-2026", "txval": 9000.0,
                  "igst": 0.0, "cgst": 810.0, "sgst": 810.0, "cess": 0.0, "missing_in_books": True})
    months = {}
    for ln in lines:
        months.setdefault(ln["dt"][3:5] + ln["dt"][6:], []).append(ln)
    gstr2b = {"gstin": BUSINESS["gstin"], "note": "Synthetic. Shape follows the public GSTR-2B JSON loosely.",
              "periods": [{"rtnprd": p, "docdata": {"b2b": [
                  {"ctin": ctin, "trdnm": next(l["trdnm"] for l in ls if l["ctin"] == ctin),
                   "inv": [{k: v for k, v in l.items() if k not in ("ctin", "trdnm")} for l in ls if l["ctin"] == ctin]}
                  for ctin in sorted({l["ctin"] for l in ls})]}} for p, ls in sorted(months.items())]}
    ims = {"gstin": BUSINESS["gstin"], "actions": [{"ctin": l["ctin"], "inum": l["inum"], "action": "PENDING"} for l in lines]}

    risk = sum(i["cgst"] + i["sgst"] + i["igst"] for i in invoices if i.get("recon") == "MISSING_IN_2B")
    assert risk == 6840, risk
    dataset = {"business": BUSINESS, "ca": CA, "period": "2026-27-Q3", "demo_today": "2026-11-25",
               "parties": parties, "invoices": invoices, "demo": demo, "voice": voice,
               "recon_labels": {"itc_at_risk": risk, "missing_in_books": ["AHM/778"]}}
    (SEED / "dataset.json").write_text(json.dumps(dataset, indent=1, ensure_ascii=False))
    (SEED / "gstr2b.json").write_text(json.dumps(gstr2b, indent=1))
    (SEED / "ims.json").write_text(json.dumps(ims, indent=1))
    print(f"ok: {len(invoices)} invoices, {len(demo)} demo bills, {len(voice)} voice ({voice[0]['audio']}), "
          f"{len(lines)} 2B lines, ITC at risk {risk}")


if __name__ == "__main__":
    main()
