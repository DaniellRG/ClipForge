"""Project persistence: payload validation (H-04) and stale-write detection (H-03)."""
import json

from app import db

VALID = {"name": "P", "tracks": [], "clips": []}


def _new(client, name="P"):
    return client.post("/api/projects", json={"name": name}).get_json()["id"]


def test_invalid_payload_is_rejected_and_data_preserved(client):
    pid = _new(client)
    before = db.one("SELECT data FROM projects WHERE id=?", (pid,))["data"]
    for body in ({}, {"data": {}}, {"data": {"tracks": [], "clips": "x"}}, [1, 2]):
        assert client.put(f"/api/projects/{pid}", json=body).status_code == 400, body
    assert db.one("SELECT data FROM projects WHERE id=?", (pid,))["data"] == before


def test_unknown_project_is_not_found(client):
    assert client.put("/api/projects/999", json={"data": VALID}).status_code == 404


def test_create_with_invalid_data_is_rejected(client):
    r = client.post("/api/projects", json={"data": "not-an-object"})
    assert r.status_code == 400
    assert db.q("SELECT id FROM projects") == []


def test_get_returns_revision_and_save_increments_it(client):
    pid = _new(client)
    rev = client.get(f"/api/projects/{pid}").get_json()["revision"]
    r = client.put(f"/api/projects/{pid}", json={"data": VALID, "revision": rev})
    assert r.status_code == 200
    assert r.get_json()["revision"] == rev + 1


def test_stale_revision_is_rejected_and_newer_data_kept(client):
    pid = _new(client)
    rev = client.get(f"/api/projects/{pid}").get_json()["revision"]
    newer = dict(VALID, name="tab B")
    assert client.put(f"/api/projects/{pid}", json={"data": newer, "revision": rev}).status_code == 200
    stale = dict(VALID, name="tab A")
    r = client.put(f"/api/projects/{pid}", json={"data": stale, "revision": rev})
    assert r.status_code == 409
    assert r.get_json()["revision"] == rev + 1
    saved = client.get(f"/api/projects/{pid}").get_json()
    assert saved["data"]["name"] == "tab B" and saved["name"] == "tab B"


def test_save_without_revision_still_works_for_old_clients(client):
    pid = _new(client)
    assert client.put(f"/api/projects/{pid}", json={"data": VALID}).status_code == 200


def test_existing_database_gets_revision_column(storage):
    cols = {row["name"] for row in db.q("PRAGMA table_info(projects)")}
    assert "revision" in cols
    pid = db.ex("INSERT INTO projects(name,data) VALUES(?,?)", ("legacy", json.dumps(VALID)))
    assert db.one("SELECT revision FROM projects WHERE id=?", (pid,))["revision"] == 0


def test_project_list_names_the_media_to_preview(client):
    """Each listed project names the asset of its earliest visual clip (S4); text-only or empty projects name none."""
    data = {"name": "P", "aspect": "9:16", "tracks": [{"id": "v1", "kind": "video"}, {"id": "a1", "kind": "audio"}],
            "clips": [{"id": "a", "track": "a1", "type": "audio", "asset": 1, "start": 0, "dur": 5},
                      {"id": "b", "track": "v1", "type": "video", "asset": 8, "start": 4, "dur": 3},
                      {"id": "c", "track": "v1", "type": "image", "asset": 6, "start": 1, "dur": 2},
                      {"id": "t", "track": "v1", "type": "text", "start": 0, "dur": 2}]}
    pid = client.post("/api/projects", json={"data": data}).get_json()["id"]
    empty = client.post("/api/projects", json={"name": "Vacío"}).get_json()["id"]
    rows = {r["id"]: r for r in client.get("/api/projects").get_json()}
    assert rows[pid]["thumb_asset"] == 6 and rows[pid]["clips"] == 4
    assert rows[empty]["thumb_asset"] is None
