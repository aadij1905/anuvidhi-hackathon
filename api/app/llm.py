"""Provider-agnostic LLM wrapper. LLMs only extract, classify and explain; never do tax math here."""
import base64
import json
import time
import uuid
from typing import TypeVar

import httpx
from pydantic import BaseModel

from app import cache, config
from app.obs import event

T = TypeVar("T", bound=BaseModel)


def json_instructions(prompt: str, schema) -> str:
    return (f"{prompt}\n\nReply with ONLY one JSON object, no prose and no code fences, valid against this JSON Schema:\n"
            f"{json.dumps(schema.model_json_schema())}")


def _anthropic(schema, prompt, media, media_type, model):
    """Claude with the JSON schema in the prompt, validated by Pydantic (one retry with the error).
    Not API structured output: the invoice schema (22 fields + nested confidences) hit "Schema is too complex"
    after ~90 s of grammar compilation. Every value is re-checked by the deterministic rules anyway."""
    import anthropic

    content = []
    if media:
        kind = "document" if media_type == "application/pdf" else "image"
        content.append({"type": kind, "source": {"type": "base64", "media_type": media_type,
                                                 "data": base64.b64encode(media).decode()}})
    messages = [{"role": "user", "content": [*content, {"type": "text", "text": json_instructions(prompt, schema)}]}]
    client, tin, tout = anthropic.Anthropic(timeout=90, max_retries=1), 0, 0
    for _ in range(2):
        resp = client.messages.create(model=model, max_tokens=8000, messages=messages,
                                      output_config={"effort": config.LLM_EFFORT})
        tin, tout = tin + resp.usage.input_tokens, tout + resp.usage.output_tokens
        if resp.stop_reason == "refusal":
            raise RuntimeError("Claude declined this request")
        text = "".join(b.text for b in resp.content if b.type == "text")
        try:
            return schema.model_validate_json(_json_object(text)), tin, tout
        except ValueError as e:  # pydantic.ValidationError is a ValueError
            err = str(e)[:500]
            messages += [{"role": "assistant", "content": text or "(empty)"},
                         {"role": "user", "content": f"That was not valid against the schema: {err}. "
                                                     "Reply again with only the corrected JSON object."}]
    raise RuntimeError(f"Claude reply did not match schema after retry: {err[:300]}")


def _gemini(schema, prompt, media, media_type, model):
    from google import genai
    from google.genai import types

    parts = [types.Part.from_bytes(data=media, mime_type=media_type)] if media else []
    resp = genai.Client().models.generate_content(
        model=model, contents=[*parts, prompt],
        config={"response_mime_type": "application/json", "response_schema": schema})
    u = resp.usage_metadata
    return resp.parsed, u.prompt_token_count, u.candidates_token_count


def _json_object(text: str) -> str:
    """Take the outermost {...} (models sometimes wrap JSON in prose or fences)."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in reply")
    return text[start:end + 1]


def _lyzr(schema, prompt, media, media_type, model):
    """Lyzr Agent API: text in, text out. The JSON schema goes in the message and Pydantic validates the reply
    (one retry with the validation error). The model itself is chosen on the agent in Lyzr Studio."""
    if media:
        raise ValueError("Lyzr agent API is text-only here; bill photos/PDFs use LLM_PROVIDER")
    msg = json_instructions(prompt, schema)
    err = None
    for _ in range(2):
        r = httpx.post(config.LYZR_URL, timeout=90, headers={"x-api-key": config.LYZR_API_KEY},
                       json={"user_id": config.LYZR_USER_ID, "agent_id": model.removeprefix("lyzr:"),
                             "session_id": f"anuviddhi-{uuid.uuid4().hex}",
                             "message": msg if err is None else f"{msg}\n\nYour last reply was invalid: {err}"})
        r.raise_for_status()
        try:
            return schema.model_validate_json(_json_object(r.json()["response"])), None, None
        except ValueError as e:  # pydantic.ValidationError is a ValueError
            err = str(e)[:500]
    raise RuntimeError(f"Lyzr reply did not match schema: {err}")


PROVIDERS = {"anthropic": _anthropic, "gemini": _gemini, "lyzr": _lyzr}


def structured(task: str, schema: type[T], prompt: str, media: bytes | None = None,
               media_type: str | None = None, fast: bool = False, key_text: str | None = None) -> T:
    """Strict JSON output validated by Pydantic. Cached by (task, media hash, key_text): key on the *input*
    (bill bytes, transcript, message), not the instruction prompt, so recordings survive prompt edits.
    Bills (media) go to LLM_PROVIDER, which must do vision; text-only steps go to LLM_TEXT_PROVIDER."""
    provider = config.LLM_PROVIDER if media else config.LLM_TEXT_PROVIDER
    model = {"gemini": config.GEMINI_MODEL, "lyzr": f"lyzr:{config.LYZR_AGENTS.get(task, config.LYZR_AGENT_ID)}"}.get(
        provider, config.LLM_FAST_MODEL if fast else config.LLM_MODEL)

    def call():
        t0 = time.time()
        parsed, tin, tout = PROVIDERS[provider](schema, prompt, media, media_type, model)
        event("llm_call", task=task, provider=provider, model=model, latency_ms=int((time.time() - t0) * 1000),
              input_tokens=tin, output_tokens=tout)
        return parsed.model_dump()

    return schema.model_validate(cache.cached_call(task, call, media=media, text=key_text))
