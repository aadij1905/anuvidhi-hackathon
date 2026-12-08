"""Deterministic GST rules. Pure functions, no I/O except reading the dated YAML tables. No LLM calls here."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

import yaml

DATA = Path(__file__).parent / "data"


NO_TAX_SCHEMES = ("COMPOSITION", "UNREGISTERED")  # sales carry no GST: s.10(4) / s.32(1)


@dataclass
class Issue:
    code: str
    severity: str  # BLOCK | WARN
    field: str
    message_en: str
    message_hi: str
    suggested_fix: dict | None = field(default=None)

    def to_dict(self) -> dict:
        return asdict(self)


_yaml_cache: dict[str, dict] = {}


def load_yaml(name: str) -> dict:
    if name not in _yaml_cache:
        _yaml_cache[name] = yaml.safe_load((DATA / name).read_text())
    return _yaml_cache[name]


def as_date(d) -> date:
    return d if isinstance(d, date) else date.fromisoformat(str(d)[:10])


def run_all(inv: dict, business_state: str, existing: list[dict] = ()) -> list[Issue]:
    """Run every invoice-level rule. `inv` uses the canonical invoice dict keys (see agents/intake.py)."""
    from . import arithmetic, composition, duplicates, eway, gstin, hsn_rates, invoice_rules, pos, unregistered

    issues: list[Issue] = []
    if inv.get("party_gstin"):
        issues += gstin.validate(inv["party_gstin"])
    no_tax_sale = inv.get("business_scheme") in NO_TAX_SCHEMES and inv.get("direction") == "SALE"
    if no_tax_sale:  # no GST on its sales, so no rate or CGST/IGST check either
        issues += composition.check(inv, business_state) + unregistered.check(inv, business_state)
    else:
        issues += hsn_rates.check(inv, business_state)
        issues += pos.check(inv, business_state)
    issues += arithmetic.check(inv)
    issues += duplicates.check(inv, existing)
    issues += eway.check(inv, business_state)
    issues += invoice_rules.check(inv)
    return issues
