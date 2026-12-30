"""Several clip lengths in one "clips from a link" AI request. Download and transcription are faked; the route,
the job and the picker are real."""
import json

import pytest

from app import ai, db, ingest, main
from conftest import wait_job

URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


@pytest.fixture
def fake_source(monkeypatch, tmp_path):
    """A ten-minute talk of 5 s sentences; returns nothing, only replaces the network and Whisper boundaries."""
    monkeypatch.setattr(ingest, "yt_download_audio_temp", lambda *a, **k: ({"title": "Charla"}, tmp_path / "a.m4a"))
    monkeypatch.setattr(ingest, "register_temporary_asset", lambda name, src, url: (
        db.ex("INSERT INTO assets(name,kind,source_type,path,duration_ms) VALUES(?,?,?,?,?)",
              (name, "audio", "temp", str(src), 600000)), {}))
    monkeypatch.setattr(ingest, "delete_temporary_asset", lambda aid: None)

    def transcribe(aid, *a, **k):
        for i in range(120):
            db.ex("INSERT INTO segments(asset_id,start_ms,end_ms,text,confidence) VALUES(?,?,?,?,?)",
                  (aid, i * 5000, (i + 1) * 5000, f"Esta es la idea número {i} del video.", .9))
    monkeypatch.setattr(ai, "transcribe", transcribe)
    monkeypatch.setattr(main, "_materialize_youtube_ranges",
                        lambda url, info, ranges, *a, **k: {"clips": ranges, "warning": None})


def _run(client, **body):
    r = client.post("/api/youtube/clips/ai", json={"url": URL, **body})
    assert r.status_code == 200, r.get_json()
    row = wait_job(r.get_json()["job_id"], timeout=60)
    assert row["status"] == "done", row
    return json.loads(row["result"])["clips"]


def _seconds(clip):
    return (clip["end_ms"] - clip["start_ms"]) / 1000


def _assert_no_overlap(clips):
    ordered = sorted(clips, key=lambda c: c["start_ms"])
    assert all(a["end_ms"] <= b["start_ms"] for a, b in zip(ordered, ordered[1:])), ordered


def test_each_length_gets_its_own_count_without_overlap(client, fake_source):
    clips = _run(client, lengths=[{"count": 2, "seconds": 20}, {"count": 1, "seconds": 35},
                                  {"count": 1, "seconds": 40}, {"count": 1, "seconds": 60}])
    lengths = sorted(_seconds(c) for c in clips)
    assert lengths == pytest.approx([20, 20, 35, 40, 60], abs=1)
    _assert_no_overlap(clips)


@pytest.mark.parametrize("info_seconds", [600, 599])    # YouTube reports whole seconds, sometimes under the real length
def test_a_clip_at_the_very_end_stays_inside_the_video(client, fake_source, monkeypatch, info_seconds):
    """Regression: the 200 ms tail added after the last sentence went past the end and the whole job was rejected."""
    def transcribe(aid, *a, **k):
        for i in range(111, 120):
            db.ex("INSERT INTO segments(asset_id,start_ms,end_ms,text,confidence) VALUES(?,?,?,?,?)",
                  (aid, i * 5000, (i + 1) * 5000, f"Esta es la idea número {i} del video.", .9))
    monkeypatch.setattr(ai, "transcribe", transcribe)
    monkeypatch.setattr(ingest, "yt_download_audio_temp", lambda *a, **k: ({"title": "Charla", "duration": info_seconds}, "a.m4a"))
    monkeypatch.setattr(main.link_cache, "load", lambda *a: None)      # not the analysis another test saved
    monkeypatch.setattr(main.link_cache, "save", lambda *a: None)
    clips = _run(client, count=1, duration=45)
    assert len(clips) == 1 and clips[0]["end_ms"] == info_seconds * 1000


def test_longer_lengths_are_picked_first(client, fake_source, monkeypatch):
    real, order = ai.pick_clips, []

    def spy(segs, count, tmin, tmax, avoid=(), heatmap=None):
        order.append((count, tmin, tmax, len(avoid)))
        return real(segs, count, tmin, tmax, avoid, heatmap=heatmap)
    monkeypatch.setattr(ai, "pick_clips", spy)
    _run(client, lengths=[{"count": 2, "seconds": 20}, {"count": 1, "seconds": 60}])
    assert order == [(1, 59, 61, 0), (2, 19, 21, 1)]


def test_old_count_and_duration_request_still_works(client, fake_source):
    clips = _run(client, count=3, duration=30)
    assert [_seconds(c) for c in clips] == pytest.approx([30, 30, 30], abs=1)
    _assert_no_overlap(clips)


@pytest.mark.parametrize("lengths,message", [
    ([], "duración"),
    ("20", "duración"),
    ([20], "duración"),
    ([{"count": 0, "seconds": 20}], "Elegí entre 1 y 20"),
    ([{"count": 1.5, "seconds": 20}], "Elegí entre 1 y 20"),
    ([{"count": True, "seconds": 20}], "Elegí entre 1 y 20"),
    ([{"seconds": 20}], "Elegí entre 1 y 20"),
    ([{"count": 15, "seconds": 20}, {"count": 6, "seconds": 30}], "Elegí entre 1 y 20"),
    ([{"count": 1, "seconds": 4}], "entre 5 segundos y 30 minutos"),
    ([{"count": 1, "seconds": 1801}], "entre 5 segundos y 30 minutos"),
    ([{"count": 1, "seconds": True}], "entre 5 segundos y 30 minutos"),
    ([{"count": 1, "seconds": "abc"}], ""),
    ([{"count": 1}], "entre 5 segundos y 30 minutos"),
])
def test_invalid_lengths_are_rejected(client, monkeypatch, lengths, message):
    started = []
    monkeypatch.setattr(main, "_youtube_ai_job", lambda *a, **k: started.append(a))
    r = client.post("/api/youtube/clips/ai", json={"url": URL, "lengths": lengths})
    assert r.status_code == 400, r.get_json()
    assert message in r.get_json()["error"] and not started
