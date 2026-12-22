"""Filters (extra fx keys), video effects (clip.vfx) and the new transition types in the export filter graph (S3, S4)."""
import json
import subprocess
from pathlib import Path

import pytest

from app import timeline_render as tr

ASSET_PATH = str(Path(__file__).resolve())
W, H, FPS = 360, 640, 30
SNAP = Path(__file__).parent / "snapshots"


def _assets():
    a = {"path": ASSET_PATH, "width": 640, "height": 360, "has_audio": 0, "duration_ms": 20000, "name": "a"}
    return {1: a, 2: a}


def _clip(cid, start, dur, **kw):
    c = {"id": cid, "track": "v1", "type": "video", "asset": 1, "start": start, "dur": dur, "in": 2.0, "speed": 1,
         "x": .5, "y": .5, "scale": 1, "fit": "fill"}
    c.update(kw)
    return c


def _proj(clips):
    return {"aspect": "9:16", "fps": FPS, "tracks": [{"id": "v1", "kind": "video"}], "clips": clips}


def _graph(proj, assets=None):
    return tr.build_command(proj, assets or _assets(), W, H, FPS)[2]


def _one(**kw):
    return _graph(_proj([_clip("a", 0, 4, **kw)]))


PLAIN = _one()

# ---- S3 filters: new optional fx keys ----
FX_NEEDLES = [
    ({"hue": 40}, "hue=h=40.0"),
    ({"gamma": 1.3}, "eq=gamma=1.300"),
    ({"sepia": 1}, "colorchannelmixer=rr=0.393:rg=0.769:rb=0.189:gr=0.349:gg=0.686:gb=0.168:br=0.272:bg=0.534:bb=0.131"),
    ({"invert": 1}, "negate"),
    ({"sharpen": 1}, "unsharp=5:5:1.000:5:5:0.000"),
    ({"grain": 18}, "noise=alls=18:allf=t"),
    ({"tint": .5}, "colorbalance=gm=-0.150:gh=-0.075"),
]


@pytest.mark.parametrize("fx,needle", FX_NEEDLES)
def test_new_fx_keys_render(fx, needle):
    assert needle in _one(fx=fx)


@pytest.mark.parametrize("fx", [{"hue": 0}, {"gamma": 1}, {"sepia": 0}, {"invert": 0}, {"sharpen": 0}, {"grain": 0}, {"tint": 0}, {"hue": "x"}])
def test_neutral_or_invalid_new_keys_leave_the_graph_unchanged(fx):
    assert _one(fx=fx) == PLAIN


def test_old_fx_keys_still_render_the_same():
    g = _one(fx={"bright": .1, "gray": 1, "warm": .5, "blur": 1, "vignette": 1})
    assert "eq=brightness=0.100:contrast=1.000:saturation=1.000,hue=s=0,colorbalance=" in g and "vignette=PI/4" in g


# ---- S3 effects: clip.vfx ----
VFX_NEEDLES = {
    "shake": "sin(37*(t-0.000))", "pulse": "pow(sin(PI*1.2*t),2)", "zoomin": "min(1,t/4.000)",
    "zoomout": "(1-min(1,t/4.000))", "sway": "sin(1.8*(t-0.000))",
    "glitch": "rgbashift=rh=-11:bh=11:enable='gt(sin(t*17)*sin(t*5.3),0.55)'", "pixelate": "pixelize=w=26:h=26",
    "mirror": "geq=lum='lum(if(gt(X,W/2),W-1-X,X),Y)'", "blurpulse": "enable='lt(mod(t,1.2),0.6)'",
    "chroma": "rgbashift=rh=-5:bh=5", "invert": "negate=enable='gt(sin(t*9),0.7500)'",
    "flash": "eq=brightness='0.4500*pow(max(0,sin(PI*1.5*t)),16)':eval=frame", "leak": "gamma_r='",
    "breathe": "eq=brightness='0.0400*sin(2*t)'", "dream": "gblur=sigma=",
    "strobe": "eq=brightness='lt(mod(t,0.25),0.05)*0.3500':eval=frame",
    "vhs": "drawgrid=", "grain": "noise=alls=28:allf=t+u", "oldfilm": "colorchannelmixer=rr=0.393",
    "vpulse": "vignette=angle='", "bwflicker": "hue=s='1-0.5000*lt(mod(t,0.6),0.3)'",
}


@pytest.mark.parametrize("typ,needle", VFX_NEEDLES.items())
def test_each_effect_produces_its_filters(typ, needle):
    assert needle in _one(vfx={"type": typ, "amount": .5})


def test_effect_catalogue_matches_the_renderer():
    assert set(tr.VFX_TYPES) == set(VFX_NEEDLES)


@pytest.mark.parametrize("vfx", [None, {}, {"type": "nope"}, {"type": "shake", "amount": "x"}.get("type"), "shake", 7, {"amount": .5}])
def test_invalid_effects_are_ignored(vfx):
    assert _one(vfx=vfx) == PLAIN


def test_amount_defaults_and_clamps():
    assert _one(vfx={"type": "grain"}) == _one(vfx={"type": "grain", "amount": .5})
    assert _one(vfx={"type": "grain", "amount": "x"}) == _one(vfx={"type": "grain", "amount": .5})
    assert "noise=alls=48:allf=t+u" in _one(vfx={"type": "grain", "amount": 9})
    assert "noise=alls=8:allf=t+u" in _one(vfx={"type": "grain", "amount": -3})


def test_zoom_effect_multiplies_the_motion_scale_and_keeps_the_plain_path_otherwise():
    g = _one(vfx={"type": "pulse", "amount": .5})
    assert "scale=w='max(2,trunc(iw*(1+0.0600*pow(sin(PI*1.2*t),2))/2)*2)':h=" in g and "eval=frame" in g
    assert "eval=frame" not in PLAIN


def test_shake_moves_the_overlay():
    g = _one(vfx={"type": "shake", "amount": .5})
    assert "overlay=x=" in g and "main_w*(0.0150*sin(37*(t-0.000)))" in g


def test_effect_works_on_a_clip_with_a_per_frame_transition():
    proj = _proj([_clip("a", 0, 4), _clip("b", 4, 3, asset=2, transIn={"type": "wipe", "dur": .6},
                                          vfx={"type": "pulse", "amount": .5})])
    g = _graph(proj)
    assert "pow(sin(PI*1.2*(t-4.000)),2)" in g


# ---- S4 transitions ----
def _pair(type_, dur=.6):
    return _proj([_clip("a", 0, 4), _clip("b", 4, 3, asset=2, transIn={"type": type_, "dur": dur})])


TRANS_NEEDLES = {
    "slideright": "-main_w*max(0,1-(t-4.000)/0.600)", "slideup": "+main_h*max(0,1-(t-4.000)/0.600)",
    "slidedown": "-main_h*max(0,1-(t-4.000)/0.600)", "push": "+main_w*max(0,1-(t-4.000)/0.600)",
    "flash": "fade=t=in:st=0.300:d=0.300:color=white", "zoomout": "scale=w='trunc(iw*(.7+.3*min(1,t/0.600))/2)*2'",
    "twirl": "rotate=a='(PI/2)*(1-min(1,t/0.600))':c=none", "blur": "gblur=sigma=",
    "pixelize": "fade=t=in:st=0.300:d=0.001:alpha=1", "glitch": "enable='between(t,4.000,4.300)",
    "wipev": "a='if(lt(Y/H,T/0.600),alpha(X,Y),0)'", "wipel": "a='if(gt(X/W,1-T/0.600),alpha(X,Y),0)'",
    "wipediag": "lt((X/W+Y/H)/2,T/0.600)", "iris": "hypot(X-W/2,Y-H/2)",
}


@pytest.mark.parametrize("typ,needle", TRANS_NEEDLES.items())
def test_new_transition_produces_its_filters(typ, needle):
    assert needle in _graph(_pair(typ))


def test_push_also_moves_the_outgoing_clip_and_flash_whitens_it():
    assert "-main_w*min(1,max(0,(t-4.000)/0.600))" in _graph(_pair("push"))
    assert "fade=t=out:st=4.000:d=0.300:color=white" in _graph(_pair("flash"))


def test_blur_steps_are_stepped_windows_on_both_clips():
    g = _graph(_pair("blur"))
    assert "enable='gte(t,4.000)*lt(t,4.200)'" in g and "enable='gte(t,0.000)*lt(t,0.200)'" in g


def test_transition_catalogue_matches_the_renderer():
    assert len(tr.TRANSITION_TYPES) >= 16
    assert tr.TRANSITION_TYPES[:5] == ("fade", "black", "slide", "wipe", "zoom")


# ---- real FFmpeg accepts every graph ----
def _ffmpeg():
    from app.ffmpeg_utils import ffbin
    ff = ffbin("ffmpeg")
    if not ff:
        pytest.skip("FFmpeg not available")
    return ff


@pytest.fixture(scope="module")
def src(tmp_path_factory):
    ff = _ffmpeg()
    p = tmp_path_factory.mktemp("fx") / "src.mp4"
    subprocess.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=6",
                    "-pix_fmt", "yuv420p", str(p)], check=True)
    return p


def _render(proj, src, tmp_path):
    ff = _ffmpeg()
    a = {"path": str(src), "width": 320, "height": 180, "has_audio": 0, "duration_ms": 6000, "name": "s"}
    inputs, maps, graph, _w, D, _a = tr.build_command(proj, {1: a, 2: a}, 144, 256, 30)
    (tmp_path / "g.txt").write_text(graph, encoding="utf-8")
    out = tmp_path / "o.mp4"
    r = None
    for opt in (["-/filter_complex", "g.txt"], ["-filter_complex_script", "g.txt"]):
        r = subprocess.run([ff, "-y", "-v", "error", *inputs, *opt, *maps, "-t", f"{D:.3f}", str(out)],
                           cwd=tmp_path, capture_output=True, text=True)
        if r.returncode == 0:
            break
    assert r.returncode == 0, r.stderr[-800:]
    assert out.stat().st_size > 0


@pytest.mark.parametrize("typ", sorted(VFX_NEEDLES))
def test_real_ffmpeg_accepts_every_effect(typ, src, tmp_path):
    _render(_proj([_clip("a", 0, 2, **{"in": 0}, vfx={"type": typ, "amount": .7})]), src, tmp_path)


def test_real_ffmpeg_accepts_effect_on_an_image_and_with_a_transition(src, tmp_path):
    proj = _proj([_clip("a", 0, 2, **{"in": 0}), _clip("b", 2, 2, **{"in": 1}, transIn={"type": "iris", "dur": .5},
                                                       vfx={"type": "zoomin", "amount": 1})])
    _render(proj, src, tmp_path)


@pytest.mark.parametrize("fx", [k for k, _ in FX_NEEDLES] + [{"hue": 30, "sepia": .5, "grain": 10, "invert": 1}])
def test_real_ffmpeg_accepts_every_new_fx_key(fx, src, tmp_path):
    fx = fx if isinstance(fx, dict) else fx
    _render(_proj([_clip("a", 0, 2, **{"in": 0}, fx=fx)]), src, tmp_path)


@pytest.mark.parametrize("typ", sorted(TRANS_NEEDLES))
def test_real_ffmpeg_accepts_every_new_transition(typ, src, tmp_path):
    _render(_proj([_clip("a", 0, 2, **{"in": 0}), _clip("b", 2, 2, **{"in": 1}, transIn={"type": typ, "dur": .5})]), src, tmp_path)
