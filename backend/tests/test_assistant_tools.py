"""Tool calling of the AI assistant (stage C), with fake providers only (no network)."""
import io
import json
import urllib.error
from types import SimpleNamespace

import pytest

from app import assistant, assistant_session, main, secret_store

KEY = "sk-test-SECRET-0123456789"
TOOLS = [{"name": "split_clip", "description": "Corta un clip.",
          "parameters": {"type": "object", "properties": {"clip_id": {"type": "string"}, "at": {"type": "number"}},
                         "required": ["clip_id", "at"]}}]
LOOP = [
    {"role": "user", "content": "Cortá el clip en el segundo 3"},
    {"role": "assistant", "content": "Lo corto.", "tool_calls": [{"id": "call_1", "name": "split_clip", "args": {"clip_id": "a", "at": 3}}]},
    {"role": "tool", "tool_call_id": "call_1", "name": "split_clip", "content": '{"ok": true, "summary": "Corté el clip"}'},
]


class FakeHTTP:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.bodies = []

    def __call__(self, req, timeout=None):
        self.bodies.append(json.loads(req.data.decode("utf-8")) if req.data else None)
        item = self.payloads.pop(0)
        if isinstance(item, Exception):
            raise item
        return io.BytesIO(json.dumps(item).encode("utf-8"))


def completion(content="Listo", tool_calls=None, finish="stop"):
    msg = {"role": "assistant", "content": content}
    if tool_calls is not None:
        msg["tool_calls"] = tool_calls
    return {"choices": [{"message": msg, "finish_reason": finish}], "usage": {"prompt_tokens": 50, "completion_tokens": 10}}


# --- Chat Completions -----------------------------------------------------------------

def test_openai_sends_tools_and_the_tool_turns(monkeypatch):
    fake = FakeHTTP([completion("Ya corté el clip.")])
    monkeypatch.setattr(assistant, "_urlopen", fake)
    out = assistant.chat("openai", "gpt-x", LOOP, key=KEY, tools=TOOLS)
    body = fake.bodies[0]
    assert body["tools"] == [{"type": "function", "function": TOOLS[0]}]
    assistant_turn, tool_turn = body["messages"][-2], body["messages"][-1]
    assert assistant_turn["tool_calls"] == [{"id": "call_1", "type": "function",
                                             "function": {"name": "split_clip", "arguments": json.dumps({"clip_id": "a", "at": 3})}}]
    assert tool_turn == {"role": "tool", "tool_call_id": "call_1", "content": '{"ok": true, "summary": "Corté el clip"}'}
    assert out["reply"] == "Ya corté el clip." and out["tool_calls"] == []


def test_openai_returns_the_tool_calls_it_asks_for(monkeypatch):
    calls = [{"id": "c9", "type": "function", "function": {"name": "split_clip", "arguments": '{"clip_id": "a", "at": 2.5}'}},
             {"type": "function", "function": {"name": "split_clip", "arguments": "not json"}}]
    monkeypatch.setattr(assistant, "_urlopen", FakeHTTP([completion(None, calls, "tool_calls")]))
    out = assistant.chat("ollama", "qwen", LOOP[:1], tools=TOOLS)
    assert out["reply"] == ""
    assert out["tool_calls"][0] == {"id": "c9", "name": "split_clip", "args": {"clip_id": "a", "at": 2.5}}
    # A call without id gets one; arguments that are not JSON arrive as an empty object flagged as broken.
    second = out["tool_calls"][1]
    assert second["id"] and second["name"] == "split_clip" and second["args"] == {} and second["bad_args"] is True


def test_a_model_without_tool_support_keeps_chatting(monkeypatch):
    refusal = urllib.error.HTTPError("https://x", 400, "bad", {}, io.BytesIO(b'{"error":"model does not support tools"}'))
    fake = FakeHTTP([refusal, completion("Hola, solo puedo charlar.")])
    monkeypatch.setattr(assistant, "_urlopen", fake)
    out = assistant.chat("ollama", "tiny", LOOP[:1], tools=TOOLS)
    assert "tools" in fake.bodies[0] and "tools" not in fake.bodies[1]
    assert out["reply"] == "Hola, solo puedo charlar." and out["tools_unsupported"] is True


def test_no_tools_means_the_same_request_as_before(monkeypatch):
    fake = FakeHTTP([completion()])
    monkeypatch.setattr(assistant, "_urlopen", fake)
    assistant.chat("openai", "gpt-x", LOOP[:1], key=KEY)
    assert "tools" not in fake.bodies[0]


# --- Claude -----------------------------------------------------------------------------

class FakeClaude:
    def __init__(self, response):
        self.response, self.calls = response, []
        outer = self

        class _Messages:
            def create(self, **kw):
                outer.calls.append(kw)
                return outer.response
        self.beta = SimpleNamespace(messages=_Messages())


class Block(SimpleNamespace):
    def model_dump(self, **kw):
        return dict(vars(self))


def test_claude_tool_use_round_trip(monkeypatch):
    resp = SimpleNamespace(
        content=[Block(type="thinking", thinking="", signature="sig"), Block(type="text", text="Corto el clip."),
                 Block(type="tool_use", id="toolu_1", name="split_clip", input={"clip_id": "a", "at": 3})],
        model="claude-opus-5-6", stop_reason="tool_use", usage=SimpleNamespace(input_tokens=100, output_tokens=20))
    fake = FakeClaude(resp)
    monkeypatch.setattr(assistant, "_claude_client", lambda key: fake)
    out = assistant.chat("claude", "claude-opus-5-6", LOOP[:1], key=KEY, tools=TOOLS)
    kw = fake.calls[0]
    assert kw["tools"] == [{"name": "split_clip", "description": "Corta un clip.", "input_schema": TOOLS[0]["parameters"]}]
    assert out["tool_calls"] == [{"id": "toolu_1", "name": "split_clip", "args": {"clip_id": "a", "at": 3}}]
    assert out["reply"] == "Corto el clip."
    # The raw blocks (thinking signature included) come back so the next turn can replay them unchanged.
    assert out["raw"][0] == {"type": "thinking", "thinking": "", "signature": "sig"}

    history = [LOOP[0], {"role": "assistant", "content": "Corto el clip.", "raw": out["raw"], "tool_calls": out["tool_calls"]},
               {"role": "tool", "tool_call_id": "toolu_1", "name": "split_clip", "content": '{"ok": true}'},
               {"role": "tool", "tool_call_id": "toolu_2", "name": "split_clip", "content": '{"ok": false}'}]
    fake.response = SimpleNamespace(content=[Block(type="text", text="Listo")], model="claude-opus-5-6",
                                     stop_reason="end_turn", usage=SimpleNamespace(input_tokens=1, output_tokens=1))
    assistant.chat("claude", "claude-opus-5-6", history, key=KEY, tools=TOOLS)
    msgs = fake.calls[1]["messages"]
    assert msgs[1] == {"role": "assistant", "content": out["raw"]}
    # Consecutive tool results become one user turn of tool_result blocks.
    assert msgs[2] == {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "toolu_1", "content": '{"ok": true}'},
        {"type": "tool_result", "tool_use_id": "toolu_2", "content": '{"ok": false}'}]}
    assert len(msgs) == 3


def test_claude_assistant_turn_without_raw_is_rebuilt_from_tool_calls(monkeypatch):
    fake = FakeClaude(SimpleNamespace(content=[Block(type="text", text="ok")], model="claude-opus-5-6", stop_reason="end_turn",
                                      usage=SimpleNamespace(input_tokens=1, output_tokens=1)))
    monkeypatch.setattr(assistant, "_claude_client", lambda key: fake)
    assistant.chat("claude", "claude-opus-5-6", LOOP, key=KEY, tools=TOOLS)
    assert fake.calls[0]["messages"][1]["content"] == [
        {"type": "text", "text": "Lo corto."},
        {"type": "tool_use", "id": "call_1", "name": "split_clip", "input": {"clip_id": "a", "at": 3}}]


# --- validation -----------------------------------------------------------------------

@pytest.mark.parametrize("bad", [
    [{"role": "tool", "content": "x"}],                                              # tool turn without an id
    [{"role": "user", "content": "x"}, {"role": "assistant", "content": "y", "tool_calls": [{"id": "1", "name": "Bad Name", "args": {}}]}],
    [{"role": "user", "content": "x"}, {"role": "assistant", "content": "y", "tool_calls": "nope"}],
    [{"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}],      # the last turn is the assistant's
    [{"role": "system", "content": "x"}],
])
def test_bad_conversations_are_rejected(bad):
    with pytest.raises(assistant.AssistantError):
        assistant.clean_messages(bad)


@pytest.mark.parametrize("bad", [
    [{"name": "Bad Name", "description": "", "parameters": {"type": "object"}}],
    [{"name": "ok_name", "description": "x", "parameters": "nope"}],
    [{"name": "ok_name", "description": "x" * 2000, "parameters": {"type": "object"}}],
    [{"name": f"t{i}", "description": "", "parameters": {"type": "object"}} for i in range(60)],
])
def test_bad_tool_lists_are_rejected(bad):
    with pytest.raises(assistant.AssistantError):
        assistant.clean_tools(bad)


# --- endpoint -------------------------------------------------------------------------

@pytest.fixture
def client(monkeypatch):
    path = main.assistant_session.config_path()
    if path.exists():
        path.unlink()
    monkeypatch.setattr(secret_store, "get_key", lambda p: None)
    monkeypatch.setattr(secret_store, "has_key", lambda p: False)
    yield main.app.test_client()
    if path.exists():
        path.unlink()


def test_chat_endpoint_passes_tools_and_returns_tool_calls(client, monkeypatch):
    seen = {}

    def fake_chat(pid, model, messages, system=None, frames=None, key=None, base_url=None, tools=None):
        seen.update(messages=messages, tools=tools)
        return {"reply": "", "tool_calls": [{"id": "c1", "name": "split_clip", "args": {"clip_id": "a", "at": 1}}],
                "usage": {"input": 1, "output": 1}, "cost": 0, "free": True, "model": model}
    monkeypatch.setattr(assistant, "chat", fake_chat)
    client.put("/api/assistant/config", json={"provider": "ollama", "model": "qwen"})
    r = client.post("/api/assistant/chat", json={"messages": LOOP, "tools": TOOLS})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["tool_calls"][0]["name"] == "split_clip"
    assert seen["tools"] == TOOLS and seen["messages"][-1]["role"] == "tool"


def test_chat_endpoint_rejects_a_bad_tool_list(client):
    client.put("/api/assistant/config", json={"provider": "ollama", "model": "qwen"})
    r = client.post("/api/assistant/chat", json={"messages": LOOP[:1], "tools": [{"name": "X Y"}]})
    assert r.status_code == 400


def test_the_agent_gets_editing_instructions_only_with_tools(client, monkeypatch):
    systems = []

    def fake_chat(pid, model, messages, system=None, frames=None, key=None, base_url=None, tools=None):
        systems.append(system)
        return {"reply": "ok", "tool_calls": [], "usage": {}, "cost": 0, "free": True, "model": model}
    monkeypatch.setattr(assistant, "chat", fake_chat)
    client.put("/api/assistant/config", json={"provider": "ollama", "model": "qwen"})
    assert client.post("/api/assistant/chat", json={"messages": LOOP[:1], "tools": TOOLS}).status_code == 200
    assert client.post("/api/assistant/chat", json={"messages": LOOP[:1]}).status_code == 200
    assert "get_project" in systems[0]
    assert "solo cuando" in systems[0].lower()
    assert "get_project" not in systems[1]


def test_the_agent_prompt_has_recipes_for_funny_and_serious_edits():
    text = assistant_session.system_prompt("", agent=True).lower()
    for word in ("gracioso", "serio", "read_transcript", "add_clip"):
        assert word in text, word
