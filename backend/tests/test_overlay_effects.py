"""Downloadable overlay effects: catalog entries, the overlay pack kind, previews, looping imports and the generator."""
import base64
import importlib.util
import json
import subprocess
import zipfile
from pathlib import Path

import pytest

from app import packs
from app import timeline_render as tr
from app.ffmpeg_utils import ffbin
from conftest import wait_job
from test_packs import make_zip, pack_env, install  # noqa: F401  (pack_env is a fixture)

ROOT = Path(__file__).resolve().parents[2]
needs_ffmpeg = pytest.mark.skipif(not ffbin("ffmpeg"), reason="ffmpeg not available")
OVERLAY_CATEGORIES = {"Clima", "Luz", "Retro", "Partículas", "Falla"}


def overlay_packs():
    return [p for p in packs.BUNDLED_CATALOG if p["kind"] == "overlay"]


def tiny_jpeg_uri(extra=b""):
    return "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0" + b"\0" * 20 + extra + b"\xff\xd9").decode()


def make_mp4(path, seconds=1):
    subprocess.run([ffbin("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size=64x112:rate=10:duration={seconds}",
                    "-pix_fmt", "yuv420p", str(path)], check=True)
    return Path(path).read_bytes()


# ---------- catalog ----------
PACKS_3_IDS = {
    "grano-fino", "grano-grueso", "pelicula-vieja", "destello-lente", "luz-calida", "luz-fria", "llamas", "relampago",
    "hiperespacio", "luciernagas", "hojas", "petalos", "monedas", "rejilla-neon", "escaner-crt", "prisma", "agua-caustica",
    "polvo-sol", "brillo-explosion", "anillos-humo", "lluvia-digital", "latido",
}


def test_catalog_has_the_sixteen_packs_2_and_the_packs_3_overlay_effects_with_previews_and_real_hashes():
    ov = overlay_packs()
    assert len(ov) >= 16 + len(PACKS_3_IDS)
    assert len({p["id"] for p in ov}) == len(ov)
    for p in ov:
        assert p["id"].startswith("overlay-") and p["category"] in OVERLAY_CATEGORIES, p["id"]
        tag = "packs-3" if p["id"].removeprefix("overlay-") in PACKS_3_IDS else "packs-2"
        assert p["url"] == f"https://github.com/DaniellRG/ClipForge/releases/download/{tag}/{p['id']}.zip"
        assert packs.is_catalog_url(p["url"]) and len(p["preview"]) <= 8 * 1024 * 4 // 3 + 64
        assert p["license"] == "CC0 1.0" and p["attribution"] == "ClipForge"
        assert packs.is_available(p) and p["size_bytes"] > 0
        assert packs.valid_preview(p["preview"]), p["id"]
    assert sum(len(json.dumps(p)) for p in ov) <= 350 * 1024
    assert {p["id"] for p in ov} >= {f"overlay-{e}" for e in PACKS_3_IDS}
    assert all(p["size_bytes"] <= 4.5 * 1024 * 1024 for p in ov)


def test_packs_2_entries_keep_their_published_bytes():
    by_id = {p["id"]: p for p in packs.BUNDLED_CATALOG}
    assert by_id["overlay-nieve"]["sha256"] == "1024d6743cceea40c795acb77438acfffe142f146abfb20d6907052cbb9faa2a"
    assert by_id["overlay-lluvia"]["sha256"] == "c85e5aad0ee7846afef4e88e7a9589141acd36c9f4d6b71622ff5ef74a8f6c0d"
    assert "packs-2" in by_id["overlay-nieve"]["url"]


def test_published_packs_1_entries_are_untouched():
    by_id = {p["id"]: p for p in packs.BUNDLED_CATALOG}
    assert by_id["openmoji-stickers"]["sha256"] == "a171281ce3fb032f5a03c2af08e6b0b7e4d77689ebcf2e85773cb75ffba01e45"
    assert by_id["shapes-arrows"]["sha256"] == "d551b975a360a08975e3ca61acad3296df4f7b7ca6bd0aed3ef73561edf97352"
    assert by_id["google-fonts-display"]["sha256"] == "616c3a8e68afebfba06a4763ae872ac26498be50e7cb85d50a7f41eafbfa8bf7"


# ---------- kind + preview ----------
def test_overlay_kind_allows_only_mp4_and_jpg_items():
    assert packs.KIND_EXTS["overlay"] == {".mp4", ".jpg"}


def test_overlay_pack_rejects_other_file_types_and_keeps_the_licence_out_of_the_items(client, pack_env):
    pack_env("overlay-bad", "overlay", {"a.mp4": b"x", "evil.png": b"x"})
    r = client.post("/api/packs/overlay-bad/download")
    assert wait_job(r.get_json()["job_id"])["status"] == "failed"
    pack_env("overlay-ok", "overlay", {"ok.mp4": b"x", "ok.jpg": b"y", "LICENSE.txt": b"CC0"})
    assert install(client, "overlay-ok")["status"] == "done"
    pack = next(p for p in client.get("/api/packs?kind=overlay").get_json()["packs"] if p["id"] == "overlay-ok")
    assert sorted(i["name"] for i in pack["items"]) == ["ok.jpg", "ok.mp4"]


def test_preview_must_be_a_small_jpeg_data_uri():
    assert packs.valid_preview(tiny_jpeg_uri())
    assert not packs.valid_preview("data:image/png;base64," + base64.b64encode(b"\x89PNG").decode())
    assert not packs.valid_preview("data:image/jpeg;base64,@@not base64@@")
    assert not packs.valid_preview("https://example.com/x.jpg")
    assert not packs.valid_preview(tiny_jpeg_uri(b"\0" * 9000))     # decoded size over 8 KB
    assert not packs.valid_preview("data:image/jpeg;base64," + base64.b64encode(b"GIF89a-not-a-jpeg").decode())
    assert not packs.valid_preview(None) and not packs.valid_preview(5)


def test_listing_exposes_preview_and_category_before_install_and_drops_invalid_previews(client, pack_env):
    pack_env("overlay-a", "overlay", {"a.mp4": b"x"})
    pack_env("overlay-b", "overlay", {"b.mp4": b"x"})
    packs.CATALOG[0].update(category="Luz", preview=tiny_jpeg_uri())
    packs.CATALOG[1].update(category="Luz", preview="javascript:alert(1)")
    data = {p["id"]: p for p in client.get("/api/packs?kind=overlay").get_json()["packs"]}
    assert data["overlay-a"]["installed"] is False and data["overlay-a"]["preview"].startswith("data:image/jpeg;base64,")
    assert data["overlay-a"]["category"] == "Luz"
    assert "preview" not in data["overlay-b"]


def test_default_listing_hides_overlay_packs_so_the_stickers_tab_is_unchanged(client, pack_env):
    pack_env("stk", "stickers", {"a.png": b"x"})
    pack_env("overlay-a", "overlay", {"a.mp4": b"x"})
    assert [p["id"] for p in client.get("/api/packs").get_json()["packs"]] == ["stk"]
    assert [p["id"] for p in client.get("/api/packs?kind=overlay").get_json()["packs"]] == ["overlay-a"]


# ---------- looping ----------
def test_looping_rule_covers_gif_webm_and_overlay_mp4_only():
    assert tr.is_looping_asset({"path": "/x/clip_anim_ab12.webm"})
    assert tr.is_looping_asset({"path": "/x/pack_overlay-nieve_loop_ab12.mp4"})
    assert not tr.is_looping_asset({"path": "/x/pack_overlay-nieve_loop_ab12.webm"})
    assert not tr.is_looping_asset({"path": "/x/plain.mp4"}) and not tr.is_looping_asset({})
    assert tr.is_animated_sticker({"path": "/x/clip_anim_ab12.webm"}) and not tr.is_animated_sticker({"path": "/x/a_loop_1.mp4"})


@needs_ffmpeg
def test_imported_overlay_item_loops_in_the_library_and_the_export(client, pack_env, tmp_path):
    pack_env("overlay-loop", "overlay", {"loop.mp4": make_mp4(tmp_path / "s.mp4"), "loop.jpg": b"\xff\xd8\xff\xd9"})
    assert install(client, "overlay-loop")["status"] == "done"
    r = client.post("/api/packs/overlay-loop/items/loop.mp4/import")
    assert r.status_code == 200, r.get_json()
    aid = r.get_json()["asset_id"]
    asset = next(a for a in client.get("/api/assets").get_json() if a["id"] == aid)
    assert asset["loops"] is True
    from app import db
    row = dict(db.one("SELECT * FROM assets WHERE id=?", (aid,)))
    clip = {"id": "o", "track": "v1", "type": "video", "asset": aid, "start": 0, "dur": 4, "in": 0, "speed": 1, "x": .5, "y": .5,
            "scale": 1, "fit": "fill", "blend": "screen"}
    proj = {"aspect": "9:16", "fps": 10, "tracks": [{"id": "v1", "kind": "video"}], "clips": [clip]}
    inputs = tr.build_command(proj, {aid: row}, 72, 128, 10)[0]
    i = inputs.index(row["path"])
    assert "-stream_loop" in inputs[:i] and inputs[inputs.index("-stream_loop") + 1] == "-1"
    assert "libvpx-vp9" not in inputs


# ---------- generator ----------
def load_generator():
    spec = importlib.util.spec_from_file_location("build_overlays", ROOT / "packaging" / "packs" / "build_overlays.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_generator_defines_one_effect_per_catalog_entry():
    gen = load_generator()
    assert {f"overlay-{e}" for e in gen.EFFECTS} == {p["id"] for p in overlay_packs()}
    assert {e for e, m in gen.EFFECTS.items() if m["batch"] == "packs-3"} == PACKS_3_IDS
    assert len([e for e, m in gen.EFFECTS.items() if m["batch"] == "packs-2"]) == 16
    for eid, meta in gen.EFFECTS.items():
        assert meta["category"] in OVERLAY_CATEGORIES and meta["label"], eid


@needs_ffmpeg
@pytest.mark.parametrize("effect", ["nieve", "falla"])
def test_generator_output_decodes(tmp_path, effect):
    gen = load_generator()
    info = gen.build_effect(effect, tmp_path, seconds=1)
    with zipfile.ZipFile(info["zip"]) as z:
        assert sorted(z.namelist()) == ["LICENSE.txt", f"{effect}.jpg", f"{effect}.mp4"]
        assert "CC0" in z.read("LICENSE.txt").decode() and "ClipForge" in z.read("LICENSE.txt").decode()
        z.extract(f"{effect}.mp4", tmp_path / "x")
    done = subprocess.run([ffbin("ffmpeg"), "-v", "error", "-i", str(tmp_path / "x" / f"{effect}.mp4"), "-f", "null", "-"],
                          capture_output=True, text=True)
    assert done.returncode == 0 and not done.stderr.strip()
    assert info["size_bytes"] == Path(info["zip"]).stat().st_size and len(info["sha256"]) == 64
    assert packs.valid_preview(info["preview"])


def test_effect_tiles_sample_image_is_bundled_small_and_served(client):
    sample = ROOT / "backend" / "app" / "static" / "img" / "fx-sample.jpg"
    assert 0 < sample.stat().st_size <= 40 * 1024 and sample.read_bytes()[:3] == b"\xff\xd8\xff"
    r = client.get("/img/fx-sample.jpg")
    assert r.status_code == 200 and r.mimetype == "image/jpeg"


@needs_ffmpeg
def test_generator_is_reproducible(tmp_path):
    gen = load_generator()
    a = gen.build_effect("estrellas", tmp_path / "a", seconds=1)
    b = gen.build_effect("estrellas", tmp_path / "b", seconds=1)
    assert a["sha256"] == b["sha256"]
