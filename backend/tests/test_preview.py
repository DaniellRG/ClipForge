"""15-second export preview (creator-tools S3)."""
import pytest

from app import db, main, timeline_render

from conftest import wait_job

PROJECT = {"name": "P", "aspect": "9:16", "fps": 30, "tracks": [{"id": "v1", "kind": "video"}],
           "clips": [{"id": "a", "track": "v1", "type": "video", "asset": 1, "start": 0, "dur": 40, "in": 0}]}


@pytest.fixture
def pid():
    return db.ex("INSERT INTO projects(name,data) VALUES(?,?)", ("P", "{}"))


@pytest.fixture
def fake_render(monkeypatch):
    calls = []

    def render(proj, assets, opts, upd, out_path):
        calls.append(opts)
        out_path.write_bytes(b"preview-bytes")
        return {"width": 270, "height": 480, "fps": 30, "duration_ms": 15000, "warning": None}
    monkeypatch.setattr(main, "render_project", render)
    return calls


def test_preview_renders_a_short_low_res_window_outside_the_exports_list(client, pid, fake_render):
    r = client.post(f"/api/projects/{pid}/preview", json={"data": PROJECT, "start": 30})
    assert r.status_code == 200
    jid = r.get_json()["job_id"]
    assert wait_job(jid)["status"] == "done"
    job = client.get(f"/api/jobs/{jid}").get_json()
    assert job["type"] == "preview"
    token = job["result"]["preview_id"]
    assert fake_render[0]["window"] == [30.0, 10.0]          # clipped at the end of the timeline
    assert fake_render[0]["resolution"] == "480" and fake_render[0]["quality"] == "ligera"
    stream = client.get(f"/api/previews/{token}/stream")
    assert stream.status_code == 200 and stream.data == b"preview-bytes"
    stream.close()
    assert client.get("/api/exports").get_json() == []
    assert client.delete(f"/api/previews/{token}").status_code == 200
    assert client.get(f"/api/previews/{token}/stream").status_code == 404


def test_default_length_is_15_seconds(client, pid, fake_render):
    jid = client.post(f"/api/projects/{pid}/preview", json={"data": PROJECT}).get_json()["job_id"]
    assert wait_job(jid)["status"] == "done"
    assert fake_render[0]["window"] == [0.0, 15.0]


@pytest.mark.parametrize("body, message", [
    ({"data": PROJECT, "start": -1}, "El inicio de la vista previa no es válido."),
    ({"data": PROJECT, "start": "nan"}, "El inicio de la vista previa no es válido."),
    ({"data": PROJECT, "start": 40}, "El inicio está después del final del video."),
    ({"data": PROJECT, "seconds": 0}, "La vista previa debe durar entre 1 y 30 segundos."),
    ({"data": PROJECT, "seconds": 31}, "La vista previa debe durar entre 1 y 30 segundos."),
    ({"data": {**PROJECT, "clips": []}}, "La línea de tiempo está vacía."),
])
def test_invalid_preview_requests_start_no_job(client, pid, body, message):
    r = client.post(f"/api/projects/{pid}/preview", json=body)
    assert r.status_code == 400
    assert r.get_json()["error"] == message
    assert db.one("SELECT count(*) AS n FROM jobs")["n"] == 0


@pytest.mark.parametrize("token", ["../../etc/passwd", "abc", "Z" * 32])
def test_preview_tokens_never_reach_the_filesystem(client, token):
    # a malformed token never maps to a file; "../" never even reaches the route (404 or 405)
    assert client.get(f"/api/previews/{token}/stream").status_code in (404, 405)
    assert client.delete(f"/api/previews/{token}").status_code in (404, 405)


def test_unknown_project_is_not_found(client):
    assert client.post("/api/projects/999/preview", json={"data": PROJECT}).status_code == 404


def test_window_trims_the_output_and_sets_progress_length():
    assert timeline_render.window_args(None, 40) == ([], 40)
    assert timeline_render.window_args([30, 15], 40) == (["-ss", "30.000", "-t", "10.000"], 10)
    assert timeline_render.window_args([0, 15], 40) == (["-ss", "0.000", "-t", "15.000"], 15)


@pytest.mark.parametrize("clips", ["abc", [1], {"a": 1}, [{"start": "x", "dur": 3}], [{"start": None, "dur": 3}]])
def test_malformed_clips_are_rejected_not_a_server_error(client, pid, clips):
    r = client.post(f"/api/projects/{pid}/preview", json={"data": {**PROJECT, "clips": clips}})
    assert r.status_code == 400
    assert r.get_json()["error"] == "La línea de tiempo no es válida."


@pytest.mark.parametrize("fps", ["abc", "1e9", 0, 500, True])
def test_preview_fps_is_validated(client, pid, fps):
    r = client.post(f"/api/projects/{pid}/preview", json={"data": PROJECT, "fps": fps})
    assert r.status_code == 400
    assert r.get_json()["error"] == "Los fotogramas deben estar entre 1 y 120."
