"""Clips from YouTube, Twitch and Kick links: URL allow-list, info/preview, downloads and the preview proxy.
Nothing here touches the network: yt-dlp and the HTTP fetch are replaced by fakes."""
import shutil
import subprocess
import time

import pytest

from app import config, ingest, main
from app.ffmpeg_utils import ffbin
from conftest import wait_job

UUID = "01a27180-f718-7fd0-af55-388b2084cb6d"
KICK = f"https://kick.com/elwaton3d/videos/{UUID}"
TWITCH = "https://www.twitch.tv/videos/2902677372"
YOUTUBE = "https://www.youtube.com/watch?v=aaaaaaaaaaa"
CDN = "https://d1m7jfoe9zdc1j.cloudfront.net/abc_vod/160p30/index-dvr.m3u8"


# ---------------- URL allow-list ----------------
@pytest.mark.parametrize("raw,expected", [
    (TWITCH, ("twitch", TWITCH)),
    ("https://twitch.tv/videos/2902677372?t=1h2m3s", ("twitch", TWITCH)),
    ("https://m.twitch.tv/videos/2902677372/", ("twitch", TWITCH)),
    ("  https://WWW.TWITCH.TV/videos/42  ", ("twitch", "https://www.twitch.tv/videos/42")),
    (KICK, ("kick", KICK)),
    (f"https://www.kick.com/El_Waton-3d/videos/{UUID.upper()}?x=1#frag", ("kick", f"https://kick.com/El_Waton-3d/videos/{UUID}")),
    ("https://youtu.be/aaaaaaaaaaa?t=3", ("youtube", YOUTUBE)),
    ("https://m.youtube.com/watch?v=aaaaaaaaaaa&list=PLx", ("youtube", YOUTUBE)),
])
def test_normalize_accepts_and_canonicalizes(raw, expected):
    assert ingest.normalize_clip_url(raw) == expected


@pytest.mark.parametrize("raw", [
    "https://twitch.tv.evil.com/videos/123",
    "https://evil.com/twitch.tv/videos/123",
    "http://www.twitch.tv/videos/123",
    "http://kick.com/x/videos/" + UUID,
    "https://twitch.tv/somechannel",
    "https://www.twitch.tv/somechannel/clip/FunnySlug",
    "https://clips.twitch.tv/FunnySlug",
    "https://www.twitch.tv/videos/abc",
    "https://www.twitch.tv/videos/",
    "https://www.twitch.tv/videos/123/extra",
    "https://user:pw@www.twitch.tv/videos/123",
    "https://www.twitch.tv:8443/videos/123",
    "https://kick.com/x/videos/not-a-uuid",
    f"https://kick.com/x/clips/{UUID}",
    f"https://kick.com/x/y/videos/{UUID}",
    f"https://kick.com/{'a' * 41}/videos/{UUID}",
    f"https://kick.com.evil.com/x/videos/{UUID}",
    f"https://kick.com/x/videos/{UUID}%0A",
    "javascript:alert(1)",
    "file:///etc/passwd",
    "https://example.com/video.mp4",
    "",
    None,
    123,
    "https://www.twitch.tv/videos/1?" + "a" * 2100,
])
def test_normalize_rejects_lookalikes(raw):
    with pytest.raises(ValueError):
        ingest.normalize_clip_url(raw)


def test_rejection_message_names_every_platform():
    with pytest.raises(ValueError) as e:
        ingest.normalize_clip_url("https://example.com/x")
    assert "YouTube" in str(e.value) and "Twitch" in str(e.value) and "Kick" in str(e.value)


# ---------------- fake yt-dlp ----------------
@pytest.fixture
def small_video(tmp_path_factory):
    ff = ffbin("ffmpeg")
    if not ff:
        pytest.skip("ffmpeg not available")
    out = tmp_path_factory.mktemp("srcvideo") / "src.mp4"
    subprocess.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=15:duration=2",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(out)], check=True)
    return out


class _FakeYDL:
    calls = []
    source = None
    formats = []

    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def process_ie_result(self, info, download=True):
        """Download from an info dict that was extracted before (the reuse path)."""
        return self.extract_info(info["webpage_url"], download=download, reused=info)

    def extract_info(self, url, download=True, reused=None):
        _FakeYDL.calls.append({"url": url, "opts": self.opts, "download": download, "reused": reused is not None})
        info = {"title": "Directo de prueba", "duration": 60, "thumbnail": None, "uploader": "canal",
                "formats": _FakeYDL.formats, "webpage_url": url}
        if download:
            template = self.opts["outtmpl"].replace("%(ext)s", "mp4").replace("%(section_number)03d", "001")
            from pathlib import Path
            Path(template).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(_FakeYDL.source, template)
            info["filepath"] = template
        return info

    def prepare_filename(self, info):
        return info.get("filepath", "")


def _hls(height, url=None):
    return {"format_id": f"{height}p", "protocol": "m3u8_native", "height": height, "vcodec": "avc1",
            "url": url or f"https://d1m7jfoe9zdc1j.cloudfront.net/abc_vod/{height}p30/index-dvr.m3u8"}


@pytest.fixture
def fake_ydl(monkeypatch, small_video):
    import yt_dlp
    _FakeYDL.calls = []
    _FakeYDL.source = small_video
    _FakeYDL.formats = [_hls(720), {"format_id": "Audio_Only", "protocol": "m3u8_native", "vcodec": "none",
                                    "url": "https://d1m7jfoe9zdc1j.cloudfront.net/abc_vod/audio_only/index-dvr.m3u8"},
                        _hls(160, CDN), _hls(1080)]
    monkeypatch.setattr(yt_dlp, "YoutubeDL", _FakeYDL)
    monkeypatch.setattr(ingest, "_previews", {})
    return _FakeYDL


# ---------------- info route ----------------
@pytest.mark.parametrize("url,platform", [(KICK, "kick"), (TWITCH, "twitch")])
def test_info_returns_platform_and_preview_for_streams(client, fake_ydl, url, platform):
    r = client.get("/api/youtube/clips/info", query_string={"url": url + "?t=5"})
    body = r.get_json()
    assert r.status_code == 200
    assert body["platform"] == platform and body["title"] == "Directo de prueba" and body["duration"] == 60
    assert body["preview"].startswith("/api/stream-preview/") and body["preview"].endswith("/index.m3u8")
    token = body["preview"].split("/")[3]
    assert ingest.preview_url_for(token, "index.m3u8") == CDN  # lowest rendition with video
    call = fake_ydl.calls[-1]
    assert call["url"] == (KICK if platform == "kick" else TWITCH) and call["download"] is False
    assert "js_runtimes" not in call["opts"] and "remote_components" not in call["opts"]


def test_info_youtube_has_platform_and_no_preview(client, fake_ydl):
    r = client.get("/api/youtube/clips/info", query_string={"url": "https://youtu.be/aaaaaaaaaaa"})
    body = r.get_json()
    assert r.status_code == 200 and body["platform"] == "youtube" and "preview" not in body
    assert fake_ydl.calls[-1]["url"] == YOUTUBE


def test_info_youtube_uses_the_chosen_browser_session(client, fake_ydl):
    r = client.get("/api/youtube/clips/info", query_string={"url": YOUTUBE, "browser": "firefox"})
    assert r.status_code == 200
    assert fake_ydl.calls[-1]["opts"]["cookiesfrombrowser"] == ("firefox",)


def test_info_streams_ignore_the_browser_session(client, fake_ydl):
    r = client.get("/api/youtube/clips/info", query_string={"url": KICK, "browser": "firefox"})
    assert r.status_code == 200
    assert "cookiesfrombrowser" not in fake_ydl.calls[-1]["opts"]


def test_info_rejects_unknown_browser_without_calling_ytdlp(client, fake_ydl):
    r = client.get("/api/youtube/clips/info", query_string={"url": YOUTUBE, "browser": "netscape"})
    assert r.status_code == 400 and "navegador" in r.get_json()["error"]
    assert fake_ydl.calls == []


def test_info_bot_check_explains_how_to_continue(client, fake_ydl, monkeypatch):
    def blocked(self, url, download=True):
        raise RuntimeError("ERROR: [youtube] abc: Sign in to confirm you're not a bot. Use --cookies-from-browser")
    monkeypatch.setattr(_FakeYDL, "extract_info", blocked)
    r = client.get("/api/youtube/clips/info", query_string={"url": YOUTUBE})
    error = r.get_json()["error"]
    assert r.status_code == 400 and "navegador" in error and "--cookies" not in error


# YouTube's own text has a curly apostrophe; yt-dlp appends its command line advice in English.
BOT_CHECK = ("ERROR: [youtube] a-b_2mAk-WU: Sign in to confirm you\u2019re not a bot. This helps protect our community. "
             "Use --cookies-from-browser or --cookies for the authentication. See https://github.com/yt-dlp/yt-dlp/wiki/FAQ")


def _fail_with(monkeypatch, text):
    def blocked(self, url, download=True):
        raise RuntimeError(text)
    monkeypatch.setattr(_FakeYDL, "extract_info", blocked)


def test_info_real_bot_check_text_becomes_one_short_spanish_message(client, fake_ydl, monkeypatch):
    _fail_with(monkeypatch, BOT_CHECK)
    r = client.get("/api/youtube/clips/info", query_string={"url": YOUTUBE})
    assert r.status_code == 400
    assert r.get_json()["error"] == ("YouTube pide una sesión iniciada para este video. Elegí en «Sesión» el navegador "
                                     "donde usás YouTube e intentá de nuevo.")


def test_info_bot_check_with_a_session_asks_to_sign_in_there(client, fake_ydl, monkeypatch):
    _fail_with(monkeypatch, BOT_CHECK)
    r = client.get("/api/youtube/clips/info", query_string={"url": YOUTUBE, "browser": "firefox"})
    error = r.get_json()["error"]
    assert "Firefox" in error and "Sign in" not in error and "--cookies" not in error


@pytest.mark.parametrize("raw", [
    "Could not copy Chrome cookie database. See  https://github.com/yt-dlp/yt-dlp/issues/7271  for more info",
    "ERROR: Failed to decrypt with DPAPI. See  https://github.com/yt-dlp/yt-dlp/issues/10927  for more info",
    'could not find chrome cookies database in "C:/x"',
    "failed to load cookies",
])
def test_info_unreadable_browser_session_is_explained(client, fake_ydl, monkeypatch, raw):
    _fail_with(monkeypatch, raw)
    error = client.get("/api/youtube/clips/info", query_string={"url": YOUTUBE, "browser": "chrome"}).get_json()["error"]
    assert error.startswith("No pude leer la sesión de Google Chrome.") and "Firefox" in error and "http" not in error


@pytest.mark.parametrize("raw,expected", [
    ("ERROR: [youtube] aaaaaaaaaaa: This video is unavailable", "El video no existe, es privado o ya fue retirado."),
    ("ERROR: [youtube] aaaaaaaaaaa: Video unavailable. This video has been removed by the uploader", "El video no existe, es privado o ya fue retirado."),
    ("ERROR: [youtube] aaaaaaaaaaa: Unable to download API page: Failed to resolve 'www.youtube.com' ([Errno 11001] getaddrinfo failed)",
     "No pude conectar con YouTube. Revisá tu conexión a internet e intentá de nuevo."),
    ("ERROR: unable to download video data: HTTP Error 429: Too Many Requests", "YouTube está limitando los pedidos. Esperá unos minutos e intentá de nuevo."),
])
def test_common_link_failures_are_explained_in_spanish(client, fake_ydl, monkeypatch, raw, expected):
    _fail_with(monkeypatch, raw)
    for path in ("/api/youtube/clips/info", "/api/youtube/info"):
        assert client.get(path, query_string={"url": YOUTUBE}).get_json()["error"] == expected


@pytest.mark.parametrize("path,body", [
    ("/api/youtube/clips/manual", {"ranges": [{"start_ms": 0, "end_ms": 1500}]}),
    ("/api/youtube/clips/ai", {"count": 1, "duration": 20}),
])
def test_clip_jobs_show_the_same_session_message(client, fake_ydl, monkeypatch, path, body):
    _fail_with(monkeypatch, BOT_CHECK)
    r = client.post(path, json={"url": YOUTUBE, **body})
    row = wait_job(r.get_json()["job_id"], timeout=60)
    assert row["status"] == "failed" and row["error"].startswith("YouTube pide una sesión iniciada")


def test_full_download_points_to_the_dialog_that_has_a_session(client, fake_ydl, monkeypatch):
    _fail_with(monkeypatch, BOT_CHECK)
    info = client.get("/api/youtube/info", query_string={"url": YOUTUBE}).get_json()["error"]
    r = client.post("/api/assets/import-youtube", json={"url": YOUTUBE})
    job = wait_job(r.get_json()["job_id"], timeout=60)["error"]
    for error in (info, job):
        assert "Clips desde enlace" in error and "--cookies" not in error


def test_twitch_login_error_does_not_mention_the_hidden_session_selector(client, fake_ydl, monkeypatch):
    _fail_with(monkeypatch, "ERROR: [twitch:vod] 1: This video is only available to subscribers. Use --cookies-from-browser")
    error = client.get("/api/youtube/clips/info", query_string={"url": TWITCH}).get_json()["error"]
    assert "Twitch" in error and "«Sesión»" not in error and "--cookies" not in error


def test_info_rejects_foreign_links_without_calling_ytdlp(client, fake_ydl):
    r = client.get("/api/youtube/clips/info", query_string={"url": "https://twitch.tv.evil.com/videos/1"})
    assert r.status_code == 400 and "Twitch" in r.get_json()["error"]
    assert fake_ydl.calls == []


def test_info_without_hls_format_has_no_preview(client, fake_ydl):
    fake_ydl.formats = [{"format_id": "x", "protocol": "https", "height": 360, "vcodec": "avc1", "url": "https://x/y.mp4"}]
    body = client.get("/api/youtube/clips/info", query_string={"url": TWITCH}).get_json()
    assert body["platform"] == "twitch" and "preview" not in body


# ---------------- manual / AI downloads ----------------
def test_manual_clips_from_kick_are_named_after_the_platform(client, fake_ydl):
    r = client.post("/api/youtube/clips/manual", json={"url": KICK + "?x=1", "ranges": [{"start_ms": 0, "end_ms": 1500}],
                                                       "browser": "chrome"})
    assert r.status_code == 200
    row = wait_job(r.get_json()["job_id"], timeout=60)
    assert row["status"] == "done", row
    import json
    clips = json.loads(row["result"])["clips"]
    assert [c["title"] for c in clips] == ["Directo de prueba — Clip 1"]
    download = [c for c in fake_ydl.calls if c["download"]][0]
    assert download["url"] == KICK
    assert download["opts"]["format"] == "bv*+ba/b"
    assert "cookiesfrombrowser" not in download["opts"] and "js_runtimes" not in download["opts"]
    asset = main.one("SELECT * FROM assets WHERE id=?", (clips[0]["asset_id"],))
    assert asset["source_url"] == KICK


def test_manual_clips_without_title_use_platform_fallback(client, fake_ydl, monkeypatch):
    real = ingest.yt_info
    monkeypatch.setattr(ingest, "yt_info", lambda url, platform="youtube", **kw: {**real(url, platform, **kw), "title": None})
    r = client.post("/api/youtube/clips/manual", json={"url": KICK, "ranges": [{"start_ms": 0, "end_ms": 1500}]})
    row = wait_job(r.get_json()["job_id"], timeout=60)
    import json
    assert row["status"] == "done", row
    assert json.loads(row["result"])["clips"][0]["title"] == "VOD de Kick — Clip 1"


def test_manual_route_rejects_foreign_url(client, fake_ydl):
    r = client.post("/api/youtube/clips/manual", json={"url": "https://example.com/v", "ranges": [{"start_ms": 0, "end_ms": 1500}]})
    assert r.status_code == 400 and fake_ydl.calls == []


def test_manual_youtube_keeps_cookie_option(client, fake_ydl):
    r = client.post("/api/youtube/clips/manual", json={"url": YOUTUBE, "browser": "firefox",
                                                       "ranges": [{"start_ms": 0, "end_ms": 1500}]})
    row = wait_job(r.get_json()["job_id"], timeout=60)
    assert row["status"] == "done", row
    download = [c for c in fake_ydl.calls if c["download"]][0]
    assert download["opts"]["cookiesfrombrowser"] == ("firefox",)
    assert all(c["opts"].get("cookiesfrombrowser") == ("firefox",) for c in fake_ydl.calls)


@pytest.mark.parametrize("url,expected", [(KICK, "ba/worst"), (TWITCH, "ba/worst"), (YOUTUBE, "ba")])
def test_ai_audio_format_per_platform(fake_ydl, tmp_path, url, expected):
    platform = ingest.normalize_clip_url(url)[0]
    ingest.yt_download_audio_temp(ingest.normalize_clip_url(url)[1], tmp_path, lambda *a: None, platform=platform)
    assert fake_ydl.calls[-1]["opts"]["format"] == expected


def test_ai_route_passes_platform_to_the_job(client, monkeypatch):
    seen = {}
    monkeypatch.setattr(main, "_youtube_ai_job", lambda *args: seen.setdefault("args", args))
    r = client.post("/api/youtube/clips/ai", json={"url": KICK, "count": 3, "duration": 30})
    assert r.status_code == 200
    wait_job(r.get_json()["job_id"])
    assert seen["args"][0] == KICK and seen["args"][-1] == "kick"
    assert client.post("/api/youtube/clips/ai", json={"url": "https://kick.com/x/videos/zzz"}).status_code == 400


# ---------------- preview proxy ----------------
TOKEN_SOURCE = CDN
BASE = "https://d1m7jfoe9zdc1j.cloudfront.net/abc_vod/160p30/"


@pytest.fixture
def proxy(monkeypatch):
    monkeypatch.setattr(ingest, "_previews", {})
    store = {"fetched": []}

    def fetch(url, limit):
        store["fetched"].append((url, limit))
        data = store["responses"][url]
        if len(data) > limit:
            raise ingest.PreviewError("El archivo de la vista previa es demasiado grande.", 502)
        return data

    store["responses"] = {}
    monkeypatch.setattr(ingest, "fetch_preview_bytes", fetch)
    store["token"] = ingest.register_preview(TOKEN_SOURCE)
    return store


def _get(client, proxy, name):
    return client.get(f"/api/stream-preview/{proxy['token']}/{name}")


def test_playlist_keeps_relative_names_and_rewrites_same_base_urls(client, proxy):
    proxy["responses"][CDN] = (b"#EXTM3U\n#EXT-X-TARGETDURATION:10\n#EXTINF:10.0,\n0.ts\n#EXTINF:10.0,\n0-muted.ts\n"
                               b"#EXTINF:10.0,\n" + BASE.encode() + b"2.ts\n#EXT-X-ENDLIST\n")
    r = _get(client, proxy, "index.m3u8")
    assert r.status_code == 200 and r.mimetype == "application/vnd.apple.mpegurl"
    lines = r.get_data(as_text=True).split("\n")
    assert [l for l in lines if not l.startswith("#") and l] == ["0.ts", "0-muted.ts", "2.ts"]
    assert "#EXT-X-ENDLIST" in lines
    assert proxy["fetched"][0] == (CDN, ingest.PREVIEW_PLAYLIST_LIMIT)


def test_playlist_maps_kick_style_absolute_segments_on_another_cdn_host(client, proxy):
    seg = "https://stream.kick.com/3c81249a5ce0/ivs/v1/1/2/media/hls/160p30/0.ts"
    proxy["responses"][CDN] = b"#EXTM3U\n#EXTINF:10.0,\n" + seg.encode() + b"\n#EXTINF:10.0,\n" + seg.encode() + b"\n"
    text = _get(client, proxy, "index.m3u8").get_data(as_text=True)
    names = [l for l in text.split("\n") if l and not l.startswith("#")]
    assert len(names) == 2 and names[0] == names[1] and ingest.PREVIEW_NAME_RE.fullmatch(names[0])
    assert "kick.com" not in text and "/" not in names[0]
    proxy["responses"][seg] = b"\x47" + b"\0" * 187
    seg_response = _get(client, proxy, names[0])
    assert seg_response.status_code == 200 and seg_response.mimetype == "video/mp2t"
    assert proxy["fetched"][-1] == (seg, ingest.PREVIEW_SEGMENT_LIMIT)


def test_playlist_drops_foreign_hosts_schemes_and_orphan_extinf(client, proxy):
    proxy["responses"][CDN] = (b"#EXTM3U\n#EXTINF:10.0,\nhttps://evil.example.com/a.ts\n#EXTINF:10.0,\nhttp://d1m7jfoe9zdc1j.cloudfront.net/b.ts\n"
                               b"#EXTINF:10.0,\nhttps://d1m7jfoe9zdc1j.cloudfront.net.evil.com/c.ts\n"
                               b"#EXTINF:10.0,\nhttps://169.254.169.254/latest/meta-data\n"
                               b"#EXTINF:10.0,\nhttps://user@d1m7jfoe9zdc1j.cloudfront.net/d.ts\n"
                               b"#EXTINF:10.0,\nfile:///etc/passwd\n#EXTINF:10.0,\nok.ts\n")
    text = _get(client, proxy, "index.m3u8").get_data(as_text=True)
    assert [l for l in text.split("\n") if l and not l.startswith("#")] == ["ok.ts"]
    assert text.count("#EXTINF") == 1
    for bad in ("evil", "169.254", "file:", "http:"):
        assert bad not in text


def test_playlist_uri_attributes_are_rewritten_or_dropped(client, proxy):
    proxy["responses"][CDN] = (b'#EXTM3U\n#EXT-X-MAP:URI="init.mp4"\n#EXT-X-KEY:METHOD=AES-128,URI="https://evil.example.com/key"\n'
                               b'#EXT-X-KEY:METHOD=AES-128,URI="https://d1m7jfoe9zdc1j.cloudfront.net/abc_vod/160p30/key.bin"\n'
                               b'#EXTINF:1,\ns.m4s\n')
    text = _get(client, proxy, "index.m3u8").get_data(as_text=True)
    assert '#EXT-X-MAP:URI="init.mp4"' in text
    assert "evil" not in text
    assert 'URI="key.bin"' in text


def test_playlist_parent_directory_references_cannot_escape(client, proxy):
    proxy["responses"][CDN] = b"#EXTM3U\n#EXTINF:1,\n../other/1.ts\n#EXTINF:1,\n../../../x.ts\n"
    text = _get(client, proxy, "index.m3u8").get_data(as_text=True)
    names = [l for l in text.split("\n") if l and not l.startswith("#")]
    assert len(names) == 2 and all(ingest.PREVIEW_NAME_RE.fullmatch(n) and not n.startswith(".") for n in names)
    assert ingest.preview_url_for(proxy["token"], names[0]) == "https://d1m7jfoe9zdc1j.cloudfront.net/abc_vod/other/1.ts"


def test_segment_is_fetched_from_the_base_and_typed(client, proxy):
    proxy["responses"][CDN] = b"#EXTM3U\n#EXTINF:1,\n0.ts\n#EXTINF:1,\nv.m4s\n"
    _get(client, proxy, "index.m3u8")
    proxy["responses"][BASE + "0.ts"] = b"ts-bytes"
    proxy["responses"][BASE + "v.m4s"] = b"m4s-bytes"
    r = _get(client, proxy, "0.ts")
    assert (r.status_code, r.mimetype, r.data) == (200, "video/mp2t", b"ts-bytes")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    r = _get(client, proxy, "v.m4s")
    assert (r.mimetype, r.data) == ("video/mp4", b"m4s-bytes")


@pytest.mark.parametrize("name", ["..", "...", ".hidden.ts", "a%2Fb.ts", "%2e%2e%2fsecret", "a/b.ts", "../x.ts",
                                  "0.ts%3Fx=https://evil.example.com", "x" * 201, "a b.ts", "0.ts;a"])
def test_names_outside_the_allow_list_are_refused(client, proxy, name):
    proxy["responses"][CDN] = b"#EXTM3U\n#EXTINF:1,\n0.ts\n"
    _get(client, proxy, "index.m3u8")
    before = len(proxy["fetched"])
    r = client.get(f"/api/stream-preview/{proxy['token']}/{name}")
    assert r.status_code == 404
    assert len(proxy["fetched"]) == before


def test_query_string_on_a_known_name_is_never_forwarded(client, proxy):
    proxy["responses"][CDN] = b"#EXTM3U\n#EXTINF:1,\n0.ts\n"
    _get(client, proxy, "index.m3u8")
    proxy["responses"][BASE + "0.ts"] = b"ok"
    r = client.get(f"/api/stream-preview/{proxy['token']}/0.ts?url=https://evil.example.com/x&x=1")
    assert r.status_code == 200 and proxy["fetched"][-1][0] == BASE + "0.ts"


def test_names_never_listed_in_a_playlist_are_unknown(client, proxy):
    proxy["responses"][CDN] = b"#EXTM3U\n#EXTINF:1,\n0.ts\n"
    _get(client, proxy, "index.m3u8")
    r = _get(client, proxy, "secret.ts")
    assert r.status_code == 404 and not any("secret" in url for url, _ in proxy["fetched"])


def test_unknown_or_expired_token_is_404_with_message(client, proxy, monkeypatch):
    r = client.get("/api/stream-preview/" + "0" * 32 + "/index.m3u8")
    assert r.status_code == 404 and r.get_json()["error"] == "La vista previa expiró. Cargá el enlace otra vez."
    assert client.get("/api/stream-preview/not-a-token/index.m3u8").status_code == 404
    ingest._previews[proxy["token"]]["created"] -= ingest.PREVIEW_TTL_SECONDS + 1
    r = _get(client, proxy, "index.m3u8")
    assert r.status_code == 404 and "expiró" in r.get_json()["error"]
    assert proxy["token"] not in ingest._previews


def test_size_caps_are_enforced(client, proxy):
    proxy["responses"][CDN] = b"#EXTM3U\n" + b"#" * (ingest.PREVIEW_PLAYLIST_LIMIT + 1)
    assert _get(client, proxy, "index.m3u8").status_code == 502
    proxy["responses"][CDN] = b"#EXTM3U\n#EXTINF:1,\n0.ts\n"
    _get(client, proxy, "index.m3u8")
    proxy["responses"][BASE + "0.ts"] = b"0" * (ingest.PREVIEW_SEGMENT_LIMIT + 1)
    assert _get(client, proxy, "0.ts").status_code == 502


def test_fetch_enforces_limit_and_refuses_redirects(monkeypatch):
    import io
    import urllib.request

    class Resp(io.BytesIO):
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class Opener:
        def open(self, request, timeout=None):
            return Resp(b"x" * 5000)

    monkeypatch.setattr(urllib.request, "build_opener", lambda *handlers: Opener())
    assert ingest.fetch_preview_bytes("https://a.cloudfront.net/x.ts", 5000) == b"x" * 5000
    with pytest.raises(ingest.PreviewError):
        ingest.fetch_preview_bytes("https://a.cloudfront.net/x.ts", 4999)


def test_redirect_handler_declines_to_follow(monkeypatch):
    import urllib.request
    captured = {}

    class Opener:
        def open(self, request, timeout=None):
            raise OSError("stop before any network access")

    def build(*handlers):
        captured["handlers"] = handlers
        return Opener()
    monkeypatch.setattr(urllib.request, "build_opener", build)
    with pytest.raises(ingest.PreviewError):
        ingest.fetch_preview_bytes("https://a.cloudfront.net/x.ts", 10)
    handler = captured["handlers"][0]()
    assert handler.redirect_request(None, None, 302, "Found", {}, "https://evil.example.com/") is None


def test_register_refuses_unsafe_sources_and_caps_tokens(monkeypatch):
    monkeypatch.setattr(ingest, "_previews", {})
    for bad in ("http://a.cloudfront.net/x.m3u8", "https://evil.example.com/x.m3u8", "https://127.0.0.1/x.m3u8",
                "https://user@a.cloudfront.net/x.m3u8", "https://a.cloudfront.net.evil.com/x.m3u8", None, 5):
        assert ingest.register_preview(bad) is None
    tokens = [ingest.register_preview(CDN) for _ in range(ingest.PREVIEW_MAX_TOKENS + 5)]
    assert len(ingest._previews) == ingest.PREVIEW_MAX_TOKENS
    assert tokens[-1] in ingest._previews and len(set(tokens)) == len(tokens)


def test_preview_route_still_requires_a_local_origin(client, proxy):
    path = f"/api/stream-preview/{proxy['token']}/index.m3u8"
    assert client.get(path, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.get(path, headers={"Host": "evil.example.com"}).status_code == 403


def test_low_level_http_errors_become_a_502_not_a_crash(client, monkeypatch):
    import http.client
    import urllib.request
    monkeypatch.setattr(ingest, "_previews", {})
    token = ingest.register_preview(TOKEN_SOURCE)
    for exc in (http.client.InvalidURL("bad"), http.client.IncompleteRead(b""), http.client.BadStatusLine("x")):
        class Opener:
            def open(self, request, timeout=None, _exc=exc):
                raise _exc
        monkeypatch.setattr(urllib.request, "build_opener", lambda *h: Opener())
        r = client.get(f"/api/stream-preview/{token}/index.m3u8")
        assert r.status_code == 502, type(exc)
        assert r.get_json()["error"] == "No pude cargar la vista previa desde la plataforma."


def test_a_host_that_trickles_bytes_is_cut_off_at_the_deadline(monkeypatch):
    """A host sending one byte every 19 s (under the per-read timeout) must not hold the request far past the deadline."""
    import urllib.request
    clock = [1000.0]

    class Trickle:
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):          # blocks until n bytes arrived: one byte per 19 s
            clock[0] += 19 * n
            return b"x" * n

        def read1(self, n=-1):         # returns whatever arrived: one byte
            clock[0] += 19
            return b"x"

    class Opener:
        def open(self, request, timeout=None):
            return Trickle()

    monkeypatch.setattr(urllib.request, "build_opener", lambda *h: Opener())
    monkeypatch.setattr(ingest.time, "time", lambda: clock[0])
    with pytest.raises(ingest.PreviewError) as e:
        ingest.fetch_preview_bytes("https://a.cloudfront.net/x.ts", 10_000_000)
    assert e.value.args[0] == "La vista previa tardó demasiado en responder."
    assert clock[0] - 1000.0 <= ingest.PREVIEW_FETCH_DEADLINE + ingest.PREVIEW_FETCH_TIMEOUT


def test_references_with_spaces_or_control_characters_are_dropped(client, proxy):
    proxy["responses"][CDN] = (b"#EXTM3U\n#EXTINF:10.0,\nhttps://x.cloudfront.net/a b.ts\n#EXTINF:10.0,\n"
                               b"https://x.cloudfront.net/a\x7fb.ts\n#EXTINF:10.0,\n0.ts\n#EXT-X-ENDLIST\n")
    body = _get(client, proxy, "index.m3u8").get_data(as_text=True)
    segments = [l for l in body.split("\n") if l and not l.startswith("#")]
    assert segments == ["0.ts"]




@pytest.mark.parametrize("url", [KICK, TWITCH, YOUTUBE])
def test_ai_clip_sections_download_at_most_1080p(fake_ydl, tmp_path, url):
    platform, clean = ingest.normalize_clip_url(url)[:2]
    try:
        ingest.yt_download_ranges(clean, [{"start_ms": 0, "end_ms": 1500}], tmp_path, lambda *a: None,
                                  batch_extract=True, platform=platform)
    except Exception:
        pass    # only the request matters here
    download = [c for c in fake_ydl.calls if c["download"]][0]
    # "res" is the smaller side, so a vertical 1080x1920 source still comes at 1080p; bigger only when nothing smaller exists.
    assert download["opts"]["format"] == "bv*+ba/b"
    assert download["opts"]["format_sort"] == ["res:1080"]


def test_ai_cap_keeps_vertical_1080p_and_falls_back_to_bigger():
    import yt_dlp
    fmt = lambda fid, w, h: {"format_id": fid, "width": w, "height": h, "vcodec": "avc1", "acodec": "none",
                             "ext": "mp4", "url": "https://x/" + fid, "protocol": "https", "tbr": w * h / 1000}
    def pick(formats):
        ydl = yt_dlp.YoutubeDL({"format": "bv*", "format_sort": ingest.AI_CLIP_SORT, "quiet": True})
        info = {"id": "x", "title": "t", "extractor": "generic", "extractor_key": "Generic", "webpage_url": "https://x",
                "formats": formats}
        return ydl.process_ie_result(info, download=False)["format_id"]
    vertical = [fmt("480", 480, 854), fmt("720", 720, 1280), fmt("1080", 1080, 1920), fmt("4k", 2160, 3840)]
    assert pick(vertical) == "1080"
    assert pick([fmt("1080", 1920, 1080), fmt("2160", 3840, 2160)]) == "1080"
    assert pick([fmt("2160", 3840, 2160)]) == "2160"
