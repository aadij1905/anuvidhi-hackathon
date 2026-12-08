# Decisions

Each entry is a place where the spec was ambiguous or where the simplest working option was chosen.

## Architecture
- **No Redis / RQ worker.** Webhook and simulator messages are handled in FastAPI `BackgroundTasks` (the webhook still acks immediately), and the weekly digest runs on an in-process APScheduler (Mondays 09:00). Graph steps are serialized by one process-wide lock. *Add RQ/arq and per-thread locks when you run more than one API replica.*
- **No Alembic.** `Base.metadata.create_all` plus `/demo/reset` (drop + reseed). Add Alembic once there is data worth migrating.
- **SQLite fallback.** `DATABASE_URL` defaults to SQLite and the checkpointer to `SqliteSaver`, so `make install && make dev-api` works without Docker. Docker Compose uses Postgres 16 (pgvector image) and `PostgresSaver`.
- **KB embeddings are stored as JSON with cosine similarity in Python, not as a pgvector column.** The KB has 12 chunks. Switch to a `vector` column and an ivfflat index past roughly 10k chunks.
- **Default embedder is `hash`** (hashed bag of words + bigrams, 512 dims): deterministic, offline, no torch or model download. `EMBEDDINGS_PROVIDER=sentence-transformers` uses a small open model (`pip install 'api[local]'`). Retune `MIN_SCORE` in `notice_explainer.py` if you switch (about 0.35).
- **shadcn/ui not installed via its CLI.** The handful of primitives used (Card, Button, Chip, KPI) are hand-written Tailwind in `web/components/ui.tsx`, in the same copy-paste spirit.
- **One LangGraph graph** with a router fanning out to every flow. Thread ids: intake `"{business_id}:{message_id}"`; period jobs `"{business_id}:{period}:{job}:{ms}"`. A timestamp is added so a re-run never collides with a paused thread for the same period.
- **Side effects never repeat on resume.** Every flow has an "ask" node (creates the approval and sends the question) followed by a separate `await_approval` node that only calls `interrupt()`. On resume LangGraph re-runs only `await_approval`.

## Domain
- **Period id** is `"<FY>-<yy>-Q<n>"`, e.g. `2026-27-Q3` = Oct–Dec 2026. `DEMO_TODAY=2026-11-25` pins the calendar so the seeded quarter is "current".
- **One HSN line per invoice.** This matches the data model in the spec (`invoice.hsn`). Multi-line bills would need an `invoice_line` table.
- **OBSOLETE_SLAB vs RATE_MISMATCH.** If the billed rate is an obsolete slab (12/28 on or after 22-Sep-2025), only `OBSOLETE_SLAB` is raised. Otherwise a different rate raises `RATE_MISMATCH`. Raising both for the same field just repeats the same question.
- **"ITC at risk" means the supplier is late.** A purchase missing from 2B counts as at risk only after the supplier's GSTR-1/IFF date (13th of the following month) has passed. Before that it is `MISSING_IN_2B` with `itc_at_risk = 0` and `awaiting = true`, and no nudge is drafted. Without this, every bill logged during the demo would inflate the headline.
- **Recon includes only VALIDATED/APPROVED purchases.** Bills still waiting on clarification (e.g. the invalid-GSTIN Bansal bill) are left out until resolved.
- **Eligible ITC** in GSTR-3B counts only bills present in 2B (s.16(2)(aa), Rule 36(4)). For amount mismatches it uses the lower of books and 2B. Set-off is head-wise: IGST credit first, and CGST/SGST credits never cross.
- **Supplier nudges and digests are templates, not LLM output.** They quote invoice numbers and amounts that must be exact, and the core rule limits LLMs to extract, classify and explain.
- **Direction of a scanned bill is decided deterministically**: it is a sale if the seller GSTIN is ours (or the seller name fuzzy-matches ours), otherwise a purchase.
- **Clarify order:** unknown party, then low-confidence field, then first BLOCK issue (`DUPLICATE_INVOICE` first, since discarding settles everything else). The message lists every BLOCK issue, so "invalid GSTIN + duplicate" shows both, but there is only one question with at most 3 buttons.
- **"Keep as billed"** records an override for that issue code. The issue stays on the invoice, marked `overridden`, for the CA to see.
- **Invalid GSTIN on a seeded bill** leaves it `NEEDS_CLARIFICATION` in the ledger. That is the red badge the CA sees.
- **Sale numbering** for voice/text sales continues the `GHC/26-27/NNNN` series. The F4 demo bill uses 0175 so voice notes in the demo (0140+) never collide with it.
- **E-way distance**: exact road km from `rules/data/pin_distances.csv`, else haversine × 1.25 between known PINs (an unknown PIN uses the nearest known PIN in the same sorting district).
- **TDS mapping** (IT Act 2025 s.392–394) is a small config map, shown on the dashboard, with no filing. The section labels need verification against the Act.
- **IMS push** is a second approval after nudges ("Accept 17 matched bills on IMS?"). Mismatches stay PENDING.
- **GSTR-1/3B JSON** follows the public offline-tool field names (`b2b/inv/itms/itm_det`, `b2cs`, `hsn.data`, `doc_issue`, `sup_details.osup_det`, `itc_elg`) as closely as practical. It is not schema-validated against GSTN.

## Offline mode, fixtures and honesty
- **Cache key = task + media hash + input text** (transcript / message), not the instruction prompt, so recordings survive prompt edits. Delete `data/llm_cache.json` entries if you change the extraction schema.
- **Fixture cache entries.** No API keys were available while building, so `data/seed/generate.py` writes "fixture" cache entries: ground-truth extractions keyed by each seeded file's hash, with realistic confidences, and low confidence plus alternatives on smudged totals. This lets the offline demo run before anyone has recorded online. `cache.put` never lets a fixture overwrite a `recorded` entry.
- **The eval report flags fixtures.** With fixtures, extraction accuracy is 100% by construction. `/eval` shows a banner saying so and counts fixture vs recorded entries. The planted-failure suite and the ITC precision/recall do *not* depend on fixtures: they exercise the deterministic rules and the reconciler.
- **Offline router**: if a free-text message misses the cache, intent falls back to keyword rules instead of failing. Offline intake of a file that was never recorded replies "offline mode, try a sample".
- **Notice explainer offline**: if the LLM answer isn't cached, the reply is extractive, quoting only the retrieved chunks, with citations.
- **Voice samples** are generated with macOS `say -v Lekha` (Hindi TTS). Elsewhere the generator writes tone placeholders, which a real ASR cannot transcribe.
- **Recording mode ignores fixtures.** In `DEMO_MODE=online` a cached *fixture* is treated as a miss, so the real model is called and its answer (plus its latency) is stored as `recorded`. Offline mode replays either kind. The eval uses the stored latency for time-to-log, so replayed runs still report real model timings.
- **`.env` is loaded by `config.py`** (no python-dotenv), and real environment variables win. Tests set `ANUVIDDHI_NO_DOTENV=1` so local keys and phones never leak into them.
- **Lyzr is only the text provider** (`LLM_TEXT_PROVIDER=lyzr`): its agent API is documented as text in, text out, with no JSON-schema option. The schema goes in the message, the reply's outermost `{...}` is validated with Pydantic, and there is one retry with the validation error. Bills always go to `LLM_PROVIDER`.
- **Claude calls put the JSON schema in the prompt and validate the reply with Pydantic** (one retry that shows the model its validation error). Not API structured outputs: the invoice schema first hit the 16-nullable-field limit and then, after ~90 s of grammar compilation, "Schema is too complex". Text fields are `""` when absent (not null) for the same reason. Every value is re-checked by the deterministic rules anyway. Calls time out after 90 s with one retry.
- **Effort is clamped to low or medium** (`LLM_EFFORT`, default low). Low reads a bill in about 6 s on Sonnet 5.5, with every field of the F1 and F5 demo bills correct.
- **The model's confidence gets a deterministic second opinion** (`intake.settle_confidence`): a GSTIN that passes the checksum or matches ours / a known party is settled, only checksum-valid GSTIN readings are offered, and a field whose readings are all the same value is settled. Questions are asked money-first (total, taxable, taxes, rate…). On the real smudged receipt this turned four questions (two GSTINs, qty, total) into the one that matters: the total.
- Server-side refusal fallbacks are not enabled. Add them on the beta endpoint if refusals ever show up in the logs.

## Channels
- **Simulator and WhatsApp share one contract** (`channels.handle_inbound`). Button ids encode the approval: `ap:<approval_id>:<choice>`. Replies go to the channel the owner last wrote from.
- **Live phones.** `OWNER_PHONE` replaces the seeded owner number on reset. `NUDGE_TEST_PHONE` redirects every supplier reminder to one real phone (a teammate). On WhatsApp an unknown sender gets an acknowledgement and never reaches owner flows. The simulator talks as the logged-in business (`business_id` on `/simulator/inbound` and `/simulator/outbound`).
- **Long WhatsApp questions** (> 1024 chars, the interactive body limit) go out as a text message followed by the buttons under a short prompt, instead of being cut off.
- **Sarvam via its `sarvamai` SDK, model `saaras:v4`, mode `translit`.** `saarika:v2.5` no longer appears in Sarvam's docs. `translit` returns romanised Hinglish, so party names fuzzy-match the (Latin-script) party master. The voice prompt also asks for party/description in English letters and explains number words ("chaalis" = 40).
- **Voice notes go to Sarvam as received** (it accepts OGG/Opus and WebM; measured 0.5 s vs 1.8 s with conversion). For Whisper/local they are converted to 16 kHz mono WAV with ffmpeg first. The cache key stays the original bytes.
- **Supplier nudges** are sent to the supplier's phone over WhatsApp when `WA_TOKEN` is set. Otherwise they are logged and shown in the simulator as dashed "Sent to supplier" bubbles. Outside the 24-hour window they need an approved template; set `WA_NUDGE_TEMPLATE` and the reminder goes out as that template with 4 parameters (supplier, business, invoices, GST).
- **Webhook idempotency**: inbound `wa_message_id` is unique in `message_log`, and a repeat is dropped before any processing.

## Accounts, products and stock
- **Demo login = store name + password**, hashed with stdlib `hashlib.scrypt`. No sessions or tokens: the browser keeps the business id. Real sessions are a prerequisite for anything beyond a demo.
- **One WhatsApp number for every owner**; `handle_inbound` already looks the business up by the sender's phone, so sign-up only has to store a unique owner phone.
- **State comes from the GSTIN** (first two digits) instead of a separate field, so it can't disagree with it.
- **Turnover is stored as a number, not a band**: GST thresholds will be compared to it once they're loaded from the official notifications, so no threshold is baked into the form.
- **Unknown party = ask the owner.** Up to two fuzzy matches plus "➕ New customer/supplier"; with no close match, "add as new" or "discard". The party is created only after the owner taps.
- **Products settle HSN and unit.** A bill line whose description fuzzy-matches (WRatio ≥ 85, case-insensitive) one of the owner's products takes that product's HSN/unit when the bill has none, and those fields aren't asked about. The LLM never sets a rate.
- **Stock moves once, when the bill is logged** (`invoice.stock_applied`): a sale subtracts, a purchase adds. Selling more than the stock is logged with a warning instead of being blocked; the owner may simply not have recorded a purchase yet.
- **Invoice series per business and financial year**: `PREFIX/YY-YY/NNNN`, prefix from the business name's initials (Gupta Hardware & Cement → GHC), at most 15 characters.
- **A message with no amounts is not an invoice**: the bot replies with what it heard and an example instead of creating an empty bill.

## GST rules from official documents (Phase 3)
- **Every rate and threshold is copied from a downloaded official notification** (`data/legal/`, eGazette / CBIC / GST Council) and cites it in the message the owner sees. The old hand-written `rates.yaml` (its header said "best-effort ... verify") is gone; `hsn_keywords.yaml` keeps only item words -> HSN, no rates.
- **The old F1 demo was wrong.** It flagged fly ash bricks billed at 12% after 22-09-2025 as an "obsolete slab" and fixed them to 5%. Notification 14/2025-CT(Rate) puts fly ash bricks at 6% central tax (12% GST) from that date, and 12% remains a valid rate for bricks/tiles, so there is no "obsolete slab" rule. F1 is now cement billed at 28% (9/2025 Sch II S.No. 9: 18%), and the 7 seeded fly ash bills were regenerated at 12%.
- **One HSN can carry several official rates** (3304: kajal 0%, face powder 5%, make-up 18%; 6815: fly ash bricks 12%, other stone articles 18%). If the item description names exactly one entry (ignoring "[other than ...]" parts) that entry wins; otherwise the owner picks with buttons. Goods with no specific entry fall under 9/2025 Sch II S.No. 639 (residual, 18%).
- **No HSN at all**: Claude suggests one (classification only), the owner confirms, and the rate still comes from the table.
- **Composition**: sales are bills of supply with no tax (s.10(4)), inter-State sales are blocked (s.10(2)(c)), sign-up checks the 14/2019-CT limits and excluded goods. The eight lower-limit States are asked by name at sign-up instead of mapping GSTIN state codes, because no official code list is in `data/legal/`.
- **Rule 46 / 78/2020 / e-invoice** run only on sales (purchase bills are the supplier's document) and are warnings, not blocks; the printable invoice lists what rule 46/49 still needs.
