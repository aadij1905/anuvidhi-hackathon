"""Notice explainer: retrieval over a dated KB, answer ONLY from retrieved chunks with citations,
fall back to "Check with your CA" when retrieval is weak."""
import re
from datetime import date
from pathlib import Path

from pydantic import BaseModel

from app import cache, config, embeddings, llm

KB_FILE = Path(__file__).resolve().parents[1] / "kb" / "cgst_summaries.md"
MIN_SCORE = 0.12  # tuned for the hash embedder; sentence-transformers needs ~0.35
TOP_K = 3
FALLBACK = ("I can't answer this confidently from my sources. Please check with your CA.\n"
            "Hinglish: Is notice ke baare mein pakka jawab nahi de sakta, apne CA se baat karein.")


def parse_kb() -> list[dict]:
    chunks = []
    for m in re.finditer(r"<!-- (.+?) \| (.+?) \| (\S+) \| ?(\S*) -->\n(.+?)(?=\n<!--|\Z)", KB_FILE.read_text(), re.S):
        src, sec, frm, to, text = m.groups()
        chunks.append({"source": src.strip(), "section": sec.strip(), "effective_from": date.fromisoformat(frm),
                       "effective_to": date.fromisoformat(to) if to else None, "text": text.strip()})
    return chunks


def retrieve(chunks: list[dict], query: str, txn_date: date) -> list[tuple[float, dict]]:
    """chunks carry `embedding`. Dated filter: effective_from <= txn_date and (no effective_to or txn_date <= effective_to)."""
    q = embeddings.embed(query)
    live = [c for c in chunks if c["effective_from"] <= txn_date and (c["effective_to"] is None or txn_date <= c["effective_to"])]
    return sorted(((embeddings.cosine(q, c["embedding"]), c) for c in live), key=lambda x: -x[0])[:TOP_K]


class Answer(BaseModel):
    answer_en: str
    answer_hi: str
    cited_sections: list[str]


PROMPT = """Explain this GST notice/question to a small shop owner in simple words. Use ONLY the sources below.
If the sources do not cover it, say so. Cite sections like [s.16]. Keep it under 120 words; give a Hinglish version too.

Notice/question:
{q}

Sources:
{src}"""


def explain(chunks: list[dict], text: str, txn_date: date) -> dict:
    hits = retrieve(chunks, text, txn_date)
    if not hits or hits[0][0] < MIN_SCORE:
        return {"answer": FALLBACK, "citations": [], "fallback": True, "top_score": hits[0][0] if hits else 0}
    used = [c for s, c in hits if s >= max(MIN_SCORE, 0.6 * hits[0][0])]
    cites = [{"source": c["source"], "section": c["section"], "effective_from": c["effective_from"].isoformat(),
              "effective_to": c["effective_to"] and c["effective_to"].isoformat(), "score": round(s, 3)}
             for s, c in hits if c in used]
    src = "\n\n".join(f"[{c['section']}] ({c['source']}, in force {c['effective_from']}" +
                      (f" to {c['effective_to']}" if c["effective_to"] else "") + f"): {c['text']}" for c in used)
    try:
        a = llm.structured("notice", Answer, PROMPT.format(q=text, src=src), fast=True,
                           key_text=f"{text}|{txn_date}|{[c['section'] for c in used]}")
        answer = f"{a.answer_en}\n\nHinglish: {a.answer_hi}"
    except cache.OfflineMiss:  # extractive answer: still only from the retrieved chunks
        answer = "From the rules that applied on {}:\n".format(txn_date.strftime("%d %b %Y")) + "\n".join(
            f"• [{c['section']}] {c['text'].split('. ')[0]}. {c['text'].split('. ')[1] if '. ' in c['text'] else ''}"
            for c in used) + "\n\nHinglish: Upar diye gaye niyam is notice par lagte hain; reply se pehle CA se confirm karein."
    return {"answer": answer, "citations": cites, "fallback": False, "top_score": round(hits[0][0], 3)}
