"""GSTIN format + Modulus-36 checksum."""
import re

from . import Issue

CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
PATTERN = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def check_char(first14: str) -> str:
    total = 0
    for i, c in enumerate(first14):
        p = CHARSET.index(c) * (1 if i % 2 == 0 else 2)
        total += p // 36 + p % 36
    return CHARSET[(36 - total % 36) % 36]


def is_valid(gstin: str | None) -> bool:
    g = (gstin or "").strip().upper()
    return bool(PATTERN.match(g)) and check_char(g[:14]) == g[14]


def make(state_code: str, pan: str, entity: str = "1") -> str:
    base = f"{state_code}{pan}{entity}Z"
    return base + check_char(base)


def validate(gstin: str, field: str = "party_gstin") -> list[Issue]:
    if is_valid(gstin):
        return []
    g = (gstin or "").strip().upper()
    why = "format" if not PATTERN.match(g) else "checksum"
    return [Issue(
        "INVALID_GSTIN", "BLOCK", field,
        f"GSTIN {g} is invalid ({why} failed). ITC cannot be claimed on an invalid GSTIN.",
        f"GSTIN {g} galat hai ({why} fail). Is bill par ITC nahi milega.",
        None,
    )]
