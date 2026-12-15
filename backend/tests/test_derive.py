"""Reverse (S3) and stabilize (S7): chunk planning, vidstab detection, the endpoints' validation and real FFmpeg results."""
import subprocess
from pathlib import Path

import pytest

from app import derive, main
from app.db import one, q
from app.ffmpeg_utils import ffbin, probe
from conftest import wait_job

ffmpeg_missing = pytest.mark.skipif(not ffbin("ffmpeg"), reason="FFmpeg not available")
THIS_FILE = str(Path(__file__).resolve())


def _asset(path=THIS_FILE, kind="video", duration_ms=10000, has_audio=1, name="clip.mp4"):
    return main.ex("INSERT INTO assets(name,kind,source_type,path,duration_ms,width,height,fps,has_audio) VALUES(?,?,?,?,?,?,?,?,?)",
                   (name, kind, "upload", path, duration_ms, 160, 90, 30, has_audio))


# ---- chunk planning ----

def test_chunks_cover_the_range_without_gaps_or_overlap():
    chunks = derive.plan_chunks(1.0, 13.5, 5.0)
    assert chunks == [(1.0, 6.0), (6.0, 11.0), (11.0, 13.5)]


def test_a_tiny_remainder_joins_the_previous_chunk():
    assert derive.plan_chunks(0, 5.2, 5.0) == [(0, 5.2)]
    assert derive.plan_chunks(0, 5.6, 5.0) == [(0, 5.0), (5.0, 5.6)]


def test_a_short_range_is_one_chunk_and_an_empty_one_has_none():
    assert derive.plan_chunks(2, 3.5, 5.0) == [(2, 3.5)]
    assert derive.plan_chunks(2, 2, 5.0) == []


def test_chunk_length_shrinks_for_big_frames_to_bound_memory():
    assert derive.chunk_seconds(1280, 720, 30) == 5.0
    big = derive.chunk_seconds(3840, 2160, 60)
    assert 1.0 <= big < 2.0
    assert derive.chunk_seconds(7680, 4320, 60) == 1.0


# ---- vidstab detection ----

FILTERS_WITH = " ... vidstabdetect     V->V  Extract relative transformations\n ... vidstabtransform  V->V  Transform the frames\n ... deshake  V->V"
FILTERS_WITHOUT = " ... deshake  V->V  Stabilize shaky video\n ... scale V->V"


def test_vidstab_is_detected_from_the_filter_list(monkeypatch):
    derive.vidstab_available.cache_clear()
    monkeypatch.setattr(derive, "_filters_output", lambda: FILTERS_WITH)
    assert derive.vidstab_available() is True
    derive.vidstab_available.cache_clear()
    monkeypatch.setattr(derive, "_filters_output", lambda: FILTERS_WITHOUT)
    assert derive.vidstab_available() is False
    derive.vidstab_available.cache_clear()
    monkeypatch.setattr(derive, "_filters_output", lambda: " ... vidstabdetect V->V")           # transform missing: not usable
    assert derive.vidstab_available() is False
    derive.vidstab_available.cache_clear()


def test_stabilize_uses_two_vidstab_passes_when_available_and_deshake_otherwise():
    two = derive.stabilize_filters("normal", vidstab=True)
    assert len(two) == 2 and two[0].startswith("vidstabdetect=") and two[1].startswith("vidstabtransform=")
    assert "result=transforms.trf" in two[0] and "input=transforms.trf" in two[1]
    one_pass = derive.stabilize_filters("normal", vidstab=False)
    assert len(one_pass) == 1 and one_pass[0].startswith("deshake=")


def test_strength_levels_map_to_increasing_smoothing():
    def smoothing(level):
        return int(derive.stabilize_filters(level, vidstab=True)[1].split("smoothing=")[1].split(":")[0])

    assert smoothing("suave") < smoothing("normal") < smoothing("fuerte")
    radius = [int(derive.stabilize_filters(k, vidstab=False)[0].split("rx=")[1].split(":")[0]) for k in ("suave", "normal", "fuerte")]
    assert radius == sorted(radius) and len(set(radius)) == 3 and max(radius) <= 64
    with pytest.raises(ValueError):
        derive.stabilize_filters("extreme", vidstab=True)


# ---- endpoints ----

@pytest.mark.parametrize("route", ["reverse", "stabilize"])
def test_unknown_asset_is_404(client, route):
    assert client.post(f"/api/assets/999/{route}", json={"start": 0, "end": 2, "strength": "normal"}).status_code == 404


@pytest.mark.parametrize("route", ["reverse", "stabilize"])
@pytest.mark.parametrize("body", [
    {"start": -1, "end": 2}, {"start": 3, "end": 2}, {"start": 2, "end": 2}, {"start": 0, "end": 99}, {"start": "a", "end": 2},
    {"start": 0, "end": float("nan")}, {"start": None, "end": 2}, {"end": 2}, {"start": 0}, {"start": True, "end": 2},
    {"start": 0, "end": 0.05}, [1, 2],
])
def test_a_bad_range_is_400(client, route, body):
    aid = _asset()
    r = client.post(f"/api/assets/{aid}/{route}", json={**body, "strength": "normal"} if isinstance(body, dict) else body)
    assert r.status_code == 400, r.get_json()
    assert one("SELECT COUNT(*) n FROM jobs")["n"] == 0


def test_a_bad_strength_is_400(client):
    aid = _asset()
    for strength in ("extreme", 3, None, "", ["normal"]):
        r = client.post(f"/api/assets/{aid}/stabilize", json={"start": 0, "end": 2, "strength": strength})
        assert r.status_code == 400, strength
    assert client.post(f"/api/assets/{aid}/stabilize", json={"start": 0, "end": 2}).status_code == 400
    assert one("SELECT COUNT(*) n FROM jobs")["n"] == 0


def test_stabilize_refuses_media_without_video(client):
    audio = _asset(kind="audio", name="voz.mp3")
    image = _asset(kind="image", name="foto.png")
    for aid in (audio, image):
        r = client.post(f"/api/assets/{aid}/stabilize", json={"start": 0, "end": 2, "strength": "normal"})
        assert r.status_code == 400 and "video" in r.get_json()["error"].lower()


def test_reverse_refuses_images_and_missing_files(client, tmp_path):
    image = _asset(kind="image", name="foto.png")
    assert client.post(f"/api/assets/{image}/reverse", json={"start": 0, "end": 2}).status_code == 400
    gone = _asset(path=str(tmp_path / "gone.mp4"))
    assert client.post(f"/api/assets/{gone}/reverse", json={"start": 0, "end": 2}).status_code == 404
    assert client.post(f"/api/assets/{gone}/stabilize", json={"start": 0, "end": 2, "strength": "normal"}).status_code == 404


def test_a_valid_request_starts_a_job(client, monkeypatch):
    aid = _asset()
    seen = {}

    def fake(upd, *a, **kw):
        seen["args"] = a
        return {"asset_id": 77}

    monkeypatch.setattr(derive, "reverse_asset", fake)
    jid = client.post(f"/api/assets/{aid}/reverse", json={"start": 1, "end": 3}).get_json()["job_id"]
    row = wait_job(jid)
    assert row["status"] == "done", row
    assert row["type"] == "reverse"
    assert seen["args"][1:3] == (1.0, 3.0)


# ---- real FFmpeg ----

def _counter_video(path, seconds=6, audio=True):
    """160x90, 30 fps: frame N is painted as an 8-band binary counter, so any frame can be told apart after lossy encoding."""
    cmd = [ffbin("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i",
           f"color=c=black:s=160x90:r=30:d={seconds},geq=lum='if(bitand(floor(N/pow(2,floor(X/20))),1),235,16)':cb=128:cr=128"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    cmd += ["-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p"] + (["-c:a", "aac", "-shortest"] if audio else []) + [str(path)]
    subprocess.run(cmd, check=True)


def _gray_frames(path, w=160, h=90):
    raw = subprocess.run([ffbin("ffmpeg"), "-v", "error", "-i", str(path), "-vf", f"scale={w}:{h}", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    size = w * h
    return [raw[i:i + size] for i in range(0, len(raw) - size + 1, size)]


def _counter(frame, w=160):
    return sum((1 << j) for j in range(8) if frame[45 * w + 20 * j + 10] > 125)


def _run_job(client, route, aid, body):
    r = client.post(f"/api/assets/{aid}/{route}", json=body)
    assert r.status_code == 200, r.get_json()
    row = wait_job(r.get_json()["job_id"], timeout=120)
    assert row["status"] == "done", row
    import json
    return json.loads(row["result"])["asset_id"]


@ffmpeg_missing
def test_reverse_plays_the_frames_backwards_across_chunks(client, tmp_path):
    src = tmp_path / "count.mp4"
    _counter_video(src)
    aid = _asset(path=str(src), duration_ms=6000, name="count.mp4")
    new = _run_job(client, "reverse", aid, {"start": 0, "end": 6})
    row = one("SELECT * FROM assets WHERE id=?", (new,))
    assert row["source_type"] == "processed" and row["name"] == "count (al revés)" and row["kind"] == "video"
    assert row["has_audio"] == 1
    original = [_counter(f) for f in _gray_frames(src)]
    reversed_ = [_counter(f) for f in _gray_frames(row["path"])]
    assert len(original) == 180 and abs(len(reversed_) - 180) <= 1
    assert reversed_[0] == original[-1]                             # first output frame is the last input frame
    assert reversed_[149] == original[180 - 1 - 149] and reversed_[150] == original[180 - 1 - 150]     # across the 5 s chunk boundary
    assert reversed_[-1] in (original[0], original[1])
    assert probe(row["path"])["duration_ms"] == pytest.approx(probe(src)["duration_ms"], abs=80)


@ffmpeg_missing
def test_reverse_of_a_sub_range_has_that_range_only(client, tmp_path):
    src = tmp_path / "count.mp4"
    _counter_video(src, audio=False)
    aid = _asset(path=str(src), duration_ms=6000, has_audio=0, name="count.mp4")
    new = _run_job(client, "reverse", aid, {"start": 1, "end": 2})
    frames = [_counter(f) for f in _gray_frames(one("SELECT path FROM assets WHERE id=?", (new,))["path"])]
    assert frames[0] == 59 and frames[-1] in (30, 31) and len(frames) in (29, 30, 31)


def _shaky_video(path, seconds=3):
    """A static textured picture seen through a crop that jitters like a handheld camera."""
    cmd = [ffbin("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i",
           f"nullsrc=s=320x180:r=30:d={seconds},format=gray,geq=lum='128+50*sin(X/4.0)*sin(Y/5.0)+40*sin((X+Y)/11.0)',"
           "crop=w=288:h=160:x='16+12*sin(n*1.7)+7*sin(n*2.9+1)':y='10+8*sin(n*2.3+2)+5*sin(n*3.7)',format=yuv420p",
           "-c:v", "libx264", "-crf", "12", str(path)]
    subprocess.run(cmd, check=True)


def _motion(path):
    frames = _gray_frames(path, 144, 80)
    total = sum(sum(abs(a - b) for a, b in zip(f1, f2)) / len(f1) for f1, f2 in zip(frames, frames[1:]))
    return total / (len(frames) - 1)


@ffmpeg_missing
@pytest.mark.parametrize("vidstab", [True, False])
def test_stabilize_reduces_the_frame_to_frame_motion(client, tmp_path, monkeypatch, vidstab):
    if vidstab and not derive.vidstab_available():
        pytest.skip("this FFmpeg has no vidstab")
    derive.vidstab_available.cache_clear()
    monkeypatch.setattr(derive, "vidstab_available", lambda: vidstab)
    src = tmp_path / "shaky.mp4"
    _shaky_video(src)
    aid = _asset(path=str(src), duration_ms=3000, has_audio=0, name="shaky.mp4")
    new = _run_job(client, "stabilize", aid, {"start": 0, "end": 3, "strength": "fuerte"})
    row = one("SELECT * FROM assets WHERE id=?", (new,))
    assert row["source_type"] == "processed" and row["name"] == "shaky (estabilizado)" and row["kind"] == "video"
    assert probe(row["path"])["duration_ms"] == pytest.approx(3000, abs=100)
    before, after = _motion(src), _motion(row["path"])
    assert after < before * (0.7 if vidstab else 0.8), (before, after)


def test_deleting_a_processed_asset_removes_its_file(client):
    """Reverse/stabilize outputs live in IMPORTS and belong to the app: deleting the asset deletes the file."""
    from app import db
    from app.config import IMPORTS
    IMPORTS.mkdir(parents=True, exist_ok=True)
    f = IMPORTS / "reverse_probe.mp4"
    f.write_bytes(b"x")
    aid = db.ex("INSERT INTO assets(name,kind,source_type,path,duration_ms,has_audio) VALUES(?,?,?,?,?,?)",
                ("probe (al revés)", "video", "processed", str(f), 1000, 0))
    assert client.delete(f"/api/assets/{aid}").status_code == 200
    assert not f.exists()


def test_startup_cleanup_removes_abandoned_work_dirs():
    """A job killed mid-way (power cut, task manager) leaves TEMP/derive/<uuid>; the next start removes it."""
    leftover = derive.WORK / "abandoned"
    leftover.mkdir(parents=True, exist_ok=True)
    (leftover / "chunk_000.mp4").write_bytes(b"x")
    derive.cleanup_work()
    assert not leftover.exists()
