"""Timeline context menu backend: freeze-frame extraction and audio range export."""
import json
import subprocess
from pathlib import Path

import pytest

from app import db, main
from app.ffmpeg_utils import ffbin
from conftest import wait_job


@pytest.fixture
def video_asset(tmp_path):
    ff = ffbin("ffmpeg")
    if not ff:
        pytest.skip("ffmpeg not available")
    src = tmp_path / "clip.mp4"
    subprocess.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=15:duration=4",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=4", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(src)], check=True)
    return db.ex("INSERT INTO assets(name,kind,source_type,path,duration_ms,width,height,fps,has_audio) VALUES(?,?,?,?,?,?,?,?,1)",
                 ("clip.mp4", "video", "path", str(src), 4000, 160, 90, 15))


def _duration(path):
    out = subprocess.run([ffbin("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(json.loads(out)["format"]["duration"])


def _export(client, aid, body):
    r = client.post(f"/api/assets/{aid}/audio-range", json=body)
    assert r.status_code == 200, r.get_data(as_text=True)
    job = wait_job(r.get_json()["job_id"], timeout=30)
    assert job["status"] == "done", job
    return json.loads(job["result"])


# ---- freeze frame ----
def test_frame_becomes_an_image_asset(client, video_asset):
    r = client.post(f"/api/assets/{video_asset}/frame", json={"t": 1.5})
    assert r.status_code == 201
    asset = db.one("SELECT * FROM assets WHERE id=?", (r.get_json()["asset_id"],))
    assert asset["kind"] == "image" and Path(asset["path"]).suffix == ".png" and Path(asset["path"]).is_file()
    assert (asset["width"], asset["height"]) == (160, 90)
    assert "Fotograma" in asset["name"]


def test_frame_at_the_very_end_still_works(client, video_asset):
    assert client.post(f"/api/assets/{video_asset}/frame", json={"t": 4.0}).status_code == 201


@pytest.mark.parametrize("t", [-1, 99, "abc", None, True, float("nan")])
def test_frame_rejects_bad_time(client, video_asset, t):
    r = client.post(f"/api/assets/{video_asset}/frame", json={"t": t})
    assert r.status_code == 400 and r.get_json()["error"]


def test_frame_unknown_asset(client):
    assert client.post("/api/assets/9999/frame", json={"t": 1}).status_code == 404


def test_frame_rejects_non_video_asset(client, tmp_path):
    f = tmp_path / "a.wav"; f.write_bytes(b"x")
    aid = db.ex("INSERT INTO assets(name,kind,source_type,path,duration_ms,has_audio) VALUES('a','audio','path',?,1000,1)", (str(f),))
    assert client.post(f"/api/assets/{aid}/frame", json={"t": .1}).status_code == 400


# ---- audio range ----
def test_audio_range_is_exported_with_expected_duration(client, video_asset):
    res = _export(client, video_asset, {"in": 1, "dur": 2, "speed": 1})
    assert abs(_duration(main.AUDIO_RANGES / f"{res['token']}.m4a") - 2) < .2
    assert res["name"] == "clip.m4a"


def test_audio_range_speed_two_halves_the_duration(client, video_asset):
    res = _export(client, video_asset, {"in": 0, "dur": 4, "speed": 2})
    assert abs(_duration(main.AUDIO_RANGES / f"{res['token']}.m4a") - 2) < .25


def test_audio_range_speed_four_uses_a_chain(client, video_asset):
    res = _export(client, video_asset, {"in": 0, "dur": 4, "speed": 4})
    assert abs(_duration(main.AUDIO_RANGES / f"{res['token']}.m4a") - 1) < .25


def test_audio_range_clamps_extreme_speeds(client, video_asset):
    res = _export(client, video_asset, {"in": 0, "dur": 4, "speed": 8})      # clamped to 4x
    assert abs(_duration(main.AUDIO_RANGES / f"{res['token']}.m4a") - 1) < .25


def test_atempo_chain_keeps_each_filter_in_range():
    assert main._atempo_chain(1) == ""
    assert main._atempo_chain(4) == "atempo=2.000000,atempo=2.000000"
    assert main._atempo_chain(.25) == "atempo=0.500000,atempo=0.500000"
    assert main._atempo_chain(9) == main._atempo_chain(4)


@pytest.mark.parametrize("body", [
    {"in": -1, "dur": 1}, {"in": 0, "dur": 0.01}, {"in": 3.5, "dur": 2}, {"in": "x", "dur": 1},
    {"in": 0, "dur": 1, "speed": 0}, {"in": 0, "dur": 1, "speed": -2}, {"dur": 1}, {"in": 0},
])
def test_audio_range_rejects_bad_numbers(client, video_asset, body):
    r = client.post(f"/api/assets/{video_asset}/audio-range", json=body)
    assert r.status_code == 400 and r.get_json()["error"]


def test_audio_range_unknown_asset_and_silent_video(client, tmp_path):
    assert client.post("/api/assets/9999/audio-range", json={"in": 0, "dur": 1}).status_code == 404
    f = tmp_path / "s.mp4"; f.write_bytes(b"x")
    aid = db.ex("INSERT INTO assets(name,kind,source_type,path,duration_ms,has_audio) VALUES('s','video','path',?,5000,0)", (str(f),))
    assert client.post(f"/api/assets/{aid}/audio-range", json={"in": 0, "dur": 1}).status_code == 400


def test_download_sends_an_attachment_named_after_the_asset(client, video_asset):
    res = _export(client, video_asset, {"in": 0, "dur": 1})
    r = client.get(f"/api/audio-ranges/{res['token']}/download")
    assert r.status_code == 200
    assert "attachment" in r.headers["Content-Disposition"] and "clip.m4a" in r.headers["Content-Disposition"]
    assert len(r.data) > 500


@pytest.mark.parametrize("token", ["0" * 32, "not-a-token", "..%2Fx"])
def test_download_unknown_token_is_404(client, token):
    assert client.get(f"/api/audio-ranges/{token}/download").status_code == 404


def test_old_exports_are_pruned(client, video_asset):
    import os, time
    res = _export(client, video_asset, {"in": 0, "dur": 1})
    old = main.AUDIO_RANGES / f"{res['token']}.m4a"
    os.utime(old, (time.time() - 7200, time.time() - 7200))
    main._prune_audio_ranges()
    assert not old.exists()
