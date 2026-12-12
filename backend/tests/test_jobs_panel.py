"""GET /api/jobs: the list behind the jobs panel."""
import json

from app import db


def _job(type_, status, retry=None, error=None):
    db.ex("INSERT INTO jobs(type,status,progress,message,error,retry_data) VALUES(?,?,?,?,?,?)",
          (type_, status, 0.5 if status == "running" else 1, type_ + " msg", error,
           json.dumps(retry) if retry is not None else None))
    return db.one("SELECT max(id) AS id FROM jobs")["id"]


def test_lists_recent_jobs_newest_first_without_payloads(client):
    a = _job("export", "done")
    b = _job("export", "failed", {"kind": "export", "project_id": 1, "project": {}, "options": {}}, error="boom")
    c = _job("transcribe", "running")
    rows = client.get("/api/jobs").get_json()
    assert [r["id"] for r in rows] == [c, b, a]
    assert all("retry_data" not in r and "result" not in r for r in rows)
    by_id = {r["id"]: r for r in rows}
    assert by_id[b]["retryable"] is True and by_id[b]["error"] == "boom"
    assert by_id[a]["retryable"] is False and by_id[c]["retryable"] is False
    assert by_id[c]["status"] == "running" and by_id[c]["progress"] == 0.5


def test_unusable_retry_data_is_not_offered_as_retryable(client):
    bad = _job("export", "failed", None)
    db.ex("UPDATE jobs SET retry_data='{broken' WHERE id=?", (bad,))
    empty_batch = _job("aibatch", "interrupted", {"kind": "aibatch", "options": {"ids": []}})
    rows = {r["id"]: r for r in client.get("/api/jobs").get_json()}
    assert rows[bad]["retryable"] is False and rows[empty_batch]["retryable"] is False


def test_limit_is_validated_and_applied(client):
    for _ in range(5):
        _job("export", "done")
    assert len(client.get("/api/jobs?limit=2").get_json()) == 2
    for bad in ("0", "abc", "1000"):
        assert client.get(f"/api/jobs?limit={bad}").status_code == 400


def test_single_job_and_retryable_endpoints_still_work(client):
    j = _job("export", "failed", {"kind": "export", "project_id": 1, "project": {}, "options": {}})
    assert client.get(f"/api/jobs/{j}").get_json()["status"] == "failed"
    assert [r["id"] for r in client.get("/api/jobs/retryable").get_json()] == [j]
