"""Strong moments (shouts, laughs, hits) for the auto zoom (clip-tools S1)."""
import subprocess

import numpy as np
import pytest

from app import db, peaks
from app.ffmpeg_utils import ffbin


def _wav(path, seconds, bursts=(), level=0.02, burst_level=0.6):
    rng = np.random.default_rng(7)
    sr = 16000
    x = rng.normal(0, level, int(seconds * sr)).astype(np.float32)
    for t in bursts:                                  # 0.4 s of a loud tone: a shout / a hit
        a = int(t * sr)
        n = int(0.4 * sr)
        x[a:a + n] += burst_level * np.sin(np.linspace(0, 2 * np.pi * 300 * 0.4, n)).astype(np.float32)
    raw = path.with_suffix(".f32")
    x.tofile(raw)
    subprocess.run([ffbin("ffmpeg"), "-y", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", str(raw), str(path)], check=True)
    return path


def test_two_loud_bursts_give_two_moments(tmp_path):
    p = _wav(tmp_path / "two.wav", 12, bursts=(3.0, 8.0))
    got = peaks.strong_moments(p, 0, 12)
    assert len(got) == 2 and got[0] == pytest.approx(3.2, abs=0.35) and got[1] == pytest.approx(8.2, abs=0.35), got


def test_times_are_in_source_seconds_for_a_range(tmp_path):
    p = _wav(tmp_path / "range.wav", 12, bursts=(3.0, 8.0))
    got = peaks.strong_moments(p, 5, 12)
    assert len(got) == 1 and got[0] == pytest.approx(8.2, abs=0.35), got


def test_steady_sound_or_silence_has_no_strong_moments(tmp_path):
    assert peaks.strong_moments(_wav(tmp_path / "steady.wav", 10, level=0.3), 0, 10) == []
    assert peaks.strong_moments(_wav(tmp_path / "quiet.wav", 10, level=0.0), 0, 10) == []


def test_moments_keep_a_gap_and_respect_the_limit(tmp_path):
    p = _wav(tmp_path / "many.wav", 20, bursts=(2.0, 2.8, 6.0, 10.0, 14.0, 18.0))
    got = peaks.strong_moments(p, 0, 20, max_count=3)
    assert len(got) == 3 and all(b - a >= peaks.MIN_GAP_S for a, b in zip(got, got[1:])), got


def _asset(path, dur_ms=12000, has_audio=1):
    return db.ex("INSERT INTO assets(name,kind,source_type,path,duration_ms,has_audio) VALUES(?,?,?,?,?,?)",
                 ("a.wav", "video", "path", str(path), dur_ms, has_audio))


def test_route_returns_the_moments(client, tmp_path):
    aid = _asset(_wav(tmp_path / "r.wav", 12, bursts=(3.0, 8.0)))
    r = client.post(f"/api/assets/{aid}/strong-moments", json={"start": 0, "end": 12})
    assert r.status_code == 200
    m = r.get_json()["moments"]
    assert len(m) == 2


def test_route_without_audio_says_so(client, tmp_path):
    aid = _asset(tmp_path / "none.mp4", has_audio=0)
    r = client.post(f"/api/assets/{aid}/strong-moments", json={"start": 0, "end": 12})
    assert r.status_code == 400 and "audio" in r.get_json()["error"].lower()


@pytest.mark.parametrize("body", [{"start": -1, "end": 5}, {"start": 5, "end": 5}, {"start": "x", "end": 5}])
def test_route_rejects_bad_ranges(client, tmp_path, body):
    aid = _asset(_wav(tmp_path / "b.wav", 3))
    assert client.post(f"/api/assets/{aid}/strong-moments", json=body).status_code == 400
