"""Downloadable content packs: catalog, safe download/extract, serving and import. No network is used."""
import hashlib
import io
import json
import stat
import struct
import urllib.error
import urllib.request
import zipfile
import zlib
from pathlib import Path

import pytest

from app import packs
from conftest import wait_job

GOOD_URL = "https://github.com/DaniellRG/ClipForge/releases/download/packs-1/pack-test.zip"


def png_bytes(w=4, h=4):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xff\x00\x00\xff" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def make_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


class FakeResp:
    def __init__(self, data):
        self._b = io.BytesIO(data)
        self.headers = {"Content-Length": str(len(data))}

    def read(self, n=-1):
        return self._b.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def pack_env(monkeypatch, storage):
    """One fake catalog with a sticker and a fonts pack whose zips are served from memory."""
    zips = {}
    catalog = []

    def add(pid, kind, entries, sha=None, url=None):
        data = make_zip(entries) if isinstance(entries, dict) else entries
        zips[pid] = data
        catalog.append({"id": pid, "kind": kind, "label": f"Pack {pid}", "size_bytes": len(data),
                        "sha256": sha or hashlib.sha256(data).hexdigest(), "url": url or GOOD_URL + "?id=" + pid,
                        "license": "CC0", "attribution": "Test", "items_preview": []})

    monkeypatch.setattr(packs, "CATALOG", catalog)
    opened = []

    def fake_open(url, timeout=packs.TIMEOUT):
        opened.append(url)
        pid = url.rsplit("?id=", 1)[-1]
        return FakeResp(zips[pid])

    monkeypatch.setattr(packs, "_open", fake_open)
    monkeypatch.setattr(packs, "PACKS", storage / "packs-test")
    add.opened = opened
    return add


def install(client, pid):
    r = client.post(f"/api/packs/{pid}/download")
    assert r.status_code == 200, r.get_json()
    return wait_job(r.get_json()["job_id"])


# ---------- catalog ----------
def test_bundled_catalog_matches_packaging_file_and_is_valid():
    canonical = json.loads((Path(__file__).resolve().parents[2] / "packaging" / "packs" / "catalog.json").read_text(encoding="utf-8"))
    assert packs.BUNDLED_CATALOG == canonical["packs"]
    kinds = {p["kind"] for p in canonical["packs"]}
    assert kinds >= {"stickers", "fonts", "overlay"}
    assert len({p["id"] for p in canonical["packs"]}) == len(canonical["packs"])
    for p in canonical["packs"]:
        assert set(p) >= {"id", "kind", "label", "size_bytes", "sha256", "url", "license", "attribution", "items_preview"}
        assert packs.is_catalog_url(p["url"]), p["url"]
        if p["kind"] == "overlay":
            assert len(p["preview"].partition(",")[2]) * 3 // 4 <= 8 * 1024, p["id"]


def test_pending_packs_are_listed_but_unavailable(client, monkeypatch):
    pending = {**packs.BUNDLED_CATALOG[0], "id": "soon", "sha256": "pending", "size_bytes": "pending"}
    monkeypatch.setattr(packs, "CATALOG", [pending])
    packs_list = client.get("/api/packs").get_json()["packs"]
    assert [(p["id"], p["available"], p["installed"]) for p in packs_list] == [("soon", False, False)]
    assert client.post("/api/packs/soon/download").status_code == 409


def test_bundled_packs_are_published_with_a_real_hash_and_size():
    for pack in packs.BUNDLED_CATALOG:
        assert packs.is_available(pack), pack["id"]
        assert len(pack["sha256"]) == 64 and isinstance(pack["size_bytes"], int) and pack["size_bytes"] > 0
        tags = ("packs-2", "packs-3") if pack["kind"] == "overlay" else ("packs-1",)    # overlay effects ship in their own releases
        assert packs.is_catalog_url(pack["url"]) and any(f"/releases/download/{tag}/" in pack["url"] for tag in tags)


def test_list_marks_installed_and_exposes_items(client, pack_env):
    pack_env("stk", "stickers", {"a.png": png_bytes(), "b.png": png_bytes()})
    before = client.get("/api/packs").get_json()["packs"][0]
    assert before["available"] and not before["installed"] and not before.get("items")
    assert install(client, "stk")["status"] == "done"
    after = client.get("/api/packs").get_json()["packs"][0]
    assert after["installed"] is True
    assert sorted(i["name"] for i in after["items"]) == ["a.png", "b.png"]
    assert after["items"][0]["url"].startswith("/api/packs/stk/files/")


# ---------- url allow-list ----------
@pytest.mark.parametrize("url", [
    "http://github.com/DaniellRG/ClipForge/releases/download/t/f.zip",
    "https://evil.example/DaniellRG/ClipForge/releases/download/t/f.zip",
    "https://github.com/Other/Repo/releases/download/t/f.zip",
    "https://github.com/DaniellRG/ClipForge/releases/download/../x/f.zip",
    "https://github.com/DaniellRG/ClipForge/releases/latest/download/f.zip",
    "https://user@github.com/DaniellRG/ClipForge/releases/download/t/f.zip",
    "https://objects.githubusercontent.com/anything/f.zip",
    "https://github.com/DaniellRG/ClipForge/releases/download/t/f.zip/extra",
    "",
    None,
])
def test_catalog_url_allow_list_refuses(url):
    assert packs.is_catalog_url(url) is False


def test_catalog_url_allows_release_downloads():
    assert packs.is_catalog_url(GOOD_URL)


def test_download_refuses_a_catalog_entry_with_a_foreign_url(client, pack_env):
    pack_env("evil", "stickers", {"a.png": png_bytes()}, url="https://evil.example/a.zip?id=evil")
    r = client.post("/api/packs/evil/download")
    assert r.status_code == 409
    assert not pack_env.opened


def test_redirects_off_the_allow_list_are_refused():
    handler = packs._redirect_handler()()
    req = urllib.request.Request(GOOD_URL)
    with pytest.raises(urllib.error.URLError):
        handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example/a.zip")
    handler.redirect_request(req, None, 302, "Found", {}, "https://release-assets.githubusercontent.com/x/y.zip")


def test_open_refuses_foreign_urls_without_touching_the_network(monkeypatch):
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", lambda *a, **k: pytest.fail("network used"))
    with pytest.raises(RuntimeError):
        packs._real_open("https://evil.example/a.zip")


# ---------- integrity ----------
def test_sha256_mismatch_discards_everything(client, pack_env, storage):
    pack_env("bad", "stickers", {"a.png": png_bytes()}, sha="0" * 64)
    job = install(client, "bad")
    assert job["status"] == "failed" and "SHA-256" in job["error"]
    assert not (packs.PACKS / "bad").exists()
    assert not [p for p in packs.PACKS.glob(".tmp-*")] if packs.PACKS.exists() else True


@pytest.mark.parametrize("name", ["../evil.png", "/abs.png", "C:/evil.png", "sub/dir.png", "..\\evil.png"])
def test_zip_slip_and_nested_paths_are_rejected(client, pack_env, name):
    pack_env("slip", "stickers", {"ok.png": png_bytes(), name: png_bytes()})
    job = install(client, "slip")
    assert job["status"] == "failed"
    assert not (packs.PACKS / "slip").exists()


def test_symlink_entries_are_rejected(client, pack_env):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        info = zipfile.ZipInfo("link.png")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        z.writestr(info, "/etc/passwd")
    pack_env("lnk", "stickers", buf.getvalue())
    assert install(client, "lnk")["status"] == "failed"
    assert not (packs.PACKS / "lnk").exists()


def test_extensions_are_limited_per_kind(client, pack_env):
    pack_env("s1", "stickers", {"a.png": png_bytes(), "run.exe": b"MZ"})
    pack_env("f1", "fonts", {"a.ttf": b"x", "a.png": png_bytes()})
    assert install(client, "s1")["status"] == "failed"
    assert install(client, "f1")["status"] == "failed"
    assert not (packs.PACKS / "s1").exists() and not (packs.PACKS / "f1").exists()


def test_too_many_entries_and_oversized_entries_are_rejected(client, pack_env, monkeypatch):
    monkeypatch.setattr(packs, "MAX_ENTRIES", 2)
    pack_env("many", "stickers", {f"{i}.png": png_bytes() for i in range(3)})
    assert install(client, "many")["status"] == "failed"
    monkeypatch.setattr(packs, "MAX_ENTRIES", 100)
    monkeypatch.setattr(packs, "MAX_ENTRY_BYTES", 10)
    pack_env("big", "stickers", {"a.png": png_bytes(8, 8)})
    assert install(client, "big")["status"] == "failed"


def test_reserved_manifest_name_is_rejected(client, pack_env):
    pack_env("res", "stickers", {"pack.json": b"{}", "a.png": png_bytes()})
    assert install(client, "res")["status"] == "failed"


# ---------- install / delete ----------
def test_install_writes_manifest_and_replaces_atomically(client, pack_env):
    pack_env("stk", "stickers", {"a.png": png_bytes()})
    assert install(client, "stk")["status"] == "done"
    folder = packs.PACKS / "stk"
    manifest = json.loads((folder / "pack.json").read_text(encoding="utf-8"))
    assert manifest["id"] == "stk" and [f["name"] for f in manifest["files"]] == ["a.png"]
    assert install(client, "stk")["status"] == "done"          # re-install over the top
    assert sorted(p.name for p in folder.iterdir()) == ["a.png", "pack.json"]
    assert not list(packs.PACKS.glob(".tmp-*")) and not list(packs.PACKS.glob("*.old-*"))


def test_delete_removes_the_pack(client, pack_env):
    pack_env("stk", "stickers", {"a.png": png_bytes()})
    install(client, "stk")
    assert client.delete("/api/packs/stk").status_code == 200
    assert not (packs.PACKS / "stk").exists()
    assert client.get("/api/packs").get_json()["packs"][0]["installed"] is False
    assert client.delete("/api/packs/nope").status_code == 404


def test_fonts_dir_collects_installed_fonts(client, pack_env):
    pack_env("fnt", "fonts", {"Anton-Regular.ttf": b"fontdata"})
    assert not list(packs.fonts_dir().glob("*.ttf")) if packs.fonts_dir().exists() else True
    install(client, "fnt")
    assert (packs.fonts_dir() / "Anton-Regular.ttf").read_bytes() == b"fontdata"
    client.delete("/api/packs/fnt")
    assert not (packs.fonts_dir() / "Anton-Regular.ttf").exists()


def test_unknown_pack_ids_are_404(client):
    assert client.post("/api/packs/nope/download").status_code == 404
    assert client.get("/api/packs/nope/files/a.png").status_code == 404


# ---------- serving ----------
def test_file_serving_and_traversal_rejection(client, pack_env):
    pack_env("stk", "stickers", {"a.png": png_bytes()})
    install(client, "stk")
    ok = client.get("/api/packs/stk/files/a.png")
    assert ok.status_code == 200 and ok.data == png_bytes() and ok.mimetype == "image/png"
    ok.close()
    for bad in ("pack.json", "..%2Fpack.json", "%2e%2e%2fa.png", "..", "nope.png", "a.png%00", "..%5Ca.png"):
        r = client.get(f"/api/packs/stk/files/{bad}")
        assert r.status_code == 404, bad
        r.close()


# ---------- import ----------
def test_import_registers_a_library_asset(client, pack_env):
    pack_env("stk", "stickers", {"a.png": png_bytes(16, 8)})
    install(client, "stk")
    r = client.post("/api/packs/stk/items/a.png/import")
    assert r.status_code == 200
    aid = r.get_json()["asset_id"]
    asset = client.get("/api/assets").get_json()
    row = next(a for a in (asset if isinstance(asset, list) else asset.get("assets", [])) if a["id"] == aid)
    assert row["kind"] == "image" and (row["width"], row["height"]) == (16, 8)
    assert (packs.PACKS / "stk" / "a.png").exists()            # the pack keeps its own copy


def test_import_refuses_fonts_unknown_items_and_traversal(client, pack_env):
    pack_env("fnt", "fonts", {"a.ttf": b"x"})
    pack_env("stk", "stickers", {"a.png": png_bytes()})
    install(client, "fnt")
    install(client, "stk")
    assert client.post("/api/packs/fnt/items/a.ttf/import").status_code == 400
    assert client.post("/api/packs/stk/items/zzz.png/import").status_code == 404
    assert client.post("/api/packs/stk/items/..%2Fa.png/import").status_code in (404, 405)
    assert client.post("/api/packs/nope/items/a.png/import").status_code == 404


def test_dotted_reserved_device_name_is_rejected(client, pack_env):
    pack_env("p", "stickers", {"con.tar.png": png_bytes()})
    row = wait_job(client.post("/api/packs/p/download").get_json()["job_id"])
    assert row["status"] == "failed"


def test_license_text_travels_with_the_pack_but_is_not_an_item(client, pack_env):
    pack_env("p", "stickers", {"a.png": png_bytes(), "LICENSE.txt": b"CC BY-SA 4.0"})
    row = wait_job(client.post("/api/packs/p/download").get_json()["job_id"])
    assert row["status"] == "done", row
    pack = next(x for x in client.get("/api/packs").get_json()["packs"] if x["id"] == "p")
    assert [i["name"] for i in pack["items"]] == ["a.png"]
    assert client.post("/api/packs/p/items/LICENSE.txt/import").status_code in (400, 404)
