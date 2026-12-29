"""Asset lifecycle, analysis failures, export safety and existing static fixes (H-02, H-05, H-07, H-09..H-11, H-15, H-16)."""
import json
import subprocess
from pathlib import Path

import pytest

from app import ai, asset_presence, config, db, ffmpeg_utils, ingest, main, media, timeline_render
from conftest import wait_job


def _asset(path, source_type="path", proxy=None, kind="video"):
    return db.ex("INSERT INTO assets(name,kind,source_type,path,proxy_path,duration_ms,has_audio) VALUES(?,?,?,?,?,?,1)",
                 ("a", kind, source_type, str(path), str(proxy) if proxy else None, 10000))


# ---- H-02 / H-16 / asset ownership ----
def test_asset_used_by_project_cannot_be_deleted(client, tmp_path):
    src = tmp_path / "v.mp4"; src.write_bytes(b"x")
    aid = _asset(src)
    db.ex("INSERT INTO projects(name,data) VALUES(?,?)", ("P", json.dumps({"clips": [{"asset": aid}], "tracks": []})))
    r = client.delete(f"/api/assets/{aid}")
    assert r.status_code == 409
    assert db.one("SELECT id FROM assets WHERE id=?", (aid,))


def test_asset_list_batches_checks_by_directory_and_detects_external_deletion(client, tmp_path, monkeypatch):
    sources = [tmp_path / f"listed_{i}.mp4" for i in range(3)]
    asset_ids = []
    for i, src in enumerate(sources):
        src.write_bytes(b"x")
        asset_ids.append(_asset(src))
    scans = []
    original_scandir = asset_presence.os.scandir

    def count_directory_scan(path="."):
        if Path(path) == tmp_path:
            scans.append(path)
        return original_scandir(path)

    monkeypatch.setattr(asset_presence.os, "scandir", count_directory_scan)
    first = client.get("/api/assets")
    first_rows = {item["id"]: item for item in first.get_json()}
    assert all(first_rows[aid]["missing"] is False for aid in asset_ids)
    assert len(scans) == 1

    sources[1].unlink()
    refreshed = client.get("/api/assets")
    refreshed_rows = {item["id"]: item for item in refreshed.get_json()}
    assert refreshed_rows[asset_ids[1]]["missing"] is True
    assert refreshed_rows[asset_ids[0]]["missing"] is False
    assert len(scans) == 2


def test_deleting_path_import_keeps_source_but_removes_owned_proxy_and_cache(client, tmp_path):
    src = tmp_path / "mine.mkv"; src.write_bytes(b"x")
    proxy = config.PROXIES / "p_test.mp4"; proxy.write_bytes(b"x")
    aid = _asset(src, "path", proxy)
    thumb = config.THUMBS / f"a{aid}.jpg"; thumb.write_bytes(b"x")
    assert client.delete(f"/api/assets/{aid}").status_code == 200
    assert src.exists(), "external user file must never be deleted"
    assert not proxy.exists()
    assert not thumb.exists()


def test_deleting_youtube_download_removes_app_owned_file(client):
    dl = config.IMPORTS / "yt_123.mp4"; dl.write_bytes(b"x")
    aid = _asset(dl, "youtube")
    assert client.delete(f"/api/assets/{aid}").status_code == 200
    assert not dl.exists()


# ---- H-07 failed import cleanup ----
def test_failed_upload_import_leaves_no_row_or_file(monkeypatch):
    up = config.IMPORTS / "123_abc.mp4"; up.write_bytes(b"x")
    monkeypatch.setattr(ingest, "probe", lambda p: (_ for _ in ()).throw(RuntimeError("bad")))
    with pytest.raises(RuntimeError):
        ingest.register_asset("n", up, "upload", None, lambda *a: None)
    assert not up.exists()
    assert db.q("SELECT id FROM assets") == []


def test_failed_path_import_never_deletes_user_source(monkeypatch, tmp_path):
    src = tmp_path / "user.mp4"; src.write_bytes(b"x")
    monkeypatch.setattr(ingest, "probe", lambda p: (_ for _ in ()).throw(RuntimeError("bad")))
    with pytest.raises(RuntimeError):
        ingest.register_asset("n", src, "path", str(src), lambda *a: None)
    assert src.exists()


def test_failed_relink_removes_uploaded_replacement(client, monkeypatch, tmp_path):
    aid = _asset(tmp_path / "gone.mp4")
    monkeypatch.setattr(ingest, "probe", lambda p: (_ for _ in ()).throw(RuntimeError("bad")))
    before = set(config.IMPORTS.iterdir())
    r = client.post(f"/api/assets/{aid}/relink", data={"file": (__import__("io").BytesIO(b"x"), "new.mp4")},
                    content_type="multipart/form-data")
    assert wait_job(r.get_json()["job_id"])["status"] == "failed"
    assert set(config.IMPORTS.iterdir()) == before


# ---- H-09 analysis failure is not cached ----
def test_failed_waveform_is_not_cached(monkeypatch, tmp_path):
    monkeypatch.setattr(media, "require_tool", lambda n: "ffmpeg")
    monkeypatch.setattr(media, "run_capture",
                        lambda cmd, text=True: subprocess.CompletedProcess(cmd, 1, b"", b"boom"))
    asset = {"id": 4242, "path": str(tmp_path / "x.mp4")}
    with pytest.raises(RuntimeError, match="forma de onda"):
        media.peaks(asset)
    assert not (config.CACHE / "peaks_4242.json").exists()


def test_waveform_built_twice_at_once_serves_the_copy_already_published(monkeypatch, tmp_path):
    # Windows refuses os.replace while another request is reading the published file: that copy is the same waveform
    out = config.CACHE / "peaks_4243.json"
    monkeypatch.setattr(media, "require_tool", lambda n: "ffmpeg")
    def ffmpeg(cmd, text=True):
        out.write_text('{"per_sec": 20, "peaks": [7]}')   # the other request publishes while this one decodes
        return subprocess.CompletedProcess(cmd, 0, b"\x00\x10" * 800, b"")
    monkeypatch.setattr(media, "run_capture", ffmpeg)
    real_replace = Path.replace
    def busy(self, target):
        if Path(target) == out:
            raise PermissionError(5, "Acceso denegado")
        return real_replace(self, target)
    monkeypatch.setattr(Path, "replace", busy)
    got = json.loads(media.peaks({"id": 4243, "path": str(tmp_path / "x.mp4")}))
    assert got["per_sec"] == 20 and got["peaks"]
    assert json.loads(out.read_text())["peaks"] == [7]
    assert not list(config.CACHE.glob(".peaks_4243.json.*.tmp"))


def test_failed_thumbnail_is_not_cached(monkeypatch):
    def fail(args, *a, **k):
        Path(args[-1]).write_bytes(b"")  # ffmpeg often leaves an empty file behind
        raise RuntimeError("FFmpeg falló")
    monkeypatch.setattr(media, "run_ffmpeg", fail)
    with pytest.raises(RuntimeError):
        media.thumb({"id": 777, "kind": "video", "proxy_path": None, "path": "x.mp4", "duration_ms": 1000})
    assert not (config.THUMBS / "a777.jpg").exists()


# ---- H-10 transcription atomicity ----
def test_transcription_replace_rolls_back_for_missing_asset():
    db.ex("INSERT INTO segments(asset_id,start_ms,end_ms,text) VALUES(5,0,1,'old')")
    with pytest.raises(RuntimeError):
        db.replace_transcription(5, [(5, 0, 1, "new", 1.0)], [], "es")
    assert [r["text"] for r in db.q("SELECT text FROM segments WHERE asset_id=5")] == ["old"]


def test_transcribe_rejects_unknown_model_and_language(client, tmp_path):
    aid = _asset(tmp_path / "v.mp4")
    assert client.post(f"/api/assets/{aid}/transcribe", json={"model": "../../evil/repo"}).status_code == 400
    assert client.post(f"/api/assets/{aid}/transcribe", json={"language": 5}).status_code == 400
    assert db.q("SELECT id FROM jobs") == []


# ---- H-11 missing tool ----
def test_missing_ffmpeg_gives_actionable_error(monkeypatch):
    monkeypatch.setattr(ffmpeg_utils, "ffbin", lambda n: None)
    with pytest.raises(RuntimeError, match="FFmpeg"):
        ffmpeg_utils.require_tool("ffmpeg")


# ---- H-05 / H-02 export ----
def test_export_with_missing_asset_fails_clearly():
    proj = {"tracks": [{"id": "v1", "kind": "video"}], "clips": [{"track": "v1", "type": "video", "asset": 9, "start": 0, "dur": 1}]}
    with pytest.raises(ValueError, match="ya no está en la biblioteca"):
        timeline_render.build_command(proj, {}, 100, 100, 30)


def test_failed_export_leaves_no_output(monkeypatch):
    def boom(proj, amap, opts, upd, out):
        Path(out).write_bytes(b"partial")
        raise RuntimeError("render failed")
    monkeypatch.setattr(main, "render_project", boom)
    before = set(config.EXPORTS.iterdir())
    with pytest.raises(RuntimeError):
        main._do_export(1, {"name": "x"}, {}, lambda *a: None)
    assert set(config.EXPORTS.iterdir()) == before
    assert db.q("SELECT id FROM exports") == []


# ---- H-15 ----
@pytest.mark.parametrize("text,hit", [("ojo con esto", True), ("un auto rojo", False), ("wait for it", True),
                                      ("nonstop", False), ("¿por qué pasó?", True), ("secretario", False)])
def test_hook_words_match_whole_words_only(text, hit):
    assert bool(ai.HOOK_PATTERN.search(text)) is hit


# ---- H-20 input validation ----
def test_sprite_rejects_non_finite_numbers(client, tmp_path):
    aid = _asset(tmp_path / "v.mp4")
    assert client.get(f"/api/assets/{aid}/sprite?start=nan").status_code == 400


def test_malformed_json_returns_400_without_internals(client, tmp_path):
    aid = _asset(tmp_path / "v.mp4")
    r = client.post(f"/api/assets/{aid}/silences", data="{bad", content_type="application/json")
    assert r.status_code == 400
    assert "Traceback" not in r.get_data(as_text=True)


def test_patch_asset_rejects_non_text_name(client, tmp_path):
    aid = _asset(tmp_path / "v.mp4")
    assert client.patch(f"/api/assets/{aid}", json={"name": {"x": 1}}).status_code == 400


def test_unknown_asset_gives_404_not_a_crash(client):
    r = client.get("/api/assets/999999/thumb")
    assert r.status_code == 404
    assert r.get_json()["error"] == "Medio no encontrado"
