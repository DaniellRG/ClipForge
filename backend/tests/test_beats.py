"""Beat detection (S4): tempo and beat times from a synthetic click track, cache, and the asset endpoint."""
import shutil
import subprocess

import numpy as np
import pytest

from app import beats, db
from conftest import wait_job

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not available")


def _click_track(path, bpm, seconds=12, offset=0.3):
    """Short noise bursts on every beat over a quiet bed; returns the exact beat times."""
    period = 60.0 / bpm
    times = [offset + i * period for i in range(int((seconds - offset) / period))]
    expr = "+".join(f"0.9*between(t,{t:.4f},{t + 0.03:.4f})*sin(2*PI*1500*t)" for t in times)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=22050:d={seconds}", "-ac", "1", str(path)], check=True)
    return times


@needs_ffmpeg
@pytest.mark.parametrize("bpm", [120, 90, 150])
def test_click_track_tempo_and_beats(tmp_path, bpm):
    wav = tmp_path / "clicks.wav"
    truth = _click_track(wav, bpm)
    res = beats.detect_file(wav)
    assert res["bpm"] is not None and abs(res["bpm"] - bpm) <= 2, res["bpm"]
    got = np.array(res["beats"])
    assert len(got) >= len(truth) - 2
    # every detected beat lands on a real click within 50 ms, and nearly every click is found
    err = [min(abs(b - t) for t in truth) for b in got]
    assert max(err) < 0.05, max(err)
    found = sum(1 for t in truth if np.min(np.abs(got - t)) < 0.05)
    assert found >= len(truth) - 2


def test_silence_and_short_audio_have_no_beats():
    assert beats.detect(np.zeros(beats.SR * 5, dtype=np.float32)) == {"bpm": None, "beats": []}
    assert beats.detect(np.zeros(100, dtype=np.float32)) == {"bpm": None, "beats": []}


def test_cache_is_keyed_by_file_and_reused(tmp_path, monkeypatch):
    f = tmp_path / "a.wav"
    f.write_bytes(b"x")
    calls = []
    monkeypatch.setattr(beats, "detect_file", lambda path, upd=None: calls.append(path) or {"bpm": 100.0, "beats": [0.5]})
    first = beats.beats_cached(tmp_path / "cache", 7, f)
    again = beats.beats_cached(tmp_path / "cache", 7, f)
    assert first == again == {"bpm": 100.0, "beats": [0.5]} and len(calls) == 1
    f.write_bytes(b"changed!")                                       # new size/mtime -> new entry
    beats.beats_cached(tmp_path / "cache", 7, f)
    assert len(calls) == 2


def _asset(path, has_audio=1, kind="audio"):
    return db.ex("INSERT INTO assets(name,kind,source_type,path,duration_ms,has_audio) VALUES(?,?,?,?,?,?)",
                 ("a", kind, "path", str(path), 12000, has_audio))


@needs_ffmpeg
def test_endpoint_runs_a_job_and_returns_bpm_and_beats(client, tmp_path):
    wav = tmp_path / "clicks.wav"
    _click_track(wav, 120)
    aid = _asset(wav)
    r = client.post(f"/api/assets/{aid}/beats", json={})
    assert r.status_code == 200
    job = wait_job(r.get_json()["job_id"], 60)
    assert job["status"] == "done", job
    import json
    res = json.loads(job["result"])
    assert abs(res["bpm"] - 120) <= 2 and len(res["beats"]) > 15


def test_endpoint_rejects_unknown_asset_and_media_without_audio(client, tmp_path):
    assert client.post("/api/assets/999/beats", json={}).status_code == 404
    f = tmp_path / "v.mp4"
    f.write_bytes(b"x")
    aid = _asset(f, has_audio=0, kind="video")
    r = client.post(f"/api/assets/{aid}/beats", json={})
    assert r.status_code == 400 and "audio" in r.get_json()["error"].lower()


def test_audio_without_rhythm_has_no_beats():
    t = np.arange(beats.SR * 40) / beats.SR
    gated = 1 - ((t > 10) & (t < 12)) - ((t > 25) & (t < 27))
    tone = (0.1 * np.sin(2 * np.pi * 440 * t) * gated).astype(np.float32)
    noise = (0.1 * np.random.default_rng(0).standard_normal(len(t))).astype(np.float32)
    assert beats.detect(tone)["beats"] == [] and beats.detect(noise)["beats"] == []


@needs_ffmpeg
@pytest.mark.parametrize("freq,seconds", [(110, 15), (220, 60), (330, 15), (440, 60), (1000, 15), (3000, 60)])
def test_steady_tone_has_no_beats(tmp_path, freq, seconds):
    """A held tone has no onsets: it must not produce a tempo or snap marks (16-bit FFmpeg tone, decoded like any media)."""
    wav = tmp_path / "tone.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=f={freq}:d={seconds}", str(wav)], check=True)
    assert beats.detect_file(wav) == {"bpm": None, "beats": []}
