# Changelog

## M1: rules
GSTIN mod-36 checksum, dated HSN→rate table with obsolete-slab detection, place of supply, arithmetic and back-calculation, duplicates, e-way threshold/validity, late fee/interest, due dates, time-bar, IMS cutoff, head-wise ITC set-off. 100% line coverage.

## M2: data + ledger
Deterministic generator: 12 suppliers, 25 customers, 60 invoices rendered as printed/thermal/handwritten/smudged images and PDFs, 5 Hindi TTS voice notes, GSTR-2B/IMS with planted F1–F6. `/demo/reset`, ledger and dashboard APIs.

## M3–M4: intake + graph
Vision/voice extraction behind a provider-agnostic `llm.py`/`asr.py` with a record/replay cache. Deterministic normalisation (direction, fuzzy party match, HSN, rate, amounts). LangGraph with SQLite/Postgres checkpointer, validator → one clarify question → `interrupt()` → resume from buttons or the portal. F1–F5 pass.

## M5: reconciliation
Exact + fuzzy 2B matching, the four categories, "at risk only after the supplier's due date", IMS digest, template supplier nudges behind approval, IMS push behind a second approval. F6 = ₹6,840 from 2 suppliers.

## M6: returns, e-way, TDS
GSTR-1 (B2B, B2CS, HSN, doc summary) and GSTR-3B (3.1, 4, 6.1) JSON, parity, net payable, late fee/interest, MockPortal submit behind CA approval. E-way drafter (PIN distance lookup + haversine) behind approval. TDS mapping (display only).

## M7: notices
Dated KB (12 paraphrased chunks) with an effective-date filter, citations, "Check with your CA" fallback.

## M8: WhatsApp
Cloud API webhook verify, signature check, inbound text/media/button parsing, media download, interactive reply buttons, dedupe.

## M9: eval + web + e2e
Eval harness and `/eval`, Next.js simulator and CA portal (dashboard, approvals with graph trace, reconciliation, returns, e-way, notices), Playwright test of the 7-step demo.

## Go-live
Recording mode now replaces fixtures with real model output and stores real latency. `.env` is loaded automatically. Real owner and supplier phones via `OWNER_PHONE` / `NUDGE_TEST_PHONE`, with unknown WhatsApp senders kept out of owner flows. ffmpeg voice-note conversion. Lyzr as an optional text-only provider. WhatsApp long-message split, approved-template supplier reminders, delivery errors shown in the simulator. `/setup/status` + `make doctor`, `make tunnel`. SETUP.md step-by-step guide. 8 new tests.
