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


# Characters a reader (human or OCR/vision model) commonly confuses, by what the position must hold.
AS_LETTER = {"0": "OD", "1": "IL", "2": "Z", "5": "S", "6": "G", "7": "T", "8": "B"}
AS_DIGIT = {"O": "0", "D": "0", "Q": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "G": "6", "T": "7", "B": "8"}
SHAPE = "DDLLLLLDDDDL?Z?"  # D digit, L letter, ? either, Z the literal 'Z'


def repair(raw: str | None) -> str | None:
    """Fix look-alike misreads (O/0, I/1, S/5, B/8...) only where the format forbids the character read, and only
    if exactly one repaired candidate passes the checksum. Returns the valid GSTIN, or None if not repairable."""
    g = (raw or "").upper().replace(" ", "")
    if is_valid(g):
        return g
    if len(g) != 15:
        return None
    options = []
    for ch, want in zip(g, SHAPE):
        if want == "D" and not ch.isdigit():
            options.append(AS_DIGIT.get(ch, ""))
        elif want == "L" and not ch.isalpha():
            options.append(AS_LETTER.get(ch, ""))
        elif want == "Z" and ch != "Z":
            options.append("Z")
        else:
            options.append(ch)
    candidates = [""]
    for opts in options:
        candidates = [c + o for c in candidates for o in opts][:256]
    valid = {c for c in candidates if is_valid(c)}
    return valid.pop() if len(valid) == 1 else None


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
