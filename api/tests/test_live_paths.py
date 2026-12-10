"""The paths used only in a live run (keys, WhatsApp, Lyzr, recording), tested without network."""
import json
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app import asr, cache, config, llm
from app.agents import supplier_chaser
from app.channels import whatsapp
from app.main import app
from tests.conftest import login_and_reset


@pytest.fixture
def tmp_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_PATH", tmp_path / "cache.json")
    monkeypatch.setattr(cache, "_data", None)
    yield
    cache._data = None


def test_recording_replaces_fixtures_but_keeps_recordings(tmp_cache, monkeypatch):
    k = cache.key("t", None, "x")
    cache.put(k, "fixture-value", "t", source="fixture")
    calls = []
    monkeypatch.setattr(config, "DEMO_MODE", "offline")
    assert cache.cached_call("t", lambda: calls.append(1) or "real", text="x") == "fixture-value"
    monkeypatch.setattr(config, "DEMO_MODE", "online")
    assert cache.cached_call("t", lambda: calls.append(1) or "real", text="x") == "real"
    assert cache.entry(k)["source"] == "recorded" and cache.entry(k)["value"] == "real"
    assert cache.cached_call("t", lambda: calls.append(1) or "again", text="x") == "real"  # recording replayed
    assert calls == [1]
    cache.put(k, "fixture-again", "t", source="fixture")  # a fixture never clobbers a recording
    assert cache.get(k) == "real"
    monkeypatch.setattr(config, "DEMO_MODE", "offline")
    with pytest.raises(cache.OfflineMiss):
        cache.cached_call("t", lambda: "never", text="unseen")


def test_dotenv_loader(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("# comment\nANUV_A=1   # trailing comment\nANUV_B='quoted'\nANUV_C=from-file\n\nnot a line\n")
    monkeypatch.delenv("ANUVIDDHI_NO_DOTENV")
    monkeypatch.setenv("ANUV_C", "from-shell")
    for k in ("ANUV_A", "ANUV_B"):
        monkeypatch.delenv(k, raising=False)
    config._load_dotenv(env)
    import os

    assert os.environ["ANUV_A"] == "1" and os.environ["ANUV_B"] == "quoted" and os.environ["ANUV_C"] == "from-shell"
    for k in ("ANUV_A", "ANUV_B"):
        monkeypatch.delenv(k)


class Mini(BaseModel):
    intent: str


class FakeResp:
    def __init__(self, data, status=200):
        self._d, self.status_code, self.text = data, status, json.dumps(data)

    def json(self):
        return self._d

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def test_lyzr_text_provider_parses_and_retries(tmp_cache, monkeypatch):
    sent = []
    replies = iter([FakeResp({"response": "Sure! here you go"}),
                    FakeResp({"response": "```json\n{\"intent\": \"QUERY\"}\n```"})])
    monkeypatch.setattr(llm.httpx, "post", lambda url, **kw: sent.append(kw) or next(replies))
    monkeypatch.setattr(config, "DEMO_MODE", "online")
    monkeypatch.setattr(config, "LLM_TEXT_PROVIDER", "lyzr")
    monkeypatch.setattr(config, "LYZR_AGENT_ID", "agent-1")
    out = llm.structured("route", Mini, "classify", key_text="kitna tax")
    assert out.intent == "QUERY" and len(sent) == 2
    body = sent[0]["json"]
    assert body["agent_id"] == "agent-1" and "JSON Schema" in body["message"] and sent[0]["headers"]["x-api-key"] is not None
    assert "invalid" in sent[1]["json"]["message"]
    monkeypatch.setattr(config, "LYZR_AGENTS", {"notice": "agent-notice"})  # per-step agent wins over the default
    replies = iter([FakeResp({"response": "{\"intent\": \"QUERY\"}"})])
    llm.structured("notice", Mini, "explain", key_text="notice q")
    assert sent[-1]["json"]["agent_id"] == "agent-notice"
    with pytest.raises(ValueError):
        llm._lyzr(Mini, "p", b"img", "image/png", "m")  # bills never go to the text-only provider


def test_whatsapp_send_long_body_template_and_errors(monkeypatch):
    posts = []
    monkeypatch.setattr(whatsapp.httpx, "post", lambda url, **kw: posts.append(kw["json"]) or FakeResp({"messages": [{"id": "wamid.1"}]}))
    whatsapp.send("+911", "short", [{"id": "ap:1:FIX", "title": "Fix to 5% please now ok"}])
    assert posts[-1]["interactive"]["action"]["buttons"][0]["reply"]["title"] == "Fix to 5% please now"[:20]
    whatsapp.send("+911", "x" * 1500, [{"id": "a", "title": "A"}])
    assert posts[-2]["type"] == "text" and len(posts[-2]["text"]["body"]) == 1500 and posts[-1]["type"] == "interactive"
    whatsapp.send_template("+912", "supplier_gst_reminder", ["Ludhiana Paint House", "Gupta", "LPH/1187", "₹3,960"])
    t = posts[-1]["template"]
    assert posts[-1]["to"] == "912" and t["name"] == "supplier_gst_reminder" and len(t["components"][0]["parameters"]) == 4
    monkeypatch.setattr(whatsapp.httpx, "post", lambda url, **kw: FakeResp({"error": {"code": 131047}}, 400))
    with pytest.raises(RuntimeError, match="131047"):
        whatsapp.send("+911", "hi")


def test_whatsapp_normalize_media_and_buttons():
    a = whatsapp.normalize({"from": "919876500001", "id": "w1", "type": "audio", "audio": {"id": "m1", "mime_type": "audio/ogg"}})
    assert a["from"] == "+919876500001" and a["media_id"] == "m1" and a["filename"] == "audio.ogg"
    b = whatsapp.normalize({"from": "91", "id": "w2", "type": "interactive",
                            "interactive": {"type": "button_reply", "button_reply": {"id": "ap:3:FIX", "title": "Fix"}}})
    assert b["type"] == "button" and b["button_id"] == "ap:3:FIX"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_voice_note_converted_to_wav(tmp_path):
    ogg = tmp_path / "note.ogg"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(config.SEED_DIR / "voice" / "sharma_cement.wav"),
                    "-c:a", "libopus", str(ogg)], check=True)
    data, name = asr.to_wav(ogg.read_bytes(), "note.ogg")
    assert data[:4] == b"RIFF" and name == "note.wav"
    assert asr.to_wav(b"RIFF....", "x.wav") == (b"RIFF....", "x.wav")


def test_nudges_go_to_test_phone(monkeypatch):
    res = [{"category": "MISSING_IN_2B", "itc_at_risk": 10.0,
            "detail": {"party": "P", "invoice_no": "1", "invoice_date": "2026-10-01", "books_taxable": 100, "books_tax": 10}}]
    assert supplier_chaser.drafts(res, {"P": {"phone": "+91000"}}, "Gupta")[0]["phone"] == "+91000"
    monkeypatch.setattr(config, "NUDGE_TEST_PHONE", "+91999")
    assert supplier_chaser.drafts(res, {"P": {"phone": "+91000"}}, "Gupta")[0]["phone"] == "+91999"


def test_stranger_on_whatsapp_gets_ack_not_owner_flow():
    with TestClient(app) as c:
        login_and_reset(c)
        msg = {"from": "919000000009", "id": "wamid.stranger", "type": "text", "text": {"body": "Sharma ji ko cement bheja"}}
        c.post("/webhooks/whatsapp", json={"entry": [{"changes": [{"value": {"messages": [msg]}}]}]})
        from app.db.models import Approval, MessageLog
        from app.db.session import SessionLocal

        with SessionLocal() as s:
            out = [r for r in s.query(MessageLog).all() if r.direction == "OUT"]
            assert len(out) == 1 and out[0].to_phone == "+919000000009" and out[0].meta["kind"] == "stranger_ack"
            assert s.query(Approval).count() == 0
        s = c.get("/setup/status").json()
        assert s["ready"]["offline_demo"] and "whatsapp" in s and "sk-" not in json.dumps(s)
