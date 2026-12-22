"""Shape kinds in the export (S7): rect keeps the old drawbox, other kinds are masks built with FFmpeg only."""
import subprocess

import pytest

from app import timeline_render as tr
from app.ffmpeg_utils import ffbin

W, H, FPS = 360, 640, 30
needs_ffmpeg = pytest.mark.skipif(not ffbin("ffmpeg"), reason="ffmpeg not available")


def _clip(shape, **kw):
    c = {"id": "s1", "track": "v1", "type": "shape", "start": 0, "dur": 1, "x": .5, "y": .5, "scale": 1, "opacity": 1, "shape": shape}
    c.update(kw)
    return c


def _proj(*clips):
    return {"aspect": "9:16", "fps": FPS, "tracks": [{"id": "v1", "kind": "video"}], "clips": list(clips)}


def _graph(*clips):
    return tr.build_command(_proj(*clips), {}, W, H, FPS)[2]


OLD = "[base]drawbox=x=36:y=525:w=288:h=50:color=0xff2e63@1.00:t=fill:enable='between(t,0.000,3.000)'[o1]"


def test_rect_without_kind_keeps_the_exact_old_drawbox():
    g = _graph(_clip({"w": .8, "h": .08, "color": "#ff2e63"}, y=.86, dur=3))
    assert OLD in g and "geq" not in g


@pytest.mark.parametrize("kind", ["rect", "bogus", None, 3])
def test_rect_or_unknown_kind_is_the_same_graph_as_no_kind(kind):
    base = _graph(_clip({"w": .8, "h": .08, "color": "#ff2e63"}, y=.86, dur=3))
    assert _graph(_clip({"kind": kind, "w": .8, "h": .08, "color": "#ff2e63"}, y=.86, dur=3)) == base


def test_circle_builds_a_small_masked_source_and_overlays_it_in_its_window():
    g = _graph(_clip({"kind": "ellipse", "w": .5, "h": .28125, "color": "#ff0000"}, start=1, dur=2))
    assert "drawbox" not in g and "color=c=0xff0000:s=180x180" in g and "geq=" in g
    assert "loop=loop=-1:size=1" in g and "overlay=" in g and "between(t,1.000,3.000)" in g


def test_rotation_and_opacity_are_honoured_for_non_rect_kinds():
    g = _graph(_clip({"kind": "star", "w": .5, "h": .28, "color": "#00ff00"}, rot=30, opacity=.5))
    assert "rotate=a=" in g and "c=none" in g and "colorchannelmixer=aa=0.50" in g
    g0 = _graph(_clip({"kind": "star", "w": .5, "h": .28, "color": "#00ff00"}))
    assert "rotate=" not in g0 and "colorchannelmixer" not in g0


def test_colour_cannot_inject_filter_syntax():
    g = _graph(_clip({"kind": "ellipse", "w": .5, "h": .28, "color": "red[x];nullsink"}))
    assert "nullsink" not in g and "color=c=0x000000:" in g


def _render(*clips, t=0.5):
    cmd = ["-v", "error", "-filter_complex", tr.build_command(_proj(*clips), {}, W, H, FPS)[2], "-map", "[vout]",
           "-ss", str(t), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    done = subprocess.run([ffbin("ffmpeg"), *cmd], capture_output=True, timeout=120)
    assert done.returncode == 0, done.stderr.decode(errors="replace")
    assert len(done.stdout) == W * H * 3
    return lambda x, y: tuple(done.stdout[(y * W + x) * 3:(y * W + x) * 3 + 3])


RED = (255, 0, 0)
BLACK = (0, 0, 0)


def _near(a, b, tol=12):
    return all(abs(p - q) <= tol for p, q in zip(a, b))


@needs_ffmpeg
def test_circle_renders_the_colour_in_the_centre_and_not_in_the_corner():
    px = _render(_clip({"kind": "ellipse", "w": .5, "h": .28125, "color": "#ff0000"}))   # 180x180 at the centre of 360x640
    assert _near(px(180, 320), RED)
    assert _near(px(92, 232), BLACK)            # bounding-box corner stays background
    assert _near(px(180, 232 + 2), RED) and _near(px(10, 10), BLACK)


@needs_ffmpeg
def test_shape_is_only_visible_inside_its_window():
    c = _clip({"kind": "ellipse", "w": .5, "h": .28125, "color": "#ff0000"}, start=1, dur=1)
    assert _near(_render(c, t=0.3)(180, 320), BLACK)
    assert _near(_render(c, t=1.5)(180, 320), RED)


@needs_ffmpeg
def test_ring_is_hollow():
    px = _render(_clip({"kind": "ring", "w": .5, "h": .28125, "color": "#ff0000", "stroke": .1}))
    assert _near(px(180, 320), BLACK) and _near(px(180 + 85, 320), RED)


@needs_ffmpeg
def test_outline_is_a_frame():
    px = _render(_clip({"kind": "outline", "w": .5, "h": .28125, "color": "#ff0000", "stroke": .1}))
    assert _near(px(180, 320), BLACK) and _near(px(92 + 3, 232 + 3), RED)


@needs_ffmpeg
def test_triangle_points_up():
    px = _render(_clip({"kind": "triangle", "w": .5, "h": .28125, "color": "#ff0000"}))
    assert _near(px(180, 232 + 4), RED) and _near(px(94, 232 + 4), BLACK) and _near(px(100, 232 + 175), RED)


@needs_ffmpeg
def test_star_has_its_centre_filled_and_notch_between_points_empty():
    px = _render(_clip({"kind": "star", "w": .5, "h": .28125, "color": "#ff0000"}))
    assert _near(px(180, 232 + 95), RED) and _near(px(92 + 2, 232 + 2), BLACK) and _near(px(180, 232 + 8), RED)


@needs_ffmpeg
def test_heart_has_a_cleft_on_top_and_a_tip_below():
    px = _render(_clip({"kind": "heart", "w": .5, "h": .28125, "color": "#ff0000"}))
    assert _near(px(180, 232 + 60), RED) and _near(px(180, 232 + 4), BLACK)      # cleft at the top centre
    assert _near(px(180, 232 + 170), RED) and _near(px(92 + 3, 232 + 175), BLACK)


@needs_ffmpeg
def test_arrow_and_bubble_and_diamond_and_pill_render():
    arrow = _render(_clip({"kind": "arrow", "w": .5, "h": .28125, "color": "#ff0000"}))
    assert _near(arrow(100, 320), RED) and _near(arrow(100, 240), BLACK) and _near(arrow(260, 320), RED)
    bubble = _render(_clip({"kind": "bubble", "w": .5, "h": .28125, "color": "#ff0000"}))
    assert _near(bubble(180, 300), RED) and _near(bubble(92 + 25, 232 + 170), RED) and _near(bubble(92 + 150, 232 + 170), BLACK)
    diamond = _render(_clip({"kind": "diamond", "w": .5, "h": .28125, "color": "#ff0000"}))
    assert _near(diamond(180, 320), RED) and _near(diamond(100, 240), BLACK)
    pill = _render(_clip({"kind": "pill", "w": .5, "h": .28125, "color": "#ff0000"}))
    assert _near(pill(180, 320), RED) and _near(pill(93, 233), BLACK)


@needs_ffmpeg
def test_opacity_blends_with_the_background():
    px = _render(_clip({"kind": "ellipse", "w": .5, "h": .28125, "color": "#ff0000"}, opacity=.5))
    r, g, b = px(180, 320)
    assert 100 <= r <= 155 and g < 12 and b < 12


@needs_ffmpeg
def test_rotation_moves_the_shape():
    # A wide thin pill rotated 90 degrees becomes tall: a pixel above the centre turns red, one beside it goes black.
    s = {"kind": "pill", "w": .8, "h": .05, "color": "#ff0000"}
    flat = _render(_clip(s))
    turned = _render(_clip(s, rot=90))
    assert _near(flat(250, 320), RED) and _near(flat(180, 250), BLACK)
    assert _near(turned(180, 250), RED) and _near(turned(250, 320), BLACK)
