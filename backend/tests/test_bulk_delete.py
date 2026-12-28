"""Delete-all routes for project versions and exported videos."""
from pathlib import Path

from app import db


def _export_row(path, name="x.mp4"):
    return db.ex("INSERT INTO exports(project_id,name,file_path) VALUES(1,?,?)", (name, str(path)))


def _project(client, name="P"):
    return client.post("/api/projects", json={"name": name}).get_json()["id"]


def test_delete_all_snapshots_removes_only_that_projects_versions(client):
    a, b = _project(client, "A"), _project(client, "B")
    for pid in (a, a, b):
        assert client.post(f"/api/projects/{pid}/snapshots", json={"label": "v"}).status_code == 201
    r = client.delete(f"/api/projects/{a}/snapshots")
    assert r.status_code == 200 and r.get_json() == {"ok": True, "deleted": 2}
    assert client.get(f"/api/projects/{a}/snapshots").get_json() == []
    assert len(client.get(f"/api/projects/{b}/snapshots").get_json()) == 1


def test_delete_all_snapshots_of_a_missing_project_is_404(client):
    assert client.delete("/api/projects/9999/snapshots").status_code == 404


def test_single_snapshot_delete_still_works(client):
    pid = _project(client)
    sid = client.post(f"/api/projects/{pid}/snapshots", json={}).get_json()["id"]
    assert client.delete(f"/api/projects/{pid}/snapshots/{sid}").status_code == 200
    assert client.get(f"/api/projects/{pid}/snapshots").get_json() == []


def test_delete_all_exports_removes_files_and_rows_including_already_missing_files(client, tmp_path):
    kept = tmp_path / "a.mp4"
    kept.write_bytes(b"v")
    _export_row(kept, "a.mp4")
    _export_row(tmp_path / "gone.mp4", "gone.mp4")
    r = client.delete("/api/exports")
    assert r.status_code == 200 and r.get_json() == {"ok": True, "deleted": 2, "busy": []}
    assert not kept.exists()
    assert client.get("/api/exports").get_json() == []


def test_delete_all_exports_keeps_files_open_elsewhere_and_names_them(client, tmp_path, monkeypatch):
    busy, free = tmp_path / "busy.mp4", tmp_path / "free.mp4"
    busy.write_bytes(b"v")
    free.write_bytes(b"v")
    busy_id = _export_row(busy, "busy.mp4")
    _export_row(free, "free.mp4")
    real = Path.unlink

    def locked(self, *a, **k):
        if self.name == "busy.mp4":
            raise PermissionError(13, "in use")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "unlink", locked)
    r = client.delete("/api/exports")
    assert r.status_code == 200 and r.get_json() == {"ok": True, "deleted": 1, "busy": ["busy.mp4"]}
    assert busy.exists() and not free.exists()
    assert [row["id"] for row in client.get("/api/exports").get_json()] == [busy_id]
