"""Caption template catalogue (S6): ~30 presets in categories, valid ASS, accepted by FFmpeg."""
import subprocess

import pytest

from app import ai
from app import timeline_render as tr
from app.subs_ass import build_ass

LEGACY = {"clasico", "karaoke", "neon", "caja", "impacto", "pop"}
STYLE_KEYS = {"label", "cat", "font", "base", "hl", "key", "out", "ow", "shadow", "upper", "box", "glow", "anim"}
CATS = {"clasica", "palabra", "brillo", "resaltado", "monolinea", "multilinea", "enmarcado", "redes"}


def test_there_are_about_thirty_presets_in_the_requested_categories():
    assert len(ai.CAPTION_PRESETS) >= 30
    assert LEGACY <= set(ai.CAPTION_PRESETS)
    assert {p["cat"] for p in ai.CAPTION_PRESETS.values()} == CATS
    assert {c for c, _ in ai.CAPTION_CATEGORIES} == CATS


def test_legacy_presets_keep_their_values():
    k = ai.CAPTION_PRESETS["karaoke"]
    assert (k["font"], k["base"], k["hl"], k["ow"], k["upper"], k["anim"]) == ("Arial Black", "#FFFFFF", "#FFE14A", .10, True, True)
    assert ai.CAPTION_PRESETS["neon"]["glow"] is True and ai.CAPTION_PRESETS["caja"]["box"] is True


def test_presets_use_only_known_keys_and_colours():
    import re
    for name, p in ai.CAPTION_PRESETS.items():
        assert set(p) <= STYLE_KEYS, name
        for k in ("base", "hl", "key", "out"):
            assert p.get(k) is None or re.fullmatch(r"#[0-9A-F]{6}", p[k]), (name, k)
        assert p["label"].strip()


def test_caption_style_strips_catalogue_metadata():
    st = ai.caption_style("neon")
    assert "cat" not in st and "label" not in st and st["preset"] == "neon"


def test_labels_are_unique():
    labels = [p["label"] for p in ai.CAPTION_PRESETS.values()]
    assert len(labels) == len(set(labels))


def _proj(style):
    words = [["Hola", 0, .4], ["a", .4, .6], ["todos", .6, 1.1]]
    return {"aspect": "9:16", "fps": 30, "captionStyle": style,
            "tracks": [{"id": "v1", "kind": "video"}, {"id": "c1", "kind": "caption"}],
            "clips": [{"id": "a", "track": "v1", "type": "video", "asset": 1, "start": 0, "dur": 2, "in": 0, "speed": 1, "x": .5, "y": .5, "scale": 1, "fit": "fill"},
                      {"id": "c", "track": "c1", "type": "caption", "start": 0, "dur": 1.2, "x": .5, "y": .8, "caption": {"words": words}}]}


@pytest.mark.parametrize("name", sorted(ai.CAPTION_PRESETS))
def test_every_preset_builds_a_valid_ass(name):
    ass = build_ass(_proj(ai.caption_style(name)), 1080, 1920, 2)
    assert ass.count("Dialogue:") >= 1 and "HOLA" in ass.upper()


def test_real_ffmpeg_renders_every_preset(tmp_path):
    from app.ffmpeg_utils import ffbin
    ff = ffbin("ffmpeg")
    if not ff:
        pytest.skip("FFmpeg not available")
    src = tmp_path / "src.mp4"
    subprocess.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=2", "-pix_fmt", "yuv420p", str(src)], check=True)
    a = {"path": str(src), "width": 320, "height": 180, "has_audio": 0, "duration_ms": 2000, "name": "s"}
    for name in sorted(ai.CAPTION_PRESETS):
        proj = _proj(ai.caption_style(name))
        inputs, maps, graph, _w, D, _a = tr.build_command(proj, {1: a}, 144, 256, 30)
        (tmp_path / "subs.ass").write_text(build_ass(proj, 144, 256, D), encoding="utf-8")
        (tmp_path / "g.txt").write_text(graph, encoding="utf-8")
        out = tmp_path / f"{name}.mp4"
        r = None
        for opt in (["-/filter_complex", "g.txt"], ["-filter_complex_script", "g.txt"]):
            r = subprocess.run([ff, "-y", "-v", "error", *inputs, *opt, *maps, "-frames:v", "5", str(out)], cwd=tmp_path, capture_output=True, text=True)
            if r.returncode == 0:
                break
        assert r.returncode == 0, (name, r.stderr[-400:])


def test_presets_endpoint_serves_categories(client):
    d = client.get("/api/presets").get_json()
    assert len(d["caption"]) >= 30
    assert all(p.get("cat") for p in d["caption"].values())
    assert {c[0] for c in d["caption_categories"]} == CATS
