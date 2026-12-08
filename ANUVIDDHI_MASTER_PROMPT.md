# Anuviddhi: Prototype Plan + Master Build Prompt

---

## PART A: Prototype Plan (for the team)

### A1. What the prototype must prove (judging lens)
1. **Zero-typing intake works**: photo / PDF / Hindi-Hinglish voice note becomes a validated invoice in under 15 seconds.
2. **Deterministic guardrails catch planted errors**: 100% catch rate on the 5 demo failure scenarios.
3. **ITC reconciliation finds real money**: "₹6,840 ITC at risk from 2 suppliers" is computed, not hard-coded.
4. **Human-in-the-loop is real**: the LangGraph graph visibly pauses (`interrupt()`) and resumes only on an approval tap.
5. **Return-ready output**: GSTR-1 and GSTR-3B JSON with 1-vs-3B parity check and net tax payable.

### A2. Scope cut (build vs. fake)
| Build for real | Simulate / mock |
|---|---|
| Vision extraction (LLM) | GST portal (MockPortal service) |
| Indic voice (Sarvam API, Whisper fallback) | GSP sandbox (adapter interface + mock) |
| GSTIN checksum, HSN-to-rate, POS, arithmetic validators | E-way bill IRN/EWB number (mock generator) |
| LangGraph 6-agent graph with interrupt/resume | Supplier's reply to nudges (scripted) |
| ITC reconciler (fuzzy match) | TDS 392–394 filing (mapping only, no filing) |
| GSTR-1 / 3B JSON + parity + late fee calc | Account Aggregator / credit (roadmap slide only) |
| Notice Explainer RAG (small dated KB) | |
| WhatsApp channel (Cloud API) **plus** a web "WhatsApp simulator" chat | |
| CA approval portal (Next.js) | |

> The WhatsApp simulator is the demo safety net. Meta Cloud API verification can fail on stage; the simulator uses the exact same backend endpoint.

### A3. Build timeline (assume ~5 working days, 2 people)
| Day | Aadi (backend / agents) | Krishika (frontend / data / demo) |
|---|---|---|
| 1 | Repo, Docker (Postgres+pgvector, Redis), FastAPI skeleton, DB models, deterministic validators + unit tests | Next.js skeleton, WhatsApp-simulator chat UI, synthetic dataset generator (Gupta Hardware, 60 invoices, GSTR-2B) |
| 2 | Intake agent (vision + voice), confidence scoring, clarify loop | CA dashboard: ledger table, invoice detail, approval queue |
| 3 | LangGraph wiring, Postgres checkpointer, interrupt/resume, ITC reconciler, supplier chaser | IMS digest view, reconciliation view, approve/reject buttons wired to resume |
| 4 | Return preparer (GSTR-1/3B JSON, parity, late fee), e-way drafter, Notice Explainer RAG | Returns view (JSON preview + breakdown), e-way view, evaluation page |
| 5 | WhatsApp Cloud API webhook + interactive buttons, eval harness, bug bash | Demo script rehearsal, planted-error run, screen recording backup, deck screenshots |

### A4. Demo script (5 minutes, matches slide 11)
1. Owner sends voice note "Sharma ji ko 40 bori cement bheja, 18 hazaar ka bill" → confirmation card.
2. Photo of a bill for **cement billed at 28% after 22 Sep 2025** → rate mismatch citing 9/2025-CT(Rate) (cement is 18%) → one-tap fix.
3. Bill with **invalid GSTIN** and a **duplicate invoice number** → both caught.
4. **Inter-state** sale billed as CGST+SGST → caught by POS validator, corrected to IGST.
5. Weekly IMS digest → "₹6,840 ITC at risk from 2 suppliers" → owner approves nudge → graph resumes → WhatsApp reminder sent.
6. **Smudged handwritten receipt** → confidence < 0.85 → single clarify question with buttons.
7. CA portal → approve period close → GSTR-1/3B JSON + net tax payable + parity check green.

### A5. Evaluation targets (shown on an Eval page)
Printed field accuracy ≥ 95%, handwritten ≥ 85%, voice party+amount ≥ 90%, planted-error catch 100%, ITC precision/recall ≥ 98% on synthetic 2B, time-to-log < 15 s.

### A6. Risks and fallbacks
| Risk | Fallback |
|---|---|
| WhatsApp Cloud API not approved in time | Web WhatsApp simulator (same endpoint) |
| Sarvam API down / quota | OpenAI Whisper or local faster-whisper |
| Vision LLM slow on stage | Pre-warmed cache for demo images, keyed by file hash |
| Live internet flaky | `DEMO_MODE=offline` replays recorded LLM responses |
| Legal rate table errors | All rates/thresholds in one dated YAML, reviewed by the team, cited on screen |

---

## PART B: MASTER PROMPT (paste this into the coding agent)

```
You are a senior full-stack AI engineer. Build, end to end, a working hackathon prototype called
ANUVIDDHI: a zero-typing, WhatsApp-first, agentic GST compliance assistant for Indian
micro-enterprises. Work autonomously, commit often, and keep the app runnable after every milestone.
When a requirement is ambiguous, choose the simplest option that keeps the demo flow working,
note the decision in DECISIONS.md, and continue.

=====================================================================
1. PRODUCT IN ONE PARAGRAPH
=====================================================================
A shop owner (persona: "Gupta Hardware & Cement", Ludhiana, Punjab, state code 03, quarterly QRMP
filer, ~60 invoices/month) sends bill photos, supplier PDFs or Hindi/Hinglish voice notes on
WhatsApp. Anuviddhi extracts the invoice, validates it with deterministic rules, keeps a ledger,
reconciles purchase invoices against GSTR-2B/IMS, nudges suppliers who have not filed, drafts
e-way bills, and prepares GSTR-1 and GSTR-3B JSON. Nothing external happens without explicit human
approval from the owner (WhatsApp buttons) or the CA (web portal).

CORE DESIGN RULE (non-negotiable): LLMs ONLY extract, classify and explain. ALL tax math, rate
lookups, checksums, thresholds, late fees and legal rules are deterministic Python with unit tests.

=====================================================================
2. TECH STACK
=====================================================================
- Backend: Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2 + Alembic, LangGraph (latest),
  langgraph-checkpoint-postgres, Redis + RQ (or arq) for background jobs, APScheduler for cron.
- DB: PostgreSQL 16 with pgvector.
- LLM: provider-agnostic wrapper `llm.py` supporting Anthropic Claude (default) and Gemini via env.
  Vision extraction uses structured JSON output validated by Pydantic.
- Speech: Sarvam AI speech-to-text (Hindi/Hinglish) behind `asr.py`; fallback to OpenAI Whisper API
  or local faster-whisper selected by env ASR_PROVIDER.
- Embeddings: any provider via `embeddings.py` (default: a small open model via sentence-transformers
  so it works offline).
- Frontend: Next.js 14 (App Router) + TypeScript + Tailwind + shadcn/ui. Brand colors:
  dark green #2c4727, green #385723, light green #e8f3e1, accent orange #d47419.
- Messaging: WhatsApp Cloud API webhook + interactive reply buttons; PLUS a built-in web
  "WhatsApp Simulator" page that calls the same backend inbound endpoint.
- Infra: docker-compose (postgres, redis, api, worker, web). One command: `make up`.
- Tests: pytest (backend), Playwright smoke test (frontend demo flow).

=====================================================================
3. REPO LAYOUT
=====================================================================
anuviddhi/
  docker-compose.yml  Makefile  .env.example  README.md  DECISIONS.md
  api/
    app/main.py                     # FastAPI app, routers
    app/config.py                   # settings from env
    app/db/models.py, session.py, migrations/
    app/channels/whatsapp.py        # webhook verify + inbound + outbound + buttons
    app/channels/simulator.py       # same contract as whatsapp, for web chat
    app/graph/state.py              # LangGraph state schema
    app/graph/build.py              # graph wiring, checkpointer, interrupts
    app/agents/intake.py            # vision + ASR extraction
    app/agents/validator.py         # calls deterministic rules
    app/agents/itc_reconciler.py
    app/agents/supplier_chaser.py
    app/agents/return_preparer.py   # GSTR-1, GSTR-3B, late fee, parity
    app/agents/eway_drafter.py
    app/agents/tds_mapper.py        # IT Act 2025 Sec 392-394 mapping (no filing)
    app/agents/notice_explainer.py  # RAG over dated KB
    app/rules/                      # PURE deterministic code, 100% unit tested
      gstin.py  hsn_rates.py  pos.py  arithmetic.py  duplicates.py
      eway.py   late_fee.py   deadlines.py
    app/rules/data/rates.yaml       # dated HSN -> rate table (effective_from/effective_to)
    app/rules/data/thresholds.yaml  # e-way thresholds per state, late fee, interest, dates
    app/integrations/gsp.py         # GSPAdapter interface + MockPortal implementation
    app/integrations/mockportal.py
    app/kb/                         # notice explainer source chunks (markdown + metadata)
    app/eval/run_eval.py            # evaluation harness, writes eval_report.json
    tests/
  web/
    app/(dashboard)/...             # CA portal pages
    app/simulator/page.tsx          # WhatsApp-style chat
    app/eval/page.tsx
  data/
    seed/generate.py                # synthetic dataset generator
    seed/invoices/                  # rendered invoice images (printed + handwritten-style + smudged)
    seed/voice/                     # sample Hindi/Hinglish clips (or TTS-generated)
    seed/gstr2b.json  seed/ims.json

=====================================================================
4. DATA MODEL (Postgres)
=====================================================================
business(id, name, gstin, state_code, filing_frequency['QRMP'|'MONTHLY'], phone, ca_id)
ca(id, name, email)
party(id, business_id, name, gstin, state_code, phone, is_supplier, is_customer)
invoice(id, business_id, direction['SALE'|'PURCHASE'], invoice_no, invoice_date, party_id,
        place_of_supply, hsn, description, qty, unit, taxable_value, cgst, sgst, igst, cess,
        total, rate, source['PHOTO'|'PDF'|'VOICE'|'MANUAL'], source_uri, status
        ['DRAFT'|'NEEDS_CLARIFICATION'|'VALIDATED'|'APPROVED'|'REJECTED'],
        field_confidence JSONB, validation_issues JSONB, created_at)
gstr2b_line(id, business_id, period, supplier_gstin, invoice_no, invoice_date, taxable_value,
            igst, cgst, sgst, ims_action['ACCEPT'|'REJECT'|'PENDING'|null])
recon_result(id, business_id, period, invoice_id?, gstr2b_line_id?, category
             ['MATCHED'|'AMOUNT_MISMATCH'|'MISSING_IN_2B'|'MISSING_IN_BOOKS'], itc_at_risk, detail)
approval(id, business_id, thread_id, action_type['SUPPLIER_NUDGE'|'IMS_PUSH'|'EWAY'|
         'RETURN_SUBMIT'|'RATE_FIX'|'CLARIFY'], payload JSONB, status['PENDING'|'APPROVED'|
         'REJECTED'], decided_by, decided_at)
return_draft(id, business_id, period, type['GSTR1'|'GSTR3B'], json JSONB, parity_ok, net_payable,
             late_fee, interest, created_at)
eway_bill(id, invoice_id, vehicle_no, from_pin, to_pin, distance_km, valid_until, mock_ewb_no)
message_log(id, business_id, direction, channel, body, media_uri, wa_message_id, created_at)
kb_chunk(id, source, section, text, effective_from, effective_to, embedding vector)

=====================================================================
5. DETERMINISTIC RULES (implement first, with tests)
=====================================================================
5.1 GSTIN checksum (Modulus 36):
    - Format: 2-digit state code + 10-char PAN + entity digit + 'Z' + check char. Regex:
      ^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$
    - Charset "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ" (values 0..35).
    - For i in 0..13: factor = 1 if i is even else 2; p = value(char_i) * factor;
      total += p // 36 + p % 36.
    - check_value = (36 - (total % 36)) % 36; valid iff charset[check_value] == char_14.
    - Tests: generate valid GSTINs with this function and mutate one char to get invalid ones.
5.2 HSN-to-rate (dated): load rates.yaml entries {hsn_prefix, rate, effective_from, effective_to,
    note}. Look up by longest prefix match AND invoice_date. If the billed rate != the expected
    rate, raise RATE_MISMATCH. If the billed rate is 12 or 28 and invoice_date >= 2025-09-22, raise
    OBSOLETE_SLAB. Seed the YAML with the ~15 HSN codes used in the dataset (cement, TMT bars,
    pipes, paint, tiles, sanitaryware, hand tools, wires, etc.) and add a header comment:
    "VERIFY AGAINST OFFICIAL NOTIFICATIONS BEFORE DEMO".
5.3 Place of supply: supplier state = GSTIN[0:2] of the business; buyer state = party GSTIN[0:2]
    or explicit POS. Intra-state means CGST+SGST (equal halves); inter-state means IGST only.
    Wrong tax type raises POS_TAX_TYPE_MISMATCH and suggests a corrected split.
5.4 Arithmetic: taxable_value * rate/100 == total tax (±₹1 rounding tolerance);
    taxable + taxes + cess == total (±₹1). qty * unit_price == taxable when both are present.
5.5 Duplicates: same (business, direction, party GSTIN, normalized invoice_no, financial year)
    raises DUPLICATE_INVOICE.
5.6 E-way: required if consignment value > threshold from thresholds.yaml (inter-state default
    ₹50,000; intra-state per-state override map, Punjab entry editable). Validity: 1 day per
    200 km or part thereof (regular cargo), day ends at midnight per rule config.
5.7 Late fee & interest: late fee per day from config (₹50/day normal, ₹20/day nil return) with a
    configurable cap; interest 18% p.a. simple on unpaid tax for days late.
5.8 Deadlines: due dates for GSTR-1/IFF, PMT-06, GSTR-3B (QRMP) from config; 3-year time-bar check;
    IMS action cutoff "before 14th".
Every rule returns a list of Issue {code, severity['BLOCK'|'WARN'], field, message_en,
message_hi, suggested_fix}. No LLM calls inside app/rules.

=====================================================================
6. AGENTS AND LANGGRAPH
=====================================================================
State (per thread_id = f"{business_id}:{message_id}" for intake, f"{business_id}:{period}" for
period jobs): business, inbound_message, media, extracted_invoice, field_confidence, issues,
pending_approval, recon_results, return_drafts, outbound_messages, history.

Nodes:
1. router: classify intent of inbound text/media: LOG_INVOICE | QUERY | APPROVAL_REPLY | NOTICE |
   EWAY_REQUEST | SMALLTALK. (LLM, cheap model.)
2. intake: if image/PDF, vision LLM to strict JSON schema (all invoice fields + per-field
   confidence 0..1); if audio, ASR then LLM to JSON. Resolve party by fuzzy name match against the
   party table (e.g. "Sharma ji" to "Sharma Traders"); ask if ambiguous.
3. validator: run all rules in app/rules. If any field confidence < 0.85 OR any BLOCK issue:
   create approval(action_type='CLARIFY' or 'RATE_FIX') and call interrupt() with ONE question
   and up to 3 button options. Else mark VALIDATED and send the confirmation card.
4. itc_reconciler (weekly cron + on demand): match purchase invoices against gstr2b_line using
   exact GSTIN + normalized invoice_no, then fuzzy (rapidfuzz on invoice_no, date ±3 days, amount
   ±1%). Output the 4 categories and itc_at_risk sum. Build the "IMS digest" message.
5. supplier_chaser: for MISSING_IN_2B lines, draft a polite WhatsApp message (EN + Hinglish) citing
   invoice no, date and amount. interrupt() for owner approval before sending.
6. return_preparer: build GSTR-1 JSON (B2B, B2CS, HSN summary, doc summary) and GSTR-3B JSON
   (3.1, 4A/4B ITC, 6.1 payment) following the public offline-tool schema shape as closely as
   practical; check that 3B outward liability equals the GSTR-1 totals (parity); compute net
   payable = output tax minus eligible ITC; late fee + interest. interrupt() before "submit to
   MockPortal".
7. eway_drafter: ask only vehicle no + destination PIN; distance from a PIN-distance lookup
   (seed CSV of Punjab and major cities; haversine fallback); create mock EWB number + validity.
   interrupt() before generation.
8. tds_mapper: classify payee/payment to IT Act 2025 Sec 392-394 codes from a config map; display
   only.
9. notice_explainer (RAG): pgvector search over kb_chunk filtered by effective_from <= txn_date <
   effective_to; answer ONLY from retrieved chunks with citations; if top score < threshold reply
   "Check with your CA". Seed KB with short paraphrased summaries (written by you, not copied
   verbatim) for CGST Act s.16, 37, 39, 47, 50, 68, 129 and Rules 36, 59, 88D, 138, each with
   source and dates.

Human-in-the-loop: use LangGraph interrupt(); persist with PostgresSaver; resume with
Command(resume={"approval_id":..., "decision":"APPROVE"|"REJECT", "choice":...}) from
(a) WhatsApp interactive button webhook, (b) simulator button, (c) CA portal "Approve" button.
Every resume is logged in approval + message_log.

=====================================================================
7. API ENDPOINTS
=====================================================================
GET  /webhooks/whatsapp            (verify token)
POST /webhooks/whatsapp            (inbound messages + button replies)
POST /simulator/inbound            (same payload shape as normalized WhatsApp inbound)
GET  /simulator/outbound?since=    (poll messages for the web chat; or SSE /simulator/stream)
GET  /businesses/{id}/ledger?period=
GET  /invoices/{id}
GET  /approvals?status=PENDING
POST /approvals/{id}/decide        {decision, choice}
POST /recon/{business_id}/{period}/run
GET  /recon/{business_id}/{period}
POST /returns/{business_id}/{period}/prepare
GET  /returns/{business_id}/{period}
POST /eway/{invoice_id}/draft
POST /notices/explain              {text, txn_date}
GET  /eval/report
POST /demo/reset                   (reseed DB to the demo starting state)

=====================================================================
8. FRONTEND (Next.js)
=====================================================================
- /simulator: WhatsApp-like UI (green header "Anuviddhi", bubbles, image/PDF upload, mic record
  via MediaRecorder, interactive reply buttons rendered from outbound payloads, confirmation cards).
- /dashboard: KPI tiles (invoices this period, ITC available, ITC at risk, net payable, next
  due date with countdown), ledger table with status chips and issue badges.
- /approvals: queue with payload preview, Approve/Reject (resumes the graph live).
- /reconciliation: 4-category view with amounts, "Send nudges" bulk action (creates approvals).
- /returns: GSTR-1 and GSTR-3B JSON viewer, parity indicator, net payable breakdown, download JSON.
- /eway: draft form (vehicle no + PIN), validity display.
- /notices: paste notice text, get cited explanation.
- /eval: metrics table + planted-error checklist with pass/fail.
- A "Graph trace" side panel on /approvals that shows the node path and where it paused.

=====================================================================
9. SYNTHETIC DATA + PLANTED FAILURES
=====================================================================
data/seed/generate.py must create, deterministically (fixed random seed):
- Business: Gupta Hardware & Cement, Ludhiana, valid GSTIN with state code 03.
- 12 suppliers, 25 customers (mix of Punjab 03 and other states), all with VALID checksummed
  GSTINs except the planted one.
- 60 invoices for one quarter (sales + purchases) as JSON ground truth AND rendered images:
  printed (Pillow template), thermal-receipt style, handwritten-style font, and 3 "smudged"
  versions (blur + noise). Also 5 PDFs.
- 5 voice samples in Hinglish (record or TTS), including the Sharma ji cement line.
- gstr2b.json for the quarter where 2 suppliers' invoices are missing totalling exactly ₹6,840 ITC,
  plus 1 amount mismatch and 1 missing-in-books.
- Planted failures (each must be caught):
  F1 RATE_MISMATCH: cement (HSN 2523) billed 28% after 2025-09-22; correct rate 18% (9/2025 Sch II S.No. 9). The original "12% fly ash = obsolete slab" premise was false, see DECISIONS.md
  F2 INVALID_GSTIN: one checksum-broken GSTIN
  F3 DUPLICATE_INVOICE: repeated invoice number from same supplier
  F4 POS_TAX_TYPE_MISMATCH: inter-state sale billed CGST+SGST
  F5 LOW_CONFIDENCE: smudged handwritten receipt, confidence < 0.85, triggers clarify
  F6 ITC_AT_RISK: ₹6,840 from 2 suppliers, nudge flow approved and sent

=====================================================================
10. EVALUATION HARNESS
=====================================================================
app/eval/run_eval.py runs intake on all labelled images/audio, compares field by field with ground
truth (exact for GSTIN/invoice_no, ±₹1 for amounts, normalized for names), runs the reconciler
against labelled 2B, runs the planted-failure suite, and records time-to-log per invoice. Writes
eval_report.json consumed by /eval. Targets: printed ≥95%, handwritten ≥85%, voice ≥90%,
planted catch 100%, ITC P/R ≥98%, time-to-log <15s.

=====================================================================
11. NON-FUNCTIONAL REQUIREMENTS
=====================================================================
- Zero autonomous external action: sending supplier messages, IMS pushes, e-way generation and
  return submission ALWAYS go through approval + interrupt().
- Only MockPortal / sandbox adapters. No real GST portal calls.
- DEMO_MODE=offline: LLM and ASR calls are served from a recorded cache (keyed by input hash) so
  the demo runs without internet. Record the cache by running the demo once online.
- Bilingual messages (English + Hinglish) for all owner-facing WhatsApp text.
- Secrets only via .env; ship .env.example.
- Structured logging with thread_id; every LLM call logs model, latency and token counts.
- Idempotent webhook handling (dedupe by wa_message_id).

=====================================================================
12. MILESTONES (stop and verify after each; keep a CHANGELOG)
=====================================================================
M1 Infra + DB + rules with passing unit tests (GSTIN, rates, POS, arithmetic, duplicates, eway,
   late fee).
M2 Seed generator + /demo/reset + ledger API + dashboard table.
M3 Intake agent (image, PDF, voice) + simulator chat end to end for a clean invoice.
M4 LangGraph with Postgres checkpointer, validator, clarify loop via interrupt/resume (F1-F5 pass).
M5 Reconciler + IMS digest + supplier chaser approval flow (F6 passes).
M6 Return preparer + parity + MockPortal submit behind approval; e-way drafter; TDS mapping.
M7 Notice explainer RAG with dated filtering and "Check with your CA" fallback.
M8 WhatsApp Cloud API live channel with interactive buttons.
M9 Eval harness + /eval page + offline demo mode + Playwright test of the 7-step demo script.

=====================================================================
13. DEFINITION OF DONE
=====================================================================
- `make up && make seed && make demo` brings up everything and runs the demo script.
- `make test` passes; rules have 100% line coverage.
- The 7-step demo works in the simulator with DEMO_MODE=offline.
- README has: architecture diagram (mermaid), setup, env vars, demo script, known limitations.
```

---

### How to use this
1. Create an empty repo and save Part B as `CLAUDE.md` (or paste it as the first message to the agent).
2. Ask the agent to execute **one milestone at a time** and to run tests before moving on.
3. Before the demo, have someone on the team verify every rate and threshold in `rates.yaml` and `thresholds.yaml`.
