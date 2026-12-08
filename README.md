# Anuviddhi

A WhatsApp-first GST assistant for Indian micro-enterprises that needs no typing. The demo persona is **Gupta Hardware & Cement** (Ludhiana, Punjab, state 03, quarterly QRMP filer). The owner sends bill photos, PDFs or Hinglish voice notes. Anuviddhi then:

- extracts each invoice and validates it with deterministic rules
- keeps the ledger
- reconciles purchases against GSTR-2B/IMS and nudges suppliers who haven't filed
- drafts e-way bills
- prepares GSTR-1 and GSTR-3B JSON

**Nothing external happens without a human tap**, either the owner's WhatsApp button or the CA's portal approval.

> **Core rule:** LLMs only *extract, classify and explain*. All tax math, rate lookups, checksums, thresholds, late fees and legal rules are plain Python in `api/app/rules/`, with 100% line coverage.

## Architecture

```mermaid
flowchart LR
  subgraph Channels
    WA[WhatsApp Cloud API<br/>/webhooks/whatsapp] --> IN
    SIM[Web simulator<br/>/simulator/inbound] --> IN
    CA[CA portal<br/>/approvals/:id/decide] --> RES
  end
  IN[handle_inbound<br/>dedupe by message id] -->|new thread| G
  IN -->|button ap:id:choice| RES["resume<br/>Command(resume=...)"]
  RES --> G
  subgraph G[LangGraph + Postgres/SQLite checkpointer]
    R[router] --> I["intake<br/>vision / ASR → JSON"] --> V[validator<br/>rules/*] -->|"issue or conf < 0.85"| A[["await_approval<br/>interrupt()"]]
    A --> D[apply_decision] --> V
    R --> REC[itc_reconciler] --> CH[supplier_chaser] --> A
    A --> SN[send_nudges] --> IMS[ims_prepare] --> A
    R --> RET[return_preparer] --> A --> SUB[submit_return → MockPortal]
    R --> EW[eway_drafter] --> A --> GEN[generate_eway → MockPortal]
    R --> N[notice_explainer<br/>dated RAG]
    R --> Q[query / smalltalk]
  end
  V & REC & RET -.-> RULES[("rules/*.py<br/>rates.yaml · thresholds.yaml")]
  I -.-> LLM[llm.py · asr.py<br/>record/replay cache]
  G --> OUT[channels.send → message_log<br/>+ WhatsApp delivery]
  OUT --> SIM
```

| Piece | Where |
|---|---|
| Deterministic rules (GSTIN, rates, POS, arithmetic, duplicates, e-way, late fee, deadlines) | `api/app/rules/` + dated `rules/data/*.yaml` |
| Agents (intake, validator, reconciler, chaser, returns, e-way, TDS, notices) | `api/app/agents/` |
| Graph wiring, interrupts, resume, trace | `api/app/graph/build.py` |
| WhatsApp + simulator channels | `api/app/channels/` |
| MockPortal behind a GSP adapter seam | `api/app/integrations/` |
| Synthetic dataset + planted failures | `data/seed/generate.py` → `data/seed/` |
| Eval harness | `api/app/eval/run_eval.py` → `/eval` |
| Next.js simulator + CA portal | `web/` |

## Setup
**Going live (API keys, recording real AI output, WhatsApp on your phone, Lyzr, demo-day checklist): see [SETUP.md](SETUP.md).** The short version is below.

### Docker (Postgres + API + web)
```bash
cp .env.example .env        # optional: works offline with no keys
make up                     # postgres (pgvector), api :8000, web :3000
make seed                   # reset DB to the demo starting state
make demo                   # Playwright runs the 7-step demo in Chromium
```
Open http://localhost:3000/simulator.

### Local, without Docker (SQLite + SqliteSaver)
```bash
make install                # uv venv (Python 3.11) + npm install
make dev-api                # terminal 1
make dev-web                # terminal 2
make seed && make demo
make test                   # pytest; fails if rules coverage < 100%
make eval                   # writes api/app/eval/eval_report.json, shown on /eval
```
`make gen-data` regenerates the synthetic bills, voice notes, 2B and fixture cache. It is deterministic (seed 42), and voice notes use macOS `say -v Lekha`. `make record` runs the eval online to record real model output into `data/llm_cache.json`.

## Environment variables
See `.env.example`. The main ones:

| Var | Default | Meaning |
|---|---|---|
| `DEMO_MODE` | `offline` | `offline` replays `data/llm_cache.json` only; `online` calls providers and records |
| `DEMO_TODAY` | `2026-11-25` | pins "today" to the seeded quarter (Oct–Dec 2026) |
| `LLM_PROVIDER` / `LLM_MODEL` / `LLM_FAST_MODEL` | `anthropic` / `claude-opus-5-5` / `claude-haiku-5-5` | vision extraction / router + explanations; `gemini` + `GEMINI_MODEL` also supported |
| `ASR_PROVIDER` | `sarvam` | `sarvam` (saarika, hi-IN), `whisper` (OpenAI), `local` (faster-whisper) |
| `EMBEDDINGS_PROVIDER` | `hash` | `hash` (offline) or `sentence-transformers` |
| `WA_TOKEN`, `WA_PHONE_NUMBER_ID`, `WA_VERIFY_TOKEN`, `WA_APP_SECRET` | – | WhatsApp Cloud API; the simulator needs none |
| `DATABASE_URL` | SQLite in `data/runtime` | Postgres in Docker |
| `LLM_TEXT_PROVIDER` | same as `LLM_PROVIDER` | text-only steps; `lyzr` uses your Lyzr agent (`LYZR_API_KEY`, `LYZR_AGENT_ID`) |
| `OWNER_PHONE`, `NUDGE_TEST_PHONE` | seeded fake numbers | your phone as the shop owner; where supplier reminders go |
| `WA_NUDGE_TEMPLATE` | – | approved template for reminders outside WhatsApp's 24-hour window |

`.env` is loaded automatically (Docker via `env_file`, local runs by `app/config.py`). `make doctor` shows what is configured without printing secrets.

## Accounts

Open the web app and log in, or create an account. Demo business: **Gupta Hardware & Cement** / **gupta123**.
CA portal (**I'm a CA** tab): **ritu.malhotra@example.com** / **ritu123**. It opens `/clients` with every business that named
that CA's email at sign-up, and **Open** switches all pages to that client.
Businesses without a GSTIN pick **Not registered** and their state: sales carry no GST (CGST Act s.32(1)), there are no
returns or ITC, inter-State sales are flagged (s.24(i)), and the dashboard tracks turnover against ₹20 lakh (s.22(1)).

Every API route except health, login/sign-up, the WhatsApp/Twilio webhooks, samples and the eval report needs the
signed token login returns (`Authorization: Bearer …`; media takes `?t=`). Owners see only their business, a CA only
their clients, and only the demo shop or its CA can call `/demo/reset` (open on an empty database so it can be seeded).
`SESSION_SECRET` signs tokens; without it one is generated in the runtime dir.
Sign-up asks for the business name, password, the owner's WhatsApp number, business type (retail, wholesale,
manufacturer, restaurant, services or other, plus a sub-type), GSTIN (the state comes from its first two digits),
GST scheme, approximate turnover and, optionally, products with HSN, unit, price and opening stock.
Every business has its own customers, suppliers, bills, approvals and stock. On WhatsApp all owners message one
number and are told apart by the number they write from. `make seed` / "Reset demo data" removes accounts created
since the last reset.

## Demo script (5 minutes)
All seven steps run in `/simulator` with `DEMO_MODE=offline` (the samples are in the right-hand panel). `web/e2e/demo.spec.ts` automates them.

1. **Voice note**: “Sharma ji ko 40 bori cement bheja, 18 hazaar ka bill”. The reply is a confirmation card: Sharma Traders (fuzzy-matched), HSN 2523 @ 18%, taxable back-calculated from ₹18,000.
2. **Cement billed at 28% after GST 2.0**: `RATE_MISMATCH` citing 9/2025-CT(Rate) Sch II S.No. 9 (cement is 18%), then the owner taps **Fix to 18%** and the tax is recomputed.
3. **Invalid GSTIN + duplicate number** (Bansal Pipes `BPF/2026/118`): both are listed in one message, and the owner taps **Discard duplicate**.
4. **Inter-state sale billed CGST+SGST** (Haryana customer): `POS_TAX_TYPE_MISMATCH`, then **Change to IGST**. It is over ₹50,000, so the card offers **Draft e-way bill**. Send `PB10AB1234 132103` and tap **Generate**.
5. **Weekly IMS digest**: “₹6,840 ITC at risk from 2 suppliers”, computed from the books vs 2B. The owner taps **Send reminders**, the graph resumes, and the reminders appear as dashed “Sent to supplier” bubbles. The graph then pauses again for **Accept on IMS**. `/approvals` shows the trace paused at `await_approval`.
6. **Smudged handwritten receipt**: total confidence is below 0.85, so the bot asks one question with buttons (₹4,720 / ₹4,270 / Discard).
7. **CA portal → Returns**: **Prepare GSTR-1 & 3B**, parity ✅, head-wise net payable, late fee/interest, JSON download. **Approve period close & submit** returns a MockPortal ARN.

Also try `/notices` (dated RAG with citations and a “check with your CA” fallback), `/reconciliation`, `/eway`, `/dashboard` and `/eval`.

## Tests
- `api/tests/test_rules.py`: every rule, 100% line coverage of `app/rules` (enforced by `make test`).
- `api/tests/test_agents.py`: reconciler categories and fuzzy match, eligible ITC + set-off, GSTR JSON, e-way distance, party resolution.
- `api/tests/test_demo_flow.py`: the 7 demo steps end to end through the simulator endpoint, with interrupt/resume and trace, webhook verify + dedupe, notice date filtering.
- `web/e2e/demo.spec.ts`: Playwright, the same 7 steps in the real UI.

## Known limitations
- **Until you run `make record`, the offline cache holds *fixture* extractions** written from ground truth, so `/eval` extraction accuracy is 100% by construction and is flagged as such. In online mode fixtures are ignored and real model output replaces them. The planted-failure catch rate and ITC precision/recall are real either way, because they test deterministic code.
- Step 6 (smudged receipt) relies on the vision model *reporting* low confidence on the smudged total. Check the F5 row on `/eval` after recording.
- Goods rates, e-way limits, late fees, interest and due dates are checked against the official texts in `data/legal/` (INDEX.md sections 1 and 8), and each value cites its source. The late-fee cap uses the up-to-₹1.5-crore slab for every shop. Punjab uses Rule 138's ₹50,000 intra-state limit because no current state notification was found. TDS sections and the KB summaries are still best-effort: have a CA check `tds_mapper.py` and `kb/cgst_summaries.md`.
- One HSN line per invoice. Multi-line bills need an `invoice_line` table.
- Logins are store name / CA email + password (scrypt-hashed) with a 7-day signed token; there is no password reset, rate limiting or token revocation yet. Media files need a login but are not checked per business. One process-wide lock serializes graph steps.
- Stock is counted in each product's own unit; a bill in a different unit moves the number as-is.
- GST rates cover **goods** from 22-09-2025 onwards, built from the official notifications in `data/legal/` (9/2025, 10/2025, 14/2025-CT(Rate) and amendments to 03/2026). Services rates, older bills and special concessional notifications are not loaded; those bills say "rate not checked".
- Composition dealers: bills of supply, no tax on sales, eligibility at sign-up. Their returns (not GSTR-1/3B) are not prepared yet.
- WhatsApp: supplier reminders outside the 24-hour window need the approved template from SETUP.md Part 6. Media types beyond image/PDF/audio are ignored. Messages from unknown numbers get a polite acknowledgement and never run owner flows.
- The GSTR JSON follows the public offline-tool shape but is not validated against GSTN's schema. Only MockPortal exists, with no GSP sandbox.
- Docker Compose and the Postgres checkpointer path were written but not run in the build environment (no Docker there). The SQLite path is what the test suite and Playwright exercised.

See `DECISIONS.md` for every judgement call and `CHANGELOG.md` for milestones.
