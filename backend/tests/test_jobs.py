"""Job queue: cancellation (H-06) and retry bookkeeping (H-08)."""
import json
import threading

from app import db, jobs, main
from conftest import wait_job


def test_successful_job_drops_retry_data():
    jid = jobs.start_job("t", lambda upd: {"ok": 1}, {"kind": "export"})
    row = wait_job(jid)
    assert row["status"] == "done"
    assert row["retry_data"] is None


def _failed_export_job():
    return db.ex("INSERT INTO jobs(type,status,retry_data) VALUES('export','failed',?)",
                 (json.dumps({"kind": "export", "project_id": 1, "project": {"clips": []}, "options": {}}),))


def test_retry_retires_old_entry_and_cannot_run_twice(client, monkeypatch):
    monkeypatch.setattr(main, "_do_export", lambda *a: {"ok": True})
    old = _failed_export_job()
    first = client.post(f"/api/jobs/{old}/retry")
    assert first.status_code == 200
    second = client.post(f"/api/jobs/{old}/retry")
    assert second.status_code == 409
    wait_job(first.get_json()["job_id"])
    assert old not in [j["id"] for j in client.get("/api/jobs/retryable").get_json()]
    assert db.one("SELECT COUNT(*) n FROM jobs WHERE type='export'")["n"] == 2


def test_cancel_running_job_reports_cancelled_and_releases_queue(client):
    started, release = threading.Event(), threading.Event()

    def slow(upd):
        started.set()
        while True:
            release.wait(0.01)
            upd(1, "tick")  # cancellation checkpoint

    jid = jobs.start_job("slow", slow)
    assert started.wait(5)
    r = client.post(f"/api/jobs/{jid}/cancel")
    assert r.status_code == 200
    assert wait_job(jid)["status"] == "cancelled"
    nxt = jobs.start_job("next", lambda upd: {"ok": 1})
    assert wait_job(nxt)["status"] == "done"


def test_cancel_queued_job_never_runs(client):
    gate, ran = threading.Event(), []
    blocker = jobs.start_job("block", lambda upd: gate.wait(5))
    queued = jobs.start_job("queued", lambda upd: ran.append(1))
    assert client.post(f"/api/jobs/{queued}/cancel").status_code == 200
    assert db.one("SELECT status FROM jobs WHERE id=?", (queued,))["status"] == "cancelled"
    gate.set()
    wait_job(blocker)
    assert wait_job(queued)["status"] == "cancelled"
    assert ran == []


def test_cancel_finished_or_unknown_job_is_refused(client):
    jid = jobs.start_job("t", lambda upd: None)
    wait_job(jid)
    assert client.post(f"/api/jobs/{jid}/cancel").status_code == 409
    assert client.post("/api/jobs/99999/cancel").status_code == 404


def test_cancel_kills_running_ffmpeg(monkeypatch, tmp_path):
    """run_ffmpeg must stop its child process when the job is cancelled."""
    import sys
    from app import ffmpeg_utils
    script = tmp_path / "fake_ffmpeg.py"
    script.write_text("import time,sys\nfor i in range(600):\n    print('out_time_us=%d' % (i*1000), flush=True)\n    time.sleep(0.05)\n")
    monkeypatch.setattr(ffmpeg_utils, "require_tool", lambda name: sys.executable)
    procs = []
    real_popen = ffmpeg_utils.subprocess.Popen

    def spy(cmd, **kw):
        cmd = [sys.executable, str(script)]
        p = real_popen(cmd, **kw)
        procs.append(p)
        return p
    monkeypatch.setattr(ffmpeg_utils.subprocess, "Popen", spy)
    jid = jobs.start_job("ff", lambda upd: ffmpeg_utils.run_ffmpeg([], 1000, lambda f: None))
    while not procs:
        pass
    jobs.cancel_job(jid)
    assert wait_job(jid)["status"] == "cancelled"
    assert procs[0].poll() is not None


def test_cancelled_queued_job_runs_its_cleanup(client):
    gate, cleaned = threading.Event(), []
    blocker = jobs.start_job("block", lambda upd: gate.wait(5))
    queued = jobs.start_job("queued", lambda upd: None, cleanup=lambda: cleaned.append(1))
    client.post(f"/api/jobs/{queued}/cancel")
    gate.set()
    wait_job(blocker)
    wait_job(queued)
    import time
    deadline = time.time() + 5
    while not cleaned and time.time() < deadline:
        time.sleep(0.02)
    assert cleaned == [1]


def test_cleanup_not_run_on_success():
    cleaned = []
    jid = jobs.start_job("ok", lambda upd: {"ok": 1}, cleanup=lambda: cleaned.append(1))
    wait_job(jid)
    assert cleaned == []
