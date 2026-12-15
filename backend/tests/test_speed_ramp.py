"""Speed ramps (S5) in the export: shared vectors with speedramp.js, the filter graph, and a real FFmpeg render."""
import json
import re
import subprocess
from pathlib import Path

import pytest

from app import timeline_render as tr
from app.ffmpeg_utils import ffbin

ASSET_PATH = str(Path(__file__).resolve())
VECTORS = json.loads((Path(__file__).parent / "snapshots" / "speed_ramp_vectors.json").read_text(encoding="utf-8"))
W, H, FPS = 360, 640, 30
ffmpeg_missing = pytest.mark.skipif(not ffbin("ffmpeg"), reason="FFmpeg not available")
BULLET = [[0, 2], [.35, 2], [.5, .15], [.65, 2], [1, 2]]
HERO = [[0, 1], [.3, 1], [.45, .25], [.65, .25], [.8, 1], [1, 1]]


def _assets(audio=1):
    return {1: {"path": ASSET_PATH, "width": 640, "height": 360, "has_audio": audio, "duration_ms": 60000, "name": "a"}}


def _ramp(points=HERO, span=5.0, preset="hero"):
    return {"preset": preset, "points": points, "span": span}


def _clip(cid="a", start=0, dur=None, ramp=None, **kw):
    if dur is None:
        dur = 4
        if isinstance(ramp, dict) and tr.ramp_spec({"type": "video", "ramp": ramp}):
            dur = tr.ramp_duration(*tr.ramp_spec({"type": "video", "ramp": ramp}))
    c = {"id": cid, "track": "v1", "type": "video", "asset": 1, "start": start, "dur": dur, "in": 1.0, "speed": 1,
         "x": .5, "y": .5, "scale": 1, "fit": "fill"}
    if ramp is not None:
        c["ramp"] = ramp
    c.update(kw)
    return c


def _build(clips, audio=1):
    proj = {"aspect": "9:16", "fps": FPS, "tracks": [{"id": "v1", "kind": "video"}], "clips": clips}
    return tr.build_command(proj, _assets(audio), W, H, FPS)


def _lines(graph):
    return graph.split(";\n")


def _assert_wired(graph):
    made, used = [], []
    for line in _lines(graph):
        head = re.match(r"(?:\[[\w:]+\])*", line).group(0)
        tail = re.search(r"(?:\[\w+\])+$", line)
        used += [i for i in re.findall(r"\[([\w:]+)\]", head) if not re.fullmatch(r"\d+:[va]", i)]
        made += re.findall(r"\[(\w+)\]", tail.group(0)) if tail else []
    assert sorted(used) == sorted(m for m in made if m not in ("vout", "aout")), (sorted(used), sorted(made))


# ---- shared vectors (the same file feeds backend/tests/js/speedramp.test.mjs) ----

def test_shared_duration_vectors():
    for v in VECTORS["duration"]:
        assert tr.ramp_duration(v["span"], v["points"]) == pytest.approx(v["expect"], abs=1e-6)


def test_shared_source_time_vectors():
    for v in VECTORS["sourceTimeAt"]:
        assert tr.ramp_source_at(v["t"], v["span"], v["points"]) == pytest.approx(v["expect"], abs=1e-6)


def test_shared_speed_vectors():
    for v in VECTORS["speedAt"]:
        assert tr.ramp_speed_at(v["t"], v["span"], v["points"]) == pytest.approx(v["expect"], abs=1e-6)


def test_shared_segment_vectors():
    for v in VECTORS["segments"]:
        segs = tr.ramp_segments(v["span"], v["points"], v["maxOut"])
        assert len(segs) == len(v["expect"])
        for got, want in zip(segs, v["expect"]):
            for k in ("src0", "src1", "out0", "out1", "speed"):
                assert got[k] == pytest.approx(want[k], abs=1e-6), (v["points"], k)


def test_closed_forms():
    assert tr.ramp_duration(10, [[0, 2], [1, 2]]) == pytest.approx(5)
    assert tr.ramp_duration(6, [[0, 1], [1, 3]]) == pytest.approx(6 * 0.5493061443340549)   # ln(3) / 2


def test_points_are_clamped_sorted_and_limited():
    assert tr.ramp_points([[1, 50], [0, .001]]) == [[0, .1], [1, 10]]
    assert tr.ramp_points([[0, 1]]) is None
    assert tr.ramp_points([[i / 7, 1] for i in range(8)]) is None
    assert tr.ramp_points([[0, "x"], [1, 1]]) is None
    assert tr.ramp_points([[0, True], [1, 1]]) is None
    assert tr.ramp_points("nope") is None
    assert tr.ramp_points([[0, 1], [.5, 3], [.5, 2], [1, 1]]) == [[0, 1], [.5, 3], [1, 1]]


def test_segments_cover_the_span_in_pieces_of_at_most_a_tenth_of_a_second():
    span = 5.0
    total = tr.ramp_duration(span, BULLET)
    segs = tr.ramp_segments(span, BULLET)
    assert segs[0]["src0"] == 0 and segs[-1]["src1"] == pytest.approx(span)
    assert segs[-1]["out1"] == pytest.approx(total)
    assert all(s["out1"] - s["out0"] <= .1 + 1e-9 for s in segs)
    assert all(.1 - 1e-9 <= s["speed"] <= 10 + 1e-9 for s in segs)
    for a, b in zip(segs, segs[1:]):
        assert b["src0"] == a["src1"] and b["out0"] == a["out1"]


def test_ramp_spec_needs_a_valid_ramp_on_a_video_or_audio_clip():
    ok = _clip(ramp=_ramp())
    assert tr.ramp_spec(ok) is not None
    assert tr.ramp_spec(_clip()) is None
    assert tr.ramp_spec(_clip(ramp={"preset": "hero", "points": HERO})) is None                   # no span
    assert tr.ramp_spec(_clip(ramp={"preset": "x", "points": [[0, 1]], "span": 5})) is None
    assert tr.ramp_spec(_clip(ramp={"preset": "x", "points": HERO, "span": float("inf")})) is None
    assert tr.ramp_spec(_clip(ramp={"preset": "x", "points": HERO, "span": -1})) is None
    assert tr.ramp_spec(_clip(ramp="bogus")) is None
    assert tr.ramp_spec({**ok, "type": "image"}) is None


# ---- graph ----

PLAIN = _build([_clip(dur=4)])


def test_no_ramp_keeps_the_graph_byte_identical():
    again = _build([_clip(dur=4)])
    assert again[2] == PLAIN[2] and again[0] == PLAIN[0]
    assert "st(0," not in PLAIN[2]
    assert "setpts=(PTS-STARTPTS)/1.0000" in PLAIN[2]


def test_invalid_ramps_render_like_the_constant_speed():
    for bad in ({"preset": "hero", "points": HERO}, {"points": [[0, 1]], "span": 3}, "bogus", {"points": "x", "span": 3}):
        c = _clip(dur=4, ramp=bad)
        assert _build([c])[2] == PLAIN[2]


def test_ramped_video_chain_remaps_time_with_one_setpts_and_keeps_the_rest():
    ramp = _ramp()
    inputs, maps, graph, *_ = _build([_clip(ramp=ramp, flipH=True, blend="screen", kf={"x": [[0, .2, "linear"], [1, .8, "linear"]]})])
    chain = next(line for line in _lines(graph) if line.startswith("[0:v]"))
    assert "setpts='st(0,(PTS-STARTPTS)*TB);" in chain and "/TB'" in chain
    assert "setpts=(PTS-STARTPTS)/" not in chain
    assert "hflip" in chain
    assert "blend" in graph
    assert inputs[inputs.index("-t") + 1] == f"{ramp['span'] + .1:.3f}"
    assert "-ss" in inputs and inputs[inputs.index("-ss") + 1] == "1.000"
    _assert_wired(graph)


def test_ramped_video_time_map_matches_the_segments():
    ramp = _ramp(BULLET, 4.0, "bullet")
    chain = next(line for line in _lines(_build([_clip(ramp=ramp)])[2]) if line.startswith("[0:v]"))
    expr = re.search(r"setpts='st\(0,\(PTS-STARTPTS\)\*TB\);(.*)/TB'", chain).group(1)
    segs = tr.ramp_segments(4.0, BULLET, tr.ramp_export_max_out(tr.ramp_duration(4.0, BULLET)))

    def evaluate(T):
        text = expr.replace("ld(0)", f"({T})")
        return eval(text.replace("max(", "max_("), {"max_": max})   # the expression only uses numbers, + - * / and max
    for s in segs[::3]:
        assert evaluate(s["src0"]) == pytest.approx(s["out0"], abs=2e-3)
    assert evaluate(4.0) == pytest.approx(tr.ramp_duration(4.0, BULLET), abs=2e-3)


def test_ramped_audio_is_cut_into_segments_with_atempo_and_joined():
    ramp = _ramp()
    graph = _build([_clip(ramp=ramp)])[2]
    segs = tr.ramp_segments(ramp["span"], HERO, tr.ramp_export_max_out(tr.ramp_duration(ramp["span"], HERO)))
    lines = _lines(graph)
    split = next(line for line in lines if line.startswith("[0:a]"))
    assert f"asplit={len(segs)}" in split
    cuts = [line for line in lines if "atrim=start=" in line]
    assert len(cuts) == len(segs)
    assert any("atempo=" in line for line in cuts)
    assert f"concat=n={len(segs)}:v=0:a=1" in graph
    assert all(float(re.search(r"end=([\d.]+)", c).group(1)) - float(re.search(r"start=([\d.]+)", c).group(1)) > 0 for c in cuts)
    _assert_wired(graph)


def test_ramped_audio_follows_the_pitch_toggle():
    ramp = _ramp()
    tape = _build([_clip(ramp=ramp, audio={"pitchWithSpeed": True})])[2]
    cuts = [line for line in _lines(tape) if "atrim=start=" in line]
    assert any("asetrate=" in line for line in cuts) and not any("atempo" in line for line in cuts)
    keep = _build([_clip(ramp=ramp)])[2]
    assert not any("asetrate" in line for line in _lines(keep) if "atrim=start=" in line)


def test_clips_without_audio_get_no_audio_segments():
    graph = _build([_clip(ramp=_ramp())], audio=0)[2]
    assert "atrim=start=" not in graph and "concat=" not in graph


def test_long_ramps_are_coarsened_to_a_bounded_number_of_segments():
    ramp = _ramp([[0, 1], [1, 1]], 120.0, "custom")
    graph = _build([_clip(ramp=ramp)])[2]
    count = len([line for line in _lines(graph) if "atrim=start=" in line])
    assert 1 < count <= tr.RAMP_MAX_SEGMENTS
    assert tr.ramp_export_max_out(120.0) > .1 and tr.ramp_export_max_out(5.0) == pytest.approx(.1)


def test_ramped_clip_next_to_a_plain_one_keeps_both_wired():
    graph = _build([_clip("a", 0, ramp=_ramp()), _clip("b", 6, 3)])[2]
    _assert_wired(graph)
    assert graph.count("setpts='st(0,") == 1


# ---- real FFmpeg: the rendered duration ----

def _test_video(path, seconds=6):
    subprocess.run([ffbin("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=160x90:r=30:d={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(path)], check=True)


def _duration(path):
    out = subprocess.run([ffbin("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


@ffmpeg_missing
def test_bullet_ramp_renders_to_the_integral_duration(tmp_path):
    src = tmp_path / "src.mp4"
    _test_video(src)
    ramp = _ramp(BULLET, 5.0, "bullet")
    total = tr.ramp_duration(5.0, BULLET)
    clip = _clip(ramp=ramp, **{"in": 0.0})
    proj = {"aspect": "1:1", "fps": 30, "tracks": [{"id": "v1", "kind": "video"}], "clips": [clip]}
    assets = {1: {"path": str(src), "width": 160, "height": 90, "has_audio": 1, "name": "o", "duration_ms": 6000}}
    out = tmp_path / "ramp.mp4"
    tr.render_project(proj, assets, {"resolution": "240", "fps": 30, "quality": "ligera"}, lambda *_: None, out)
    assert _duration(out) == pytest.approx(total, abs=1 / 30 + 0.02)
    assert total > 5.0 / 2 + 0.2                  # the slow middle really stretches the clip beyond the fast ends
