"""Exported files take the name the user typed in the export dialog."""
import json
import pytest
from app import db, main
from conftest import wait_job

CLIPS = {"name": "Mi proyecto", "clips": [{"id": "a"}]}


@pytest.fixture
def pid():
    return db.ex("INSERT INTO projects(name,data) VALUES(?,?)", ("Mi proyecto", "{}"))


@pytest.fixture
def fake_render(monkeypatch):
    def render(proj, assets, opts, upd, out_path):
        out_path.write_bytes(b"x")
        return {"width": 2, "height": 2, "fps": 30, "duration_ms": 1000, "warning": None}
    monkeypatch.setattr(main, "render_project", render)


def _export(client, pid, **body):
    r = client.post(f"/api/projects/{pid}/export", json={"data": CLIPS, **body})
    assert r.status_code == 200, r.get_json()
    job = wait_job(r.get_json()["job_id"])
    assert job["status"] == "done", job
    return json.loads(job["result"])["name"]


def test_export_uses_the_typed_name(client, pid, fake_render):
    name = _export(client, pid, filename="Por el cual yo más adelante")
    assert name == "Por el cual yo más adelante.mp4"
    assert (main.EXPORTS / name).read_bytes() == b"x"
    row = db.one("SELECT name, file_path FROM exports ORDER BY id DESC LIMIT 1")
    assert row["name"] == name and row["file_path"] == str(main.EXPORTS / name)


def test_same_name_twice_gets_a_numbered_copy(client, pid, fake_render):
    assert _export(client, pid, filename="Clip") == "Clip.mp4"
    assert _export(client, pid, filename="Clip") == "Clip (2).mp4"
    assert _export(client, pid, filename="Clip.mp4") == "Clip (3).mp4"


def test_unsafe_characters_and_paths_are_removed(client, pid, fake_render):
    name = _export(client, pid, filename='..\\..\\a/b:c*?"<>|. ')
    assert name == "abc.mp4"
    assert (main.EXPORTS / name).exists()


def test_reserved_windows_names_are_not_used_as_is(client, pid, fake_render):
    assert _export(client, pid, filename="CON") == "CON_.mp4"


def test_blank_name_falls_back_to_the_previous_project_based_name(client, pid, fake_render):
    name = _export(client, pid, filename="   ")
    assert name.startswith(f"Mi_proyecto_{pid}_1080p_") and name.endswith(".mp4")


def test_export_without_a_filename_keeps_the_previous_name(client, pid, fake_render):
    name = _export(client, pid)
    assert name.startswith(f"Mi_proyecto_{pid}_1080p_") and name.endswith(".mp4")


@pytest.mark.parametrize("bad", [123, ["x"], "x" * 201])
def test_bad_filename_is_rejected_with_a_message(client, pid, fake_render, bad):
    r = client.post(f"/api/projects/{pid}/export", json={"data": CLIPS, "filename": bad})
    assert r.status_code == 400 and r.get_json()["error"]


def test_batch_export_of_ai_clips_names_each_file_after_its_clip(client, fake_render, monkeypatch):
    monkeypatch.setattr(main, "_project_from_aiclip", lambda c, b: {"name": "ignored", "clips": [{"id": "a"}]})
    ids = [db.ex("INSERT INTO ai_clips(asset_id,start_ms,end_ms,title) VALUES(?,?,?,?)", (1, 0, 1000, t))
           for t in ("El mejor momento", "Otro clip", "El mejor momento")]
    r = client.post("/api/ai-clips/export", json={"ids": ids})
    job = wait_job(r.get_json()["job_id"])
    assert job["status"] == "done", job
    names = [e["name"] for e in json.loads(job["result"])["exports"]]
    assert names == ["El mejor momento.mp4", "Otro clip.mp4", "El mejor momento (2).mp4"]


def test_a_name_picked_for_a_running_export_is_not_given_to_a_second_one(tmp_path):
    from app import export_names
    first = export_names.reserve(tmp_path, "Clip")        # export 1 still rendering: nothing published yet
    second = export_names.reserve(tmp_path, "Clip")
    assert (first, second) == ("Clip.mp4", "Clip (2).mp4")


def test_a_failed_export_leaves_no_reserved_file(client, pid, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("render failed")
    monkeypatch.setattr(main, "render_project", boom)
    r = client.post(f"/api/projects/{pid}/export", json={"data": CLIPS, "filename": "Roto"})
    assert wait_job(r.get_json()["job_id"])["status"] == "failed"
    assert not (main.EXPORTS / "Roto.mp4").exists()
