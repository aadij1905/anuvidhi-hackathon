"""Record/replay cache for LLM + ASR calls, keyed by input hash. DEMO_MODE=offline serves only from here.
Entries carry `source`: "recorded" (real provider output) or "fixture" (written by the seed generator from
ground truth so the demo runs before anyone has recorded online)."""
import hashlib
import json
import threading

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


def put(k: str, value, task: str, source: str = "recorded") -> None:
    with _lock:
        d = _load()
        if source == "fixture" and d.get(k, {}).get("source") == "recorded":
            return  # never clobber a real recording with a fixture
        d[k] = {"task": task, "source": source, "value": value}
        config.CACHE_PATH.write_text(json.dumps(d, indent=1, sort_keys=True, ensure_ascii=False))


def cached_call(task: str, fn, media: bytes | None = None, text: str | None = None):
    """Replay if cached; otherwise call (online only) and record."""
    k = key(task, media, text)
    hit = get(k)
    if hit is not None:
        return hit
    if config.DEMO_MODE == "offline":
        raise OfflineMiss(f"offline cache miss for {task}")
    value = fn()
    put(k, value, task)
    return value
