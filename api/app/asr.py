"""Speech-to-text for Hindi/Hinglish voice notes. Provider via ASR_PROVIDER; cached like LLM calls."""
import shutil
import subprocess
import time

import httpx

from app import cache, config
from app.obs import event


def _sarvam(audio: bytes, filename: str) -> str:
    from sarvamai import SarvamAI

    r = SarvamAI(api_subscription_key=config.SARVAM_API_KEY).speech_to_text.transcribe(
        file=(filename, audio), model=config.SARVAM_MODEL, mode=config.SARVAM_MODE, language_code=config.SARVAM_LANGUAGE)
    return r.transcript


def _whisper(audio: bytes, filename: str) -> str:
    r = httpx.post("https://api.openai.com/v1/audio/transcriptions", timeout=60,
                   headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
                   data={"model": "whisper-1", "language": "hi"}, files={"file": (filename, audio)})
    r.raise_for_status()
    return r.json()["text"]


def _local(audio: bytes, filename: str) -> str:
    import tempfile

    from faster_whisper import WhisperModel

    with tempfile.NamedTemporaryFile(suffix=filename[-4:]) as f:
        f.write(audio)
        f.flush()
        segments, _ = WhisperModel("small").transcribe(f.name, language="hi")
        return " ".join(s.text for s in segments)


def to_wav(audio: bytes, filename: str) -> tuple[bytes, str]:
    """WhatsApp voice notes are OGG/Opus and browser recordings WebM; every ASR accepts 16 kHz mono WAV.
    Needs ffmpeg on PATH (in the Docker image; `brew install ffmpeg` locally). Without it, send as is."""
    if filename.lower().endswith(".wav") or not shutil.which("ffmpeg"):
        return audio, filename
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", "16000", "-f", "wav", "pipe:1"],
                       input=audio, capture_output=True, timeout=60)
    if r.returncode != 0:
        event("ffmpeg_failed", error=r.stderr.decode()[:300])
        return audio, filename
    return r.stdout, filename.rsplit(".", 1)[0] + ".wav"


def transcribe(audio: bytes, filename: str = "note.ogg") -> str:
    fn = {"sarvam": _sarvam, "whisper": _whisper, "local": _local}[config.ASR_PROVIDER]

    def call():
        t0 = time.time()
        # Sarvam takes OGG/Opus and WebM directly (faster); Whisper/local get 16 kHz WAV
        text = fn(audio, filename) if config.ASR_PROVIDER == "sarvam" else fn(*to_wav(audio, filename))
        event("asr_call", provider=config.ASR_PROVIDER, latency_ms=int((time.time() - t0) * 1000))
        return text

    return cache.cached_call("asr", call, media=audio)
