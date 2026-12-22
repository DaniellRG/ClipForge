"""Installed pack fonts reach the renderer (S6): the ass filter gets a fontsdir only when fonts exist."""
import subprocess
from pathlib import Path

import pytest

from app import packs
from app import timeline_render as tr

W, H, FPS = 360, 640, 30
ASSET = {"path": str(Path(__file__).resolve()), "width": 640, "height": 360, "has_audio": 0, "duration_ms": 20000, "name": "a"}


def _proj():
    return {"aspect": "9:16", "fps": FPS,
            "tracks": [{"id": "v1", "kind": "video"}, {"id": "t1", "kind": "text"}],
            "clips": [{"id": "a", "track": "v1", "type": "video", "asset": 1, "start": 0, "dur": 3, "in": 0, "speed": 1, "x": .5, "y": .5, "scale": 1, "fit": "fill"},
                      {"id": "t", "track": "t1", "type": "text", "start": 0, "dur": 2, "x": .5, "y": .5,
                       "text": {"content": "Hola", "font": "Anton", "color": "#ffffff", "size": .06, "anim": "none"}}]}


def _graph():
    return tr.build_command(_proj(), {1: ASSET}, W, H, FPS)[2]


def test_without_a_fonts_folder_the_ass_filter_is_unchanged(monkeypatch, tmp_path):
    monkeypatch.setattr(packs, "fonts_dir", lambda: tmp_path / "missing")
    assert "ass=subs.ass[vout]" in _graph()
    assert "fontsdir" not in _graph()


def test_an_empty_or_font_less_folder_is_ignored(monkeypatch, tmp_path):
    (tmp_path / "readme.txt").write_text("x")
    monkeypatch.setattr(packs, "fonts_dir", lambda: tmp_path)
    assert "ass=subs.ass[vout]" in _graph()


def test_installed_fonts_add_an_escaped_fontsdir(monkeypatch, tmp_path):
    d = tmp_path / "_fonts"
    d.mkdir()
    (d / "Anton-Regular.ttf").write_bytes(b"x")
    monkeypatch.setattr(packs, "fonts_dir", lambda: d)
    g = _graph()
    posix = d.as_posix().replace(":", "\\:")
    assert f"ass=subs.ass:fontsdir='{posix}'[vout]" in g
    assert "\\\\" not in g   # no raw Windows backslashes reach the graph


def _ffmpeg():
    from app.ffmpeg_utils import ffbin
    ff = ffbin("ffmpeg")
    if not ff:
        pytest.skip("FFmpeg not available")
    return ff


def test_real_ffmpeg_accepts_the_fontsdir_graph(monkeypatch, tmp_path):
    ff = _ffmpeg()
    d = tmp_path / "_fonts"
    d.mkdir()
    sys_font = Path("C:/Windows/Fonts/arial.ttf")
    if sys_font.is_file():
        (d / "Arial-Regular.ttf").write_bytes(sys_font.read_bytes())
    else:
        (d / "x.ttf").write_bytes(b"not a font")   # libass ignores it; the graph must still parse
    monkeypatch.setattr(packs, "fonts_dir", lambda: d)
    src = tmp_path / "src.mp4"
    subprocess.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=3", "-pix_fmt", "yuv420p", str(src)], check=True)
    a = {**ASSET, "path": str(src), "width": 320, "height": 180}
    from app.subs_ass import build_ass
    inputs, maps, graph, _w, D, _a = tr.build_command(_proj(), {1: a}, 144, 256, FPS)
    (tmp_path / "subs.ass").write_text(build_ass(_proj(), 144, 256, D), encoding="utf-8")
    (tmp_path / "g.txt").write_text(graph, encoding="utf-8")
    out = tmp_path / "o.mp4"
    r = None
    for opt in (["-/filter_complex", "g.txt"], ["-filter_complex_script", "g.txt"]):
        r = subprocess.run([ff, "-y", "-v", "error", *inputs, *opt, *maps, "-t", "1", str(out)], cwd=tmp_path, capture_output=True, text=True)
        if r.returncode == 0:
            break
    assert r.returncode == 0, r.stderr[-800:]
    assert out.stat().st_size > 0
