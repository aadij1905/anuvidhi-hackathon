"""Settings from env. Plain os.environ: nothing here needs validation beyond defaults."""
import os
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))
RUNTIME_DIR = Path(os.getenv("RUNTIME_DIR", DATA_DIR / "runtime"))
MEDIA_DIR = RUNTIME_DIR / "media"
SEED_DIR = DATA_DIR / "seed"
CACHE_PATH = Path(os.getenv("LLM_CACHE_PATH", DATA_DIR / "llm_cache.json"))

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{RUNTIME_DIR / 'anuviddhi.db'}")
DEMO_MODE = os.getenv("DEMO_MODE", "offline")  # offline = replay cache only; online = call providers + record

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "anthropic")  # anthropic | gemini
LLM_MODEL = os.getenv("LLM_MODEL", "claude-opus-5-5")
LLM_FAST_MODEL = os.getenv("LLM_FAST_MODEL", "claude-haiku-5-5")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

ASR_PROVIDER = os.getenv("ASR_PROVIDER", "sarvam")  # sarvam | whisper | local
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

EMBEDDINGS_PROVIDER = os.getenv("EMBEDDINGS_PROVIDER", "hash")  # hash | sentence-transformers
EMBEDDINGS_MODEL = os.getenv("EMBEDDINGS_MODEL", "sentence-transformers/all-MiniLM-L6-v2")

WA_TOKEN = os.getenv("WA_TOKEN", "")
WA_PHONE_NUMBER_ID = os.getenv("WA_PHONE_NUMBER_ID", "")
WA_VERIFY_TOKEN = os.getenv("WA_VERIFY_TOKEN", "anuviddhi-verify")
WA_APP_SECRET = os.getenv("WA_APP_SECRET", "")
WA_GRAPH_URL = os.getenv("WA_GRAPH_URL", "https://graph.facebook.com/v21.0")

CONFIDENCE_THRESHOLD = 0.85
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")


def today() -> date:
    """DEMO_TODAY pins the calendar so the seeded quarter stays 'current' in demos."""
    return date.fromisoformat(os.environ["DEMO_TODAY"]) if os.getenv("DEMO_TODAY") else date.today()


for d in (RUNTIME_DIR, MEDIA_DIR):
    d.mkdir(parents=True, exist_ok=True)
