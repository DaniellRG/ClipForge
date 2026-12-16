"""Regression tests for the 2026-12 audit: missing files, malformed bodies, preview/export contention, caches and housekeeping."""
import io
import os
import threading
import time
from pathlib import Path

import pytest
from werkzeug.datastructures import FileStorage

from app import config, db, jobs, main, media, timeline_render
from conftest import wait_job


def _asset(path, kind="video", proxy=None):
    return db.ex("INSERT INTO assets(name,kind,source_type,path,proxy_path,duration_ms,has_audio) VALUES(?,?,?,?,?,?,1)",
                 ("a", kind, "path", str(path), str(proxy) if proxy else None, 10000))


# ---- bug 2: media routes with a missing source file ----
@pytest.mark.parametrize("route", ["thumb", "sprite", "peaks"])
def test_media_routes_answer_404_when_the_source_file_is_gone(client, tmp_path, route):
    aid = _asset(tmp_path / "gone.mp4")
    r = client.get(f"/api/assets/{aid}/{route}")
    assert r.status_code == 404
    assert r.get_json()["error"] == "El archivo ya no existe en disco"


def test_image_thumb_answers_404_when_the_image_is_gone(client, tmp_path):
    aid = _asset(tmp_path / "gone.png", kind="image")
    r = client.get(f"/api/assets/{aid}/thumb")
    assert r.status_code == 404
    assert r.get_json()["error"] == "El archivo ya no existe en disco"


def test_cached_thumb_is_still_served_without_the_source(client, tmp_path):
    aid = _asset(tmp_path / "gone.mp4")
    cached = config.THUMBS / f"a{aid}.jpg"
    cached.write_bytes(b"jpg")
    try:
        r = client.get(f"/api/assets/{aid}/thumb")
        assert r.status_code == 200 and r.data == b"jpg"
        r.close()
    finally:
        cached.unlink(missing_ok=True)


# ---- bug 3 and 4: exports whose file is missing or in use ----
def _export_row(path):
    return db.ex("INSERT INTO exports(project_id,name,file_path) VALUES(1,'x.mp4',?)", (str(path),))


@pytest.mark.parametrize("route", ["download", "stream"])
def test_missing_export_file_answers_404(client, tmp_path, route):
    eid = _export_row(tmp_path / "gone.mp4")
    r = client.get(f"/api/exports/{eid}/{route}")
    assert r.status_code == 404
    assert r.get_json()["error"] == "Archivo no encontrado"


def test_existing_export_still_downloads(client, tmp_path):
    f = tmp_path / "ok.mp4"
    f.write_bytes(b"video")
    eid = _export_row(f)
    r = client.get(f"/api/exports/{eid}/download")
    assert r.status_code == 200 and r.data == b"video"
    r.close()


def test_deleting_an_export_that_is_open_elsewhere_is_a_clear_409_and_keeps_the_row(client, tmp_path, monkeypatch):
    f = tmp_path / "busy.mp4"
    f.write_bytes(b"video")
    eid = _export_row(f)
    real = Path.unlink

    def locked(self, *a, **k):
        if self.name == "busy.mp4":
            raise PermissionError(13, "in use")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "unlink", locked)
    r = client.delete(f"/api/exports/{eid}")
    assert r.status_code == 409
    assert "abierto" in r.get_json()["error"]
    assert db.one("SELECT id FROM exports WHERE id=?", (eid,)) and f.exists()


def test_deleting_an_export_still_removes_file_and_row(client, tmp_path):
    f = tmp_path / "bye.mp4"
    f.write_bytes(b"video")
    eid = _export_row(f)
    assert client.delete(f"/api/exports/{eid}").status_code == 200
    assert not f.exists() and db.one("SELECT id FROM exports WHERE id=?", (eid,)) is None


# ---- bug 5: JSON bodies that are not objects ----
def _bad_body_cases(tmp_path):
    aid = _asset(tmp_path / "v.mp4")
    pid = db.ex("INSERT INTO projects(name,data) VALUES('P','{}')")
    cid = db.ex("INSERT INTO ai_clips(asset_id,start_ms,end_ms,title) VALUES(?,0,1000,'t')", (aid,))
    return [("post", "/api/caption-styles"), ("post", "/api/youtube/clips/manual"), ("post", "/api/youtube/clips/ai"),
            ("post", f"/api/assets/{aid}/translate-lines"), ("post", f"/api/ai-clips/{cid}/project"),
            ("post", "/api/ai-clips/export"), ("post", f"/api/projects/{pid}/export")]


@pytest.mark.parametrize("raw", ["[1]", "{bad", '"text"'])
def test_non_object_json_bodies_are_a_400_not_a_500(client, tmp_path, raw):
    for method, url in _bad_body_cases(tmp_path):
        r = getattr(client, method)(url, data=raw, content_type="application/json")
        assert r.status_code == 400, (url, r.status_code)
        assert "Traceback" not in r.get_data(as_text=True)


def test_empty_body_still_reaches_the_route_validation(client, tmp_path):
    aid = _asset(tmp_path / "v.mp4")
    r = client.post(f"/api/assets/{aid}/translate-lines")
    assert r.status_code == 400 and "traducción" in r.get_json()["error"]


# ---- P4: starting an export cancels the auto preview ----
PROJECT = {"name": "P", "aspect": "9:16", "fps": 30, "tracks": [{"id": "v1", "kind": "video"}],
           "clips": [{"id": "a", "track": "v1", "type": "video", "asset": 1, "start": 0, "dur": 40, "in": 0}]}


def test_export_cancels_a_running_and_a_queued_preview(client, monkeypatch):
    pid = db.ex("INSERT INTO projects(name,data) VALUES('P','{}')")

    def render(proj, assets, opts, upd, out_path):
        if opts.get("window"):
            for _ in range(600):          # a preview that would run for ~6 s unless cancelled
                time.sleep(0.01)
                upd(10)
        out_path.write_bytes(b"x")
        return {"width": 270, "height": 480, "fps": 30, "duration_ms": 1000, "warning": None}
    monkeypatch.setattr(main, "render_project", render)
    first = client.post(f"/api/projects/{pid}/preview", json={"data": PROJECT}).get_json()["job_id"]
    second = client.post(f"/api/projects/{pid}/preview", json={"data": PROJECT}).get_json()["job_id"]
    deadline = time.time() + 5
    while db.one("SELECT status FROM jobs WHERE id=?", (first,))["status"] != "running" and time.time() < deadline:
        time.sleep(0.01)
    started = time.time()
    export = client.post(f"/api/projects/{pid}/export", json={"data": PROJECT, "resolution": "480"}).get_json()["job_id"]
    assert wait_job(export, 5)["status"] == "done"
    assert time.time() - started < 4
    assert wait_job(first, 5)["status"] == "cancelled"
    assert wait_job(second, 5)["status"] == "cancelled"


def test_cancel_jobs_of_type_leaves_other_jobs_alone():
    gate = threading.Event()
    jid = jobs.start_job("import", lambda upd: gate.wait(2) or {})
    assert jobs.cancel_jobs_of_type("preview") == 0
    assert db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] in ("queued", "running")
    gate.set()
    assert wait_job(jid)["status"] == "done"


# ---- P5: bounded concurrent media ffmpeg runs ----
def test_media_ffmpeg_runs_are_bounded(monkeypatch, tmp_path):
    src = tmp_path / "v.mp4"
    src.write_bytes(b"x")
    lock, state = threading.Lock(), {"now": 0, "max": 0}

    def fake(args, *a, **k):
        with lock:
            state["now"] += 1
            state["max"] = max(state["max"], state["now"])
        time.sleep(0.05)
        Path(args[-1]).write_bytes(b"img")
        with lock:
            state["now"] -= 1
    monkeypatch.setattr(media, "run_ffmpeg", fake)
    aid = _asset(src)
    asset = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    threads = [threading.Thread(target=media.sprite, args=(asset, i, 2)) for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert 1 <= state["max"] <= media.MAX_MEDIA_JOBS


# ---- P6: cache sweeps ----
def _aged(path, days):
    path.write_bytes(b"x" * 10)
    old = time.time() - days * 86400
    os.utime(path, (old, old))
    return path


def test_sweep_removes_old_sprites_and_beats_and_keeps_fresh_ones():
    beats_dir = config.CACHE / "beats"
    beats_dir.mkdir(exist_ok=True)
    old_sprite, new_sprite = _aged(config.CACHE / "sprite_v4_9_0_1_1.jpg", 90), _aged(config.CACHE / "sprite_v4_9_0_2_1.jpg", 1)
    old_beats, new_beats = _aged(beats_dir / "9_1_1_v2.json", 90), _aged(beats_dir / "9_2_2_v2.json", 1)
    peaks = _aged(config.CACHE / "peaks_9.json", 90)
    try:
        media.sweep_caches(max_age_days=30)
        assert not old_sprite.exists() and not old_beats.exists()
        assert new_sprite.exists() and new_beats.exists()
        assert peaks.exists()
    finally:
        for f in (old_sprite, new_sprite, old_beats, new_beats, peaks):
            f.unlink(missing_ok=True)


def test_sweep_trims_the_sprite_cache_to_a_size_cap_oldest_first():
    for leftover in config.CACHE.glob("sprite_v4_*.jpg"):
        leftover.unlink()
    files = [_aged(config.CACHE / f"sprite_v4_8_0_{i}_1.jpg", 5 - i) for i in range(4)]   # 40 bytes, oldest first
    try:
        media.sweep_caches(max_age_days=30, max_bytes=25)
        assert [f.exists() for f in files] == [False, False, True, True]
    finally:
        for f in files:
            f.unlink(missing_ok=True)


# ---- P9 and nice-to-haves: startup housekeeping ----
def test_wal_pragma_is_not_repeated_on_every_connection(monkeypatch):
    seen = []
    real = db.sqlite3.connect

    def spy(*a, **k):
        c = real(*a, **k)
        c.set_trace_callback(seen.append)
        return c
    monkeypatch.setattr(db.sqlite3, "connect", spy)
    db.q("SELECT 1 AS x")
    db.ex("UPDATE jobs SET message=message WHERE id=-1")
    assert not [s for s in seen if "journal_mode" in s.lower()]
    assert db.one("PRAGMA journal_mode")["journal_mode"] == "wal"


def test_old_finished_jobs_are_pruned_but_recent_and_active_ones_stay():
    old_done = db.ex("INSERT INTO jobs(type,status,updated_at,created_at) VALUES('export','done',datetime('now','-40 days'),datetime('now','-40 days'))")
    old_running = db.ex("INSERT INTO jobs(type,status,updated_at,created_at) VALUES('export','running',datetime('now','-40 days'),datetime('now','-40 days'))")
    new_done = db.ex("INSERT INTO jobs(type,status) VALUES('export','done')")
    db.prune_old_jobs(30)
    assert db.one("SELECT id FROM jobs WHERE id=?", (old_done,)) is None
    assert db.one("SELECT id FROM jobs WHERE id=?", (old_running,)) and db.one("SELECT id FROM jobs WHERE id=?", (new_done,))


def test_render_temp_dirs_left_by_a_crash_are_swept():
    stale = config.TEMP / "render_12345"
    stale.mkdir(parents=True, exist_ok=True)
    (stale / "graph.txt").write_text("x")
    other = config.TEMP / "previews"
    other.mkdir(exist_ok=True)
    timeline_render.cleanup_render_dirs()
    assert not stale.exists() and other.exists()


def test_run_performs_startup_housekeeping(monkeypatch):
    calls = []
    monkeypatch.setattr(main, "startup_housekeeping", lambda: calls.append(1))
    monkeypatch.setattr(main, "_port_in_use", lambda h, p: False)
    import waitress
    monkeypatch.setattr(waitress, "serve", lambda *a, **k: None)
    assert main.run(port=1) == 0
    assert calls == [1]


def test_failed_upload_leaves_no_partial_file(client, monkeypatch):
    before = set(config.IMPORTS.iterdir())

    def broken(self, dst, buffer_size=16384):
        Path(dst).write_bytes(b"half")
        raise OSError("disk full")
    monkeypatch.setattr(FileStorage, "save", broken)
    r = client.post("/api/assets/upload", data={"file": (io.BytesIO(b"x"), "clip.mp4")}, content_type="multipart/form-data")
    assert r.status_code >= 400
    assert set(config.IMPORTS.iterdir()) == before


# ---- P3: a preview window renders only the clips that can show in it ----
def _timeline(tmp_path, n=5):
    src = tmp_path / "v.mp4"
    src.write_bytes(b"x")
    assets = {1: {"id": 1, "name": "v", "path": str(src), "width": 1280, "height": 720, "has_audio": 0, "kind": "video"}}
    clips = [{"id": f"c{i}", "track": "v1", "type": "video", "asset": 1, "start": i * 10, "dur": 10, "in": 0} for i in range(n)]
    return {"name": "P", "aspect": "9:16", "fps": 30, "tracks": [{"id": "v1", "kind": "video"}], "clips": clips}, assets


def _render_inputs(monkeypatch, proj, assets, opts, out):
    seen = []
    monkeypatch.setattr(timeline_render, "run_ffmpeg", lambda args, *a, **k: seen.append(list(args)))
    timeline_render.render_project(proj, assets, opts, lambda *a, **k: None, out)
    args = seen[0]
    return [args[i + 1] for i, x in enumerate(args) if x == "-i"], args


def test_preview_window_skips_clips_far_outside_it(monkeypatch, tmp_path):
    proj, assets = _timeline(tmp_path)
    full, _ = _render_inputs(monkeypatch, proj, assets, {"resolution": "480"}, tmp_path / "o.mp4")
    win, args = _render_inputs(monkeypatch, proj, assets, {"resolution": "480", "window": [40, 5]}, tmp_path / "p.mp4")
    assert len(full) == 6                       # 5 clips + the silent audio source
    assert len(win) == 3                        # the clip ending at 40 (still inside the margin), the one at 40, and the silent source
    out_ss = len(args) - 1 - args[::-1].index("-ss")     # the output-side trim is the last -ss
    assert args[out_ss + 1] == "40.000"
    lav = args.index("lavfi")
    assert args[lav + 2] == "50.000"            # the full project duration is kept (anullsrc length)


def test_full_render_command_is_unchanged_by_the_window_option(tmp_path):
    proj, assets = _timeline(tmp_path)
    base = timeline_render.build_command(proj, assets, 270, 480, 30)
    assert timeline_render.build_command(proj, assets, 270, 480, 30, window=None) == base
