"""Flip (S4) and blend modes (S6) in the export filter graph."""
import json
import re
from pathlib import Path

import pytest

from app import timeline_render as tr

ASSET_PATH = str(Path(__file__).resolve())
W, H, FPS = 360, 640, 30
SNAPSHOT = Path(__file__).parent / "snapshots" / "flip_blend_build_command.json"


def _assets():
    return {1: {"path": ASSET_PATH, "width": 640, "height": 360, "has_audio": 1, "duration_ms": 20000, "name": "a"},
            2: {"path": ASSET_PATH, "width": 640, "height": 360, "has_audio": 0, "duration_ms": 20000, "name": "b"}}


def _clip(cid, start, dur, **kw):
    c = {"id": cid, "track": "v1", "type": "video", "asset": 1, "start": start, "dur": dur, "in": 2.0, "speed": 1,
         "x": .5, "y": .5, "scale": 1, "fit": "fill"}
    c.update(kw)
    return c


def _proj(clips):
    return {"aspect": "9:16", "fps": FPS, "tracks": [{"id": "v1", "kind": "video"}, {"id": "v2", "kind": "video"}], "clips": clips}


def _graph(clips):
    return tr.build_command(_proj(clips), _assets(), W, H, FPS)[2]


def _normalized(clips):
    inputs, maps, graph, *_ = tr.build_command(_proj(clips), _assets(), W, H, FPS)
    return json.loads(json.dumps({"inputs": inputs, "maps": maps, "graph": graph}).replace(json.dumps(ASSET_PATH)[1:-1], "ASSET"))


def _clip_chain(graph, input_index=0):
    return next(line for line in graph.split(";\n") if line.startswith(f"[{input_index}:v]"))


def _assert_wired(graph):
    """Every filter output label is consumed exactly once and every consumed label exists."""
    made, used = [], []
    for line in graph.split(";\n"):
        head = re.match(r"(?:\[[\w:]+\])*", line).group(0)
        tail = re.search(r"(?:\[\w+\])+$", line)
        used += [i for i in re.findall(r"\[([\w:]+)\]", head) if not re.fullmatch(r"\d+:[va]", i)]
        made += re.findall(r"\[(\w+)\]", tail.group(0)) if tail else []
    assert sorted(used) == sorted(m for m in made if m not in ("vout", "aout")), (sorted(used), sorted(made))


# ---- flip ----
@pytest.mark.parametrize("fields, present, absent", [
    ({"flipH": True}, ["hflip"], ["vflip"]),
    ({"flipV": True}, ["vflip"], ["hflip"]),
    ({"flipH": True, "flipV": True}, ["hflip", "vflip"], []),
    ({}, [], ["hflip", "vflip"]),
    ({"flipH": False, "flipV": None}, [], ["hflip", "vflip"]),
    ({"flipH": "yes", "flipV": 1}, [], ["hflip", "vflip"]),       # only real booleans count
])
def test_flip_adds_hflip_and_vflip_to_the_clip_chain(fields, present, absent):
    chain = _clip_chain(_graph([_clip("a", 0, 4, **fields)]))
    for name in present:
        assert re.search(rf"(^|,){name}(,|\[)", chain), chain
    for name in absent:
        assert name not in chain


def test_flip_happens_before_rotation_like_the_preview():
    chain = _clip_chain(_graph([_clip("a", 0, 4, flipH=True, rot=30)]))
    assert chain.index("hflip") < chain.index("rotate=")


def test_flip_works_on_images():
    clip = {"id": "i", "track": "v1", "type": "image", "asset": 2, "start": 0, "dur": 2, "x": .5, "y": .5, "scale": 1, "fit": "fit", "flipV": True}
    assert "vflip" in _clip_chain(_graph([clip]))


# ---- blend ----
@pytest.mark.parametrize("mode", ["screen", "multiply", "overlay", "lighten", "darken", "difference", "addition"])
def test_blend_mode_uses_ffmpeg_blend_on_the_composited_base(mode):
    graph = _graph([_clip("a", 0, 4, track="v2"), _clip("b", 1, 2, asset=2, blend=mode)])
    assert f"blend=all_mode={mode}" in graph
    assert "alphaextract" in graph and "alphamerge" in graph      # the clip's alpha masks the blended result
    _assert_wired(graph)


@pytest.mark.parametrize("value", [None, "normal", "", "bogus", "screen; drawtext", 3, ["screen"]])
def test_normal_absent_or_invalid_blend_keeps_the_plain_overlay(value):
    clips = [_clip("a", 0, 4, track="v2"), _clip("b", 1, 2, asset=2)]
    plain = _graph(clips)
    clips[1]["blend"] = value
    assert _graph(clips) == plain
    assert "blend=" not in plain


def test_blend_respects_the_clip_time_range_and_opacity():
    graph = _graph([_clip("a", 0, 4, track="v2"), _clip("b", 1, 2, asset=2, blend="screen", opacity=.5)])
    assert "colorchannelmixer=aa=0.500" in graph
    last = [line for line in graph.split(";\n") if "overlay=" in line][-1]
    assert "enable='between(t,1.000,3.000)'" in last


def test_blend_composes_with_a_transition_and_a_flip():
    clips = [_clip("a", 0, 4), _clip("b", 4, 3, asset=2, blend="multiply", flipH=True, transIn={"type": "wipe", "dur": .6})]
    graph = _graph(clips)
    assert graph.count("blend=all_mode=multiply") == 2        # the wipe head and the rest each blend
    _assert_wired(graph)


def test_blend_on_the_first_clip_blends_against_the_background():
    graph = _graph([_clip("a", 0, 4, blend="screen")])
    assert "[base]" in graph and "blend=all_mode=screen" in graph
    _assert_wired(graph)


def test_new_fields_snapshot():
    got = _normalized([_clip("a", 0, 4, track="v2", flipH=True, rot=15), _clip("b", 1, 2, asset=2, blend="screen", flipV=True, opacity=.8)])
    if not SNAPSHOT.exists():  # pragma: no cover - generated once from the reviewed renderer
        SNAPSHOT.parent.mkdir(exist_ok=True)
        SNAPSHOT.write_text(json.dumps(got, indent=1))
    assert got == json.loads(SNAPSHOT.read_text())


# ---- real FFmpeg: the rendered pixels, not only the graph text ----
import subprocess

from app.ffmpeg_utils import ffbin

ffmpeg_missing = pytest.mark.skipif(not ffbin("ffmpeg"), reason="FFmpeg not available")


def _source(path, color, w=64, h=64, extra=""):
    subprocess.run([ffbin("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:s={w}x{h}:r=10:d=1{extra}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)


def _pixels(video, points, size=240, at=0):
    raw = subprocess.run([ffbin("ffmpeg"), "-v", "error", "-ss", str(at), "-i", str(video), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    assert len(raw) == size * size * 3
    return [tuple(raw[(y * size + x) * 3:(y * size + x) * 3 + 3]) for x, y in points]


def _render(tmp_path, clips, assets, name):
    proj = {"aspect": "1:1", "fps": 10, "tracks": [{"id": "v1", "kind": "video"}, {"id": "v2", "kind": "video"}], "clips": clips}
    out = tmp_path / name
    tr.render_project(proj, assets, {"resolution": "240", "fps": 10, "quality": "ligera"}, lambda *_: None, out)
    return out


@ffmpeg_missing
def test_flip_and_blend_change_the_rendered_pixels(tmp_path):
    pattern, gray = tmp_path / "pattern.mp4", tmp_path / "gray.mp4"
    _source(pattern, "red", extra=",drawbox=x=32:y=0:w=32:h=64:c=blue:t=fill")      # left half red, right half blue
    _source(gray, "0x808080")
    assets = {1: {"path": str(pattern), "width": 64, "height": 64, "has_audio": 0, "name": "p"},
              2: {"path": str(gray), "width": 64, "height": 64, "has_audio": 0, "name": "g"}}
    base = {"asset": 1, "in": 0, "fit": "fill", "track": "v2"}
    plain = _render(tmp_path, [_clip("a", 0, 1, **base)], assets, "plain.mp4")
    flipped = _render(tmp_path, [_clip("a", 0, 1, flipH=True, **base)], assets, "flipped.mp4")
    left, right = (20, 120), (220, 120)
    (pl, pr), (fl, fr) = _pixels(plain, [left, right]), _pixels(flipped, [left, right])
    assert pl[0] > 200 and pl[2] < 60 and pr[2] > 200 and pr[0] < 60          # red | blue
    assert fl[2] > 200 and fl[0] < 60 and fr[0] > 200 and fr[2] < 60          # blue | red: mirrored

    top = _clip("t", 0, 1, asset=2, scale=.5, blend="screen")
    top["in"] = 0
    blended = _render(tmp_path, [top, _clip("a", 0, 1, **base)], assets, "blended.mp4")
    covered, outside = _pixels(blended, [(100, 120), (20, 120)])
    assert covered[0] > 230 and 90 < covered[1] < 170 and 90 < covered[2] < 170   # red screen gray = (255, 128, 128)
    assert outside[0] > 200 and outside[1] < 60 and outside[2] < 60               # base untouched outside the layer
    normal = _render(tmp_path, [{**top, "blend": "normal"}, _clip("a", 0, 1, **base)], assets, "normal.mp4")
    assert _pixels(normal, [(100, 120)])[0][0] < 170                              # the plain path covers the base with gray
    # the blend only lasts as long as the clip: before it starts the base passes through unchanged
    late = _render(tmp_path, [{**top, "start": .5, "dur": .5}, _clip("a", 0, 1, **base)], assets, "late.mp4")
    before, during = _pixels(late, [(100, 120)], at=.1)[0], _pixels(late, [(100, 120)], at=.7)[0]
    assert before[1] < 60 and during[1] > 90 and during[0] > 230
