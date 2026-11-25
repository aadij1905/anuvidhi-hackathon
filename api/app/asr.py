"""Speech-to-text for Hindi/Hinglish voice notes. Provider via ASR_PROVIDER; cached like LLM calls."""
import time

import httpx

from app import cache, config
from app.obs import event


def _sarvam(audio: bytes, filename: str) -> str:
    r = httpx.post("https://api.sarvam.ai/speech-to-text", timeout=60,
                   headers={"api-subscription-key": config.SARVAM_API_KEY},
                   data={"model": "saarika:v2.5", "language_code": "hi-IN"},
                   files={"file": (filename, audio)})
    r.raise_for_status()
    return r.json()["transcript"]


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


def transcribe(audio: bytes, filename: str = "note.ogg") -> str:
    fn = {"sarvam": _sarvam, "whisper": _whisper, "local": _local}[config.ASR_PROVIDER]

    def call():
        t0 = time.time()
        text = fn(audio, filename)
        event("asr_call", provider=config.ASR_PROVIDER, latency_ms=int((time.time() - t0) * 1000))
        return text

    return cache.cached_call("asr", call, media=audio)
