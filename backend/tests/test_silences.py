"""Silence detection runs as a background job with validated parameters (S32)."""
import sys
import time

import pytest

from app import db, ffmpeg_utils, jobs

from conftest import wait_job

STDERR = ("[silencedetect] silence_start: 1.5\\n[silencedetect] silence_end: 2.75 | silence_duration: 1.25\\n"
          "[silencedetect] silence_start: 8\\n")


def _asset(tmp_path, has_audio=1, kind="video"):
    path = tmp_path / "v.mp4"
    path.write_bytes(b"x")
    return db.ex("INSERT INTO assets(name,kind,source_type,path,duration_ms,has_audio) VALUES(?,?,?,?,?,?)",
                 ("a", kind, "path", str(path), 10000, has_audio))


def _fake_ffmpeg(tmp_path, monkeypatch, body):
    script = tmp_path / "fake_ffmpeg.py"
    script.write_text(body)
    monkeypatch.setattr(ffmpeg_utils, "require_tool", lambda name: sys.executable)
    procs, cmds = [], []
    real = ffmpeg_utils.subprocess.Popen

    def spy(cmd, **kw):
        cmds.append(cmd)
        p = real([sys.executable, str(script)], **kw)
        procs.append(p)
        return p
    monkeypatch.setattr(ffmpeg_utils.subprocess, "Popen", spy)
    return procs, cmds


def test_silences_run_as_a_job_and_return_ranges(client, tmp_path, monkeypatch):
    _, cmds = _fake_ffmpeg(tmp_path, monkeypatch, f"import sys\nsys.stderr.write('{STDERR}')\n")
    aid = _asset(tmp_path)
    r = client.post(f"/api/assets/{aid}/silences", json={"noise_db": -40, "min_dur": 0.8})
    assert r.status_code == 200
    jid = r.get_json()["job_id"]
    assert wait_job(jid)["status"] == "done"
    job = client.get(f"/api/jobs/{jid}").get_json()
    assert job["type"] == "silences"
    assert job["result"] == {"silences": [[1.5, 2.75], [8.0, 8.8]]}
    assert "silencedetect=noise=-40.0dB:d=0.8" in " ".join(map(str, cmds[0]))
    listed = [j for j in client.get("/api/jobs").get_json() if j["id"] == jid]
    assert listed and listed[0]["status"] == "done"


def test_silence_job_can_be_cancelled(client, tmp_path, monkeypatch):
    procs, _ = _fake_ffmpeg(tmp_path, monkeypatch, "import time\ntime.sleep(60)\n")
    aid = _asset(tmp_path)
    jid = client.post(f"/api/assets/{aid}/silences", json={}).get_json()["job_id"]
    deadline = time.time() + 5
    while not procs and time.time() < deadline:
        time.sleep(0.01)
    jobs.cancel_job(jid)
    assert wait_job(jid)["status"] == "cancelled"
    assert procs[0].poll() is not None


@pytest.mark.parametrize("body, message", [
    ({"noise_db": 5}, "El nivel de ruido debe estar entre -90 y 0 dB."),
    ({"noise_db": -91}, "El nivel de ruido debe estar entre -90 y 0 dB."),
    ({"min_dur": 0.05}, "La duración mínima debe estar entre 0,1 y 10 segundos."),
    ({"min_dur": 11}, "La duración mínima debe estar entre 0,1 y 10 segundos."),
    ({"min_dur": "x"}, "La duración mínima debe ser un número válido."),
])
def test_invalid_parameters_are_rejected_without_a_job(client, tmp_path, body, message):
    aid = _asset(tmp_path)
    r = client.post(f"/api/assets/{aid}/silences", json=body)
    assert r.status_code == 400
    assert r.get_json()["error"] == message
    assert db.one("SELECT count(*) AS n FROM jobs")["n"] == 0


def test_asset_without_audio_is_rejected(client, tmp_path):
    aid = _asset(tmp_path, has_audio=0)
    r = client.post(f"/api/assets/{aid}/silences", json={})
    assert r.status_code == 400
    assert r.get_json()["error"] == "Ese medio no tiene audio."
    assert db.one("SELECT count(*) AS n FROM jobs")["n"] == 0
