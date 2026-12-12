"""Local-server request guard: DNS rebinding (Host) and cross-site requests (Origin / Sec-Fetch-Site)."""
from app import timeline_render


def test_foreign_host_header_is_rejected(client):
    r = client.get("/api/health", headers={"Host": "attacker.example:8000"})
    assert r.status_code == 403


def test_loopback_hosts_are_accepted(client):
    for host in ("127.0.0.1:8000", "localhost:8000", "[::1]:8000"):
        assert client.get("/api/health", headers={"Host": host}).status_code == 200, host


def test_cross_site_get_is_rejected(client):
    r = client.get("/api/youtube/info?url=https://example.com", headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403


def test_cross_origin_post_is_rejected_and_has_no_effect(client):
    r = client.post("/api/projects", json={"name": "x"}, headers={"Origin": "https://attacker.example"})
    assert r.status_code == 403
    assert client.get("/api/projects").get_json() == []


def test_same_origin_post_is_accepted(client):
    r = client.post("/api/projects", json={"name": "ok"},
                    headers={"Host": "127.0.0.1:8000", "Origin": "http://127.0.0.1:8000", "Sec-Fetch-Site": "same-origin"})
    assert r.status_code == 200


def test_origin_with_different_port_is_rejected(client):
    r = client.post("/api/projects", json={"name": "x"},
                    headers={"Host": "127.0.0.1:8000", "Origin": "http://127.0.0.1:3000"})
    assert r.status_code == 403


def test_cross_site_navigation_to_editor_page_still_works(client):
    assert client.get("/", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200


def test_filter_colors_only_accept_hex():
    assert timeline_render._col("#a1B2c3") == "0xa1B2c3"
    assert timeline_render._col("a];[x") == "0x000000"
    assert timeline_render._col("ff:x=1") == "0x000000"
