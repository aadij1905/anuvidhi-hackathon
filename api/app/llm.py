"""Provider-agnostic LLM wrapper. LLMs only extract, classify and explain; never do tax math here."""
import base64
import time
from typing import TypeVar

from pydantic import BaseModel

from app import cache, config
from app.obs import event

T = TypeVar("T", bound=BaseModel)


def _anthropic(schema, prompt, media, media_type, model):
    import anthropic

    content = []
    if media:
        kind = "document" if media_type == "application/pdf" else "image"
        content.append({"type": kind, "source": {"type": "base64", "media_type": media_type,
                                                 "data": base64.b64encode(media).decode()}})
    content.append({"type": "text", "text": prompt})
    resp = anthropic.Anthropic().messages.parse(
        model=model, max_tokens=8000, messages=[{"role": "user", "content": content}], output_format=schema)
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        raise RuntimeError(f"LLM returned no structured output (stop_reason={resp.stop_reason})")
    return resp.parsed_output, resp.usage.input_tokens, resp.usage.output_tokens


def _gemini(schema, prompt, media, media_type, model):
    from google import genai
    from google.genai import types

    parts = [types.Part.from_bytes(data=media, mime_type=media_type)] if media else []
    resp = genai.Client().models.generate_content(
        model=model, contents=[*parts, prompt],
        config={"response_mime_type": "application/json", "response_schema": schema})
    u = resp.usage_metadata
    return resp.parsed, u.prompt_token_count, u.candidates_token_count


def structured(task: str, schema: type[T], prompt: str, media: bytes | None = None,
               media_type: str | None = None, fast: bool = False, key_text: str | None = None) -> T:
    """Strict JSON output validated by Pydantic. Cached by (task, media hash, key_text): key on the *input*
    (bill bytes, transcript, message), not the instruction prompt, so recordings survive prompt edits."""
    model = config.GEMINI_MODEL if config.LLM_PROVIDER == "gemini" else (config.LLM_FAST_MODEL if fast else config.LLM_MODEL)

    def call():
        t0 = time.time()
        fn = _gemini if config.LLM_PROVIDER == "gemini" else _anthropic
        parsed, tin, tout = fn(schema, prompt, media, media_type, model)
        event("llm_call", task=task, model=model, latency_ms=int((time.time() - t0) * 1000),
              input_tokens=tin, output_tokens=tout)
        return parsed.model_dump()

    return schema.model_validate(cache.cached_call(task, call, media=media, text=key_text))
