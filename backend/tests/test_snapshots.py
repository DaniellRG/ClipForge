"""Project snapshots: automatic copies on save, manual versions, restore with revision check."""
import threading

import pytest

from app import db

EMPTY = {"aspect": "9:16", "tracks": [], "clips": []}


def _data(n):
    return {**EMPTY, "clips": [{"id": f"c{i}", "type": "text", "start": i, "dur": 1} for i in range(n)]}


@pytest.fixture
def project(client):
    pid = client.post("/api/projects", json={"name": "P"}).get_json()["id"]
    return pid


def _put(client, pid, data, rev, name="P"):
    return client.put(f"/api/projects/{pid}", json={"name": name, "data": data, "revision": rev})


def _snaps(client, pid):
    r = client.get(f"/api/projects/{pid}/snapshots")
    assert r.status_code == 200
    return r.get_json()


def _age_snapshots(seconds):
    db.ex("UPDATE project_snapshots SET created_at=datetime('now', ?)", (f"-{seconds} seconds",))


def test_save_keeps_previous_version_at_most_every_five_minutes(client, project):
    assert _put(client, project, _data(1), 0).status_code == 200
    first = _snaps(client, project)
    assert [(s["reason"], s["revision"], s["clips"]) for s in first] == [("auto", 0, 0)]
    assert _put(client, project, _data(2), 1).status_code == 200   # within 5 min: no new copy
    assert len(_snaps(client, project)) == 1
    _age_snapshots(301)
    assert _put(client, project, _data(3), 2).status_code == 200
    snaps = _snaps(client, project)
    assert [(s["reason"], s["revision"], s["clips"]) for s in snaps] == [("auto", 2, 2), ("auto", 0, 0)]
    assert all("data" not in s for s in snaps)


def test_rejected_save_creates_no_snapshot(client, project):
    assert _put(client, project, _data(1), 5).status_code == 409
    assert _snaps(client, project) == []


def test_unchanged_save_creates_no_snapshot(client, project):
    same = client.get(f"/api/projects/{project}").get_json()["data"]
    assert _put(client, project, same, 0).status_code == 200
    assert _snaps(client, project) == []


def test_manual_snapshot_and_restore_round_trip(client, project):
    _put(client, project, _data(2), 0, name="Two clips")
    r = client.post(f"/api/projects/{project}/snapshots", json={"label": "Antes de cortar"})
    assert r.status_code == 201
    sid = r.get_json()["id"]
    _put(client, project, _data(5), 1, name="Five clips")
    r = client.post(f"/api/projects/{project}/snapshots/{sid}/restore", json={"revision": 2})
    assert r.status_code == 200 and r.get_json()["revision"] == 3
    proj = client.get(f"/api/projects/{project}").get_json()
    assert len(proj["data"]["clips"]) == 2 and proj["name"] == "Two clips" and proj["revision"] == 3
    reasons = [(s["reason"], s["label"], s["clips"]) for s in _snaps(client, project)]
    assert ("restore", "Antes de restaurar", 5) in reasons, "the state before the restore is kept"
    assert ("manual", "Antes de cortar", 2) in reasons


def test_restore_with_stale_revision_is_refused(client, project):
    _put(client, project, _data(1), 0)
    sid = client.post(f"/api/projects/{project}/snapshots", json={}).get_json()["id"]
    _put(client, project, _data(4), 1)
    r = client.post(f"/api/projects/{project}/snapshots/{sid}/restore", json={"revision": 1})
    assert r.status_code == 409 and r.get_json()["revision"] == 2
    assert len(client.get(f"/api/projects/{project}").get_json()["data"]["clips"]) == 4


def test_restore_validates_input_and_ownership(client, project):
    other = client.post("/api/projects", json={"name": "Q"}).get_json()["id"]
    _put(client, other, _data(1), 0)
    foreign = _snaps(client, other)[0]["id"]
    assert client.post(f"/api/projects/{project}/snapshots/{foreign}/restore", json={"revision": 0}).status_code == 404
    sid = client.post(f"/api/projects/{project}/snapshots", json={}).get_json()["id"]
    for bad in ({}, {"revision": "0"}, {"revision": True}):
        assert client.post(f"/api/projects/{project}/snapshots/{sid}/restore", json=bad).status_code == 400
    assert client.post(f"/api/projects/{project}/snapshots", json={"label": "x" * 81}).status_code == 400
    assert client.post("/api/projects/9999/snapshots", json={}).status_code == 404
    assert client.get("/api/projects/9999/snapshots").status_code == 404


def test_delete_snapshot_and_project_cleanup(client, project):
    sid = client.post(f"/api/projects/{project}/snapshots", json={}).get_json()["id"]
    assert client.delete(f"/api/projects/{project}/snapshots/{sid}").status_code == 200
    assert _snaps(client, project) == []
    client.post(f"/api/projects/{project}/snapshots", json={})
    client.delete(f"/api/projects/{project}")
    assert db.one("SELECT count(*) AS n FROM project_snapshots WHERE project_id=?", (project,))["n"] == 0


def test_automatic_copies_are_pruned_but_manual_versions_kept(client, project, monkeypatch):
    monkeypatch.setattr(db, "SNAPSHOT_EVERY_S", 0)
    monkeypatch.setattr(db, "KEEP_AUTO", 3)
    client.post(f"/api/projects/{project}/snapshots", json={"label": "keep me"})
    for rev in range(6):
        assert _put(client, project, _data(rev + 1), rev).status_code == 200
    snaps = _snaps(client, project)
    assert sum(s["reason"] == "auto" for s in snaps) == 3
    assert [s["label"] for s in snaps if s["reason"] == "manual"] == ["keep me"]


def test_concurrent_saves_with_same_revision_keep_one_winner(client, project):
    results = []

    def save(n):
        with __import__("app.main", fromlist=["app"]).app.test_client() as c:
            c.environ_base["HTTP_HOST"] = client.environ_base["HTTP_HOST"]
            results.append(_put(c, project, _data(n), 0).status_code)
    threads = [threading.Thread(target=save, args=(n,)) for n in (1, 2, 3, 4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == [200, 409, 409, 409]
    assert len(_snaps(client, project)) == 1


def test_legacy_save_without_revision_still_works(client, project):
    r = client.put(f"/api/projects/{project}", json={"name": "P", "data": _data(1)})
    assert r.status_code == 200 and r.get_json()["revision"] == 1


def test_restores_do_not_push_out_automatic_copies(client, project, monkeypatch):
    monkeypatch.setattr(db, "SNAPSHOT_EVERY_S", 0)
    monkeypatch.setattr(db, "KEEP_AUTO", 3)
    monkeypatch.setattr(db, "KEEP_RESTORE", 2)
    for rev in range(3):
        _put(client, project, _data(rev + 1), rev)
    sid = client.post(f"/api/projects/{project}/snapshots", json={}).get_json()["id"]
    rev = 3
    for _ in range(4):
        rev = client.post(f"/api/projects/{project}/snapshots/{sid}/restore", json={"revision": rev}).get_json()["revision"]
    kinds = [s["reason"] for s in _snaps(client, project)]
    assert kinds.count("auto") == 3 and kinds.count("restore") == 2 and kinds.count("manual") == 1


def test_cross_project_snapshot_delete_leaves_the_row(client, project):
    other = client.post("/api/projects", json={"name": "Q"}).get_json()["id"]
    sid = client.post(f"/api/projects/{other}/snapshots", json={}).get_json()["id"]
    client.delete(f"/api/projects/{project}/snapshots/{sid}")
    assert [s["id"] for s in _snaps(client, other)] == [sid]


def test_corrupt_snapshot_is_listed_without_clip_count(client, project):
    sid = client.post(f"/api/projects/{project}/snapshots", json={}).get_json()["id"]
    db.ex("UPDATE project_snapshots SET data='{broken' WHERE id=?", (sid,))
    assert _snaps(client, project)[0]["clips"] is None


def test_lock_timeout_reports_the_real_error(project, monkeypatch):
    import sqlite3
    holder = sqlite3.connect(db.DB_PATH, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    try:
        real = sqlite3.connect
        monkeypatch.setattr(db.sqlite3, "connect", lambda *a, **k: real(*a, **{**k, "timeout": 0.1}))
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            db.save_project(project, "P", "{}", 0)
    finally:
        holder.execute("ROLLBACK")
        holder.close()
