"""Settings from env. Plain os.environ: nothing here needs validation beyond defaults."""
import os
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(path: Path) -> None:
    """Read KEY=value lines from the repo's .env; real environment variables win."""
    if os.getenv("ANUVIDDHI_NO_DOTENV") or not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.split(" #")[0].strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv(ROOT / ".env")
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))
RUNTIME_DIR = Path(os.getenv("RUNTIME_DIR", DATA_DIR / "runtime"))
MEDIA_DIR = RUNTIME_DIR / "media"
SEED_DIR = DATA_DIR / "seed"
CACHE_PATH = Path(os.getenv("LLM_CACHE_PATH", DATA_DIR / "llm_cache.json"))

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{RUNTIME_DIR / 'anuviddhi.db'}")
# Hosts (Render, Neon, Railway) hand out postgres:// or postgresql://; we use the psycopg 3 driver
DATABASE_URL = re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", DATABASE_URL)
DEMO_MODE = os.getenv("DEMO_MODE", "offline")  # offline = replay cache only; online = call providers + record

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "anthropic")  # anthropic | gemini (bill photos/PDFs need vision)
LLM_TEXT_PROVIDER = os.getenv("LLM_TEXT_PROVIDER", LLM_PROVIDER)  # anthropic | gemini | lyzr (text-only steps)
LYZR_API_KEY = os.getenv("LYZR_API_KEY", "")
LYZR_AGENT_ID = os.getenv("LYZR_AGENT_ID", "")  # default agent for every text step
# Optional per-step agents, e.g. "route=abc,extract_voice=def,classify_hsn=ghi,notice=jkl"; missing steps use LYZR_AGENT_ID
LYZR_AGENTS = dict(x.split("=", 1) for x in os.getenv("LYZR_AGENTS", "").replace(" ", "").split(",") if "=" in x)
LYZR_USER_ID = os.getenv("LYZR_USER_ID", "anuviddhi@demo")
LYZR_URL = os.getenv("LYZR_URL", "https://agent-prod.studio.lyzr.ai/v3/inference/chat/")
LLM_MODEL = os.getenv("LLM_MODEL", "claude-opus-5-5")
LLM_FAST_MODEL = os.getenv("LLM_FAST_MODEL", "claude-haiku-5-5")
LLM_EFFORT = os.getenv("LLM_EFFORT", "low")  # thinking depth for Claude calls: low | medium only (speed + cost)
if LLM_EFFORT not in ("low", "medium"):
    LLM_EFFORT = "medium"
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

ASR_PROVIDER = os.getenv("ASR_PROVIDER", "sarvam")  # sarvam | whisper | local
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", "")
SARVAM_MODEL = os.getenv("SARVAM_MODEL", "saaras:v4")
SARVAM_MODE = os.getenv("SARVAM_MODE", "translit")  # romanised Hinglish: "Sharma ji ko chaalis bori cement bheja"
SARVAM_LANGUAGE = os.getenv("SARVAM_LANGUAGE", "hi-IN")  # or "unknown" to auto-detect
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

EMBEDDINGS_PROVIDER = os.getenv("EMBEDDINGS_PROVIDER", "hash")  # hash | sentence-transformers
EMBEDDINGS_MODEL = os.getenv("EMBEDDINGS_MODEL", "sentence-transformers/all-MiniLM-L6-v2")

WA_TOKEN = os.getenv("WA_TOKEN", "")
WA_PHONE_NUMBER_ID = os.getenv("WA_PHONE_NUMBER_ID", "")
WA_VERIFY_TOKEN = os.getenv("WA_VERIFY_TOKEN", "anuviddhi-verify")
WA_APP_SECRET = os.getenv("WA_APP_SECRET", "")
WA_GRAPH_URL = os.getenv("WA_GRAPH_URL", "https://graph.facebook.com/v25.0")
WA_NUDGE_TEMPLATE = os.getenv("WA_NUDGE_TEMPLATE", "")  # approved template for supplier reminders (optional)
WA_TEMPLATE_LANG = os.getenv("WA_TEMPLATE_LANG", "en")
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")  # set both to send WhatsApp via the Twilio sandbox instead
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_WHATSAPP_FROM = os.getenv("TWILIO_WHATSAPP_FROM", "+14155238886")  # Twilio's shared sandbox number

# Real phones for a live demo (E.164, with +). Seeded values are fake.
OWNER_PHONE = os.getenv("OWNER_PHONE", "")  # the shop owner's WhatsApp number
NUDGE_TEST_PHONE = os.getenv("NUDGE_TEST_PHONE", "")  # send every supplier reminder here (a teammate's phone)

CONFIDENCE_THRESHOLD = 0.85
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")


def today() -> date:
    """DEMO_TODAY pins the calendar so the seeded quarter stays 'current' in demos."""
    return date.fromisoformat(os.environ["DEMO_TODAY"]) if os.getenv("DEMO_TODAY") else date.today()


for d in (RUNTIME_DIR, MEDIA_DIR):
    d.mkdir(parents=True, exist_ok=True)
