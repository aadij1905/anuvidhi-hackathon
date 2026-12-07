"""First Sarvam call: transcribe one demo voice note. Run from api/:  python scripts/sarvam_first_call.py [audio file]"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import config  # noqa: E402  (loads the repo's .env into the environment)
from sarvamai import SarvamAI  # noqa: E402

audio = Path(sys.argv[1]) if len(sys.argv) > 1 else config.SEED_DIR / "voice" / "sharma_cement.wav"
client = SarvamAI(api_subscription_key=os.environ["SARVAM_API_KEY"])
with open(audio, "rb") as f:
    r = client.speech_to_text.transcribe(file=f, model="saaras:v4", mode="transcribe", language_code="hi-IN")
print("file:      ", audio.name)
print("transcript:", r.transcript)
print("language:  ", r.language_code)
