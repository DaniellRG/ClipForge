"""Transitions between adjacent clips in the export filter graph (S6)."""
import json
from pathlib import Path

import pytest

from app import timeline_render as tr

ASSET_PATH = str(Path(__file__).resolve())
W, H, FPS = 360, 640, 30
SNAPSHOT = Path(__file__).parent / "snapshots" / "no_transitions_build_command.json"


def _assets(duration_ms=20000):
    return {1: {"path": ASSET_PATH, "width": 640, "height": 360, "has_audio": 1, "duration_ms": duration_ms, "name": "a"},
            2: {"path": ASSET_PATH, "width": 640, "height": 360, "has_audio": 0, "duration_ms": duration_ms, "name": "b"}}


def _clip(cid, start, dur, **kw):
    c = {"id": cid, "track": "v1", "type": "video", "asset": 1, "start": start, "dur": dur, "in": 2.0, "speed": 1,
         "x": .5, "y": .5, "scale": 1, "fit": "fill"}
    c.update(kw)
    return c


def _proj(clips):
    return {"aspect": "9:16", "fps": FPS, "tracks": [{"id": "v1", "kind": "video"}], "clips": clips}


def _sample():
    return _proj([_clip("a", 0, 4, fadeOut=.5), _clip("b", 4, 3, asset=2, fadeIn=.4),
                  {"id": "i", "track": "v1", "type": "image", "asset": 2, "start": 9, "dur": 2, "x": .5, "y": .5,
                   "scale": 1, "fit": "fit"}])


def _normalized(inputs, maps, graph):
    return json.loads(json.dumps({"inputs": inputs, "maps": maps, "graph": graph}).replace(
        json.dumps(ASSET_PATH)[1:-1], "ASSET"))


def _build(proj, assets=None):
    return tr.build_command(proj, assets or _assets(), W, H, FPS)


def test_project_without_transitions_matches_snapshot():
    inputs, maps, graph, _w, _d, _a = _build(_sample())
    got = _normalized(inputs, maps, graph)
    if not SNAPSHOT.exists():  # pragma: no cover - snapshot generated once from the pre-change renderer
        SNAPSHOT.parent.mkdir(exist_ok=True)
        SNAPSHOT.write_text(json.dumps(got, indent=1))
    assert got == json.loads(SNAPSHOT.read_text())


def _pair(type_, dur=.6, **second):
    b = _clip("b", 4, 3, asset=2, transIn={"type": type_, "dur": dur}, **second)
    return _proj([_clip("a", 0, 4), b])


def _vgraph(proj, assets=None):
    return _build(proj, assets)[2]


@pytest.mark.parametrize("type_,needle", [
    ("fade", "fade=t=in:st=0:d=0.600:alpha=1"),
    ("black", "fade=t=in:st=0.300:d=0.300:alpha=1"),
    ("slide", "main_w*max(0,1-(t-4.000)/0.600)"),
    ("wipe", "geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='if(lt(X/W,T/0.600),alpha(X,Y),0)'"),
    ("zoom", "scale=w='trunc(iw*(1+.3*(1-min(1,t/0.600)))/2)*2'"),
])
def test_each_type_produces_its_filters(type_, needle):
    assert needle in _vgraph(_pair(type_))


def test_black_also_fades_the_outgoing_clip_to_black_first():
    assert "fade=t=out:st=4.000:d=0.300:alpha=1" in _vgraph(_pair("black"))


def test_outgoing_clip_is_extended_and_holds_its_last_frame():
    inputs, _m, graph, _w, D, _a = _build(_pair("fade"))
    assert inputs[inputs.index("-t") + 1] == "4.700"                       # (4 + 0.6) * speed + .1
    assert "tpad=stop_mode=clone:stop_duration=0.600,trim=duration=4.600" in graph
    assert "enable='between(t,0.000,4.600)'" in graph                      # outgoing visible through the overlap
    assert "enable='between(t,4.000,7.000)'" in graph                      # incoming unchanged
    assert D == 7                                                          # timeline duration unchanged


def test_outgoing_fade_out_is_replaced_by_the_transition():
    proj = _pair("fade")
    proj["clips"][0]["fadeOut"] = .5
    assert ",fade=t=out" not in _vgraph(proj)


def test_invalid_values_are_ignored_or_clamped_without_crashing():
    base = _vgraph(_proj([_clip("a", 0, 4), _clip("b", 4, 3, asset=2)]))
    for bad in ({"type": "spin", "dur": .5}, {"type": "fade", "dur": "x"}, "fade", 7, None, {"dur": .5}):
        proj = _proj([_clip("a", 0, 4), _clip("b", 4, 3, asset=2, transIn=bad)])
        graph = _vgraph(proj)
        if not isinstance(bad, dict) or bad.get("type") != "fade":
            assert graph == base
    assert "fade=t=in:st=0:d=0.500:alpha=1" in _vgraph(_pair("fade", dur="x"))            # bad duration -> default
    long = _proj([_clip("a", 0, 10), _clip("b", 10, 10, asset=2, transIn={"type": "fade", "dur": 99})])
    assert "fade=t=in:st=0:d=2.000:alpha=1" in _vgraph(long)                              # clamped to 2 s
    assert "fade=t=in:st=0:d=0.200:alpha=1" in _vgraph(_pair("fade", dur=.01))
    assert "fade=t=in:st=0:d=1.500:alpha=1" in _vgraph(_pair("fade", dur=2))              # half of the 3 s incoming clip


def test_transition_needs_adjacent_clips_on_the_same_track():
    gap = _proj([_clip("a", 0, 3), _clip("b", 4, 3, asset=2, transIn={"type": "fade", "dur": .5})])
    plain = _proj([_clip("a", 0, 3), _clip("b", 4, 3, asset=2)])
    assert _vgraph(gap) == _vgraph(plain)
    other = _proj([_clip("a", 0, 4, track="v2"), _clip("b", 4, 3, asset=2, transIn={"type": "fade", "dur": .5})])
    other["tracks"].append({"id": "v2", "kind": "video"})
    assert "tpad" not in _vgraph(other)


def test_audio_chain_is_unchanged_by_transitions():
    def audio(graph):
        return [ln for ln in graph.split(";\n") if "[a0]" in ln or "aout" in ln]
    assert audio(_vgraph(_pair("fade"))) == audio(_vgraph(_proj([_clip("a", 0, 4), _clip("b", 4, 3, asset=2)])))


@pytest.mark.parametrize("type_", ["fade", "black", "slide", "wipe", "zoom"])
def test_real_ffmpeg_accepts_every_graph(type_, tmp_path):
    import subprocess
    from app.ffmpeg_utils import ffbin
    ff = ffbin("ffmpeg")
    if not ff:
        pytest.skip("FFmpeg not available")
    src = tmp_path / "src.mp4"
    subprocess.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=6",
                    "-pix_fmt", "yuv420p", str(src)], check=True)
    assets = {1: {"path": str(src), "width": 320, "height": 180, "has_audio": 0, "duration_ms": 6000, "name": "s"}}
    assets[2] = assets[1]
    proj = _proj([_clip("a", 0, 2, **{"in": 0}), _clip("b", 2, 2, **{"in": 1}, transIn={"type": type_, "dur": .5})])
    inputs, maps, graph, _w, D, _a = tr.build_command(proj, assets, 144, 256, 30)
    (tmp_path / "g.txt").write_text(graph, encoding="utf-8")
    out = tmp_path / "o.mp4"
    for opt in (["-/filter_complex", "g.txt"], ["-filter_complex_script", "g.txt"]):
        r = subprocess.run([ff, "-y", "-v", "error", *inputs, *opt, *maps, "-t", f"{D:.3f}", str(out)],
                           cwd=tmp_path, capture_output=True, text=True)
        if r.returncode == 0:
            break
    assert r.returncode == 0, r.stderr[-600:]
    assert out.stat().st_size > 0
