"""Evaluation harness -> app/eval/eval_report.json (served at GET /eval/report, shown on /eval).

Runs intake over every labelled bill and voice note, compares field by field with ground truth, runs the
reconciler against the labelled 2B, runs the planted-failure suite (F1-F6) and records time-to-log.
In DEMO_MODE=offline with "fixture" cache entries the extraction numbers measure the pipeline, not a model:
the report says so. Record real numbers with DEMO_MODE=online (needs API keys).

Run: python -m app.eval.run_eval
"""
import json
import mimetypes
import time
from datetime import date
from pathlib import Path

from rapidfuzz import fuzz

from app import cache, config
from app.agents import intake, itc_reconciler, validator
from app.rules import run_all

OUT = Path(__file__).parent / "eval_report.json"
TARGETS = {"printed": 0.95, "handwritten": 0.85, "voice": 0.90, "planted": 1.0, "itc_precision": 0.98,
           "itc_recall": 0.98, "time_to_log_s": 15}
EXACT = ("invoice_no", "invoice_date", "party_gstin", "hsn")
AMOUNTS = ("taxable_value", "cgst", "sgst", "igst", "total")


def mtype(path: str) -> str:
    return mimetypes.guess_type(path)[0] or "image/jpeg"


def recorded_seconds(*keys: str) -> float | None:
    """Real provider latency stored when the call was recorded; None for fixtures (no model was called)."""
    ms = [(cache.entry(k) or {}).get("latency_ms") for k in keys]
    return sum(ms) / 1000 if ms and all(ms) else None


def field_ok(f, got, want) -> bool:
    if f in AMOUNTS or f == "rate":
        return got is not None and abs(float(got) - float(want or 0)) <= 1
    if f == "party_name":
        return fuzz.token_sort_ratio(str(got or "").lower(), str(want or "").lower()) >= 90
    return str(got or "").upper() == str(want or "").upper()


def main() -> dict:
    ds = json.loads((config.SEED_DIR / "dataset.json").read_text())
    g2b = json.loads((config.SEED_DIR / "gstr2b.json").read_text())
    biz = ds["business"]
    parties = [{**p, "id": i} for i, p in enumerate(ds["parties"], 1)]
    today = date.fromisoformat(ds["demo_today"])
    sources = {"fixture": 0, "recorded": 0}

    def src(task, media=None, text=None):
        e = cache.entry(cache.key(task, media, text))
        if e:
            sources[e["source"]] += 1

    # ---- document extraction
    buckets = {"printed": [0, 0], "handwritten": [0, 0]}
    rows, times = [], []
    for inv in ds["invoices"]:
        data = (config.DATA_DIR / inv["file"]).read_bytes()
        t0 = time.time()
        try:
            got = intake.normalize(intake.extract_document(data, mtype(inv["file"])), biz, parties, [], today)
        except cache.OfflineMiss:
            rows.append({"key": inv["key"], "error": "offline cache miss"})
            continue
        src("extract_document", data)
        times.append(recorded_seconds(cache.key("extract_document", data)) or (time.time() - t0))
        bucket = "handwritten" if inv["style"] in ("handwritten", "smudged") else "printed"
        fields = {f: field_ok(f, got.get(f), inv.get(f)) for f in (*EXACT, *AMOUNTS, "rate", "party_name")}
        buckets[bucket][0] += sum(fields.values())
        buckets[bucket][1] += len(fields)
        rows.append({"key": inv["key"], "style": inv["style"], "fields_ok": sum(fields.values()), "fields": len(fields),
                     "wrong": [f for f, ok in fields.items() if not ok]})

    # ---- voice: party + total
    v_ok = v_n = 0
    for v in ds["voice"]:
        audio = (config.DATA_DIR / v["file"]).read_bytes()
        t0 = time.time()
        try:
            _, ext = intake.extract_voice(audio, v["file"])
        except cache.OfflineMiss:
            continue
        got = intake.normalize(ext, biz, parties, [], today)
        transcript = cache.get(cache.key("asr", audio))
        src("asr", audio)
        src("extract_voice", None, transcript)
        times.append(recorded_seconds(cache.key("asr", audio), cache.key("extract_voice", None, transcript))
                     or (time.time() - t0))
        v_ok += field_ok("party_name", got["party_name"], v["party_name"]) + field_ok("total", got["total"], v["total"])
        v_n += 2

    # ---- reconciler vs labels
    books = [{**i, "id": n} for n, i in enumerate(ds["invoices"]) if i["direction"] == "PURCHASE" and i["recon"] != "EXCLUDED"]
    lines, n = [], 1000
    for per in g2b["periods"]:
        for sup in per["docdata"]["b2b"]:
            for ln in sup["inv"]:
                d, m, y = ln["dt"].split("-")
                lines.append({"id": n, "supplier_gstin": sup["ctin"], "supplier_name": sup["trdnm"], "invoice_no": ln["inum"],
                              "invoice_date": f"{y}-{m}-{d}", "taxable_value": ln["txval"], "igst": ln["igst"],
                              "cgst": ln["cgst"], "sgst": ln["sgst"]})
                n += 1
    res = itc_reconciler.reconcile(books, lines, today)
    pred = {r["invoice_id"]: r["category"] for r in res if r["invoice_id"] is not None}
    tp = sum(pred[b["id"]] == "MATCHED" and b["recon"] == "MATCHED" for b in books)
    fp = sum(pred[b["id"]] == "MATCHED" and b["recon"] != "MATCHED" for b in books)
    fn = sum(pred[b["id"]] != "MATCHED" and b["recon"] == "MATCHED" for b in books)
    cat_acc = sum(pred[b["id"]] == b["recon"] for b in books) / len(books)
    missing_books = sorted(r["detail"]["invoice_no"] for r in res if r["category"] == "MISSING_IN_BOOKS")
    summ = itc_reconciler.summary(res)

    # ---- planted failures
    existing = [{**i, "id": k} for k, i in enumerate(ds["invoices"])]
    planted = []
    for d in ds["demo"]:
        data = (config.DATA_DIR / d["file"]).read_bytes()
        got = intake.normalize(intake.extract_document(data, mtype(d["file"])), biz, parties, existing, today)
        codes = {i.code for i in run_all(got, biz["state_code"], existing)}
        _, q = validator.review(got, biz["state_code"], existing)
        if validator.low_confidence(got):
            codes.add("LOW_CONFIDENCE")
        ok = set(d["expect"]) <= codes and q is not None and len(q["options"]) <= 3
        planted.append({"id": d["planted"], "expect": d["expect"], "caught": sorted(codes), "question": q and q["text_en"][:120],
                        "pass": ok})
    f6 = summ["itc_at_risk"] == 6840 and len(summ["suppliers_at_risk"]) == 2
    planted.append({"id": "F6", "expect": ["ITC_AT_RISK 6840 / 2 suppliers"],
                    "caught": [f"ITC_AT_RISK {summ['itc_at_risk']:.0f} / {len(summ['suppliers_at_risk'])} suppliers"], "pass": f6})

    acc = {k: round(ok / n, 4) if n else None for k, (ok, n) in buckets.items()}
    metrics = {
        "printed_field_accuracy": acc["printed"], "handwritten_field_accuracy": acc["handwritten"],
        "voice_party_amount_accuracy": round(v_ok / v_n, 4) if v_n else None,
        "planted_catch_rate": round(sum(p["pass"] for p in planted) / len(planted), 4),
        "itc_precision": round(tp / (tp + fp), 4) if tp + fp else None, "itc_recall": round(tp / (tp + fn), 4) if tp + fn else None,
        "recon_category_accuracy": round(cat_acc, 4), "missing_in_books_found": missing_books,
        "time_to_log_p95_s": round(sorted(times)[int(len(times) * 0.95) - 1], 3) if times else None,
        "time_to_log_max_s": round(max(times), 3) if times else None,
    }
    report = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "demo_mode": config.DEMO_MODE, "llm_model": config.LLM_MODEL,
        "cache_sources": sources,
        "caveat": None if sources["fixture"] == 0 else (
            f"{sources['fixture']} of {sum(sources.values())} extractions were replayed from ground-truth FIXTURES, so the "
            "extraction accuracy and time-to-log numbers measure the pipeline, not the vision/ASR model. Run with "
            "DEMO_MODE=online and API keys to record real model output."),
        "targets": TARGETS, "metrics": metrics,
        "pass": {"printed": (acc["printed"] or 0) >= TARGETS["printed"], "handwritten": (acc["handwritten"] or 0) >= TARGETS["handwritten"],
                 "voice": (metrics["voice_party_amount_accuracy"] or 0) >= TARGETS["voice"],
                 "planted": metrics["planted_catch_rate"] >= 1.0,
                 "itc_precision": (metrics["itc_precision"] or 0) >= TARGETS["itc_precision"],
                 "itc_recall": (metrics["itc_recall"] or 0) >= TARGETS["itc_recall"],
                 "time_to_log": (metrics["time_to_log_max_s"] or 99) < TARGETS["time_to_log_s"]},
        "planted": planted, "extraction_rows": rows,
    }
    OUT.write_text(json.dumps(report, indent=1, ensure_ascii=False))
    return report


if __name__ == "__main__":
    r = main()
    print(json.dumps({"metrics": r["metrics"], "pass": r["pass"], "caveat": r["caveat"]}, indent=1, ensure_ascii=False))
