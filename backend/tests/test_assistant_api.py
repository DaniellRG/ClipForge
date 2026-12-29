"""Assistant endpoints: config, keys, connection test, chat with clip context, cloud consent."""
import json
import subprocess

import pytest

from app import assistant, assistant_session, db, main, secret_store
from app.ffmpeg_utils import require_tool

KEY = "sk-live-SECRET-abcdef123456"


@pytest.fixture
def client():
    return main.app.test_client()


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    """A clean assistant config and an in-memory key store for every test."""
    path = assistant_session.config_path()
    if path.exists():
        path.unlink()
    keys = {}
    def set_key(p, k):
        secret_store._check(p, k)   # the real validation, only the storage is faked
        keys[p] = k
    monkeypatch.setattr(secret_store, "set_key", set_key)
    monkeypatch.setattr(secret_store, "get_key", lambda p: keys.get(p))
    monkeypatch.setattr(secret_store, "has_key", lambda p: p in keys)
    monkeypatch.setattr(secret_store, "delete_key", lambda p: keys.pop(p, None))
    yield keys
    if path.exists():
        path.unlink()


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake_chat(pid, model, messages, system=None, frames=None, key=None, base_url=None):
        seen.append({"pid": pid, "model": model, "messages": messages, "system": system,
                     "frames": frames or [], "key": key, "base_url": base_url})
        return {"reply": "Idea 1", "usage": {"input": 10, "output": 5}, "cost": 0.0002, "free": False, "model": model}
    monkeypatch.setattr(assistant, "chat", fake_chat)
    return seen


def put_config(client, **cfg):
    r = client.put("/api/assistant/config", json=cfg)
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def no_secret(resp):
    assert KEY not in resp.get_data(as_text=True)


def test_config_defaults_list_providers_without_keys(client):
    r = client.get("/api/assistant/config")
    data = r.get_json()
    assert r.status_code == 200
    assert data["provider"] == "claude" and data["model"] == "claude-opus-5-6"
    assert [p["id"] for p in data["providers"]][:2] == ["claude", "openai"]
    assert all(p["has_key"] is False for p in data["providers"])
    assert data["cloud_ok"] == []


def test_config_saves_provider_model_and_local_url(client):
    put_config(client, provider="ollama", model="llama3", base_url="http://localhost:11434/v1")
    data = client.get("/api/assistant/config").get_json()
    assert (data["provider"], data["model"], data["base_url"]) == ("ollama", "llama3", "http://localhost:11434/v1")
    assert next(p for p in data["providers"] if p["id"] == "ollama")["private"] is True


def test_config_rejects_bad_values(client):
    assert client.put("/api/assistant/config", json={"provider": "x"}).status_code == 400
    assert client.put("/api/assistant/config", json={"provider": "ollama", "base_url": "ftp://a"}).status_code == 400
    assert client.put("/api/assistant/config", json={"provider": "claude", "model": "m" * 300}).status_code == 400


def test_key_is_stored_but_never_returned_or_written_to_the_config(client, fresh):
    r = client.put("/api/assistant/key", json={"provider": "claude", "key": KEY})
    assert r.status_code == 200 and r.get_json() == {"ok": True, "has_key": True}
    no_secret(r)
    assert fresh["claude"] == KEY
    data = client.get("/api/assistant/config")
    no_secret(data)
    assert next(p for p in data.get_json()["providers"] if p["id"] == "claude")["has_key"] is True
    path = assistant_session.config_path()
    if path.exists():
        assert KEY not in path.read_text(encoding="utf-8")
    r = client.delete("/api/assistant/key?provider=claude")
    assert r.status_code == 200 and "claude" not in fresh


def test_key_errors(client, monkeypatch):
    assert client.put("/api/assistant/key", json={"provider": "claude", "key": "a b"}).status_code == 400
    assert client.put("/api/assistant/key", json={"provider": "ollama", "key": KEY}).status_code == 400

    def unavailable(p, k):
        raise secret_store.StoreUnavailable(
            "Para guardar la clave de forma segura instalá secret-tool (paquete libsecret-tools) y volvé a intentar.")
    monkeypatch.setattr(secret_store, "set_key", unavailable)
    r = client.put("/api/assistant/key", json={"provider": "claude", "key": KEY})
    assert r.status_code == 503 and "secret-tool" in r.get_json()["error"]
    no_secret(r)


def test_connection_test_uses_the_stored_key(client, fresh, monkeypatch):
    fresh["openai"] = KEY
    seen = {}

    def fake_test(pid, key=None, base_url=None):
        seen.update(pid=pid, key=key)
        return {"ok": True, "models": ["m1"]}
    monkeypatch.setattr(assistant, "test_connection", fake_test)
    r = client.post("/api/assistant/test", json={"provider": "openai"})
    assert r.get_json() == {"ok": True, "models": ["m1"]}
    assert seen == {"pid": "openai", "key": KEY}
    no_secret(r)


def test_provider_errors_reach_the_user_without_the_key(client, fresh, monkeypatch):
    fresh["openai"] = KEY

    def boom(*a, **k):
        raise assistant.AssistantError("La clave no es válida o fue revocada.", status=401)
    monkeypatch.setattr(assistant, "test_connection", boom)
    r = client.post("/api/assistant/test", json={"provider": "openai"})
    assert r.status_code == 502 and "no es válida" in r.get_json()["error"]
    no_secret(r)


def test_cloud_chat_needs_consent_first(client, fresh, calls):
    fresh["claude"] = KEY
    msgs = [{"role": "user", "content": "Ideas de títulos"}]
    r = client.post("/api/assistant/chat", json={"messages": msgs})
    assert r.status_code == 409 and r.get_json()["consent_required"] is True
    assert "Claude" in r.get_json()["error"]
    assert calls == []
    assert client.post("/api/assistant/consent", json={"provider": "claude"}).status_code == 200
    assert client.get("/api/assistant/config").get_json()["cloud_ok"] == ["claude"]
    r = client.post("/api/assistant/chat", json={"messages": msgs})
    assert r.status_code == 200
    data = r.get_json()
    assert data["reply"] == "Idea 1" and data["cost"] == 0.0002 and data["private"] is False
    assert calls[0]["key"] == KEY and calls[0]["pid"] == "claude"
    no_secret(r)


def test_consent_is_per_provider(client, fresh, calls):
    fresh["claude"], fresh["openai"] = KEY, KEY
    client.post("/api/assistant/consent", json={"provider": "claude"})
    put_config(client, provider="openai", model="gpt-x")
    r = client.post("/api/assistant/chat", json={"messages": [{"role": "user", "content": "hola"}]})
    assert r.status_code == 409


def test_private_local_chat_needs_no_consent_and_no_key(client, calls):
    put_config(client, provider="ollama", model="llama3")
    r = client.post("/api/assistant/chat", json={"messages": [{"role": "user", "content": "hola"}]})
    assert r.status_code == 200 and r.get_json()["private"] is True
    assert calls[0]["key"] is None


@pytest.mark.parametrize("provider", ["ollama", "lmstudio"])
def test_local_provider_on_another_machine_needs_consent(client, calls, provider):
    put_config(client, provider=provider, model="llama3", base_url="http://192.168.0.9:11434/v1")
    body = {"messages": [{"role": "user", "content": "hola"}]}
    r = client.post("/api/assistant/chat", json=body)
    assert r.status_code == 409 and calls == []
    assert client.post("/api/assistant/consent", json={"provider": provider}).status_code == 200
    r = client.post("/api/assistant/chat", json=body)
    assert r.status_code == 200 and r.get_json()["private"] is False
    assert len(calls) == 1 and calls[0]["key"] is None


def test_cloud_still_needs_a_key_after_consent(client, calls):
    client.post("/api/assistant/consent", json={"provider": "claude"})
    r = client.post("/api/assistant/chat", json={"messages": [{"role": "user", "content": "hola"}]})
    assert r.status_code == 400 and "Falta la clave" in r.get_json()["error"] and not calls


@pytest.mark.parametrize("destination", [
    ["lmstudio", "http://localhost:1234/v1"],
    ["ollama", "http://192.168.0.9:11434/v1"],
])
def test_chat_rejects_history_for_a_different_destination(client, calls, destination):
    put_config(client, provider="ollama", model="llama3")
    body = {"messages": [{"role": "user", "content": "hola"}], "destination": destination}
    r = client.post("/api/assistant/chat", json=body)
    assert r.status_code == 409 and not r.get_json().get("consent_required") and not calls
    body["destination"] = ["ollama", "http://localhost:11434/v1"]
    assert client.post("/api/assistant/chat", json=body).status_code == 200
    assert len(calls) == 1


def test_chat_rejects_bad_messages(client, calls):
    put_config(client, provider="ollama", model="llama3")
    for body in ({}, {"messages": []}, {"messages": "x"}, {"messages": [{"role": "user", "content": "x" * 9000}]},
                 {"messages": [{"role": "user", "content": "x"}] * 41}):
        assert client.post("/api/assistant/chat", json=body).status_code == 400, body
    assert calls == []


@pytest.fixture
def video(tmp_path):
    p = tmp_path / "clip.mp4"
    subprocess.run([require_tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=6",
                    "-pix_fmt", "yuv420p", str(p)], check=True)
    return p


def test_chat_sends_the_clip_transcript_and_frames(client, calls, video):
    aid = db.ex("INSERT INTO assets(name,kind,path,duration_ms,width,height,has_audio,transcribed) "
                "VALUES('partida.mp4','video',?,6000,640,360,1,1)", (str(video),))
    db.ex("INSERT INTO segments(asset_id,start_ms,end_ms,text) VALUES(?,?,?,?)", (aid, 0, 1500, "Arranca la partida"))
    db.ex("INSERT INTO segments(asset_id,start_ms,end_ms,text) VALUES(?,?,?,?)", (aid, 2000, 3500, "Qué jugada increíble"))
    db.ex("INSERT INTO segments(asset_id,start_ms,end_ms,text) VALUES(?,?,?,?)", (aid, 5000, 5900, "Fuera del tramo"))
    put_config(client, provider="ollama", model="llava")
    body = {"messages": [{"role": "user", "content": "¿Qué corto?"}],
            "clips": [{"asset_id": aid, "start": 1.0, "end": 4.0, "name": "Clip 1"}], "include_frames": True}
    r = client.post("/api/assistant/chat", json=body)
    assert r.status_code == 200, r.get_json()
    system = calls[0]["system"]
    assert "Clip 1" in system and "partida.mp4" in system
    assert "Arranca la partida" in system and "Qué jugada increíble" in system
    assert "Fuera del tramo" not in system
    frames = calls[0]["frames"]
    assert len(frames) == 3 and all(f[:2] == b"\xff\xd8" for f in frames)
    assert r.get_json()["sent"] == {"clips": 1, "frames": 3}


def test_chat_without_frames_and_unknown_clip(client, calls):
    put_config(client, provider="ollama", model="llama3")
    body = {"messages": [{"role": "user", "content": "hola"}], "clips": [{"asset_id": 999999, "start": 0, "end": 1}]}
    r = client.post("/api/assistant/chat", json=body)
    assert r.status_code == 200
    assert calls[0]["frames"] == [] and r.get_json()["sent"] == {"clips": 0, "frames": 0}


def test_config_file_holds_no_key_material(client, fresh):
    client.put("/api/assistant/key", json={"provider": "gemini", "key": KEY})
    put_config(client, provider="gemini", model="g")
    client.post("/api/assistant/consent", json={"provider": "gemini"})
    saved = json.loads(assistant_session.config_path().read_text(encoding="utf-8"))
    assert set(saved) == {"provider", "model", "base_url", "cloud_ok"}
    assert KEY not in json.dumps(saved)
