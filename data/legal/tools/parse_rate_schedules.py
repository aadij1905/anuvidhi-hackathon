"""Parse the English schedules of a CGST (Rate) notification text (pdftotext -layout) into entries.
Each entry: schedule, s_no, codes (HSN prefixes as digit strings, or "ANY"), description, cgst_rate.
Run: python parse_rate_schedules.py <notification.txt> > out.json"""
import json
import re
import sys

HEAD = re.compile(r"^\s*Schedule\s+([IVX]+)\s*[–-]\s*([\d.]+)\s*%")
ROW = re.compile(r"^\s{0,8}(\d{1,3})\.\s{2,}(.+)$")
CODE_TOKEN = re.compile(r"^(\d{2,4}(?: \d{2})*(?: \d{2})?|Any Chapter|Chapter \d{1,2}|\d{2,4}(?: \d{2,4})*)$")


def split_codes(text: str) -> tuple[str, str]:
    """'0202, 0203,   All goods ...' -> ('0202, 0203,', 'All goods ...'). The code column starts with a digit,
    "Any Chapter" or "Chapter", and ends at the first run of 2+ spaces."""
    t = text.strip()
    if not re.match(r"^(\d|Any Chapter|Chapter|\[|\(|other than|Except|or any|any Chapter|to \d)", t, re.I):
        return "", t
    parts = re.split(r"\s{2,}", t, maxsplit=1)
    return parts[0], (parts[1] if len(parts) > 1 else "")


def _codes(chunk: str) -> list[str]:
    chunk = re.sub(r"(or|and)(\d)", r"\1 \2", chunk)
    out = []
    for a, b in re.findall(r"(\d{4})\s+to\s+(\d{4})", chunk):  # heading ranges: "5004 to 5006"
        out += [str(n).zfill(4) for n in range(int(a), int(b) + 1)]
    chunk = re.sub(r"\d{4}\s+to\s+\d{4}", " ", chunk)
    for tok in re.split(r",|\bor\b|\band\b|\s{2,}", chunk):
        m = re.match(r"\s*\[?(\d{8}|\d{6}|\d{2,4}(?: \d{2}){0,2})(?!\d)", tok)  # leading code digits only
        t = m.group(1).replace(" ", "") if m else ""
        if t.isdigit() and 2 <= len(t) <= 8:
            out.append(t)
    return out


def codes_of(col: str) -> tuple[list[str], list[str]]:
    """-> (codes, excluded codes). "0507 (Except 050790)" -> (["0507"], ["050790"])."""
    m = re.search(r"(\(|\[)?\s*(Except|other than)", col, re.I)
    main, excl = (col[:m.start()], col[m.end():]) if m else (col, "")
    codes = _codes(main)
    if re.search(r"any\s*Chapter", main, re.I):
        codes = codes + ["ANY"]
    return codes, _codes(excl)


def parse(text: str, marker: str = "NO. 9/2025-Central Tax (Rate)", nil: bool = False) -> list[dict]:
    """nil=True: an exemption notification with one Schedule (10/2025): every entry is nil-rated (0%)."""
    lines = text[text.find(marker):].splitlines()
    entries, sched, rate, cur = [], None, None, None
    for ln in lines:
        if "भारत का राजपत्र" in ln or "THE GAZETTE OF INDIA" in ln:
            continue
        if nil and sched is None and re.match(r"^\s*S\. No\.", ln):
            sched, rate = "NIL", 0.0
            continue
        if nil and sched and re.match(r"^\s*Explanation\.?-", ln):
            break
        m = None if nil else HEAD.match(ln)
        if m:
            sched, rate, cur = m.group(1), float(m.group(2)), None
            continue
        if sched is None:
            continue
        if re.match(r"^\s*Explanation", ln) or re.match(r"^\s*\d\.\s+In this notification", ln):
            if sched == "VII":
                break
        m = ROW.match(ln)
        if m and (cur is None or int(m.group(1)) == cur["s_no"] + 1 or int(m.group(1)) == 1):
            rest_at = m.start(2)
            col, desc = split_codes(m.group(2))
            # description column = where the description text starts on this row (layout keeps it fixed per row)
            desc_col = (ln.index(desc[:20], rest_at + len(col)) if desc else len(ln)) if col else rest_at
            code_col = rest_at if col else (cur["_cc"] if cur else rest_at)  # codes printed on the next line
            cur = {"schedule": sched, "s_no": int(m.group(1)), "code_text": col.strip(), "description": desc.strip(),
                   "cgst_rate": rate, "_dc": desc_col, "_cc": code_col}
            entries.append(cur)
            continue
        if cur and ln.strip():
            dc = cur["_dc"]
            head, tail = ln[:dc - 1], ln[dc - 1:]
            if head.strip() and abs(len(ln) - len(ln.lstrip()) - cur["_cc"]) <= 4:
                cur["code_text"] += " " + head.strip()
                cur["description"] += " " + tail.strip()
            else:
                cur["description"] += " " + ln.strip()
    for e in entries:
        e["codes"], e["except"] = codes_of(e["code_text"])
        e["description"] = re.sub(r"\s+", " ", e["description"]).strip()
        e.pop("_dc"), e.pop("_cc")
    return entries


if __name__ == "__main__":
    txt = open(sys.argv[1], encoding="utf-8").read()
    out = parse(txt, "No. 10/2025-Central Tax (Rate)", nil=True) if "exemption" in sys.argv[1] else parse(txt)
    print(json.dumps(out, ensure_ascii=False, indent=1))
