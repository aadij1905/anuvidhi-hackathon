"""Record/replay cache for LLM + ASR calls, keyed by input hash. DEMO_MODE=offline serves only from here.
Entries carry `source`: "recorded" (real provider output) or "fixture" (written by the seed generator from
ground truth so the demo runs before anyone has recorded online)."""
import hashlib
import json
import threading
import time

from app import config

_lock = threading.Lock()
_data: dict | None = None


class OfflineMiss(RuntimeError):
    pass


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def key(task: str, media: bytes | None = None, text: str | None = None) -> str:
    return sha(f"{task}|{sha(media) if media else ''}|{text or ''}".encode())


def _load() -> dict:
    global _data
    if _data is None:
        _data = json.loads(config.CACHE_PATH.read_text()) if config.CACHE_PATH.exists() else {}
    return _data


def get(k: str):
    entry = _load().get(k)
    return entry and entry["value"]


def entry(k: str) -> dict | None:
    return _load().get(k)


def put(k: str, value, task: str, source: str = "recorded", latency_ms: int | None = None) -> None:
    with _lock:
        d = _load()
        if source == "fixture" and d.get(k, {}).get("source") == "recorded":
            return  # never clobber a real recording with a fixture
        d[k] = {"task": task, "source": source, "value": value, **({"latency_ms": latency_ms} if latency_ms else {})}
        config.CACHE_PATH.write_text(json.dumps(d, indent=1, sort_keys=True, ensure_ascii=False))


def cached_call(task: str, fn, media: bytes | None = None, text: str | None = None):
    """Offline: replay whatever is cached. Online: replay real recordings only; a fixture (ground truth written by
    the seed generator) is replaced by a real call, so `make record` measures the model, not the answer key."""
    k = key(task, media, text)
    e = entry(k)
    if e is not None and (config.DEMO_MODE == "offline" or e["source"] == "recorded"):
        return e["value"]
    if config.DEMO_MODE == "offline":
        raise OfflineMiss(f"offline cache miss for {task}")
    t0 = time.time()
    value = fn()
    put(k, value, task, latency_ms=int((time.time() - t0) * 1000))  # replayed later as the real time-to-log
    return value
