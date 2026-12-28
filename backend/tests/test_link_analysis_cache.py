"""A second "AI clips from a link" run on the same video reuses the saved analysis: no audio download, no Whisper."""
import json

import pytest

from app import ai, db, ingest, link_cache, main
from conftest import wait_job

URL = "https://www.youtube.com/watch?v=cAcHeCaChE1"


@pytest.fixture
def source(monkeypatch, tmp_path):
    calls = {"download": 0, "transcribe": 0}
    monkeypatch.setattr(link_cache, "DIR", tmp_path / "links")

    def download(*a, **k):
        calls["download"] += 1
        return {"title": "Charla", "duration": 600, "heatmap": [{"start_time": 0, "end_time": 10, "value": 1}]}, tmp_path / "a.m4a"
    monkeypatch.setattr(ingest, "yt_download_audio_temp", download)
    monkeypatch.setattr(ingest, "register_temporary_asset", lambda name, src, url: (
        db.ex("INSERT INTO assets(name,kind,source_type,path,duration_ms) VALUES(?,?,?,?,?)",
              (name, "audio", "youtube_clip_temp", str(src), 600000)), {}))

    def transcribe(aid, *a, **k):
        calls["transcribe"] += 1
        db.replace_transcription(aid, [(aid, i * 5000, (i + 1) * 5000, f"Idea número {i} del video.", .9) for i in range(120)],
                                 [(aid, i * 5000, i * 5000 + 400, "Idea", .8) for i in range(120)], "es")
    monkeypatch.setattr(ai, "transcribe", transcribe)
    seen = []
    monkeypatch.setattr(main, "_materialize_youtube_ranges",
                        lambda url, info, ranges, *a, **k: seen.append(info) or {"clips": ranges, "warning": None})
    return calls, seen


def _run(client, **body):
    r = client.post("/api/youtube/clips/ai", json={"url": URL, "count": 3, "duration": 30, **body})
    assert r.status_code == 200, r.get_json()
    row = wait_job(r.get_json()["job_id"], timeout=60)
    assert row["status"] == "done", row
    return json.loads(row["result"])["clips"]


def test_same_link_twice_downloads_and_transcribes_once(client, source):
    calls, seen = source
    first = _run(client, language="es")
    second = _run(client, language="es")
    assert calls == {"download": 1, "transcribe": 1}
    assert [(c["start_ms"], c["end_ms"], c["title"]) for c in second] == [(c["start_ms"], c["end_ms"], c["title"]) for c in first]
    assert seen[1]["title"] == "Charla" and seen[1]["duration"] == 600 and seen[1]["heatmap"] == seen[0]["heatmap"]


def test_other_lengths_reuse_the_analysis_too(client, source):
    calls, _ = source
    _run(client, language="es")
    clips = _run(client, language="es", lengths=[{"count": 2, "seconds": 20}])
    assert calls["transcribe"] == 1 and len(clips) == 2


def test_another_language_or_model_analyzes_again(client, source):
    calls, _ = source
    _run(client, language="es")
    _run(client, language="en")
    _run(client, language="es", model="small")
    assert calls["transcribe"] == 3


def test_hidden_cache_asset_is_removed_after_the_job(client, source):
    _run(client, language="es")
    _run(client, language="es")
    assert db.q("SELECT id FROM assets WHERE source_type='youtube_clip_temp'") == []


def test_a_damaged_cache_file_is_ignored(client, source):
    calls, _ = source
    _run(client, language="es")
    for f in link_cache.DIR.glob("*.json"):
        f.write_text("{not json", "utf-8")
    _run(client, language="es")
    assert calls["transcribe"] == 2


def test_only_the_newest_analyses_are_kept(source, monkeypatch):
    monkeypatch.setattr(link_cache, "KEEP", 3)
    for i in range(5):
        link_cache.save(f"https://youtu.be/{i:011d}", "es", "base", {"info": {}, "duration_ms": 1,
                        "segments": [[0, 1, "a", 1]], "words": [], "language": "es"})
    assert len(list(link_cache.DIR.glob("*.json"))) == 3
    assert link_cache.load("https://youtu.be/00000000004", "es", "base") is not None
