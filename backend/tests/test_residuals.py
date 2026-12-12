"""Residual findings from the independent review and the backend low-priority list."""
import json
import sys
import threading
import time

import pytest

from app import config, db, ffmpeg_utils, ingest, jobs, main, media
from conftest import wait_job


# ---- request guard / input strictness ----
@pytest.mark.parametrize("host", ["localhost:80:80", "127.0.0.1:8000:1", "localhost:abc", "local host"])
def test_malformed_host_headers_are_rejected(client, host):
    assert client.get("/api/health", headers={"Host": host}).status_code == 403


def test_revision_must_be_an_integer_not_text(client):
    pid = client.post("/api/projects", json={"name": "P"}).get_json()["id"]
    r = client.put(f"/api/projects/{pid}", json={"data": {"tracks": [], "clips": []}, "revision": "0"})
    assert r.status_code == 400


def test_project_list_survives_a_corrupt_project(client):
    db.ex("INSERT INTO projects(name,data) VALUES('bad','{not json')")
    db.ex("INSERT INTO projects(name,data) VALUES('good',?)", (json.dumps({"aspect": "9:16", "clips": [1]}),))
    r = client.get("/api/projects")
    assert r.status_code == 200
    rows = {p["name"]: p for p in r.get_json()}
    assert rows["good"]["clips"] == 1 and rows["bad"]["damaged"] is True


# ---- retry robustness ----
def test_retry_that_cannot_start_restores_the_old_job(client, monkeypatch):
    old = db.ex("INSERT INTO jobs(type,status,retry_data) VALUES('export','failed',?)",
                (json.dumps({"kind": "export", "project_id": 1, "project": {}, "options": {}}),))
    monkeypatch.setattr(main, "start_job", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db locked")))
    assert client.post(f"/api/jobs/{old}/retry").status_code == 500
    row = db.one("SELECT status,retry_data FROM jobs WHERE id=?", (old,))
    assert row["status"] == "failed" and row["retry_data"]


# ---- cancellation reaches processes that print nothing ----
def _fake_tool(tmp_path, monkeypatch, body):
    script = tmp_path / "fake_tool.py"
    script.write_text(body)
    monkeypatch.setattr(ffmpeg_utils, "require_tool", lambda name: sys.executable)
    procs = []
    real = ffmpeg_utils.subprocess.Popen

    def spy(cmd, **kw):
        p = real([sys.executable, str(script)], **kw)
        procs.append(p)
        return p
    monkeypatch.setattr(ffmpeg_utils.subprocess, "Popen", spy)
    return procs


def test_cancel_kills_silent_ffmpeg(tmp_path, monkeypatch):
    procs = _fake_tool(tmp_path, monkeypatch, "import time\ntime.sleep(60)\n")
    jid = jobs.start_job("ff", lambda upd: ffmpeg_utils.run_ffmpeg([], 60, lambda f: None))
    deadline = time.time() + 5
    while not procs and time.time() < deadline:
        time.sleep(0.01)
    started = time.time()
    jobs.cancel_job(jid)
    assert wait_job(jid)["status"] == "cancelled"
    assert time.time() - started < 3
    assert procs[0].poll() is not None


def test_analysis_commands_are_cancellable(tmp_path, monkeypatch):
    procs = _fake_tool(tmp_path, monkeypatch, "import time\ntime.sleep(60)\n")
    jid = jobs.start_job("scenes", lambda upd: media.scenes("x.mp4"))
    deadline = time.time() + 5
    while not procs and time.time() < deadline:
        time.sleep(0.01)
    jobs.cancel_job(jid)
    assert wait_job(jid)["status"] == "cancelled"
    assert procs[0].poll() is not None


def test_analysis_output_still_parsed(tmp_path, monkeypatch):
    _fake_tool(tmp_path, monkeypatch,
               "import sys\nsys.stderr.write('pts_time:1.5 x\\npts_time:3.25 y\\n')\n")
    assert media.scenes("x.mp4") == [1.5, 3.25]


# ---- yt-dlp: cancellation and partial files ----
class _FakeYDL:
    behaviour = None

    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, url, download=True):
        return _FakeYDL.behaviour(self.opts)

    def prepare_filename(self, info):
        return ""


def test_batch_download_stops_when_cancelled(monkeypatch, tmp_path):
    import yt_dlp
    monkeypatch.setattr(yt_dlp, "YoutubeDL", _FakeYDL)
    monkeypatch.setattr(ingest, "ffbin", lambda n: "ffmpeg")
    seen = []

    def behaviour(opts):
        hook = opts["progress_hooks"][0]
        try:
            hook({"info_dict": {"section_number": 1}, "downloaded_bytes": 1, "total_bytes": 10})
        except Exception as e:  # yt-dlp wraps hook errors in its own DownloadError
            seen.append(type(e).__name__)
            raise RuntimeError("DownloadError: wrapped") from e
    _FakeYDL.behaviour = behaviour
    gate = threading.Event()

    def job(upd):
        gate.wait(5)
        return ingest.yt_download_ranges("https://www.youtube.com/watch?v=aaaaaaaaaaa",
                                         [{"start_ms": 0, "end_ms": 1000}], tmp_path, upd, batch_extract=True)
    jid = jobs.start_job("yt", job)
    time.sleep(0.1)
    jobs.cancel_job(jid)
    gate.set()
    row = wait_job(jid)
    assert row["status"] == "cancelled"
    assert seen == ["JobCancelled"]


def test_failed_youtube_download_leaves_no_partial_files(monkeypatch):
    import yt_dlp
    monkeypatch.setattr(yt_dlp, "YoutubeDL", _FakeYDL)
    monkeypatch.setattr(ingest, "ffbin", lambda n: "ffmpeg")

    def behaviour(opts):
        base = opts["outtmpl"].replace("%(ext)s", "")
        open(base + "mp4.part", "w").close()
        open(base + "f137.mp4", "w").close()
        raise RuntimeError("network down")
    _FakeYDL.behaviour = behaviour
    before = set(config.IMPORTS.iterdir())
    with pytest.raises(RuntimeError, match="network down"):
        ingest.yt_download("https://www.youtube.com/watch?v=aaaaaaaaaaa", None, lambda *a: None)
    assert set(config.IMPORTS.iterdir()) == before
