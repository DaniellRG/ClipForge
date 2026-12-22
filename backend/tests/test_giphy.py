"""GIPHY proxy: the user's key stays server-side and no test touches the network."""
import io
import json
import urllib.error

import pytest

from app import giphy
from conftest import wait_job

KEY = "AbCdEfGh1234567890AbCdEfGh123456"


class FakeResp:
    def __init__(self, data, headers=None):
        self._b = io.BytesIO(data)
        self.headers = headers or {"Content-Length": str(len(data))}

    def read(self, n=-1):
        return self._b.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def json_resp(obj):
    return FakeResp(json.dumps(obj).encode())


@pytest.fixture(autouse=True)
def clean_key(storage):
    (storage / "secrets.json").unlink(missing_ok=True)
    yield
    (storage / "secrets.json").unlink(missing_ok=True)


class Calls(list):
    routes = None


@pytest.fixture
def calls(monkeypatch):
    log = Calls()
    routes = {}

    def fake_open(url, timeout=giphy.TIMEOUT):
        log.append(url)
        for prefix, factory in routes.items():
            if url.startswith(prefix):
                return factory(url)
        raise urllib.error.URLError("no route " + url)

    monkeypatch.setattr(giphy, "_open", fake_open)
    log.routes = routes
    return log


def set_key(client, key=KEY):
    return client.post("/api/giphy/key", json={"key": key})


# ---------- key handling ----------
def test_status_is_unconfigured_then_configured_and_never_echoes_the_key(client):
    s = client.get("/api/giphy/status").get_json()
    assert s["configured"] is False and "GIPHY" in s["attribution"]
    r = set_key(client)
    assert r.status_code == 200 and KEY not in r.get_data(as_text=True)
    s = client.get("/api/giphy/status")
    assert s.get_json()["configured"] is True and KEY not in s.get_data(as_text=True)


@pytest.mark.parametrize("bad", ["", "short", "has space 1234567890123456789012", "x" * 200, "ñ" * 32, None, 123, ["a"]])
def test_invalid_keys_are_rejected(client, bad):
    r = set_key(client, bad)
    assert r.status_code == 400
    assert client.get("/api/giphy/status").get_json()["configured"] is False


def test_key_is_stored_in_secrets_json_and_can_be_deleted(client, storage):
    set_key(client)
    assert json.loads((storage / "secrets.json").read_text(encoding="utf-8"))["giphy_key"] == KEY
    r = client.delete("/api/giphy/key")
    assert r.status_code == 200
    assert client.get("/api/giphy/status").get_json()["configured"] is False


def test_other_secrets_survive_key_changes(client, storage):
    (storage / "secrets.json").write_text(json.dumps({"other": "keep"}), encoding="utf-8")
    set_key(client)
    client.delete("/api/giphy/key")
    assert json.loads((storage / "secrets.json").read_text(encoding="utf-8")) == {"other": "keep"}


# ---------- search ----------
def search_payload():
    img = lambda w, h: {"url": f"https://media2.giphy.com/media/x/{w}.gif", "webp": f"https://media2.giphy.com/media/x/{w}.webp",
                        "width": str(w), "height": str(h)}
    return {"data": [{"id": "abc123", "title": "Gatito", "images": {"fixed_width_small": img(100, 80), "original": img(480, 360)},
                      "api_key_leak": KEY},
                     {"id": "evil", "title": "Foreign", "images": {"fixed_width_small": {"url": "https://evil.example/a.gif", "width": "1", "height": "1"}}}],
            "pagination": {"total_count": 50, "count": 2, "offset": 0}}


def test_search_without_key_explains_what_to_do(client, calls):
    r = client.get("/api/giphy/search?q=gato")
    assert r.status_code == 409 and "clave" in r.get_json()["error"].lower()
    assert not calls


def test_search_maps_fields_and_hides_the_key(client, calls):
    set_key(client)
    calls.routes["https://api.giphy.com/v1/gifs/search"] = lambda url: json_resp(search_payload())
    r = client.get("/api/giphy/search?q=gato&type=gifs&offset=24")
    body = r.get_data(as_text=True)
    assert r.status_code == 200 and KEY not in body
    data = r.get_json()
    assert data["results"] == [{"id": "abc123", "title": "Gatito", "preview": "https://media2.giphy.com/media/x/100.webp", "width": 100, "height": 80}]
    url = calls[0]
    assert "q=gato" in url and "offset=24" in url and "limit=24" in url and "rating=pg-13" in url and "lang=es" in url and f"api_key={KEY}" in url


def test_search_stickers_uses_the_stickers_endpoint_and_validates_input(client, calls):
    set_key(client)
    calls.routes["https://api.giphy.com/v1/stickers/search"] = lambda url: json_resp({"data": [], "pagination": {"total_count": 0}})
    assert client.get("/api/giphy/search?q=hola&type=stickers").status_code == 200
    assert client.get("/api/giphy/search?q=hola&type=videos").status_code == 400
    assert client.get("/api/giphy/search?q=").status_code == 400
    assert client.get("/api/giphy/search?q=a&offset=-1").status_code == 400
    assert client.get("/api/giphy/search?q=a&offset=zz").status_code == 400


@pytest.mark.parametrize("status,needle", [(401, "clave"), (403, "clave"), (429, "límite")])
def test_search_api_errors_have_spanish_messages_without_the_key(client, calls, status, needle):
    set_key(client)

    def boom(url):
        raise urllib.error.HTTPError(url, status, "x", {}, None)

    calls.routes["https://api.giphy.com/"] = boom
    r = client.get("/api/giphy/search?q=gato")
    assert r.status_code in (400, 429, 502) and needle in r.get_json()["error"].lower() and KEY not in r.get_data(as_text=True)


def test_search_network_failure_is_a_friendly_error(client, calls):
    set_key(client)
    r = client.get("/api/giphy/search?q=gato")        # no route registered -> URLError
    assert r.status_code == 502 and KEY not in r.get_data(as_text=True)


# ---------- host allow-list ----------
@pytest.mark.parametrize("url,ok", [
    ("https://media2.giphy.com/media/x/giphy.gif", True),
    ("https://giphy.com/x.gif", True),
    ("https://i.giphy.com/x.gif", True),
    ("http://media.giphy.com/x.gif", False),
    ("https://evilgiphy.com/x.gif", False),
    ("https://giphy.com.evil.example/x.gif", False),
    ("https://user@media.giphy.com/x.gif", False),
    ("https://media.giphy.com:8443/x.gif", False),
    ("https://media.giphy.com\\@evil.example/x.gif", False),
    ("", False),
    (None, False),
])
def test_media_host_allow_list(url, ok):
    assert giphy.is_allowed_media_url(url) is ok


# ---------- import ----------
def gif_detail(url="https://media2.giphy.com/media/x/giphy.gif", size="1000"):
    return {"data": {"id": "abc123", "title": "Gatito", "images": {"original": {"url": url, "size": size, "width": "10", "height": "10"},
                                                                  "fixed_height": {"url": "https://media2.giphy.com/media/x/200.gif", "size": "500"}}}}


def test_import_requires_key_and_valid_input(client, calls):
    assert client.post("/api/giphy/import", json={"id": "abc123", "type": "gifs"}).status_code == 409
    set_key(client)
    assert client.post("/api/giphy/import", json={"id": "../x", "type": "gifs"}).status_code == 400
    assert client.post("/api/giphy/import", json={"id": "abc123", "type": "x"}).status_code == 400


def test_import_downloads_and_registers_an_asset(client, calls, monkeypatch):
    set_key(client)
    calls.routes["https://api.giphy.com/v1/gifs/abc123"] = lambda url: json_resp(gif_detail())
    calls.routes["https://media2.giphy.com/"] = lambda url: FakeResp(b"GIF89a-bytes")
    seen = {}

    def fake_register(name, src, source_type, url, upd):
        seen.update(name=name, data=open(src, "rb").read(), suffix=str(src)[-4:], source_type=source_type)
        return {"asset_id": 77}

    monkeypatch.setattr(giphy.ingest, "register_asset", fake_register)
    r = client.post("/api/giphy/import", json={"id": "abc123", "type": "gifs"})
    job = wait_job(r.get_json()["job_id"])
    assert job["status"] == "done" and json.loads(job["result"]) == {"asset_id": 77}
    assert seen["data"] == b"GIF89a-bytes" and seen["suffix"] == ".gif" and seen["name"] == "Gatito"


def test_import_refuses_foreign_hosts(client, calls, monkeypatch):
    set_key(client)
    calls.routes["https://api.giphy.com/v1/gifs/abc123"] = lambda url: json_resp(gif_detail("https://evil.example/a.gif"))
    monkeypatch.setattr(giphy.ingest, "register_asset", lambda *a: pytest.fail("registered"))
    job = wait_job(client.post("/api/giphy/import", json={"id": "abc123", "type": "gifs"}).get_json()["job_id"])
    assert job["status"] == "failed" and "sitio" in job["error"] and KEY not in job["error"]
    assert all("evil.example" not in c for c in calls)


def test_import_enforces_the_size_cap_even_when_headers_lie(client, calls, monkeypatch):
    set_key(client)
    monkeypatch.setattr(giphy, "MAX_DOWNLOAD_BYTES", 100)
    calls.routes["https://api.giphy.com/v1/gifs/abc123"] = lambda url: json_resp(gif_detail(size="10"))
    calls.routes["https://media2.giphy.com/"] = lambda url: FakeResp(b"x" * 500, {"Content-Length": "10"})
    monkeypatch.setattr(giphy.ingest, "register_asset", lambda *a: pytest.fail("registered"))
    job = wait_job(client.post("/api/giphy/import", json={"id": "abc123", "type": "gifs"}).get_json()["job_id"])
    assert job["status"] == "failed" and "grande" in job["error"]


def test_import_falls_back_to_the_smaller_rendition_when_original_is_too_big(client, calls, monkeypatch):
    set_key(client)
    monkeypatch.setattr(giphy, "MAX_DOWNLOAD_BYTES", 800)
    calls.routes["https://api.giphy.com/v1/gifs/abc123"] = lambda url: json_resp(gif_detail(size="5000"))
    calls.routes["https://media2.giphy.com/"] = lambda url: FakeResp(b"small")
    monkeypatch.setattr(giphy.ingest, "register_asset", lambda name, src, *a: {"asset_id": 5})
    job = wait_job(client.post("/api/giphy/import", json={"id": "abc123", "type": "gifs"}).get_json()["job_id"])
    assert job["status"] == "done"
    assert calls[-1].endswith("/200.gif")


def test_redirects_off_giphy_are_refused():
    import urllib.request
    handler = giphy._redirect_handler()()
    req = urllib.request.Request("https://media.giphy.com/x.gif")
    with pytest.raises(urllib.error.URLError):
        handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example/x.gif")
