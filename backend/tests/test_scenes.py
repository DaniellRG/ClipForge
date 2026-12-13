"""Scene detection threshold is validated and reaches FFmpeg (S33)."""
import sys

import pytest

from app import db, ffmpeg_utils

from conftest import wait_job


def _video(tmp_path):
    path = tmp_path / "v.mp4"
    path.write_bytes(b"x")
    return db.ex("INSERT INTO assets(name,kind,source_type,path,duration_ms,has_audio) VALUES(?,?,?,?,?,1)",
                 ("a", "video", "path", str(path), 10000))


@pytest.mark.parametrize("threshold", [0, 0.05, 0.95, 1])
def test_threshold_outside_the_useful_range_is_rejected(client, tmp_path, threshold):
    aid = _video(tmp_path)
    r = client.post(f"/api/assets/{aid}/scenes", json={"threshold": threshold})
    assert r.status_code == 400
    assert r.get_json()["error"] == "El umbral debe estar entre 0,1 y 0,9."
    assert db.one("SELECT count(*) AS n FROM jobs")["n"] == 0


def test_threshold_is_passed_to_ffmpeg(client, tmp_path, monkeypatch):
    script = tmp_path / "fake.py"
    script.write_text("import sys\nsys.stderr.write('pts_time:2.5 x\\n')\n")
    monkeypatch.setattr(ffmpeg_utils, "require_tool", lambda name: sys.executable)
    cmds, real = [], ffmpeg_utils.subprocess.Popen

    def spy(cmd, **kw):
        cmds.append(cmd)
        return real([sys.executable, str(script)], **kw)
    monkeypatch.setattr(ffmpeg_utils.subprocess, "Popen", spy)
    aid = _video(tmp_path)
    jid = client.post(f"/api/assets/{aid}/scenes", json={"threshold": 0.5}).get_json()["job_id"]
    assert wait_job(jid)["status"] == "done"
    assert client.get(f"/api/jobs/{jid}").get_json()["result"] == {"times": [2.5]}
    assert "gt(scene,0.5)" in " ".join(map(str, cmds[0]))
