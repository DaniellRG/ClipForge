"""Model listing: only chat models, which ones are free, and a sensible default."""
import io
import json
import urllib.error

import pytest

from app import assistant

KEY = "sk-test-1234567890abcdef"


class FakeHTTP:
    def __init__(self, payload=None, error=None):
        self.payload, self.error = payload, error

    def __call__(self, req, timeout=None):
        if self.error:
            raise self.error
        return io.BytesIO(json.dumps(self.payload).encode("utf-8"))


@pytest.fixture
def serve(monkeypatch):
    def install(**kw):
        monkeypatch.setattr(assistant, "_urlopen", FakeHTTP(**kw))
    return install


def test_gemini_lists_only_chat_models_and_marks_the_free_tier(serve):
    serve(payload={"data": [{"id": i} for i in (
        "models/antigravity-preview-05-2026", "models/gemini-2.5-flash", "models/gemini-2.5-pro",
        "models/gemini-3.5-flash", "models/gemini-3.5-flash-lite", "models/gemma-3-27b-it",
        "models/text-embedding-004", "models/imagen-4.0-generate", "models/veo-3.0-generate",
        "models/gemini-2.5-flash-preview-tts", "models/gemini-embedding-001")]})
    out = assistant.test_connection("gemini", key=KEY)
    assert out["models"] == ["models/gemini-2.5-flash", "models/gemini-2.5-pro", "models/gemini-3.5-flash",
                             "models/gemini-3.5-flash-lite", "models/gemma-3-27b-it"]
    assert out["free"] == ["models/gemini-2.5-flash", "models/gemini-3.5-flash", "models/gemini-3.5-flash-lite",
                           "models/gemma-3-27b-it"]
    assert out["suggested"] == "models/gemini-3.5-flash"


def test_openrouter_marks_free_models_by_price(serve):
    serve(payload={"data": [
        {"id": "aion-labs/aion-2.0", "pricing": {"prompt": "0.000002", "completion": "0.000004"}},
        {"id": "meta-llama/llama-4-maverick:free", "pricing": {"prompt": "0", "completion": "0"}},
        {"id": "qwen/qwen3-coder", "pricing": {"prompt": "0", "completion": "0"}},
        {"id": "openai/text-embedding-3-small", "pricing": {"prompt": "0", "completion": "0"}}]})
    out = assistant.test_connection("openrouter", key=KEY)
    assert out["models"] == ["aion-labs/aion-2.0", "meta-llama/llama-4-maverick:free", "qwen/qwen3-coder"]
    assert out["free"] == ["meta-llama/llama-4-maverick:free", "qwen/qwen3-coder"]
    assert out["suggested"] in out["free"]


def test_local_models_are_all_free_and_paid_clouds_have_none(serve):
    serve(payload={"data": [{"id": "llama3.2"}, {"id": "qwen3"}]})
    out = assistant.test_connection("ollama")
    assert out["free"] == ["llama3.2", "qwen3"] and out["suggested"] == "llama3.2"
    serve(payload={"data": [{"id": "gpt-5.5"}, {"id": "whisper-1"}, {"id": "dall-e-3"}, {"id": "tts-1"}, {"id": "omni-moderation-latest"}]})
    out = assistant.test_connection("openai", key=KEY)
    assert out == {"ok": True, "models": ["gpt-5.5"], "free": [], "suggested": "gpt-5.5"}


def test_a_400_shows_the_provider_reason_without_the_key(serve):
    body = json.dumps([{"error": {"code": 400, "message": f"Model does not support tools {KEY}", "status": "INVALID_ARGUMENT"}}])
    serve(error=urllib.error.HTTPError("https://x", 400, "bad", {}, io.BytesIO(body.encode())))
    with pytest.raises(assistant.AssistantError) as e:
        assistant.chat("gemini", "models/x", [{"role": "user", "content": "hola"}], key=KEY)
    assert "Model does not support tools" in str(e.value) and KEY not in str(e.value)
    serve(error=urllib.error.HTTPError("https://x", 400, "bad", {}, io.BytesIO(b'{"error":{"message":"bad model"}}')))
    with pytest.raises(assistant.AssistantError) as e:
        assistant.chat("openrouter", "x/y", [{"role": "user", "content": "hola"}], key=KEY)
    assert str(e.value) == "OpenRouter respondió con un error (400): bad model"


def test_openrouter_reports_each_model_context_window(serve):
    serve(payload={"data": [{"id": "a/b", "context_length": 131072}, {"id": "c/d"}]})
    assert assistant.test_connection("openrouter", key=KEY)["context"] == {"a/b": 131072}


def test_health_reports_the_app_version():
    from app import main
    from app.version import __version__
    assert main.app.test_client().get("/api/health").get_json()["version"] == __version__
