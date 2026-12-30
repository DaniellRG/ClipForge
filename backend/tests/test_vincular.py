"""Local outbox tests. Every provider boundary is replaced with a deterministic fake."""
import io
import json
import socket
import sys
import time
from http.client import HTTPMessage
from urllib.parse import parse_qs, urlparse

import pytest

from app import config, main, secret_store, vincular as v
from app import social_transport as transport

REAL_START = v.start


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("Tests must never open real network connections.")

    monkeypatch.setattr(socket, "create_connection", deny)


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setattr(v, "ROOT", tmp_path / "outbox")
    monkeypatch.setattr(v, "EXPORTS", tmp_path / "exports")
    monkeypatch.setattr(v, "callback_port", lambda: 8765)
    monkeypatch.setattr(v, "provider_configured", lambda provider: True)
    monkeypatch.setattr(v, "start", lambda: None)
    monkeypatch.setattr(v, "start_callback_server", lambda: True)
    monkeypatch.setattr(v.social_transport, "authorization_url",
                        lambda provider, state, challenge, redirect: f"https://mock.invalid/?state={state}")
    monkeypatch.setattr(v, "one", lambda *args: {"file_path": str(tmp_path / "exports" / "clip.mp4")})
    v.pending.clear()
    (tmp_path / "exports").mkdir()
    (tmp_path / "exports" / "clip.mp4").write_bytes(b"mock video")
    vault = {}
    monkeypatch.setattr(v, "store", lambda key, value: vault.__setitem__(key, value))
    monkeypatch.setattr(v, "lookup", vault.get)
    monkeypatch.setattr(v, "forget", lambda key: vault.pop(key, None))

    def exchange(provider, code, verifier, redirect_uri):
        return [{"id": code, "name": f"{provider.title()} {code}",
                 "token": {"access_token": f"private-{code}", "refresh_token": "refresh-secret"}}]

    monkeypatch.setattr(v, "exchange", exchange)
    client = main.app.test_client()

    def call(action, **args):
        return client.post("/api/vincular/" + action, json=args,
                           headers={"Host": "127.0.0.1:8000"})

    def connect(provider, account):
        pending = call("connect", provider=provider).get_json()
        state = parse_qs(urlparse(pending["url"]).query)["state"][0]
        assert v.finish_authorization(provider, account, state)
        return f"{provider}:{account}"

    return call, connect, vault


POST = {"export": 1, "destinations": ["youtube:yt-1", "facebook:fb-1"],
        "title": "Video", "description": "Test", "privacy": "private", "confirmed": True}


def test_connects_multiple_accounts_without_exposing_tokens(local):
    call, connect, vault = local
    initial = call("state").get_json()
    assert initial["show_hint"] is True
    assert initial["providers"]["youtube"]["mode"] == "live"
    assert initial["providers"]["facebook"]["redirect_uri"] == "http://127.0.0.1:8765/oauth/facebook/callback"
    assert call("hint-seen").status_code == 200
    assert call("state").get_json()["show_hint"] is False
    connect("youtube", "yt-1")
    connect("youtube", "yt-2")
    connect("facebook", "fb-1")

    state = call("state").get_json()
    assert {link["dest"] for link in state["links"]} == {"youtube:yt-1", "youtube:yt-2", "facebook:fb-1"}
    assert "private-yt-1" not in json.dumps(state)
    assert "refresh-secret" not in json.dumps(state)
    assert len(vault) == 3


def test_requires_confirmation_and_prevents_duplicate_destination_posts(local, monkeypatch):
    call, connect, _ = local
    connect("youtube", "yt-1")
    connect("facebook", "fb-1")
    sent = []
    monkeypatch.setattr(v, "upload", lambda dest, *args: sent.append(dest) or "remote-" + dest)

    assert call("publish", **dict(POST, confirmed=False)).status_code == 400
    assert call("publish", **dict(POST, destinations=["youtube:yt-1", "youtube:yt-1"])).status_code == 400
    assert call("publish", **POST).status_code == 200
    assert call("publish", **POST).status_code == 409
    v.tick()
    v.tick()
    state = call("state").get_json()
    assert sorted(sent) == sorted(POST["destinations"])
    assert [job["status"] for job in state["jobs"]] == ["accepted", "accepted"]


def test_independent_status_across_destinations(local, monkeypatch):
    call, connect, _ = local
    connect("youtube", "yt-1")
    connect("facebook", "fb-1")

    def fake_upload(dest, token, path, metadata):
        if dest == "youtube:yt-1":
            raise RuntimeError("secret-provider-detail")
        return "fb-post-42"

    monkeypatch.setattr(v, "upload", fake_upload)
    assert call("publish", **POST).status_code == 200
    v.tick()
    by_dest = {job["dest"]: job for job in call("state").get_json()["jobs"]}
    assert by_dest["youtube:yt-1"]["status"] == "failed"
    assert "secret-provider-detail" not in (by_dest["youtube:yt-1"]["error"] or "")
    assert by_dest["facebook:fb-1"]["status"] == "accepted"
    assert by_dest["facebook:fb-1"]["remote"] == "fb-post-42"


def test_scheduled_posts_keep_timezone_and_disconnect_cancels_only_pending_jobs(local, monkeypatch):
    call, connect, vault = local
    connect("youtube", "yt-1")
    connect("facebook", "fb-1")
    monkeypatch.setattr(v, "upload", lambda *args: pytest.fail("scheduled video was sent early"))

    assert call("publish", **POST, when="2035-03-10T15:00:00Z", timeZone="Invalid/Zone").status_code == 400
    assert call("publish", **POST, when="2020-01-01T00:00:00Z", timeZone="UTC").status_code == 400
    queued = call("publish", **POST, when="2035-03-10T15:00:00Z", timeZone="America/New_York")
    assert queued.status_code == 200
    assert call("disconnect", dest="facebook:fb-1").status_code == 200
    assert "facebook:fb-1" not in vault
    jobs = call("state").get_json()["jobs"]
    assert [job["status"] for job in jobs] == ["queued", "cancelled"]
    assert jobs[0]["time_zone"] == "America/New_York"
    assert "desvinculada" in (jobs[1]["error"] or "").lower()


def test_disconnect_during_inflight_upload_does_not_restore_token(local, monkeypatch):
    call, connect, vault = local
    connect("youtube", "yt-1")

    def fake_upload(dest, token, path, metadata):
        assert call("disconnect", dest=dest).status_code == 200
        token["access_token"] = "refreshed-token-must-not-persist"
        return "yt-remote-1"

    monkeypatch.setattr(v, "upload", fake_upload)
    assert call("publish", **dict(POST, destinations=["youtube:yt-1"])).status_code == 200
    v.tick()
    assert "youtube:yt-1" not in vault
    assert call("state").get_json()["links"] == []


def test_publish_rejects_unconfigured_selected_provider(local, monkeypatch):
    call, connect, _ = local
    connect("youtube", "yt-1")
    connect("facebook", "fb-1")
    monkeypatch.setattr(v, "provider_configured", lambda provider: provider == "youtube")

    res = call("publish", **POST)
    assert res.status_code == 503
    assert "facebook" in res.get_json()["error"].lower()


def test_youtube_metadata_limits_and_angle_brackets(local):
    call, connect, _ = local
    connect("youtube", "yt-1")
    connect("facebook", "fb-1")

    assert call("publish", **dict(POST, title="A" * 101)).status_code == 400
    assert call("publish", **dict(POST, title="Line1\nLine2")).status_code == 400

    bad_yt_title = call("publish", **dict(POST, destinations=["youtube:yt-1"], title="Bad <tag>"))
    assert bad_yt_title.status_code == 400
    assert "<" in bad_yt_title.get_json()["error"]

    bad_yt_desc = call("publish", **dict(POST, destinations=["youtube:yt-1"], description="x > y"))
    assert bad_yt_desc.status_code == 400

    # 2000 3-byte characters = 2000 chars but 6000 UTF-8 bytes (> 5000 bytes YT limit).
    over_bytes = "\u2603" * 2000
    assert len(over_bytes) == 2000
    assert len(over_bytes.encode("utf-8")) == 6000
    res_bytes = call("publish", **dict(POST, destinations=["youtube:yt-1"], description=over_bytes))
    assert res_bytes.status_code == 400
    assert "5000" in res_bytes.get_json()["error"]

    # Facebook-only destination allows angle brackets in description.
    ok_fb = call("publish", **dict(POST, destinations=["facebook:fb-1"], description="Info <b>ok</b>\nLine 2"))
    assert ok_fb.status_code == 200


def test_uncertain_provider_result_is_not_automatically_retried(local, monkeypatch):
    call, connect, _ = local
    connect("youtube", "yt-1")
    monkeypatch.setattr(v, "upload", lambda *args: (_ for _ in ()).throw(TimeoutError("private-token")))
    destinations = ["youtube:yt-1"]
    assert call("publish", **dict(POST, destinations=destinations)).status_code == 200
    v.tick()
    v.tick()
    state = call("state").get_json()
    assert [job["status"] for job in state["jobs"]] == ["unknown"]
    assert "private-token" not in json.dumps(state)


def test_expired_pending_states_are_pruned_before_cap(local):
    call, _, _ = local
    v.pending.clear()
    for i in range(8):
        v.pending[f"expired-{i}"] = (time.monotonic() - 10, "youtube", "ver", "http://127.0.0.1:8765/oauth/youtube/callback")

    res = call("connect", provider="youtube")
    assert res.status_code == 200
    assert len(v.pending) == 1


def test_provider_authorization_urls_use_pkce_and_page_scopes(monkeypatch):
    monkeypatch.setenv("CLIPFORGE_YOUTUBE_CLIENT_ID", "mock-youtube-client")
    monkeypatch.setenv("CLIPFORGE_YOUTUBE_CLIENT_SECRET", "mock-youtube-secret")
    monkeypatch.setenv("CLIPFORGE_FACEBOOK_APP_ID", "mock-facebook-app")
    monkeypatch.setenv("CLIPFORGE_FACEBOOK_APP_SECRET", "mock-facebook-secret")
    youtube = parse_qs(urlparse(transport.authorization_url(
        "youtube", "state-y", "challenge-y", "http://127.0.0.1:8765/oauth/youtube/callback")).query)
    facebook = parse_qs(urlparse(transport.authorization_url(
        "facebook", "state-f", "challenge-f", "http://127.0.0.1:8765/oauth/facebook/callback")).query)

    assert youtube["code_challenge_method"] == ["S256"]
    assert "youtube.upload" in youtube["scope"][0]
    assert "youtube.readonly" in youtube["scope"][0]
    assert facebook["code_challenge_method"] == ["S256"]
    assert facebook["code_challenge"] == ["challenge-f"]
    assert set(facebook["scope"][0].split(",")) == {
        "pages_show_list", "pages_read_engagement", "pages_manage_posts", "publish_video",
    }


def test_facebook_upload_uses_single_https_host_and_allows_multiline_description(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPFORGE_FACEBOOK_GRAPH_VERSION", "v27.0")
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"mp4-bytes")
    captured = {}

    def fake_stream(url, headers, path, prefix=b"", suffix=b""):
        captured["url"] = url
        captured["prefix"] = prefix
        return {"id": "fb-123"}

    monkeypatch.setattr(transport, "_stream_upload", fake_stream)
    remote = transport._facebook_upload(
        "123456", {"access_token": "tok-1234567890"}, video,
        {"title": "My Video", "description": "Line 1\nLine 2\r\nLine 3"},
    )
    assert remote == "fb-123"
    assert captured["url"] == "https://graph-video.facebook.com/v27.0/123456/videos"
    assert b"Line 1\nLine 2\r\nLine 3" in captured["prefix"]


def test_facebook_upload_rejects_oversized_direct_file(tmp_path, monkeypatch):
    video = tmp_path / "huge.mp4"
    video.write_bytes(b"x")
    monkeypatch.setattr(transport, "FB_DIRECT_MAX_BYTES", 0)
    with pytest.raises(ValueError, match="1 GB"):
        transport._facebook_upload("123456", {"access_token": "tok-1234567890"}, video,
                                   {"title": "Big", "description": ""})


def test_facebook_exchange_sends_pkce_and_filters_create_content_pages(monkeypatch):
    monkeypatch.setenv("CLIPFORGE_FACEBOOK_APP_ID", "app-1")
    monkeypatch.setenv("CLIPFORGE_FACEBOOK_APP_SECRET", "sec-1")
    monkeypatch.setenv("CLIPFORGE_FACEBOOK_GRAPH_VERSION", "v27.0")
    calls = []

    def fake_json(url, method="GET", fields=None, headers=None):
        calls.append((url, method, fields, headers))
        if "/oauth/access_token" in url and fields.get("grant_type") == "authorization_code":
            return {"access_token": "short-user-token"}
        if "/oauth/access_token" in url and fields.get("grant_type") == "fb_exchange_token":
            return {"access_token": "long-user-token"}
        if "after=cursor-2" in url:
            return {"data": [{"id": "p3", "name": "Page 3", "access_token": "tok-page-3", "tasks": ["CREATE_CONTENT"]}]}
        if "/me/accounts" in url:
            return {
                "data": [
                    {"id": "p1", "name": "Page 1", "access_token": "tok-page-1", "tasks": ["ANALYZE"]},
                    {"id": "p2", "name": "Page 2", "access_token": "tok-page-2", "tasks": ["CREATE_CONTENT", "MODERATE"]},
                ],
                "paging": {"next": "https://graph.facebook.com/v27.0/me/accounts?after=cursor-2"},
            }
        raise AssertionError("Unexpected URL: " + url)

    monkeypatch.setattr(transport, "_json_request", fake_json)
    pages = transport.exchange("facebook", "code-1", "verifier-1", "http://127.0.0.1:8765/oauth/facebook/callback")
    assert calls[0][2]["code_verifier"] == "verifier-1"
    assert [p["id"] for p in pages] == ["p2", "p3"]


def test_stream_upload_rejects_untrusted_host_and_credentials_in_url(tmp_path):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"mp4")
    for bad in (
        "http://www.googleapis.com/upload/youtube/v3/videos",
        "https://evil.example/upload/youtube/v3/videos",
        "https://user:pass@www.googleapis.com/upload/youtube/v3/videos",
        "https://www.googleapis.com:8443/upload/youtube/v3/videos",
    ):
        with pytest.raises(RuntimeError):
            transport._stream_upload(bad, {}, video)


def test_interrupted_send_becomes_unknown_on_start(local, monkeypatch):
    call, connect, _ = local
    connect("youtube", "yt-1")
    monkeypatch.setattr(v, "upload", lambda *args: "remote-yt-1")
    assert call("publish", **dict(POST, destinations=["youtube:yt-1"])).status_code == 200
    with v.database() as db:
        db.execute("UPDATE jobs SET status='sending' WHERE export=1")
    monkeypatch.setattr(v, "run", lambda: None)
    monkeypatch.setattr(v, "worker", None)

    REAL_START()

    job = call("state").get_json()["jobs"][0]
    assert job["status"] == "unknown"
    assert "no se repetirá" not in (job.get("error") or "")


def test_oauth_callback_handler_enforces_loopback_host_and_security_headers(local):
    handler_cls = v._oauth_handler()
    captured = {"status": None, "headers": {}, "body": b""}

    class FakeHandler(handler_cls):
        def __init__(self, path, host):
            self.path = path
            self.headers = HTTPMessage()
            self.headers["Host"] = host
            self.wfile = io.BytesIO()

        def send_response(self, code, message=None):
            captured["status"] = code

        def send_header(self, keyword, value):
            captured["headers"][keyword] = value

        def end_headers(self):
            return

    bad_host = FakeHandler("/oauth/youtube/callback?code=a&state=b", "attacker.example:8765")
    bad_host.do_GET()
    assert captured["status"] == 400
    assert captured["headers"]["Cache-Control"] == "no-store"
    assert captured["headers"]["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'none'" in captured["headers"]["Content-Security-Policy"]


def test_state_reports_missing_env_names_without_values(local, monkeypatch):
    call, _, _ = local
    monkeypatch.delenv("CLIPFORGE_YOUTUBE_CLIENT_ID", raising=False)
    monkeypatch.delenv("CLIPFORGE_YOUTUBE_CLIENT_SECRET", raising=False)
    monkeypatch.setenv("CLIPFORGE_FACEBOOK_APP_ID", "secret-fb-id-value")
    monkeypatch.setenv("CLIPFORGE_FACEBOOK_APP_SECRET", "secret-fb-secret-value")
    monkeypatch.setattr(v, "provider_configured", lambda p: p == "facebook")

    state = call("state").get_json()
    dumped = json.dumps(state)
    assert "secret-fb-id-value" not in dumped
    assert "secret-fb-secret-value" not in dumped
    assert state["providers"]["youtube"]["mode"] == "not_configured"
    assert set(state["providers"]["youtube"]["missing_env"]) == {
        "CLIPFORGE_YOUTUBE_CLIENT_ID", "CLIPFORGE_YOUTUBE_CLIENT_SECRET",
    }
    assert state["providers"]["facebook"]["mode"] == "live"
    assert state["providers"]["facebook"]["missing_env"] == []


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows only")
def test_named_social_secret_is_encrypted_at_rest_and_rejects_bad_names(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "STORAGE", tmp_path)
    secret = '{"access_token":"tok-super-secret-value"}'
    secret_store.set_named_secret("vincular:youtube:yt-1", secret)
    assert secret_store.get_named_secret("vincular:youtube:yt-1") == secret
    stored = (tmp_path / "vincular" / "oauth_secrets.json").read_text(encoding="utf-8")
    assert "tok-super-secret-value" not in stored
    secret_store.delete_named_secret("vincular:youtube:yt-1")
    assert secret_store.get_named_secret("vincular:youtube:yt-1") is None
    with pytest.raises(ValueError):
        secret_store.set_named_secret("../bad", secret)
