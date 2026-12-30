"""Built-in sound effects synthesized locally with FFmpeg (creator-tools S7)."""
import array
import wave
from pathlib import Path

import pytest

from app import db

NAMES = ["whoosh", "pop", "click", "swoosh", "ding", "impact", "laser", "static",
         "boing", "fail", "panic", "crickets"]


@pytest.fixture(autouse=True)
def clean_sfx_assets():
    db.ex("DELETE FROM assets WHERE source_type='sfx'")
    yield


def _peak(path):
    with wave.open(str(path), "rb") as w:
        assert w.getsampwidth() == 2
        samples = array.array("h", w.readframes(w.getnframes()))
    return max(abs(s) for s in samples)


def test_lists_the_library_with_spanish_labels(client):
    rows = client.get("/api/sfx").get_json()
    assert [r["name"] for r in rows] == NAMES
    assert all(isinstance(r["label"], str) and r["label"] for r in rows)


@pytest.mark.parametrize("name", NAMES)
def test_each_effect_becomes_a_short_audible_audio_asset(client, name):
    r = client.post(f"/api/sfx/{name}")
    assert r.status_code == 201
    aid = r.get_json()["asset_id"]
    asset = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    assert asset["kind"] == "audio" and asset["source_type"] == "sfx" and asset["source_url"] == f"sfx:{name}"
    assert 20 <= asset["duration_ms"] <= 2000
    assert Path(asset["path"]).is_file()
    assert _peak(asset["path"]) > 3000


def test_the_same_effect_is_reused_instead_of_duplicated(client):
    first = client.post("/api/sfx/pop").get_json()["asset_id"]
    again = client.post("/api/sfx/pop")
    assert again.status_code == 200 and again.get_json()["asset_id"] == first
    assert db.one("SELECT COUNT(*) AS n FROM assets WHERE source_type='sfx'")["n"] == 1


def test_a_deleted_effect_is_created_again(client):
    first = client.post("/api/sfx/ding").get_json()["asset_id"]
    assert client.delete(f"/api/assets/{first}").status_code in (200, 204)
    r = client.post("/api/sfx/ding")
    assert r.status_code == 201 and r.get_json()["asset_id"] != first


def test_unknown_effect_is_rejected(client):
    r = client.post("/api/sfx/explosion")
    assert r.status_code == 404
    assert r.get_json()["error"] == "Ese efecto no existe."


def test_desktop_download_preserves_previous_files(client, tmp_path, monkeypatch):
    from app import main
    monkeypatch.setattr(main, "EXPORTS", tmp_path)
    url = "/api/sfx/boing/download"
    assert client.post(url).status_code == 404
    monkeypatch.setitem(main.app.config, "EXISTING_DESKTOP_INSTALL", False)
    assert client.post("/api/sfx/unknown/download").status_code == 404
    files = []
    for _ in range(2):
        result = client.post(url)
        assert result.status_code == 201
        data = result.get_json()
        target = tmp_path / data["filename"]
        assert target.suffix == ".wav" and _peak(target) > 3000
        assert target.read_bytes() == client.get(f"/api/assets/{data['asset_id']}/media").data
        files.append(target)
    assert files[0] != files[1] and all(p.exists() for p in files)


def test_a_failure_while_registering_is_not_reported_as_an_unknown_effect(client, monkeypatch):
    from app import ingest
    def boom(*a, **k):
        raise KeyError("duration_ms")
    monkeypatch.setattr(ingest, "register_asset", boom)
    r = client.post("/api/sfx/pop")
    assert r.status_code == 500
