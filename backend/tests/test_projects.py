"""Project persistence: payload validation (H-04) and stale-write detection (H-03)."""
import json

from app import db, main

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


def test_project_list_reuses_metadata_for_unchanged_json_and_refreshes_changed_data(client, monkeypatch):
    first = {"name": "Cached A", "aspect": "9:16", "tracks": [], "clips": []}
    second = {"name": "Cached B", "aspect": "16:9", "tracks": [], "clips": [{"type": "image", "asset": 7, "start": 1}]}
    a = db.ex("INSERT INTO projects(name,data) VALUES(?,?)", (first["name"], json.dumps(first)))
    b = db.ex("INSERT INTO projects(name,data) VALUES(?,?)", (second["name"], json.dumps(second)))
    damaged = db.ex("INSERT INTO projects(name,data) VALUES(?,?)", ("Damaged", "{invalid"))
    calls = []
    original_loads = main.json.loads

    def count_loads(value, *args, **kwargs):
        calls.append(value)
        return original_loads(value, *args, **kwargs)

    monkeypatch.setattr(main.json, "loads", count_loads)
    initial = client.get("/api/projects")
    initial_loads = len(calls)
    initial_rows = initial.get_json()
    after_response_decode = len(calls)
    repeated = client.get("/api/projects")
    repeated_route_loads = len(calls) - after_response_decode
    repeated_rows = repeated.get_json()

    assert initial.status_code == repeated.status_code == 200
    assert initial_loads == 3
    assert repeated_route_loads == 0
    assert repeated_rows == initial_rows
    damaged_row = next(row for row in initial_rows if row["id"] == damaged)
    assert (damaged_row["aspect"], damaged_row["clips"], damaged_row["damaged"], damaged_row["thumb_asset"]) == (None, 0, True, None)

    changed = dict(second, aspect="1:1", clips=[{"type": "video", "asset": 9, "start": 0}])
    db.ex("UPDATE projects SET data=? WHERE id=?", (json.dumps(changed), b))
    before_changed_request = len(calls)
    refreshed = client.get("/api/projects")
    changed_route_loads = len(calls) - before_changed_request
    refreshed_rows = {row["id"]: row for row in refreshed.get_json()}
    assert changed_route_loads == 1
    assert refreshed_rows[b]["aspect"] == "1:1"
    assert refreshed_rows[b]["thumb_asset"] == 9
    assert refreshed_rows[a]["aspect"] == "9:16"
