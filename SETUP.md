# Anuviddhi: complete setup guide

From a fresh laptop to a live demo where the shop owner sends bill photos and voice notes from a real phone on WhatsApp. Do the parts in order. Each part ends with a check, so you know it worked before moving on.

| Part | What you get | Time | Cost |
|---|---|---|---|
| 1. Tools | Everything installed | 20 min | Free |
| 2. Offline demo | Full demo in the web simulator, no keys | 10 min | Free |
| 3. API keys | Real AI reading bills and voice notes | 20 min | ~$20 Anthropic credit is plenty; Sarvam gives free credit |
| 4. Record + evaluate | Real accuracy numbers, offline replay of real AI output | 20 min | A few dollars |
| 5. WhatsApp | The bot on your real phone | 60 min | Free (Meta test number) |
| 6. Supplier reminders | Reminders reach a teammate's phone | 15 min + Meta review | Free |
| 7. Lyzr agents | Each text-only AI step runs on its own Lyzr agent | 30 min | Lyzr credits |
| 8. Demo day | Checklist and fallback plan | n/a | n/a |
| 9. Deploy | Public URL: API + DB on Render, web on Vercel | 30 min | Free tier |

---

## Part 1: Install tools

You can run with Docker (closest to production) or locally. Install both if you can; local is easier to debug.

**macOS (Homebrew):**
```bash
brew install --cask docker        # Docker Desktop: open it once so it starts
brew install uv node ffmpeg ngrok
```
- `ffmpeg` converts WhatsApp voice notes (OGG) and browser recordings (WebM) to WAV for speech-to-text. The Docker image already has it.
- `ngrok` gives your laptop a public HTTPS address so Meta can deliver WhatsApp messages to it.

**Get the code and config:**
```bash
cd anuviddhi
cp .env.example .env
```
The app reads `.env` automatically, both in Docker and locally.

**Local Python environment.** The project folder is on an external drive, where Python virtual environments break because of macOS `._` files. Keep the environment on the internal disk:
```bash
uv venv --python 3.11 ~/.venvs/anuviddhi
uv pip install --python ~/.venvs/anuviddhi -e "api[dev]"
cd web && npm install && cd ..
```
From then on, add `VENV=~/.venvs/anuviddhi` to local `make` commands, or run `export VENV=~/.venvs/anuviddhi` once per terminal.

✅ **Check:** `docker --version`, `ffmpeg -version`, `ngrok version` all print a version.

---

## Part 2: Offline demo (no keys)

**Docker:**
```bash
make up        # postgres + api (:8000) + web (:3000)
make seed      # load Gupta Hardware & Cement's quarter
make demo      # Playwright clicks through all 7 demo steps
```

**Or locally (two terminals):**
```bash
make dev-api VENV=~/.venvs/anuviddhi     # terminal 1
make dev-web                             # terminal 2
make seed && make demo                   # terminal 3
```

Open http://localhost:3000/simulator and click the samples on the right, in this order:
1. 🎤 Sharma ji voice note
2. F1 bill
3. F2,F3 bill
4. F4 bill
5. 📊 Weekly IMS digest
6. F5 bill
7. Then go to **Returns** and click **Prepare**, then **Approve**.

✅ **Check:** `make doctor` shows `"offline_demo": true`, and `make demo` says `1 passed`.

---

## Part 3: API keys

**Which to buy:** buy **Anthropic**. You do **not** need OpenAI.
- The app's bill reading (photos *and* PDFs) is built and tested around Claude.
- OpenAI is only an optional backup for voice (Whisper).
- Gemini also works for bill reading if you already have Google credit.

### 3a. Anthropic (required): reads bills, routes messages, explains notices
1. Go to https://platform.claude.com and sign up.
2. Go to **Billing** and add credit. $20 covers recording all samples many times over.
3. Go to **Settings → API Keys → Create Key**, name it `anuviddhi`, and copy it. It starts with `sk-ant-` and is shown only once.
4. In `.env`: `ANTHROPIC_API_KEY=sk-ant-...`

Models and cost:
- **$5 of credit:** set `LLM_MODEL=claude-sonnet-5-5` (about 6 s and about 1–2¢ per bill at `LLM_EFFORT=low`).
- **$10 or more:** `claude-opus-5-5` is the most accurate on messy bills.
- `LLM_FAST_MODEL=claude-haiku-5-5` handles routing and notices.
- `LLM_EFFORT` is `low` (default) or `medium`; use medium only if `/eval` shows misreads.

Re-run Part 4 after changing models.

### 3b. Sarvam AI (required for voice): Hindi/Hinglish speech-to-text
1. Go to https://dashboard.sarvam.ai and sign up. New accounts get free credit.
2. Open **API Keys**, create a key, and copy it.
3. In `.env`: `SARVAM_API_KEY=...` and `ASR_PROVIDER=sarvam`
4. Test it with one call: `cd api && ~/.venvs/anuviddhi/bin/python scripts/sarvam_first_call.py`. It transcribes the Sharma ji demo voice note.

The app uses the `sarvamai` SDK with model `saaras:v4` and mode `translit`, which returns romanised Hinglish ("Sharma Ji ko chaalis bori cement bheja, atharah hazaar ka bill") so party names match the customer list. Change `SARVAM_MODEL` / `SARVAM_MODE` / `SARVAM_LANGUAGE` in `.env` if needed.

Cost: new accounts get ₹100 free, and speech-to-text is ₹0.49 per minute, so a 6-second voice note costs about 5 paise. Keep voice notes under 30 seconds; Sarvam's standard endpoint is meant for short clips.

**No Sarvam?** Either:
- `ASR_PROVIDER=whisper` plus `OPENAI_API_KEY` (https://platform.openai.com, then API keys), or
- `ASR_PROVIDER=local` (free, runs on your laptop, weaker on Hinglish): `uv pip install --python ~/.venvs/anuviddhi -e "api[local]"`.

### 3c. Switch to online mode
In `.env`:
```
DEMO_MODE=online
```
Docker: restart the API so it re-reads `.env`: `docker compose up -d api`. Local: restart `make dev-api`.

✅ **Check:** `make doctor` shows `"online_ai": true`.

---

## Part 4: Record real AI output and measure accuracy

```bash
make record VENV=~/.venvs/anuviddhi
```
This sends every sample bill (60 + 4 demo bills) and all 5 voice notes to the real models. It saves the answers and how long each took in `data/llm_cache.json`, then writes the evaluation report. Expect roughly 5–15 minutes.

Then open http://localhost:3000/eval:
- The yellow "fixture" banner should be gone, and the cache line should say `recorded`.
- Printed ≥ 95%, handwritten ≥ 85% and voice ≥ 90% are the targets. Each row in **Per-bill extraction** lists the fields the model got wrong.
- Time to log is now the real model time (target under 15 s).

Why this matters: after recording, `DEMO_MODE=offline` replays **real** model answers. Your stage demo then shows genuine AI output even if the internet dies. Commit `data/llm_cache.json` after recording.

✅ **Check:** `/eval` shows no fixture warning, and the planted-error checklist is all ✅.

---

## Part 5: WhatsApp on your real phone

You need two phones you control:
- an **owner** phone (yours)
- optionally a **teammate's** phone to receive supplier reminders (Part 6).

Both need WhatsApp installed. Meta's free test number sends the bot's messages, so no SIM is needed for the bot.

### 5a. Create the Meta app
1. Go to https://developers.facebook.com and log in with Facebook. Click **Get Started** if it's your first time and verify your account.
2. **My Apps → Create App**. For the use case, pick **Other**, then the **Business** app type. Name it `Anuviddhi` and create it. If asked for a business portfolio, create one (any name).
3. On the app dashboard, find **WhatsApp** and click **Set up**. Meta creates a **test WhatsApp Business Account** with a **test phone number**.

### 5b. Copy IDs and a token
4. Go to **WhatsApp → API Setup** (sometimes called "Getting started").
   - **Phone number ID** (under the test number) → `.env` `WA_PHONE_NUMBER_ID=...`
   - **Temporary access token** (Generate) → `.env` `WA_TOKEN=...`. It lasts 24 hours; step 7 makes a permanent one.
5. In the **To** field, click **Manage phone number list**. Add the owner phone (and your teammate's), and enter the code WhatsApp sends each one. Test numbers can only message up to 5 verified recipients.
6. Click **Send message** on that page once. A "hello_world" template arrives on your phone, which proves the account works.

### 5c. Permanent token (so the demo doesn't break after 24 h)
7. Go to https://business.facebook.com → **Settings** → **Users → System users** → **Add**. Name it `anuviddhi-bot`, role **Admin**.
   - **Assign assets → Apps →** your app, with full control.
   - **Generate token →** pick your app. Expiry: **Never**. Permissions: `whatsapp_business_messaging` and `whatsapp_business_management`.
   - Copy the token into `.env` `WA_TOKEN=...`, replacing the temporary one.

### 5d. App secret and verify token
8. In the developer app: **App settings → Basic → App secret → Show**. Copy it into `.env` `WA_APP_SECRET=...`. The bot then rejects webhook calls that don't come from Meta.
9. Make up any random string for `.env` `WA_VERIFY_TOKEN=` (for example `anuviddhi-7f3k2`). You'll paste the same string into Meta in step 13.

### 5e. Phones
10. In `.env`:
    ```
    OWNER_PHONE=+91XXXXXXXXXX        # your phone, with country code
    NUDGE_TEST_PHONE=+91YYYYYYYYYY   # teammate (or your own number again)
    DEMO_MODE=online
    ```
    Restart the API (`docker compose up -d api`, or restart `make dev-api`), then run `make seed`. Reset is what writes your number in as the shop owner.

### 5f. Public URL + webhook
11. Make a free account at https://ngrok.com, copy your authtoken from the dashboard, and run:
    ```bash
    ngrok config add-authtoken <your-ngrok-token>
    make tunnel                     # = ngrok http 8000
    ```
    Copy the `https://....ngrok-free.app` address and keep this terminal open. Your ngrok dashboard may offer one free **static domain**; if it does, run `ngrok http --url=<that-domain> 8000` so the URL never changes and you configure Meta only once.
12. Check it from your browser: `https://<ngrok-url>/health` should show `{"ok": true, ...}`.
13. In the developer app go to **WhatsApp → Configuration → Webhook → Edit**:
    - **Callback URL:** `https://<ngrok-url>/webhooks/whatsapp`
    - **Verify token:** the string from step 9
    - Click **Verify and save**. It turns green only if the API is running and the tokens match.
14. On the same page, under **Webhook fields**, click **Manage** and **Subscribe** to `messages`.

### 5g. Test
15. On your phone, open WhatsApp and message the test number (shown on API Setup) with `hi`. You should get the welcome message with two buttons.
16. Try these:
    - Photo of a bill: take a photo of a printed bill, or of a seed image on your laptop screen (`data/seed/invoices/demo_f1_obsolete.png`).
    - A voice note: "Sharma ji ko 40 bori cement bheja, 18 hazaar ka bill".
    - Tap **📊 IMS digest**, then **Send reminders**.
17. Watch the same conversation live in the CA portal: http://localhost:3000/approvals (with graph trace) and `/dashboard`.

✅ **Check:** `make doctor` shows `"live_whatsapp": true`, and your phone gets a confirmation card for a bill photo.

---

## Part 6: Supplier reminders that reach a real phone

WhatsApp lets a business freely message someone only within **24 hours of that person's last message to the business**. Outside that window, you must use a **template** that Meta has approved. You have two options:

**Quick option (enough for a demo):** an hour before the demo, your teammate sends any message ("hi") to the test number. They get a polite auto-reply and are not treated as the owner. Their reminders then go through as normal messages for 24 hours.

**Proper option: an approved template.**
1. Go to https://business.facebook.com/wa/manage/message-templates/ and make sure your test WhatsApp account is selected. Click **Create template**.
2. **Category:** Utility. **Name:** `supplier_gst_reminder`. **Language:** English.
3. **Body:** paste exactly the text below. The app fills {{1}}–{{4}} with the supplier name, your business name, the invoice numbers and the GST amount.
   ```
   Namaste {{1}} ji, this is {{2}}. Invoice(s) {{3}} with GST {{4}} are not showing in our GSTR-2B yet. Kindly upload them in your GSTR-1/IFF so we can claim ITC. Thank you!
   ```
   Meta asks for sample values, for example `Ludhiana Paint House`, `Gupta Hardware & Cement`, `LPH/1187`, `₹3,960`.
4. Submit. Utility templates are usually approved in minutes to a few hours.
5. In `.env`: `WA_NUDGE_TEMPLATE=supplier_gst_reminder` and `WA_TEMPLATE_LANG=en` (must match the language you picked). Restart the API.

The CA portal and simulator still show the full bilingual text. WhatsApp delivers the template version.

✅ **Check:** after **Send reminders**, the teammate's phone receives the reminder. If delivery fails, the simulator bubble shows ⚠️ with Meta's reason.

---

## Part 7: Lyzr agents (hackathon sponsor)

**What runs where.** Anuviddhi has four text-only AI steps. Each can run on its own Lyzr agent:

| Step (`task`) | What it does | Called from |
|---|---|---|
| `route` | Decides what a WhatsApp message wants (bill, return, e-way, notice, question…) | `api/app/graph/build.py` |
| `extract_voice` | Turns a Hinglish voice-note transcript into invoice fields | `api/app/agents/intake.py` |
| `classify_hsn` | Guesses the HSN code from an item description | `api/app/agents/intake.py` |
| `notice` | Explains a GST notice using the passages our own dated search found | `api/app/agents/notice_explainer.py` |

**What stays off Lyzr, on purpose:**
- **Bill photos and PDFs** stay on Claude (`LLM_PROVIDER`), because Lyzr's chat API doesn't document image input.
- **Tax rates, math, thresholds and late fees** stay in `api/app/rules/`. The AI only extracts and explains.
- **The approval step and its pause/resume** stay in LangGraph.

The pitch line: *"Lyzr agents handle language, a deterministic engine handles tax law, and a human approves every action."*

### Step 1: Account and API key
1. Sign in at https://studio.lyzr.ai.
2. Open **Account → API Keys** and create a key. Copy it now.
3. Check your credits under billing. Lyzr's docs describe two pricing models:
   - per run (about $0.06 per single-agent run, plus model tokens at cost)
   - per token (1 credit = $1)

   Either way, Lyzr-hosted models draw from your credits. If you connect your own model key under **Connections → Models**, the token cost moves to that key.

### Step 2: Create the four agents
For each row below: **Agents → New Agent**, fill the fields, test in the **Playground**, then **Deploy** (visibility: Private).

Use these fields for **every** agent:
- **Model:** a fast, cheap one (GPT-4o mini or Claude Haiku). Only `extract_voice` may need a stronger model; check the eval in Step 5.
- **Instructions (shared):** "Reply with exactly one JSON object that matches the JSON Schema given in the user's message. No prose, no markdown fences. Use "" for unknown text fields. Never invent GSTINs, amounts or rates: leave them empty if they aren't in the input."
- **Features:** all off: no Memory, no Knowledge Base, no Tools, no Structured Output. Our code sends the JSON Schema in each message, validates the reply and retries once with the error.

| Name | Role | Goal |
|---|---|---|
| `anuviddhi-router` | Message router for a GST assistant on WhatsApp | Classify one shop-owner message into one intent |
| `anuviddhi-voice-intake` | Invoice data-entry clerk for Indian shops | Turn a Hinglish voice-note transcript into invoice fields |
| `anuviddhi-hsn` | HSN classification assistant | Suggest the most likely HSN code for an item description |
| `anuviddhi-notice` | GST notice explainer for small business owners | Explain a notice in plain Hinglish, citing only the passages given |

**Test in the Playground:** paste this message: `Return JSON {"intent": "..."} for: "Sharma ji ko 40 bori cement bheja"`. Pass = the reply is bare JSON, with no prose and no code fences.

### Step 3: Copy the Agent IDs
Open each agent → **Deploy → Agent API**. The cURL example there contains `"agent_id": "..."`. Copy that value.

### Step 4: Point Anuviddhi at the agents
In `.env` (or in your Render environment variables when deployed):
```
LLM_TEXT_PROVIDER=lyzr
LYZR_API_KEY=<key from step 1>
LYZR_AGENT_ID=<router agent id>          # default for any step not listed below
LYZR_AGENTS=route=<router id>,extract_voice=<voice id>,classify_hsn=<hsn id>,notice=<notice id>
```
Using one agent for everything also works: set only `LYZR_AGENT_ID`.

Restart the API.

✅ **Check:** `make doctor` shows `"text_llm": {"provider": "lyzr", "ok": true}`.

### Step 5: Record and measure
1. Record real Lyzr output into the cache by running the eval online:
   ```bash
   make record VENV=$HOME/.venvs/anuviddhi
   ```
2. Open http://localhost:3000/eval. Voice accuracy should stay ≥ 90%, and F1–F6 should still be caught. If voice accuracy drops, switch `anuviddhi-voice-intake` to a stronger model and record again.
3. Commit `data/llm_cache.json`. Offline demos now replay Lyzr's real answers.

✅ **Check:** the graph trace on an approval (CA portal → Approvals) shows `llm_call` events with `provider: lyzr` and `model: lyzr:<agent id>`. You can show this live to the judges.

### Step 6 (optional, Studio-only): a manager agent for the pitch
Lyzr creates a manager agent when you add sub-agents under **Build → Managerial Agent → + Agent**.
1. Create `anuviddhi-manager`.
2. Add the four agents above as sub-agents. For each one, write a **Managerial Context** such as "Use anuviddhi-voice-intake when the message is a transcript of a sale or purchase".
3. Keep the manager without a Knowledge Base or tools; Lyzr recommends this.

This is good for a live Playground demo. **Don't wire it into the app.** Our LangGraph router already does this job deterministically, and its approval pauses must stay in LangGraph.

### Troubleshooting
| Symptom | Fix |
|---|---|
| `Lyzr reply did not match schema` | The agent added prose or code fences. Tighten its Instructions, or use a stronger model. |
| 401 / 403 | Wrong `LYZR_API_KEY`, or the agent isn't deployed. |
| 422 | `agent_id` empty: `LYZR_AGENT_ID` isn't set. |
| Slow replies | Pick a faster model on the agent. Calls time out after 90 s. |

---

## Part 8: Demo day

**The night before**
- [ ] Run `make record` with the final models, then commit `data/llm_cache.json`.
- [ ] Run `make test VENV=~/.venvs/anuviddhi` and `make demo`; both pass.
- [ ] Make the permanent WhatsApp token and get the template approved (or plan for the teammate's "hi").
- [ ] Charge both phones. Turn off message notifications from other apps on the owner phone.
- [ ] Record a screen video of the full simulator demo as a backup.

**One hour before**
- [ ] `make up` (or `make dev-api` + `make dev-web`), `make tunnel`, then check that `https://<ngrok-url>/health` works.
- [ ] If the ngrok URL changed (no static domain), update the callback URL in Meta (step 13).
- [ ] `make seed` for a fresh quarter, and `make doctor` shows all ✅.
- [ ] The teammate sends "hi" to the bot (if you're not using the template).
- [ ] Do one full run on the phone, then `make seed` again.

**On stage**
- Phone mirrored to the projector (QuickTime → New Movie Recording → choose the iPhone; or scrcpy for Android). The laptop shows the CA portal.
- Go through the 7 steps (README "Demo script").
- **If Wi-Fi or Meta fails:** switch to http://localhost:3000/simulator and set `DEMO_MODE=offline`. Recorded answers replay the same output with no internet. The simulator uses exactly the same backend.

---

## Part 9: Deploy (Render + Vercel)

The API and Postgres run on Render, from `render.yaml`. The web app runs on Vercel. All of it is free for a demo.

### API on Render
1. Push the repo to GitHub.
2. Render → **New → Blueprint** → pick the repo. Render reads `render.yaml` and creates `anuviddhi-api` (Docker) and `anuviddhi-db` (Postgres).
3. When asked, fill in:
   - `CORS_ORIGINS`: leave it empty for now (set it in step 6)
   - `ANTHROPIC_API_KEY` and `SARVAM_API_KEY`: only for live AI
   - the Lyzr values from Part 7
4. Wait for the deploy, then open `https://<api>.onrender.com/health`.
5. Seed the database once:
   ```bash
   make seed API=https://<api>.onrender.com
   ```
   On a fresh database the first reset needs no login.

### Web on Vercel
6. Vercel → **Add New → Project** → import the repo.
   - Set **Root Directory** to `web`.
   - Add the environment variable `NEXT_PUBLIC_API_URL=https://<api>.onrender.com`.
   - Deploy.
7. Back on Render, set `CORS_ORIGINS=https://<project>.vercel.app` on `anuviddhi-api`. It redeploys by itself.

✅ **Check:** log in at `https://<project>.vercel.app` as Gupta Hardware & Cement / gupta123, then open `/simulator`.

**Notes**
- **`NEXT_PUBLIC_API_URL` is baked in at build time.** After changing it, redeploy on Vercel.
- **The free API sleeps after 15 minutes idle,** and the first request then takes about 50 s. Open `/health` a minute before you present.
- **The free plan has no disk,** so uploaded media is lost when the API restarts. For real users, use the Starter plan plus a disk mounted at `/runtime`.
- **Render's free Postgres expires after 30 days.** Upgrade it, or point `DATABASE_URL` at Neon (any `postgres://` URL works).
- **WhatsApp:** set the Meta callback URL to `https://<api>.onrender.com/webhooks/whatsapp`. ngrok is no longer needed.
- **Docker locally:** `make up` still works. The API image now builds from the repo root, so it includes `data/` with no volume mount.

---

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Meta "Verify and save" fails | API not running, ngrok URL wrong, or `WA_VERIFY_TOKEN` differs. Open `https://<ngrok>/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=<yours>&hub.challenge=ok`; it must print `ok`. |
| Phone sends, bot never replies | `messages` field not subscribed (step 14), or the ngrok terminal was closed. Check `make logs` / the API terminal for a `POST /webhooks/whatsapp`. |
| Bot replies "Thanks, message received…" to the owner | `OWNER_PHONE` doesn't match the phone exactly (needs `+91…`), or you didn't run `make seed` after setting it. |
| ⚠️ delivery failed `131030` | Recipient not in the test number's allowed list (step 5). |
| ⚠️ delivery failed `131047` | Outside the 24-hour window: use Part 6. |
| ⚠️ delivery failed `190` / OAuth | Token expired: make the permanent token (step 7). |
| `132001` template does not exist | Template not approved yet, the name is misspelled, or `WA_TEMPLATE_LANG` doesn't match. |
| 401 on webhook | `WA_APP_SECRET` is wrong. Copy it again from App settings → Basic. |
| "📴 Offline demo mode…" reply | `DEMO_MODE=offline` and that photo/voice note was never recorded. Set `online`, or use a sample. |
| Voice note not understood | `make doctor`: `asr.ok` and `ffmpeg` must be true. Keep notes short and the room quiet. |
| Bill reading slow (> 15 s) | Try `LLM_MODEL=claude-sonnet-5-5`, then re-run `make record`. |
| Simulator says backend not reachable | Start the API and `make seed`. Local runs: http://localhost:8000/health. |
| `make install` fails with `._` files | You're on the external drive: use `VENV=~/.venvs/anuviddhi` (Part 1). |
