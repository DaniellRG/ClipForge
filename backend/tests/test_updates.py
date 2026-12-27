"""In-app updater: release feed, verified download and applying the installer. No real network."""
import hashlib
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from flask import Flask

from app import main, updates
from app.version import __version__
from conftest import wait_job

INSTALLER = b"MZ-fake-installer-bytes" * 5000


class _Feed:
    """Tiny local HTTP server standing in for GitHub: a release feed plus its assets."""

    def __init__(self):
        self.routes = {}
        self.hits = []
        feed = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                feed.hits.append(self.path)
                status, body, *extra = feed.routes.get(self.path, (404, b""))
                self.send_response(status)
                for name, value in (extra[0] if extra else {}).items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def release(self, tag="v9.9.9", body="## Mejorado\n- Más rápido", sha=True, digest=None, asset=INSTALLER):
        digest = digest or hashlib.sha256(asset).hexdigest()
        assets = [{"name": "ClipForgeStudio-Setup.exe", "size": len(asset), "browser_download_url": self.base + "/setup.exe"}]
        self.routes["/setup.exe"] = (200, asset)
        if sha:
            assets.append({"name": "ClipForgeStudio-Setup.exe.sha256", "size": 90, "browser_download_url": self.base + "/setup.exe.sha256"})
            self.routes["/setup.exe.sha256"] = (200, f"{digest}  ClipForgeStudio-Setup.exe\n".encode())
        self.routes["/feed"] = (200, json.dumps({"tag_name": tag, "body": body, "assets": assets}).encode())
        return digest

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture(autouse=True)
def windows_by_default(monkeypatch):
    """The Windows-shaped tests below must not change meaning when the suite runs on Linux."""
    monkeypatch.setattr(updates, "_is_linux", lambda: False)


@pytest.fixture
def feed(monkeypatch):
    f = _Feed()
    monkeypatch.setenv("CLIPFORGE_UPDATE_FEED", f.base + "/feed")
    updates.reset_state()
    yield f
    f.close()
    updates.reset_state()


@pytest.fixture
def client():
    """A tiny app with the same guard as the real one and only the updater blueprint."""
    app = Flask("updates-test")
    app.before_request(main.guard_local_origin)
    updates.register(app)
    app.config["TESTING"] = True
    with app.test_client() as c:
        c.environ_base["HTTP_HOST"] = "127.0.0.1:8000"
        yield c


def _download(client):
    r = client.post("/api/update/download", json={})
    assert r.status_code == 200, r.get_data(as_text=True)
    return wait_job(r.get_json()["job_id"], timeout=15)


# ---------- versions ----------
def test_version_compare():
    assert updates.parse_version("v1.2.10") > updates.parse_version("1.2.9")
    assert updates.is_newer("1.0.1", "1.0.0")
    assert updates.is_newer("v2.0.0", "1.9.9")
    assert not updates.is_newer("1.0.0", "1.0.0")
    assert not updates.is_newer("0.9.9", "1.0.0")
    assert updates.is_newer("1.0.0", "1.0.0-beta")          # a final release beats its own pre-release
    assert not updates.is_newer("1.1.0-beta", "1.1.0")
    assert updates.parse_version("latest") is None and not updates.is_newer("latest", "1.0.0")


# ---------- check ----------
def test_check_reports_newer_release(client, feed):
    feed.release(tag="v9.9.9", body="## Corregido\n- Un error")
    data = client.get("/api/update/check").get_json()
    assert data["available"] is True
    assert data["version"] == "9.9.9"
    assert data["notes"].startswith("## Corregido")
    assert data["size"] == len(INSTALLER)
    assert "browser_download_url" not in json.dumps(data)   # the client never chooses what gets downloaded


def test_check_current_version_is_not_an_update(client, feed):
    feed.release(tag="v" + __version__)
    assert client.get("/api/update/check").get_json()["available"] is False


def test_check_is_cached_briefly_and_force_bypasses(client, feed):
    feed.release()
    client.get("/api/update/check")
    client.get("/api/update/check")
    assert feed.hits.count("/feed") == 1
    client.get("/api/update/check?force=1")
    assert feed.hits.count("/feed") == 2


def test_check_offline_is_not_an_error(client, monkeypatch):
    monkeypatch.setenv("CLIPFORGE_UPDATE_FEED", "http://127.0.0.1:9/feed")   # nothing listens here
    updates.reset_state()
    r = client.get("/api/update/check")
    assert r.status_code == 200 and r.get_json()["available"] is False


def test_check_garbage_feed_is_not_an_error(client, feed):
    feed.routes["/feed"] = (200, b"<html>not json</html>")
    r = client.get("/api/update/check")
    assert r.status_code == 200 and r.get_json()["available"] is False


def test_check_in_dev_mode_does_nothing(client, monkeypatch):
    monkeypatch.delenv("CLIPFORGE_UPDATE_FEED", raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)
    updates.reset_state()
    monkeypatch.setattr(updates, "_http_get", lambda *a, **k: pytest.fail("dev mode must not touch the network"))
    assert client.get("/api/update/check").get_json() == {"available": False, "reason": "dev", "current": __version__}


def test_check_frozen_without_override_uses_github_feed(client, monkeypatch):
    monkeypatch.delenv("CLIPFORGE_UPDATE_FEED", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    updates.reset_state()
    asked = []
    monkeypatch.setattr(updates, "_http_get", lambda url, **k: asked.append(url) or b'{"tag_name": "v0.0.1"}')
    assert client.get("/api/update/check").get_json()["available"] is False
    assert asked == ["https://api.github.com/repos/DaniellRG/ClipForge/releases/latest"]


# ---------- download ----------
def test_download_verifies_sha256_and_marks_ready(client, feed, storage):
    feed.release()
    client.get("/api/update/check")
    job = _download(client)
    assert job["status"] == "done", job
    ready = updates.ready_installer()
    assert ready.read_bytes() == INSTALLER
    assert ready.parent == storage / "temp" / "update"
    assert not list(ready.parent.glob("*.part"))


def test_download_reports_progress_message(client, feed):
    feed.release()
    seen = []
    real = updates._stream_to_file

    def spy(resp, dest, size, upd, **kw):
        return real(resp, dest, size, lambda p=None, m=None: (seen.append(p), upd(p, m)), **kw)

    updates._stream_to_file = spy
    try:
        client.get("/api/update/check")
        assert _download(client)["status"] == "done"
    finally:
        updates._stream_to_file = real
    assert seen and max(p for p in seen if p is not None) >= 90


def test_download_hash_mismatch_fails_and_deletes_file(client, feed, storage):
    feed.release(digest="0" * 64)
    client.get("/api/update/check")
    job = _download(client)
    assert job["status"] == "failed"
    assert "SHA-256" in job["error"]
    assert updates.ready_installer() is None
    assert not [p for p in (storage / "temp" / "update").glob("*") if p.is_file()]


def test_download_without_published_hash_fails(client, feed, storage):
    feed.release(sha=False, body="Sin suma")
    client.get("/api/update/check")
    job = _download(client)
    assert job["status"] == "failed" and "SHA-256" in job["error"]
    assert updates.ready_installer() is None
    assert not [p for p in (storage / "temp" / "update").glob("*") if p.is_file()]


def test_download_accepts_hash_line_in_release_notes(client, feed):
    digest = feed.release(sha=False, body="Notas\nsha256: " + hashlib.sha256(INSTALLER).hexdigest())
    client.get("/api/update/check")
    assert _download(client)["status"] == "done"
    assert digest


def test_download_without_check_does_its_own_check(client, feed):
    feed.release()
    assert _download(client)["status"] == "done"


def test_download_with_nothing_to_install_is_refused(client, feed):
    feed.release(tag="v" + __version__)
    assert client.post("/api/update/download", json={}).status_code == 409


def test_download_host_allow_list():
    ok = updates.is_allowed_download_url
    assert ok("https://github.com/DaniellRG/ClipForge/releases/download/v1/setup.exe")
    assert ok("https://objects.githubusercontent.com/github-production-release-asset/abc")
    assert not ok("http://github.com/x.exe")                       # https only
    assert not ok("https://evil.example/github.com/x.exe")
    assert not ok("https://github.com.evil.example/x.exe")
    assert not ok("https://user@evil.example/x.exe")
    assert not ok("https://githubusercontent.com/x.exe")
    assert not ok("ftp://github.com/x.exe")
    assert not ok("")


def test_download_refuses_asset_on_foreign_host(client, monkeypatch):
    # No feed override: the feed itself is faked, but its asset points at an untrusted host.
    monkeypatch.delenv("CLIPFORGE_UPDATE_FEED", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    updates.reset_state()
    release = {"tag_name": "v9.9.9", "body": "", "assets": [
        {"name": "ClipForgeStudio-Setup.exe", "size": 10, "browser_download_url": "https://evil.example/setup.exe"}]}
    monkeypatch.setattr(updates, "_http_get", lambda url, **k: json.dumps(release).encode())
    monkeypatch.setattr(updates, "_open", lambda *a, **k: pytest.fail("must not connect to a foreign host"))
    assert client.get("/api/update/check").get_json()["available"] is False
    assert client.post("/api/update/download", json={}).status_code == 409
    assert updates.ready_installer() is None


def test_download_can_be_cancelled(client, feed):
    feed.release(asset=b"x" * 3_000_000)
    gate = threading.Event()
    real = updates._stream_to_file

    def slow(resp, dest, size, upd, **kw):
        gate.set()
        import time
        for _ in range(100):
            upd(5, "esperando")
            time.sleep(0.05)
        return real(resp, dest, size, upd, **kw)

    updates._stream_to_file = slow
    try:
        client.get("/api/update/check")
        jid = client.post("/api/update/download", json={}).get_json()["job_id"]
        assert gate.wait(5)
        from app import jobs
        jobs.cancel_job(jid)
        assert wait_job(jid, 10)["status"] == "cancelled"
    finally:
        updates._stream_to_file = real
    assert updates.ready_installer() is None


# ---------- apply ----------
def _ready(client, feed):
    feed.release()
    client.get("/api/update/check")
    assert _download(client)["status"] == "done"


def test_apply_requires_a_downloaded_installer(client, feed):
    assert client.post("/api/update/apply", json={"when": "now"}).status_code == 409


def test_apply_rejects_unknown_when(client, feed):
    _ready(client, feed)
    assert client.post("/api/update/apply", json={"when": "tomorrow"}).status_code == 400
    assert client.post("/api/update/apply", data="{broken", content_type="application/json").status_code == 400


def test_apply_now_launches_silent_installer_and_closes_app(client, feed, monkeypatch):
    _ready(client, feed)
    monkeypatch.delenv("CLIPFORGE_UPDATE_DRY_RUN", raising=False)
    launched, closed = [], []
    monkeypatch.setattr(updates, "_spawn", lambda cmd: launched.append(cmd))
    monkeypatch.setattr(updates, "_close_app", lambda: closed.append(True) or True)
    r = client.post("/api/update/apply", json={"when": "now"})
    assert r.status_code == 200 and r.get_json()["ok"] is True
    # The installer waits for the app to exit: it only runs through run_pending_installer().
    assert launched == [] and closed == [True]
    updates.run_pending_installer()
    cmd = launched[0]
    assert cmd[0].endswith(".exe")
    assert {"/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"} <= set(cmd)
    updates.run_pending_installer()
    assert len(launched) == 1                                   # runs once


def test_apply_now_without_a_window_launches_immediately(client, feed, monkeypatch):
    _ready(client, feed)
    monkeypatch.delenv("CLIPFORGE_UPDATE_DRY_RUN", raising=False)
    launched = []
    monkeypatch.setattr(updates, "_spawn", lambda cmd: launched.append(cmd))
    monkeypatch.setattr(updates, "_close_app", lambda: False)
    assert client.post("/api/update/apply", json={"when": "now"}).status_code == 200
    assert len(launched) == 1


def test_apply_later_waits_for_the_window_to_close(client, feed, monkeypatch):
    _ready(client, feed)
    monkeypatch.delenv("CLIPFORGE_UPDATE_DRY_RUN", raising=False)
    launched, closed = [], []
    monkeypatch.setattr(updates, "_spawn", lambda cmd: launched.append(cmd))
    monkeypatch.setattr(updates, "_close_app", lambda: closed.append(True) or True)
    assert client.post("/api/update/apply", json={"when": "later"}).get_json()["ok"] is True
    assert launched == [] and closed == []
    updates.run_pending_installer()                              # what desktop.run() does after the window closes
    assert len(launched) == 1


def test_dry_run_never_runs_the_installer_or_closes_the_app(client, feed, monkeypatch):
    _ready(client, feed)
    monkeypatch.setenv("CLIPFORGE_UPDATE_DRY_RUN", "1")
    monkeypatch.setattr(updates, "_spawn", lambda cmd: pytest.fail("dry run must not spawn"))
    monkeypatch.setattr(updates, "_close_app", lambda: pytest.fail("dry run must not close the app"))
    r = client.post("/api/update/apply", json={"when": "now"})
    assert r.get_json() == {"ok": True, "when": "now", "dry_run": True}
    updates.run_pending_installer()


# ---------- guard ----------
def test_routes_sit_behind_the_local_origin_guard(client, feed):
    _ready(client, feed)
    cross = {"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"}
    assert client.post("/api/update/apply", json={"when": "now"}, headers=cross).status_code == 403
    assert client.post("/api/update/download", json={}, headers=cross).status_code == 403
    assert client.get("/api/update/check", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.get("/api/update/check", headers={"Host": "evil.example"}).status_code == 403


# ---------- correction batch ----------
def test_ready_installer_rehashed_before_spawn(client, feed, monkeypatch):
    _ready(client, feed)
    monkeypatch.delenv("CLIPFORGE_UPDATE_DRY_RUN", raising=False)
    launched = []
    monkeypatch.setattr(updates, "_spawn", lambda cmd: launched.append(cmd))
    monkeypatch.setattr(updates, "_close_app", lambda: True)
    path = updates.ready_installer()
    assert client.post("/api/update/apply", json={"when": "later"}).status_code == 200
    path.write_bytes(INSTALLER + b"tampered")           # swapped after the verified download
    assert updates.run_pending_installer() is False
    assert launched == []
    assert not path.exists()


def test_untampered_installer_still_spawns_after_rehash(client, feed, monkeypatch):
    _ready(client, feed)
    monkeypatch.delenv("CLIPFORGE_UPDATE_DRY_RUN", raising=False)
    launched = []
    monkeypatch.setattr(updates, "_spawn", lambda cmd: launched.append(cmd))
    client.post("/api/update/apply", json={"when": "later"})
    assert updates.run_pending_installer() is True and len(launched) == 1


def test_update_job_does_not_hold_render_lock(client, feed, monkeypatch):
    import time
    from app import jobs
    started, release = threading.Event(), threading.Event()

    def slow(rel, upd):
        started.set()
        while not release.is_set():
            upd(5, "descargando")
            time.sleep(0.02)
        return {"version": rel["version"]}

    monkeypatch.setattr(updates, "_download_job", slow)
    feed.release()
    client.get("/api/update/check")
    update_id = client.post("/api/update/download", json={}).get_json()["job_id"]
    try:
        assert started.wait(5)
        export_id = jobs.start_job("export", lambda upd: {"ok": 1})
        row = wait_job(export_id, 5)                    # finishes while the download is still running
        assert row["status"] == "done"
        assert db_status(update_id) == "running"
    finally:
        release.set()
        wait_job(update_id, 5)


def db_status(jid):
    from app import db
    return db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"]


def test_second_download_request_reuses_the_running_job(client, feed, monkeypatch):
    import time
    release = threading.Event()
    monkeypatch.setattr(updates, "_download_job", lambda rel, upd: (release.wait(5), {"version": "x"})[1])
    feed.release()
    client.get("/api/update/check")
    first = client.post("/api/update/download", json={}).get_json()["job_id"]
    time.sleep(0.2)
    assert client.post("/api/update/download", json={}).get_json()["job_id"] == first
    release.set()
    wait_job(first, 5)


@pytest.mark.parametrize("url,expected", [
    ("https://github.com/DaniellRG/ClipForge/releases/download/v1/setup.exe", True),
    ("https://github.com/DaniellRG/ClipForge/releases/download/v1/setup.exe.sha256", True),
    ("https://github.com/evil/repo/releases/download/v1/setup.exe", False),
    ("https://github.com/DaniellRG/ClipForge/archive/main.zip", False),
    ("https://github.com/DaniellRG/ClipForge-evil/releases/download/v1/x.exe", False),
    ("https://github.com/daniellrg/clipforge/releases/download/v1/x.exe", False),
    ("https://objects.githubusercontent.com/github-production-release-asset/abc?x=1", True),
    ("https://release-assets.githubusercontent.com/github-production-release-asset/abc", True),
    ("http://github.com/DaniellRG/ClipForge/releases/download/v1/x.exe", False),
    ("https://user@github.com/DaniellRG/ClipForge/releases/download/v1/x.exe", False),
    ("https://user:pw@objects.githubusercontent.com/a", False),
    ("https://github.com:8443/DaniellRG/ClipForge/releases/download/v1/x.exe", False),
    ("https://github.com.evil.com/DaniellRG/ClipForge/releases/download/v1/x.exe", False),
    ("https://github.com./DaniellRG/ClipForge/releases/download/v1/x.exe", False),
    ("https://evil.com\\github.com/DaniellRG/ClipForge/releases/download/v1/x.exe", False),
    ("https://github.com\\@evil.com/DaniellRG/ClipForge/releases/download/v1/x.exe", False),
    ("https://github.com/DaniellRG/ClipForge/releases/download/../../../../evil/x.exe", False),
    ("https://github.com/DaniellRG/ClipForge/releases/download/%2e%2e/%2e%2e/evil/x.exe", False),
])
def test_download_url_requires_repo_path(url, expected):
    assert updates.is_allowed_download_url(url) is expected


def test_feed_redirect_to_other_host_rejected(client, feed):
    other = _Feed()                                     # a different origin that would happily serve a newer release
    try:
        other.release()
        feed.routes["/feed"] = (302, b"", {"Location": other.base + "/feed"})
        with pytest.raises(Exception):
            updates._http_get(feed.base + "/feed")
        updates.reset_state()
        r = client.get("/api/update/check")
        assert r.status_code == 200 and r.get_json()["available"] is False
        assert "/feed" not in other.hits
    finally:
        other.close()


def test_feed_redirect_within_the_feed_origin_is_followed(client, feed):
    feed.release()
    feed.routes["/old"] = (302, b"", {"Location": feed.base + "/feed"})
    assert json.loads(updates._http_get(feed.base + "/old"))["tag_name"] == "v9.9.9"


def test_github_api_feed_hosts_are_allowed_for_redirects():
    assert updates._feed_allowed("https://api.github.com/repos/DaniellRG/ClipForge/releases/latest")
    assert not updates._feed_allowed("https://evil.example/x")
    assert not updates._feed_allowed("http://api.github.com/x")


def test_later_spawns_nothing_until_the_window_closes_and_now_waits_for_exit(client, feed, monkeypatch):
    _ready(client, feed)
    monkeypatch.delenv("CLIPFORGE_UPDATE_DRY_RUN", raising=False)
    events = []
    monkeypatch.setattr(updates, "_spawn", lambda cmd: events.append("spawn"))
    monkeypatch.setattr(updates, "_close_app", lambda: events.append("close") or True)
    client.post("/api/update/apply", json={"when": "later"})
    assert events == []
    client.post("/api/update/apply", json={"when": "now"})
    assert events == ["close"]                          # asks the window to close; the spawn waits for the exit
    updates.run_pending_installer()
    assert events == ["close", "spawn"]


# ---------- Linux (.deb from the linux-v* prerelease) ----------
DEB = b"!<arch>\ndebian-binary-fake" * 4000


def _linux_feed(feed, linux_tag="linux-v9.9.8", deb=DEB, digest=True, extra=()):
    """A release list like GitHub's /releases: a Windows release, the Linux prerelease and anything extra."""
    win = {"tag_name": "v9.9.9", "body": "Windows", "assets": [
        {"name": "ClipForgeStudio-Setup.exe", "size": len(INSTALLER), "browser_download_url": feed.base + "/setup.exe"}]}
    asset = {"name": "ClipForgeStudio_9.9.8_amd64.deb", "size": len(deb), "browser_download_url": feed.base + "/app.deb"}
    if digest:
        asset["digest"] = "sha256:" + hashlib.sha256(deb).hexdigest()
    lin = {"tag_name": linux_tag, "prerelease": True, "body": "## Mejorado\n- Linux", "assets": [asset]}
    feed.routes["/app.deb"] = (200, deb)
    feed.routes["/feed"] = (200, json.dumps([win, lin, *extra]).encode())


@pytest.fixture
def linux(monkeypatch):
    monkeypatch.setattr(updates, "_is_linux", lambda: True)


def test_linux_check_offers_the_newest_linux_release(client, feed, linux):
    old = {"tag_name": "linux-v9.0.0", "assets": [{"name": "ClipForgeStudio_9.0.0_amd64.deb", "size": 1,
                                                  "digest": "sha256:" + "0" * 64, "browser_download_url": feed.base + "/old.deb"}]}
    draft = {"tag_name": "linux-v99.0.0", "draft": True, "assets": [{"name": "x_amd64.deb", "size": 1,
                                                                    "browser_download_url": feed.base + "/d.deb"}]}
    _linux_feed(feed, extra=[old, draft])
    data = client.get("/api/update/check").get_json()
    assert data["available"] is True
    assert data["version"] == "9.9.8"                         # not the Windows 9.9.9, not the draft
    assert data["platform"] == "linux"
    assert data["needs_password"] is True
    assert data["notes"].startswith("## Mejorado")
    assert data["size"] == len(DEB)


def test_linux_frozen_without_override_reads_the_release_list(client, monkeypatch, linux):
    monkeypatch.delenv("CLIPFORGE_UPDATE_FEED", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    updates.reset_state()
    asked = []
    monkeypatch.setattr(updates, "_http_get", lambda url, **k: asked.append(url) or b"[]")
    assert client.get("/api/update/check").get_json()["available"] is False
    assert asked == ["https://api.github.com/repos/DaniellRG/ClipForge/releases?per_page=30"]


def test_linux_ignores_windows_only_feed(client, feed, linux):
    feed.release(tag="v9.9.9")
    assert client.get("/api/update/check").get_json()["available"] is False


def test_windows_ignores_linux_releases_in_a_list(client, feed):
    _linux_feed(feed)
    feed.routes["/setup.exe.sha256"] = (200, b"x")
    data = client.get("/api/update/check").get_json()
    assert data["version"] == "9.9.9" and data["platform"] == "windows"


def test_linux_download_verifies_asset_digest(client, feed, linux, storage):
    _linux_feed(feed)
    client.get("/api/update/check")
    job = _download(client)
    assert job["status"] == "done", job
    ready = updates.ready_installer()
    assert ready.name == "ClipForgeStudio_9.9.8_amd64.deb"
    assert ready.read_bytes() == DEB


def test_linux_download_digest_mismatch_fails(client, feed, linux):
    _linux_feed(feed)
    feed.routes["/app.deb"] = (200, b"tampered")
    client.get("/api/update/check")
    job = _download(client)
    assert job["status"] == "failed" and "SHA-256" in job["error"]
    assert updates.ready_installer() is None


def test_linux_download_without_any_hash_fails(client, feed, linux):
    _linux_feed(feed, digest=False)
    client.get("/api/update/check")
    assert _download(client)["status"] == "failed"


def _linux_ready(client, feed, monkeypatch):
    _linux_feed(feed)
    client.get("/api/update/check")
    assert _download(client)["status"] == "done"
    monkeypatch.delenv("CLIPFORGE_UPDATE_DRY_RUN", raising=False)
    launched = []
    monkeypatch.setattr(updates, "_spawn", lambda cmd: launched.append(cmd))
    monkeypatch.setattr(updates, "_close_app", lambda: True)
    return launched


def test_linux_apply_now_installs_with_pkexec_and_relaunches(client, feed, linux, monkeypatch):
    launched = _linux_ready(client, feed, monkeypatch)
    assert client.post("/api/update/apply", json={"when": "now"}).status_code == 200
    assert launched == []                                     # waits for the window to close
    updates.run_pending_installer()
    cmd = launched[0]
    assert cmd[:2] == ["sh", "-c"]
    script = cmd[2]
    assert "pkexec apt-get install -y" in script and "xdg-open" in script
    assert "clipforge-studio" in script                       # opens the app again afterwards
    assert cmd[-1].endswith("ClipForgeStudio_9.9.8_amd64.deb")
    updates.run_pending_installer()
    assert len(launched) == 1


def test_linux_apply_later_installs_without_relaunching(client, feed, linux, monkeypatch):
    launched = _linux_ready(client, feed, monkeypatch)
    client.post("/api/update/apply", json={"when": "later"})
    updates.run_pending_installer()
    assert "pkexec apt-get install -y" in launched[0][2]
    assert "clipforge-studio" not in launched[0][2]


# ---------- Linux universal package (.tar.gz installed per user by install.sh) ----------
TARBALL = b"\x1f\x8b-fake-tarball" * 4000
TARBALL_NAME = "ClipForgeStudio-9.9.8-linux-x86_64.tar.gz"


def _tarball_feed(feed, with_tarball=True):
    """The Linux prerelease with both the .deb and, optionally, the universal .tar.gz."""
    _linux_feed(feed)
    data = json.loads(feed.routes["/feed"][1])
    if with_tarball:
        data[1]["assets"].append({"name": TARBALL_NAME, "size": len(TARBALL), "browser_download_url": feed.base + "/app.tar.gz",
                                  "digest": "sha256:" + hashlib.sha256(TARBALL).hexdigest()})
        feed.routes["/app.tar.gz"] = (200, TARBALL)
    feed.routes["/feed"] = (200, json.dumps(data).encode())


@pytest.fixture
def tarball_install(monkeypatch, tmp_path, linux):
    """A frozen app that install.sh put in a per-user folder: the marker file sits next to the executable."""
    home = tmp_path / "opt" / "clipforge-studio"
    home.mkdir(parents=True)
    (home / ".clipforge-tarball").write_text("1")
    monkeypatch.setattr(sys, "executable", str(home / "ClipForgeStudio"))
    return home


def test_tarball_install_downloads_the_universal_package(client, feed, tarball_install, storage):
    _tarball_feed(feed)
    data = client.get("/api/update/check").get_json()
    assert data["available"] is True and data["size"] == len(TARBALL)
    assert data["needs_password"] is False                   # per-user install: no password prompt
    job = _download(client)
    assert job["status"] == "done", job
    ready = updates.ready_installer()
    assert ready.name == TARBALL_NAME and ready.read_bytes() == TARBALL


def test_tarball_install_ignores_releases_without_the_universal_package(client, feed, tarball_install):
    _tarball_feed(feed, with_tarball=False)
    assert client.get("/api/update/check").get_json()["available"] is False


def test_deb_install_keeps_downloading_the_deb_when_both_exist(client, feed, linux, storage):
    _tarball_feed(feed)
    client.get("/api/update/check")
    assert _download(client)["status"] == "done"
    assert updates.ready_installer().name == "ClipForgeStudio_9.9.8_amd64.deb"


def _tarball_ready(client, feed, monkeypatch):
    _tarball_feed(feed)
    client.get("/api/update/check")
    assert _download(client)["status"] == "done"
    monkeypatch.delenv("CLIPFORGE_UPDATE_DRY_RUN", raising=False)
    launched = []
    monkeypatch.setattr(updates, "_spawn", lambda cmd: launched.append(cmd))
    monkeypatch.setattr(updates, "_close_app", lambda: True)
    return launched


def test_tarball_apply_now_reinstalls_in_place_without_root_and_relaunches(client, feed, tarball_install, monkeypatch):
    launched = _tarball_ready(client, feed, monkeypatch)
    assert client.post("/api/update/apply", json={"when": "now"}).status_code == 200
    updates.run_pending_installer()
    cmd = launched[0]
    assert cmd[:2] == ["sh", "-c"]
    script = cmd[2]
    assert "install.sh" in script and "--prefix" in script
    assert "pkexec" not in script and "apt-get" not in script and "sudo" not in script
    assert '"$2/ClipForgeStudio"' in script                    # relaunches the reinstalled copy by absolute path
    assert cmd[-2].endswith(TARBALL_NAME) and cmd[-1] == str(tarball_install)


def test_tarball_apply_later_reinstalls_without_relaunching(client, feed, tarball_install, monkeypatch):
    launched = _tarball_ready(client, feed, monkeypatch)
    client.post("/api/update/apply", json={"when": "later"})
    updates.run_pending_installer()
    assert "install.sh" in launched[0][2] and "ClipForgeStudio\"" not in launched[0][2]


def test_check_that_cannot_reach_the_feed_says_so(client, monkeypatch):
    monkeypatch.setenv("CLIPFORGE_UPDATE_FEED", "http://127.0.0.1:9/feed")   # nothing listens here
    updates.reset_state()
    body = client.get("/api/update/check?force=1").get_json()
    assert body["available"] is False and body["reason"] == "unreachable" and body["current"] == __version__


def test_check_up_to_date_has_no_failure_reason(client, feed):
    feed.release(tag="v" + __version__)
    body = client.get("/api/update/check").get_json()
    assert body == {"available": False, "current": __version__}
