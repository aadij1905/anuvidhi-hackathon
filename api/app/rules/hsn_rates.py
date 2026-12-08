"""HSN -> GST rate, from the official goods rate notifications only (data/gst_goods_rates.json, built by
data/legal/tools/build_goods_rates.py from 9/2025, 10/2025 and 14/2025-CT(Rate) plus their amendments).

Lookup: entries in force on the bill date whose code is a prefix of the HSN (and whose "other than" codes are not),
most specific code wins. An HSN with no specific entry falls under 9/2025 Schedule II S.No. 639 ("goods which are not
specified in Schedule I, III, IV, V, VI or VII"). Several entries can share a code with different rates (they differ by
description, e.g. 3304 "Talcum powder, Face powder" 5% vs "Beauty or make-up preparations" 18%): then the owner picks.
ponytail: "Any Chapter" entries that depend only on the description (e.g. drugs, Sch I S.No. 226) are not matched by
HSN; they need the description-based classification step."""
import json
import re
from functools import lru_cache

from . import DATA, Issue, as_date, load_yaml

RESIDUAL = "9/2025-CT(Rate) Sch II S.No. 639"


@lru_cache(maxsize=1)
def official() -> dict:
    return json.loads((DATA / "gst_goods_rates.json").read_text(encoding="utf-8"))


def keywords() -> dict:
    return load_yaml("hsn_keywords.yaml")


def _in_force(e: dict, d) -> bool:
    return as_date(e["from"]) <= d and (e["to"] is None or d <= as_date(e["to"]))


def candidates(hsn: str | None, on_date) -> list[dict]:
    """Official entries that can apply to this HSN on this date, most specific first."""
    if not hsn or not on_date:
        return []
    h, d = str(hsn).replace(" ", ""), as_date(on_date)
    if d < as_date(official()["meta"]["valid_from"]):
        return []
    best, hits = 0, []
    for e in official()["entries"]:
        if not _in_force(e, d) or any(h.startswith(x) for x in e["except"]):
            continue
        n = max((len(c) for c in e["codes"] if c != "ANY" and h.startswith(c)), default=0)
        if n > best:
            best, hits = n, [e]
        elif n and n == best:
            hits.append(e)
    if not hits:
        hits = [e for e in official()["entries"] if e["ref"] == RESIDUAL and _in_force(e, d)]
    return hits


def _named(item: str, entry_desc: str) -> bool:
    """Does the official entry name this item? "[other than …]" / "(other than …)" parts are ignored, so
    "Articles of stone … [other than Fly ash bricks]" does not name fly ash bricks."""
    text = re.sub(r"[\[(][^\])]*other than[^\])]*[\])]", " ", entry_desc, flags=re.I).lower()
    words = [w for w in re.findall(r"[a-z]+", item.lower()) if len(w) > 2]
    return bool(words) and all(re.search(rf"\b{w}", text) for w in words)


def lookup(hsn: str | None, on_date, description: str | None = None) -> dict | None:
    """One answer when every applicable entry agrees on the rate; `rates` lists them all when they don't.
    With several rates, an item description that only one entry names settles it ("fly ash bricks" -> 14/2025)."""
    hits = candidates(hsn, on_date)
    if not hits:
        return None
    if description and len({e["rate"] for e in hits}) > 1:
        named = [e for e in hits if _named(description, e["description"])]
        if named and len({e["rate"] for e in named}) == 1:
            hits = named
    rates = sorted({e["rate"] for e in hits})
    kw = next((k for k in keywords()["entries"] if str(hsn).startswith(k["hsn_prefix"])), None)
    e = hits[0]
    return {"rate": e["rate"] if len(rates) == 1 else None, "rates": rates, "entries": hits,
            "desc": _short(e["description"]), "ref": e["ref"], "uqc": kw and kw["uqc"]}


def _short(desc: str, n: int = 60) -> str:
    return desc if len(desc) <= n else desc[:n].rsplit(" ", 1)[0] + "…"


def hsn_for_description(desc: str | None) -> str | None:
    """Keyword match used when the bill/voice note names the goods but not the HSN."""
    text = (desc or "").lower()
    best = None
    for e in keywords()["entries"]:
        for kw in e.get("keywords", []):
            if kw in text and (best is None or len(kw) > best[0]):
                best = (len(kw), e["hsn_prefix"])
    return best[1] if best else None


def check(inv: dict, business_state: str) -> list[Issue]:
    from .arithmetic import split_tax
    from .pos import is_intra_invoice

    hsn, rate, d = inv.get("hsn"), inv.get("rate"), inv.get("invoice_date")
    if not hsn:
        return [Issue("HSN_UNKNOWN", "WARN", "hsn", "No HSN code for this item, so GST was taken as 18%. Add the item "
                      "in Products with its HSN code to get the right rate.",
                      "Is item ka HSN code nahi mila, isliye 18% GST lagaya. Products mein item aur HSN jodiye.", None)]
    found = lookup(hsn, d, inv.get("description")) if d else None
    if found is None:
        return [Issue("RATE_NOT_CHECKED", "WARN", "rate",
                      f"Rates before {official()['meta']['valid_from']} are not loaded, so the rate on this bill was not "
                      "checked.", "Purane bill ka rate check nahi hua.", None)]
    intra = is_intra_invoice(inv, business_state)
    stated = inv.get("bill_states_taxes", any(inv.get(k) for k in ("cgst", "sgst", "igst")))
    if inv.get("total") and not stated:  # "5k ka bill": the total is fixed, re-derive the tax from it
        fixes = [{"rate": r, "taxable_value": None, "cgst": None, "sgst": None, "igst": None} for r in found["rates"]]
    else:
        fixes = [{"rate": r, **split_tax(inv.get("taxable_value") or 0, r, intra, inv.get("cess") or 0)}
                 for r in found["rates"]]
    guessed = inv.get("hsn_suggested") and not inv.get("hsn_confirmed")
    if guessed:  # the HSN came from Claude: the owner's tap confirms it (and the rate, when several apply)
        fixes = [{**f, "hsn_confirmed": True} for f in fixes]
    item = inv.get("description") or "this item"
    if guessed and len(fixes) == 1:
        return [Issue("HSN_SUGGESTED", "BLOCK", "hsn",
                      f"I think {item} is HSN {hsn} ({found['desc']}), {found['rate']:g}% GST under {found['ref']}. "
                      "Is that right?", f"Mujhe lagta hai {item} HSN {hsn} hai, {found['rate']:g}% GST. Sahi hai?",
                      fixes[0])]
    if len(fixes) > 1 and (guessed or (inv.get("rate_stated") is False and not inv.get("rate_confirmed"))):  # ask
        listing = "; ".join(f"{e['rate']:g}% for {_short(e['description'], 45)} ({e['ref']})" for e in found["entries"])
        lead = f"I think {item} is HSN {hsn}. " if guessed else ""
        return [Issue("RATE_CHOICE", "BLOCK", "rate", f"{lead}GST on HSN {hsn} depends on the item: {listing}. Which is it?",
                      f"Is HSN par maal ke hisaab se {' ya '.join(f'{r:g}%' for r in found['rates'])} GST lagta hai. "
                      "Kaunsa sahi hai?", {**fixes[0], "choices": fixes})]
    if rate is None or float(rate) in found["rates"]:
        return []
    if len(fixes) == 1:
        return [Issue("RATE_MISMATCH", "BLOCK", "rate",
                      f"Billed {rate:g}% but HSN {hsn} ({found['desc']}) is {found['rate']:g}% under {found['ref']}.",
                      f"Bill mein {rate:g}% hai, par is maal par {found['rate']:g}% lagta hai ({found['ref']}).", fixes[0])]
    listing = "; ".join(f"{e['rate']:g}% for {_short(e['description'], 45)} ({e['ref']})" for e in found["entries"])
    return [Issue("RATE_MISMATCH", "BLOCK", "rate",
                  f"Billed {rate:g}% but HSN {hsn} is {' or '.join(f'{r:g}%' for r in found['rates'])} depending on the "
                  f"item: {listing}. Which is it?",
                  f"Bill mein {rate:g}% hai. Is HSN par maal ke hisaab se {' ya '.join(f'{r:g}%' for r in found['rates'])} "
                  "lagta hai. Kaunsa sahi hai?", {**fixes[0], "choices": fixes})]
