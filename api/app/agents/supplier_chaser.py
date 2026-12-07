"""Drafts polite supplier reminders (EN + Hinglish) for MISSING_IN_2B bills. Templates, not an LLM:
the message quotes invoice numbers and amounts, and those must be exact."""
from datetime import date

from app import config
from app.agents.itc_reconciler import inr


def _dmy(iso: str) -> str:
    return date.fromisoformat(iso[:10]).strftime("%d %b %Y")


def drafts(results: list[dict], parties: dict[str, dict], business_name: str) -> list[dict]:
    by_party: dict[str, list[dict]] = {}
    for r in results:
        if r["category"] == "MISSING_IN_2B" and r["itc_at_risk"]:  # only suppliers who are actually late
            by_party.setdefault(r["detail"]["party"], []).append(r["detail"])
    out = []
    for name, bills in by_party.items():
        listing = "\n".join(f"• Invoice {b['invoice_no']} dated {_dmy(b['invoice_date'])}, "
                            f"taxable ₹{inr(b['books_taxable'])}, GST ₹{inr(b['books_tax'])}" for b in bills)
        text = (f"Namaste {name} ji 🙏\n\nThis is {business_name}. The following bill(s) are not showing in our GSTR-2B/IMS yet:\n"
                f"{listing}\n\nKindly upload them in your GSTR-1/IFF so we can claim ITC. Thank you!\n\n"
                f"Hinglish: Aapke upar wale bill abhi hamare GSTR-2B mein nahi dikh rahe. Kripya GSTR-1/IFF mein "
                f"upload kar dijiye taaki ITC mil sake. Dhanyavaad!")
        p = parties.get(name, {})
        out.append({"party": name, "phone": config.NUDGE_TEST_PHONE or p.get("phone"), "text": text,
                    "itc": round(sum(b["books_tax"] for b in bills), 2), "invoices": [b["invoice_no"] for b in bills]})
    return out
