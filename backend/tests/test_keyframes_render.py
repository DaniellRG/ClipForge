"""Keyframes (S1) and clip animations (S2) in the export: shared vectors, the filter graph and real FFmpeg pixels."""
import json
import math
import subprocess
from pathlib import Path

import pytest

from app import timeline_render as tr
from app.ffmpeg_utils import ffbin

ASSET_PATH = str(Path(__file__).resolve())
VECTORS = json.loads((Path(__file__).parent / "snapshots" / "keyframe_vectors.json").read_text(encoding="utf-8"))
W, H, FPS = 360, 640, 30
ffmpeg_missing = pytest.mark.skipif(not ffbin("ffmpeg"), reason="FFmpeg not available")


def _assets():
    return {1: {"path": ASSET_PATH, "width": 640, "height": 360, "has_audio": 0, "duration_ms": 20000, "name": "a"}}


def _clip(cid="a", start=0, dur=4, **kw):
    c = {"id": cid, "track": "v1", "type": "video", "asset": 1, "start": start, "dur": dur, "in": 0, "speed": 1,
         "x": .5, "y": .5, "scale": 1, "fit": "fill"}
    c.update(kw)
    return c


def _graph(clips):
    proj = {"aspect": "9:16", "fps": FPS, "tracks": [{"id": "v1", "kind": "video"}], "clips": clips}
    return tr.build_command(proj, _assets(), W, H, FPS)[2]


def _lines(graph):
    return graph.split(";\n")


# ---- shared vectors (the same file feeds backend/tests/js/keyframes.test.mjs) ----

def test_shared_easing_vectors():
    for v in VECTORS["ease"]:
        assert tr.ease(v["kind"], v["p"]) == pytest.approx(v["expect"], abs=1e-9)


def test_shared_value_at_vectors():
    for v in VECTORS["valueAt"]:
        assert tr.value_at(v["keys"], v["t"], v["fallback"]) == pytest.approx(v["expect"], abs=1e-9)


def test_shared_motion_vectors():
    for v in VECTORS["motion"]:
        m = tr.motion_at(v["clip"], v["rel"])
        for k, expected in v["expect"].items():
            assert m[k] == pytest.approx(expected, abs=1e-9), (v["clip"], v["rel"], k)


# ---- graph: byte-identical without the new fields, ignored when invalid ----

PLAIN = _graph([_clip()])


@pytest.mark.parametrize("extra", [
    {}, {"kf": None}, {"kf": {}}, {"kf": {"x": []}}, {"anim": None}, {"anim": {}},
    {"anim": {"in": {"type": "none", "dur": 1}, "loop": {"type": "none"}}},
])
def test_no_motion_keeps_the_graph_byte_identical(extra):
    assert _graph([_clip(**extra)]) == PLAIN


@pytest.mark.parametrize("extra", [
    {"kf": "x"}, {"kf": [1, 2]}, {"kf": {"x": "bad"}}, {"kf": {"x": [["a", "b"]]}}, {"kf": {"x": [[None, 1]]}},
    {"kf": {"x": [[float("nan"), 1], [1, float("inf")]]}}, {"kf": {"x": [[0]], "y": [5], "scale": [[0, "z"]]}},
    {"kf": {"bogus": [[0, 1]]}}, {"kf": {"opacity": [[True, False]]}},
    {"anim": "fade"}, {"anim": {"in": "fade"}}, {"anim": {"in": {"type": "nope", "dur": 1}}},
    {"anim": {"in": {"type": "__import__('os')", "dur": "x"}, "loop": {"type": 5, "speed": []}}},
])
def test_invalid_motion_data_is_ignored_without_a_crash(extra):
    assert _graph([_clip(**extra)]) == PLAIN


def test_invalid_ease_and_numbers_are_sanitized_not_trusted():
    g = _graph([_clip(kf={"x": [[0, .2, "evil;drawtext"], [1, .8, "linear"]]})])
    assert "evil" not in g and "drawtext" not in g
    g = _graph([_clip(anim={"in": {"type": "fade", "dur": "1;movie=x"}})])
    assert "movie" not in g


# ---- graph: the expected expressions for a keyed clip ----

def _overlay_line(graph):
    return next(line for line in _lines(graph) if "overlay=" in line and "[v1]" in line)


def test_keyed_position_becomes_a_time_expression_on_the_overlay():
    g = _graph([_clip(start=2, kf={"x": [[0, .2, "linear"], [1, .8, "linear"]]})])
    line = _overlay_line(g)
    assert "x='main_w*(" in line and "t-2.0000" in line           # clip-local time = t - start, as absolute knots
    assert ":y=main_h*0.5000-overlay_h/2" in line                # y is not keyed: the static form is kept
    assert "0.200000" in line and "0.800000" in line


def test_keyed_scale_and_rotation_use_frame_expressions_at_the_end_of_the_clip_chain():
    g = _graph([_clip(kf={"scale": [[0, 1, "linear"], [2, 2, "linear"]], "rot": [[0, 0, "linear"], [2, 90, "smooth"]]})])
    chain = next(l for l in _lines(g) if l.startswith("[0:v]"))
    assert "rotate=a='" in chain and "ow='ceil(hypot(iw,ih)/2)*2'" in chain
    assert chain.index("rotate=a='") < chain.index("scale=w='") and "eval=frame" in chain
    assert chain.index("scale=w='") > chain.index("trim=duration")          # varying frame sizes only reach the overlay
    assert "scale=trunc(iw*" not in chain                                   # the static scale is ignored once keyed


def test_keyed_opacity_is_stepped_per_frame_with_sendcmd_and_the_static_value_is_ignored():
    g = _graph([_clip(opacity=.5, kf={"opacity": [[0, 0, "linear"], [1, 1, "linear"]]})])
    chain = next(l for l in _lines(g) if l.startswith("[0:v]"))
    assert "sendcmd=c='" in chain and "colorchannelmixer@mo=aa=" in chain
    assert chain.index("sendcmd") < chain.index("colorchannelmixer@mo")
    assert "colorchannelmixer=aa=0.500" not in chain
    assert "0.0000 colorchannelmixer@mo aa 0.000" in chain
    assert "colorchannelmixer@mo aa 1.000" in chain                          # reaches 1 and stays there: no more commands after


def test_animation_fade_in_uses_opacity_steps_and_slide_uses_position():
    g = _graph([_clip(anim={"in": {"type": "fade", "dur": 1}})])
    assert "sendcmd" in g and "colorchannelmixer@mo" in g
    g = _graph([_clip(start=1, anim={"in": {"type": "left", "dur": 1}})])
    assert "x='main_w*(" in _overlay_line(g) and "sendcmd" not in g


def test_loop_animation_keeps_sampling_for_the_whole_clip():
    g = _graph([_clip(anim={"loop": {"type": "sway", "speed": 1}})])
    chain = next(l for l in _lines(g) if l.startswith("[0:v]"))
    assert "rotate=a='" in chain


def test_static_fields_still_apply_to_properties_that_are_not_keyed():
    g = _graph([_clip(rot=30, kf={"x": [[0, .2, "linear"], [1, .8, "linear"]]})])
    chain = next(l for l in _lines(g) if l.startswith("[0:v]"))
    assert "rotate=0.52360:c=none:ow=rotw" in chain


def test_motion_composes_with_flip_blend_and_slide_transition():
    clips = [_clip("a", 0, 2), _clip("b", 2, 2, flipH=True, blend="screen", kf={"x": [[0, .2], [1, .8]]}, transIn={"type": "slide", "dur": .5})]
    g = _graph(clips)
    assert "hflip" in g and "blend=all_mode=screen" in g and "main_w*max(0,1-(t-2.000)/0.500)" in g


def test_text_and_shapes_do_not_get_overlay_motion():
    proj = {"aspect": "9:16", "fps": FPS, "tracks": [{"id": "v1", "kind": "video"}], "clips": [
        {"id": "t", "track": "v1", "type": "text", "start": 0, "dur": 2, "x": .5, "y": .5, "scale": 1, "text": {"content": "Hi"}, "kf": {"x": [[0, .2], [1, .8]]}}]}
    g = tr.build_command(proj, {}, W, H, FPS)[2]
    assert "sendcmd" not in g and "ass=subs.ass" in g


# ---- real FFmpeg: the rendered motion ----

def _object_video(path, w=96, h=96):
    """A white square on black: the object's centroid is easy to measure."""
    subprocess.run([ffbin("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s={w}x{h}:r=30:d=3",
                    "-vf", f"drawbox=x={w // 4}:y={h // 4}:w={w // 2}:h={h // 2}:c=white:t=fill", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)


def _frame(video, at, size=240):
    raw = subprocess.run([ffbin("ffmpeg"), "-v", "error", "-ss", str(at), "-i", str(video), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         capture_output=True, check=True).stdout
    assert len(raw) == size * size
    return raw


def _centroid_x(raw, size=240):
    total = sum(1 for p in raw if p > 128) or 1
    return sum((i % size) for i, p in enumerate(raw) if p > 128) / total / size


def _mean(raw):
    return sum(raw) / len(raw)


def _render(tmp_path, clips, asset, name):
    proj = {"aspect": "1:1", "fps": 30, "tracks": [{"id": "v1", "kind": "video"}], "clips": clips}
    out = tmp_path / name
    assets = {1: {"path": str(asset), "width": 96, "height": 96, "has_audio": 0, "name": "o"}}
    tr.render_project(proj, assets, {"resolution": "240", "fps": 30, "quality": "ligera"}, lambda *_: None, out)
    return out


def _small(**kw):
    return _clip("a", 0, 2, scale=.4, fit="fit", **kw)


@ffmpeg_missing
def test_keyed_x_moves_the_rendered_object_by_sixty_percent_of_the_width(tmp_path):
    src = tmp_path / "obj.mp4"
    _object_video(src)
    out = _render(tmp_path, [_small(kf={"x": [[0, .2, "linear"], [1, .8, "linear"]]})], src, "move.mp4")
    c0, c1 = _centroid_x(_frame(out, 0)), _centroid_x(_frame(out, 1))
    assert c0 == pytest.approx(.2, abs=.04) and c1 == pytest.approx(.8, abs=.04)
    assert c1 - c0 == pytest.approx(.6, abs=.05)
    assert _centroid_x(_frame(out, 1.5)) == pytest.approx(.8, abs=.04)        # held after the last key


@ffmpeg_missing
def test_keyed_scale_changes_the_rendered_object_size(tmp_path):
    src = tmp_path / "obj.mp4"
    _object_video(src)
    out = _render(tmp_path, [_small(kf={"scale": [[0, .4, "linear"], [1, .8, "linear"]]})], src, "grow.mp4")
    area0 = sum(1 for p in _frame(out, 0) if p > 128)
    area1 = sum(1 for p in _frame(out, 1) if p > 128)
    assert area1 / area0 == pytest.approx(4, rel=.25)                          # twice the side, four times the area


@ffmpeg_missing
def test_fade_in_animation_makes_the_first_frame_darker(tmp_path):
    src = tmp_path / "obj.mp4"
    _object_video(src)
    out = _render(tmp_path, [_small(anim={"in": {"type": "fade", "dur": .5}})], src, "fade.mp4")
    first, later = _mean(_frame(out, 0)), _mean(_frame(out, 1.0))
    assert later > 8 and first < later * .3


@ffmpeg_missing
def test_keyed_opacity_steps_follow_the_keys(tmp_path):
    src = tmp_path / "obj.mp4"
    _object_video(src)
    out = _render(tmp_path, [_small(kf={"opacity": [[0, 1, "linear"], [1, 0, "linear"]]})], src, "out.mp4")
    start, mid, end = (_mean(_frame(out, t)) for t in (0, .5, 1.2))
    assert start > mid > end and end < start * .15 and mid == pytest.approx(start / 2, rel=.25)


@ffmpeg_missing
def test_slide_and_rotation_animations_render_without_errors(tmp_path):
    src = tmp_path / "obj.mp4"
    _object_video(src)
    out = _render(tmp_path, [_small(anim={"in": {"type": "left", "dur": .5}, "out": {"type": "zoomin", "dur": .5}, "loop": {"type": "sway", "speed": 1}})], src, "combo.mp4")
    assert _centroid_x(_frame(out, 0)) < .2                                     # starts to the left, then settles near the centre
    assert _centroid_x(_frame(out, 1)) == pytest.approx(.5, abs=.06)


@ffmpeg_missing
@pytest.mark.parametrize("kind", ["wipe", "zoom", "slide", "fade", "black"])
def test_every_transition_still_renders_with_keyed_motion_and_blend(tmp_path, kind):
    """Frame-size-changing scale cannot pass through the wipe/zoom per-frame filters: it is dropped there, everything else still moves."""
    src = tmp_path / "obj.mp4"
    _object_video(src)
    moving = _small(kf={"scale": [[0, .4], [1, .8]], "rot": [[0, 0], [1, 45]], "opacity": [[0, .5], [1, 1]], "x": [[0, .3], [1, .7]]},
                    anim={"in": {"type": "pop", "dur": .5}}, blend="screen")
    moving.update({"id": "b", "start": 2, "transIn": {"type": kind, "dur": .5}})
    out = _render(tmp_path, [_small(), moving], src, f"{kind}.mp4")
    assert out.stat().st_size > 0


def test_scale_keys_are_dropped_only_under_a_wipe_or_zoom_transition():
    clips = lambda kind: [_clip("a", 0, 2), _clip("b", 2, 2, transIn={"type": kind, "dur": .5}, scale=1.5, kf={"scale": [[0, 1], [1, 2]]})]
    for kind in ("wipe", "zoom"):
        chain = next(l for l in _lines(_graph(clips(kind))) if l.startswith("[1:v]"))
        assert "scale=trunc(iw*1.5000/2)*2" in chain and "eval=frame" not in chain.split("trim=")[0]
    chain = next(l for l in _lines(_graph(clips("fade"))) if l.startswith("[1:v]"))
    assert "scale=w='max(2" in chain and "scale=trunc(iw*1.5000" not in chain
