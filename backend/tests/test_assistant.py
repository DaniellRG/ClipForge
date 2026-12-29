"""Provider layer of the AI assistant, exercised with fake providers only (no network)."""
import io
import json
import urllib.error
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from app import assistant

KEY = "sk-test-SECRET-0123456789"
FRAME = b"\xff\xd8fake-jpeg"


class FakeHTTP:
    """Stands in for urllib.request.urlopen and records each request."""

    def __init__(self, payload=None, error=None):
        self.payload = payload if payload is not None else {}
        self.error = error
        self.requests = []

    def __call__(self, req, timeout=None):
        body = req.data.decode("utf-8") if req.data else None
        self.requests.append({
            "url": req.full_url,
            "method": req.get_method(),
            "headers": {k.lower(): v for k, v in req.header_items()},
            "body": json.loads(body) if body else None,
        })
        if self.error:
            raise self.error
        return io.BytesIO(json.dumps(self.payload).encode("utf-8"))


def http_error(code, body=b"{}"):
    return urllib.error.HTTPError("https://x", code, "err", {}, io.BytesIO(body))


def chat_payload(text="Hola", prompt=120, completion=30, finish="stop"):
    return {
        "choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": finish}],
        "usage": {"prompt_tokens": prompt, "completion_tokens": completion},
    }


@pytest.fixture
def fake_http(monkeypatch):
    def install(**kw):
        fake = FakeHTTP(**kw)
        monkeypatch.setattr(assistant, "_urlopen", fake)
        return fake
    return install


class FakeClaude:
    def __init__(self, response=None, error=None, models=("claude-opus-5-6",)):
        self.response = response
        self.error = error
        self.calls = []
        self.init = None
        outer = self

        class _Messages:
            def create(self, **kw):
                outer.calls.append(kw)
                if outer.error:
                    raise outer.error
                return outer.response

        class _Models:
            def list(self, **kw):
                if outer.error:
                    raise outer.error
                return SimpleNamespace(data=[SimpleNamespace(id=m) for m in models])

        self.beta = SimpleNamespace(messages=_Messages())
        self.models = _Models()


def claude_reply(text="Tres ideas", model="claude-opus-5-6", stop="end_turn", inp=1000, out=500):
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        model=model, stop_reason=stop,
        usage=SimpleNamespace(input_tokens=inp, output_tokens=out),
    )


@pytest.fixture
def fake_claude(monkeypatch):
    def install(**kw):
        fake = FakeClaude(**kw)

        def factory(key):
            fake.init = key
            return fake
        monkeypatch.setattr(assistant, "_claude_client", factory)
        return fake
    return install


def status_error(cls, code):
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls("boom " + KEY, response=httpx2.Response(code, request=req), body=None)


MSGS = [{"role": "user", "content": "Dame títulos"}]


# --- Chat Completions providers -------------------------------------------------

def test_openai_request_shape_with_system_and_frames(fake_http):
    fake = fake_http(payload=chat_payload("Título 1"))
    out = assistant.chat("openai", "gpt-x", MSGS, system="Sos un editor", frames=[FRAME], key=KEY)
    req = fake.requests[0]
    assert req["url"] == "https://api.openai.com/v1/chat/completions"
    assert req["method"] == "POST"
    assert req["headers"]["authorization"] == "Bearer " + KEY
    body = req["body"]
    assert body["model"] == "gpt-x"
    assert body["messages"][0] == {"role": "system", "content": "Sos un editor"}
    last = body["messages"][-1]
    assert last["role"] == "user"
    assert last["content"][0] == {"type": "text", "text": "Dame títulos"}
    assert last["content"][1]["type"] == "image_url"
    assert last["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert out["reply"] == "Título 1"
    assert out["usage"] == {"input": 120, "output": 30}
    assert out["cost"] is None and out["free"] is False


def test_each_cloud_provider_uses_its_documented_endpoint(fake_http):
    for provider, url in [
        ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"),
        ("openrouter", "https://openrouter.ai/api/v1/chat/completions"),
    ]:
        fake = fake_http(payload=chat_payload())
        assistant.chat(provider, "m", MSGS, key=KEY)
        assert fake.requests[0]["url"] == url
        assert "http-referer" not in fake.requests[0]["headers"]


def test_cloud_providers_ignore_a_custom_base_url(fake_http):
    # The key must never be sent to a host the user typed by mistake.
    fake = fake_http(payload=chat_payload())
    assistant.chat("openai", "m", MSGS, key=KEY, base_url="http://evil.example/v1")
    assert fake.requests[0]["url"].startswith("https://api.openai.com/")


def test_local_providers_need_no_key_and_are_free(fake_http):
    fake = fake_http(payload=chat_payload())
    out = assistant.chat("ollama", "llama3", MSGS)
    req = fake.requests[0]
    assert req["url"] == "http://localhost:11434/v1/chat/completions"
    assert "authorization" not in req["headers"]
    assert out["free"] is True and out["cost"] == 0
    fake = fake_http(payload=chat_payload())
    assistant.chat("lmstudio", "qwen", MSGS, base_url="http://127.0.0.1:4321/v1/")
    assert fake.requests[0]["url"] == "http://127.0.0.1:4321/v1/chat/completions"


def test_cloud_provider_without_key_is_rejected_before_any_request(fake_http):
    fake = fake_http(payload=chat_payload())
    with pytest.raises(assistant.AssistantError) as e:
        assistant.chat("openai", "m", MSGS, key=None)
    assert "clave" in str(e.value)
    assert fake.requests == []


@pytest.mark.parametrize("code,needle", [
    (401, "clave no es válida"),
    (402, "saldo"),
    (403, "permiso"),
    (404, "modelo"),
    (429, "límite"),
    (503, "saturado"),
])
def test_http_errors_become_clear_messages_without_the_key(fake_http, code, needle):
    fake_http(error=http_error(code, json.dumps({"error": {"message": "bad " + KEY}}).encode()))
    with pytest.raises(assistant.AssistantError) as e:
        assistant.chat("openrouter", "m", MSGS, key=KEY)
    assert needle in str(e.value)
    assert KEY not in str(e.value)
    assert e.value.status == code


def test_no_connection_message_differs_for_local_and_cloud(fake_http):
    fake_http(error=urllib.error.URLError("refused"))
    with pytest.raises(assistant.AssistantError) as e:
        assistant.chat("ollama", "m", MSGS)
    assert "Ollama" in str(e.value) and "abierto" in str(e.value)
    fake_http(error=urllib.error.URLError("refused"))
    with pytest.raises(assistant.AssistantError) as e:
        assistant.chat("gemini", "m", MSGS, key=KEY)
    assert "internet" in str(e.value)


def test_content_filter_is_reported_as_a_refusal(fake_http):
    fake_http(payload=chat_payload("", finish="content_filter"))
    with pytest.raises(assistant.AssistantError) as e:
        assistant.chat("openai", "m", MSGS, key=KEY)
    assert "no responder" in str(e.value)


def test_unknown_provider_and_bad_messages_are_rejected():
    with pytest.raises(assistant.AssistantError):
        assistant.chat("nope", "m", MSGS)
    with pytest.raises(assistant.AssistantError):
        assistant.chat("ollama", "m", [])
    with pytest.raises(assistant.AssistantError):
        assistant.chat("ollama", "m", [{"role": "hacker", "content": "x"}])
    with pytest.raises(assistant.AssistantError):
        assistant.chat("ollama", "", MSGS)


def test_test_connection_lists_models(fake_http):
    fake = fake_http(payload={"data": [{"id": "b-model"}, {"id": "a-model"}]})
    out = assistant.test_connection("lmstudio")
    assert fake.requests[0]["url"] == "http://localhost:1234/v1/models"
    assert fake.requests[0]["method"] == "GET"
    assert out == {"ok": True, "models": ["a-model", "b-model"], "free": ["a-model", "b-model"], "suggested": "a-model"}


def test_local_base_url_must_be_http():
    with pytest.raises(assistant.AssistantError):
        assistant.chat("ollama", "m", MSGS, base_url="file:///etc/passwd")


def test_is_private_target():
    assert assistant.is_private("ollama", None)
    assert assistant.is_private("lmstudio", "http://127.0.0.1:1234/v1")
    assert not assistant.is_private("ollama", "http://192.168.1.20:11434/v1")
    assert not assistant.is_private("claude", None)
    assert not assistant.is_private("openai", None)


# --- Claude (official SDK) --------------------------------------------------------

def test_claude_request_uses_fallbacks_effort_and_image_blocks(fake_claude):
    fake = fake_claude(response=claude_reply())
    out = assistant.chat("claude", "claude-opus-5-6", MSGS, system="Sos un editor", frames=[FRAME], key=KEY)
    assert fake.init == KEY
    kw = fake.calls[0]
    assert kw["model"] == "claude-opus-5-6"
    assert kw["system"] == "Sos un editor"
    assert kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert kw["fallbacks"] == "default"
    assert kw["output_config"] == {"effort": "medium"}
    assert "thinking" not in kw
    blocks = kw["messages"][-1]["content"]
    assert blocks[0] == {"type": "text", "text": "Dame títulos"}
    assert blocks[1]["type"] == "image"
    assert blocks[1]["source"]["media_type"] == "image/jpeg"
    assert out["reply"] == "Tres ideas"
    assert out["usage"] == {"input": 1000, "output": 500}
    # Opus 5.6: $4 in / $20 out per million tokens.
    assert out["cost"] == pytest.approx(1000 * 4 / 1e6 + 500 * 20 / 1e6)


def test_claude_haiku_gets_no_server_fallback(fake_claude):
    fake = fake_claude(response=claude_reply(model="claude-haiku-5-5"))
    out = assistant.chat("claude", "claude-haiku-5-5", MSGS, key=KEY)
    assert "fallbacks" not in fake.calls[0] and "betas" not in fake.calls[0]
    assert out["cost"] == pytest.approx(1000 * 0.10 / 1e6 + 500 * 0.50 / 1e6)


def test_claude_cost_follows_the_model_that_answered(fake_claude):
    fake_claude(response=claude_reply(model="claude-unknown-9"))
    out = assistant.chat("claude", "claude-opus-5-6", MSGS, key=KEY)
    assert out["cost"] is None


def test_claude_refusal(fake_claude):
    fake_claude(response=claude_reply(text="", stop="refusal"))
    with pytest.raises(assistant.AssistantError) as e:
        assistant.chat("claude", "claude-opus-5-6", MSGS, key=KEY)
    assert "no responder" in str(e.value)


@pytest.mark.parametrize("cls,code,needle", [
    (anthropic.AuthenticationError, 401, "clave no es válida"),
    (anthropic.APIStatusError, 402, "saldo"),
    (anthropic.RateLimitError, 429, "límite"),
    (anthropic.APIStatusError, 529, "saturado"),
])
def test_claude_errors_without_the_key(fake_claude, cls, code, needle):
    fake_claude(error=status_error(cls, code))
    with pytest.raises(assistant.AssistantError) as e:
        assistant.chat("claude", "claude-opus-5-6", MSGS, key=KEY)
    assert needle in str(e.value)
    assert KEY not in str(e.value)


def test_claude_connection_error(fake_claude):
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    fake_claude(error=anthropic.APIConnectionError(request=req))
    with pytest.raises(assistant.AssistantError) as e:
        assistant.chat("claude", "claude-opus-5-6", MSGS, key=KEY)
    assert "internet" in str(e.value)


def test_claude_test_connection(fake_claude):
    fake_claude(models=("claude-sonnet-5-6", "claude-opus-5-6"))
    assert assistant.test_connection("claude", key=KEY) == {
        "ok": True, "models": ["claude-opus-5-6", "claude-sonnet-5-6"], "free": [], "suggested": "claude-opus-5-6"}


def test_provider_catalog_has_no_secrets():
    cat = assistant.catalog()
    assert [p["id"] for p in cat] == ["claude", "openai", "gemini", "openrouter", "ollama", "lmstudio"]
    local = {p["id"] for p in cat if p["local"]}
    assert local == {"ollama", "lmstudio"}
    assert next(p for p in cat if p["id"] == "claude")["model"] == "claude-opus-5-6"


def _bad_request(message):
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    body = {"type": "error", "error": {"type": "invalid_request_error", "message": message}}
    return anthropic.BadRequestError(message, response=httpx2.Response(400, request=req), body=body)


def test_claude_without_credit_says_where_to_load_it(fake_claude):
    fake_claude(error=_bad_request("Your credit balance is too low to access the Anthropic API. Please go to Plans & Billing."))
    with pytest.raises(assistant.AssistantError) as e:
        assistant.chat("claude", "claude-opus-5-6", MSGS, key=KEY)
    assert "crédito" in str(e.value) and "platform.claude.com" in str(e.value)


def test_claude_400_shows_its_reason_without_the_key(fake_claude):
    fake_claude(error=_bad_request(f"messages: text content blocks must be non-empty {KEY}"))
    with pytest.raises(assistant.AssistantError) as e:
        assistant.chat("claude", "claude-opus-5-6", MSGS, key=KEY)
    assert "non-empty" in str(e.value) and KEY not in str(e.value) and "(400)" in str(e.value)


@pytest.mark.parametrize("raw,shown", [
    ("<thought>The user said hola.\nPlan: greet.</thought>¡Hola! ¿En qué te ayudo?", "¡Hola! ¿En qué te ayudo?"),
    ("<thought>The user said hola.\nPlan: greet.<thought>¡Hola!", "¡Hola!"),
    ("<think>\nhmm\n</think>\n\nTodo bien.", "Todo bien."),
    ("Sin pensamientos <b>acá</b>.", "Sin pensamientos <b>acá</b>."),
])
def test_model_thoughts_are_not_shown(fake_http, raw, shown):
    fake_http(payload={"choices": [{"message": {"content": raw}, "finish_reason": "stop"}], "usage": {}})
    assert assistant.chat("gemini", "models/gemini-2.5-flash", MSGS, key=KEY)["reply"] == shown
