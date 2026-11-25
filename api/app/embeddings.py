"""Text embeddings. Default `hash`: deterministic hashed bag of words + bigrams, zero downloads, works offline.
`sentence-transformers`: a small open model (pip install '.[local]')."""
import hashlib
import math
import re
from functools import lru_cache

from app import config

DIM = 512
STOP = set("the a an of to in on and or is are be for by with this that it as at from under any shall may".split())


def _hash_embed(text: str) -> list[float]:
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP]
    v = [0.0] * DIM
    for tok in words + [f"{a}_{b}" for a, b in zip(words, words[1:])]:
        v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % DIM] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


@lru_cache(maxsize=1)
def _st_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(config.EMBEDDINGS_MODEL)


def embed(text: str) -> list[float]:
    if config.EMBEDDINGS_PROVIDER == "sentence-transformers":
        return _st_model().encode(text, normalize_embeddings=True).tolist()
    return _hash_embed(text)


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))  # both normalised
